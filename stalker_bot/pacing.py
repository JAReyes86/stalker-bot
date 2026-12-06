"""Validated runtime pacing; importer timing metadata remains source documentation."""
import logging
import math
import os

log = logging.getLogger(__name__)


def delay_window(prefix: str, defaults: tuple[float, float]) -> tuple[float, float]:
    """Read a paired minimum and maximum from the environment."""
    try:
        low = float(os.getenv(prefix + '_MIN_SECONDS', str(defaults[0])))
        high = float(os.getenv(prefix + '_MAX_SECONDS', str(defaults[1])))
        if math.isfinite(low) and math.isfinite(high) and 0 < low <= high:
            return low, high
    except ValueError:
        pass
    log.warning('Invalid %s delay window; using %s–%s seconds.', prefix, *defaults)
    return defaults


DISPATCH_DELAY_RANGE = delay_window('PDA_DISPATCH', (10.0, 300.0))
REPLY_DELAY_RANGE = delay_window('PDA_REPLY', (2.0, 4.0))
