"""Slash commands for the loot service and minimal character persistence."""
from __future__ import annotations

import asyncio
from pathlib import Path

import discord
from discord import app_commands
from discord.ext import commands

from database import CharacterStore, configured_db_path
from loot import LootService, seed_database
import pda

class GMLootGroup(pda.PDAGroup):
    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.guild_id is None or not interaction.permissions.manage_guild:
            raise app_commands.CheckFailure("Manage Server is required.")
        return True


class LootCog(commands.Cog):
    loot = GMLootGroup(name="loot", description="GM loot rolls (preview by default)",
                       guild_only=True, default_permissions=discord.Permissions(manage_guild=True))
    character = pda.PDAGroup(name="character", description="Manage your individual characters", guild_only=True)

    def __init__(self, bot: commands.Bot, path: Path):
        self.bot = bot
        self.service = LootService(path)
        self.characters = CharacterStore(path)

    @character.command(name="register", description="Create a character and make them active.")
    async def register(self, interaction: discord.Interaction, name: app_commands.Range[str, 1, 80],
                       public: bool | None = None):
        await pda.defer(interaction, public)
        cid = await asyncio.to_thread(self.characters.register, interaction.guild_id, interaction.user.id, name)
        await pda.send(interaction, pda.embed("CHARACTER", pda.line("Character", name.strip()) + "\n" +
                       pda.line("ID", cid), status="Character registered. Active profile selected."))

    @character.command(name="switch", description="Switch to one of your characters by ID.")
    async def switch(self, interaction: discord.Interaction, character_id: int, public: bool | None = None):
        await pda.defer(interaction, public)
        await asyncio.to_thread(self.characters.activate, interaction.guild_id, interaction.user.id, character_id)
        await pda.send(interaction, pda.embed("CHARACTER", pda.line("Active character ID", character_id),
                                            status="Active profile switched."))

    @character.command(name="list", description="List your characters and their IDs.")
    async def list_characters(self, interaction: discord.Interaction, public: bool | None = None):
        await pda.defer(interaction, public)
        rows = await asyncio.to_thread(self.characters.list_characters, interaction.guild_id, interaction.user.id)
        lines = [pda.line(f"#{r['id']}", r['name']) + (" — `ACTIVE`" if r['active'] else "")
                 for r in rows]
        await pda.send_pages(interaction, "CHARACTER", lines, empty="No characters. Use /character register.")

    @character.command(name="inventory", description="Show your active character's inventory.")
    async def inventory(self, interaction: discord.Interaction, public: bool | None = None):
        await pda.defer(interaction, public)
        rows = await asyncio.to_thread(self.characters.inventory, interaction.guild_id, interaction.user.id)
        await pda.send_pages(interaction, "INVENTORY",
                             [f"{pda.value(r['quantity'])} × {pda.value(r['name'])} ({pda.value(r['item_id'])})"
                              for r in rows], empty="Inventory is empty.")

    @character.command(name="skinning", description="GM: set a character's d20 skinning modifier.")
    @app_commands.checks.has_permissions(manage_guild=True)
    async def skinning(self, interaction: discord.Interaction, character_id: int,
                       modifier: app_commands.Range[int, -20, 20]):
        await pda.defer(interaction)
        await asyncio.to_thread(self.characters.set_skinning, interaction.guild_id, character_id, modifier)
        await pda.send(interaction, pda.embed("CHARACTER", pda.line("Character ID", character_id) + "\n" +
                       pda.line("Skinning", f"{modifier:+d}"), status="Skill record updated."))

    async def _roll(self, interaction, source_type, key, target, character_id, preview, public=None, **context):
        await pda.defer(interaction, public)
        result = await asyncio.to_thread(
            self.service.roll, interaction.guild_id, (target or interaction.user).id, source_type, key,
            character_id=character_id, preview=preview, request_id=str(interaction.id), **context)
        lines = [pda.line("Mode", "PREVIEW" if result.preview else "GRANTED"),
                 pda.line("Character", result.character_name) + f" (#{result.character_id})",
                 pda.line("Source", f"{result.source_type}/{result.source_key}"),
                 pda.line("Pools", ', '.join(result.pools))]
        if result.natural_roll is not None:
            lines.append(pda.line("Skinning", f"d20 {result.natural_roll} {result.skill_modifier:+d} "
                         f"= {result.natural_roll + result.skill_modifier} vs DC {result.harvest_dc}: "
                         f"{'success' if result.harvest_success else 'failed'}"))
        lines.extend(f"{pda.value(item['quantity'])} × {pda.value(item['name'])}" for item in result.items)
        if not result.items:
            lines.append("No loot recovered.")
        status = ("Inventory unchanged. preview:false makes a NEW roll and grants its result." if preview
                  else "Loot recovery complete. Inventory synchronized.")
        await pda.send_pages(interaction, "LOOT", lines, status=status)

    @loot.command(name="container", description="Roll a stash, crate, cache, or locker (preview by default).")
    @app_commands.describe(kind="Seed keys: stash, crate, cache, locker", target="Owner of the recipient character",
                           character_id="Optional owned character ID; otherwise target's active character",
                           preview="True: preview. False: roll and grant to inventory")
    async def container(self, interaction: discord.Interaction, kind: str,
                        preview: bool = True, target: discord.Member | None = None,
                        character_id: int | None = None, region: str | None = None,
                        tier: app_commands.Range[int, 1, 5] | None = None, public: bool | None = None):
        await self._roll(interaction, "container", kind, target, character_id, preview, public, region=region, tier=tier)

    @loot.command(name="stalker", description="Roll a dead stalker's loot (preview by default).")
    @app_commands.describe(faction="Optional filter; seeded bonuses: bandit, military",
                           rank="Optional filter; seeded bonus: veteran", tier="Optional exact gear tier; seeded bonus: 3",
                           preview="True: preview. False: roll and grant to inventory")
    async def stalker(self, interaction: discord.Interaction, preview: bool = True,
                      target: discord.Member | None = None, character_id: int | None = None,
                      faction: str | None = None, rank: str | None = None,
                      tier: app_commands.Range[int, 1, 5] | None = None, region: str | None = None,
                      public: bool | None = None):
        await self._roll(interaction, "stalker", "corpse", target, character_id, preview, public,
                         faction=faction, rank=rank, tier=tier, region=region)

    @loot.command(name="mutant", description="Roll a d20 skinning check and mutant parts (preview by default).")
    @app_commands.describe(species="Seed keys: blind_dog, boar, flesh, bloodsucker",
                           preview="True: preview. False: roll and grant to inventory")
    async def mutant(self, interaction: discord.Interaction, species: str, preview: bool = True,
                     target: discord.Member | None = None, character_id: int | None = None,
                     region: str | None = None, tier: app_commands.Range[int, 1, 5] | None = None,
                     public: bool | None = None):
        await self._roll(interaction, "mutant", species, target, character_id, preview, public, region=region, tier=tier)


async def setup(bot: commands.Bot) -> None:
    path = configured_db_path()
    await asyncio.to_thread(seed_database, path)
    await bot.add_cog(LootCog(bot, path))
