"""Importer recovery, script adapters and generated-data contracts, all offline."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.build_pda_data import build, decode, discover, parse_xml, flow_rules
from newsfeed import Newsfeed, valid_chatter, valid_names
from pacing import REPLY_DELAY_RANGE


class ImportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.mod = self.root / 'nested' / 'ULTIMATE Dialogue Expansion v3' / 'GameData'
        self.mod.mkdir(parents=True)

    def write(self, name, text):
        path = self.mod / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
        return path

    def test_discovery_handles_case_nesting_typo_and_excludes_other_mods(self):
        expected = self.write('nested/CHAT.XML', '<string_table/>')
        (self.root / 'outside.xml').write_text('<x/>')
        self.assertEqual(discover(self.root), [expected])
        self.mod.rename(self.mod.with_name('GAMEDATA'))
        self.assertEqual(len(discover(self.root)), 1)
        with self.assertRaises(ValueError):
            build(self.root / 'missing')

    def test_encodings_and_false_declaration(self):
        text = '<?xml version="1.0" encoding="windows-1251"?><text>Привет</text>'
        self.assertEqual(decode(text.encode('cp1251'))[0], text)
        self.assertEqual(decode(text.encode('utf-8'))[0], text)
        self.assertEqual(decode(text.encode('utf-16'))[0], text)
        self.assertEqual(decode(b'<?xml encoding="unknown"?>\x98')[1], 'cp1252')

    def test_flow_timing_is_read_from_lua_with_bounded_fallbacks(self):
        lua = """function DynamicNewsManager:ProcessConversationTurn()
        local delay = math.random(3, 7)
        end
