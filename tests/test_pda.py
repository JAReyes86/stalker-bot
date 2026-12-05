"""PDA styling, clock commands and newsfeed delivery without Discord/network I/O."""
import asyncio
import os
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import discord
from discord import app_commands
from cogs.clock import ClockCog, DEFAULT_STATE, time_phase
import pda
from newsfeed import Transmission


def interaction():
    return SimpleNamespace(response=SimpleNamespace(is_done=lambda: False, send_message=AsyncMock()),
                           followup=SimpleNamespace(send=AsyncMock()))


def clock():
    cog = ClockCog.__new__(ClockCog)
    cog.state = {**DEFAULT_STATE, "channel_id": 900}
    cog.lock = asyncio.Lock()
    cog.dispatch_lock = asyncio.Lock()
    cog.newsfeed = SimpleNamespace(transmission=Mock(return_value=("Strelok", "Stay frosty.")))
    cog.newsfeed.single = Mock(return_value=Transmission("Strelok", "Stay frosty."))
    cog.newsfeed.dispatch = Mock(return_value=[Transmission("Strelok", "Stay frosty.")])
    cog.webhook = None
    cog.bot = SimpleNamespace(get_channel=Mock(return_value=SimpleNamespace(send=AsyncMock())),
                              fetch_channel=AsyncMock())
    return cog


class PDAEmbedTests(unittest.TestCase):
    def test_factory_palette_header_footer_and_safe_values(self):
        e = pda.embed("ZONE CLOCK", pda.line("Day", 123), status="Clock ready.")
        self.assertEqual(e.colour, discord.Colour.from_rgb(76, 95, 58))
        self.assertEqual(e.title, "📟 PDA // ZONE CLOCK")
        self.assertEqual(e.description, "**Day:** `123`\n\n> Clock ready.")
        self.assertEqual(e.footer.text, "S.T.A.L.K.E.R. network • stay frosty")
        self.assertEqual(pda.value("x`\ny"), "`xˋ y`")

    def test_newsfeed_compact_body_author_and_single_footer_line(self):
        cog = clock()
        for header in ("PDA // ZONE DISPATCH", "PDA // TIME CORRECTION"):
            e = cog.build_embed(header)
            self.assertIsNone(e.title)
            self.assertEqual(e.description, "Stay frosty.")
            self.assertEqual(e.author.name, "[12:00] - Strelok, Loner")
            self.assertEqual(e.colour, pda.COLOUR)
            prefix = "Time correction · " if "CORRECTION" in header else ""
            self.assertEqual(e.footer.text, prefix + "Day 1 · 12:00 · Daylight / visibility good")
            self.assertNotIn("\n", e.footer.text)
            self.assertEqual(e.fields, [])
            self.assertFalse(e.thumbnail)

    def test_long_escaped_chatter_stays_within_discord_limits(self):
        e = clock().build_embed(transmission=("N" * 301, "*\n" * 1500))
        self.assertLessEqual(len(e.description), 4096)
        self.assertLessEqual(len(e.author.name), 256)
        self.assertLessEqual(len(e), 6000)


