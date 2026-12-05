"""PDA styling and private clock command responses. No persistence required."""
from __future__ import annotations

import logging

import discord
from discord import app_commands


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
