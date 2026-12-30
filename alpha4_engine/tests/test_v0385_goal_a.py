import unittest
from bblab.board import Board, Terrain
from bblab.catalogue import ENEMIES, enemy
from bblab.engine import Engine
from bblab.model import Actor, Damage, Dice, IllegalAction, Weapon
from bblab.scenarios import calculate_ep_budget, custom_scenario, ep_contribution, scenario


class TestGoalAv0385(unittest.TestCase):
    def test_v0385_enemy_catalogue_complete(self):
        self.assertEqual(len(ENEMIES), 70)
        factions = {e["faction"] for e in ENEMIES}
        self.assertEqual(
            factions,
            {
                "Beasts",
                "Clones",
                "Criminals",
                "Droid Forces",
                "Force Users",
                "Galactic Empire",
                "Rebel Alliance",
                "Security Forces",
            },
        )
        # Ensure every new faction enemy constructs cleanly.
        for e in ENEMIES:
            if e["faction"] in ("Beasts", "Criminals", "Security Forces"):
                a = enemy(e["id"], "u1", (0, 0, 0))
                self.assertEqual(a.hp, e["hp"])
                self.assertEqual(a.ac, e["ac"])

    def test_v0331_ep_formula(self):
        self.assertEqual(ep_contribution(1), 5)
        self.assertEqual(ep_contribution(5), 25)
        self.assertEqual(ep_contribution(10), 40)  # 50 + 0.25*5*(-8) = 40
        self.assertEqual(ep_contribution(18), 90)
        self.assertEqual(calculate_ep_budget([5, 5, 5, 5], 100), 100)
        self.assertEqual(calculate_ep_budget([10, 10, 10, 10], 125), 200)

    def test_disoriented_move_or_action_and_no_bonus_or_reaction(self):
        b = Board(60, 60)
        pc = Actor(
            "p1", "Tester", "pc", (10, 10, 0), 30, 14, 30,
            {"dex": 12}, (Weapon("Rifle", 5, Damage(1, 8, 2), 60, 120),),
        )
        foe = Actor(
            "e1", "Foe", "enemy", (30, 10, 0), 30, 12, 30,
            {"dex": 10}, (Weapon("Pistol", 3, Damage(1, 6), 60, 120),),
        )
        eng = Engine(b, [pc, foe], Dice(1), ruleset="v0.3.85")
        eng.effect(pc, "Disoriented", pc, 3, "start")
        eng.begin(pc)
        self.assertEqual(pc.bonus_left, 0)
        self.assertFalse(eng.can_react(pc))
        # Voluntary move locks out Action
        eng.move(pc, [(15, 10, 0)])
        self.assertEqual(pc.action_left, 0)
        with self.assertRaises(IllegalAction):
            eng.spend(pc, "action")
        # Forced movement still works while Disoriented
        eng.move(pc, [(10, 10, 0)], forced=True)
        self.assertEqual(pc.pos, (10, 10, 0))
        eng.end(pc)

        # Taking an Action first locks out remaining movement
        eng.begin(pc)
        eng.spend(pc, "action")
        self.assertEqual(pc.move_left, 0)

    def test_unrelenting_v0385_only_clears_stunned(self):
        b = Board(60, 60)
        boss = Actor(
            "e1", "Boss", "enemy", (10, 10, 0), 50, 14, 30,
            {"dex": 10}, (), frozenset({"Unrelenting"}),
        )
        eng = Engine(b, [boss], Dice(1), ruleset="v0.3.85")
        eng.effect(boss, "Confused", boss, 2, "start")
        eng.effect(boss, "Stunned", boss, 2, "start")
        eng.unrelenting(boss)
        self.assertFalse(boss.has("Stunned"))
        self.assertTrue(boss.has("Confused"))

    def test_beast_trait_at_half_hp(self):
        b = Board(60, 60)
        beast = enemy("gorger", "e1", (10, 10, 0))
        pc = Actor(
            "p1", "Target", "pc", (15, 10, 0), 40, 14, 30,
            {"dex": 12}, (Weapon("Blade", 5, Damage(1, 8, 2), 5, ranged=False),),
        )
        eng = Engine(b, [beast, pc], Dice(1, scripted=[10, 4]), ruleset="v0.3.85")
        self.assertFalse(eng.beast_enraged(beast))
        self.assertEqual(eng.target_ac(pc, beast, 0), beast.ac)

        beast.hp = beast.max_hp // 2
        self.assertTrue(eng.beast_enraged(beast))
        self.assertEqual(eng.target_ac(pc, beast, 0), beast.ac - 2)
        res = eng.attack(beast, pc, beast.weapons[0], mode="free")
        # Gorger Claws is +4 to hit, 1d6+2 damage; Beast enraged gives +2 hit (+6) and +2 dmg (4+2+2=8)
        self.assertEqual(res.total, 16)
        self.assertEqual(res.damage, 8)

    def test_dirty_fighter_bonus_damage(self):
        b = Board(60, 60)
        thug = enemy("gangster", "e1", (10, 10, 0))
        pc = Actor("p1", "Target", "pc", (20, 10, 0), 40, 10, 30, {"dex": 10}, ())

        # Clean target -> no +2 bonus
        eng_clean = Engine(b, [thug, pc], Dice(1, scripted=[15, 3]), ruleset="v0.3.85")
        r1 = eng_clean.attack(thug, pc, thug.weapons[0], mode="free")
        self.assertEqual(r1.damage, 5)  # 3 + 2

        # Conditioned target -> +2 Dirty Fighter bonus
        pc.hp = 40
        eng_cond = Engine(b, [thug, pc], Dice(1, scripted=[15, 3]), ruleset="v0.3.85")
        eng_cond.effect(pc, "Slowed", pc, 2, "start")
        r2 = eng_cond.attack(thug, pc, thug.weapons[0], mode="free")
        self.assertEqual(r2.damage, 7)  # 3 + 2 + 2

    def test_defense_style_requires_physical_cover_in_v0385(self):
        crate = Terrain("c1", frozenset({(15, 10)}), 10, 2, False, True)
        b_open = Board(60, 60)
        b_cover = Board(60, 60, [crate])

        def make_pair():
            p = Actor("p1", "Def", "pc", (10, 10, 0), 30, 15, 30, {"dex": 10}, (), style="Defense")
            e = Actor("e1", "Atk", "enemy", (30, 10, 0), 30, 12, 30, {"dex": 10}, ())
            return p, e

        p1, e1 = make_pair()
        eng_old = Engine(b_open, [p1, e1], Dice(1), ruleset="v0.3.30")
        self.assertEqual(eng_old.target_ac(e1, p1, 0), 16)

        p2, e2 = make_pair()
        eng_open = Engine(b_open, [p2, e2], Dice(1), ruleset="v0.3.85")
        self.assertEqual(eng_open.target_ac(e2, p2, 0), 15)  # no cover -> no +1

        p3, e3 = make_pair()
        eng_cov = Engine(b_cover, [p3, e3], Dice(1), ruleset="v0.3.85")
        self.assertEqual(eng_cov.target_ac(e3, p3, 2), 16)  # physical cover -> +1

    def test_combined_arsenal_bonus_dc(self):
        b = Board(60, 60)
        pc = Actor(
            "p1", "Tech", "pc", (10, 10, 0), 30, 14, 30,
            {"dex": 14}, (Weapon("Blaster", 6, Damage(1, 6, 2), 60, 120),),
            style="Combined Arsenal",
        )
        foe = Actor("e1", "Target", "enemy", (25, 10, 0), 30, 10, 30, {"dex": 10}, ())
        eng = Engine(b, [pc, foe], Dice(1, scripted=[15, 4]), ruleset="v0.3.85")
        eng.begin(pc)
        self.assertEqual(eng.gadget_dc_bonus(pc, foe), 0)
        eng.attack(pc, foe, pc.weapons[0], mode="action")
        self.assertEqual(eng.gadget_dc_bonus(pc, foe), 2)

    def test_custom_scenario_new_factions_and_presets(self):
        for rname in ("beasts", "criminals", "security"):
            row, _ = scenario("mixed", rname, "cover", level=None, seed=3, ruleset="v0.3.85")
            self.assertIn(row["outcome"], ("success", "failure", "timeout"))
            self.assertEqual(row["ruleset"], "v0.3.85")

        crow, eng = custom_scenario(
            party_specs=[("Guardian", 5, "generalist"), ("Commando", 5, "combat")],
            enemy_specs=[("rancor", 1, None), ("womp-rat", 2, None)],
            map_name="cover",
            seed=7,
            profile_kind="source",
            ruleset="v0.3.85",
            trace=True,
        )
        self.assertEqual(crow["ep"], 230)
        self.assertEqual(crow["ep_budget"], 50)
        self.assertGreater(len(eng.events), 0)


if __name__ == "__main__":
    unittest.main()
