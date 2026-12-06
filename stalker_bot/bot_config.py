"""Read optional pacing and newsfeed settings without interrupting the bot."""
import logging
import math
from functools import lru_cache
from pathlib import Path
from typing import Any, TypedDict

from . import ROOT
from .utils import read_json

log = logging.getLogger(__name__)
CONFIG_PATH = ROOT / "bot_config.json"
NEWSFEED_WEIGHTS = {"chatter": 74, "fights": 12, "death_reports": 3, "obituaries": 1, "loot_found": 10}


class BotConfig(TypedDict):
    """Validated live settings, with defaults resolved for the caller."""

    dispatch_min_seconds: float
    dispatch_max_seconds: float
    reply_min_seconds: float
    reply_max_seconds: float
    idle_minutes: float
    newsfeed_weights: dict[str, float]
    semetsky_chance: float


@lru_cache(maxsize=16)
def _read_config(path: Path, revision: tuple[int, ...]) -> dict[str, Any]:
    # The revision is part of the cache key so edits and atomic replacements reload.
    try:
        raw = read_json(path)
        if isinstance(raw, dict):
            return raw
        raise ValueError("expected an object")
    except ValueError as exc:
        log.warning("Cannot read bot config; using defaults: %s", exc)
        return {}


def load_config(
    path: str | Path = CONFIG_PATH, *,
    dispatch: tuple[float, float] = (10.0, 300.0),
    reply: tuple[float, float] = (2.0, 4.0),
    idle_minutes: float = 10.0,
) -> BotConfig:
    """Apply live JSON overrides, reusing the parsed file until it changes."""
    defaults: BotConfig = {"dispatch_min_seconds": dispatch[0], "dispatch_max_seconds": dispatch[1],
                "reply_min_seconds": reply[0], "reply_max_seconds": reply[1],
                "idle_minutes": idle_minutes, "newsfeed_weights": NEWSFEED_WEIGHTS.copy(),
                "semetsky_chance": 0.05}
    try:
        path = Path(path).absolute()
        stat = path.stat()
        raw = _read_config(path, (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns))
    except FileNotFoundError:
        return defaults
    except OSError as exc:
        log.warning("Cannot read bot config; using defaults: %s", exc)
        return defaults
    result = defaults.copy()
    limits = {"dispatch_min_seconds": 86400, "dispatch_max_seconds": 86400,
              "reply_min_seconds": 3600, "reply_max_seconds": 3600, "idle_minutes": 10080}
    for key, upper in limits.items():
        if key not in raw:
            continue
        value = raw[key]
        if type(value) in (int, float) and 1 <= value <= upper and math.isfinite(value):
            result[key] = value
        else:
            log.warning("Invalid bot config value for %s; using default.", key)
    for prefix in ("dispatch", "reply"):
        low, high = prefix + "_min_seconds", prefix + "_max_seconds"
        if result[low] > result[high]:
            log.warning("Invalid %s range; using defaults.", prefix)
            result[low], result[high] = defaults[low], defaults[high]
    if "newsfeed_weights" in raw:
        result["newsfeed_weights"] = _load_newsfeed_weights(raw["newsfeed_weights"])
    if "semetsky_chance" in raw:
        value = raw["semetsky_chance"]
        if type(value) in (int, float) and 0 <= value <= 1:
            result["semetsky_chance"] = value
        else:
            log.warning("Invalid semetsky_chance; using default.")
    return result


def _load_newsfeed_weights(raw: object) -> dict[str, float]:
    weights = NEWSFEED_WEIGHTS.copy()
    if not isinstance(raw, dict):
        log.warning("Invalid newsfeed_weights object; using defaults.")
        return weights
    for key in weights.keys() & raw.keys():
        value = raw[key]
        if value is False:
            weights[key] = 0
        elif value is not True:
            try:
                if type(value) in (int, float) and value >= 0 and math.isfinite(value):
                    weights[key] = value
                    continue
            except OverflowError:
                pass
            log.warning("Invalid newsfeed weight for %s; using default.", key)
    return weights

