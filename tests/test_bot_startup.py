import unittest
from unittest import mock


class BotStartupTests(unittest.IsolatedAsyncioTestCase):
    async def test_extension_loads_once_in_setup_hook_not_on_reconnect(self):
        import bot as bot_module

        bot = bot_module.bot
        with mock.patch.object(bot, "load_extension", new=mock.AsyncMock()) as load:
            await bot.setup_hook()
            # on_ready fires on the first connect and again after every reconnect.
            await bot_module.on_ready()
            await bot_module.on_ready()

        load.assert_awaited_once_with("cogs.tasks")

    def test_importing_bot_does_not_start_it(self):
        import importlib

        import bot

        with mock.patch("discord.ext.commands.Bot.run") as run:
            importlib.reload(bot)

        run.assert_not_called()
