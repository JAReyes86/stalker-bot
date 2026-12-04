"""PDA styling, migration, and interaction visibility without Discord/network I/O."""
import asyncio
from pathlib import Path
import random
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import discord
from discord import app_commands
from discord.ext import commands

import combat
from cogs.clock import ClockCog, DEFAULT_STATE, FLAVOR, time_phase
from cogs.combat import build_attack_embed, load_items
from database import CharacterStore, UserSettings, connect, initialize
from loot import seed_database
import pda


def interaction(user_id=200):
    response = SimpleNamespace(done=False)
    response.is_done = lambda: response.done
    response.defer = AsyncMock(side_effect=lambda **kw: setattr(response, "done", True))
    response.send_message = AsyncMock(side_effect=lambda **kw: setattr(response, "done", True))
    return SimpleNamespace(user=SimpleNamespace(id=user_id), guild_id=100, id=4321,
                           extras={}, response=response, followup=SimpleNamespace(send=AsyncMock()))


class PDASettingsTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "test.sqlite3"
        seed_database(self.path)
        env = patch.dict("os.environ", {"STALKERBOT_DB_PATH": str(self.path)})
        env.start()
        self.addCleanup(env.stop)
        self.settings = UserSettings(self.path)

    async def test_existing_database_migration_preserves_state(self):
        cid = CharacterStore(self.path).register(100, 200, "Strelok")
        with connect(self.path) as db:
            db.execute("DROP TABLE user_settings")
        initialize(self.path)
        initialize(self.path)
        self.assertEqual(CharacterStore(self.path).list_characters(100, 200)[0]["id"], cid)
        self.assertFalse(self.settings.is_public(200))
        with connect(self.path) as db:
            db.execute("INSERT INTO user_settings(user_id) VALUES (300)")
            self.assertEqual(db.execute("SELECT public_ui FROM user_settings WHERE user_id=300").fetchone()[0], 0)

    async def test_saved_preference_and_overrides_match_defer_followup(self):
        for saved in (False, True):
            self.settings.visibility(200, saved)
            for override in (None, False, True):
                with self.subTest(saved=saved, override=override):
                    i = interaction()
                    ephemeral = not (saved if override is None else override)
                    await pda.defer(i, override)
                    # Changing a preference mid-command cannot change its followup visibility.
                    self.settings.visibility(200, not saved)
                    await pda.send(i, pda.embed("TEST", status="Ready."))
                    i.response.defer.assert_awaited_once_with(ephemeral=ephemeral, thinking=True)
                    self.assertEqual(i.followup.send.call_args.kwargs["ephemeral"], ephemeral)
                    self.settings.visibility(200, saved)
        self.assertFalse(UserSettings(self.path).is_public(999))

    async def test_toggle_set_and_user_isolation_persist(self):
        self.assertFalse(self.settings.is_public(200))
        self.assertTrue(self.settings.visibility(200))
        self.assertFalse(self.settings.visibility(200))
        self.assertFalse(self.settings.visibility(200, False))
        self.settings.visibility(200, True)
        self.assertTrue(UserSettings(self.path).is_public(200))
        self.assertFalse(UserSettings(self.path).is_public(300))

    async def test_settings_command_confirms_using_new_visibility(self):
        bot = commands.Bot(command_prefix="!", intents=discord.Intents.default())
        try:
            await bot.load_extension("cogs.settings")
            cog = bot.get_cog("SettingsCog")
            command = cog.settings.get_command("visibility")
            command.parent.to_dict(bot.tree)
            for selected, expected in ((None, True), (None, False), (True, True), (False, False)):
                i = interaction()
                await command.callback(cog, i, public=selected)
                kw = i.response.send_message.call_args.kwargs
                self.assertEqual(kw["ephemeral"], not expected)
                self.assertEqual(kw["embed"].title, "📟 PDA // SETTINGS")
                self.assertEqual(self.settings.is_public(200), expected)
        finally:
            await bot.close()

    async def test_paginated_embeds_preserve_visibility_and_content(self):
        i = interaction()
        await pda.defer(i, public=True)
        rows = [pda.line(f"Item {n}", "x" * 70) for n in range(120)]
        await pda.send_pages(i, "INVENTORY", rows)
        calls = i.followup.send.call_args_list
        self.assertGreater(len(calls), 1)
        joined = "\n".join(c.kwargs["embed"].description for c in calls)
        for row in rows:
            self.assertIn(row, joined)
        for call in calls:
            self.assertFalse(call.kwargs["ephemeral"])
            message = call.kwargs["embed"]
            self.assertLessEqual(len(message.description), 4096)
            self.assertLessEqual(len(message), 6000)
            self.assertEqual(message.footer.text, pda.FOOTER)

    async def test_errors_follow_saved_or_already_resolved_visibility(self):
        self.settings.visibility(200, True)
        i = interaction()
        await pda.command_error(i, app_commands.CheckFailure("denied"))
        self.assertFalse(i.response.send_message.call_args.kwargs["ephemeral"])
        i = interaction()
        await pda.defer(i, public=False)
        await pda.command_error(i, app_commands.CommandInvokeError(SimpleNamespace(name="inventory"), ValueError("No active character.")))
        kw = i.followup.send.call_args.kwargs
        self.assertTrue(kw["ephemeral"])
        self.assertIn("No active character.", kw["embed"].description)

    async def test_database_failure_error_falls_back_to_private(self):
        i = interaction()
        with patch.object(UserSettings, "is_public", side_effect=RuntimeError("unavailable")):
            await pda.command_error(i, app_commands.CheckFailure("denied"))
        self.assertTrue(i.response.send_message.call_args.kwargs["ephemeral"])

    async def test_character_commands_use_embeds_and_single_command_override(self):
        bot = commands.Bot(command_prefix="!", intents=discord.Intents.default())
        try:
            await bot.load_extension("cogs.loot")
            cog = bot.get_cog("LootCog")
            group = cog.character
            i = interaction()
            await group.get_command("register").callback(cog, i, name="Strelok", public=True)
            self.assertFalse(i.followup.send.call_args.kwargs["ephemeral"])
            self.assertFalse(self.settings.is_public(200))
            cid = cog.characters.list_characters(100, 200)[0]["id"]
            for name, params in (("switch", {"character_id": cid}), ("list", {}), ("inventory", {}),
                                 ("skinning", {"character_id": cid, "modifier": 3})):
                i = interaction()
                await group.get_command(name).callback(cog, i, **params)
                i.response.defer.assert_awaited_once_with(ephemeral=True, thinking=True)
                self.assertTrue(i.followup.send.call_args.kwargs["embed"].title.startswith("📟 PDA // "))
                self.assertTrue(i.followup.send.call_args.kwargs["ephemeral"])
        finally:
            await bot.close()

    async def test_loot_visibility_uses_invoker_instead_of_recipient(self):
        bot = commands.Bot(command_prefix="!", intents=discord.Intents.default())
        try:
            await bot.load_extension("cogs.loot")
            cog = bot.get_cog("LootCog")
            cog.characters.register(100, 300, "Recipient")
            self.settings.visibility(200, True)
            self.settings.visibility(300, False)
            i = interaction()
            await cog.loot.get_command("container").callback(cog, i, kind="cache", target=SimpleNamespace(id=300))
            self.assertFalse(i.followup.send.call_args.kwargs["ephemeral"])
            self.assertIn("Recipient", i.followup.send.call_args.kwargs["embed"].description)
        finally:
            await bot.close()

    async def test_clock_confirmations_respect_preference_without_changing_time_behavior(self):
        self.settings.visibility(200, True)
        clock = ClockCog.__new__(ClockCog)
        clock.state = dict(DEFAULT_STATE)
        clock.lock = asyncio.Lock()
        clock.post_dispatch = AsyncMock(return_value=True)
        with patch("cogs.clock.save_state"):
            calls = [(ClockCog.settime, dict(day=2, hour=23)),
                     (ClockCog.advancetime, dict(hours=2)), (ClockCog.pausetime, {}),
                     (ClockCog.setchannel, dict(channel=SimpleNamespace(id=900, name="newsfeed")))]
            for command, params in calls:
                i = interaction()
                await command.callback(clock, i, **params)
                kw = i.response.send_message.call_args.kwargs
                self.assertFalse(kw["ephemeral"])
                self.assertEqual(kw["embed"].footer.text, pda.FOOTER)
        self.assertEqual((clock.state["day"], clock.state["hour"], clock.state["paused"], clock.state["channel_id"]),
                         (3, 1, True, 900))
        clock.post_dispatch.assert_awaited_once_with()

    async def test_dispatch_still_posts_directly_to_channel(self):
        clock = ClockCog.__new__(ClockCog)
        clock.state = {**DEFAULT_STATE, "channel_id": 900}
        channel = SimpleNamespace(send=AsyncMock())
        clock.bot = SimpleNamespace(get_channel=lambda channel_id: channel)
        self.assertTrue(await clock.post_dispatch())
        self.assertEqual(set(channel.send.call_args.kwargs), {"embed"})

    async def test_combat_commands_use_saved_visibility_for_success_and_validation(self):
        bot = commands.Bot(command_prefix="!", intents=discord.Intents.default())
        try:
            await bot.load_extension("cogs.combat")
            cog = bot.get_cog("CombatCog")
            for saved in (False, True):
                self.settings.visibility(200, saved)
                for command, params in ((cog.checkitem, dict(item="weapons:ak74")),
                                        (cog.checkitem, dict(item="invalid")),
                                        (cog.attack, dict(weapon="ak74", ammo="545_fmj", armor="sunrise_suit")),
                                        (cog.attack, dict(weapon="ak74", ammo="invalid", armor="sunrise_suit"))):
                    i = interaction()
                    await command.callback(cog, i, **params)
                    kw = i.response.send_message.call_args.kwargs
                    self.assertEqual(kw["ephemeral"], not saved)
                    self.assertEqual(kw["embed"].footer.text, pda.FOOTER)
        finally:
            await bot.close()


