"""Shared file, message, and selection helpers."""

import asyncio
import json
import random
import re
from pathlib import Path
from typing import Any, Callable, ParamSpec, Sequence, TypeVar

_Parameters = ParamSpec("_Parameters")
_Result = TypeVar("_Result")

_HORIZONTAL_SPACE = re.compile(r"[ \t]+")
_SPACE_BEFORE_PUNCTUATION = re.compile(r"\s+([,.!?;:])")
_DUPLICATE_PUNCTUATION = re.compile(r"([,.!?;:])\1+")
_UNRESOLVED_TOKEN = re.compile(r"\$[\w]+|%[\w]+%|\{[^{}]*\}|\$\{|\$\s*$")


def read_json(path: Path) -> Any:
    """Decode a UTF-8 JSON file, leaving error handling to the caller."""
    with path.open(encoding="utf-8") as source:
        return json.load(source)


async def run_serialized(
    operation: Callable[_Parameters, _Result], *args: _Parameters.args, **kwargs: _Parameters.kwargs
) -> _Result:
    """Run blocking work without releasing the caller's lock early on cancellation."""
    worker = asyncio.create_task(asyncio.to_thread(operation, *args, **kwargs))
    try:
        return await asyncio.shield(worker)
    except asyncio.CancelledError:
        await worker
        raise


def clean_message(text: str) -> str:
    """Normalize formatting and reject unresolved template markers."""
    text = _HORIZONTAL_SPACE.sub(" ", text).strip()
    text = _SPACE_BEFORE_PUNCTUATION.sub(r"\1", text)
    text = _DUPLICATE_PUNCTUATION.sub(r"\1", text)
    if not text or _UNRESOLVED_TOKEN.search(text):
        raise ValueError("unresolved or empty message placeholder")
    return text


def render_chatter(text: str) -> str:
    """Resolve emission references in imported single dispatches."""
    return text.replace("$whats", "emissions").replace("$what", "emission")


def render_reply(text: str, speaker: str, first: str, other: str) -> str:
    """Substitute the three supported speaker tokens in a dialogue turn."""
    return (text.replace("%speaker_name%", speaker)
            .replace("%speaker_first_name%", first)
            .replace("%other_first_name%", other))


def choose_other(options: Sequence[str], previous: str | None) -> str:
    """Prefer a different entry, with a fallback for one-entry pools."""
    return random.choice([option for option in options if option != previous] or options)
