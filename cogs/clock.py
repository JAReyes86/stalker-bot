"""
Zone clock cog.

Every 2-4 REAL hours (re-randomized each tick) the in-universe clock advances
one hour and a PDA dispatch is posted to the configured newsfeed channel.
State persists in data/state.json (atomic writes).
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import random
import tempfile
from pathlib import Path
from typing import Any

import discord
from discord import app_commands
from discord.ext import commands, tasks
import pda
from newsfeed import Newsfeed

log = logging.getLogger(__name__)

STATE_PATH = Path(__file__).resolve().parent.parent / "data" / "state.json"
DEFAULT_STATE: dict[str, Any] = {"day": 1, "hour": 12, "minute": 0, "channel_id": None, "paused": False}

# Testing: set CLOCK_TEST_MINUTES=1 in .env to tick every minute instead of every 2-4 hours.
TEST_INTERVAL_MINUTES = float(os.getenv("CLOCK_TEST_MINUTES", "0") or 0)

# ---------------------------------------------------------------------------
# State helpers
# ---------------------------------------------------------------------------
def _valid(raw: Any) -> bool:
    try:
        return (
            isinstance(raw, dict)
            and isinstance(raw["day"], int) and raw["day"] >= 1
            and isinstance(raw["hour"], int) and 0 <= raw["hour"] <= 23
            and isinstance(raw["minute"], int) and 0 <= raw["minute"] <= 59
            and isinstance(raw["paused"], bool)
            and (raw.get("channel_id") is None or isinstance(raw["channel_id"], int))
        )
    except KeyError:
        return False


def load_state(path: Path = STATE_PATH) -> dict[str, Any]:
    """Load state; on a missing/corrupt file fall back to Day 1, 12:00 and rewrite it."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if _valid(raw):
            return {"channel_id": None, **raw}
        log.warning("state.json has invalid values; resetting to defaults.")
    except FileNotFoundError:
        log.info("state.json missing; creating with defaults.")
    except (json.JSONDecodeError, OSError, UnicodeDecodeError):
        log.warning("state.json corrupted; resetting to defaults.")
    state = dict(DEFAULT_STATE)
    save_state(state, path)
    return state


