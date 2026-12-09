"""Daily Overview: one summary embed per user who earned something in the last 24 hours.

Called by the process_daily_overview loop in cogs/tasks.py once a day at
DAILY_OVERVIEW_TIME (DAILY_OVERVIEW_TIMEZONE). Its requests use request_type
"daily", which the shared client lets start during the Daily Overview's
exclusive window while other features wait.

Every user gets the same 24-hour range, computed once at the start. Users
with nothing earned get no embed. Embeds are sent in batches of up to 10,
the most Discord allows per message.
"""

import asyncio
from typing import NamedTuple, Optional

import discord

from config.config import DISCORD_IMAGE, RETRO_DAILY_IMAGE
from services.api import get_achievements_earned_between, get_user_profile
from services.ra_client import RetroAchievementsClient
from utils.custom_logger import logger
from utils.datetime import get_rolling_epoch_range
from utils.formatting import format_points
from utils.image import get_discord_color

# Discord accepts at most 10 embeds per message.
MAX_EMBEDS_PER_MESSAGE = 10


class DailyTotals(NamedTuple):
    """A user's totals for the day. Points are already formatted as text."""

    achievement_count: int
    hardcore_points: str
    softcore_points: str
    retropoints: str  # hardcore only; softcore earns no RetroPoints


class FavoriteGame(NamedTuple):
    """The game the user earned the most achievements in today."""

    title: str
    achievement_count: int
    url: str
    console_name: str
    points: str       # formatted
    retropoints: str  # formatted


async def process_daily_overview(
    users,
    client: RetroAchievementsClient,
    channel,
    start_epoch=None,
    end_epoch=None,
):
    """Builds and sends the overview embeds. The range defaults to the last 24 hours."""
    if start_epoch is None or end_epoch is None:
        start_epoch, end_epoch = get_rolling_epoch_range()
    all_embeds = []
    for user in users:
        try:
            achievements = await get_achievements_earned_between(
                client,
                user,
                start_epoch,
                end_epoch,
                request_type="daily",
            )
            if achievements:  # Only process if there are achievements
                profile = await get_user_profile(client, user, request_type="daily")
                totals = count_daily_points(achievements)
                top_achievement = find_max_achievement(achievements)
                favorite = favorite_game(achievements)
                logger.info(f"{user} has earned {totals.achievement_count} achievements today, totaling {totals.hardcore_points} Hardcore points, {totals.softcore_points} Softcore points and {totals.retropoints} RetroPoints. Their favorite game is {favorite.title} with {favorite.achievement_count} achievements.")
                # Off the event loop: the embed color needs an image download.
                embed = await asyncio.to_thread(
                    create_embed, profile, totals, top_achievement, favorite, achievements
                )
                all_embeds.append(embed)
        except Exception as e:
            logger.error(f'Error processing user {user}: {e}')

    if all_embeds:
        logger.info(f"Sending {len(all_embeds)} embeds to {channel}")
        for i in range(0, len(all_embeds), MAX_EMBEDS_PER_MESSAGE):
            await channel.send(embeds=all_embeds[i:i + MAX_EMBEDS_PER_MESSAGE])


def count_daily_points(achievements) -> DailyTotals:
    """Adds up the day's achievements and points, by mode."""
    achievements = achievements or []
    return DailyTotals(
        achievement_count=len(achievements),
        hardcore_points=format_points(sum(a.points for a in achievements if a.mode == "Hardcore")),
        softcore_points=format_points(sum(a.points for a in achievements if a.mode == "Softcore")),
        retropoints=format_points(sum(a.retropoints for a in achievements if a.mode == "Hardcore")),
    )


def find_max_achievement(achievements):
    """The day's top achievement: most points, then most RetroPoints. None if there are none."""
    return max(achievements, key=lambda achievement: (achievement.points, achievement.retropoints), default=None)


