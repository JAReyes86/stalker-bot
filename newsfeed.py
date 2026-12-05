"""Select imported PDA dispatches and scripted NPC conversations."""
from __future__ import annotations

import json
import logging
import random
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from pacing import REPLY_DELAY_RANGE
from bot_config import load_config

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
    entries_ok = all(
        isinstance(e, dict) and e.get("type") in ("news", "dialogue")
        and e.get("faction") in FACTIONS and isinstance(e.get("text"), str)
        and bool(e["text"].strip()) and len(e["text"]) <= 3000
        for e in data["entries"]
    )
    conversations = data.get("conversations", [])
    return entries_ok and isinstance(conversations, list) and all(valid_conversation(c) for c in conversations)


def valid_conversation(c: Any) -> bool:
    if not isinstance(c, dict) or c.get("faction") not in FACTIONS or c.get("kind") not in ("alternating", "group"):
        return False
    turns, delay = c.get("turns"), c.get("delay_seconds")
    return (isinstance(turns, list) and 2 <= len(turns) <= 100
            and isinstance(delay, list) and len(delay) == 2
            and all(type(n) in (int, float) and 1 <= n <= 30 for n in delay) and delay[0] <= delay[1]
            and _strings(c.get("ranks"))
            and all(isinstance(t, dict) and type(t.get("speaker")) is int and 0 <= t["speaker"] < 100
                    and isinstance(t.get("text"), str) and 0 < len(t["text"].strip()) <= 3000 for t in turns))


def load_pool(filename: str, validate: Callable[[Any], bool], root: Path = ROOT) -> dict:
    """Prefer bot data/; absent, corrupt or invalid pools fall back to docs/data/."""
    for directory in (root / "data", root / "docs" / "data"):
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

    def speaker(self, faction: str) -> str:
        pool = self.names.get("factions", {}).get(faction, {})
        groups = pool.get("groups", {})
        compatible = [g for g in groups.values() if isinstance(g, dict)
                      and _strings(g.get("first")) and _strings(g.get("last"))] if isinstance(groups, dict) else []
        if compatible:
            pool = random.choice(compatible)
        if _strings(pool.get("first")) and _strings(pool.get("last")):
            return f"{random.choice(pool['first'])} {random.choice(pool['last'])}"
        if _strings(pool.get("monikers")):
            return random.choice(pool["monikers"])
        return faction.replace("_", " ").title() + " network"

    def single(self) -> "Transmission":
        """Retain faction/icon metadata through selection and Discord delivery."""
        if not self.chatter:
            return Transmission("Field network", random.choice(FLAVOR), faction="other")
        entry = random.choice(self.chatter["entries"])
        return Transmission(self.speaker(entry["faction"]), entry["text"], faction=entry["faction"],
                            icon_url=entry.get("icon_url"))

    def transmission(self) -> tuple[str, str]:
        turn = self.single()
        return turn.speaker, turn.text

    def dispatch(self, *, allow_conversation: bool = True) -> list["Transmission"]:
        conversations = self.chatter.get("conversations", [])
        if not allow_conversation or not conversations or random.random() >= 0.5:
            return [self.single()]
        conversation = random.choice(conversations)
        faction = conversation["faction"]
        speakers, used = {}, set()
        for turn in conversation["turns"]:
            role = turn["speaker"]
            if role in speakers:
                continue
            name = self.speaker(faction)
            for _ in range(20):
                if name not in used:
                    break
                name = self.speaker(faction)
            # Small fallback pools must still produce distinguishable participants.
            if name in used:
                name += f" ({role + 1})"
            used.add(name)
            speakers[role] = name
        first = speakers[conversation["turns"][0]["speaker"]].split()[0]
        other = speakers[conversation["turns"][1]["speaker"]].split()[0]
        result = []
        config = load_config(reply=REPLY_DELAY_RANGE)
        reply_delay = (config["reply_min_seconds"], config["reply_max_seconds"])
        ranks = {role: random.choice(conversation["ranks"]) for role in speakers}
        for index, turn in enumerate(conversation["turns"]):
            name = speakers[turn["speaker"]]
            text = turn["text"].replace("%speaker_name%", name).replace("%speaker_first_name%", first).replace("%other_first_name%", other)
            result.append(Transmission(name, text, random.uniform(*reply_delay) if index else 0,
                                       faction, ranks[turn["speaker"]]))
        return result


@dataclass(frozen=True)
class Transmission:
    speaker: str
    text: str
    # Real seconds before this turn; the clock cog accounts for elapsed time at send.
    delay: float = 0
    faction: str = "loner"
    rank: str = "experienced"
    icon_url: str | None = None
