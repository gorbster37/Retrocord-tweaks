"""The bot's Discord presence: "Playing <game> (<console>) | User: <user>".

The process_presence loop in cogs/tasks.py calls process_presence() every
PRESENCE_INTERVAL minutes for one tracked user at a time, round-robin. Each
call:

  1. refreshes that user's recently played games into games.json (games
     played within PRESENCE_ACTIVE_WINDOW_DAYS; a user with none is removed);
  2. picks a game at random from the 5 most recently played games of all
     users in games.json, avoiding the user shown last time when possible;
  3. sets it as the bot's status.

games.json (in the data folder) looks like:

    {"users": {"<user>": [{"game_id": "...", "title": "...",
                           "platform": "<console short name>",
                           "last_played": "YYYY-MM-DD HH:MM:SS"}, ...]}}

load_presence_cache() also reads the two older layouts and converts them.
"""

import json
import random
from datetime import datetime, timedelta

import discord

from services.api import get_user_recently_played_games
from services.ra_client import RetroAchievementsClient
from utils.consoles import CONSOLE_NAME_MAP
from utils.custom_logger import logger
from utils.formatting import RA_DATETIME_FORMAT
from utils.paths import GAMES_FILE
from utils.settings import optional_setting

PRESENCE_ACTIVE_WINDOW_DAYS = optional_setting("PRESENCE_ACTIVE_WINDOW_DAYS", 3)
PRESENCE_RECENT_GAMES_COUNT = optional_setting("PRESENCE_RECENT_GAMES_COUNT", 2)

# LastPlayed timestamps use RetroAchievements' usual format.
LAST_PLAYED_FORMAT = RA_DATETIME_FORMAT
# The status is picked from this many of the most recently played games.
PRESENCE_CANDIDATE_COUNT = 5

# The user whose game was shown last, so the next pick can show someone else.
_last_presence_user = None


# --- games.json -----------------------------------------------------------------


def load_presence_cache():
    """Reads games.json, converting older layouts. Missing or broken: starts fresh."""
    try:
        with open(GAMES_FILE, 'r') as f:
            cache = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        logger.warning("games.json not found or corrupted, starting fresh.")
        return {"users": {}}

    if "users" in cache:
        return {"users": _normalize_users_cache(cache.get("users", {}))}
    return {"users": _convert_games_keyed_cache(cache)}


def _normalize_users_cache(users_cache):
    """
    Current layout: user -> list of games. An older version stored one game
    per user as a dict; that becomes a one-item list.
    """
    normalized = {}
    for cached_user, user_games in users_cache.items():
        if isinstance(user_games, list):
            normalized[cached_user] = user_games
        elif isinstance(user_games, dict):
            normalized[cached_user] = [{
                "game_id": user_games.get("game_id"),
                "title": user_games.get("title"),
                "platform": user_games.get("platform"),
                "last_played": user_games.get("last_played")
            }]
    return normalized


def _convert_games_keyed_cache(cache):
    """
    Oldest layout: game ID -> {"user", "title", "platform"}, without a
    last-played time. Converted to user -> games; such games aren't shown
    until the user's next refresh adds a last-played time.
    """
    users_cache = {}
    for game_id, game_data in cache.items():
        cached_user = game_data.get("user")
        if cached_user:
            users_cache.setdefault(cached_user, []).append({
                "game_id": str(game_id),
                "title": game_data.get("title"),
                "platform": game_data.get("platform"),
                "last_played": None
            })
    return users_cache


def save_presence_cache(cache):
    """Writes games.json."""
    with open(GAMES_FILE, 'w') as f:
        json.dump(cache, f, indent=4)


# --- Recently played games ------------------------------------------------------


def parse_last_played(last_played, user=None):
    """Parses a LastPlayed timestamp; None if empty or invalid (invalid ones are logged)."""
    if not last_played:
        return None
    try:
        return datetime.strptime(last_played, LAST_PLAYED_FORMAT)
    except ValueError:
        user_text = f" for user {user}" if user else ""
        logger.warning(f"Invalid LastPlayed value{user_text}: {last_played}")
        return None


