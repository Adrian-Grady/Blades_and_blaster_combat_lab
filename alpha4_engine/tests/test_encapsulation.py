import unittest

from bblab import faction_abilities as fa
from bblab import force_extra as fx
from bblab import gadgets_extra as gx
from bblab.board import Board, Terrain
from bblab.catalogue import enemy, pregen
from bblab.engine import Engine
from bblab.model import Actor, Damage, Dice, IllegalAction, Weapon
from bblab.scenarios import custom_scenario


def make_pc(uid="p1", pos=(10, 10, 0), hp=60, ac=14):
    return Actor(
        uid, f"PC-{uid}", "pc", pos, hp, ac, 30,
        {"str": 14, "dex": 14, "con": 14, "int": 12, "wis": 12, "cha": 10},
        (Weapon("Blaster", 6, Damage(1, 8, 3), 60, 120),),
        important=True,
    )


class TestBeastsEncapsulation(unittest.TestCase):
    def test_gundark_four_attacks(self):
        g = enemy("gundark", "e1", (10, 10, 0))
        self.assertEqual(g.attacks, 4)

    def test_skriton_front_arc_immunity(self):
        b = Board(60, 60)
        s = enemy("skriton", "e1", (30, 30, 0))
        s.faced = (-1, 0)  # facing west
        front = make_pc("p1", (15, 30, 0))
        rear = make_pc("p2", (45, 30, 0))
        eng = Engine(b, [s, front, rear], Dice(1), ruleset="v0.3.85")
        self.assertEqual(eng.hurt(s, 20, front, kind="direct"), 0)
        self.assertEqual(eng.hurt(s, 20, rear, kind="direct"), 20)

    def test_mogu_grab_damage_break_and_ground_slam(self):
        b = Board(60, 60)
        m = enemy("mogu", "e1", (20, 20, 0))
        pc = make_pc("p1", (25, 20, 0), hp=100, ac=12)
        eng = Engine(b, [m, pc], Dice(1, scripted=[15, 4, 4, 4, 4, 4]), ruleset="v0.3.85")
        eng.begin(m)
        self.assertTrue(fa.grab_target(eng, m, pc, "mogu"))
        self.assertTrue(pc.has("Grabbed"))
        # 30 cumulative damage breaks Mogu's grab immediately
        eng.hurt(m, 30, pc, kind="direct")
        self.assertFalse(pc.has("Grabbed"))

        # Grab again and Ground Slam next turn
        m.turn += 1
        m.action_left = 1
        eng.dice = Dice(1, scripted=[15, 3, 3, 3, 3, 3])
        self.assertTrue(fa.grab_target(eng, m, pc, "mogu"))
        m.action_left = 1
        fa.mogu_ground_slam(eng, m)
        self.assertTrue(pc.has("Prone"))
        self.assertFalse(pc.has("Grabbed"))
        self.assertEqual(pc.hp, 80)

    def test_gorger_leap_and_nydak_clumsy_leap(self):
        b = Board(60, 60)
        g = enemy("gorger", "e1", (10, 10, 0))
        pc = make_pc("p1", (30, 10, 0), hp=50, ac=12)
        eng = Engine(b, [g, pc], Dice(1, scripted=[15, 4, 4, 4]), ruleset="v0.3.85")
        eng.begin(g)
        fa.gorger_leap_prep(eng, g, pc)
        res = fa.gorger_leap(eng, g, pc)
        self.assertTrue(res.hit)
        self.assertEqual(res.damage, 14)  # 4+4+4+2

        b2 = Board(60, 60)
        n = enemy("nydak", "e2", (10, 10, 0))
        pc2 = make_pc("p2", (25, 10, 0), hp=50, ac=10)
        eng2 = Engine(b2, [n, pc2], Dice(1, scripted=[15, 5, 15, 5]), ruleset="v0.3.85")
        eng2.begin(n)
        fa.nydak_clumsy_leap(eng2, n, pc2)
        self.assertTrue(n.has("Prone"))
        self.assertLess(pc2.hp, 50)

    def test_vornskyr_interrupt_cancels_once(self):
        b = Board(60, 60)
        v = enemy("vornskyr", "e1", (15, 10, 0))
        jedi = pregen("Guardian", "p1", (10, 10, 0))
        jedi.known_force = frozenset({"Force Leap"})
        jedi.resources["FP"] = 10
        eng = Engine(b, [v, jedi], Dice(1), ruleset="v0.3.85")
        eng.begin(jedi)
        move0 = jedi.move_left
        fx.cast(eng, jedi, "Force Leap")
        self.assertEqual(jedi.move_left, move0)  # interrupted by Vornskyr
        self.assertEqual(v.uses.get("vornskyr_interrupt"), 1)
        self.assertFalse(v.reaction)
        # Second cast next turn is NOT interrupted (1/combat)
        jedi.bonus_left = 1
        v.reaction = True
        fx.cast(eng, jedi, "Force Leap")
        self.assertEqual(jedi.move_left, move0 + 30)


