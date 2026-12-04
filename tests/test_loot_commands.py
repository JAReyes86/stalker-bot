"""Offline command registration and permission tests using the declared discord.py dependency."""
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import discord
from discord import app_commands
from discord.ext import commands


class LootCommandTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.bot = commands.Bot(command_prefix="!", intents=discord.Intents.default())
        env = patch.dict("os.environ", {"STALKERBOT_DB_PATH": str(Path(self.temp.name) / "bot.sqlite3")})
        env.start()
        self.addCleanup(env.stop)
        await self.bot.load_extension("cogs.loot")
        self.cog = self.bot.get_cog("LootCog")

    async def asyncTearDown(self):
        await self.bot.close()

    def interaction(self, gm=True):
        return SimpleNamespace(guild_id=100, user=SimpleNamespace(id=200), id=1234, extras={},
                               permissions=discord.Permissions(manage_guild=gm),
                               response=SimpleNamespace(defer=AsyncMock(), send_message=AsyncMock(),
                                                        is_done=lambda: True),
                               followup=SimpleNamespace(send=AsyncMock()))

    async def test_groups_serialize_with_safe_defaults(self):
        groups = {c.name: c.to_dict(self.bot.tree) for c in self.bot.tree.get_commands()}
        loot = groups["loot"]
        self.assertTrue(int(loot["default_member_permissions"]) & discord.Permissions(manage_guild=True).value)
        self.assertFalse(loot["dm_permission"])
        self.assertEqual({c["name"] for c in loot["options"]}, {"container", "stalker", "mutant"})
        for command in self.cog.loot.commands:
            preview = next(p for p in command.parameters if p.name == "preview")
            self.assertIs(preview.default, True)
        self.assertEqual({c["name"] for c in groups["character"]["options"]},
                         {"register", "switch", "list", "inventory", "skinning"})

    async def test_runtime_gm_and_skill_permissions(self):
        with self.assertRaises(app_commands.CheckFailure):
            await self.cog.loot.interaction_check(self.interaction(gm=False))
        self.assertTrue(await self.cog.loot.interaction_check(self.interaction()))
        dm = self.interaction()
        dm.guild_id = None
        with self.assertRaises(app_commands.CheckFailure):
            await self.cog.loot.interaction_check(dm)
        command = self.cog.character.get_command("skinning")
        with self.assertRaises(app_commands.MissingPermissions):
            command.checks[0](self.interaction(gm=False))
        self.assertTrue(command.checks[0](self.interaction()))

    async def test_command_roll_targets_active_character_and_grants(self):
        cid = self.cog.characters.register(100, 200, "Strelok")
        interaction = self.interaction()
        command = self.cog.loot.get_command("container")
        await command.callback(self.cog, interaction, kind="cache", preview=False)
        self.assertTrue(self.cog.characters.inventory(100, 200))
        message = interaction.followup.send.call_args.kwargs["embed"]
        self.assertEqual(message.title, "📟 PDA // LOOT")
        self.assertIn("`GRANTED`", message.description)
        self.assertIn(f"(#{cid})", message.description)
        interaction.response.defer.assert_awaited_once_with(ephemeral=True, thinking=True)
        self.assertTrue(interaction.followup.send.call_args.kwargs["ephemeral"])


if __name__ == "__main__":
    unittest.main()
