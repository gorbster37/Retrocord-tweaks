"""Small formatting helpers and date formats shared by the models and embeds."""

# Most RetroAchievements endpoints send UTC timestamps like "2026-09-07 12:10:00".
RA_DATETIME_FORMAT = "%Y-%m-%d %H:%M:%S"

# The completion-progress endpoint sends ISO timestamps like "2026-09-07T12:10:00+00:00".
RA_ISO_DATETIME_FORMAT = "%Y-%m-%dT%H:%M:%S%z"


def format_points(points: int) -> str:
    """
    Formats a points total for display, with a dot as the thousands separator
    from 10,000 up: 9999 -> "9999", 12345 -> "12.345".
    """
    return format(points, ",").replace(",", ".") if points >= 10000 else str(points)
