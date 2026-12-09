"""Reads optional settings from config.py, with a default when one is missing.

Required settings (token, api_key, channel IDs, ...) are imported directly with
`from config.config import ...`, so a missing one fails loudly at startup.
Settings added later (timezones, timeouts, presence tuning) are read through
optional_setting(), so an older config.py without them keeps working.
"""

import importlib


def optional_setting(name: str, default):
    """
    Returns config.config.<name>, or `default` if the setting is missing or no
    config.py can be imported at all. Same result as
    `try: from config.config import name / except ImportError: name = default`.
    """
    try:
        user_config = importlib.import_module("config.config")
    except ImportError:
        return default
    return getattr(user_config, name, default)