class TestCriminalsEncapsulation(unittest.TestCase):
    def test_torch_burning_tick_and_extinguish(self):
        b = Board(60, 60)
        torch = enemy("torch", "e1", (10, 10, 0))
        pc = make_pc("p1", (20, 10, 0), hp=50, ac=12)
        eng = Engine(b, [torch, pc], Dice(1, scripted=[4, 4, 4, 2, 5]), ruleset="v0.3.85")
        eng.begin(torch)
        fa.torch_incinerate(eng, torch, pc.pos)
        self.assertTrue(pc.has("Burning"))
        hp_after_cone = pc.hp
        eng.begin(pc)
        self.assertEqual(pc.hp, hp_after_cone - 5)
        fa.extinguish(eng, pc, pc)
        self.assertFalse(pc.has("Burning"))

    def test_tagger_electrotag_triggers_stunned(self):
        b = Board(60, 60)
        tag = enemy("tagger", "e1", (10, 10, 0))
        pc = make_pc("p1", (25, 10, 0), hp=50, ac=12)
        eng = Engine(b, [tag, pc], Dice(1, scripted=[15]), ruleset="v0.3.85")
        eng.begin(tag)
        self.assertTrue(fa.tagger_electrotag(eng, tag, pc))
        self.assertTrue(pc.has("Electrotagged"))
        eng.end(tag)
        eng.begin(tag)
        self.assertTrue(pc.has("Stunned"))

    def test_executioner_ruthless_and_not_so_fast(self):
        b = Board(60, 60)
        ex = enemy("underworld-executioner", "e1", (10, 10, 0))
        pc = make_pc("p1", (15, 10, 0), hp=50, ac=10)
        eng = Engine(b, [ex, pc], Dice(1, scripted=[15, 3, 3, 15, 2, 2]), ruleset="v0.3.85")
        eng.effect(pc, "Slowed", pc, 3, "start")
        res = eng.attack(ex, pc, ex.weapons[0], mode="free")
        # Vibroblade 2d6+4 (3+3+4=10) + Dirty Fighter (+2) + Ruthless (+2) = 14
        self.assertEqual(res.damage, 14)
        # Not So Fast reaction blocks healing within 10ft on a hit
        hp_before = pc.hp
        self.assertEqual(eng.heal(pc, 15, pc), 0)
        self.assertLessEqual(pc.hp, hp_before)

    def test_mercenary_opportunist_reaction(self):
        b = Board(60, 60)
        merc = enemy("mercenary", "e1", (10, 10, 0))
        pc = make_pc("p1", (25, 10, 0), hp=50, ac=10)
        eng = Engine(b, [merc, pc], Dice(1, scripted=[15, 4, 4]), ruleset="v0.3.85")
        eng.effect(pc, "Slowed", pc, 2, "start")
        self.assertLess(pc.hp, 50)
        self.assertFalse(merc.reaction)


