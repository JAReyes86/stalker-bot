"""Read StalkerWeb's public JSON pools without any tabletop or database services."""
from __future__ import annotations

import json
import logging
import random
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parent
FACTIONS = (
    "loner", "bandit", "duty", "freedom", "military", "merc",
    "clear_sky", "ecologists", "monolith", "renegade", "sin", "unisg",
)
FLAVOR = [
    "Static on the band. Stay off the open ground.",
    "Emission forecast: unconfirmed. Don't count on it.",
    "Loners report mutant movement near the old farm.",
    "Anomaly fields shifting east of the railway embankment.",
    "Military patrols spotted. Keep your heads down.",
    "Bloodsucker sign near the underpass. Travel in pairs.",
    "Rain moving in. Detectors may misread.",
]


def _strings(value: Any) -> bool:
    return isinstance(value, list) and bool(value) and all(
        isinstance(s, str) and bool(s.strip()) and len(s) <= 150 for s in value
    )


def valid_names(data: Any) -> bool:
    if not isinstance(data, dict) or not isinstance(data.get("factions"), dict):
        return False
    for faction in FACTIONS:
        pool = data["factions"].get(faction)
        if not isinstance(pool, dict) or not (
            (_strings(pool.get("first")) and _strings(pool.get("last")))
            or _strings(pool.get("monikers"))
        ):
            return False
    return True


def valid_chatter(data: Any) -> bool:
    if not isinstance(data, dict) or not isinstance(data.get("entries"), list) or not data["entries"]:
        return False
    return all(
        isinstance(e, dict) and e.get("type") in ("news", "dialogue")
        and e.get("faction") in FACTIONS and isinstance(e.get("text"), str)
        and bool(e["text"].strip()) and len(e["text"]) <= 3000
        for e in data["entries"]
    )


def load_pool(filename: str, validate: Callable[[Any], bool], root: Path = ROOT) -> dict:
    """Prefer docs/data; absent, corrupt or invalid pools fall back to data/."""
    for directory in (root / "docs" / "data", root / "data"):
        path = directory / filename
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if validate(data):
                return data
            log.warning("Invalid PDA pool: %s", path)
        except FileNotFoundError:
            continue
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            log.warning("Could not read PDA pool: %s", path)
    log.warning("No valid %s found; using built-in PDA fallback.", filename)
    return {}


class Newsfeed:
    def __init__(self, root: Path = ROOT) -> None:
        self.names = load_pool("npc_names.json", valid_names, root)
        self.chatter = load_pool("pda_chatter.json", valid_chatter, root)

    def transmission(self) -> tuple[str, str]:
        if not self.chatter:
            return "Field network", random.choice(FLAVOR)
        entry = random.choice(self.chatter["entries"])
        pool = self.names.get("factions", {}).get(entry["faction"], {})
        if _strings(pool.get("first")) and _strings(pool.get("last")):
            speaker = f"{random.choice(pool['first'])} {random.choice(pool['last'])}"
        elif _strings(pool.get("monikers")):
            speaker = random.choice(pool["monikers"])
        else:
            speaker = entry["faction"].replace("_", " ").title() + " network"
        return speaker, entry["text"]
