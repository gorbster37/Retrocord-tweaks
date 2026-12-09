"""Achievement and mastery posts: one scan of every tracked user.

Called by the process_achievements loop in cogs/tasks.py every
RETROACHIEVEMENTS_INTERVAL minutes. For each user, scan_user():

  1. works out how far back to look (AchievementScanState: the normal
     interval, or longer if the last successful scan was a while ago),
     fetches that user's recent achievements and drops ones already covered;
  2. if there are new ones: fetches the profile and, once per game, the
     game's details with the user's progress;
  3. builds one achievement embed per new achievement;
  4. for every game that is now at 100% hardcore, fetches completion progress
     once (for the mastery count) and the game's unlock distribution (for
     rarity, from the 24-hour cache when possible) and builds a mastery embed.

Embeds are built in a worker thread because picking their color downloads an
image. Once every user is scanned, posts are sent oldest first: achievements to
the achievements channel, masteries to the mastery channel. Each sent post is
recorded right away, so if a send fails, the next scan retries without
re-sending what already went out. Scan markers move forward only when every
post was sent.
"""

import asyncio
from datetime import datetime
from typing import Hashable, NamedTuple

import discord

from config.config import ACHIEVEMENT_EMBED_STYLE, DISCORD_IMAGE
from services.achievement_scan import AchievementScanState
from services.api import (
    get_achievement_distribution,
    get_game_info_and_user_progress,
    get_user_completion_progress,
    get_user_profile,
    get_user_recent_achievements,
)
from services.api_cache import ApiCache
from services.ra_client import RetroAchievementsClient
from utils.custom_logger import logger
from utils.datetime import ordinal
from utils.emoji import console_emoji
from utils.formatting import RA_DATETIME_FORMAT, RA_ISO_DATETIME_FORMAT
from utils.image import get_discord_color


class PendingPost(NamedTuple):
    """A built embed waiting to be sent."""

    # When the achievement or mastery happened; posts go out oldest first.
    sort_time: datetime
    user: str
    # Identifies the post to AchievementScanState so a retried scan skips it:
    # ("achievement", achievement ID, date) or ("mastery", game ID).
    key: Hashable
    embed: discord.Embed


class AchievementStats(NamedTuple):
    """The numbers an achievement embed shows."""

    # The user's earned count in the game right after this achievement.
    completion: int
    # completion as a percentage of the game's achievements.
    percentage: float
    # How many hardcore players have unlocked this achievement ...
    unlocked_by: int
    # ... as a percentage of the game's hardcore players.
    unlock_percentage: float


# --- The scan -----------------------------------------------------------------


async def process_achievements(
    users,
    client: RetroAchievementsClient,
    achievements_channel,
    mastery_channel,
    scan_state: AchievementScanState,
    api_cache: ApiCache,
):
    """Scans every user, then sends the achievement and mastery posts (see module docstring).

    A user whose scan fails is logged and skipped; their scan marker doesn't
    move, so the next scan covers the same time again.
    """
    achievement_posts = []
    mastery_posts = []
    successful_markers = {}
    for user in users:
        try:
            successful_markers[user] = await scan_user(
                user, client, scan_state, api_cache, achievement_posts, mastery_posts
            )
        except Exception as e:
            logger.error(f'Error processing user {user}: {e}')

        logger.info(f'Finished fetching achievements for user {user}')

    # Each post is recorded as it goes out. If one fails, the scan is retried
    # next time and posts that already went out are skipped, not resent.
    achievements_sent = await send_posts(
        achievement_posts, achievements_channel, scan_state, "achievement"
    )
    masteries_sent = await send_posts(
        mastery_posts, mastery_channel, scan_state, "mastery"
    )
    if achievements_sent and masteries_sent:
        scan_state.mark_successful(successful_markers)


