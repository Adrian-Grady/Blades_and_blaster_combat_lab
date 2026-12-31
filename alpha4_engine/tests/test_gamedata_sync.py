import json
import unittest

from bblab import force_extra as fx
from bblab import gamedata_loader as gl
from bblab import gear
from bblab.board import Board
from bblab.catalogue import pregen
from bblab.engine import Engine
from bblab.model import Actor, Dice
from bblab.operations import rest


class TestLiveGamedataAndV0385Rules(unittest.TestCase):
    def test_portable_snapshot_and_no_hardcoded_local_dependency(self):
        self.assertTrue(gl.SNAPSHOT_PATH.is_file())
        snap = json.loads(gl.SNAPSHOT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(snap["version"], gl.VERSION)
        self.assertGreaterEqual(len(snap["enemies"]), 70)
        self.assertEqual(len(snap["rules"]["conditions"]), 15)
        self.assertIn("raw.githubusercontent.com/blades-and-blasters", gl.REMOTE_BASE_URL)
        # Verify _resolve_gamedata_dir ignores hardcoded developer paths when BB_GAMEDATA_DIR is unset.
        import os
        prev = os.environ.pop("BB_GAMEDATA_DIR", None)
        try:
            self.assertIsNone(gl._resolve_gamedata_dir())
        finally:
            if prev is not None:
                os.environ["BB_GAMEDATA_DIR"] = prev

    def test_armor_mods_reflect_v0385(self):
        self.assertIn("airtight-seals", gear.ARMOR_MODS)
        self.assertNotIn("compression-frame", gear.ARMOR_MODS)
        self.assertEqual(gear.ARMOR_MODS["blast-dampeners"]["slots"], 4)
        self.assertEqual(gear.ARMOR_MODS["blast-dampeners"]["cost"], 20000)
        self.assertEqual(gear.ARMOR_MODS["cortosis-plating"]["slots"], 4)
        self.assertEqual(gear.ARMOR_MODS["cortosis-plating"]["cost"], 15000)
        self.assertEqual(gear.ARMOR_MODS["load-distribution"]["name"], "Adaptive Suspension")

    def test_default_engine_uses_current_rules_no_legacy_branch(self):
        b = Board(60, 60)
        thug = Actor("e1", "Thug", "enemy", (10, 10, 0), 30, 12, 30, {"dex": 10}, (), traits=frozenset({"Dirty Fighter"}))
        pc = Actor("p1", "PC", "pc", (15, 10, 0), 30, 12, 30, {"dex": 10}, (), style="Defense")
        eng = Engine(b, [thug, pc], Dice(1))
        self.assertEqual(eng.ruleset, f"v{gl.VERSION}")
        self.assertEqual(eng.target_ac(thug, pc, 0), 12)  # Defense without cover grants no +1

    def test_force_crush_uses_live_30ft_range(self):
        self.assertEqual(fx.FORCE_DATA["Force Crush"]["range"], "30ft")
        b = Board(60, 60)
        from bblab.builds import profile
        jedi, _ = profile("Guardian", "p1", (10, 10, 0), 5, "generalist")
        jedi.known_force = frozenset({"Force Crush"})
        jedi.resources["FP"] = 10
        foe = Actor("e1", "Foe", "enemy", (35, 10, 0), 40, 12, 30, {"str": 10}, ())
        eng = Engine(b, [jedi, foe], Dice(1))
        eng.begin(jedi)
        fx.cast(eng, jedi, "Force Crush", (foe,))
        self.assertEqual(jedi.concentrating, "Force Crush")

    def test_short_rest_and_unsupplied_long_rest_v0385(self):
        # Short Rest raises HP to half max rounded down without spending Hit Dice.
        a = pregen("Commando", "p1", (0, 0, 0))
        a.max_hp = 41
        a.hp = 7
        hd0 = a.hit_dice
        rest(a, "short")
        self.assertEqual(a.hp, 20)
        self.assertEqual(a.hit_dice, hd0)
        # Already above half max -> unchanged by repeated Short Rest.
        a.hp = 28
        rest(a, "short")
        self.assertEqual(a.hp, 28)

        # Unsupplied Long Rest grants Short Rest benefits (does not raise).
        a.hp = 5
        a.supplies = 0
        a.resources["EC"] = 0
        rest(a, "long")
        self.assertEqual(a.hp, 20)
        self.assertEqual(a.resources["EC"], a.resource_max["EC"])
        self.assertEqual(a.supplies, 0)


if __name__ == "__main__":
    unittest.main()
