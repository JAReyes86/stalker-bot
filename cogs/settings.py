"""Per-user PDA visibility preference."""
import asyncio

import discord
from discord import app_commands
from discord.ext import commands

from database import UserSettings, configured_db_path, initialize
import pda


class SettingsCog(commands.Cog):
    settings = pda.PDAGroup(name="settings", description="Configure your PDA")

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @settings.command(name="visibility", description="Show UI to others: set public/private, or omit to toggle.")
    @app_commands.describe(public="True: visible to channel. False: only you. Omit to toggle.")
    async def visibility(self, interaction: discord.Interaction, public: bool | None = None):
        is_public = await asyncio.to_thread(UserSettings(configured_db_path()).visibility, interaction.user.id, public)
        await pda.send(interaction, pda.embed("SETTINGS", pda.line("Show UI to others", "ON" if is_public else "OFF"),
                       status="Responses visible to the channel." if is_public else "Only you can see your responses."),
                       public=is_public)


async def setup(bot: commands.Bot):
    await asyncio.to_thread(initialize, configured_db_path())
    await bot.add_cog(SettingsCog(bot))
