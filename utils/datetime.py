"""Date and time helpers: task start delays, the daily range, and readable durations."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from config.config import PRESENCE_INTERVAL, RETROACHIEVEMENTS_INTERVAL
from utils.formatting import RA_DATETIME_FORMAT
from utils.settings import optional_setting

DAILY_OVERVIEW_TIMEZONE = optional_setting("DAILY_OVERVIEW_TIMEZONE", "America/New_York")


def get_rolling_epoch_range(timezone_name=DAILY_OVERVIEW_TIMEZONE, end_time=None):
    """
    Returns the Daily Overview's time range: the 24 hours up to now (or up to
    end_time), as (start, end) Unix timestamps. Computed once per overview run,
    so every user gets the same range.
    """
    timezone = ZoneInfo(timezone_name)
    end = end_time.astimezone(timezone) if end_time else datetime.now(timezone)
    start = end - timedelta(hours=24)
    return int(start.timestamp()), int(end.timestamp())


def get_now_and_yesterday_epoch():
    """Backward-compatible name for get_rolling_epoch_range(). (Currently unused.)"""
    return get_rolling_epoch_range()


def delay_until_next_interval(interval_type):
    """
    Seconds from now until the task's next aligned start, used when
    TASK_START_DELAY asks a task to wait instead of running at startup.

    interval_type "retro" uses RETROACHIEVEMENTS_INTERVAL; anything else uses
    PRESENCE_INTERVAL. Starts line up with multiples of the interval within the
    hour (a 30-minute interval starts at :00 or :30); an interval of 60 minutes
    or more starts at the next full hour.
    """
    now = datetime.now()
    interval = RETROACHIEVEMENTS_INTERVAL if interval_type == 'retro' else PRESENCE_INTERVAL
    next_start_minute = (now.minute // interval + 1) * interval
    if next_start_minute < 60:
        next_start = now.replace(minute=next_start_minute, second=0, microsecond=0)
    else:
        next_start = now.replace(hour=(now.hour + 1) % 24, minute=0, second=0, microsecond=0)
        if next_start < now:  # 23:xx rolled over to 00:00 today; move it to tomorrow
            next_start += timedelta(days=1)
    return round((next_start - now).total_seconds())


def delay_until_next_midnight():
    """Seconds from now until the next local midnight. (Currently unused.)"""
    now = datetime.now()
    next_midnight = datetime.combine(now + timedelta(days=1), datetime.min.time())
    return round((next_midnight - now).total_seconds())


def format_time_units(years, months, days, hours, minutes):
    """Returns the non-zero units as text, for example ["2 days", "1 hour"]."""
    time_units = []
    for amount, unit in (
        (years, "year"),
        (months, "month"),
        (days, "day"),
        (hours, "hour"),
        (minutes, "minute"),
    ):
        if amount > 0:
            time_units.append(f"{amount} {unit}{'s' if amount > 1 else ''}")
    return time_units


def ordinal(n):
    """Returns the number with its English ordinal suffix: 1 -> "1st", 12 -> "12th"."""
    suffix = ['th', 'st', 'nd', 'rd', 'th'][min(n % 10, 4)]
    if 11 <= (n % 100) <= 13:
        suffix = 'th'
    return str(n) + suffix


def calculate_time_difference(earliest_date_str: str, latest_date_str: str) -> str:
    """
    Returns the time between two RetroAchievements timestamps as readable text,
    for example "1 month, 3 days and 2 hours". Months count as 30 days and
    years as 12 months; seconds are dropped.
    """
    earliest_date = datetime.strptime(earliest_date_str, RA_DATETIME_FORMAT)
    latest_date = datetime.strptime(latest_date_str, RA_DATETIME_FORMAT)

    total_seconds = int((latest_date - earliest_date).total_seconds())
    minutes, _ = divmod(total_seconds, 60)
    hours, minutes = divmod(minutes, 60)
    days, hours = divmod(hours, 24)
    months, days = divmod(days, 30)
    years, months = divmod(months, 12)

    time_units = format_time_units(years, months, days, hours, minutes)

    if len(time_units) > 1:
        last = time_units.pop()
        return ', '.join(time_units) + ' and ' + last
    elif time_units:
        return time_units[0]
    else:
        return '0 minutes'
