"""The bot's scheduled work: one cog that owns every task loop.

Loaded once by bot.py's setup_hook. When the cog is created it builds the
shared pieces every feature uses:

  - one RetroAchievementsClient (services/ra_client.py): every API request goes
    through it, so requests are paced per credential and never overlap;
  - one ApiCache (services/api_cache.py): the 24-hour JSON cache for mastery
    rarity data;
  - one AchievementScanState (services/achievement_scan.py): in-memory scan
    markers so a delayed scan neither misses nor repeats achievements.

and starts three loops:

  process_achievements    every RETROACHIEVEMENTS_INTERVAL minutes
                          -> src/achievements.py (achievement + mastery posts)
  process_daily_overview  daily at DAILY_OVERVIEW_TIME in DAILY_OVERVIEW_TIMEZONE
                          -> src/daily_overview.py
  process_presence        every PRESENCE_INTERVAL minutes, one user per tick
                          -> src/presence.py (the bot's "Playing ..." status)

Plus two one-off startup jobs: check_setup (logs bad channel IDs or an empty
user list) and preload_presence_cache (fills games.json before the first
presence tick). Each loop catches and logs its own errors, so one failure
never stops a loop.
"""

import asyncio
from datetime import time
from zoneinfo import ZoneInfo

from discord.ext import commands, tasks

from config.config import (
    ACHIEVEMENTS_CHANNEL_ID,
    DAILY_OVERVIEW_CHANNEL_ID,
    MASTERY_CHANNEL_ID,
    PRESENCE_INTERVAL,
    RETROACHIEVEMENTS_INTERVAL,
    TASK_START_DELAY,
    api_key,
    api_username,
    users,
)
from services.achievement_scan import AchievementScanState
from services.api_cache import ApiCache
from services.ra_client import RetroAchievementsClient
from src.achievements import process_achievements
from src.daily_overview import process_daily_overview
from src.presence import (
    load_presence_cache,
    process_presence,
    refresh_presence_cache_for_user,
    save_presence_cache,
)
from utils.custom_logger import logger
from utils.datetime import delay_until_next_interval

# Optional settings. Note: these are read as one group, so if config.py lacks
# any one of them, all of them use the defaults below.
try:
    from config.config import (
        DAILY_OVERVIEW_EXCLUSIVE_WINDOW_MINUTES,
        DAILY_OVERVIEW_TIME,
        DAILY_OVERVIEW_TIMEZONE,
        RA_CONNECT_TIMEOUT_SECONDS,
        RA_MAX_TRANSIENT_RETRIES,
        RA_RATE_LIMIT_COOLDOWN_SECONDS,
        RA_REQUEST_GAP_SECONDS,
        RA_REQUEST_TIMEOUT_SECONDS,
        RA_SECONDARY_MODE,
        RA_TRANSIENT_RETRY_DELAY_SECONDS,
        secondary_api_key,
        secondary_api_username,
    )
except ImportError:
    DAILY_OVERVIEW_EXCLUSIVE_WINDOW_MINUTES = 30
    DAILY_OVERVIEW_TIME = "00:00"
    DAILY_OVERVIEW_TIMEZONE = "America/New_York"
    RA_CONNECT_TIMEOUT_SECONDS = 5
    RA_MAX_TRANSIENT_RETRIES = 1
    RA_RATE_LIMIT_COOLDOWN_SECONDS = 60
    RA_REQUEST_GAP_SECONDS = 1.0
    RA_REQUEST_TIMEOUT_SECONDS = 20
    RA_SECONDARY_MODE = "fallback"
    RA_TRANSIENT_RETRY_DELAY_SECONDS = 3
    secondary_api_key = ""
    secondary_api_username = ""


def daily_schedule_time(value: str, timezone_name: str) -> time:
    """Turns "HH:MM" plus a timezone name into the time the daily loop runs at.

    The time carries its timezone, so discord.py keeps it at the same local
    wall-clock time across daylight-saving changes.
    """
    try:
        hour, minute = (int(part) for part in value.split(":", 1))
        return time(hour=hour, minute=minute, tzinfo=ZoneInfo(timezone_name))
    except (TypeError, ValueError) as error:
        raise ValueError("DAILY_OVERVIEW_TIME must use HH:MM 24-hour format.") from error


