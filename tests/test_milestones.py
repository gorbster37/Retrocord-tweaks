"""Mastery and finished ("beaten") posts, in hardcore and softcore."""

import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from services.achievement import Achievement
from services.achievement_scan import AchievementScanState
from services.api_cache import ApiCache
from services.game import Game

GOLD = 0xF5C542
SILVER = 0xC7CED6


def preload_empty_emoji(test):
    import utils.emoji

    patcher = mock.patch.object(utils.emoji, "_mappings", {})
    patcher.start()
    test.addCleanup(patcher.stop)


def game_achievement(achievement_id, type_=None, softcore=None, hardcore=None):
    data = {"ID": achievement_id, "Title": f"Achievement {achievement_id}", "NumAwardedHardcore": 5,
            "Type": type_}
    if softcore:
        data["DateEarned"] = softcore
    if hardcore:
        data["DateEarnedHardcore"] = hardcore
        data.setdefault("DateEarned", hardcore)
    return data


def make_game(achievements, softcore="0.00%", hardcore="0.00%", game_id=1, title="Test Game"):
    earned = [a for a in achievements if a.get("DateEarned")]
    earned_hardcore = [a for a in achievements if a.get("DateEarnedHardcore")]
    return {
        "ID": game_id,
        "Title": title,
        "ConsoleName": "Game Boy Advance",
        "ImageIcon": "/Images/1.png",
        "NumAchievements": len(achievements),
        "NumAwardedToUser": len(earned),
        "NumAwardedToUserHardcore": len(earned_hardcore),
        "NumDistinctPlayersHardcore": 1000,
        "NumDistinctPlayersCasual": 1000,
        "UserCompletion": softcore,
        "UserCompletionHardcore": hardcore,
        "Achievements": {str(a["ID"]): a for a in achievements},
    }


def recent(achievement_id, date, hardcore, game_id=1, title="Test Game"):
    return Achievement({
        "AchievementID": achievement_id, "Title": f"Achievement {achievement_id}", "Date": date,
        "HardcoreMode": 1 if hardcore else 0, "Points": 10, "TrueRatio": 20,
        "GameID": game_id, "GameTitle": title, "Description": "Do the thing",
    })


class GameMilestoneTests(unittest.TestCase):
    """Which unlock finished or mastered a game, worked out from the game data alone."""

    def test_hardcore_mastery_unlock_is_the_last_hardcore_unlock(self):
        game = Game(make_game([
            game_achievement(1, hardcore="2026-12-01 10:00:00"),
            game_achievement(2, hardcore="2026-12-09 22:00:00"),
        ], softcore="100.00%", hardcore="100.00%"))
        self.assertEqual(game.mastery_unlock(hardcore=True), (2, "2026-12-09 22:00:00"))
        self.assertIsNone(game.mastery_unlock(hardcore=False))

    def test_softcore_mastery_unlock(self):
        game = Game(make_game([
            game_achievement(1, hardcore="2026-12-01 10:00:00"),
            game_achievement(2, softcore="2026-12-09 22:00:00"),
        ], softcore="100.00%", hardcore="50.00%"))
        self.assertEqual(game.mastery_unlock(hardcore=False), (2, "2026-12-09 22:00:00"))
        self.assertIsNone(game.mastery_unlock(hardcore=True))

    def test_unfinished_game_has_no_mastery(self):
        game = Game(make_game([game_achievement(1, softcore="2026-12-01 10:00:00"), game_achievement(2)],
                              softcore="50.00%"))
        self.assertIsNone(game.mastery_unlock(hardcore=False))

    def test_finishing_unlock_is_the_win_condition_after_all_progression(self):
        game = Game(make_game([
            game_achievement(1, "progression", softcore="2026-12-01 10:00:00"),
            game_achievement(2, "progression", softcore="2026-12-02 10:00:00"),
            game_achievement(3, "win_condition", softcore="2026-12-03 10:00:00"),
            game_achievement(4),
        ], softcore="75.00%"))
        self.assertEqual(game.finishing_unlock(hardcore=False), (3, "2026-12-03 10:00:00"))
        self.assertIsNone(game.finishing_unlock(hardcore=True))

    def test_last_progression_finishes_when_the_win_came_earlier(self):
        game = Game(make_game([
            game_achievement(1, "progression", softcore="2026-12-01 10:00:00"),
            game_achievement(2, "win_condition", softcore="2026-12-02 10:00:00"),
            game_achievement(3, "progression", softcore="2026-12-05 10:00:00"),
        ], softcore="100.00%"))
        self.assertEqual(game.finishing_unlock(hardcore=False), (3, "2026-12-05 10:00:00"))

    def test_not_finished_while_progression_is_missing(self):
        game = Game(make_game([
            game_achievement(1, "progression"),
            game_achievement(2, "win_condition", softcore="2026-12-02 10:00:00"),
        ], softcore="50.00%"))
        self.assertIsNone(game.finishing_unlock(hardcore=False))

    def test_total_points_adds_up_the_achievements(self):
        achievements = [game_achievement(1), game_achievement(2)]
        achievements[0]["Points"], achievements[1]["Points"] = 25, 10
        self.assertEqual(Game(make_game(achievements)).total_points, 35)

    def test_game_without_progression_or_win_achievements_cannot_be_finished(self):
        game = Game(make_game([game_achievement(1, "missable", softcore="2026-12-01 10:00:00")],
                              softcore="100.00%"))
        self.assertIsNone(game.finishing_unlock(hardcore=False))