function DynamicNewsManager:StartGroupConversation()
        cum_delay = cum_delay + math.random(6, 9)
        end"""
        rules = flow_rules(lua)
        self.assertEqual(rules['alternating']['delay_seconds'], [3,7])
        self.assertEqual(rules['group']['delay_seconds'], [6,9])
        self.assertFalse(rules['group']['timing_fallback'])
        self.assertEqual(flow_rules('no supported functions'), {})
        self.assertTrue(flow_rules(lua.replace('math.random(3, 7)', 'math.random(9, 3)'))['alternating']['timing_fallback'])
        self.assertEqual(parse_xml('<string id="broken"><text>Missing end')[1], True)
        self.assertIn('replacement', decode(b'\xff\xfe\xff')[0].replace('\ufffd','replacement'))

    def test_malformed_siblings_comments_entities_cdata_and_multiline(self):
        records, recovered = parse_xml('''<!DOCTYPE x SYSTEM "file:///secret">
        <!-- <string id="comment"><text>Ignore</text></string> -->
        <string id='a'><text>A & B < 3\\nNext &amp; last</text></string>
        <string id="bad"><missing/></string>
        <string id="c"><text><![CDATA[One & two]]></text></string>
        <string id="evil"><text>&external;</text></string>
        <string id="broken"><text>unfinished''')
        self.assertTrue(recovered)
        self.assertEqual(records[:2], [('a', 'A & B < 3\nNext & last'), ('c', 'One & two')])
        self.assertEqual(parse_xml('<community>csky</community>#include "x"')[0], [])

    def fixture(self):
        self.write('manager.SCRIPT', '''function DynamicNewsManager:ProcessConversationTurn()
        npc_rank == "novice"
        function DynamicNewsManager:StartGroupConversation()''')
        values = {
            'name_stalker_0': 'Yuri', 'lname_stalker_0': 'Rust',
            'st_dyn_news_conversation_faction_loner_1_turn_1': 'Hello %other_first_name%',
            'st_dyn_news_conversation_faction_loner_1_turn_2': 'Copy, %speaker_name%',
            'st_dyn_news_conversation_faction_loner_1_turn_3': 'Done',
            'st_dyn_news_conversation_faction_loner_1_meta': 'trade,advice',
            'st_dyn_news_loner_conversation_msg_2': 'Question',
            'st_dyn_news_loner_conversation_resp_2_1': 'Reply one',
            'st_dyn_news_loner_conversation_resp_2_2': 'Reply two',
            'st_dyn_news_conversation_faction_loner_3_turn_1': 'Gap',
            'st_dyn_news_conversation_faction_loner_3_turn_3': 'Never joined',
            'st_dyn_news_spam_1': 'Hello Zone',
            'st_dyn_news_spam_faction_dolg_1': 'Duty reporting',
            'st_dyn_news_spam_2': 'Quest %player_name%',
            'st_dyn_news_spam_3': 'Location %s',
            'ls_header': 'Not chatter'}
        self.write('strings.xml', '<string_table>'+''.join(f'<string id="{k}"><text>{v}</text></string>' for k,v in values.items())+'</string_table>')
        return build(self.root)

    def test_flow_order_aliases_rank_groups_and_safe_single_whitelist(self):
        names, chatter, report = self.fixture()
        self.assertTrue(valid_names(names))
        self.assertTrue(valid_chatter(chatter))
        self.assertEqual(len(chatter['entries']), 2)
        self.assertEqual(chatter['entries'][1]['faction'], 'duty')
        classic, group = chatter['conversations']
        self.assertEqual([t['speaker'] for t in classic['turns']], [0,1,0])
        self.assertEqual([t['speaker'] for t in group['turns']], [0,1,2])
        self.assertEqual(classic['delay_seconds'], [4,8])
        self.assertEqual(group['delay_seconds'], [5,10])
        self.assertEqual(report['skipped_chains'], 1)
        self.assertEqual(names['factions']['freedom']['groups']['stalker']['last'], ['Rust'])
        self.assertEqual(self.fixture(), (names, chatter, report))

    def test_runtime_preserves_roles_names_placeholders_and_delay(self):
        names, chatter, _ = self.fixture()
        botroot = self.root / 'bot'
        (botroot / 'data').mkdir(parents=True)
        for filename, data in [('npc_names.json',names), ('pda_chatter.json',chatter)]:
            (botroot / 'data' / filename).write_text(json.dumps(data), encoding='utf-8')
        feed = Newsfeed(botroot)
        with patch('newsfeed.random.random', return_value=0):
            for conversation in chatter['conversations']:
                feed.chatter['conversations'] = [conversation]
                turns = feed.dispatch()
                self.assertFalse(any('%' in t.text for t in turns))
                self.assertEqual(turns[0].delay, 0)
                self.assertTrue(all(REPLY_DELAY_RANGE[0] <= t.delay <= REPLY_DELAY_RANGE[1] for t in turns[1:]))
                if conversation['kind'] == 'alternating':
                    self.assertEqual(turns[0].speaker, turns[2].speaker)
                    self.assertNotEqual(turns[0].speaker, turns[1].speaker)
                else:
                    self.assertEqual(len({t.speaker for t in turns}), 3)
        self.assertEqual(len(feed.dispatch(allow_conversation=False)), 1)

    def test_invalid_chain_rejected_without_crashing(self):
        _, chatter, _ = self.fixture()
        for change in ({'turns': [None,None]}, {'delay_seconds': [float('inf'),8]},
                       {'delay_seconds': [8,4]}, {'ranks': []}, {'kind': 'unknown'}):
            bad = {**chatter, 'conversations': [{**chatter['conversations'][0], **change}]}
            self.assertFalse(valid_chatter(bad))

    def test_checked_in_pools_validate_and_web_only_mirrors_names(self):
        root = Path(__file__).resolve().parents[1]
        names = json.loads((root/'data/npc_names.json').read_text(encoding='utf-8'))
        chatter = json.loads((root/'data/pda_chatter.json').read_text(encoding='utf-8'))
        self.assertTrue(valid_names(names))
        self.assertTrue(valid_chatter(chatter))
        self.assertEqual(names,json.loads((root/'docs/data/npc_names.json').read_text(encoding='utf-8')))
        self.assertFalse((root/'docs/data/pda_chatter.json').exists())