DAILY_SCHEDULE_TIME = daily_schedule_time(DAILY_OVERVIEW_TIME, DAILY_OVERVIEW_TIMEZONE)

# Setting name -> configured channel ID. Kept by name so errors can say which
# setting in config.py is wrong.
CHANNEL_SETTINGS = {
    "ACHIEVEMENTS_CHANNEL_ID": ACHIEVEMENTS_CHANNEL_ID,
    "MASTERY_CHANNEL_ID": MASTERY_CHANNEL_ID,
    "DAILY_OVERVIEW_CHANNEL_ID": DAILY_OVERVIEW_CHANNEL_ID,
}


def resolve_channel(bot, setting_name: str):
    """
    Looks up a configured channel. Accepts IDs written as numbers or as text.
    Logs a clear error naming the setting when the channel can't be found,
    and returns None in that case.
    """
    channel_id = CHANNEL_SETTINGS[setting_name]
    try:
        channel = bot.get_channel(int(channel_id))
    except (TypeError, ValueError):
        channel = None
    if channel is None:
        logger.error(
            f"Channel not found for {setting_name} ({channel_id!r}). Check the ID in "
            f"config.py and that the bot can see that channel."
        )
    return channel


def build_api_client() -> RetroAchievementsClient:
    """Creates the one RetroAchievements client every feature shares.

    The secondary credential is only passed on when RA_SECONDARY_MODE is
    "fallback"; any other value disables it.
    """
    use_secondary = RA_SECONDARY_MODE == "fallback"
    return RetroAchievementsClient(
        api_username,
        api_key,
        secondary_username=secondary_api_username if use_secondary else "",
        secondary_api_key=secondary_api_key if use_secondary else "",
        request_gap_seconds=RA_REQUEST_GAP_SECONDS,
        connect_timeout_seconds=RA_CONNECT_TIMEOUT_SECONDS,
        request_timeout_seconds=RA_REQUEST_TIMEOUT_SECONDS,
        transient_retry_delay_seconds=RA_TRANSIENT_RETRY_DELAY_SECONDS,
        max_transient_retries=RA_MAX_TRANSIENT_RETRIES,
        rate_limit_cooldown_seconds=RA_RATE_LIMIT_COOLDOWN_SECONDS,
        daily_window_start=DAILY_OVERVIEW_TIME,
        daily_window_timezone=DAILY_OVERVIEW_TIMEZONE,
        daily_window_minutes=DAILY_OVERVIEW_EXCLUSIVE_WINDOW_MINUTES,
    )


