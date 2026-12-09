"""Loads config.py from the external config folder when there is one.

Code throughout the bot does `from config.config import ...`. When the config
lives outside the code folder (see utils/paths.py), this registers that file
as `config.config`, so those imports work unchanged. Otherwise the original
config/config.py next to this file is used as before.
"""

import importlib.util
import sys

from utils.paths import CONFIG_FILE, EXTERNAL_CONFIG_DIR

if EXTERNAL_CONFIG_DIR is not None and "config.config" not in sys.modules:
    if not CONFIG_FILE.is_file():
        raise FileNotFoundError(f"Config file not found: {CONFIG_FILE}")
    # Load the file under the module name "config.config" and register it
    # before running it, exactly as a normal import would.
    _spec = importlib.util.spec_from_file_location("config.config", CONFIG_FILE)
    _module = importlib.util.module_from_spec(_spec)
    sys.modules["config.config"] = _module
    _spec.loader.exec_module(_module)
