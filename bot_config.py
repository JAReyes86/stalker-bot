"""Read optional, validated pacing settings without interrupting the bot."""
import json
import logging
import math
from pathlib import Path

log = logging.getLogger(__name__)
CONFIG_PATH = Path(__file__).resolve().parent / "bot_config.json"


def load_config(path=CONFIG_PATH, *, dispatch=(10.0, 300.0), reply=(2.0, 4.0), idle_minutes=10.0):
    defaults = {"dispatch_min_seconds": dispatch[0], "dispatch_max_seconds": dispatch[1],
                "reply_min_seconds": reply[0], "reply_max_seconds": reply[1],
                "idle_minutes": idle_minutes}
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("expected an object")
    except FileNotFoundError:
        return defaults
    except (OSError, UnicodeDecodeError, ValueError) as exc:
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
    return result

