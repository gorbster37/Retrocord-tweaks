import os
import tempfile
import unittest
from datetime import datetime, timezone
from unittest import mock

from services.achievement import Achievement
from services.achievement_scan import AchievementScanState
from services.game import Game
from services.progress import Progress


def preload_empty_emoji(test):
    """Newer code loads emoji.json once via utils.emoji; give it an empty mapping."""
    try:
        import utils.emoji
    except ImportError:
        return
    patcher = mock.patch.object(utils.emoji, "_mappings", {})
    patcher.start()
    test.addCleanup(patcher.stop)


class FakeChannel:
    """Records sent embeds. Fails the first `failures` sends."""

    def __init__(self, failures=0):
        self.sent = []
        self.failures = failures

    async def send(self, embed=None):
        if self.failures:
            self.failures -= 1
            raise RuntimeError("Discord is having a moment")
        self.sent.append(embed)


ACHIEVEMENT = {
    "AchievementID": 101,
    "Title": "Last One",
    "Date": "2026-09-07 12:10:00",
    "HardcoreMode": 1,
    "Points": 10,
    "TrueRatio": 20,
    "GameID": 1,
    "GameTitle": "Test Game",
}

GAME = {
    "ID": 1,
    "Title": "Test Game",
    "ConsoleName": "Game Boy Advance",
    "NumAchievements": 1,
    "NumAwardedToUserHardcore": 1,
    "NumAwardedToUser": 1,
    "NumDistinctPlayersHardcore": 100,
    "UserCompletionHardcore": "100.00%",
    "Achievements": {"101": {"ID": 101, "Title": "Last One", "NumAwardedHardcore": 5,
                             "DateEarnedHardcore": "2026-09-07 12:10:00"}},
}

PROGRESS = {"Count": 1, "Total": 1, "Results": [{
    "GameID": 1,
    "Title": "Test Game",
    "HighestAwardKind": "mastered",
    "HighestAwardDate": "2026-09-07T12:10:00+00:00",
}]}


class ProcessAchievementsSendTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        # Older code reads emoji.json from the working directory.
        self.previous_cwd = os.getcwd()
        self.temp = tempfile.TemporaryDirectory()
        os.chdir(self.temp.name)
        with open("emoji.json", "w") as f:
            f.write("{}")
        preload_empty_emoji(self)

    def tearDown(self):
        os.chdir(self.previous_cwd)
        self.temp.cleanup()

    async def run_scans(self, achievements_channel, mastery_channel, scans):
        from src import achievements as module

        client = mock.Mock()
        client.wait_for_request_window = mock.AsyncMock()
        scan_state = AchievementScanState(interval_minutes=30)
        scan_state.now = lambda: datetime(2026, 9, 7, 12, 30, tzinfo=timezone.utc)
        distribution = mock.Mock()
        distribution.get_highest_unlock.return_value = 5
        patches = [
            mock.patch.object(module, "get_user_recent_achievements",
                              mock.AsyncMock(side_effect=lambda *a, **k: [Achievement(ACHIEVEMENT)])),
            mock.patch.object(module, "get_user_profile", mock.AsyncMock(return_value=mock.Mock(
                user_pic_unique="https://example.invalid/pic.png",
                user_url="https://example.invalid/user"))),
            mock.patch.object(module, "get_game_info_and_user_progress",
                              mock.AsyncMock(side_effect=lambda *a, **k: Game(GAME))),
            mock.patch.object(module, "get_user_completion_progress",
                              mock.AsyncMock(side_effect=lambda *a, **k: Progress(PROGRESS))),
            mock.patch.object(module, "get_achievement_distribution",
                              mock.AsyncMock(return_value=distribution)),
            mock.patch.object(module, "get_discord_color", return_value=0),
        ]
        if hasattr(module, "EMOJI_FILE"):
            patches.append(mock.patch.object(module, "EMOJI_FILE", os.path.join(self.temp.name, "emoji.json")))
        for patch in patches:
            patch.start()
        try:
            for _ in range(scans):
                await module.process_achievements(
                    ["player"], client, achievements_channel, mastery_channel,
                    scan_state, mock.Mock(),
                )
        finally:
            for patch in patches:
                patch.stop()
        return scan_state

    async def test_failed_mastery_post_does_not_repeat_the_achievement_post(self):
        achievements_channel = FakeChannel()
        mastery_channel = FakeChannel(failures=1)

        await self.run_scans(achievements_channel, mastery_channel, scans=2)

        # First scan: achievement posted, mastery fails. Second scan retries:
        # only the mastery is sent, the achievement is not posted again.
        self.assertEqual(len(achievements_channel.sent), 1)
        self.assertEqual(len(mastery_channel.sent), 1)

    async def test_failed_achievement_post_is_retried(self):
        achievements_channel = FakeChannel(failures=1)
        mastery_channel = FakeChannel()

        await self.run_scans(achievements_channel, mastery_channel, scans=2)

        self.assertEqual(len(achievements_channel.sent), 1)
        self.assertEqual(len(mastery_channel.sent), 1)

    async def test_missing_channel_is_logged_and_does_not_block_the_other(self):
        achievements_channel = FakeChannel()

        await self.run_scans(achievements_channel, None, scans=1)

        self.assertEqual(len(achievements_channel.sent), 1)


class ScanStatePostedTests(unittest.TestCase):
    def test_posted_keys_are_forgotten_after_a_successful_scan(self):
        state = AchievementScanState(interval_minutes=30)
        state.mark_posted("player", ("achievement", 1, "2026-09-07 12:00:00"))

        self.assertTrue(state.was_posted("player", ("achievement", 1, "2026-09-07 12:00:00")))
        self.assertFalse(state.was_posted("other", ("achievement", 1, "2026-09-07 12:00:00")))

        state.mark_successful({"player": datetime(2026, 9, 7, 12, 30, tzinfo=timezone.utc)})

        self.assertFalse(state.was_posted("player", ("achievement", 1, "2026-09-07 12:00:00")))


class ChannelAndUsersTests(unittest.IsolatedAsyncioTestCase):
    def test_channel_ids_work_as_numbers_or_text(self):
        from cogs import tasks

        channel = object()
        bot = mock.Mock()
        bot.get_channel.side_effect = lambda channel_id: channel if channel_id == 123 else None

        for configured in (123, "123"):
            with mock.patch.dict(tasks.CHANNEL_SETTINGS, {"ACHIEVEMENTS_CHANNEL_ID": configured}):
                self.assertIs(tasks.resolve_channel(bot, "ACHIEVEMENTS_CHANNEL_ID"), channel)

    def test_missing_channel_logs_the_setting_name(self):
        from cogs import tasks

        bot = mock.Mock()
        bot.get_channel.return_value = None

        for configured in ("", "456"):
            with mock.patch.dict(tasks.CHANNEL_SETTINGS, {"MASTERY_CHANNEL_ID": configured}), \
                    mock.patch.object(tasks, "logger") as logger:
                self.assertIsNone(tasks.resolve_channel(bot, "MASTERY_CHANNEL_ID"))
            self.assertIn("MASTERY_CHANNEL_ID", logger.error.call_args.args[0])

    async def test_presence_skips_quietly_with_no_users(self):
        from cogs import tasks

        cog = mock.Mock(users=[], current_user_index=0)
        with mock.patch.object(tasks, "process_presence", mock.AsyncMock()) as process, \
                mock.patch.object(tasks, "logger") as logger:
            await tasks.TasksCog.process_presence.coro(cog)

        process.assert_not_awaited()
        logger.error.assert_not_called()
