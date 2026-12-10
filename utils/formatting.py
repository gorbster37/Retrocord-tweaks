"""Small formatting helpers and date formats shared by the models and embeds."""

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from utils.settings import optional_setting

# Most RetroAchievements endpoints send UTC timestamps like "2026-09-07 12:10:00".
RA_DATETIME_FORMAT = "%Y-%m-%d %H:%M:%S"

# The completion-progress endpoint sends ISO timestamps like "2026-09-07T12:10:00+00:00".
RA_ISO_DATETIME_FORMAT = "%Y-%m-%dT%H:%M:%S%z"


# English month abbreviations, so the output doesn't depend on the Pi's locale.
MONTH_ABBREVIATIONS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun",
                       "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def display_timezone_setting() -> str:
    """
    The timezone embed dates are shown in: DISPLAY_TIMEZONE, else
    DAILY_OVERVIEW_TIMEZONE, else America/New_York.
    """
    return optional_setting("DISPLAY_TIMEZONE", None) or optional_setting(
        "DAILY_OVERVIEW_TIMEZONE", "America/New_York"
    )


DISPLAY_TIMEZONE = display_timezone_setting()


def format_display_datetime(moment: datetime, timezone_name: str = DISPLAY_TIMEZONE) -> str:
    """
    Formats a moment for embed footers in the display timezone, for example
    "Dec 9, 2026 · 10:59 PM": month name (so day and month can't be mixed
    up), 12-hour clock, no seconds, no leading zeros. Naive datetimes are
    taken as UTC, like the RetroAchievements timestamps.

    Day and hour are built here rather than with strftime's %-d / %-I,
    which don't work on every platform.
    """
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    local = moment.astimezone(ZoneInfo(timezone_name))
    hour = local.hour % 12 or 12
    am_pm = "AM" if local.hour < 12 else "PM"
    month = MONTH_ABBREVIATIONS[local.month - 1]
    return f"{month} {local.day}, {local.year} · {hour}:{local.minute:02d} {am_pm}"


def format_points(points: int) -> str:
    """
    Formats a points total for display, with a dot as the thousands separator
    from 10,000 up: 9999 -> "9999", 12345 -> "12.345".
    """
    return format(points, ",").replace(",", ".") if points >= 10000 else str(points)
