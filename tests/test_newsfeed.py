"""Imported JSON contracts, source priority and safe fallbacks."""
import json
from pathlib import Path
import tempfile
import unittest

from unittest.mock import patch
import os
from stalker_bot.pacing import delay_window

from stalker_bot.bot_config import NEWSFEED_WEIGHTS
from stalker_bot.newsfeed import FACTIONS, FLAVOR, Newsfeed, clean_message, load_pool, load_regions, valid_chatter, valid_names
from stalker_bot.newsfeed_events import EVENT_POOLS, LOOT_TEMPLATES


class PoolTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.names = {"factions": {f: {"monikers": [f + " speaker"]} for f in FACTIONS}}
        self.chatter = {"entries": [{"type": "dialogue", "faction": "loner", "text": "Hello Zone."}]}

    def write(self, directory, filename, data):
        path = self.root / directory / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return path

    def test_region_sections_and_invalid_fallback(self):
        path = self.root / 'Stalker RP Regions.md'
        self.assertEqual(load_regions(path), EVENT_POOLS['sectors'])
        path.write_text('## South Zone\n- Cordon\n## North Zone\n- Radar\n', encoding='utf-8')
        self.assertEqual(load_regions(path), ('Cordon', 'Radar'))
        self.assertEqual(Newsfeed(self.root)._event_pool('sectors'), ('Cordon', 'Radar'))
        lore = self.root / "docs" / path.name
        lore.parent.mkdir()
        lore.write_text("## South Zone\n- Swamps\n## North Zone\n- Pripyat\n", encoding="utf-8")
        self.assertEqual(Newsfeed(self.root)._event_pool("sectors"), ("Swamps", "Pripyat"))
        path.write_text('## South Zone\n- Cordon\n', encoding='utf-8')
        self.assertEqual(load_regions(path), EVENT_POOLS['sectors'])

    def test_rejects_unresolved_tokens_and_normalizes_formatting(self):
        for value in ('', '$whats', '{missing}', '{}', '%speaker_name%'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                clean_message(value)
        self.assertEqual(clean_message(' Hello  stalker .. '), 'Hello stalker.')

    def test_data_pool_takes_priority_over_docs(self):
        self.write("data", "pda_chatter.json", self.chatter)
        shared = {"entries": [{"type": "news", "faction": "duty", "text": "Периметр secured."}]}
        self.write("docs/data", "pda_chatter.json", shared)
        self.assertEqual(load_pool("pda_chatter.json", valid_chatter, self.root), self.chatter)

    def test_missing_invalid_and_corrupt_data_pool_uses_builtin_fallback(self):
        self.write("docs/data", "pda_chatter.json", self.chatter)
        path = self.root / "data/pda_chatter.json"
        path.parent.mkdir(parents=True)
        for content in (None, "{", "[]", '{"entries": []}', '\ufffd'):
            if content is not None:
                path.write_text(content, encoding="utf-8")
            self.assertEqual(load_pool("pda_chatter.json", valid_chatter, self.root), {})

    def test_missing_pools_keep_builtin_chatter(self):
        speaker, text = Newsfeed(self.root).transmission()
        self.assertEqual(speaker, "Field network")
        self.assertIn(text, FLAVOR)

    def test_faction_speaker_uses_moniker_or_first_and_last(self):
        self.write("data", "npc_names.json", self.names)
        self.write("data", "pda_chatter.json", self.chatter)
        self.assertEqual(Newsfeed(self.root).transmission(), ("loner speaker", "Hello Zone."))
        self.names["factions"]["loner"].update(first=["Юрий"], last=["Volkov"])
        self.write("data", "npc_names.json", self.names)
        self.assertEqual(Newsfeed(self.root).transmission(), ("Юрий Volkov", "Hello Zone."))

    def test_chatter_works_without_names(self):
        self.write("data", "pda_chatter.json", self.chatter)
        self.assertEqual(Newsfeed(self.root).transmission(), ("Loner network", "Hello Zone."))

    def test_name_schema_matches_web_contract(self):
        self.assertTrue(valid_names(self.names))
        for data in (None, [], {}, {"factions": []}, {"factions": {"loner": {"monikers": ["A"]}}}):
            self.assertFalse(valid_names(data))
        for pool in ({"first": ["A"], "last": []}, {"monikers": [" "]}, {"monikers": [3]}):
            self.names["factions"]["loner"] = pool
            self.assertFalse(valid_names(self.names))

    def test_chatter_schema_matches_web_contract(self):
        self.assertTrue(valid_chatter(self.chatter))
        for data in (None, [], {}, {"entries": []}, {"entries": [None]}):
            self.assertFalse(valid_chatter(data))
        entry = self.chatter["entries"][0]
        for changes in ({"type": "attack"}, {"faction": "unknown"}, {"text": " "},
                        {"text": 5}, {"text": "x" * 3001}):
            self.assertFalse(valid_chatter({"entries": [{**entry, **changes}]}))

    def test_event_weights_reload_and_all_disabled_falls_back_to_chatter(self):
        self.write("data", "pda_chatter.json", self.chatter)
        self.write("data", "pda_event_pools.json", {"callsigns": [], "sectors": [], "weapons": []})
        feed = Newsfeed(self.root)
        disabled = dict.fromkeys(NEWSFEED_WEIGHTS, False)
        previous_speaker = None
        for category in ("fights", "death_reports", "obituaries", "loot_found"):
            with self.subTest(category=category):
                self.write("", "bot_config.json", {"newsfeed_weights": {**disabled, category: 1e308}, "semetsky_chance": 0})
                with patch("stalker_bot.newsfeed.random.choice", side_effect=lambda values: values[0]):
                    first, = feed.dispatch()
                    first_template = feed._last_event_templates[category]
                    second, = feed.dispatch()
                self.assertNotEqual(first_template, feed._last_event_templates[category])
                self.assertNotEqual(first.speaker, previous_speaker)
                self.assertNotEqual(first.speaker, second.speaker)
                self.assertIn(EVENT_POOLS["sectors"][0], first.text)
                self.assertNotRegex(first.text, r"\{\w+\}")
                self.assertEqual(first.delay, 0)
                previous_speaker = second.speaker
        self.write("", "bot_config.json", {"newsfeed_weights": disabled})
        self.assertEqual(feed.dispatch()[0].text, "Hello Zone.")

    def test_all_loot_types_use_their_pool_and_rotate_templates(self):
        items = {kind: [f"some test {kind}"] for kind in LOOT_TEMPLATES}
        self.write("data", "pda_event_pools.json", {**items, "callsigns": ["Test Witness"], "sectors": ["Test Siding"]})
        weights = {key: key == "loot_found" for key in NEWSFEED_WEIGHTS}
        self.write("", "bot_config.json", {"newsfeed_weights": weights, "semetsky_chance": 0})
        feed = Newsfeed(self.root)
        for kind, (item,) in items.items():
            with self.subTest(kind=kind):
                def choose(values):
                    return kind if values == tuple(LOOT_TEMPLATES) else values[0]

                with patch("stalker_bot.newsfeed.random.choice", side_effect=choose):
                    first, = feed.dispatch()
                    second, = feed.dispatch()
                for turn in (first, second):
                    self.assertIn(item, turn.text)
                    self.assertIn("Test Siding", turn.text)
                self.assertEqual(first.speaker, "Test Witness")
                self.assertNotEqual(first.speaker, second.speaker)
                self.assertNotEqual(first.text, second.text)

    def test_casualty_and_sender_callsigns_rotate_together(self):
        callsigns = ["Sender", "Casualty", "Other Sender", "Other Casualty"]
        self.write("data", "pda_event_pools.json", {"callsigns": callsigns})
        weights = {key: key == "death_reports" for key in NEWSFEED_WEIGHTS}
        self.write("", "bot_config.json", {"newsfeed_weights": weights, "semetsky_chance": 0})
        feed = Newsfeed(self.root)
        with patch("stalker_bot.newsfeed.random.choice", side_effect=lambda values: values[0]):
            first, = feed.dispatch()
            second, = feed.dispatch()
        self.assertEqual(first.speaker, "Sender")
        self.assertIn("Confirmed dead: Casualty.", first.text)
        self.assertEqual(second.speaker, "Other Sender")
        self.assertIn("Other Casualty is down", second.text)

    def test_semetsky_frequency_and_regions_in_both_categories(self):
        self.write("data", "pda_event_pools.json", {"sectors": ["Radar"]})
        feed = Newsfeed(self.root)
        for category in ("death_reports", "obituaries"):
            weights = {key: key == category for key in NEWSFEED_WEIGHTS}
            for chance in (0, 1):
                self.write("", "bot_config.json", {"newsfeed_weights": weights, "semetsky_chance": chance})
                for _ in range(20):
                    turn, = feed.dispatch()
                    self.assertEqual("Yury Semetsky" in turn.text, bool(chance))
                    self.assertIn("Radar", turn.text)
                    self.assertEqual(clean_message(turn.text), turn.text)


class PacingTests(unittest.TestCase):
    def test_defaults_custom_windows_and_invalid_config(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(delay_window("PDA_DISPATCH",(10,300)),(10,300))
            self.assertEqual(delay_window("PDA_REPLY",(2,4)),(2,4))
        with patch.dict(os.environ,{"PDA_DISPATCH_MIN_SECONDS":"20.5","PDA_DISPATCH_MAX_SECONDS":"90"}):
            self.assertEqual(delay_window("PDA_DISPATCH",(10,300)),(20.5,90))
        for low,high in [("0","4"),("4","2"),("nan","4"),("2","inf"),("bad","4"),("-1","4")]:
            with patch.dict(os.environ,{"PDA_REPLY_MIN_SECONDS":low,"PDA_REPLY_MAX_SECONDS":high}):
                self.assertEqual(delay_window("PDA_REPLY",(2,4)),(2,4))

    def test_both_conversation_kinds_use_runtime_reply_window(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        feed = Newsfeed(Path(directory.name))
        for kind in ("alternating","group"):
            conversation = {"faction":"loner","kind":kind,"delay_seconds":[8,10],"ranks":["novice"],
                "turns":[{"speaker":0,"text":"Hello"},{"speaker":1,"text":"Reply"},{"speaker":0,"text":"Copy"}]}
            feed.chatter = {"entries":[],"conversations":[conversation]}
            for delay in (2,4):
                with patch("stalker_bot.newsfeed.REPLY_DELAY_RANGE",(2,4)), \
                     patch("stalker_bot.newsfeed.random.random",return_value=0), \
                     patch("stalker_bot.newsfeed.random.uniform",return_value=delay) as sample:
                    turns = feed.dispatch(allow_events=False)
                self.assertEqual([t.delay for t in turns],[0,delay,delay])
                self.assertEqual(sample.call_args_list,[unittest.mock.call(2,4)]*2)
