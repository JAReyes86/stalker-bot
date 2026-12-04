"""Shared PDA terminal embeds and interaction visibility for every command.

Future systems should use defer()/send()/send_pages() rather than calling Discord's
response methods directly. Visibility is resolved once per interaction and reused
for every followup, including errors. Channel newsfeed posts use embed() directly.
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterable

import discord
from discord import app_commands

from database import UserSettings, configured_db_path

COLOUR = discord.Colour.from_rgb(76, 95, 58)
FOOTER = "S.T.A.L.K.E.R. network • stay frosty"
log = logging.getLogger(__name__)
_VISIBILITY_KEY = "pda_ephemeral"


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


async def resolve_ephemeral(interaction: discord.Interaction, public: bool | None = None) -> bool:
    if _VISIBILITY_KEY not in interaction.extras:
        if public is None:
            public = await asyncio.to_thread(UserSettings(configured_db_path()).is_public, interaction.user.id)
        interaction.extras[_VISIBILITY_KEY] = not public
    return interaction.extras[_VISIBILITY_KEY]


async def defer(interaction: discord.Interaction, public: bool | None = None) -> None:
    await interaction.response.defer(ephemeral=await resolve_ephemeral(interaction, public), thinking=True)


async def send(interaction: discord.Interaction, message: discord.Embed, *, public: bool | None = None) -> None:
    ephemeral = await resolve_ephemeral(interaction, public)
    sender = interaction.followup.send if interaction.response.is_done() else interaction.response.send_message
    await sender(embed=message, ephemeral=ephemeral, allowed_mentions=discord.AllowedMentions.none())


async def send_pages(interaction: discord.Interaction, module: str, lines: Iterable[str], *,
                     empty: str = "No records found.", status: str = "PDA records retrieved.") -> None:
    pages, page = [], ""
    for entry in lines:
        # Inputs are already formatted; split unusually long rows without dropping data.
        for start in range(0, len(entry), 3500):
            chunk = entry[start:start + 3500]
            if len(page) + len(chunk) + 1 > 3500:
                pages.append(page.rstrip())
                page = ""
            page += chunk + "\n"
    if page:
        pages.append(page.rstrip())
    for index, body in enumerate(pages or [text(empty)], 1):
        page_status = status + (f" Page {index}/{len(pages)}." if len(pages) > 1 else "")
        await send(interaction, embed(module, body, status=page_status))


async def command_error(interaction: discord.Interaction, error: app_commands.AppCommandError) -> None:
    cause = getattr(error, "original", error)
    if isinstance(cause, ValueError):
        message = str(cause)
    elif isinstance(cause, app_commands.CheckFailure):
        message = "Access denied. Check the permissions required for this command."
    else:
        log.error("PDA command failed", exc_info=(type(cause), cause, cause.__traceback__))
        message = "Operation failed. Check the bot log before retrying."
    try:
        await resolve_ephemeral(interaction)
    except Exception:
        # Settings/database failures must still get a response, private by default.
        interaction.extras.setdefault(_VISIBILITY_KEY, True)
    await send(interaction, embed("SYSTEM", status=message))


class PDAGroup(app_commands.Group):
    async def on_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError):
        await command_error(interaction, error)
