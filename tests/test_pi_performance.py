import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image, ImageDraw

PROJECT_DIR = Path(__file__).resolve().parent.parent


def png_bytes(image):
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


def bright_red_on_dark():
    image = Image.new("RGB", (48, 48), (5, 5, 5))
    draw = ImageDraw.Draw(image)
    draw.rectangle([0, 0, 47, 15], fill=(70, 70, 70))
    draw.rectangle([10, 20, 40, 44], fill=(230, 20, 20))
    return image


class FakeResponse:
    def __init__(self, content):
        self.content = content

    def raise_for_status(self):
        pass


class ColorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.cache_file = os.path.join(self.temp.name, "image_cache.json")

    def tearDown(self):
        self.temp.cleanup()

    def test_picks_the_brightest_main_color_and_ignores_dark_background(self):
        from utils import image as module

        with mock.patch.object(module.requests, "get", return_value=FakeResponse(png_bytes(bright_red_on_dark()))):
            color = module.cache_color("https://example.invalid/red.png", cache_file=self.cache_file)

        red, green, blue = color >> 16, (color >> 8) & 0xFF, color & 0xFF
        self.assertGreater(red, 200)
        self.assertLess(green, 60)
        self.assertLess(blue, 60)

    def test_all_dark_image_uses_the_default_color(self):
        from utils import image as module

        dark = png_bytes(Image.new("RGB", (16, 16), (3, 3, 3)))
        with mock.patch.object(module.requests, "get", return_value=FakeResponse(dark)):
            color = module.cache_color("https://example.invalid/dark.png", cache_file=self.cache_file)

        self.assertEqual(color, module.DEFAULT_DISCORD_COLOR)

    def test_download_errors_use_the_default_color_and_are_not_cached(self):
        from utils import image as module

        with mock.patch.object(module.requests, "get", side_effect=module.requests.ConnectionError("down")):
            color = module.cache_color("https://example.invalid/x.png", cache_file=self.cache_file)

        self.assertEqual(color, module.DEFAULT_DISCORD_COLOR)
        self.assertFalse(os.path.exists(self.cache_file))

    def test_colors_are_cached_by_url(self):
        from utils import image as module

        response = FakeResponse(png_bytes(bright_red_on_dark()))
        with mock.patch.object(module.requests, "get", return_value=response) as get:
            first = module.cache_color("https://example.invalid/red.png", cache_file=self.cache_file)
            second = module.cache_color("https://example.invalid/red.png", cache_file=self.cache_file)

        self.assertEqual(first, second)
        self.assertEqual(get.call_count, 1)

    def test_scikit_learn_and_numpy_are_not_needed(self):
        result = subprocess.run(
            [sys.executable, "-c",
             "import sys, utils.image; print('sklearn' in sys.modules, 'numpy' in sys.modules)"],
            cwd=PROJECT_DIR, capture_output=True, text=True, check=True,
        )
        self.assertEqual(result.stdout.strip().splitlines()[-1], "False False")

        requirements = (PROJECT_DIR / "requirements.txt").read_text().lower()
        self.assertNotIn("scikit-learn", requirements)
        self.assertNotIn("numpy", requirements)


class OffEventLoopTests(unittest.IsolatedAsyncioTestCase):
    """Embed building downloads images, so it must not run on the event loop."""

    async def test_achievement_embeds_are_built_off_the_event_loop(self):
        from services.achievement import Achievement
        from src import achievements as module

        threads = []

        def fake_embed(*args):
            threads.append(threading.current_thread())
            return "embed"

        achievement = Achievement({"AchievementID": 1, "Date": "2026-09-07 12:00:00"})
        with mock.patch.object(module, "create_achievement_embed", side_effect=fake_embed):
            embeds = []
            await module.process_game_achievements(mock.Mock(), "player", [achievement], mock.Mock(), embeds)

        self.assertEqual(len(embeds), 1)
        self.assertIsNot(threads[0], threading.main_thread())

    async def test_daily_overview_embed_is_built_off_the_event_loop(self):
        from services.achievement import Achievement
        from src import daily_overview as module

        threads = []

        def fake_embed(*args):
            threads.append(threading.current_thread())
            return "embed"

        channel = mock.Mock()
        channel.send = mock.AsyncMock()
        achievement = Achievement({"AchievementID": 1, "Date": "2026-09-07 12:00:00",
                                   "Points": 5, "HardcoreMode": 1, "GameTitle": "Game"})
        with mock.patch.object(module, "get_achievements_earned_between", mock.AsyncMock(return_value=[achievement])), \
                mock.patch.object(module, "get_user_profile", mock.AsyncMock(return_value=mock.Mock())), \
                mock.patch.object(module, "create_embed", side_effect=fake_embed):
            await module.process_daily_overview(["player"], mock.Mock(), channel, 0, 1)

        channel.send.assert_awaited_once()
        self.assertIsNot(threads[0], threading.main_thread())


class EmojiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "emoji.json"

    def tearDown(self):
        self.temp.cleanup()

    def test_missing_file_is_created_empty(self):
        from utils import emoji

        self.assertEqual(emoji.load_emoji_mappings(self.path), {})
        self.assertEqual(json.loads(self.path.read_text()), {})

    def test_malformed_file_is_left_alone(self):
        from utils import emoji

        self.path.write_text("{not json")

        self.assertEqual(emoji.load_emoji_mappings(self.path), {})
        self.assertEqual(self.path.read_text(), "{not json")

    def test_console_emoji_uses_mapping_or_fallback(self):
        from utils import emoji

        with mock.patch.object(emoji, "_mappings", {"gba": "123"}):
            self.assertEqual(emoji.console_emoji("GBA"), "<:GBA:123>")
            self.assertEqual(emoji.console_emoji("NES"), ":video_game:")

    def test_file_is_read_once(self):
        from utils import emoji

        self.path.write_text('{"gba": "123"}')
        with mock.patch.object(emoji, "_mappings", None), \
                mock.patch.object(emoji, "EMOJI_FILE", self.path), \
                mock.patch("builtins.open", wraps=open) as opened:
            for _ in range(5):
                emoji.console_emoji("GBA")

        self.assertEqual(opened.call_count, 1)
