"""Select imported PDA chatter, scripted conversations, and generated Zone events."""
from __future__ import annotations

import json
import logging
import random
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from pacing import REPLY_DELAY_RANGE
from bot_config import load_config
from newsfeed_events import ANOMALIES, EVENT_POOLS, EVENT_TEMPLATES, LOOT_TEMPLATES, MUTANTS, RIVALS, SEMETSKY_TEMPLATES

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

def clean_message(text: str) -> str:
    """Normalize formatting and reject unresolved template markers."""
    text = re.sub(r'[ \t]+', ' ', text).strip()
    text = re.sub(r'\s+([,.!?;:])', r'\1', text)
    text = re.sub(r'([,.!?;:])\1+', r'\1', text)
    if not text or re.search(r'\$[\w]+|%[\w]+%|\{[^{}]*\}|\$\{|\$\s*$', text):
        raise ValueError('unresolved or empty message placeholder')
    return text


def load_regions(path: Path) -> tuple[str, ...]:
    try:
        text = path.read_text(encoding='utf-8-sig')
        groups = {'South Zone': [], 'North Zone': []}
        current = None
        for line in text.splitlines():
            heading = re.match(r'^\s*##\s+(.+?)\s*$', line)
            if heading:
                current = heading.group(1)
            item = re.match(r'^\s*[-*]\s+(.+?)\s*$', line)
            if item and current in groups:
                groups[current].append(item.group(1))
        regions = groups['South Zone'] + groups['North Zone']
        if all(groups.values()) and _strings(regions):
            return tuple(regions)
        log.warning('Invalid region file: %s', path)
    except FileNotFoundError:
        pass
    except (OSError, UnicodeDecodeError):
        log.warning('Could not read region file: %s', path)
    return EVENT_POOLS['sectors']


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
    """Load bot data/; absent, corrupt or invalid pools use built-in fallbacks."""
    for directory in (root / "data",):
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
        self.config_path = root / "bot_config.json"
        self.names = load_pool("npc_names.json", valid_names, root)
        self.chatter = load_pool("pda_chatter.json", valid_chatter, root)
        self.event_pools = self._load_event_pools(root / "data" / "pda_event_pools.json")
        self.regions = load_regions(root / 'Stalker RP Regions.md')
        self._last_event_templates: dict[str, str] = {}
        self._last_event_names: set[str] = set()

    @staticmethod
    def _load_event_pools(path: Path) -> dict:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                return raw
            log.warning("Invalid PDA event pools: %s", path)
        except FileNotFoundError:
            pass
        except (OSError, ValueError):
            log.warning("Could not read PDA event pools: %s", path)
        return {}

    def _event_pool(self, key: str) -> list[str] | tuple[str, ...]:
        pool = self.event_pools.get(key)
        return [value.strip() for value in pool] if _strings(pool) else (self.regions if key == 'sectors' else EVENT_POOLS[key])

    def _event_callsign(self, excluded: set[str]) -> str:
        choices = [name for name in self._event_pool("callsigns") if name.casefold() not in excluded]
        if not choices:
            choices = [name for name in EVENT_POOLS["callsigns"] if name.casefold() not in excluded]
        return random.choice(choices)

    def _event(self, category: str, *, semetsky_chance: float = 0.05) -> "Transmission":
        semetsky = category in SEMETSKY_TEMPLATES and random.random() < semetsky_chance
        excluded = self._last_event_names | ({"yury semetsky"} if semetsky else set())
        speaker = self._event_callsign(excluded)
        names = {speaker.casefold()}
        fields = {"speaker": speaker, "sector": random.choice(self._event_pool("sectors"))}
        if category == "loot_found":
            item_type = random.choice(tuple(LOOT_TEMPLATES))
            templates = LOOT_TEMPLATES[item_type]
            fields["item"] = random.choice(self._event_pool(item_type))
        else:
            templates = SEMETSKY_TEMPLATES[category] if semetsky else EVENT_TEMPLATES[category]
            faction, rival = random.choice(RIVALS)
            fields.update(faction=faction, rival=rival, mutants=random.choice(MUTANTS), anomaly=random.choice(ANOMALIES))
            if category in ("death_reports", "obituaries"):
                fallen = "Yury Semetsky" if semetsky else self._event_callsign(self._last_event_names | names)
                fields["fallen"] = fallen
                names.add(fallen.casefold())
        template = random.choice([line for line in templates if line != self._last_event_templates.get(category)])
        try:
            if any(not str(value).strip() for value in fields.values()):
                raise ValueError('empty event field')
            message = clean_message(template.format(**fields))
        except (ValueError, KeyError, IndexError):
            log.warning('Rejected malformed %s event template', category)
            message = FLAVOR[0]
        transmission = Transmission(speaker, message)
        self._last_event_templates[category] = template
        self._last_event_names = names
        return transmission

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
        text = entry['text'].replace('$whats', 'emissions').replace('$what', 'emission')
        return Transmission(self.speaker(entry["faction"]), text, faction=entry["faction"],
                            icon_url=entry.get("icon_url"))

    def transmission(self) -> tuple[str, str]:
        turn = self.single()
        return turn.speaker, turn.text

    def dispatch(self, *, allow_conversation: bool = True, allow_events: bool = True) -> list["Transmission"]:
        config = load_config(self.config_path, reply=REPLY_DELAY_RANGE)
        if allow_events:
            weights = config["newsfeed_weights"]
            largest = max(weights.values())
            if largest:
                category = random.choices(tuple(weights), weights=[value / largest for value in weights.values()])[0]
                if category != "chatter":
                    return [self._event(category, semetsky_chance=config["semetsky_chance"])]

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
