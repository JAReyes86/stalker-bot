import json, pathlib, random, sys, unittest
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import combat

ITEMS = json.loads((pathlib.Path(__file__).resolve().parent.parent / "data" / "items.json").read_text())
AK_NOBONUS = {**ITEMS["weapons"]["ak74"], "bonus_damage": "0"}


class Rules(unittest.TestCase):
    def test_degradation_table(self):
        self.assertEqual([combat.effective_br(40, d, 100) for d in (100, 76, 75, 51, 50, 26, 25, 1, 0)],
                         [40, 40, 34, 34, 28, 28, 22, 22, 0])

    def test_doc_case_a_fmj(self):
        r = combat.resolve_attack(AK_NOBONUS, ITEMS["ammo"]["545_fmj"], ITEMS["armor"]["sunrise_suit"],
                                  plates=[ITEMS["plates"]["steel_plate"]], forced_roll=12)
        self.assertEqual((r.effective_pen, r.effective_br, r.delta), (32, 35, -3))
        self.assertEqual((r.outcome, r.damage_dealt), ("partial", 15))
        self.assertEqual(r.durability_loss, 1)  # steel plate: -1 on partials (doc example shows 2)

    def test_doc_case_b_ap(self):
        r = combat.resolve_attack(AK_NOBONUS, ITEMS["ammo"]["545_ap"], ITEMS["armor"]["sunrise_suit"],
                                  plates=[ITEMS["plates"]["steel_plate"]], forced_roll=12)
        self.assertEqual((r.effective_pen, r.delta, r.outcome, r.damage_dealt), (48, 13, "full", 25))
        self.assertEqual(r.durability_loss, 5)  # table says -5 (doc example says 1)

    def test_accuracy_bands(self):
        c = combat.classify_accuracy
        self.assertEqual([c(n, n) for n in (1, 5, 6, 9, 10, 19, 20)],
                         ["miss", "miss", "graze", "graze", "center", "center", "headshot"])

    def test_headshot_and_graze(self):
        w, a, s = AK_NOBONUS, ITEMS["ammo"]["545_fmj"], ITEMS["armor"]["bandit_jacket"]
        h = combat.resolve_attack(w, a, s, forced_roll=20)
        self.assertEqual((h.effective_pen, h.raw_damage), (47, 60))
        g = combat.resolve_attack(w, a, s, forced_roll=7)
        self.assertEqual(g.effective_pen, 22)

    def test_hp_doubling_and_ceramic(self):
        hp = ITEMS["ammo"]["545_hp"]
        r = combat.resolve_attack(AK_NOBONUS, hp, ITEMS["armor"]["berill_5m"], forced_roll=12)
        self.assertEqual(r.effective_pen, 2)  # 32 - 30
        c = combat.resolve_attack(AK_NOBONUS, hp, ITEMS["armor"]["berill_5m"],
                                  plates=[ITEMS["plates"]["ceramic_plate"]], forced_roll=12)
        self.assertEqual((c.outcome, c.durability_loss), ("none", 1))

    def test_seeded_rng(self):
        r = combat.resolve_attack(ITEMS["weapons"]["ak74"], ITEMS["ammo"]["545_fmj"],
                                  ITEMS["armor"]["sunrise_suit"], rng=random.Random(1))
        self.assertIn(r.hit_type, combat.HIT_LABELS)


if __name__ == "__main__":
    unittest.main()