def favorite_game(achievements) -> Optional[FavoriteGame]:
    """The game with the most achievements today (the first one on a tie), or None."""
    # Game title -> [achievement count, game URL, console short name, points, RetroPoints]
    game_counts = {}
    for achievement in achievements:
        game = game_counts.setdefault(achievement.game_title, [0, achievement.game_url, achievement.remap_console_name(), 0, 0])
        game[0] += 1
        game[3] += achievement.points
        game[4] += achievement.retropoints
    if not game_counts:
        return None
    title = max(game_counts, key=lambda game_title: game_counts[game_title][0])
    count, url, console_name, points, retropoints = game_counts[title]
    return FavoriteGame(title, count, url, console_name, format_points(points), format_points(retropoints))


def _plural(count, noun):
    """Count and noun, plural when needed: 1 achievement, 2 achievements."""
    return f"{count} {noun}{'s' if count != 1 else ''}"


def _earned_summary(profile, achievements):
    """The opening line: how many hardcore and softcore achievements the user earned."""
    hardcore_count = sum(1 for a in achievements if a.mode == "Hardcore")
    softcore_count = sum(1 for a in achievements if a.mode == "Softcore")

    text = f"[{profile.user}]({profile.user_url}) has earned "
    if hardcore_count > 0 and softcore_count > 0:
        text += f"{_plural(softcore_count, 'softcore achievement')} and {_plural(hardcore_count, 'hardcore achievement')} today.\n\n"
    elif hardcore_count > 0:
        text += f"{_plural(hardcore_count, 'hardcore achievement')} today.\n\n"
    elif softcore_count > 0:
        text += f"{_plural(softcore_count, 'softcore achievement')} today.\n\n"
    return text


def create_embed(profile, totals: DailyTotals, top_achievement, favorite: Optional[FavoriteGame], achievements):
    """
    Builds one user's overview embed: what they earned, their favorite game of
    the day, the top achievement, and the day's point totals. The footer shows
    the user's all-time totals.
    """
    embed_color = get_discord_color(top_achievement.badge_url if top_achievement else profile.user_pic_unique)
    embed = discord.Embed(title='', description='', color=embed_color).set_footer(
        text=f"Hardcore Points: {profile.total_points_format} • Softcore Points: {profile.total_softcore_points} • Retro Points: {profile.total_true_points_format}",
        icon_url=profile.user_pic_unique
    ).set_author(
        name=f"Daily Overview for {profile.user}",
        icon_url=RETRO_DAILY_IMAGE
    ).set_image(
        url=DISCORD_IMAGE
    )
    if not top_achievement:
        embed.description = 'Nothing has been earned today.'
        return embed

    embed.set_thumbnail(url=top_achievement.badge_url)
    description = _earned_summary(profile, achievements)

    # Favorite game. If any hardcore points were earned today, it is described
    # in hardcore terms, otherwise in softcore terms.
    description += (
        f"[{favorite.title}]({favorite.url}) ({favorite.console_name}) is the game with the most earned **({favorite.achievement_count})** achievements today.\n"
    )
    if totals.hardcore_points != "0":
        description += f"**{favorite.points}** Hardcore Points and **{favorite.retropoints}** Retro Points.\n\n"
    else:
        description += f"**{favorite.points}** Softcore Points.\n\n"

    # Top achievement.
    description += (
        f"[{top_achievement.title}]({top_achievement.url}) from [{top_achievement.game_title}]({top_achievement.game_url}) ({top_achievement.remap_console_name()}) is the top achievement of the day.\n"
    )
    if top_achievement.mode == "Hardcore":
        description += f"**{top_achievement.points}** Hardcore Points and **{top_achievement.retropoints_format}** Retro Points.\n\n"
    else:
        description += f"**{top_achievement.points}** Softcore Points.\n\n"

    # Day totals.
    if totals.hardcore_points != "0":
        description += f"***{totals.hardcore_points}** Hardcore Points and **{totals.retropoints}** Retro Points have been earned in total today.*"
    elif totals.softcore_points != "0":
        description += f"***{totals.softcore_points}** Softcore Points have been earned in total today.*"
    else:
        description += "***0** Points have been earned in total today.*"

    embed.description = description
    return embed
