"""Persistent RP minutes, idle hour fallback, and serialized NPC delivery."""
from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import random
import tempfile
from time import monotonic, time as wall_time
from pathlib import Path
from typing import Any, TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands, tasks
from stalker_bot import ROOT, pda
from stalker_bot.bot_config import load_config
from stalker_bot.newsfeed import Newsfeed, Transmission
from stalker_bot.pacing import DISPATCH_DELAY_RANGE
from stalker_bot.utils import choose_other, clean_message, read_json, run_serialized

if TYPE_CHECKING:
    from bot import StalkerBot

log = logging.getLogger(__name__)

STATE_PATH = ROOT / "data" / "state.json"
DEFAULT_STATE: dict[str, Any] = {"day": 1, "hour": 12, "minute": 0, "channel_id": None, "paused": False, "last_activity_at": None}

def idle_window_seconds(value: str) -> float:
    """Convert the configured idle threshold to seconds."""
    try:
        minutes = float(value)
        if math.isfinite(minutes) and minutes > 0:
            return minutes * 60
    except ValueError:
        pass
    log.warning("Invalid PDA_IDLE_MINUTES; using 10 minutes.")
    return 600


ROLLOVER_QUOTES = (
    "The Zone wakes beneath a veil of mist, hiding the anomalies until the light finds them.",
    "The Zone grows quiet as distant howling fades into the morning wind.",
    "The Zone stirs, and the Geiger clicks settle into a slow, uneven rhythm.",
    "The Zone wears a pale new sky, its clouds twisting above the abandoned fields.",
    "The Zone watches as stalkers break camp and scatter along the wet tracks.",
    "The Zone breathes cold air through the ruins while embers die in the ash.",
    "The Zone lets the first light touch the rusted fences and empty roads.",
)

IDLE_SECONDS = idle_window_seconds(os.getenv("PDA_IDLE_MINUTES", "10"))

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
            and (raw.get("last_activity_at") is None or (
                type(raw["last_activity_at"]) in (int, float)
                and math.isfinite(raw["last_activity_at"]) and raw["last_activity_at"] >= 0))
            and (raw.get("channel_id") is None or isinstance(raw["channel_id"], int))
        )
    except KeyError:
        return False


def load_state(path: Path = STATE_PATH) -> dict[str, Any]:
    """Load state; on a missing/corrupt file fall back to Day 1, 12:00 and rewrite it."""
    try:
        raw = read_json(path)
        if _valid(raw):
            return {**DEFAULT_STATE, **raw}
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


