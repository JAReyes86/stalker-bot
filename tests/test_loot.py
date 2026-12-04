"""Integration tests against real, temporary SQLite databases; no Discord token."""
import concurrent.futures
from pathlib import Path
import random
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from database import CharacterStore, connect
from loot import LootService, seed_database


class FixedRandom:
    """Choose the first entry and minimum quantities, with a controlled d20."""
    def __init__(self, d20):
        self.d20 = d20

    def randint(self, low, high):
        return self.d20 if (low, high) == (1, 20) else low

    def choices(self, population, weights, k):
        return [population[0]]


class LootTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "test.sqlite3"
        seed_database(self.path)
        self.store = CharacterStore(self.path)
        self.first = self.store.register(100, 200, "Marked One")
        self.service = LootService(self.path)

    def roll(self, source="container", key="stash", **kwargs):
        return self.service.roll(100, 200, source, key, **kwargs)

    def test_seed_idempotence_and_preserves_customization(self):
        with connect(self.path) as db:
            counts = [db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                      for table in ("loot_items", "loot_pools", "loot_drops")]
            db.execute("UPDATE loot_drops SET weight=999 WHERE pool_id='container_stash' AND entry_key='food'")
        seed_database(self.path)
        with connect(self.path) as db:
            self.assertEqual(counts, [db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                                      for table in ("loot_items", "loot_pools", "loot_drops")])
            self.assertEqual(db.execute("SELECT weight FROM loot_drops WHERE pool_id='container_stash' "
                                        "AND entry_key='food'").fetchone()[0], 999)

    def test_preview_grant_replay_and_persistence(self):
        preview = self.roll(rng=FixedRandom(10))
        self.assertTrue(preview.items)
        self.assertEqual(self.store.inventory(100, 200), [])
        grant = self.roll(preview=False, request_id="request1", rng=FixedRandom(10))
        replay = self.roll(preview=False, request_id="request1", rng=FixedRandom(1))
        self.assertEqual(grant, replay)
        self.assertEqual(grant.items, LootService(self.path).roll(
            100, 200, "container", "stash", preview=False, request_id="request1").items)
        actual = {r["item_id"]: r["quantity"] for r in CharacterStore(self.path).inventory(100, 200)}
        self.assertEqual(actual, {i["item_id"]: i["quantity"] for i in grant.items})
        with self.assertRaisesRegex(ValueError, "different roll"):
            self.roll(preview=True, request_id="request1")

    def test_character_switch_and_explicit_target(self):
        second = self.store.register(100, 200, "Strelok")
        self.assertEqual(self.roll().character_id, second)
        self.assertEqual(self.roll(character_id=self.first).character_id, self.first)
        self.store.activate(100, 200, self.first)
        self.roll(preview=False, rng=FixedRandom(10))
        self.assertTrue(self.store.inventory(100, 200))
        self.store.activate(100, 200, second)
        self.assertEqual(self.store.inventory(100, 200), [])
        active = [c["id"] for c in self.store.list_characters(100, 200) if c["active"]]
        self.assertEqual(active, [second])

    def test_guild_and_owner_isolation(self):
        for guild, user in ((999, 200), (100, 999)):
            with self.assertRaises(ValueError):
                self.service.roll(guild, user, "container", "stash", character_id=self.first)
            with self.assertRaises(ValueError):
                self.store.activate(guild, user, self.first)
        with self.assertRaises(ValueError):
            self.store.set_skinning(999, self.first, 10)
        with self.assertRaises(ValueError):
            self.service.roll(100, 999, "container", "stash")

    def test_context_filters_are_additive_and_normalized(self):
        r = self.roll("stalker", " CORPSE ", faction=" Military ", rank="Veteran", tier=3)
        self.assertEqual(set(r.pools), {"stalker_base", "stalker_military", "stalker_veteran", "stalker_tier3"})
        self.assertEqual(self.roll("stalker", "corpse", faction="loner", tier=1).pools, ["stalker_base"])
        self.assertEqual(self.roll(key="cache", region="yantar").pools, ["cache_yantar", "container_cache"])
        self.assertEqual(self.roll(key="cache").pools, ["container_cache"])

    def test_harvest_boundary_and_character_skill(self):
        failed = self.roll("mutant", "boar", preview=False, rng=FixedRandom(11))
        self.assertFalse(failed.harvest_success)
        self.assertEqual(failed.items, [])
        self.assertEqual(self.store.inventory(100, 200), [])
        passed = self.roll("mutant", "boar", rng=FixedRandom(12))
        self.assertTrue(passed.harvest_success)
        self.store.set_skinning(100, self.first, 1)
        passed = self.roll("mutant", "boar", preview=False, rng=FixedRandom(11))
        self.assertTrue(passed.harvest_success)
        self.assertEqual((passed.natural_roll, passed.skill_modifier, passed.harvest_dc), (11, 1, 12))
        self.assertEqual(self.store.inventory(100, 200)[0]["item_id"], "parts:boar_hoof")

    def test_weighted_draws_quantity_aggregation_and_empty(self):
        with connect(self.path) as db:
            db.execute("DELETE FROM loot_drops WHERE pool_id='container_stash'")
            db.execute("UPDATE loot_pools SET draws_min=4,draws_max=4 WHERE id='container_stash'")
            db.executemany("INSERT INTO loot_drops VALUES ('container_stash',?,?,?,?,?)",
                           [("food", "supplies:bread", 3, 2, 5), ("empty", None, 1, 1, 1)])
        seed = 451
        rng = random.Random(seed)
        rng.randint(4, 4)
        expected = 0
        for _ in range(4):
            if rng.choices(["empty", "food"], weights=[1, 3], k=1)[0] == "food":
                expected += rng.randint(2, 5)
        result = self.roll(rng=random.Random(seed))
        self.assertEqual(result.items[0]["quantity"], expected)
        self.assertEqual(len(result.items), 1)
        with connect(self.path) as db:
            db.execute("DELETE FROM loot_drops WHERE item_id IS NOT NULL AND pool_id='container_stash'")
        self.assertEqual(self.roll(preview=False).items, [])

    def test_unknown_source_and_invalid_configuration_do_not_grant(self):
        with self.assertRaises(ValueError):
            self.roll(key="typo", preview=False)
        with self.assertRaises(ValueError):
            self.roll(source="anomaly")
        with self.assertRaises(ValueError):
            self.roll(tier=9)
        with connect(self.path) as db:
            db.execute("DELETE FROM loot_drops WHERE pool_id='container_stash'")
        with self.assertRaisesRegex(ValueError, "no weighted entries"):
            self.roll(preview=False)
        self.assertEqual(self.store.inventory(100, 200), [])

    def test_audit_failure_rolls_back_inventory_grants(self):
        with connect(self.path) as db:
            db.execute("CREATE TRIGGER fail_audit BEFORE INSERT ON loot_rolls "
                       "BEGIN SELECT RAISE(ABORT, 'simulated audit failure'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.roll(preview=False, rng=FixedRandom(10))
        self.assertEqual(self.store.inventory(100, 200), [])

    def test_concurrent_replay_grants_once(self):
        def grant(_):
            return self.roll(preview=False, request_id="same-interaction", rng=FixedRandom(10))
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
            results = list(executor.map(grant, range(4)))
        self.assertTrue(all(r == results[0] for r in results))
        self.assertEqual(sum(r["quantity"] for r in self.store.inventory(100, 200)),
                         sum(r["quantity"] for r in results[0].items))

    def test_seeded_sources_all_roll_out_of_box(self):
        for source, key in [("container", k) for k in ("stash", "crate", "cache", "locker")] + [
                ("stalker", "corpse")] + [("mutant", k) for k in ("blind_dog", "boar", "flesh", "bloodsucker")]:
            with self.subTest(source=source, key=key):
                self.assertTrue(self.roll(source, key, rng=FixedRandom(20)).pools)


if __name__ == "__main__":
    unittest.main()