class TestSecurityForcesEncapsulation(unittest.TestCase):
    def test_turret_fixed_and_90_deg_arc(self):
        b = Board(60, 60)
        tur = enemy("automated-security-turret", "e1", (30, 30, 0))
        tur.faced = (-1, 0)
        front = make_pc("p1", (15, 30, 0))
        rear = make_pc("p2", (45, 30, 0))
        eng = Engine(b, [tur, front, rear], Dice(1), ruleset="v0.3.85")
        self.assertEqual(tur.attacks, 2)
        self.assertFalse(fa.turret_can_target(tur, rear.pos))
        self.assertTrue(fa.turret_can_target(tur, front.pos))
        with self.assertRaises(IllegalAction):
            eng.begin(tur)
            eng.move(tur, [(25, 30, 0)])
        eng.push(tur, (10, 30, 0), 15)
        self.assertEqual(tur.pos, (30, 30, 0))

    def test_marshal_lockdown_blocks_dash_and_emergency_shields(self):
        b = Board(60, 60)
        marshal = enemy("security-marshal", "e1", (10, 10, 0))
        pc = make_pc("p1", (20, 10, 0), hp=50, ac=12)
        eng = Engine(b, [marshal, pc], Dice(1), ruleset="v0.3.85")
        eng.begin(marshal)
        fa.marshal_lockdown(eng, marshal, pc.pos)
        eng.end(marshal)
        eng.begin(pc)
        with self.assertRaises(IllegalAction):
            eng.dash(pc)

        eng.begin(marshal)
        fa.marshal_emergency_shields(eng, marshal)
        self.assertEqual(marshal.shields, 25)

    def test_rapid_response_interception(self):
        b = Board(60, 60)
        rro = enemy("rapid-response-officer", "e1", (25, 10, 0))
        guard = enemy("security-guard", "e2", (20, 10, 0))
        pc = make_pc("p1", (10, 10, 0), hp=50, ac=12)
        eng = Engine(b, [rro, guard, pc], Dice(1, scripted=[18, 4]), ruleset="v0.3.85")
        eng.attack(pc, guard, pc.weapons[0], mode="free")
        self.assertEqual(guard.hp, guard.max_hp)
        self.assertLess(rro.hp, rro.max_hp)


class TestForceGadgetsAndFactionsSmoke(unittest.TestCase):
    def test_new_force_and_gadget_handlers(self):
        b = Board(60, 60)
        jedi = pregen("Guardian", "p1", (10, 10, 0))
        jedi.known_force = frozenset({"Shared Burden", "Force Gust", "Force Leap"})
        jedi.resources["FP"] = 10
        ally = make_pc("p2", (20, 10, 0), hp=40, ac=12)
        eng = Engine(b, [jedi, ally], Dice(1), ruleset="v0.3.85")
        eng.effect(ally, "Burning", ally, 5, "start")
        # Shared Burden halves ally damage and redirects half to Guardian
        jedi_hp0 = jedi.hp
        eng.hurt(ally, 20, None, kind="direct")
        self.assertEqual(ally.hp, 30)
        self.assertEqual(jedi.hp, jedi_hp0 - 10)

        eng.begin(jedi)
        fx.cast(eng, jedi, "Force Gust")
        self.assertFalse(ally.has("Burning"))
        fx.cast(eng, jedi, "Force Leap")
        self.assertGreaterEqual(jedi.move_left, 60)

        # Gadgets: Jetpack + Quick-Seal Paste
        bh = pregen("Powertech", "p3", (10, 20, 0))
        gx.equip(bh, ["Jetpack", "Quick-Seal Paste"], 4)
        eng2 = Engine(b, [bh], Dice(1), ruleset="v0.3.85")
        eng2.begin(bh)
        gx.cast(eng2, bh, "Jetpack")
        self.assertGreaterEqual(bh.move_left, 75)
        bh.bonus_left = 1
        gx.cast(eng2, bh, "Quick-Seal Paste", point=(15, 20, 0))
        self.assertTrue(any(t.id.startswith("paste:") for t in b.terrain))

    def test_all_eight_factions_simulate_cleanly(self):
        party = [("Guardian", 5, "generalist"), ("Commando", 5, "generalist"), ("Operative", 5, "generalist"), ("Sage", 5, "generalist")]
        samples = [
            [("womp-rat", 3, None), ("gorger", 1, None), ("nydak", 1, None)],
            [("mogu", 1, None), ("vornskyr", 1, None)],
            [("skriton", 1, None)],
            [("gundark", 1, None)],
            [("gangster", 2, None), ("tagger", 1, None), ("torch", 1, None), ("saboteur", 1, None)],
            [("veteran", 1, None), ("cutthroat", 1, None), ("enforcer", 1, None)],
            [("underworld-executioner", 1, None)],
            [("security-guard", 2, None), ("riot-officer", 1, None), ("detention-officer", 1, None), ("security-technician", 1, None)],
            [("automated-security-turret", 1, None), ("suppressor", 1, None), ("rapid-response-officer", 1, None)],
            [("security-enforcer-droid", 1, None), ("security-marshal", 1, None)],
        ]
        for idx, foes in enumerate(samples):
            row, eng = custom_scenario(party, foes, map_name="cover", seed=10 + idx, ruleset="v0.3.85", trace=True)
            self.assertIn(row["outcome"], ("success", "failure", "timeout"), foes)
            self.assertGreater(len(eng.events), 0)


if __name__ == "__main__":
    unittest.main()
