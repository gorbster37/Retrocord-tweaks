"""The Achievement model: one earned achievement, as the recent-achievements
and achievements-between endpoints return it."""

from datetime import datetime
from zoneinfo import ZoneInfo

from config.config import BASE_URL
from utils.consoles import CONSOLE_NAME_MAP
from utils.formatting import RA_DATETIME_FORMAT, format_points
from utils.settings import optional_setting

DAILY_OVERVIEW_TIMEZONE = optional_setting("DAILY_OVERVIEW_TIMEZONE", "America/New_York")


class Achievement:
    """
    One achievement a user earned. Missing fields become "N/A" (0 for
    TrueRatio). Image and page paths from the API are turned into full URLs.
    """

    def __init__(self, data: dict):
        self.achievement_id = data.get('AchievementID', "N/A")
        self.author = data.get('Author', "N/A")
        self.badge_name = data.get('BadgeName', "N/A")
        self.badge_url = f"{BASE_URL}{data.get('BadgeURL', '')}"
        self.console_name = data.get('ConsoleName', "N/A")
        self.cumul_score = data.get('CumulScore', "N/A")
        # When it was earned, in UTC, as RetroAchievements sends it ("2026-09-07 12:10:00").
        self.date = data.get('Date', "N/A")
        # The same moment for embed footers, in DAILY_OVERVIEW_TIMEZONE.
        self.date_local = self.format_date(self.date) if self.date != "N/A" else "N/A"
        self.description = data.get('Description', "N/A")
        self.game_icon = f"{BASE_URL}{data.get('GameIcon', '')}"
        self.game_id = data.get('GameID', "N/A")
        self.game_title = data.get('GameTitle', "N/A")
        self.game_url = f"{BASE_URL}{data.get('GameURL', '')}"
        self.mode = "Hardcore" if data.get('HardcoreMode', 0) == 1 else "Softcore"
        self.points = data.get('Points', "N/A")
        # RetroPoints ("TrueRatio" in the API): points weighted by rarity.
        self.retropoints = data.get('TrueRatio', 0)
        self.retropoints_format = format_points(self.retropoints)
        self.title = data.get('Title', "N/A")
        # "missable", "progression", "win_condition", or empty.
        self.type = data.get('Type', "N/A")
        self.url = f"{BASE_URL}/achievement/{self.achievement_id}" if self.achievement_id != "N/A" else "N/A"

    def format_date(self, date: str) -> str:
        """Converts a UTC RetroAchievements timestamp to "dd/mm/yy HH:MM:SS" local time."""
        return (
            datetime.strptime(date, RA_DATETIME_FORMAT)
            .replace(tzinfo=ZoneInfo("UTC"))
            .astimezone(ZoneInfo(DAILY_OVERVIEW_TIMEZONE))
            .strftime("%d/%m/%y %H:%M:%S")
        )

    def remap_console_name(self) -> str:
        """Returns the console's short name ("GBA"), or the full name if it has none."""
        return CONSOLE_NAME_MAP.get(self.console_name, self.console_name)
