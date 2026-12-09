import os
import tempfile
import unittest
from unittest import mock

from services.achievement import Achievement
from services.game import Game


def preload_empty_emoji(test):
    """Newer code loads emoji.json once via utils.emoji; give it an empty mapping."""
    try:
        import utils.emoji
    except ImportError:
        return
    patcher = mock.patch.object(utils.emoji, "_mappings", {})
    patcher.start()
    test.addCleanup(patcher.stop)


def game_data(achievements):
    return {
        "ID": 1,
        "Title": "Test Game",
        "ConsoleName": "Game Boy Advance",
        "NumAchievements": 2,
        "NumAwardedToUserHardcore": 2,
        "NumAwardedToUser": 2,
        "NumDistinctPlayersHardcore": 200,
        "Achievements": achievements,
    }


# Two achievements with the same title, as the API returns them (keyed by ID).
DUPLICATE_TITLES = {
    "101": {"ID": 101, "Title": "Collector", "NumAwardedHardcore": 150,
            "TrueRatio": 10, "DateEarnedHardcore": "2026-09-07 12:00:00"},
    "102": {"ID": 102, "Title": "Collector", "NumAwardedHardcore": 20,
            "TrueRatio": 50, "DateEarnedHardcore": "2026-09-07 13:00:00"},
}


class GameAchievementsTests(unittest.TestCase):
    def test_duplicate_titles_are_both_kept(self):
        game = Game(game_data(DUPLICATE_TITLES))

        self.assertEqual(len(game.achievements), 2)
        self.assertEqual(game.get_achievement(101)["NumAwardedHardcore"], 150)
        self.assertEqual(game.get_achievement(102)["NumAwardedHardcore"], 20)

    def test_lookup_accepts_string_ids(self):
        game = Game(game_data(DUPLICATE_TITLES))

        self.assertEqual(game.get_achievement("102")["ID"], 102)

    def test_unknown_id_returns_empty_dict(self):
        game = Game(game_data(DUPLICATE_TITLES))

        self.assertEqual(game.get_achievement(999), {})
        self.assertEqual(game.get_achievement("N/A"), {})

    def test_game_without_achievements(self):
        for empty in ({}, [], None):
            self.assertEqual(Game(game_data(empty)).achievements, {})

    def test_totals_include_duplicate_titles(self):
        game = Game(game_data(DUPLICATE_TITLES))

        self.assertEqual(game.calculate_total_true_ratio(), "60")
        self.assertNotEqual(game.days_since_last_achievement(), "No hardcore achievements earned")


class AchievementEmbedTests(unittest.TestCase):
    def setUp(self):
        # The embed code reads emoji.json from the working directory.
        self.previous_cwd = os.getcwd()
        self.temp_directory = tempfile.TemporaryDirectory()
        os.chdir(self.temp_directory.name)
        with open("emoji.json", "w") as f:
            f.write("{}")
        from src import achievements as module
        if hasattr(module, "EMOJI_FILE"):
            patcher = mock.patch.object(module, "EMOJI_FILE", os.path.join(self.temp_directory.name, "emoji.json"))
            patcher.start()
            self.addCleanup(patcher.stop)
        preload_empty_emoji(self)

    def tearDown(self):
        os.chdir(self.previous_cwd)
        self.temp_directory.cleanup()

    def test_embed_uses_the_unlock_count_of_the_right_achievement(self):
        from src import achievements as module

        game = Game(game_data(DUPLICATE_TITLES))
        achievement = Achievement({
            "AchievementID": 101,
            "Title": "Collector",
            "Date": "2026-09-07 12:00:00",
            "HardcoreMode": 1,
            "Points": 10,
            "TrueRatio": 10,
        })
        profile = mock.Mock(user_pic_unique="https://example.invalid/pic.png")

        with mock.patch.object(module, "get_discord_color", return_value=0):
            v1 = module.create_achievement_embed_v1(game, "player", achievement, profile, 1, 1)
            v2 = module.create_achievement_embed_v2(game, "player", achievement, profile, 1, 1)

        # Achievement 101 was unlocked by 150 of 200 players (75%). Keyed by
        # title, it was overwritten by achievement 102 (20 players, 10%).
        self.assertIn("**150** out of **200** players (**75.00%**)", v1.description)
        self.assertEqual(v2.fields[0].value, "75.0%")

    def test_embed_survives_an_unknown_achievement(self):
        from src import achievements as module

        game = Game(game_data(DUPLICATE_TITLES))
        achievement = Achievement({
            "AchievementID": 999,
            "Title": "New",
            "Date": "2026-09-07 13:00:00",
            "HardcoreMode": 1,
            "Points": 5,
        })
        profile = mock.Mock(user_pic_unique="https://example.invalid/pic.png")

        with mock.patch.object(module, "get_discord_color", return_value=0):
            embed = module.create_achievement_embed_v2(game, "player", achievement, profile, 1, 1)

        self.assertEqual(embed.fields[0].value, "0.0%")
