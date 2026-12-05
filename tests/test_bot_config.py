import json
import tempfile
import unittest
from pathlib import Path
from bot_config import load_config

class ConfigTests(unittest.TestCase):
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