async def scan_user(user, client, scan_state, api_cache, achievement_posts, mastery_posts):
    """
    Fetches one user's new achievements and adds their posts to
    achievement_posts and mastery_posts. Returns the scan's start time, which
    becomes the user's scan marker once everything is sent.
    """
    # Calculate the lookback after Daily Overview releases this request.
    await client.wait_for_request_window("achievement")
    started_at = scan_state.now()
    lookback_minutes = scan_state.lookback_minutes(user, started_at)
    recent_achievements = await get_user_recent_achievements(
        client,
        user,
        lookback_minutes,
        request_type="achievement",
    )
    new_achievements = scan_state.filter_new(user, recent_achievements)
    if not new_achievements:
        logger.info(f'No achievements found for user {user}')
        return started_at

    profile = await get_user_profile(client, user, request_type="achievement")
    games, achievements_by_game = await fetch_games_for_achievements(
        user, new_achievements, client
    )
    completed_games = []
    for game_id, game_achievements in achievements_by_game.items():
        game = games[game_id]
        await process_game_achievements(
            game, user, game_achievements, profile, achievement_posts
        )
        if game.is_completed():
            completed_games.append(game)

    if completed_games:
        # One completion-progress fetch serves every mastery in this scan.
        progress = await get_user_completion_progress(
            client, user, request_type="achievement"
        )
        for mastery_index, game in enumerate(completed_games):
            await process_game_mastery(
                game,
                user,
                profile,
                mastery_posts,
                mastery_index,
                progress,
                client,
                api_cache,
            )
    return started_at


async def fetch_games_for_achievements(user, achievements, client):
    """
    Groups the achievements by game and fetches each game once, with the
    user's progress. Returns ({game_id: Game}, {game_id: [Achievement, ...]}).
    """
    game_ids = set()
    games = {}
    achievements_by_game = {}

    for achievement in achievements:
        game_ids.add(achievement.game_id)
        logger.info(
            f"{user} has earned an achievement: {achievement.title} "
            f"({achievement.points}) ({achievement.retropoints}) for {achievement.game_title}"
        )
        achievements_by_game.setdefault(achievement.game_id, []).append(achievement)

    logger.debug(f'Found {len(game_ids)} unique game IDs in achievements')
    for game_id in game_ids:
        logger.info(f'Getting game progress details for game {game_id}')
        games[game_id] = await get_game_info_and_user_progress(
            client, game_id, user, request_type="achievement"
        )
        logger.info(f'Got game progress details for game {game_id}')

    return games, achievements_by_game


async def process_game_achievements(game, user, achievements, profile, achievement_posts):
    """Builds a post for each new achievement in one game, oldest first."""
    achievements.sort(key=lambda achievement: datetime.strptime(achievement.date, RA_DATETIME_FORMAT))
    for position, achievement in enumerate(achievements, start=1):
        # Building an embed downloads an image for its color: keep that off
        # the event loop so Discord heartbeats and other tasks keep running.
        embed = await asyncio.to_thread(
            create_achievement_embed, game, user, achievement, profile, position, len(achievements)
        )
        key = ("achievement", achievement.achievement_id, achievement.date)
        earned_at = datetime.strptime(achievement.date, RA_DATETIME_FORMAT)
        achievement_posts.append(PendingPost(earned_at, user, key, embed))


async def process_game_mastery(
    game,
    user,
    profile,
    mastery_posts,
    mastery_index,
    progress,
    client,
    api_cache,
):
    """
    Builds the mastery post for one game.

    progress already counts every mastery in this scan, so the scan's first
    mastery (mastery_index 0) is numbered with the full count and each later
    one with one less. Nothing is posted if the game is missing from progress.
    """
    unlock_distribution = await get_achievement_distribution(
        client, api_cache, game.id, request_type="achievement"
    )
    highest_unlock = unlock_distribution.get_highest_unlock()
    mastered_count = ordinal(int(progress.count_mastered()) - mastery_index)
    mastery_time = game.days_since_last_achievement()
    mastery_percentage = (
        round((highest_unlock / game.total_players_hardcore) * 100, 2)
        if highest_unlock is not None and game.total_players_hardcore
        else 0
    )
    if game_progress := next(
        (result for result in progress.results if result.game_id == game.id),
        None,
    ):
        logger.info(f"{user} has mastered {game.title}! {game.total_achievements} achievements have been earned in {mastery_time}! {highest_unlock} out of {game.total_players_hardcore} players have mastered the game! ({mastery_percentage}%)")
        mastery_embed = await asyncio.to_thread(
            create_mastery_embed, game, user, profile, game_progress, mastered_count, mastery_time, highest_unlock, mastery_percentage
        )
        key = ("mastery", game.id)
        mastered_at = datetime.strptime(game_progress.highest_award_date, RA_ISO_DATETIME_FORMAT)
        mastery_posts.append(PendingPost(mastered_at, user, key, mastery_embed))


