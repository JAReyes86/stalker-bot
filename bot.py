"""Entry point for the Zone clock and automated PDA newsfeed daemon."""
from __future__ import annotations

import logging
import os
import sys
from typing import TYPE_CHECKING

import discord
from aiohttp import web
from discord.ext import commands
from dotenv import load_dotenv

if TYPE_CHECKING:
    from stalker_bot.newsfeed import Newsfeed

EXTENSIONS = ("cogs.clock",)

log = logging.getLogger("stalker-bot")


class StalkerBot(commands.Bot):
    """Register the bot's extensions in the configured Discord guild."""

    def __init__(self, guild_id: int) -> None:
        from stalker_bot.newsfeed import Newsfeed

        # Default intents only: no privileged intents needed for slash commands.
        super().__init__(command_prefix=commands.when_mentioned, intents=discord.Intents.default())
        self.guild_id = guild_id
        self.newsfeed: Newsfeed = Newsfeed()
        self.trader_runner: web.AppRunner | None = None

    async def setup_hook(self) -> None:
        for ext in EXTENSIONS:
            await self.load_extension(ext)
        # Copy global commands to the guild and sync there: appears instantly.
        guild = discord.Object(id=self.guild_id)
        self.tree.copy_global_to(guild=guild)
        synced = await self.tree.sync(guild=guild)
        log.info("Synced %d slash commands to guild %s", len(synced), self.guild_id)
        await self.start_trader_api()

    async def start_trader_api(self) -> None:
        from stalker_bot.trader_api import TraderStore, create_app

        port = int(os.getenv("TRADER_API_PORT") or os.getenv("PORT") or "15160")
        runner = web.AppRunner(create_app(TraderStore(), os.getenv("TRADER_GM_KEY")))
        await runner.setup()
        try:
            await web.TCPSite(runner, "0.0.0.0", port).start()
        except BaseException:
            await runner.cleanup()
            raise
        self.trader_runner = runner
        log.info("Trader API listening on port %s", port)

    async def close(self) -> None:
        if self.trader_runner is not None:
            await self.trader_runner.cleanup()
            self.trader_runner = None
        await super().close()

    async def on_ready(self) -> None:
        log.info("Logged in as %s (%s)", self.user, self.user.id if self.user else "?")


def main() -> None:
    """Load host settings and run the Discord client."""
    load_dotenv()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    token = os.getenv("DISCORD_TOKEN")
    guild_id = os.getenv("GUILD_ID")
    if not token or not guild_id or not guild_id.isdigit():
        sys.exit("Set DISCORD_TOKEN and a numeric GUILD_ID in your .env file (see .env.example).")
    StalkerBot(int(guild_id)).run(token, log_handler=None)


if __name__ == "__main__":
    main()
