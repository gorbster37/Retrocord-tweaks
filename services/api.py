"""One async function per RetroAchievements endpoint the bot uses.

Each function sends its request through the shared RetroAchievementsClient
(services/ra_client.py), which adds the credentials and handles pacing,
retries and rate limits, then wraps the JSON in a model class.

request_type says which feature is asking: "achievement", "daily",
"presence" or "startup". The client uses it to give the Daily Overview its
exclusive window (only "daily" requests may start during it).

API reference: https://api-docs.retroachievements.org/
"""

from typing import List

from services.achievement import Achievement
from services.api_cache import ApiCache
from services.game import Game, UnlockDistribution
from services.profile import Profile
from services.ra_client import RetroAchievementsClient
from utils.custom_logger import logger


async def get_user_recent_achievements(
    client: RetroAchievementsClient,
    username: str,
    minutes: int,
    *,
    request_type: str,
) -> List[Achievement]:
    """Achievements the user earned in the last `minutes` minutes."""
    data = await client.get(
        "API_GetUserRecentAchievements.php",
        {"u": username, "m": minutes},
        request_type=request_type,
    )
    return [Achievement(item) for item in data]


async def get_achievements_earned_between(
    client: RetroAchievementsClient,
    username: str,
    start_epoch: int,
    end_epoch: int,
    *,
    request_type: str,
) -> List[Achievement]:
    """Achievements the user earned between two Unix timestamps."""
    data = await client.get(
        "API_GetAchievementsEarnedBetween.php",
        {"u": username, "f": start_epoch, "t": end_epoch},
        request_type=request_type,
    )
    return [Achievement(item) for item in data]


async def get_game_info_and_user_progress(
    client: RetroAchievementsClient,
    game_id: int,
    username: str,
    *,
    request_type: str,
) -> Game:
    """A game's details plus the user's progress in it (counts, completion, unlock dates)."""
    data = await client.get(
        "API_GetGameInfoAndUserProgress.php",
        {"u": username, "g": game_id},
        request_type=request_type,
    )
    return Game(data)


async def get_user_profile(
    client: RetroAchievementsClient, username: str, *, request_type: str
) -> Profile:
    """The user's profile: avatar and point totals."""
    data = await client.get(
        "API_GetUserProfile.php", {"u": username}, request_type=request_type
    )
    return Profile(data)


async def get_user_recently_played_games(
    client: RetroAchievementsClient,
    username: str,
    count: int,
    *,
    request_type: str,
) -> list:
    """The user's `count` most recently played games, as raw dicts (with LastPlayed)."""
    return await client.get(
        "API_GetUserRecentlyPlayedGames.php",
        {"u": username, "c": count},
        request_type=request_type,
    )


async def get_achievement_distribution(
    client: RetroAchievementsClient,
    cache: ApiCache,
    game_id: int,
    *,
    request_type: str,
    hardcore: bool = True,
) -> UnlockDistribution:
    """
    How many players unlocked how many of the game's achievements, counting
    core achievements only (f=3). Used for the mastery rarity line. Served
    from the 24-hour JSON cache when possible.

    hardcore=True asks for hardcore unlocks (h=1). hardcore=False sends h=0,
    which the API docs call "all unlocks" but which returns softcore unlocks
    only (checked Dec 2026: 142 players at 60/60 with h=0, 720 with h=1).
    """
    cached = cache.get_distribution(game_id, hardcore=hardcore)
    if cached is not None:
        logger.debug("Using cached achievement distribution for game %s", game_id)
        return UnlockDistribution(cached)
    data = await client.get(
        "API_GetAchievementDistribution.php",
        {"i": game_id, "h": "1" if hardcore else "0", "f": "3"},
        request_type=request_type,
    )
    cache.set_distribution(game_id, data, hardcore=hardcore)
    return UnlockDistribution(data)


async def get_user_awards(
    client: RetroAchievementsClient, username: str, *, request_type: str
) -> dict:
    """
    The user's site awards. Used for the totals in milestone posts:
    MasteryAwardsCount (hardcore masteries), CompletionAwardsCount (softcore
    masteries), BeatenHardcoreAwardsCount and BeatenSoftcoreAwardsCount
    (finished games). The totals include awards the user hid on their profile.
    """
    return await client.get(
        "API_GetUserAwards.php", {"u": username}, request_type=request_type
    )
