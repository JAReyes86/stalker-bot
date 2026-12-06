"""PDA styling, clock commands and newsfeed delivery without Discord/network I/O."""
import asyncio
import os
from pathlib import Path
import sys
import time
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import discord
from discord import app_commands
from cogs.clock import ClockCog, DEFAULT_STATE, time_phase
from stalker_bot import pda
from stalker_bot.newsfeed import Transmission


def interaction():
    return SimpleNamespace(response=SimpleNamespace(is_done=lambda: False, send_message=AsyncMock()),
                           followup=SimpleNamespace(send=AsyncMock()))


def clock():
    cog = ClockCog.__new__(ClockCog)
    cog._pending_rollovers = []
    cog.state = {**DEFAULT_STATE, "channel_id": 900}
    cog.lock = asyncio.Lock()
    cog.dispatch_lock = asyncio.Lock()
    cog._clock_anchor = time.monotonic()
    cog._last_activity_mono = cog._clock_anchor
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

    def test_newsfeed_compact_body_author_and_no_footer(self):
        cog = clock()
        for header in ("PDA // ZONE DISPATCH", "PDA // TIME CORRECTION"):
            e = cog.build_embed(header)
            self.assertIsNone(e.title)
            self.assertEqual(e.description, "Stay frosty.")
            self.assertEqual(e.author.name, "[12:00] - Strelok, Loner")
            self.assertEqual(e.colour, pda.COLOUR)
            self.assertNotIn("footer", e.to_dict())
            self.assertEqual(e.fields, [])
            self.assertFalse(e.thumbnail)

    def test_long_escaped_chatter_stays_within_discord_limits(self):
        e = clock().build_embed(transmission=("N" * 301, "*\n" * 1500))
        self.assertLessEqual(len(e.description), 4096)
        self.assertLessEqual(len(e.author.name), 256)
        self.assertLessEqual(len(e), 6000)


class PDACommandsTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        # Delivery persists activity now; offline tests must not touch live state.json.
        self.save = patch("cogs.clock.save_state").start()
        self.addCleanup(patch.stopall)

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
        self.assertEqual({k: v for k, v in cog.state.items() if k != "last_rollover_quote"},
                         dict(day=3, hour=1, minute=0, paused=True, channel_id=901, last_activity_at=None))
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
        self.assertEqual(cog.webhook.send.call_args.kwargs["embed"].description,
                         cog.bot.get_channel.return_value.send.call_args.kwargs["embed"].description)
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
        cog.newsfeed.dispatch.assert_called_once_with(allow_conversation=False, allow_events=False)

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


class RPClockTimingTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.now = 0.0
        self.cog = clock()
        self.cog._clock_anchor = 0.0
        self.cog._last_activity_mono = 0.0
        self.cog.state.update(hour=17, minute=1)
        self.saved = []
        patches = [patch("cogs.clock.monotonic", side_effect=lambda: self.now),
                   patch("cogs.clock.wall_time", side_effect=lambda: 1700000000 + self.now),
                   patch("cogs.clock.IDLE_SECONDS", 600),
                   patch("cogs.clock.save_state", side_effect=lambda s: self.saved.append(dict(s)))]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def headers(self, webhook=False):
        sender = self.cog.webhook.send if webhook else self.cog.bot.get_channel.return_value.send
        return [c.kwargs["embed"].author.name for c in sender.call_args_list]

    async def elapse(self, seconds):
        self.now += seconds

    async def test_chain_uses_elapsed_minutes_at_each_send_in_both_modes(self):
        for webhook in (False, True):
            self.now = 0
            self.cog = clock()
            self.cog._clock_anchor = self.cog._last_activity_mono = 0
            self.cog.state.update(hour=17, minute=1)
            if webhook:
                self.cog.webhook = SimpleNamespace(send=AsyncMock())
            self.cog.newsfeed.dispatch.return_value = [Transmission("A", "First"),
                Transmission("B", "Quick", 5), Transmission("A", "Later", 180)]
            with patch("cogs.clock.asyncio.sleep", side_effect=self.elapse):
                self.assertTrue(await self.cog.post_dispatch())
            self.assertEqual(self.headers(webhook), ["[17:01] - A, Loner", "[17:01] - B, Loner", "[17:04] - A, Loner"])
            self.assertEqual(self.cog.state["last_activity_at"], 1700000185)
            self.assertEqual(self.saved[-1], self.cog.state)

    async def test_separate_dispatches_three_minutes_apart_and_fractional_carry(self):
        await self.cog.post_dispatch()
        self.now = 180
        await self.cog.post_dispatch()
        self.assertTrue(self.headers()[-1].startswith("[17:04]"))
        for _ in range(12):
            self.now += 5
            await self.cog.post_dispatch()
        self.assertTrue(self.headers()[-1].startswith("[17:05]"))

    async def test_chatter_rolls_minute_hour_and_day(self):
        self.cog.state.update(hour=23, minute=59)
        self.now = 180
        await self.cog.post_dispatch()
        self.assertTrue(self.headers()[-1].startswith("[00:02]"))
        self.assertEqual(self.cog.state["day"], 2)

    async def test_idle_hour_only_at_or_after_configured_boundary_without_double_count(self):
        for elapsed, expected in [(599, (17,10)), (600, (18,1)), (601, (18,1))]:
            self.cog.state.update(hour=17, minute=1)
            self.cog._clock_anchor = self.cog._last_activity_mono = 0
            self.now = elapsed
            await self.cog.post_dispatch(idle_bump=True)
            self.assertEqual((self.cog.state["hour"],self.cog.state["minute"]),expected)
        with patch("cogs.clock.IDLE_SECONDS", 180):
            self.cog.state.update(hour=17, minute=1)
            self.cog._clock_anchor = self.cog._last_activity_mono = 0
            self.now = 180
            await self.cog.post_dispatch(idle_bump=True)
            self.assertEqual(self.cog.state["hour"],18)

    async def test_activity_refreshes_idle_window_and_blocks_hour_jump(self):
        self.now = 540
        await self.cog.post_dispatch()
        self.now = 600
        await self.cog.post_dispatch(idle_bump=True)
        self.assertTrue(self.headers()[-1].startswith("[17:11]"))
        self.assertEqual(self.cog._last_activity_mono,600)

    async def test_failure_does_not_refresh_activity_and_retry_restamps(self):
        self.cog.state["last_activity_at"] = 1700000000
        self.cog.state["channel_id"] = None
        self.now = 200
        self.assertFalse(await self.cog.post_dispatch())
        self.assertEqual(self.cog.state["last_activity_at"],1700000000)
        self.assertEqual(self.cog._last_activity_mono,0)
        self.cog.state["channel_id"] = 900
        async def failure(**kwargs):
            self.now += 180
            raise OSError("offline")
        self.cog.webhook = SimpleNamespace(send=AsyncMock(side_effect=failure))
        self.assertTrue(await self.cog.post_dispatch())
        self.assertTrue(self.headers(True)[-1].startswith("[17:04]"))
        self.assertTrue(self.headers()[-1].startswith("[17:07]"))

    async def test_pause_resume_and_manual_set_reset_elapsed_anchor(self):
        self.now = 30
        await ClockCog.pausetime.callback(self.cog, interaction())
        self.now = 3600
        self.assertFalse(await self.cog.post_dispatch(idle_bump=True))
        await self.cog.post_dispatch()  # Explicit posts while paused retain RP time.
        self.assertTrue(self.headers()[-1].startswith("[17:01]"))
        await ClockCog.pausetime.callback(self.cog, interaction())
        self.now += 60
        await self.cog.post_dispatch()
        self.assertTrue(self.headers()[-1].startswith("[17:02]"))
        self.now += 180
        await ClockCog.settime.callback(self.cog, interaction(), day=4,hour=8,minute=11)
        await self.cog.post_dispatch()
        self.assertTrue(self.headers()[-1].startswith("[08:11]"))

    async def test_rate_limit_retry_after_is_respected_and_retry_timestamp_refreshes(self):
        for webhook in (False,True):
            self.now = 0
            self.cog = clock()
            self.cog._clock_anchor = self.cog._last_activity_mono = 0
            self.cog.state.update(hour=17,minute=1)
            if webhook:
                self.cog.webhook = SimpleNamespace(send=AsyncMock())
            sender = self.cog.webhook.send if webhook else self.cog.bot.get_channel.return_value.send
            sender.side_effect = [discord.HTTPException(SimpleNamespace(status=429,reason="Too Many Requests",
                headers={"Retry-After":"180"}),"Slow down"),None]
            with patch("cogs.clock.asyncio.sleep",side_effect=self.elapse) as sleep:
                self.assertTrue(await self.cog.post_dispatch())
                sleep.assert_awaited_once_with(180)
            self.assertEqual([c.kwargs["embed"].author.name for c in sender.call_args_list],
                             ["[17:01] - Strelok, Loner","[17:04] - Strelok, Loner"])
            self.assertEqual(self.cog._last_activity_mono,180)
            if webhook:
                self.cog.bot.get_channel.assert_not_called()

    async def test_exhausted_rate_limit_does_not_crash_next_scheduled_dispatch(self):
        for webhook in (False,True):
            self.cog = clock()
            self.cog._clock_anchor = self.cog._last_activity_mono = self.now
            if webhook:
                self.cog.webhook = SimpleNamespace(send=AsyncMock())
            sender = self.cog.webhook.send if webhook else self.cog.bot.get_channel.return_value.send
            sender.side_effect = discord.RateLimited(2)
            with patch("cogs.clock.asyncio.sleep",side_effect=self.elapse) as sleep:
                self.assertFalse(await self.cog.post_dispatch())
                self.assertEqual(sleep.await_count,3)
                self.assertEqual(sender.await_count,3)
                self.assertIsNone(self.cog.state["last_activity_at"])
                if webhook:
                    self.cog.bot.get_channel.assert_not_called()
                sender.side_effect = None
                await ClockCog.clock_loop.coro(self.cog)
                self.assertEqual(sender.await_count,4)
                self.assertIsNotNone(self.cog.state["last_activity_at"])

    async def test_scheduled_idle_check_waits_for_chain_and_uses_latest_activity(self):
        waiting, release = asyncio.Event(), asyncio.Event()
        real_sleep = asyncio.sleep
        async def delayed_reply(seconds):
            self.now += seconds
            waiting.set()
            await release.wait()
        self.cog.newsfeed.dispatch.side_effect = [
            [Transmission("A","First"),Transmission("B","Later",700)],
            [Transmission("C","Next dispatch")]]
        with patch("cogs.clock.asyncio.sleep",side_effect=delayed_reply):
            chain = asyncio.create_task(self.cog.post_dispatch())
            await waiting.wait()
            scheduled = asyncio.create_task(self.cog.post_dispatch(idle_bump=True))
            await real_sleep(0)
            self.assertFalse(scheduled.done())
            release.set()
            await asyncio.gather(chain,scheduled)
        self.assertEqual(self.headers(), ["[17:01] - A, Loner", "[17:12] - B, Loner", "[17:12] - C, Loner"])

    async def test_successful_webhook_is_not_resent_if_activity_save_fails(self):
        self.cog.webhook = SimpleNamespace(send=AsyncMock())
        with patch("cogs.clock.save_state",side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                await self.cog.post_dispatch()
        self.cog.webhook.send.assert_awaited_once()
        self.cog.bot.get_channel.assert_not_called()


if __name__ == "__main__":
    unittest.main()
