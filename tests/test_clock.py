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

from bot import StalkerBot
from cogs.clock import ClockCog, DEFAULT_STATE, advance, load_state, save_state, time_phase, idle_window_seconds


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
                    expected = {"setchannel", "settime", "advancetime", "pausetime", "zonetime"}
                    assert {c.name for c in bot.tree.get_commands()} == expected
                    bot.tree.sync = AsyncMock(return_value=[])
                    with patch.object(bot, "load_extension", new=AsyncMock()):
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

    async def test_restart_skip_pause_and_tick(self):
        cog = ClockCog.__new__(ClockCog)
        cog.state = {**DEFAULT_STATE, "hour": 23}
        cog.lock = asyncio.Lock()
        cog._first_run = True
        cog.post_dispatch = AsyncMock()
        cog.clock_loop.change_interval = Mock()
        with patch("cogs.clock.save_state") as save, patch("cogs.clock.TEST_INTERVAL_MINUTES", 0), \
             patch("cogs.clock.random.uniform", return_value=2.5):
            await ClockCog.clock_loop.coro(cog)
            self.assertEqual(cog.state["hour"], 23)
            save.assert_not_called()
            cog.state["paused"] = True
            await ClockCog.clock_loop.coro(cog)
            cog.post_dispatch.assert_not_awaited()
            cog.state["paused"] = False
            await ClockCog.clock_loop.coro(cog)
            # Dispatch owns the serialized idle check and minute accounting.
            self.assertEqual((cog.state["day"], cog.state["hour"]), (1, 23))
            save.assert_not_called()
            cog.post_dispatch.assert_awaited_once_with(idle_bump=True)
            cog.clock_loop.change_interval.assert_called_with(hours=2.5)
        with patch("cogs.clock.TEST_INTERVAL_MINUTES", 1):
            cog.state["paused"] = True
            await ClockCog.clock_loop.coro(cog)
            cog.clock_loop.change_interval.assert_called_with(minutes=1)
