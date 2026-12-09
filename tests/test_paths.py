import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent

SHOW_PATHS = (
    "import json, utils.paths as p; print(json.dumps({k: str(getattr(p, k)) for k in "
    "['CONFIG_FILE', 'EMOJI_FILE', 'DATA_DIR', 'GAMES_FILE', 'IMAGE_CACHE_FILE', "
    "'API_CACHE_FILE', 'LOGS_DIR']}))"
)


def run_python(code, home, cwd, extra_env=None):
    """Runs code in a fresh Python, started from another folder, with a fake home."""
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("RETROCORD_")
    }
    env.update({"HOME": str(home), "PYTHONPATH": str(PROJECT_DIR)})
    env.update(extra_env or {})
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip().splitlines()[-1]


class PathsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.home = Path(self.temp.name) / "home"
        self.elsewhere = Path(self.temp.name) / "elsewhere"
        self.home.mkdir()
        self.elsewhere.mkdir()

    def tearDown(self):
        self.temp.cleanup()

    def paths(self, extra_env=None):
        return json.loads(run_python(SHOW_PATHS, self.home, self.elsewhere, extra_env))

    def test_original_layout_uses_the_code_folder_not_the_start_folder(self):
        paths = self.paths()

        self.assertEqual(paths["CONFIG_FILE"], str(PROJECT_DIR / "config" / "config.py"))
        self.assertEqual(paths["EMOJI_FILE"], str(PROJECT_DIR / "emoji.json"))
        self.assertEqual(paths["GAMES_FILE"], str(PROJECT_DIR / "games.json"))
        self.assertEqual(paths["IMAGE_CACHE_FILE"], str(PROJECT_DIR / "image_cache.json"))
        self.assertEqual(paths["LOGS_DIR"], str(PROJECT_DIR / "logs"))

    def test_user_folders_are_used_when_they_exist(self):
        config_dir = self.home / ".config" / "retrocord-dx"
        data_dir = self.home / ".local" / "share" / "retrocord-dx"
        config_dir.mkdir(parents=True)
        data_dir.mkdir(parents=True)
        (config_dir / "config.py").write_text("token = 'x'\n")

        paths = self.paths()

        self.assertEqual(paths["CONFIG_FILE"], str(config_dir / "config.py"))
        self.assertEqual(paths["EMOJI_FILE"], str(config_dir / "emoji.json"))
        self.assertEqual(paths["GAMES_FILE"], str(data_dir / "games.json"))
        self.assertEqual(paths["API_CACHE_FILE"], str(data_dir / "api_cache.json"))
        self.assertEqual(paths["LOGS_DIR"], str(data_dir / "logs"))

    def test_config_folder_without_config_py_is_ignored(self):
        (self.home / ".config" / "retrocord-dx").mkdir(parents=True)

        self.assertEqual(self.paths()["CONFIG_FILE"], str(PROJECT_DIR / "config" / "config.py"))

    def test_environment_variables_win(self):
        config_dir = Path(self.temp.name) / "cfg"
        data_dir = Path(self.temp.name) / "data"

        paths = self.paths({
            "RETROCORD_CONFIG_DIR": str(config_dir),
            "RETROCORD_DATA_DIR": str(data_dir),
        })

        self.assertEqual(paths["CONFIG_FILE"], str(config_dir / "config.py"))
        self.assertEqual(paths["DATA_DIR"], str(data_dir))


class ExternalConfigTests(unittest.TestCase):
    def test_config_imports_load_the_external_config_file(self):
        with tempfile.TemporaryDirectory() as temp:
            config_dir = Path(temp) / "cfg"
            config_dir.mkdir()
            (config_dir / "config.py").write_text("token = 'from-external-config'\n")

            token = run_python(
                "from config.config import token; print(token)",
                home=temp,
                cwd=temp,
                extra_env={"RETROCORD_CONFIG_DIR": str(config_dir)},
            )

        self.assertEqual(token, "from-external-config")

    def test_missing_external_config_file_is_a_clear_error(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(subprocess.CalledProcessError) as raised:
                run_python(
                    "import config.config",
                    home=temp,
                    cwd=temp,
                    extra_env={"RETROCORD_CONFIG_DIR": str(Path(temp) / "missing")},
                )

        self.assertIn("Config file not found", raised.exception.stderr)
