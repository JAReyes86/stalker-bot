"""Build PDA pools from the two reference mods. No Lua execution or dependencies.

Supported Lua adapters: ProcessConversationTurn and StartGroupConversation.
Unknown/event/player-dependent strings are indexed, never blindly broadcast.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
import html
import json
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from stalker_bot import ROOT
from stalker_bot.utils import read_json

FACTIONS = ('loner', 'bandit', 'duty', 'freedom', 'military', 'merc', 'clear_sky',
            'ecologists', 'monolith', 'renegade', 'sin', 'unisg')
ALIASES = dict(zip(FACTIONS, FACTIONS)) | dict(stalker='loner', dolg='duty', army='military',
    killer='merc', csky='clear_sky', ecolog='ecologists', greh='sin', isg='unisg')
# OnFactionSelect's random_choice subsets, including rank/title-specific pools.
SUBSETS = {'loner': ['stalker'], 'freedom': ['stalker'], 'bandit': ['bandit'],
    'duty': ['private', 'sergeant', 'senior_sergeant', 'lieutenant', 'captain'],
    'military': ['private', 'sergeant', 'senior_sergeant', 'lieutenant', 'captain'],
    'merc': ['merc'], 'clear_sky': ['science'], 'ecologists': ['science'],
    'monolith': ['monotop', 'monobot', 'monolow', 'monohigh'], 'renegade': ['renegade'],
    'sin': ['sinner'], 'unisg': ['isg_private', 'isg_sergeant', 'isg_lieutenant']}
TOKENS = {'speaker_name', 'speaker_first_name', 'other_first_name'}


def discover(source: Path) -> list[Path]:
    """Case-insensitive, nested discovery; tolerate the shipped 'Ultimaate' typo."""
    result = []
    for path in source.rglob('*'):
        if path.suffix.lower() not in ('.xml', '.script') or not path.is_file():
            continue
        parts = [re.sub('[^a-z]', '', p.lower()) for p in path.relative_to(source).parts[:-1]]
        for index, part in enumerate(parts):
            if part == 'gamedata' and any(
                re.match(r'ultima+a?tedialogueexpansion', p) or p.startswith('anomalynameupdateforstalkers')
                for p in parts[:index]
            ):
                result.append(path)
                break
    return sorted(result, key=lambda p: p.as_posix().lower())


def decode(raw: bytes) -> tuple[str, str]:
    if raw.startswith((b'\xff\xfe', b'\xfe\xff')):
        return raw.decode('utf-16', errors='replace'), 'utf-16'
    # Many mods retain a CP1251 declaration after saving as UTF-8.
    try:
        return raw.decode('utf-8-sig'), 'utf-8'
    except UnicodeDecodeError:
        pass
    declaration = re.search(br'encoding\s*=\s*[\'"]([^\'"]+)', raw[:250], re.I)
    choices = ([declaration[1].decode('ascii', errors='ignore')] if declaration else []) + ['cp1251', 'cp1252']
    for encoding in choices:
        try:
            return raw.decode(encoding), encoding
        except (UnicodeDecodeError, LookupError):
            pass
    return raw.decode('utf-8', errors='replace'), 'utf-8-replaced'


def clean(value: str) -> str:
    value = re.sub(r'%c\[[^\]]*\]', '', value)
    value = value.replace('\\n', '\n').replace('\\r', '')
    return '\n'.join(' '.join(line.split()) for line in value.splitlines()).strip()


def parse_xml(value: str) -> tuple[list[tuple[str, str]], bool]:
    """Read complete string records even in broken tables/profile fragments.

    DTDs/entities are never loaded. Individual records isolate malformed siblings.
    Bare ampersands and angle brackets inside text are treated as literal text.
    """
    value = re.sub(r'<!--.*?-->', '', value, flags=re.S)
    records, recovered = [], False
    openings = len(re.findall(r'<string\b', value, re.I))
    complete = 0
    for match in re.finditer(r'<string\b[^>]*\bid\s*=\s*([\'"])(.*?)\1[^>]*>(.*?)</string\s*>', value, re.S | re.I):
        complete += 1
        identifier, body = match[2], match[3]
        text = re.search(r'<text\b[^>]*>(.*?)</text\s*>', body, re.S | re.I)
        if not text:
            recovered = True
            continue
        raw = text[1]
        try:
            node = ET.fromstring('<text>' + raw + '</text>')
            content = ''.join(node.itertext())
        except ET.ParseError:
            content = html.unescape(re.sub(r'<!\[CDATA\[(.*?)\]\]>', r'\1', raw, flags=re.S))
            recovered = True
        content = clean(content)
        if content:
            records.append((html.unescape(identifier), content))
    return records, recovered or complete != openings


def broadcastable(text: str, conversation: bool = False) -> bool:
    allowed = TOKENS if conversation else set()
    tokens = set(re.findall(r'%([a-zA-Z_]+)%', text))
    remaining = re.sub(r'%[a-zA-Z_]+%', '', text)
    return (0 < len(text) <= 3000 and tokens <= allowed
            and not re.search(r'%[sdif]|\{[^}]+\}|\$[^$]+\$|st_dyn_news_\w+', remaining))


def flow_rules(scripts: str) -> dict:
    """Recognize supported functions and read their timing/rank constants safely."""
    rules = {}
    for name, kind, fallback in [('ProcessConversationTurn', 'alternating', [4, 8]),
                                  ('StartGroupConversation', 'group', [5, 10])]:
        body = re.search(r'function\s+DynamicNewsManager:' + name + r'\([^)]*\)(.*?)(?=\nfunction\s|\Z)', scripts, re.S)
        if not body:
            continue
        pattern = (r'local\s+delay\s*=\s*math.random\(\s*(\d+)\s*,\s*(\d+)\s*\)' if kind == 'alternating'
                   else r'cum_delay\s*=\s*cum_delay\s*\+\s*math.random\(\s*(\d+)\s*,\s*(\d+)\s*\)')
        match = re.search(pattern, body[1])
        delay = [int(match[1]), int(match[2])] if match else fallback
        valid_delay = bool(match) and 1 <= delay[0] <= delay[1] <= 30
        if not valid_delay:
            delay = fallback
        rules[kind] = {'function': name, 'delay_seconds': delay, 'timing_fallback': not valid_delay}
    return rules


def build(source: Path) -> tuple[dict, dict, dict]:
    files = discover(source)
    if not files:
        raise ValueError(f'No matching gamedata XML/script files under {source}')
    strings, origins, inventory, profiles = {}, {}, [], []
    scripts = ''
    duplicates = 0
    for path in files:
        value, encoding = decode(path.read_bytes())
        relative = path.relative_to(source).as_posix()
        record = {'path': relative, 'encoding': encoding}
        if path.suffix.lower() == '.script':
            scripts += '\n' + value
            record['functions'] = re.findall(r'^\s*function\s+([\w.:]+)', value, re.M)
            record['translation_prefixes'] = sorted(set(re.findall(r'[\'"]((?:st_dyn_news_|name_|lname_)[\w]*)', value)))
        else:
            pairs, recovered = parse_xml(value)
            record.update(strings=len(pairs), recovered=recovered)
            for identifier, text in pairs:
                duplicates += identifier in strings
                strings[identifier], origins[identifier] = text, relative
            community = re.search(r'<community>(.*?)</community>', value)
            rank = re.search(r'<rank\b([^>]*)', value)
            name = re.search(r'<name>(GENERATE_NAME_[^<]+)</name>', value)
            if community and name:
                profiles.append({'source': relative, 'faction': ALIASES.get(community[1], community[1]),
                                 'generator': name[1], 'rank': rank[1].strip() if rank else None})
        inventory.append(record)
    subsets = defaultdict(lambda: {'first': [], 'last': []})
    for identifier, text in strings.items():
        match = re.fullmatch(r'(l?name)_(.+)_\d+', identifier)
        if match and len(text) <= 150:
            subsets[match[2]]['last' if match[1] == 'lname' else 'first'].append(text)
    names = {'schema_version': 1, 'factions': {}}
    for faction, keys in SUBSETS.items():
        groups = {key: {part: list(dict.fromkeys(values)) for part, values in subsets[key].items()}
                  for key in keys if all(subsets[key].values())}
        pool = {part: list(dict.fromkeys(v for g in groups.values() for v in g[part])) for part in ('first', 'last')}
        # Preserve rank/title compatibility; flattened arrays maintain the roster contract.
        pool['groups'] = groups
        if not all(pool[part] for part in ('first', 'last')):
            pool['monikers'] = [faction.replace('_', ' ').title() + ' wanderer']
        names['factions'][faction] = pool
    turns = defaultdict(dict)
    metadata, factions, kinds = {}, {}, {}
    rules = flow_rules(scripts)
    classic = 'alternating' in rules
    group = 'group' in rules
    for identifier, text in strings.items():
        m = re.fullmatch(r'st_dyn_news_conversation_faction_(\w+?)_(\d+)_(turn_(\d+)|meta)', identifier)
        g = re.fullmatch(r'st_dyn_news_(\w+?)_conversation_(msg|resp)_(\d+)(?:_(\d+))?', identifier)
        if m and classic and m[1] in ALIASES:
            key = f'classic_{m[1]}_{m[2]}'
            factions[key], kinds[key] = ALIASES[m[1]], 'alternating'
            if m[3] == 'meta':
                metadata[key] = text.split(',')
            else:
                turns[key][int(m[4])] = {'id': identifier, 'text': text, 'speaker': (int(m[4])-1) % 2}
        elif g and group and g[1] in ALIASES:
            key = f'group_{g[1]}_{g[3]}'
            factions[key], kinds[key] = ALIASES[g[1]], 'group'
            number = 1 if g[2] == 'msg' else int(g[4] or 0)+1
            turns[key][number] = {'id': identifier, 'text': text, 'speaker': number-1}
    conversations, skipped = [], 0
    ranks = re.findall(r'npc_rank\s*==\s*"(\w+)"', scripts)
    for key, sequence in sorted(turns.items()):
        # Lua stops at the first missing turn; never join a broken chain across gaps.
        chain = []
        for n in range(1, len(sequence)+1):
            if n not in sequence or not broadcastable(sequence[n]['text'], True):
                break
            chain.append(sequence[n])
        if len(chain) < 2:
            skipped += 1
            continue
        conversations.append({'id': key, 'faction': factions[key], 'kind': kinds[key],
            'ranks': list(dict.fromkeys(ranks)) or ['novice', 'trainee', 'experienced'],
            'delay_seconds': rules[kinds[key]]['delay_seconds'],
            'topics': metadata.get(key, []), 'turns': chain})
    entries = []
    # Whitelist autonomous pools; utility labels, response fragments, actor quests,
    # combat events and reputation gossip require a running game and stay indexed.
    for identifier, text in strings.items():
        m = re.fullmatch(r'st_dyn_news_spam(?:_faction_(\w+))?_\d+', identifier)
        if (m or re.fullmatch(r'st_dyn_news_surge_after_\d+', identifier)) and broadcastable(text):
            faction = ALIASES.get(m[1], 'loner') if m else 'loner'
            entries.append({'id': identifier, 'type': 'dialogue' if m else 'news',
                            'faction': faction, 'text': text, 'source': origins[identifier]})
    chatter = {'schema_version': 1, 'entries': entries, 'conversations': conversations}
    report = {'flow_rules': rules, 'files': inventory, 'profiles': profiles, 'duplicates': duplicates,
              'strings': len(strings), 'entries': len(entries), 'conversations': len(conversations),
              'skipped_chains': skipped, 'name_groups': {k: {p: len(v) for p, v in g.items()} for k, g in sorted(subsets.items())},
              'dialogue_strings': {k: {'text': v, 'source': origins[k]} for k, v in sorted(strings.items())
                                   if not re.match(r'l?name_', k)}}
    return names, chatter, report


def write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=ROOT / 'STALKER RP FILES')
    parser.add_argument('--output', type=Path, default=ROOT / 'data')
    parser.add_argument('--web', type=Path, default=None, help='Optional StalkerWeb docs directory for roster names')
    parser.add_argument('--no-web', action='store_true')
    args = parser.parse_args()
    names, chatter, report = build(args.source)
    for name, data in [('npc_names.json', names), ('pda_chatter.json', chatter), ('pda_import_report.json', report)]:
        write_json(args.output / name, data)
    if args.web and not args.no_web:
        write_json(args.web / 'data' / 'npc_names.json', names)
        manifest_path = args.web / 'data-manifest.json'
        manifest = read_json(manifest_path) if manifest_path.exists() else {}
        manifest['files'] = sorted((set(manifest.get('files', [])) - {'pda_chatter.json'}) | {'npc_names.json'})
        write_json(manifest_path, manifest)
    print(f"Read {len(report['files'])} files, {report['strings']} strings; generated {len(chatter['entries'])} dispatches, "
          f"{len(chatter['conversations'])} conversations and {len(names['factions'])} faction name pools.")


if __name__ == '__main__':
    main()