class PDAEmbedTests(unittest.TestCase):
    def test_factory_palette_header_footer_and_safe_values(self):
        e = pda.embed("CHARACTER", pda.line("ID", 123), status="Profile ready.")
        self.assertEqual(e.colour, discord.Colour.from_rgb(76, 95, 58))
        self.assertEqual(e.title, "📟 PDA // CHARACTER")
        self.assertEqual(e.description, "**ID:** `123`\n\n> Profile ready.")
        self.assertEqual(e.footer.text, "S.T.A.L.K.E.R. network • stay frosty")
        self.assertEqual(pda.value("x`\ny"), "`xˋ y`")

    def test_newsfeed_embed_is_unchanged(self):
        clock = ClockCog.__new__(ClockCog)
        clock.state = dict(DEFAULT_STATE)
        with patch("cogs.clock.random.choice", return_value=FLAVOR[0]):
            for header in ("PDA // ZONE DISPATCH", "PDA // TIME CORRECTION"):
                e = clock.build_embed(header)
                expected = discord.Embed(title=f"📟 {header}", description=(
                    f"**Zone time:** `12:00`\n**Day:** `1`\n\n"
                    f"*{time_phase(12)}*\n> {FLAVOR[0]}"), colour=discord.Colour.from_rgb(76, 95, 58))
                expected.set_footer(text="S.T.A.L.K.E.R. network • stay frosty")
                self.assertEqual(e.to_dict(), expected.to_dict())

    def test_combat_outcomes_keep_pda_style_and_details(self):
        items = load_items()
        for natural in (1, 7, 12, 20):
            r = combat.resolve_attack(items["weapons"]["ak74"], items["ammo"]["545_fmj"],
                                      items["armor"]["sunrise_suit"], forced_roll=natural, rng=random.Random(1))
            e = build_attack_embed(r, items["weapons"]["ak74"], items["ammo"]["545_fmj"],
                                   items["armor"]["sunrise_suit"], [])
            self.assertEqual(e.title, "📟 PDA // COMBAT")
            self.assertEqual(e.footer.text, pda.FOOTER)
            self.assertEqual(e.colour, pda.COLOUR)
            self.assertTrue(e.fields)
            self.assertIn("`AK-74`", e.description)


if __name__ == "__main__":
    unittest.main()
