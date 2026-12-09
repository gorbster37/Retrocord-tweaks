"""Entry point: creates the Discord bot and starts it.

Startup order:
  1. Importing config.config loads config.py (from RETROCORD_CONFIG_DIR when set,
     see config/__init__.py and utils/paths.py).
  2. Importing utils.custom_logger sets up logging to stdout and the log file.
  3. bot.run() connects to Discord. Before connecting, setup_hook() loads the
     cogs.tasks extension, which builds the shared RetroAchievements client and
     starts the task loops (achievements, daily overview, presence).

Run it with `python bot.py`. Importing this module (as the tests do) does not
start the bot.
"""

import discord
from discord.ext import commands

from config.config import token
from utils.custom_logger import logger

intents = discord.Intents.default()
intents.message_content = True


class RetrocordBot(commands.Bot):
    async def setup_hook(self):
        """Loads the task cog once at startup, before connecting to Discord.

        on_ready can fire again on every reconnect, so loading extensions there
        would retry each time.
        """
        await self.load_extension("cogs.tasks")


bot = RetrocordBot(command_prefix="/", intents=intents)


@bot.event
async def on_ready():
    """Logs each (re)connect to Discord."""
    logger.info(f"We have logged in as {bot.user}")


if __name__ == "__main__":
    bot.run(token)
