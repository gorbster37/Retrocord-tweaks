"""Achievement and mastery posts: one scan of every tracked user.

Called by the process_achievements loop in cogs/tasks.py every
RETROACHIEVEMENTS_INTERVAL minutes. For each user, scan_user():

  1. works out how far back to look (AchievementScanState: the normal
     interval, or longer if the last successful scan was a while ago),
     fetches that user's recent achievements and drops ones already covered;
  2. if there are new ones: fetches the profile and, once per game, the
     game's details with the user's progress;
  3. looks for milestones that this scan's unlocks caused (detect_milestones):
     a game finished ("beaten" on RetroAchievements) or mastered, each in
     hardcore or softcore. If there are any, fetches the user's award totals
     once, for the "12th game finished" / "5th hardcore mastery" numbers;
  4. builds one achievement embed per new achievement. The unlock that
     finished a game gets a "Game Finished" embed in silver instead of the
     normal one, with "Hardcore • 7th game finished" as its mode line;
  5. for every mastery, fetches the game's unlock distribution for that mode
     (rarity, from the 24-hour cache when possible) and builds a
     "Game Mastered" / "Hardcore Mastered" embed in gold.

Embeds are built in a worker thread because picking their color downloads an
image. Once every user is scanned, posts are sent oldest first: achievements to
the achievements channel, finished and mastery posts to the mastery channel
(a finished post goes out before the mastery it comes with). Each sent post is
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
    get_user_awards,
    get_user_profile,
    get_user_recent_achievements,
)
from services.api_cache import ApiCache
from services.ra_client import RetroAchievementsClient
from utils.custom_logger import logger
from utils.datetime import ordinal
from utils.emoji import console_emoji
from utils.formatting import RA_DATETIME_FORMAT, format_display_datetime
from utils.image import get_discord_color

# Milestone posts use fixed colors; ordinary achievement posts take theirs
# from the game icon.
MASTERY_COLOR = 0xF5C542  # gold: every mastery, hardcore or softcore
FINISHED_COLOR = 0xC7CED6  # silver: every finished game, hardcore or softcore

# The award total (API_GetUserAwards) that numbers each kind of milestone.
AWARD_TOTALS = {
    ("mastered", True): "MasteryAwardsCount",
    ("mastered", False): "CompletionAwardsCount",
    ("finished", True): "BeatenHardcoreAwardsCount",
    ("finished", False): "BeatenSoftcoreAwardsCount",
}


class PendingPost(NamedTuple):
    """A built embed waiting to be sent."""

    # When the achievement or mastery happened; posts go out oldest first.
    sort_time: datetime
    user: str
    # Identifies the post to AchievementScanState so a retried scan skips it:
    # ("achievement", achievement ID, date) or ("mastery", game ID, mode).
    key: Hashable
    embed: discord.Embed


class Milestone(NamedTuple):
    """A game finished or mastered by one of this scan's unlocks."""

    kind: str  # "finished" or "mastered"
    hardcore: bool
    game_id: int
    achievement_id: int
    # When the unlock happened (UTC), as the new achievement reports it.
    earned_at: datetime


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
    milestones = []
    for game_id, game_achievements in achievements_by_game.items():
        milestones.extend(detect_milestones(games[game_id], game_achievements))
    numbers = {}
    if milestones:
        # One awards fetch numbers every milestone in this scan.
        awards = await get_user_awards(client, user, request_type="achievement")
        numbers = number_milestones(milestones, awards)

    finishes = {
        (milestone.game_id, milestone.achievement_id): milestone
        for milestone in milestones
        if milestone.kind == "finished"
    }
    for game_id, game_achievements in achievements_by_game.items():
        await process_game_achievements(
            games[game_id], user, game_achievements, profile,
            achievement_posts, mastery_posts, finishes, numbers,
        )
    for milestone in milestones:
        if milestone.kind == "mastered":
            await process_game_mastery(
                milestone, games[milestone.game_id], user, profile,
                mastery_posts, numbers.get(milestone), client, api_cache,
            )
    return started_at


def detect_milestones(game, new_achievements) -> list:
    """
    The milestones (Milestone) that this scan's new unlocks in one game caused:
    a finish and/or a mastery, each in hardcore or softcore.

    The game data says which unlock finished or mastered the game in each mode
    (Game.finishing_unlock / mastery_unlock); it only counts if that unlock is
    one of the new ones. So a hardcore replay of a game finished in softcore
    last week doesn't post the softcore milestones again. A hardcore finish or
    mastery is reported instead of (not as well as) the softcore one.
    """
    milestones = []
    for kind, find_unlock in (("finished", game.finishing_unlock), ("mastered", game.mastery_unlock)):
        for hardcore in (True, False):
            unlock = find_unlock(hardcore=hardcore)
            new_achievement = unlock and _new_unlock(game, unlock, hardcore, new_achievements)
            if new_achievement:
                milestones.append(Milestone(
                    kind, hardcore, game.id, unlock.achievement_id,
                    datetime.strptime(new_achievement.date, RA_DATETIME_FORMAT),
                ))
                break
    return milestones


