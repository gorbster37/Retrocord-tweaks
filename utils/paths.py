"""Where the bot keeps its config and data.

Config (config.py with secrets, emoji.json) and data (caches, logs) can live
outside the code folder, so a deploy can replace the code folder entirely.

Config folder, first match wins:
  1. $RETROCORD_CONFIG_DIR
  2. ~/.config/retrocord-dx, if it contains config.py
  3. the code folder (config/config.py and emoji.json, the original layout)

Data folder, first match wins:
  1. $RETROCORD_DATA_DIR
  2. ~/.local/share/retrocord-dx, if it exists
  3. the code folder (the original layout)

Paths never depend on the folder the bot was started from.
"""

import os
from pathlib import Path

# The code folder (the git checkout), found from this file, not the current folder.
PROJECT_DIR = Path(__file__).resolve().parent.parent

_USER_CONFIG_DIR = Path.home() / ".config" / "retrocord-dx"
_USER_DATA_DIR = Path.home() / ".local" / "share" / "retrocord-dx"


def _external_config_dir():
    """The config folder outside the code folder, or None for the original layout."""
    if os.environ.get("RETROCORD_CONFIG_DIR"):
        return Path(os.environ["RETROCORD_CONFIG_DIR"]).expanduser()
    if (_USER_CONFIG_DIR / "config.py").is_file():
        return _USER_CONFIG_DIR
    return None


def _data_dir():
    """The folder for caches and logs."""
    if os.environ.get("RETROCORD_DATA_DIR"):
        return Path(os.environ["RETROCORD_DATA_DIR"]).expanduser()
    if _USER_DATA_DIR.is_dir():
        return _USER_DATA_DIR
    return PROJECT_DIR


# None means the original layout: config/config.py inside the code folder.
EXTERNAL_CONFIG_DIR = _external_config_dir()
CONFIG_FILE = (
    EXTERNAL_CONFIG_DIR / "config.py"
    if EXTERNAL_CONFIG_DIR
    else PROJECT_DIR / "config" / "config.py"
)
EMOJI_FILE = (EXTERNAL_CONFIG_DIR or PROJECT_DIR) / "emoji.json"

DATA_DIR = _data_dir()
GAMES_FILE = DATA_DIR / "games.json"              # presence: recently played games (src/presence.py)
IMAGE_CACHE_FILE = DATA_DIR / "image_cache.json"  # embed color per image URL (utils/image.py)
API_CACHE_FILE = DATA_DIR / "api_cache.json"      # 24-hour API response cache (services/api_cache.py)
LOGS_DIR = DATA_DIR / "logs"                      # log files (utils/custom_logger.py)
