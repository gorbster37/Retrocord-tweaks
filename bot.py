import discord
from discord.ext import commands
from config.config import token
from utils.custom_logger import logger

intents = discord.Intents.default()
intents.message_content = True


class RetrocordBot(commands.Bot):
    async def setup_hook(self):
        # Runs once at startup, before connecting. on_ready can fire again on
        # every reconnect, so loading extensions there would retry each time.
        await self.load_extension('cogs.tasks')


bot = RetrocordBot(command_prefix="/", intents=intents)

@bot.event
async def on_ready():
    logger.info(f'We have logged in as {bot.user}')


if __name__ == "__main__":
    bot.run(token)
