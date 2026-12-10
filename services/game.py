"""Game models: a game with the user's progress, and a game's unlock distribution."""

from typing import NamedTuple, Optional

from config.config import BASE_URL
from utils.consoles import CONSOLE_NAME_MAP
from utils.datetime import calculate_time_difference


class Unlock(NamedTuple):
    """One of the user's unlocks in a game: which achievement, and when (UTC, "2026-09-07 12:10:00")."""

    achievement_id: int
    earned_at: str


COMPLETE = "100.00%"


def _date_field(hardcore: bool) -> str:
    """The per-achievement unlock date for a mode (DateEarned also covers hardcore unlocks)."""
    return 'DateEarnedHardcore' if hardcore else 'DateEarned'


class Game:
    """
    A game and, when fetched with API_GetGameInfoAndUserProgress, the user's
    progress in it (counts earned, completion, and per-achievement unlock
    dates). Missing fields become "N/A".
    """

    def __init__(self, data: dict):
        self.achievement_set_version_hash = data.get('achievement_set_version_hash', "N/A")
        # Achievement data dicts keyed by achievement ID (titles are not unique
        # within a game). The API sends them as an object keyed by ID; a list
        # is accepted too.
        self.achievements = {}
        achievements_data = data.get('Achievements') or {}
        if isinstance(achievements_data, dict):
            achievements_data = achievements_data.values()
        for achievement_data in achievements_data:
            achievement_id = achievement_data.get('ID')
            if achievement_id is not None:
                self.achievements[int(achievement_id)] = achievement_data
        self.console_id = data.get('ConsoleID', "N/A")
        self.console_name = data.get('ConsoleName', "N/A")
        self.developer = data.get('Developer', "N/A")
        self.flags = data.get('Flags', "N/A")
        self.forum_topic_id = data.get('ForumTopicID', "N/A")
        self.genre = data.get('Genre', "N/A")
        self.guideurl = data.get('GuideURL', "No guide available")
        self.id = data.get('ID', "N/A")
        self.image_boxart = f"{BASE_URL}{data.get('ImageBoxArt', '')}"
        self.image_icon = f"{BASE_URL}{data.get('ImageIcon', '')}"
        self.image_ingame = f"{BASE_URL}{data.get('ImageIngame', '')}"
        self.image_title = data.get('ImageTitle', "N/A")
        self.isfinal = data.get('IsFinal', "N/A")
        self.parent_game_id = data.get('ParentGameID', "N/A")
        self.publisher = data.get('Publisher', "N/A")
        self.released = data.get('Released', "N/A")
        self.richpresence = data.get('RichPresencePatch', "N/A")
        self.title = data.get('Title', "N/A")
        self.total_achievements = data.get('NumAchievements', "N/A")
        # How many of the game's achievements this user has earned.
        self.total_achievements_earned_hardcore = data.get('NumAwardedToUserHardcore', "N/A")
        self.total_achievements_earned_softcore = data.get('NumAwardedToUser', "N/A")
        # How many players have played the game.
        self.total_players_hardcore = data.get('NumDistinctPlayersHardcore', "N/A")
        self.total_players_softcore = data.get('NumDistinctPlayersCasual', "N/A")
        # The API doesn't send a points total for this endpoint, so add up the
        # achievements' points ("N/A" without achievement data).
        self.total_points = data.get('points_total') or (
            sum(achievement.get('Points', 0) for achievement in self.achievements.values())
            if self.achievements else "N/A"
        )
        self.updated = data.get('Updated', "N/A")
        self.url = f"{BASE_URL}/game/{self.id}" if self.id != "N/A" else "N/A"
        # For example "100.00%": every achievement earned in hardcore (a mastery) ...
        self.user_completion_hardcore = data.get('UserCompletionHardcore', "N/A")
        # ... or in any mode (softcore and hardcore unlocks together).
        self.user_completion_softcore = data.get('UserCompletion', "N/A")

    def get_achievement(self, achievement_id) -> dict:
        """
        Looks up one of this game's achievements by its ID (int or text).

        Returns:
            dict: The achievement data, or an empty dict if the ID is unknown.
        """
        try:
            return self.achievements.get(int(achievement_id), {})
        except (TypeError, ValueError):
            return {}

    def _unlocks(self, hardcore: bool, achievements=None) -> list:
        """The user's unlocks in this mode (of the given achievement dicts, or all)."""
        field = _date_field(hardcore)
        return [
            Unlock(int(data['ID']), data[field])
            for data in (self.achievements.values() if achievements is None else achievements)
            if data.get(field)
        ]

    def mastery_unlock(self, hardcore: bool) -> Optional[Unlock]:
        """
        The unlock that mastered the game in this mode (the last one), or None.

        Hardcore: every achievement earned in hardcore. Softcore: every
        achievement earned, but not all in hardcore (RetroAchievements calls
        this "Completed"; the bot posts it as "Game Mastered").
        """
        if hardcore:
            mastered = self.user_completion_hardcore == COMPLETE
        else:
            mastered = (self.user_completion_softcore == COMPLETE
                        and self.user_completion_hardcore != COMPLETE)
        unlocks = self._unlocks(hardcore)
        if not mastered or not unlocks:
            return None
        return max(unlocks, key=lambda unlock: unlock.earned_at)

    def finishing_unlock(self, hardcore: bool) -> Optional[Unlock]:
        """
        The unlock that finished ("beat") the game in this mode, or None.

        RetroAchievements counts a game as beaten once every "progression"
        achievement and at least one "win_condition" achievement is earned.
        The finishing unlock is whichever came last of: the last progression
        unlock and the first win-condition unlock. Games with neither type
        can't be finished.
        """
        progression = [data for data in self.achievements.values() if data.get('Type') == 'progression']
        wins = [data for data in self.achievements.values() if data.get('Type') == 'win_condition']
        if not progression and not wins:
            return None
        progression_unlocks = self._unlocks(hardcore, progression)
        win_unlocks = self._unlocks(hardcore, wins)
        if len(progression_unlocks) < len(progression) or (wins and not win_unlocks):
            return None
        required = progression_unlocks
        if win_unlocks:
            required = required + [min(win_unlocks, key=lambda unlock: unlock.earned_at)]
        return max(required, key=lambda unlock: unlock.earned_at)

    def unlock_dates_match(self, achievement_id) -> bool:
        """True if this achievement's softcore and hardcore unlock dates are the same (unlocked once, in hardcore)."""
        data = self.get_achievement(achievement_id)
        return bool(data.get('DateEarnedHardcore')) and data.get('DateEarned') == data.get('DateEarnedHardcore')

    def remap_console_name(self) -> str:
        """Returns the console's short name ("GBA"), or the full name if it has none."""
        return CONSOLE_NAME_MAP.get(self.console_name, self.console_name)

    def days_since_last_achievement(self, hardcore: bool = True) -> str:
        """
        How long the mastery took: the time between the user's first and last
        unlock in this game in this mode, as readable text ("2 days and 3 hours").
        """
        if dates := [unlock.earned_at for unlock in self._unlocks(hardcore)]:
            earliest, latest = min(dates), max(dates)
            return calculate_time_difference(earliest, latest)
        else:
            return f"No {'hardcore' if hardcore else 'softcore'} achievements earned"

    def calculate_total_true_ratio(self) -> str:
        """
        The game's total RetroPoints (sum of every achievement's TrueRatio),
        always with a dot as the thousands separator ("1.234").
        """
        total_true_ratio = sum(achievement_data.get('TrueRatio', 0) for achievement_data in self.achievements.values())
        return f"{total_true_ratio:,}".replace(',', '.')


class UnlockDistribution:
    """
    A game's achievement distribution (API_GetAchievementDistribution): for
    each number of achievements, how many players have unlocked exactly that
    many. Keys are counts as text, for example {"1": 500, ..., "40": 12}.
    Requested per mode (hardcore or softcore unlocks), so the count at the
    highest key is the number of players who mastered the game in that mode.
    """

    def __init__(self, data):
        self.data = data

    def get_highest_unlock(self):
        """
        Returns the player count at the highest achievement count that has
        any players (the number of masteries), or None if every count is 0.
        """
        highest_first = sorted(self.data, key=int, reverse=True)
        highest_unlock_key = next((key for key in highest_first if self.data[key] != 0), None)
        return self.data[highest_unlock_key] if highest_unlock_key is not None else None
