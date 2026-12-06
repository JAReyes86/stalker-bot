"""Clock persistence, scheduling and the daemon's extension boundary."""
import asyncio
import json
from pathlib import Path
import tempfile
import subprocess
import sys
import textwrap
import unittest
from unittest.mock import AsyncMock, Mock, patch

import discord

from bot import StalkerBot
from stalker_bot.bot_config import NEWSFEED_WEIGHTS
from cogs.clock import ClockCog, DEFAULT_STATE, ROLLOVER_QUOTES, advance, load_state, save_state, time_phase, idle_window_seconds
from stalker_bot.newsfeed import Newsfeed, Transmission


class StateTests(unittest.TestCase):
    def test_state_roundtrip_and_missing_state_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "nested" / "state.json"
            state = load_state(path)
            self.assertEqual(state, DEFAULT_STATE)
            state.update(day=7, hour=23, minute=59, paused=True, channel_id=42)
            save_state(state, path)
            self.assertEqual(load_state(path), state)
            self.assertEqual(list(path.parent.glob(".state-*")), [])

    def test_invalid_and_corrupt_json_reset_safely(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.json"
            for raw in ("{", "[]", "null", json.dumps({**DEFAULT_STATE, "hour": 24}),
                        json.dumps({**DEFAULT_STATE, "paused": "yes"})):
                with self.subTest(raw=raw):
                    path.write_text(raw, encoding="utf-8")
                    self.assertEqual(load_state(path), DEFAULT_STATE)
                    self.assertEqual(json.loads(path.read_text()), DEFAULT_STATE)

    def test_old_state_without_channel_is_supported(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.json"
            state = {k: v for k, v in DEFAULT_STATE.items() if k != "channel_id"}
            path.write_text(json.dumps(state), encoding="utf-8")
            self.assertEqual(load_state(path), DEFAULT_STATE)

    def test_advance_wraps_days_and_preserves_minutes(self):
        state = {**DEFAULT_STATE, "hour": 23, "minute": 37}
        advance(state, 50)
        self.assertEqual((state["day"], state["hour"], state["minute"]), (4, 1, 37))

    def test_minute_rollover_and_multiple_days(self):
        state = {**DEFAULT_STATE, "hour":23,"minute":59}
        advance(state,minutes=1)
        self.assertEqual((state["day"],state["hour"],state["minute"]),(2,0,0))
        advance(state,minutes=24*60+125)
        self.assertEqual((state["day"],state["hour"],state["minute"]),(3,2,5))

    def test_activity_timestamp_migrates_and_roundtrips(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"state.json"
            legacy = {k:v for k,v in DEFAULT_STATE.items() if k != "last_activity_at"}
            path.write_text(json.dumps(legacy),encoding="utf-8")
            self.assertIsNone(load_state(path)["last_activity_at"])
            state = {**legacy,"last_activity_at":1700000000.5}
            save_state(state,path)
            self.assertEqual(load_state(path),state)
            for value in ("yesterday",-1,float("inf"),float("nan"),True):
                path.write_text(json.dumps({**legacy,"last_activity_at":value}),encoding="utf-8")
                self.assertEqual(load_state(path),DEFAULT_STATE)

    def test_configurable_idle_window_rejects_invalid_values(self):
        self.assertEqual(idle_window_seconds("3"),180)
        for value in ("bad","0","-1","nan","inf"):
            self.assertEqual(idle_window_seconds(value),600)

    def test_phase_boundaries(self):
        for hour, phase in ((4, "Night"), (5, "Dawn"), (7, "Dawn"), (8, "Daylight"),
                            (16, "Daylight"), (17, "Dusk"), (20, "Dusk"), (21, "Night")):
            self.assertTrue(time_phase(hour).startswith(phase))

    def test_failed_atomic_replace_preserves_previous_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.json"
            save_state(DEFAULT_STATE, path)
            with patch("cogs.clock.os.replace", side_effect=OSError("disk")):
                with self.assertRaises(OSError):
                    save_state({**DEFAULT_STATE, "day": 5}, path)
            self.assertEqual(load_state(path), DEFAULT_STATE)
            self.assertEqual(list(path.parent.glob(".state-*")), [])


class DaemonTests(unittest.IsolatedAsyncioTestCase):
    async def test_all_event_categories_send_through_standard_dispatch(self):
        channel = Mock(send=AsyncMock())
        bot = Mock()
        bot.get_channel.return_value = channel
        state = {**DEFAULT_STATE, "day": 2, "hour": 9, "minute": 12, "channel_id": 42}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "data").mkdir()
            (root / "data" / "pda_event_pools.json").write_text('{"sectors": ["Radar"]}', encoding="utf-8")
            feed = Newsfeed(root)
            with patch("cogs.clock.load_state", return_value=state), \
                 patch.dict("os.environ", {"PDA_WEBHOOK_URL": ""}), patch("cogs.clock.save_state"), \
                 patch("cogs.clock.monotonic", return_value=100), \
                 patch("cogs.clock.asyncio.sleep", new_callable=AsyncMock) as sleep, \
                 patch("stalker_bot.newsfeed.random.choice", side_effect=lambda values: values[0]):
                cog = ClockCog(bot, newsfeed=feed)
                for category, expected in (("fights", "Heavy shooting"), ("death_reports", "Confirmed dead"),
                                           ("obituaries", "We were drinking"), ("loot_found", "off a body")):
                    with self.subTest(category=category):
                        weights = {key: key == category for key in NEWSFEED_WEIGHTS}
                        feed.config_path.write_text(json.dumps({"newsfeed_weights": weights, "semetsky_chance": 0}), encoding="utf-8")
                        channel.send.reset_mock()
                        if category == "fights":
                            response = Mock(status=429, reason="Too Many Requests", headers={"Retry-After": "7"})
                            channel.send.side_effect = [discord.HTTPException(response, "Slow down"), None]
                        else:
                            channel.send.side_effect = None
                        self.assertTrue(await cog.post_dispatch())
                        embeds = [call.kwargs["embed"] for call in channel.send.await_args_list]
                        self.assertEqual(len(embeds), 2 if category == "fights" else 1)
                        self.assertEqual(embeds[0].description, embeds[-1].description)
                        self.assertIn(expected, embeds[-1].description)
                        self.assertIn("Radar", embeds[-1].description)
                        self.assertTrue(embeds[-1].author.name.startswith("[09:12]"))
                        self.assertIsNotNone(state["last_activity_at"])
                sleep.assert_awaited_once_with(7)

    async def test_rollover_delivery_and_quote_rotation(self):
        channel = Mock()
        channel.send = AsyncMock()
        bot = Mock()
        bot.get_channel.return_value = channel
        state = {**DEFAULT_STATE, "hour": 23, "minute": 55, "channel_id": 42}
        with patch("cogs.clock.load_state", return_value=state), patch.dict("os.environ", {"PDA_WEBHOOK_URL": ""}):
            cog = ClockCog(bot)
        self.assertEqual(cog._pending_rollovers, [])
        cog._advance_clock(minutes=5)
        self.assertEqual((state["day"], state["hour"], state["minute"]), (2, 0, 0))
        self.assertTrue(await cog._flush_rollovers())
        embed = channel.send.await_args.kwargs["embed"]
        quote, day = embed.description.split("\n\n")
        self.assertIn(quote, ROLLOVER_QUOTES)
        self.assertEqual(day, "Day 2.")
        self.assertTrue(await cog._flush_rollovers())
        self.assertEqual(channel.send.await_count, 1)
        self.assertEqual(len(set(ROLLOVER_QUOTES)), 7)
        previous = quote
        for _ in range(100):
            cog._advance_clock(hours=24)
            current = cog._pending_rollovers[-1][1]
            self.assertNotEqual(current, previous)
            self.assertIn(current, ROLLOVER_QUOTES)
            previous = current

    async def test_idle_rollover_posts_before_chatter(self):
        channel = Mock()
        channel.send = AsyncMock()
        bot = Mock()
        bot.get_channel.return_value = channel
        state = {**DEFAULT_STATE, "hour": 23, "minute": 55, "channel_id": 42}
        with patch("cogs.clock.load_state", return_value=state), patch.dict("os.environ", {"PDA_WEBHOOK_URL": ""}), patch("cogs.clock.save_state"):
            cog = ClockCog(bot)
            cog._last_activity_mono -= 10000
            cog.newsfeed.dispatch = Mock(return_value=[Transmission("Stalker", "Hello")])
            self.assertTrue(await cog.post_dispatch(idle_bump=True))
        self.assertEqual((state["day"], state["hour"], state["minute"]), (2, 0, 55))
        self.assertTrue(channel.send.await_args_list[0].kwargs["embed"].description.endswith("\n\nDay 2."))
        self.assertEqual(channel.send.await_count, 2)

    async def test_only_clock_commands_load_without_removed_modules(self):
        # Extension unloading removes its module from sys.modules. Keep that
        # lifecycle in a child process so other tests retain patchable globals.
        script = textwrap.dedent("""
            import asyncio
            import discord
            from unittest.mock import AsyncMock, patch
            from bot import EXTENSIONS, StalkerBot
            from cogs.clock import ClockCog, DEFAULT_STATE

            async def verify():
                assert EXTENSIONS == ("cogs.clock",)
                bot = StalkerBot(123)
                try:
                    with patch("cogs.clock.load_state", return_value=dict(DEFAULT_STATE)), \
                         patch.object(ClockCog, "cog_load", new=AsyncMock()), \
                         patch.dict("os.environ", {"PDA_WEBHOOK_URL": ""}):
                        for extension in EXTENSIONS:
                            await bot.load_extension(extension)
                    assert set(bot.cogs) == {"ClockCog"}
                    assert bot.cogs["ClockCog"].newsfeed is bot.newsfeed
                    expected = {"setchannel", "settime", "advancetime", "pausetime", "zonetime"}
                    assert {c.name for c in bot.tree.get_commands()} == expected
                    bot.tree.sync = AsyncMock(return_value=[])
                    with patch.object(bot, "load_extension", new=AsyncMock()), patch.object(bot, "start_trader_api", new=AsyncMock()):
                        await bot.setup_hook()
                    assert {c.name for c in bot.tree.get_commands(guild=discord.Object(id=123))} == expected
                finally:
                    await bot.close()
            asyncio.run(verify())
        """)
        result = await asyncio.to_thread(subprocess.run, [sys.executable, "-c", script], cwd=Path(__file__).resolve().parents[1],
                                text=True, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    async def test_invalid_webhook_configuration_uses_bot_mode(self):
        with patch("cogs.clock.load_state", return_value=dict(DEFAULT_STATE)), \
             patch.dict("os.environ", {"PDA_WEBHOOK_URL": "invalid"}):
            bot = StalkerBot(123)
            try:
                self.assertIsNone(ClockCog(bot).webhook)
            finally:
                await bot.close()

    async def test_restart_restores_idle_age_without_adding_offline_minutes(self):
        state = {**DEFAULT_STATE,"hour":17,"minute":1,"last_activity_at":1000}
        with patch("cogs.clock.load_state",return_value=state), \
             patch("cogs.clock.monotonic",return_value=100), \
             patch("cogs.clock.wall_time",return_value=1300), \
             patch.dict("os.environ",{"PDA_WEBHOOK_URL":""}):
            cog = ClockCog(Mock())
        self.assertEqual(cog._clock_anchor,100)
        self.assertEqual(cog._last_activity_mono,-200)
        self.assertEqual((cog.state["hour"],cog.state["minute"]),(17,1))

    async def test_scheduler_waits_before_dispatch_and_skips_paused_posts(self):
        cog = ClockCog.__new__(ClockCog)
        cog.state = dict(DEFAULT_STATE)
        cog.post_dispatch = AsyncMock()
        with patch("cogs.clock.DISPATCH_DELAY_RANGE", (10,300)), \
             patch("cogs.clock.random.uniform", side_effect=[10,300,155]) as sample, \
             patch("cogs.clock.asyncio.sleep",new_callable=AsyncMock) as sleep:
            await ClockCog.clock_loop.coro(cog)
            sleep.assert_awaited_once_with(10)
            cog.post_dispatch.assert_awaited_once_with(idle_bump=True)
            cog.state["paused"] = True
            await ClockCog.clock_loop.coro(cog)
            self.assertEqual(cog.post_dispatch.await_count,1)
            cog.state["paused"] = False
            await ClockCog.clock_loop.coro(cog)
            self.assertEqual([c.args[0] for c in sleep.await_args_list],[10,300,155])
            self.assertEqual(cog.post_dispatch.await_count,2)
            self.assertEqual(sample.call_args_list,[unittest.mock.call(10,300)]*3)

    async def test_next_delay_starts_after_previous_dispatch_finishes(self):
        cog = ClockCog.__new__(ClockCog)
        cog.state = dict(DEFAULT_STATE)
        events = []
        async def wait(seconds):
            events.append("wait")
        async def dispatch(**kwargs):
            events.extend(["conversation starts","conversation ends"])
        cog.post_dispatch = AsyncMock(side_effect=dispatch)
        with patch("cogs.clock.asyncio.sleep",side_effect=wait):
            await ClockCog.clock_loop.coro(cog)
            await ClockCog.clock_loop.coro(cog)
        self.assertEqual(events,["wait","conversation starts","conversation ends"]*2)
