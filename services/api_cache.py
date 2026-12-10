"""Small JSON cache for broadly static RetroAchievements responses.

Currently holds only achievement distributions (mastery rarity), each kept for
24 hours, in API_CACHE_FILE (api_cache.json in the data folder):

    {"version": 1,
     "achievement_distribution": {
         "<game id>": {"fetched_at": "<ISO time, UTC>", "data": {...}},
         "<game id>:softcore": {...}}}

Hardcore distributions use the plain game ID (as before softcore masteries
existed), softcore ones the ID plus ":softcore".

A missing or unreadable file just means an empty cache. Writes go to a .tmp
file first and then replace the real file, so a crash mid-write can't leave
it half written. Expired entries are pruned on every write.
"""

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from typing import Optional

from utils.paths import API_CACHE_FILE


class ApiCache:
    def __init__(self, path=API_CACHE_FILE, distribution_ttl_hours: int = 24) -> None:
        self.path = Path(path)
        self.distribution_ttl = timedelta(hours=distribution_ttl_hours)
        # The file's contents, read on first use and kept in memory after that.
        self._data: Optional[dict] = None

    @staticmethod
    def _distribution_key(game_id: int, hardcore: bool) -> str:
        return str(game_id) if hardcore else f"{game_id}:softcore"

    def get_distribution(self, game_id: int, hardcore: bool = True) -> Optional[dict]:
        """The cached distribution for a game and mode, or None if missing or expired."""
        data = self._load()
        entry = data["achievement_distribution"].get(self._distribution_key(game_id, hardcore))
        if not entry:
            return None
        fetched_at = self._fetched_at(entry)
        if fetched_at is None:
            return None
        if datetime.now(timezone.utc) - fetched_at > self.distribution_ttl:
            return None
        return entry.get("data")

    def set_distribution(self, game_id: int, distribution: dict, hardcore: bool = True) -> None:
        """Stores a game's distribution for a mode, prunes expired entries and saves the file."""
        data = self._load()
        data["achievement_distribution"][self._distribution_key(game_id, hardcore)] = {
            "fetched_at": datetime.now(timezone.utc).isoformat(),
            "data": distribution,
        }
        self._prune_distributions(data)
        self._save(data)

    def _load(self) -> dict:
        """Reads the cache file once; anything missing or unexpected starts an empty cache."""
        if self._data is not None:
            return self._data
        try:
            with self.path.open("r", encoding="utf-8") as cache_file:
                data = json.load(cache_file)
            if data.get("version") != 1 or not isinstance(
                data.get("achievement_distribution"), dict
            ):
                raise ValueError("Unsupported cache shape")
        except (FileNotFoundError, OSError, ValueError, json.JSONDecodeError):
            data = {"version": 1, "achievement_distribution": {}}
        self._data = data
        return data

    def _prune_distributions(self, data: dict) -> None:
        """Drops expired entries and entries without a readable fetched_at."""
        now = datetime.now(timezone.utc)
        entries = data["achievement_distribution"]
        expired_keys = []
        for game_id, entry in entries.items():
            fetched_at = self._fetched_at(entry)
            if fetched_at is None or now - fetched_at > self.distribution_ttl:
                expired_keys.append(game_id)
        for game_id in expired_keys:
            entries.pop(game_id, None)

    @staticmethod
    def _fetched_at(entry) -> Optional[datetime]:
        """When an entry was fetched, or None if the entry doesn't say."""
        try:
            return datetime.fromisoformat(entry["fetched_at"])
        except (KeyError, TypeError, ValueError):
            return None

    def _save(self, data: dict) -> None:
        """Writes the cache atomically (temp file, then replace)."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = self.path.with_suffix(f"{self.path.suffix}.tmp")
        with temp_path.open("w", encoding="utf-8") as cache_file:
            json.dump(data, cache_file, separators=(",", ":"))
        temp_path.replace(self.path)