# --- Embeds -------------------------------------------------------------------
# These run in a worker thread (get_discord_color may download an image).


def create_achievement_embed(game, user, achievement, profile, current, total):
    """
    Builds an achievement embed in the style set by ACHIEVEMENT_EMBED_STYLE.

    current and total: this is the current-th of total new achievements in
    this game in this scan (needed for the progress count, see achievement_stats).
    """
    if ACHIEVEMENT_EMBED_STYLE == 1:
        return create_achievement_embed_v1(game, user, achievement, profile, current, total)
    elif ACHIEVEMENT_EMBED_STYLE == 2:
        return create_achievement_embed_v2(game, user, achievement, profile, current, total)
    else:
        raise ValueError("Invalid ACHIEVEMENT_EMBED configuration value")


def achievement_stats(game, achievement, current, total) -> AchievementStats:
    """
    The progress and rarity numbers for an achievement embed.

    The game's earned count already includes all `total` new achievements from
    this scan, so the current-th one shows earned - total + current. Softcore
    achievements use the softcore count.
    """
    if achievement.mode == "Hardcore":
        completion = game.total_achievements_earned_hardcore - total + current
    else:
        completion = game.total_achievements_earned_softcore - total + current

    percentage = (completion / game.total_achievements) * 100
    unlocked_by = game.get_achievement(achievement.achievement_id).get('NumAwardedHardcore', 0)
    unlock_percentage = (unlocked_by / game.total_players_hardcore) * 100 if game.total_players_hardcore else 0
    return AchievementStats(completion, percentage, unlocked_by, unlock_percentage)


def create_achievement_embed_v1(game, user, achievement, profile, current, total):
    """Style 1: game link and unlock count in the description; achievement, points and completion fields."""
    stats = achievement_stats(game, achievement, current, total)
    color = get_discord_color(achievement.game_icon)
    emoji = console_emoji(game.remap_console_name())

    embed = discord.Embed(
        description=(
            f"**[{achievement.game_title}]({achievement.game_url})** "
            f"{emoji}\n\n"
            f"{achievement.description}\n\n"
            f"Unlocked by **{stats.unlocked_by}** out of "
            f"**{game.total_players_hardcore}** players (**{stats.unlock_percentage:.2f}%**)"
        ),
        color=color
    )

    # Missable achievements are marked with "(m)".
    achievement_title = (
        f"[{achievement.title}]({achievement.url}) (m)"
        if achievement.type == "missable"
        else f"[{achievement.title}]({achievement.url})"
    )

    embed.add_field(name="Achievement", value=achievement_title, inline=True)
    embed.add_field(name="Points", value=f"**{achievement.points}** ({achievement.retropoints_format})", inline=True)
    embed.add_field(name="Completion", value=f"{stats.completion}/{game.total_achievements} (**{stats.percentage:.2f}%**)", inline=True)
    embed.set_image(url=DISCORD_IMAGE)
    embed.set_thumbnail(url=achievement.badge_url)
    embed.set_footer(text=f"{user} • {achievement.date_local}", icon_url=profile.user_pic_unique)
    embed.set_author(name=f"{achievement.mode} Achievement Unlocked", icon_url=achievement.game_icon)
    return embed


