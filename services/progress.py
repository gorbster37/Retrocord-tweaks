"""Completion progress models: every game a user has progress in
(API_GetUserCompletionProgress), used for the mastery count."""

from datetime import datetime
from zoneinfo import ZoneInfo

from utils.formatting import RA_ISO_DATETIME_FORMAT
from utils.settings import optional_setting

DAILY_OVERVIEW_TIMEZONE = optional_setting("DAILY_OVERVIEW_TIMEZONE", "America/New_York")


class Progress:
    """
    A user's completion progress across all games: `count` results returned,
    `total` games the user has progress in, and one Result per game.
    """

    def __init__(self, data):
        self.count = data.get('Count')
        self.total = data.get('Total')
        self.results = [Result(result) for result in data.get('Results', [])]

    def __str__(self):
        results_str = ', '.join(str(result) for result in self.results)
        return f"""Count: {self.count}, Total: {self.total}, Results: [{results_str}]"""

    def count_mastered(self):
        """How many games the user has mastered."""
        return sum(1 for result in self.results if result.highest_award_kind == 'mastered')


class Result:
    """One game in a user's completion progress, with the user's highest award for it."""

    def __init__(self, data):
        self.game_id = data.get('GameID')
        self.title = data.get('Title')
        self.image_icon = data.get('ImageIcon')
        self.console_id = data.get('ConsoleID')
        self.console_name = data.get('ConsoleName')
        self.max_possible = data.get('MaxPossible')
        self.num_awarded = data.get('NumAwarded')
        self.num_awarded_hardcore = data.get('NumAwardedHardcore')
        self.most_recent_awarded_date = data.get('MostRecentAwardedDate')
        # For example "mastered", "completed", "beaten-hardcore"; None if no award.
        self.highest_award_kind = data.get('HighestAwardKind')
        self.highest_award_date = data.get('HighestAwardDate')
        self.highest_award_date_format = self.format_date(self.highest_award_date)

    def __str__(self):
        return (f"GameID: {self.game_id}, Title: {self.title}, ImageIcon: {self.image_icon}, "
                f"ConsoleID: {self.console_id}, ConsoleName: {self.console_name}, MaxPossible: {self.max_possible}, "
                f"NumAwarded: {self.num_awarded}, NumAwardedHardcore: {self.num_awarded_hardcore}, "
                f"MostRecentAwardedDate: {self.most_recent_awarded_date}, HighestAwardKind: {self.highest_award_kind}, "
                f"HighestAwardDate: {self.highest_award_date}")

    def format_date(self, date: str) -> str:
        """Converts an ISO award timestamp to "dd/mm/yy at HH:MM:SS" local time (None stays None)."""
        if date is None:
            return None
        return (
            datetime.strptime(date, RA_ISO_DATETIME_FORMAT)
            .astimezone(ZoneInfo(DAILY_OVERVIEW_TIMEZONE))
            .strftime("%d/%m/%y at %H:%M:%S")
        )