class DetectMilestonesTests(unittest.TestCase):
    """A milestone counts only when this scan's new unlocks caused it."""

    def detect(self, game_data, new):
        from src.achievements import detect_milestones

        return [(m.kind, m.hardcore, m.achievement_id) for m in detect_milestones(Game(game_data), new)]

    def test_softcore_finish_and_mastery_from_one_unlock(self):
        game = make_game([
            game_achievement(1, "progression", softcore="2026-12-01 10:00:00"),
            game_achievement(2, "win_condition", softcore="2026-12-09 22:00:00"),
        ], softcore="100.00%")
        new = [recent(2, "2026-12-09 22:00:00", hardcore=False)]
        self.assertEqual(self.detect(game, new), [("finished", False, 2), ("mastered", False, 2)])

    def test_hardcore_finish_and_mastery(self):
        game = make_game([
            game_achievement(1, "progression", hardcore="2026-12-01 10:00:00"),
            game_achievement(2, "win_condition", hardcore="2026-12-09 22:00:00"),
        ], softcore="100.00%", hardcore="100.00%")
        new = [recent(2, "2026-12-09 22:00:00", hardcore=True)]
        self.assertEqual(self.detect(game, new), [("finished", True, 2), ("mastered", True, 2)])

    def test_hardcore_replay_of_a_softcore_game_does_not_repost_softcore_milestones(self):
        # Finished and completed in softcore last week; now one hardcore unlock.
        game = make_game([
            game_achievement(1, "progression", softcore="2026-12-01 10:00:00", hardcore="2026-12-09 22:00:00"),
            game_achievement(2, "win_condition", softcore="2026-12-02 10:00:00"),
        ], softcore="100.00%", hardcore="50.00%")
        game["Achievements"]["1"]["DateEarned"] = "2026-12-01 10:00:00"
        new = [recent(1, "2026-12-09 22:00:00", hardcore=True)]
        self.assertEqual(self.detect(game, new), [])

    def test_ordinary_unlock_is_no_milestone(self):
        game = make_game([
            game_achievement(1, "progression", softcore="2026-12-09 22:00:00"),
            game_achievement(2, "win_condition"),
        ], softcore="50.00%")
        self.assertEqual(self.detect(game, [recent(1, "2026-12-09 22:00:00", hardcore=False)]), [])


class FakeChannel:
    def __init__(self):
        self.sent = []

    async def send(self, embed=None):
        self.sent.append(embed)


AWARDS = {"MasteryAwardsCount": 5, "CompletionAwardsCount": 3,
          "BeatenHardcoreAwardsCount": 7, "BeatenSoftcoreAwardsCount": 12}


class MilestoneScanTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        preload_empty_emoji(self)

    async def scan(self, games, new_achievements):
        from src import achievements as module

        client = mock.Mock()
        client.wait_for_request_window = mock.AsyncMock()
        scan_state = AchievementScanState(interval_minutes=5)
        scan_state.now = lambda: datetime(2026, 12, 9, 22, 1, tzinfo=timezone.utc)
        distribution = mock.Mock()
        distribution.get_highest_unlock.return_value = 50
        self.achievements_channel, self.mastery_channel = FakeChannel(), FakeChannel()
        self.awards = mock.AsyncMock(return_value=AWARDS)
        self.distribution = mock.AsyncMock(return_value=distribution)
        patches = [
            mock.patch.object(module, "get_user_recent_achievements",
                              mock.AsyncMock(return_value=new_achievements)),
            mock.patch.object(module, "get_user_profile", mock.AsyncMock(return_value=mock.Mock(
                user_pic_unique="https://example.invalid/pic.png", user_url="https://example.invalid/u"))),
            mock.patch.object(module, "get_game_info_and_user_progress",
                              mock.AsyncMock(side_effect=lambda client, game_id, *a, **k: Game(games[game_id]))),
            mock.patch.object(module, "get_user_awards", self.awards, create=True),
            mock.patch.object(module, "get_achievement_distribution", self.distribution),
            mock.patch.object(module, "get_discord_color", return_value=0x123456),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        await module.process_achievements(["player"], client, self.achievements_channel,
                                          self.mastery_channel, scan_state, mock.Mock())

    def finishing_game(self, hardcore):
        dates = {"hardcore": "2026-12-09 22:00:00"} if hardcore else {"softcore": "2026-12-09 22:00:00"}
        early = {"hardcore": "2026-12-01 10:00:00"} if hardcore else {"softcore": "2026-12-01 10:00:00"}
        return make_game([
            game_achievement(1, "progression", **early),
            game_achievement(2, "win_condition", **dates),
        ], softcore="100.00%", hardcore="100.00%" if hardcore else "0.00%")

    async def test_softcore_finish_then_mastery(self):
        await self.scan({1: self.finishing_game(hardcore=False)},
                        [recent(2, "2026-12-09 22:00:00", hardcore=False)])

        self.assertEqual(self.achievements_channel.sent, [], "the finished post replaces the normal one")
        finished, mastered = self.mastery_channel.sent
        self.assertEqual(finished.author.name, "Game Finished")
        self.assertIn("Softcore • 12th game finished", finished.description)
        self.assertEqual(finished.color.value, SILVER)
        self.assertEqual(finished.title, "Achievement 2")

        self.assertEqual(mastered.author.name, "Game Mastered")
        self.assertIn("'s **3rd** mastery!", mastered.description)
        self.assertNotIn("hardcore", mastered.description)
        self.assertNotIn("Mastered in", mastered.description)
        self.assertEqual(mastered.color.value, GOLD)
        self.assertIn("Mastery achieved on Dec 9, 2026 · 5:00 PM", mastered.footer.text)

        self.awards.assert_awaited_once()
        self.assertEqual(self.distribution.await_args.kwargs.get("hardcore"), False)

    async def test_hardcore_finish_then_mastery(self):
        await self.scan({1: self.finishing_game(hardcore=True)},
                        [recent(2, "2026-12-09 22:00:00", hardcore=True)])

        finished, mastered = self.mastery_channel.sent
        self.assertEqual(finished.author.name, "Game Finished")
        self.assertIn("Hardcore • 7th game finished", finished.description)
        self.assertEqual(finished.color.value, SILVER)
        self.assertEqual(mastered.author.name, "Hardcore Mastered")
        self.assertIn("'s **5th** hardcore mastery!", mastered.description)
        self.assertEqual(mastered.color.value, GOLD)
        self.assertEqual(self.distribution.await_args.kwargs.get("hardcore"), True)

    async def test_ordinary_unlock_makes_no_extra_calls(self):
        game = make_game([
            game_achievement(1, "progression", softcore="2026-12-09 22:00:00"),
            game_achievement(2, "win_condition"),
        ], softcore="50.00%")
        await self.scan({1: game}, [recent(1, "2026-12-09 22:00:00", hardcore=False)])

        self.assertEqual(len(self.achievements_channel.sent), 1)
        self.assertEqual(self.achievements_channel.sent[0].author.name, "Achievement unlocked")
        self.assertEqual(self.achievements_channel.sent[0].color.value, 0x123456)
        self.assertEqual(self.mastery_channel.sent, [])
        self.awards.assert_not_awaited()
        self.distribution.assert_not_awaited()

    async def test_two_masteries_in_one_scan_are_numbered_in_order(self):
        games = {
            1: make_game([game_achievement(1, hardcore="2026-12-09 21:58:00")],
                         softcore="100.00%", hardcore="100.00%"),
            2: make_game([game_achievement(9, hardcore="2026-12-09 21:59:00")],
                         softcore="100.00%", hardcore="100.00%", game_id=2, title="Other Game"),
        }
        await self.scan(games, [recent(1, "2026-12-09 21:58:00", True),
                                recent(9, "2026-12-09 21:59:00", True, game_id=2, title="Other Game")])

        first, second = self.mastery_channel.sent
        self.assertIn("Test Game", first.description)
        self.assertIn("'s **4th** hardcore mastery!", first.description)
        self.assertIn("'s **5th** hardcore mastery!", second.description)
        self.awards.assert_awaited_once()


class DistributionCacheModeTests(unittest.TestCase):
    def test_softcore_and_hardcore_distributions_are_cached_apart(self):
        with tempfile.TemporaryDirectory() as temp_directory:
            path = Path(temp_directory) / "api_cache.json"
            cache = ApiCache(str(path))
            cache.set_distribution(42, {"10": 720})
            cache.set_distribution(42, {"10": 142}, hardcore=False)

            reloaded = ApiCache(str(path))
            self.assertEqual(reloaded.get_distribution(42), {"10": 720})
            self.assertEqual(reloaded.get_distribution(42, hardcore=True), {"10": 720})
            self.assertEqual(reloaded.get_distribution(42, hardcore=False), {"10": 142})


class UserAwardsApiTests(unittest.IsolatedAsyncioTestCase):
    async def test_get_user_awards_requests_the_awards_endpoint(self):
        from services import api

        client = mock.Mock()
        client.get = mock.AsyncMock(return_value=AWARDS)
        result = await api.get_user_awards(client, "player", request_type="achievement")

        client.get.assert_awaited_once_with("API_GetUserAwards.php", {"u": "player"}, request_type="achievement")
        self.assertEqual(result, AWARDS)

    async def test_softcore_distribution_uses_h_0(self):
        from services import api

        client = mock.Mock()
        client.get = mock.AsyncMock(return_value={"1": 3})
        cache = mock.Mock()
        cache.get_distribution.return_value = None
        await api.get_achievement_distribution(client, cache, 7, request_type="achievement", hardcore=False)

        self.assertEqual(client.get.await_args.args[1]["h"], "0")
        cache.set_distribution.assert_called_once_with(7, {"1": 3}, hardcore=False)


if __name__ == "__main__":
    unittest.main()
