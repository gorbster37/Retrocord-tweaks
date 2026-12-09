"""In-memory state that makes delayed achievement scans safe.

RetroAchievements only returns achievements from the last N minutes, and a
scan can run late (a rate-limit cooldown, the Daily Overview window, a failed
scan). So for each tracked user this keeps:

  - a scan marker: when that user's last successful scan started. The next
    scan looks back far enough to cover everything since then (plus a safety
    buffer) and then drops anything at or before the marker, so nothing is
    missed and nothing is posted twice.
  - the posts already sent since that marker. If one Discord post fails, the
    whole scan is retried next time; posts that already went out are skipped.

Nothing here is saved to disk. After a restart the first scan uses the normal
interval, so an occasional duplicate post after a restart is possible (and
accepted).
"""

from datetime import datetime, timezone
from math import ceil
from typing import Dict, Hashable, Iterable, List, Set

from utils.formatting import RA_DATETIME_FORMAT


class AchievementScanState:
    def __init__(self, interval_minutes: int, safety_buffer_minutes: int = 1) -> None:
        self.interval_minutes = interval_minutes
        self.safety_buffer_minutes = safety_buffer_minutes
        # User -> start time of their last successful scan (the scan marker).
        self._last_successful_scan_at: Dict[str, datetime] = {}
        # Posts sent since each user's last successful scan. If a later post
        # fails, the scan is retried, and these are skipped instead of resent.
        self._posted: Dict[str, Set[Hashable]] = {}

    def lookback_minutes(self, user: str, started_at: datetime) -> int:
        """
        How many minutes of recent achievements to request: the normal
        interval, or the time since the user's last successful scan plus the
        safety buffer when that is longer.
        """
        marker = self._last_successful_scan_at.get(user)
        if marker is None:
            return self.interval_minutes
        elapsed_minutes = (started_at - marker).total_seconds() / 60
        return max(
            self.interval_minutes,
            ceil(elapsed_minutes) + self.safety_buffer_minutes,
        )

    def filter_new(self, user: str, achievements: Iterable[object]) -> List[object]:
        """Keeps only achievements earned after the user's scan marker (all, if none yet)."""
        marker = self._last_successful_scan_at.get(user)
        if marker is None:
            return list(achievements)
        return [
            achievement
            for achievement in achievements
            if self._achievement_time(achievement) > marker
        ]

    def mark_successful(self, markers: Dict[str, datetime]) -> None:
        """Moves each given user's scan marker forward, once all their posts went out."""
        self._last_successful_scan_at.update(markers)
        # The new marker already excludes everything posted before it.
        for user in markers:
            self._posted.pop(user, None)

    def was_posted(self, user: str, key: Hashable) -> bool:
        """True if this post (see src/achievements.py for the keys) already went out."""
        return key in self._posted.get(user, ())

    def mark_posted(self, user: str, key: Hashable) -> None:
        """Records that a post went out, so a retried scan skips it."""
        self._posted.setdefault(user, set()).add(key)

    @staticmethod
    def now() -> datetime:
        """The current time in UTC. A method so tests can replace the clock."""
        return datetime.now(timezone.utc)

    @staticmethod
    def _achievement_time(achievement: object) -> datetime:
        """When an achievement was earned, as an aware UTC datetime."""
        value = getattr(achievement, "date")
        return datetime.strptime(value, RA_DATETIME_FORMAT).replace(
            tzinfo=timezone.utc
        )