def _new_unlock(game, unlock, hardcore, new_achievements):
    """
    The new achievement that is this unlock, or None if the unlock is older.

    A hardcore unlock is new if the achievement came in as hardcore. A
    softcore unlock is new if it came in as softcore, or as hardcore with no
    earlier softcore unlock (then both unlock dates are the same).
    """
    matches = [
        achievement for achievement in new_achievements
        if str(achievement.achievement_id) == str(unlock.achievement_id)
    ]
    for achievement in matches:
        if hardcore and achievement.mode == "Hardcore":
            return achievement
        if not hardcore and (
            achievement.mode == "Softcore"
            or game.unlock_dates_match(unlock.achievement_id)
        ):
            return achievement
    return None


def number_milestones(milestones, awards) -> dict:
    """
    {milestone: its number for the user}, for "12th game finished" and the like.

    The award totals already include this scan's milestones, so the latest
    one of each kind gets the total and earlier ones count down from it. A
    total the API didn't send leaves the number out (None).
    """
    numbers = {}
    for (kind, hardcore), field in AWARD_TOTALS.items():
        group = sorted(
            (m for m in milestones if m.kind == kind and m.hardcore == hardcore),
            key=lambda m: m.earned_at,
        )
        total = awards.get(field) if isinstance(awards, dict) else None
        for position, milestone in enumerate(group):
            later = len(group) - 1 - position
            numbers[milestone] = total - later if isinstance(total, int) and total - later > 0 else None
    return numbers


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


async def process_game_achievements(
    game, user, achievements, profile, achievement_posts,
    mastery_posts=None, finishes=None, numbers=None,
):
    """
    Builds a post for each new achievement in one game, oldest first.

    The unlock that finished the game (in finishes, keyed by game and
    achievement ID) gets a finished embed instead, which goes to the mastery
    channel.
    """
    finishes = finishes or {}
    numbers = numbers or {}
    achievements.sort(key=lambda achievement: datetime.strptime(achievement.date, RA_DATETIME_FORMAT))
    for position, achievement in enumerate(achievements, start=1):
        finish = finishes.get((game.id, _as_int(achievement.achievement_id)))
        if finish and finish.earned_at != datetime.strptime(achievement.date, RA_DATETIME_FORMAT):
            finish = None
        # Building an embed downloads an image for its color: keep that off
        # the event loop so Discord heartbeats and other tasks keep running.
        embed = await asyncio.to_thread(
            create_achievement_embed, game, user, achievement, profile, position, len(achievements),
            finish and FinishedInfo(finish.hardcore, numbers.get(finish)),
        )
        key = ("achievement", achievement.achievement_id, achievement.date)
        earned_at = datetime.strptime(achievement.date, RA_DATETIME_FORMAT)
        if finish:
            logger.info(f"{user} has finished {game.title} ({'hardcore' if finish.hardcore else 'softcore'})!")
        posts = mastery_posts if finish and mastery_posts is not None else achievement_posts
        posts.append(PendingPost(earned_at, user, key, embed))


def _as_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return value


async def process_game_mastery(milestone, game, user, profile, mastery_posts, number, client, api_cache):
    """Builds the mastery post (hardcore or softcore) for one game."""
    hardcore = milestone.hardcore
    unlock_distribution = await get_achievement_distribution(
        client, api_cache, game.id, request_type="achievement", hardcore=hardcore
    )
    mastered_by = unlock_distribution.get_highest_unlock()
    total_players = game.total_players_hardcore if hardcore else game.total_players_softcore
    mastery_percentage = (
        round((mastered_by / total_players) * 100, 2)
        if mastered_by is not None and isinstance(total_players, int) and total_players
        else 0
    )
    mastery_time = game.days_since_last_achievement(hardcore)
    mode = "hardcore" if hardcore else "softcore"
    logger.info(f"{user} has mastered {game.title} ({mode})! {game.total_achievements} achievements have been earned in {mastery_time}! {mastered_by} out of {total_players} players have mastered the game! ({mastery_percentage}%)")
    mastery_embed = await asyncio.to_thread(
        create_mastery_embed, game, user, profile,
        MasteryInfo(hardcore, number, mastered_by, total_players, mastery_percentage, milestone.earned_at),
    )
    key = ("mastery", game.id, mode)
    mastery_posts.append(PendingPost(milestone.earned_at, user, key, mastery_embed))