class PDACommandsTests(unittest.IsolatedAsyncioTestCase):
    async def test_private_response_and_followup(self):
        i = interaction()
        await pda.send(i, pda.embed("TEST"))
        self.assertTrue(i.response.send_message.call_args.kwargs["ephemeral"])
        i.response.is_done = lambda: True
        await pda.send(i, pda.embed("TEST"))
        self.assertTrue(i.followup.send.call_args.kwargs["ephemeral"])

    async def test_error_response_without_database(self):
        i = interaction()
        await pda.command_error(i, app_commands.CheckFailure("denied"))
        kw = i.response.send_message.call_args.kwargs
        self.assertTrue(kw["ephemeral"])
        self.assertIn("Access denied", kw["embed"].description)

    async def test_clock_commands_preserve_time_and_private_confirmations(self):
        cog = clock()
        cog.post_dispatch = AsyncMock(return_value=True)
        with patch("cogs.clock.save_state") as save:
            for command, params in ((ClockCog.settime, dict(day=2, hour=23)),
                                    (ClockCog.advancetime, dict(hours=2)),
                                    (ClockCog.pausetime, {}),
                                    (ClockCog.setchannel, dict(channel=SimpleNamespace(id=901, name="pda-newsfeed")))):
                i = interaction()
                await command.callback(cog, i, **params)
                kw = i.response.send_message.call_args.kwargs
                self.assertTrue(kw["ephemeral"])
                self.assertEqual(kw["embed"].footer.text, pda.FOOTER)
            self.assertEqual(save.call_count, 4)
        self.assertEqual(cog.state, dict(day=3, hour=1, minute=0, paused=True, channel_id=901))
        cog.post_dispatch.assert_awaited_once_with()

    async def test_status_command_does_not_mutate_clock(self):
        cog = clock()
        before = dict(cog.state)
        i = interaction()
        await ClockCog.zonetime.callback(cog, i)
        self.assertIn("RUNNING", i.response.send_message.call_args.kwargs["embed"].description)
        self.assertEqual(cog.state, before)

    async def test_dispatch_posts_directly_to_channel(self):
        cog = clock()
        self.assertTrue(await cog.post_dispatch())
        kw = cog.bot.get_channel.return_value.send.call_args.kwargs
        self.assertEqual(kw["embed"].author.name, "[12:00] - Strelok, Loner")
        self.assertEqual(kw["allowed_mentions"].to_dict()["parse"], [])

    async def test_webhook_posts_as_speaker_without_channel(self):
        cog = clock()
        cog.state["channel_id"] = None
        cog.webhook = SimpleNamespace(send=AsyncMock())
        self.assertTrue(await cog.post_dispatch())
        kw = cog.webhook.send.call_args.kwargs
        self.assertEqual(kw["username"], "Strelok")
        self.assertTrue(kw["wait"])
        cog.bot.get_channel.assert_not_called()

    async def test_webhook_failure_falls_back_to_same_channel_dispatch(self):
        cog = clock()
        cog.webhook = SimpleNamespace(send=AsyncMock(side_effect=OSError("offline")))
        self.assertTrue(await cog.post_dispatch())
        self.assertIs(cog.webhook.send.call_args.kwargs["embed"],
                      cog.bot.get_channel.return_value.send.call_args.kwargs["embed"])
        cog.newsfeed.dispatch.assert_called_once()

    async def test_chain_delays_and_speakers_use_both_delivery_modes(self):
        for webhook in (False, True):
            cog = clock()
            cog.newsfeed.dispatch.return_value = [Transmission("A", "Hello", faction="duty"), Transmission("B", "Reply", 5, faction="duty")]
            if webhook:
                cog.webhook = SimpleNamespace(send=AsyncMock())
            with patch("cogs.clock.asyncio.sleep", new_callable=AsyncMock) as sleep, \
                 patch.dict(os.environ, {"PDA_PATCH_BASE_URL": "https://example.test/patches"}):
                self.assertTrue(await cog.post_dispatch())
                sleep.assert_awaited_once_with(5)
            sender = cog.webhook.send if webhook else cog.bot.get_channel.return_value.send
            self.assertEqual([c.kwargs["embed"].author.name for c in sender.call_args_list], ["[12:00] - A, Duty", "[12:00] - B, Duty"])
            for call in sender.call_args_list:
                embed = call.kwargs["embed"]
                self.assertEqual(embed.author.icon_url, "https://example.test/patches/duty.webp")
                self.assertEqual(embed.colour.value, 0xA63832)
                self.assertIsNone(embed.title)
                self.assertEqual(len(embed.description.splitlines()), 1)

    async def test_chain_failure_aborts_replies_and_correction_is_single(self):
        cog = clock()
        cog.state["channel_id"] = None
        cog.newsfeed.dispatch.return_value = [Transmission("A", "Hello", faction="duty"), Transmission("B", "Reply", 5, faction="duty")]
        with patch("cogs.clock.asyncio.sleep", new_callable=AsyncMock) as sleep:
            self.assertFalse(await cog.post_dispatch("PDA // TIME CORRECTION"))
            sleep.assert_not_awaited()
        cog.newsfeed.dispatch.assert_called_once_with(allow_conversation=False)

    async def test_concurrent_dispatches_do_not_interleave(self):
        cog = clock()
        cog.newsfeed.dispatch.return_value = [Transmission("A", "Hello"), Transmission("B", "Reply")]
        cog._post_transmission = AsyncMock(return_value=True)
        await asyncio.gather(cog.post_dispatch(), cog.post_dispatch())
        self.assertEqual([c.args[1].speaker for c in cog._post_transmission.call_args_list], ["A", "B", "A", "B"])

    async def test_missing_channel_reports_failure(self):
        cog = clock()
        cog.state["channel_id"] = None
        self.assertFalse(await cog.post_dispatch())

    async def test_uncached_channel_is_fetched(self):
        cog = clock()
        cog.bot.get_channel.return_value = None
        cog.bot.fetch_channel.return_value = SimpleNamespace(send=AsyncMock())
        self.assertTrue(await cog.post_dispatch())
        cog.bot.fetch_channel.assert_awaited_once_with(900)

    async def test_channel_failure_reports_false(self):
        cog = clock()
        cog.bot.get_channel.return_value.send.side_effect = discord.Forbidden(
            SimpleNamespace(status=403, reason="Forbidden"), "No permission")
        self.assertFalse(await cog.post_dispatch())


if __name__ == "__main__":
    unittest.main()