def advance(state: dict[str, Any], hours: int = 0, *, minutes: int = 0) -> None:
    """Advance whole RP minutes, carrying through hour and campaign-day boundaries."""
    total = state["hour"] * 60 + state["minute"] + hours * 60 + minutes
    days, minute_of_day = divmod(total, 24 * 60)
    state["day"] += days
    state["hour"], state["minute"] = divmod(minute_of_day, 60)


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
    """Own the Zone clock, slash commands, and serialized delivery queue."""

    def __init__(
        self, bot: commands.Bot, *, newsfeed: Newsfeed | None = None,
        state: dict[str, Any] | None = None,
    ) -> None:
        self.bot = bot
        self.newsfeed = newsfeed if newsfeed is not None else Newsfeed()
        self.webhook = None
        webhook_url = os.getenv("PDA_WEBHOOK_URL", "").strip()
        if webhook_url:
            try:
                self.webhook = discord.Webhook.from_url(webhook_url, client=bot)
            except ValueError:
                log.warning("Invalid PDA_WEBHOOK_URL; using bot channel posting.")
        self.state = load_state() if state is None else state
        self.lock = asyncio.Lock()
        self.dispatch_lock = asyncio.Lock()
        self._pending_rollovers: list[tuple[int, str]] = []
        self._clock_anchor = monotonic()
        last_activity = self.state["last_activity_at"]
        age = max(0, wall_time() - last_activity) if last_activity is not None else 0
        self._last_activity_mono = self._clock_anchor - age

    async def cog_load(self) -> None:
        self.clock_loop.start()

    async def cog_unload(self) -> None:
        self.clock_loop.cancel()

    # -- dispatch --------------------------------------------------------
    def build_embed(self, header: str = "PDA // ZONE DISPATCH", *,
                    transmission: Transmission | tuple[str, str] | None = None) -> discord.Embed:
        turn = transmission if transmission is not None else self.newsfeed.single()
        if isinstance(turn, tuple):
            turn = Transmission(*turn)
        return pda.dispatch_embed(speaker=turn.speaker, message=turn.text, faction=turn.faction,
                                  hour=self.state['hour'], minute=self.state['minute'], icon_url=turn.icon_url)

    async def cog_app_command_error(
        self, interaction: discord.Interaction, error: app_commands.AppCommandError,
    ) -> None:
        await pda.command_error(interaction, error)

    async def post_dispatch(self, header: str = "PDA // ZONE DISPATCH", *, idle_bump: bool = False) -> bool:
        """Serialize complete conversations; a failed turn aborts the remaining chain."""
        async with self.dispatch_lock:
            # The check shares the conversation lock so a scheduled tick cannot
            # jump an hour between turns or race with a just-completed reply.
            if idle_bump:
                config = await asyncio.to_thread(load_config, idle_minutes=IDLE_SECONDS / 60)
                async with self.lock:
                    if self.state["paused"]:
                        return False
                    if monotonic() - self._last_activity_mono >= config["idle_minutes"] * 60:
                        self._advance_clock(hours=1)
                        self._clock_anchor = monotonic()
                        await run_serialized(save_state, self.state)
            zone_dispatch = header == "PDA // ZONE DISPATCH"
            turns = await run_serialized(
                self.newsfeed.dispatch, allow_conversation=zone_dispatch, allow_events=zone_dispatch,
            )
            for turn in turns:
                if turn.delay:
                    await asyncio.sleep(turn.delay)
                if not await self._post_transmission(header, turn):
                    return False
            return True

    def _advance_clock(self, hours: int = 0, *, minutes: int = 0) -> None:
        """Record each crossed day while the caller holds the state lock."""
        previous_day = self.state["day"]
        advance(self.state, hours, minutes=minutes)
        for day in range(previous_day + 1, self.state["day"] + 1):
            quote = choose_other(ROLLOVER_QUOTES, self.state.get("last_rollover_quote"))
            self.state["last_rollover_quote"] = quote
            self._pending_rollovers.append((day, quote))

    def _sync_minutes(self) -> bool:
        """Advance elapsed minutes under the state lock and report whether state changed."""
        now = monotonic()
        if self.state["paused"]:
            self._clock_anchor = now
            return False
        minutes = int(max(0, now - self._clock_anchor) // 60)
        if minutes:
            self._advance_clock(minutes=minutes)
            self._clock_anchor += minutes * 60
        return bool(minutes)

    async def _prepare_transmission(self, header: str, transmission: Transmission) -> discord.Embed:
        async with self.lock:
            if self._sync_minutes():
                await run_serialized(save_state, self.state)
            return self.build_embed(header, transmission=transmission)

    async def _record_activity(self) -> None:
        async with self.lock:
            self._last_activity_mono = monotonic()
            self.state["last_activity_at"] = wall_time()
            await run_serialized(save_state, self.state)

    async def _send_with_retry(self, send, header: str, transmission: Transmission | None, *, embed: discord.Embed | None = None, **kwargs) -> None:
        """discord.py handles normal 429s; bound retries for surfaced rate limits."""
        for attempt in range(3):
            message = embed if embed is not None else await self._prepare_transmission(header, transmission)
            try:
                await send(embed=message, allowed_mentions=discord.AllowedMentions.none(), **kwargs)
                return
            except (discord.RateLimited, discord.HTTPException) as exc:
                if not isinstance(exc, discord.RateLimited) and exc.status != 429:
                    raise
                retry_after = getattr(exc, "retry_after", None)
                if retry_after is None:
                    retry_after = getattr(exc.response, "headers", {}).get("Retry-After", 5)
                try:
                    delay = float(retry_after)
                    if not math.isfinite(delay) or delay < 0:
                        delay = 5
                except (ValueError, TypeError):
                    delay = 5
                log.warning("PDA rate limited; respecting retry delay before further delivery.")
                await asyncio.sleep(max(1, delay))
                if attempt == 2:
                    raise

    async def _flush_rollovers(self) -> bool:
        """Send queued transitions serially through the normal retry path."""
        while self._pending_rollovers:
            day, quote = self._pending_rollovers[0]
            try:
                quote = clean_message(quote)
            except ValueError:
                log.warning("Rejected malformed rollover quote")
                quote = ROLLOVER_QUOTES[0]
            embed = discord.Embed(description=f"{quote}\n\nDay {day}.", colour=0xB59A55)
            if self.webhook is not None:
                try:
                    await self._send_with_retry(self.webhook.send, "", None, embed=embed, wait=True)
                except (discord.HTTPException, discord.RateLimited) as exc:
                    if isinstance(exc, discord.RateLimited) or exc.status == 429:
                        return False
                    log.warning("PDA webhook delivery failed; trying the configured bot channel.")
                except Exception:
                    log.warning("PDA webhook delivery failed; trying the configured bot channel.")
                else:
                    self._pending_rollovers.pop(0)
                    continue
            channel_id = self.state.get("channel_id")
            if not channel_id:
                log.warning("No newsfeed channel set; use /setchannel.")
                return False
            try:
                channel = self.bot.get_channel(channel_id) or await self.bot.fetch_channel(channel_id)
                await self._send_with_retry(channel.send, "", None, embed=embed)
            except (discord.HTTPException, discord.RateLimited, AttributeError, OSError) as exc:
                log.error("Could not post rollover to channel %s: %s", channel_id, exc)
                return False
            self._pending_rollovers.pop(0)
        return True

    async def _post_transmission(self, header: str, transmission: Transmission) -> bool:
        """Retry the same turn via the bot channel when webhook delivery fails."""
        async with self.lock:
            if self._sync_minutes():
                await run_serialized(save_state, self.state)
        if not await self._flush_rollovers():
            return False
        if self.webhook is not None:
            try:
                await self._send_with_retry(self.webhook.send, header, transmission,
                                            username=transmission.speaker[:80], wait=True)
            except Exception as exc:
                if isinstance(exc, discord.RateLimited) or (isinstance(exc, discord.HTTPException) and exc.status == 429):
                    log.warning("PDA webhook still rate limited; deferring remaining conversation.")
                    return False
                # Delivery must not stop time progression, including transport errors.
                # Do not log webhook exceptions: their URLs contain credentials.
                log.warning("PDA webhook delivery failed; trying the configured bot channel.")
            else:
                # A persistence failure after a successful send must not resend it.
                await self._record_activity()
                return True
        channel_id = self.state.get("channel_id")
        if not channel_id:
            log.warning("No newsfeed channel set; use /setchannel.")
            return False
        channel = self.bot.get_channel(channel_id)
        try:
            if channel is None:
                channel = await self.bot.fetch_channel(channel_id)
            # Fetch/retry may take time: stamp the actual delivery attempt.
            await self._send_with_retry(channel.send, header, transmission)
            await self._record_activity()
            return True
        except (discord.HTTPException, discord.RateLimited, AttributeError, OSError) as exc:
            log.error("Could not post to channel %s: %s", channel_id, exc)
            return False

    # -- background loop ---------------------------------------------------
    @tasks.loop(seconds=0)
    async def clock_loop(self) -> None:
        # Wait after the preceding conversation completes, including on startup.
        # tasks.loop's usual start-to-start timing could cause immediate catch-up
        # dispatches when a long conversation exceeds the sampled interval.
        config = await asyncio.to_thread(load_config, dispatch=DISPATCH_DELAY_RANGE)
        await asyncio.sleep(random.uniform(config["dispatch_min_seconds"], config["dispatch_max_seconds"]))
        if not self.state["paused"]:
            await self.post_dispatch(idle_bump=True)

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
            await run_serialized(save_state, self.state)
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
            self._clock_anchor = monotonic()
            await run_serialized(save_state, self.state)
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
            self._sync_minutes()
            self._advance_clock(hours=hours)
            await run_serialized(save_state, self.state)
        s = self.state
        await pda.send(interaction, pda.embed("ZONE CLOCK", pda.line("Zone time", f"{s['hour']:02d}:{s['minute']:02d}") +
                       "\n" + pda.line("Day", s['day']) + "\n" + pda.line("Hours advanced", hours),
                       status="Zone clock advanced."))
        if post:
            await self.post_dispatch()
        else:
            async with self.dispatch_lock:
                await self._flush_rollovers()

    @app_commands.command(name="pausetime", description="GM: pause or resume the automatic Zone clock.")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def pausetime(self, interaction: discord.Interaction) -> None:
        async with self.lock:
            self._sync_minutes()
            self.state["paused"] = not self.state["paused"]
            self._clock_anchor = monotonic()
            await run_serialized(save_state, self.state)
        async with self.dispatch_lock:
            await self._flush_rollovers()
        await pda.send(interaction, pda.embed("ZONE CLOCK", pda.line("Clock", "PAUSED" if self.state["paused"] else "RUNNING"),
                                            status="Automatic clock status updated."))


async def setup(bot: StalkerBot) -> None:
    state = await asyncio.to_thread(load_state)
    await bot.add_cog(ClockCog(bot, newsfeed=bot.newsfeed, state=state))