def save_state(state: dict[str, Any], path: Path = STATE_PATH) -> None:
    """Atomic write: temp file in the same directory, fsync, then os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".state-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def advance(state: dict[str, Any], hours: int) -> None:
    """Advance the clock in place, wrapping 23:00 -> 00:00 and incrementing the day."""
    total = state["hour"] + hours
    state["day"] += total // 24
    state["hour"] = total % 24


def time_phase(hour: int) -> str:
    if 5 <= hour < 8:
        return "Dawn breaks over the Zone."
    if 8 <= hour < 17:
        return "Daylight. Visibility good."
    if 17 <= hour < 21:
        return "Dusk. Shadows lengthen."
    return "Night. The Zone is awake."


# ---------------------------------------------------------------------------
# Cog
# ---------------------------------------------------------------------------
class ClockCog(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.newsfeed = Newsfeed()
        self.webhook = None
        webhook_url = os.getenv("PDA_WEBHOOK_URL", "").strip()
        if webhook_url:
            try:
                self.webhook = discord.Webhook.from_url(webhook_url, client=bot)
            except ValueError:
                log.warning("Invalid PDA_WEBHOOK_URL; using bot channel posting.")
        self.state = load_state()
        self.lock = asyncio.Lock()
        self.dispatch_lock = asyncio.Lock()
        self._first_run = True

    async def cog_load(self) -> None:
        self.clock_loop.start()

    async def cog_unload(self) -> None:
        self.clock_loop.cancel()

    # -- dispatch --------------------------------------------------------
    def build_embed(self, header: str = "PDA // ZONE DISPATCH", *,
                    transmission: tuple[str, str] | None = None) -> discord.Embed:
        s = self.state
        speaker, chatter = transmission or self.newsfeed.transmission()
        result = pda.embed(
            header.removeprefix("PDA // "),
            description=(
                f"**Zone time:** `{s['hour']:02d}:{s['minute']:02d}`\n"
                f"**Day:** `{s['day']}`\n\n"
                f"*{time_phase(s['hour'])}*\n" + "\n".join("> " + pda.text(line) for line in chatter.splitlines())
            ),
        )

        result.description = result.description[:4096]
        result.set_author(name=speaker[:256])
        return result

    async def cog_app_command_error(self, interaction, error):
        await pda.command_error(interaction, error)

    async def post_dispatch(self, header: str = "PDA // ZONE DISPATCH") -> bool:
        """Serialize complete conversations; a failed turn aborts the remaining chain."""
        async with self.dispatch_lock:
            turns = self.newsfeed.dispatch(allow_conversation=header == "PDA // ZONE DISPATCH")
            for turn in turns:
                if turn.delay:
                    await asyncio.sleep(turn.delay)
                if not await self._post_transmission(header, (turn.speaker, turn.text)):
                    return False
            return True

    async def _post_transmission(self, header: str, transmission: tuple[str, str]) -> bool:
        """Retry the same turn via the bot channel when webhook delivery fails."""
        message = self.build_embed(header, transmission=transmission)
        if self.webhook is not None:
            try:
                await self.webhook.send(embed=message, username=transmission[0][:80],
                                        allowed_mentions=discord.AllowedMentions.none(), wait=True)
                return True
            except Exception:
                # Delivery must not stop time progression, including transport errors.
                # Do not log webhook exceptions: their URLs contain credentials.
                log.warning("PDA webhook delivery failed; trying the configured bot channel.")
        channel_id = self.state.get("channel_id")
        if not channel_id:
            log.warning("No newsfeed channel set; use /setchannel.")
            return False
        channel = self.bot.get_channel(channel_id)
        try:
            if channel is None:
                channel = await self.bot.fetch_channel(channel_id)
            await channel.send(embed=message, allowed_mentions=discord.AllowedMentions.none())  # type: ignore[union-attr]
            return True
        except (discord.HTTPException, AttributeError, OSError) as exc:
            log.error("Could not post to channel %s: %s", channel_id, exc)
            return False

    # -- background loop ---------------------------------------------------
    @tasks.loop(hours=3)
    async def clock_loop(self) -> None:
        # tasks.loop fires once immediately on start; skip that so a restart doesn't tick.
        if self._first_run:
            self._first_run = False
        elif not self.state["paused"]:
            async with self.lock:
                advance(self.state, 1)
                save_state(self.state)
            await self.post_dispatch()
        # Next tick in a random 2-4 real hours.
        if TEST_INTERVAL_MINUTES > 0:
            self.clock_loop.change_interval(minutes=TEST_INTERVAL_MINUTES)
        else:
            # Next tick in a random 2-4 real hours.
            self.clock_loop.change_interval(hours=random.uniform(2, 4))

    @clock_loop.before_loop
    async def before_clock_loop(self) -> None:
        await self.bot.wait_until_ready()

    @clock_loop.error
    async def clock_loop_error(self, exc: BaseException) -> None:
        log.exception("Clock loop error", exc_info=exc)

    @app_commands.command(name="zonetime", description="Show the current Zone clock and automatic tick status.")
    async def zonetime(self, interaction: discord.Interaction) -> None:
        s = self.state
        await pda.send(interaction, pda.embed("ZONE CLOCK",
            pda.line("Zone time", f"{s['hour']:02d}:{s['minute']:02d}") + "\n" + pda.line("Day", s['day']),
            status="PAUSED" if s["paused"] else "RUNNING"))

    # -- GM commands -------------------------------------------------------
    @app_commands.command(name="setchannel", description="GM: set the #pda-newsfeed channel.")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def setchannel(self, interaction: discord.Interaction, channel: discord.TextChannel) -> None:
        async with self.lock:
            self.state["channel_id"] = channel.id
            save_state(self.state)
        await pda.send(interaction, pda.embed("ZONE DISPATCH", pda.line("Newsfeed", channel.name),
                                            status="PDA newsfeed channel configured."))

    @app_commands.command(name="settime", description="GM: set the Zone clock.")
    @app_commands.describe(day="Day number", hour="Hour (0-23)", minute="Minute (0-59)",
                           post="Also post an update to the newsfeed")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def settime(self, interaction: discord.Interaction,
                      day: app_commands.Range[int, 1, 100000],
                      hour: app_commands.Range[int, 0, 23],
                      minute: app_commands.Range[int, 0, 59] = 0,
                      post: bool = False) -> None:
        async with self.lock:
            self.state.update(day=day, hour=hour, minute=minute)
            save_state(self.state)
        await pda.send(interaction, pda.embed("ZONE CLOCK", pda.line("Zone time", f"{hour:02d}:{minute:02d}") +
                       "\n" + pda.line("Day", day), status="Zone clock set."))
        if post:
            await self.post_dispatch("PDA // TIME CORRECTION")

    @app_commands.command(name="advancetime", description="GM: advance the Zone clock by N in-world hours.")
    @app_commands.describe(hours="Hours to advance", post="Post an update to the newsfeed")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def advancetime(self, interaction: discord.Interaction,
                          hours: app_commands.Range[int, 1, 720], post: bool = True) -> None:
        async with self.lock:
            advance(self.state, hours)
            save_state(self.state)
        s = self.state
        await pda.send(interaction, pda.embed("ZONE CLOCK", pda.line("Zone time", f"{s['hour']:02d}:{s['minute']:02d}") +
                       "\n" + pda.line("Day", s['day']) + "\n" + pda.line("Hours advanced", hours),
                       status="Zone clock advanced."))
        if post:
            await self.post_dispatch()

    @app_commands.command(name="pausetime", description="GM: pause or resume the automatic Zone clock.")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def pausetime(self, interaction: discord.Interaction) -> None:
        async with self.lock:
            self.state["paused"] = not self.state["paused"]
            save_state(self.state)
        await pda.send(interaction, pda.embed("ZONE CLOCK", pda.line("Clock", "PAUSED" if self.state["paused"] else "RUNNING"),
                                            status="Automatic clock status updated."))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(ClockCog(bot))
