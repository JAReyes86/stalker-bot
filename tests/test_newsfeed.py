"""Imported JSON contracts, source priority and safe fallbacks."""
import json
from pathlib import Path
import tempfile
import unittest

from newsfeed import FACTIONS, FLAVOR, Newsfeed, load_pool, valid_chatter, valid_names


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

    def test_data_pool_takes_priority_over_docs(self):
        self.write("data", "pda_chatter.json", self.chatter)
        shared = {"entries": [{"type": "news", "faction": "duty", "text": "Периметр secured."}]}
        self.write("docs/data", "pda_chatter.json", shared)
        self.assertEqual(load_pool("pda_chatter.json", valid_chatter, self.root), self.chatter)

    def test_missing_invalid_and_corrupt_data_pool_use_docs(self):
        self.write("docs/data", "pda_chatter.json", self.chatter)
        path = self.root / "data/pda_chatter.json"
        path.parent.mkdir(parents=True)
        for content in (None, "{", "[]", '{"entries": []}', '\ufffd'):
            if content is not None:
                path.write_text(content, encoding="utf-8")
            self.assertEqual(load_pool("pda_chatter.json", valid_chatter, self.root), self.chatter)

    def test_missing_pools_keep_builtin_chatter(self):
        speaker, text = Newsfeed(self.root).transmission()
        self.assertEqual(speaker, "Field network")
        self.assertIn(text, FLAVOR)

    def test_faction_speaker_uses_moniker_or_first_and_last(self):
        self.write("docs/data", "npc_names.json", self.names)
        self.write("docs/data", "pda_chatter.json", self.chatter)
        self.assertEqual(Newsfeed(self.root).transmission(), ("loner speaker", "Hello Zone."))
        self.names["factions"]["loner"].update(first=["Юрий"], last=["Volkov"])
        self.write("docs/data", "npc_names.json", self.names)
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
