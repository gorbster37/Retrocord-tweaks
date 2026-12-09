"""Game models: a game with the user's progress, and a game's unlock distribution."""

from config.config import BASE_URL
from utils.consoles import CONSOLE_NAME_MAP
from utils.datetime import calculate_time_difference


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
        self.total_points = data.get('points_total', "N/A")
        self.updated = data.get('Updated', "N/A")
        self.url = f"{BASE_URL}/game/{self.id}" if self.id != "N/A" else "N/A"
        # For example "100.00%", which means the user mastered the game.
        self.user_completion_hardcore = data.get('UserCompletionHardcore', "N/A")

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

    def is_completed(self) -> bool:
        """True if the user has earned every achievement in hardcore (a mastery)."""
        return self.user_completion_hardcore == "100.00%"

    def remap_console_name(self) -> str:
        """Returns the console's short name ("GBA"), or the full name if it has none."""
        return CONSOLE_NAME_MAP.get(self.console_name, self.console_name)

    def days_since_last_achievement(self) -> str:
        """
        How long the mastery took: the time between the user's first and last
        hardcore unlock in this game, as readable text ("2 days and 3 hours").
        """
        if dates := [
            achievement_data.get('DateEarnedHardcore')
            for achievement_data in self.achievements.values()
            if achievement_data.get('DateEarnedHardcore')
        ]:
            earliest, latest = min(dates), max(dates)
            return calculate_time_difference(earliest, latest)
        else:
            return "No hardcore achievements earned"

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
    The bot requests hardcore unlocks only, so the count at the highest key is
    the number of players who mastered the game.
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