def is_recent(last_played, cutoff):
    """True if the game was played at or after cutoff."""
    played_at = parse_last_played(last_played)
    return played_at is not None and played_at >= cutoff


def recent_cutoff():
    """The oldest last-played time (UTC, naive) that still counts as recent."""
    return datetime.utcnow() - timedelta(days=PRESENCE_ACTIVE_WINDOW_DAYS)


def format_game(game):
    """Turns a recently-played-games API entry into a games.json entry."""
    console_name = game.get("ConsoleName", "N/A")
    return {
        "game_id": str(game.get("GameID", "N/A")),
        "title": game.get("Title", "N/A"),
        "platform": CONSOLE_NAME_MAP.get(console_name, console_name),
        "last_played": game.get("LastPlayed")
    }


def update_user_games(cache, user, recent_games, cutoff):
    """Replaces the user's games in the cache with their recent ones (removes the user if none)."""
    games_for_user = [
        format_game(game)
        for game in recent_games
        if is_recent(game.get("LastPlayed"), cutoff)
    ]

    users_cache = cache.setdefault("users", {})
    if games_for_user:
        users_cache[user] = games_for_user
        logger.info(f"Found {len(games_for_user)} recently played games for user {user}")
    else:
        users_cache.pop(user, None)
        logger.info(f"No games played within {PRESENCE_ACTIVE_WINDOW_DAYS} days for user {user}")
    return cache


async def refresh_presence_cache_for_user(user, client: RetroAchievementsClient, cache=None, request_type="presence"):
    """
    Fetches the user's recently played games and updates them in `cache`
    (games.json's contents, loaded if not given). Returns the cache; the
    caller saves it.
    """
    cutoff = recent_cutoff()
    user_recent_games = await get_user_recently_played_games(
        client,
        user,
        PRESENCE_RECENT_GAMES_COUNT,
        request_type=request_type,
    )
    return update_user_games(cache or load_presence_cache(), user, user_recent_games, cutoff)


def get_recent_presence_games(cache):
    """The most recently played games across all users, newest first, as (user, game) pairs."""
    cutoff = recent_cutoff()
    active_games = [
        (cached_user, game_data)
        for cached_user, user_games in cache.get("users", {}).items()
        for game_data in user_games
        if is_recent(game_data.get("last_played"), cutoff)
    ]
    active_games.sort(
        key=lambda item: parse_last_played(item[1].get("last_played")) or datetime.min,
        reverse=True
    )
    return active_games[:PRESENCE_CANDIDATE_COUNT]


# --- Setting the status ---------------------------------------------------------


def pick_presence_game(recent_games):
    """
    Picks one (user, game) pair at random, skipping the user shown last time
    unless they are the only one with recent games.
    """
    if _last_presence_user is not None:
        other_users_games = [
            (game_user, game_data) for game_user, game_data in recent_games
            if game_user != _last_presence_user
        ]
        if other_users_games:
            recent_games = other_users_games
    # Vary the displayed game while keeping the most recently active games eligible.
    return random.choice(recent_games)


async def process_presence(bot, user, client: RetroAchievementsClient):
    """Refreshes one user's recent games, then sets the bot's status (see module docstring).

    Errors are logged, not raised.
    """
    global _last_presence_user
    try:
        games = await refresh_presence_cache_for_user(user, client)
        recent_games = get_recent_presence_games(games)

        # Nobody played anything recently: keep the current status.
        if not recent_games:
            save_presence_cache(games)
            return

        game_user, game_data = pick_presence_game(recent_games)
        game_title = game_data.get("title")
        game_platform = game_data.get("platform")
        _last_presence_user = game_user

        save_presence_cache(games)

        await bot.change_presence(activity=discord.Game(name=f"{game_title} ({game_platform}) | User: {game_user}"))
        logger.info(
            f"Setting rich presence to {game_title} ({game_platform}) for user {game_user}; "
            f"refreshed user {user}"
        )

    except Exception as e:
        logger.error(f'Error processing user {user}: {e}')
