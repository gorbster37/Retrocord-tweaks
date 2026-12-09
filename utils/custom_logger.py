"""Logging setup, done once on first import.

Every module does `from utils.custom_logger import logger` and logs through
loguru. Importing this module:
  - sends log lines to stdout (colored; under systemd that ends up in the
    journal) and to LOGS_DIR/<YYYY-MM-DD>-trophycord.log (the date is the day
    the bot started; the file is not rotated);
  - routes discord.py's own standard-library logging into the same loguru
    logger, so library messages land in the same places.
"""

import json
import logging
import sys
from datetime import datetime

from loguru import logger

from utils.paths import LOGS_DIR

LOG_LEVEL = 'DEBUG'
# The standard-library "discord" logger, set up by setup_discord_logging().
discord_logger = None

LOG_FORMAT = (
    "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level}</level> | "
    "<cyan>{file}</cyan> | <yellow>{function}</yellow> | <magenta>{module}</magenta> | "
    "<level>{message}</level>"
)


def create_logger():
    """Adds the log file and stdout outputs to loguru."""
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    today = datetime.now().strftime("%Y-%m-%d")

    # The color tags in LOG_FORMAT are stripped in the file (no colorize).
    logger.add(
        LOGS_DIR / f"{today}-trophycord.log",
        level=LOG_LEVEL,
        format=LOG_FORMAT,
    )
    logger.add(
        sys.stdout,
        level=LOG_LEVEL,
        format=LOG_FORMAT,
        colorize=True,
    )


def switch_logger():
    """
    Replaces loguru's default output with the bot's outputs.

    Raises:
        ValueError: If LOG_LEVEL is not DEBUG or INFO.
    """
    logger.remove()
    if LOG_LEVEL in ['DEBUG', 'INFO']:
        create_logger()
    else:
        raise ValueError("Invalid log level")


def log_json(json_obj, level='DEBUG'):
    """Logs a JSON-serializable object, pretty-printed. (Currently unused.)"""
    pretty_json = json.dumps(json_obj, indent=4)
    logger.log(level, pretty_json)


def setup_discord_logging():
    """Sends discord.py's "discord" logger through DiscordHandler into loguru."""
    global discord_logger
    discord_logger = logging.getLogger('discord')
    discord_logger.setLevel(logging.DEBUG)
    discord_handler = DiscordHandler()
    discord_logger.handlers = [discord_handler]
    discord_logger.propagate = False


class DiscordHandler(logging.Handler):
    """Standard-library logging handler that forwards each record to loguru."""

    def emit(self, record):
        log_entry = self.format(record)
        logger.log(record.levelno, log_entry)
        # discord.py may add its own handler when the bot starts; keep only
        # this one so messages are not logged twice.
        if len(discord_logger.handlers) > 1:
            discord_logger.handlers = [self]


switch_logger()
setup_discord_logging()
