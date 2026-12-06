import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from stalker_bot.bot_config import NEWSFEED_WEIGHTS, load_config
from stalker_bot.utils import read_json

class ConfigTests(unittest.TestCase):
    def test_unchanged_json_is_reused_and_atomic_replacement_reloads(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bot_config.json"
            path.write_text('{"idle_minutes": 10}', encoding="utf-8")
            with patch("stalker_bot.bot_config.read_json", wraps=read_json) as read:
                self.assertEqual(load_config(path)["idle_minutes"], 10)
                self.assertEqual(load_config(path)["idle_minutes"], 10)
                read.assert_called_once_with(path)
                replacement = path.with_suffix(".tmp")
                replacement.write_text('{"idle_minutes": 20}', encoding="utf-8")
                replacement.replace(path)
                self.assertEqual(load_config(path)["idle_minutes"], 20)
                self.assertEqual(read.call_count, 2)

    def test_semetsky_chance_validation(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bot_config.json"
            self.assertEqual(load_config(path)["semetsky_chance"], 0.05)
            for value in (0, 0.3, 1, -1, 2, True, "0.5", float("nan")):
                path.write_text(json.dumps({"semetsky_chance": value}), encoding="utf-8")
                expected = value if type(value) in (int, float) and 0 <= value <= 1 else 0.05
                self.assertEqual(load_config(path)["semetsky_chance"], expected)

    def test_missing_partial_invalid_and_reload(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bot_config.json"
            self.assertEqual(load_config(path)["dispatch_max_seconds"], 300)
            path.write_text(json.dumps({"dispatch_min_seconds": 20, "idle_minutes": 30}), encoding="utf-8")
            self.assertEqual(load_config(path)["idle_minutes"], 30)
            self.assertEqual(load_config(path)["dispatch_min_seconds"], 20)
            path.write_text(json.dumps({"dispatch_min_seconds": 500, "dispatch_max_seconds": 5, "reply_min_seconds": True, "idle_minutes": -1}), encoding="utf-8")
            config = load_config(path)
            self.assertEqual((config["dispatch_min_seconds"], config["dispatch_max_seconds"]), (10, 300))
            self.assertEqual(config["reply_min_seconds"], 2)
            self.assertEqual(config["idle_minutes"], 10)
            path.write_text('{', encoding="utf-8")
            self.assertEqual(load_config(path)["idle_minutes"], 10)

    def test_newsfeed_weights_accept_numbers_and_toggles_with_per_key_fallbacks(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bot_config.json"
            self.assertEqual(load_config(path)["newsfeed_weights"], NEWSFEED_WEIGHTS)
            path.write_text(json.dumps({"newsfeed_weights": {
                "chatter": True, "fights": 0.5, "death_reports": False,
                "obituaries": -1, "loot_found": float("inf"), "unknown": 12,
            }}), encoding="utf-8")
            self.assertEqual(load_config(path)["newsfeed_weights"], {
                **NEWSFEED_WEIGHTS, "fights": 0.5, "death_reports": 0,
            })
            path.write_text('{"newsfeed_weights": []}', encoding="utf-8")
            self.assertEqual(load_config(path)["newsfeed_weights"], NEWSFEED_WEIGHTS)