class TasksCog(commands.Cog):
    """Owns the shared client, caches and scan state, and runs every task loop."""

    def __init__(self, bot: commands.Bot, start_delay: dict = None) -> None:
        self.bot = bot
        # Task name -> True to wait for the first scheduled slot (TASK_START_DELAY).
        self.start_delay = start_delay or {}
        self.api_client = build_api_client()
        self.api_cache = ApiCache()
        self.achievement_scan_state = AchievementScanState(RETROACHIEVEMENTS_INTERVAL)
        self.users = users
        # Presence refreshes one user per tick, round-robin; this is whose turn it is.
        self.current_user_index = 0

        self.process_achievements.start()
        self.process_daily_overview.start()
        # The daily loop only fires at its scheduled time. Without a start
        # delay, also run one overview right away.
        if not self.start_delay.get("process_daily_overview", False):
            self.bot.loop.create_task(self.run_daily_overview())

        # Presence waits for this preload before its first tick (see before_process_presence).
        self.presence_preload_task = self.bot.loop.create_task(self.preload_presence_cache())
        self.process_presence.start()
        self.bot.loop.create_task(self.check_setup())

    # --- Startup jobs ---------------------------------------------------------

    async def check_setup(self):
        """Logs configuration problems once at startup instead of failing quietly later."""
        await self.bot.wait_until_ready()
        for setting_name in CHANNEL_SETTINGS:
            resolve_channel(self.bot, setting_name)
        if not self.users:
            logger.warning("No users configured in config.py; there is nothing to track.")

    async def preload_presence_cache(self):
        """Refreshes every user's recently played games into games.json once at startup.

        Requests go through the shared client (request_type "startup"), so
        they are paced like everything else instead of bursting.
        """
        await self.bot.wait_until_ready()
        cache = load_presence_cache()
        for user in self.users:
            try:
                cache = await refresh_presence_cache_for_user(
                    user,
                    self.api_client,
                    cache,
                    request_type="startup",
                )
                save_presence_cache(cache)
            except Exception as error:
                logger.error(f"Error preloading presence cache for user {user}: {error}")
        logger.info("Finished preloading presence cache.")

    # --- Achievements and masteries -------------------------------------------

    @tasks.loop(minutes=RETROACHIEVEMENTS_INTERVAL)
    async def process_achievements(self):
        """Scans every user for new achievements and posts them (and any masteries)."""
        achievements_channel = resolve_channel(self.bot, "ACHIEVEMENTS_CHANNEL_ID")
        mastery_channel = resolve_channel(self.bot, "MASTERY_CHANNEL_ID")
        try:
            await process_achievements(
                self.users,
                self.api_client,
                achievements_channel,
                mastery_channel,
                self.achievement_scan_state,
                self.api_cache,
            )
        except Exception as error:
            logger.error(f"Error processing achievements: {error}")

    @process_achievements.before_loop
    async def before_process_achievements(self):
        await self.bot.wait_until_ready()
        if self.start_delay.get("process_achievements", False):
            delay = delay_until_next_interval("retro")
            logger.info(f"Waiting {delay} seconds for Achievements task to start")
            await asyncio.sleep(delay)

    # --- Daily overview -------------------------------------------------------

    @tasks.loop(time=DAILY_SCHEDULE_TIME)
    async def process_daily_overview(self):
        await self.run_daily_overview()

    async def run_daily_overview(self):
        """Posts one summary embed per user who earned something in the last 24 hours."""
        await self.bot.wait_until_ready()
        channel = resolve_channel(self.bot, "DAILY_OVERVIEW_CHANNEL_ID")
        if channel is None:
            return
        try:
            await process_daily_overview(self.users, self.api_client, channel)
        except Exception as error:
            logger.error(f"Error processing daily overview: {error}")

    @process_daily_overview.before_loop
    async def before_process_daily_overview(self):
        await self.bot.wait_until_ready()

    # --- Presence -------------------------------------------------------------

    @tasks.loop(minutes=PRESENCE_INTERVAL)
    async def process_presence(self):
        """Refreshes the next user's recent games and sets the bot's status from games.json."""
        if not self.users:
            return
        try:
            user = self.users[self.current_user_index]
            await process_presence(self.bot, user, self.api_client)
            self.current_user_index = (self.current_user_index + 1) % len(self.users)
        except Exception as error:
            logger.error(f"Error processing presence: {error}")

    @process_presence.before_loop
    async def before_process_presence(self):
        await self.bot.wait_until_ready()
        if self.presence_preload_task:
            await self.presence_preload_task
        if self.start_delay.get("process_presence", False):
            delay = delay_until_next_interval("presence")
            logger.info(f"Waiting {delay} seconds for Presence task to start")
            await asyncio.sleep(delay)

    def cog_unload(self):
        """Stops the loops and closes the client's HTTP sessions."""
        self.process_achievements.cancel()
        self.process_daily_overview.cancel()
        self.process_presence.cancel()
        self.api_client.close()


async def setup(bot):
    """discord.py extension entry point, called by bot.load_extension("cogs.tasks")."""
    await bot.add_cog(TasksCog(bot, start_delay=TASK_START_DELAY))
