"""Console emoji from emoji.json, loaded once per run.

emoji.json (in the config folder, see utils/paths.py) maps a lowercase console
short name (see utils/consoles.py) to a custom Discord emoji ID, for example
{"gba": "123456789012345678"}. The bot must be able to use that emoji (it is
on a server the bot is in). Restart the bot after editing the file.
"""

import json

from utils.custom_logger import logger
from utils.paths import EMOJI_FILE

FALLBACK_EMOJI = ":video_game:"

# Loaded on first use by get_emoji_mappings(); None means not loaded yet.
_mappings = None


def load_emoji_mappings(path=None):
    """
    Reads emoji.json. Never stops a scan over it:
    - missing: creates it as {} and logs a warning
    - malformed: logs a warning and uses {} for this run, leaving the file
      as is so it can be inspected and fixed
    """
    path = path or EMOJI_FILE
    try:
        with open(path, encoding="utf-8") as f:
            mappings = json.load(f)
    except FileNotFoundError:
        logger.warning(f"{path} not found; creating an empty one. Console emoji will use {FALLBACK_EMOJI}.")
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write("{}\n")
        except OSError as error:
            logger.warning(f"Could not create {path}: {error}")
        return {}
    except (OSError, ValueError) as error:
        logger.warning(f"Could not read {path} ({error}); using {FALLBACK_EMOJI} for all consoles this run.")
        return {}
    if not isinstance(mappings, dict):
        logger.warning(f"{path} should contain a JSON object; using {FALLBACK_EMOJI} for all consoles this run.")
        return {}
    return mappings


def get_emoji_mappings():
    """Returns the emoji mappings, reading emoji.json on the first call only."""
    global _mappings
    if _mappings is None:
        _mappings = load_emoji_mappings()
    return _mappings


def console_emoji(console_name):
    """
    Returns the custom emoji for a console short name, for example
    "<:GBA:123456789012345678>", or the generic :video_game: emoji.
    """
    emoji_id = get_emoji_mappings().get(console_name.lower())
    return f"<:{console_name}:{emoji_id}>" if emoji_id else FALLBACK_EMOJI
