"""PDA styling and private clock command responses. No persistence required."""
from __future__ import annotations

import logging

import discord
from discord import app_commands

from factions import faction_style, patch_url, safe_icon_url


COLOUR = discord.Colour.from_rgb(76, 95, 58)
FOOTER = "S.T.A.L.K.E.R. network • stay frosty"
log = logging.getLogger(__name__)


def text(value: object) -> str:
    return discord.utils.escape_mentions(discord.utils.escape_markdown(str(value)))


def value(content: object) -> str:
    # Keep user-controlled names/values inside one inline-code span.
    clean = discord.utils.escape_mentions(str(content)).replace("`", "ˋ").replace("\n", " ").replace("\r", " ")
    return f"`{clean}`"


def line(label: str, content: object) -> str:
    return f"**{label}:** {value(content)}"


def embed(module: str, description: str = "", *, status: str | None = None) -> discord.Embed:
    if status:
        description += ("\n\n" if description else "") + "\n".join("> " + text(s) for s in status.splitlines())
    result = discord.Embed(title=f"📟 PDA // {module}", description=description or None, colour=COLOUR)
    result.set_footer(text=FOOTER)
    return result


def dispatch_embed(*, speaker: str, message: str, faction: str, day: int, hour: int,
                   minute: int, icon_url: str | None = None, correction: bool = False) -> discord.Embed:
    """One small author row, spoken text, and a single line of campaign metadata.

    Use author icons only: thumbnails impose unnecessary height on short replies.
    Visibility is inferred from campaign hour; no live weather is fabricated.
    """
    style = faction_style(faction)
    timestamp = f"{hour:02d}:{minute:02d}"
    prefix = f"[{timestamp}] - "
    suffix = f", {style.label}"
    if style.emoji:
        suffix += f" {style.emoji}"
    name = discord.utils.escape_mentions(" ".join(speaker.split())) or "Field network"
    # Reserve room for timestamp and faction even for unusually long imported names.
    name = name[:max(0, 256 - len(prefix) - len(suffix))]
    body = text(message).strip() or "…"
    if len(body) > 4096:
        body = body[:4093].rstrip("\\") + "…"
    result = discord.Embed(description=body, colour=style.colour)
    icon = safe_icon_url(icon_url) or patch_url(faction)
    result.set_author(name=prefix + name + suffix, **({"icon_url": icon} if icon else {}))
    visibility = ("Dawn / low visibility" if 5 <= hour < 8 else
                  "Daylight / visibility good" if 8 <= hour < 17 else
                  "Dusk / fading visibility" if 17 <= hour < 21 else "Night / low visibility")
    metadata = f"Day {day} · {timestamp} · {visibility}"
    result.set_footer(text=("Time correction · " if correction else "") + metadata)
    return result


async def send(interaction: discord.Interaction, message: discord.Embed, *, public: bool = False) -> None:
    """Clock confirmations are private by default; no settings database is needed."""
    sender = interaction.followup.send if interaction.response.is_done() else interaction.response.send_message
    await sender(embed=message, ephemeral=not public, allowed_mentions=discord.AllowedMentions.none())


async def command_error(interaction: discord.Interaction, error: app_commands.AppCommandError) -> None:
    cause = getattr(error, "original", error)
    if isinstance(cause, ValueError):
        message = str(cause)
    elif isinstance(cause, app_commands.CheckFailure):
        message = "Access denied. Check the permissions required for this command."
    else:
        log.error("PDA command failed", exc_info=(type(cause), cause, cause.__traceback__))
        message = "Operation failed. Check the bot log before retrying."
    await send(interaction, embed("SYSTEM", status=message))
