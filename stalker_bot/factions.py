"""Central PDA faction labels, accent colours, patch filenames and future emoji tags."""
from dataclasses import dataclass
from functools import lru_cache
import os
from pathlib import Path
from urllib.parse import quote, urlsplit

from . import ROOT

PATCH_DIRECTORY = ROOT / 'assets' / 'patches'


@dataclass(frozen=True)
class FactionStyle:
    label: str
    colour: int
    patch: str | None = None
    emoji: str = ''  # Optional custom Discord emoji tag; empty keeps headers compact.


FACTION_STYLES = {
    'loner': FactionStyle('Loner', 0x4C5F3A, 'loners.webp'),
    'bandit': FactionStyle('Bandit', 0x656565, 'bandits.webp'),
    'duty': FactionStyle('Duty', 0xA63832, 'duty.webp'),
    'freedom': FactionStyle('Freedom', 0x6F9C46, 'freedom.webp'),
    'military': FactionStyle('Military', 0x667246, 'military.webp'),
    'merc': FactionStyle('Mercenary', 0x487BA6, 'mercenary.webp'),
    'clear_sky': FactionStyle('Clear Sky', 0x62AFC6, 'clearsky.webp'),
    'ecologists': FactionStyle('Ecologist', 0xD5A549, 'ecologist.webp'),
    'monolith': FactionStyle('Monolith', 0xB1BDC9, 'monolith.webp'),
    'renegade': FactionStyle('Renegade', 0x967343, 'renegades.webp'),
    'sin': FactionStyle('Sin', 0x75516E, 'sin.webp'),
    'unisg': FactionStyle('UNISG', 0x597C80),
    'trader': FactionStyle('Trader', 0xA68D56),
    'other': FactionStyle('Other', 0x4C5F3A),
}
ALIASES = {
    'stalker': 'loner', 'free_stalker': 'loner', 'free_stalkers': 'loner', 'loners': 'loner',
    'bandits': 'bandit', 'dolg': 'duty', 'army': 'military',
    'killer': 'merc', 'mercenary': 'merc', 'mercenaries': 'merc',
    'csky': 'clear_sky', 'clearsky': 'clear_sky', 'ecolog': 'ecologists', 'ecologist': 'ecologists',
    'renegades': 'renegade', 'greh': 'sin', 'isg': 'unisg', 'traders': 'trader',
}


def faction_style(faction: str) -> FactionStyle:
    """Resolve a faction name or alias to its PDA style."""
    key = faction.strip().lower().replace(' ', '_').replace('-', '_')
    return FACTION_STYLES.get(ALIASES.get(key, key), FACTION_STYLES['other'])


def safe_icon_url(value: str | None) -> str | None:
    """Discord requires HTTP(S) media URLs, never local paths or credentials."""
    if not isinstance(value, str) or not value or any(c.isspace() or ord(c) < 32 for c in value) or '\\' in value:
        return None
    try:
        parsed = urlsplit(value)
        if (parsed.scheme not in ('https', 'http') or not parsed.hostname
                or parsed.username is not None or parsed.password is not None):
            return None
        parsed.port  # Validate malformed ports without making a network request.
    except ValueError:
        return None
    return value


@lru_cache(maxsize=32)
def _patch_exists(path: Path) -> bool:
    return path.is_file()


def patch_url(faction: str, base_url: str | None = None) -> str | None:
    """PDA_PATCH_BASE_URL points directly at the publicly hosted patches directory."""
    base = (os.getenv('PDA_PATCH_BASE_URL', '') if base_url is None else base_url).strip().rstrip('/')
    if not safe_icon_url(base):
        return None
    parsed = urlsplit(base)
    if parsed.query or parsed.fragment:
        return None
    filename = faction_style(faction).patch
    if not filename or Path(filename).name != filename or not _patch_exists(PATCH_DIRECTORY / filename):
        return None
    return base + '/' + quote(filename, safe='')