# --- Embeds -------------------------------------------------------------------
# These run in a worker thread (get_discord_color may download an image).


class FinishedInfo(NamedTuple):
    """Turns an achievement embed into a finished embed."""

    hardcore: bool
    # The user's finished-games total in this mode, with this game (None if unknown).
    number: object


class MasteryInfo(NamedTuple):
    """What a mastery embed shows besides the game itself."""

    hardcore: bool
    number: object  # the user's mastery total in this mode, or None
    mastered_by: object
    total_players: object
    percentage: float
    earned_at: datetime  # UTC


FINISHED_HEADER = "Game Finished"


def finished_line(finished: FinishedInfo) -> str:
    """The mode and count line: "Hardcore • 7th game finished" ("Hardcore" when the total is unknown)."""
    mode = "Hardcore" if finished.hardcore else "Softcore"
    return f"{mode} • {ordinal(finished.number)} game finished" if finished.number else mode


def create_achievement_embed(game, user, achievement, profile, current, total, finished=None):
    """
    Builds an achievement embed in the style set by ACHIEVEMENT_EMBED_STYLE.

    current and total: this is the current-th of total new achievements in
    this game in this scan (needed for the progress count, see achievement_stats).
    finished (FinishedInfo): this unlock finished the game, so the embed
    gets the "Game Finished" header, a "Hardcore • 7th game finished" line
    and the silver color.
    """
    if ACHIEVEMENT_EMBED_STYLE == 1:
        return create_achievement_embed_v1(game, user, achievement, profile, current, total, finished)
    elif ACHIEVEMENT_EMBED_STYLE == 2:
        return create_achievement_embed_v2(game, user, achievement, profile, current, total, finished)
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


def create_achievement_embed_v1(game, user, achievement, profile, current, total, finished=None):
    """Style 1: game link and unlock count in the description; achievement, points and completion fields."""
    stats = achievement_stats(game, achievement, current, total)
    color = FINISHED_COLOR if finished else get_discord_color(achievement.game_icon)
    emoji = console_emoji(game.remap_console_name())
    count_line = f"**{finished_line(finished)}**\n\n" if finished else ""

    embed = discord.Embed(
        description=(
            f"**[{achievement.game_title}]({achievement.game_url})** "
            f"{emoji}\n\n"
            f"{count_line}"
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
    author = FINISHED_HEADER if finished else f"{achievement.mode} Achievement Unlocked"
    embed.set_author(name=author, icon_url=achievement.game_icon)
    return embed


def create_achievement_embed_v2(game, user, achievement, profile, current, total, finished=None):
    """Style 2 (the default): achievement title on top; unlock ratio, points and progress fields."""
    stats = achievement_stats(game, achievement, current, total)
    color = FINISHED_COLOR if finished else get_discord_color(achievement.game_icon)
    emoji = console_emoji(game.remap_console_name())
    # "Softcore", or for a finish "Softcore • 12th game finished" (the mode
    # of the finish, which the header doesn't say).
    mode_line = finished_line(finished) if finished else achievement.mode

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
            f"{mode_line}\n"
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
    embed.set_author(name=FINISHED_HEADER if finished else "Achievement unlocked", icon_url=achievement.game_icon)
    return embed


def create_mastery_embed(game, user, profile, mastery: MasteryInfo):
    """
    The mastery embed, in gold: "Hardcore Mastered" or (softcore) "Game
    Mastered", which mastery this is for the user, and how rare it is in that
    mode. (How long it took is only logged.)
    """
    emoji = console_emoji(game.remap_console_name())
    count_line = ""
    if mastery.number:
        kind = "hardcore mastery" if mastery.hardcore else "mastery"
        count_line = f"This is [{user}]({profile.user_url})'s **{ordinal(mastery.number)}** {kind}!\n\n"

    embed = discord.Embed(
        description=(
            f"**[{game.title}]({game.url})** "
            f"{emoji}\n\n"
            f"{count_line}"
            f"Mastered by {mastery.mastered_by} out of {mastery.total_players} players "
            f"({mastery.percentage}%)"
        ),
        color=MASTERY_COLOR
    )

    embed.set_footer(
        text=f"{user} • Mastery achieved on {format_display_datetime(mastery.earned_at)}",
        icon_url=profile.user_pic_unique
    )
    embed.add_field(name="Achievements", value=f"{game.total_achievements}", inline=True)
    embed.add_field(name="Points", value=f"{game.total_points} ({game.calculate_total_true_ratio()})", inline=True)
    embed.set_author(name="Hardcore Mastered" if mastery.hardcore else "Game Mastered", icon_url=game.image_icon)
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
