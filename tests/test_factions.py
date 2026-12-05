"""Patch inventory, URL fallbacks and compact Discord formatter contracts."""
import json
import os
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

import pda
from factions import FACTION_STYLES, PATCH_DIRECTORY, faction_style, patch_url
from newsfeed import Newsfeed

ROOT = Path(__file__).resolve().parents[1]


class FactionPatchTests(unittest.TestCase):
    def test_all_webp_files_mapped_and_all_imported_factions_configured(self):
        mapped = {s.patch for s in FACTION_STYLES.values() if s.patch}
        self.assertEqual(mapped, {p.name for p in PATCH_DIRECTORY.glob('*.webp')})
        for filename in mapped:
            data = (PATCH_DIRECTORY / filename).read_bytes()
            self.assertEqual(data[:4], b'RIFF')
            self.assertEqual(data[8:12], b'WEBP')
            self.assertEqual(struct.unpack('<I', data[4:8])[0], len(data)-8)
        names = json.loads((ROOT/'data/npc_names.json').read_text(encoding='utf-8'))
        chatter = json.loads((ROOT/'data/pda_chatter.json').read_text(encoding='utf-8'))
        keys = set(names['factions']) | {e['faction'] for e in chatter['entries'] + chatter['conversations']}
        self.assertFalse(keys - FACTION_STYLES.keys())
        for key in keys | {'trader','other'}:
            expected = FACTION_STYLES[key].patch
            url = patch_url(key, 'https://example.test/assets/patches/')
            self.assertEqual(url, f'https://example.test/assets/patches/{expected}' if expected else None)

    def test_aliases_have_same_patch_and_colour(self):
        for alias, key in [('Free Stalker','loner'), ('stalker','loner'), ('dolg','duty'),
                           ('army','military'), ('Mercenary','merc'), ('csky','clear_sky'),
                           ('Ecologist','ecologists'), ('greh','sin'), ('isg','unisg')]:
            self.assertEqual(faction_style(alias), FACTION_STYLES[key])
            self.assertEqual(patch_url(alias, 'https://example.test/p'), patch_url(key, 'https://example.test/p'))
        self.assertEqual(faction_style('unknown'), FACTION_STYLES['other'])

    def test_unset_invalid_and_missing_patch_fall_back_cleanly(self):
        with patch.dict(os.environ, {'PDA_PATCH_BASE_URL': ''}):
            self.assertIsNone(patch_url('loner'))
        for url in ['', 'file:///patches', 'javascript:alert(1)', '/assets/patches',
                    'https://name:secret@example.test/p', 'https://example.test/p?q=1',
                    'https://example.test/p#x', 'https://example.test/a b', 'https://[broken',
                    'https://example.test:invalid/p']:
            self.assertIsNone(patch_url('loner', url))
        with tempfile.TemporaryDirectory() as directory, patch('factions.PATCH_DIRECTORY', Path(directory)):
            self.assertIsNone(patch_url('loner', 'https://example.test/p'))
        self.assertIsNone(patch_url('unknown', 'https://example.test/p'))


class CompactFormatterTests(unittest.TestCase):
    def embed(self, **kwargs):
        values = dict(speaker='Georg Pilgrim', message='Copy. Moving out.', faction='loner', day=7, hour=8, minute=11)
        return pda.dispatch_embed(**(values | kwargs))

    def test_author_icon_no_thumbnail_or_title_and_prominent_dialogue(self):
        with patch.dict(os.environ, {'PDA_PATCH_BASE_URL': 'https://example.test/assets/patches'}):
            e = self.embed()
        self.assertEqual(e.author.name, '[08:11] - Georg Pilgrim, Loner')
        self.assertEqual(e.author.icon_url, 'https://example.test/assets/patches/loners.webp')
        self.assertEqual(e.description, 'Copy. Moving out.')
        self.assertIsNone(e.title)
        self.assertFalse(e.fields)
        self.assertFalse(e.thumbnail)
        self.assertEqual(e.footer.text, 'Day 7 · 08:11 · Daylight / visibility good')
        self.assertEqual(len(e.description.splitlines()), 1)

    def test_specific_npc_icon_preferred_and_bad_icon_uses_faction_patch(self):
        with patch.dict(os.environ, {'PDA_PATCH_BASE_URL': 'https://example.test/p'}):
            self.assertEqual(self.embed(icon_url='https://example.test/npc.webp').author.icon_url,
                             'https://example.test/npc.webp')
            self.assertEqual(self.embed(icon_url='file:///npc.webp').author.icon_url,
                             'https://example.test/p/loners.webp')
        with patch.dict(os.environ, {'PDA_PATCH_BASE_URL': ''}):
            self.assertNotIn('icon_url', self.embed().to_dict()['author'])
            self.assertNotIn('icon_url', self.embed(faction='unisg').to_dict()['author'])

    def test_each_faction_accent_survives_formatting_and_visibility_is_compact(self):
        for key, style in FACTION_STYLES.items():
            self.assertEqual(self.embed(faction=key).colour.value, style.colour)
        for hour, phase in [(6,'Dawn'),(12,'Daylight'),(18,'Dusk'),(23,'Night')]:
            e = self.embed(hour=hour)
            self.assertIn(phase,e.footer.text)
            self.assertNotIn('\n',e.footer.text)

    def test_limits_mentions_multiline_and_long_names(self):
        e = self.embed(speaker='N'*500+'\n@everyone', message='*'+('x'*5000), faction='clear_sky')
        self.assertLessEqual(len(e.author.name),256)
        self.assertTrue(e.author.name.endswith(', Clear Sky'))
        self.assertNotIn('\n',e.author.name)
        self.assertLessEqual(len(e.description),4096)
        self.assertLessEqual(len(e),6000)
        self.assertEqual(self.embed(message='First line\nSecond line').description, 'First line\nSecond line')
        self.assertNotIn('@everyone',self.embed(message='@everyone').description)

    def test_single_dispatch_retains_faction_and_icon_through_data_selection(self):
        feed = Newsfeed.__new__(Newsfeed)
        feed.names = {}
        feed.chatter = {'entries': [{'faction':'duty', 'text':'Hold position.', 'icon_url':'https://example.test/npc.webp'}]}
        turn = feed.dispatch(allow_conversation=False)[0]
        self.assertEqual(turn.faction,'duty')
        self.assertEqual(turn.icon_url,'https://example.test/npc.webp')
        e = self.embed(speaker=turn.speaker, message=turn.text, faction=turn.faction, icon_url=turn.icon_url)
        self.assertTrue(e.author.name.endswith(', Duty'))
        self.assertEqual(e.colour.value,FACTION_STYLES['duty'].colour)