def create_achievement_embed_v2(game, user, achievement, profile, current, total):
    """Style 2 (the default): achievement title on top; unlock ratio, points and progress fields."""
    stats = achievement_stats(game, achievement, current, total)
    color = get_discord_color(achievement.game_icon)
    emoji = console_emoji(game.remap_console_name())

    # Missable achievements are marked with "(m)".
    achievement_title = (
        f"{achievement.title} (m)"
        if achievement.type == "missable"
        else f"{achievement.title}"
    )

    embed = discord.Embed(
        title=achievement_title,
        description=(
            f"{achievement.description}\n\n"
            f"{achievement.mode}\n"
            f"**[{achievement.game_title}]({achievement.game_url})** "
            f"{emoji}\n\n"
        ),
        color=color
    )

    # Unlock ratio is truncated (not rounded) to one decimal.
    embed.add_field(name="Unlock Ratio", value=f"{int(stats.unlock_percentage * 10) / 10:.1f}%", inline=True)
    embed.add_field(name="Points", value=f"{achievement.points} ({achievement.retropoints_format})", inline=True)
    embed.add_field(name="Progress", value=f"{stats.completion}/{game.total_achievements} ({stats.percentage:.2f}%)", inline=True)
    embed.set_image(url=DISCORD_IMAGE)
    embed.set_thumbnail(url=achievement.badge_url)
    embed.set_footer(text=f"{user} • {achievement.date_local}", icon_url=profile.user_pic_unique)
    embed.set_author(name="Achievement unlocked", icon_url=achievement.game_icon)
    return embed


def create_mastery_embed(game, user, profile, game_progress, mastered_count, mastery_time, highest_unlock, mastery_percentage):
    """The mastery embed: which mastery this is for the user, how long it took, and how rare it is."""
    color = get_discord_color(game.image_icon)
    emoji = console_emoji(game.remap_console_name())

    embed = discord.Embed(
        description=(
            f"**[{game.title}]({game.url})** "
            f"{emoji}\n\n"
            f"This is [{user}]({profile.user_url})'s **{mastered_count}** mastery!\n\n"
            f"Mastered in {mastery_time}\n\n"
            f"Mastered by {highest_unlock} out of {game.total_players_hardcore} players "
            f"({mastery_percentage}%)"
        ),
        color=color
    )

    embed.set_footer(
        text=f"{user} • Mastery achieved on {game_progress.highest_award_date_format}",
        icon_url=profile.user_pic_unique
    )
    embed.add_field(name="Achievements", value=f"{game.total_achievements}", inline=True)
    embed.add_field(name="Points", value=f"{game.total_points} ({game.calculate_total_true_ratio()})", inline=True)
    embed.set_author(name="Game Mastered", icon_url=game.image_icon)
    embed.set_image(url=DISCORD_IMAGE)
    embed.set_thumbnail(url=game.image_icon)

    return embed


# --- Sending ------------------------------------------------------------------


async def send_posts(posts, channel, scan_state, kind):
    """
    Sends PendingPosts oldest first, skipping posts that already went out.
    Returns False if a send failed, so the scan is retried.
    A missing channel is logged and its posts are dropped, not retried.
    """
    posts.sort(key=lambda post: post.sort_time)
    pending = [post for post in posts if not scan_state.was_posted(post.user, post.key)]
    if len(pending) < len(posts):
        logger.info(f"Skipping {len(posts) - len(pending)} {kind} posts that were already sent")
    if not pending:
        return True
    if channel is None:
        logger.error(f"No {kind} channel available; {len(pending)} {kind} posts were not sent")
        return True
    logger.info(f"Sending {len(pending)} {kind} embeds to {channel}")
    for post in pending:
        try:
            await channel.send(embed=post.embed)
        except Exception as error:
            logger.error(f"Error sending {kind} post for {post.user}: {error}. Will retry on the next scan.")
            return False
        scan_state.mark_posted(post.user, post.key)
    return True
