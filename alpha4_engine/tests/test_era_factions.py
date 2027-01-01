"""Tests for v0.3.86–v0.3.89 Old Republic (13) and Sith Empire (11) faction integration."""
from __future__ import annotations

import unittest

from bblab import era_factions as ef
from bblab.board import Board, Terrain
from bblab.catalogue import enemy
from bblab.engine import Engine
from bblab.encounter_generator import GENERATOR_FACTIONS, generate_encounter
from bblab.model import Actor, Damage, Dice, IllegalAction, Weapon
from bblab.scenarios import custom_scenario


def make_pc(uid="p1", pos=(10, 10, 0), hp=60, ac=14):
    return Actor(
        uid,
        f"PC-{uid}",
        "pc",
        pos,
        hp,
        ac,
        30,
        {"str": 14, "dex": 14, "con": 14, "int": 12, "wis": 12, "cha": 10},
        (Weapon("Blaster Rifle", 6, Damage(1, 8, 3), 60, 120, True),),
        important=True,
    )


class TestSithEmpire(unittest.TestCase):
    def test_summary_execution_triggers_death_momentum_and_buffs(self):
        b = Board(60, 60)
        comm = enemy("sith-commissar", "c1", (10, 10, 0))
        trp = enemy("sith-trooper", "t1", (15, 10, 0))
        acol = enemy("sith-acolyte", "a1", (25, 10, 0))
        eng = Engine(b, [comm, trp, acol], Dice(1))
        eng.begin(comm)
        ef.sith_commissar_execute(eng, comm, trp)
        self.assertTrue(trp.dead)
        # Death triggers Sith Empire (+10ft move on next turn) + Summary Execution (+2 atk, +1 attack)
        self.assertEqual(acol.uses.get("sith_death_move"), 10)
        self.assertEqual(acol.uses.get("summary_exec_turns"), 2)
        eng.begin(acol)
        self.assertEqual(acol.move_left, acol.speed + 10)
        eng.open_attack(acol, acol.weapons[0])
        self.assertEqual(acol.attacks_left, 2)  # 1 base + 1 from Summary Execution

    def test_interdictor_directional_barrier_blocks_overflow_and_collapses(self):
        b = Board(60, 60)
        inter = enemy("sith-interdictor", "e1", (20, 10, 0))
        trp = enemy("sith-trooper", "e2", (25, 10, 0))
        pc = make_pc("p1", (10, 10, 0))
        eng = Engine(b, [inter, trp, pc], Dice(1))
        eng.begin(inter)
        ef.sith_interdictor_barrier(eng, inter)
        self.assertEqual(inter.uses["interdictor_barrier"], 30)
        # 40 projectile damage destroys 30 HP barrier with NO overflow carried through.
        rem = ef.directional_barrier_absorb(eng, pc, trp, pc.weapons[0], 40)
        self.assertEqual(rem, 0)
        self.assertEqual(inter.uses["interdictor_barrier"], 0)
        # Collapses on Interdictor death
        inter.uses["interdictor_barrier"] = 20
        eng.hurt(inter, inter.hp)
        self.assertEqual(inter.uses["interdictor_barrier"], 0)

    def test_interdictor_barrier_ignores_attacks_from_behind(self):
        b = Board(60, 60)
        inter = enemy("sith-interdictor", "e1", (30, 10, 0))
        inter.faced = (-1, 0)  # facing west
        front_atk = make_pc("p1", (10, 10, 0))
        rear_atk = make_pc("p2", (50, 10, 0))
        eng = Engine(b, [inter, front_atk, rear_atk], Dice(1))
        eng.begin(inter)
        ef.sith_interdictor_barrier(eng, inter, front_atk.pos)
        # Rear attack bypasses directional barrier completely
        self.assertEqual(ef.directional_barrier_absorb(eng, rear_atk, inter, rear_atk.weapons[0], 15), 15)
        self.assertEqual(inter.uses["interdictor_barrier"], 30)
        # Front attack is intercepted
        self.assertEqual(ef.directional_barrier_absorb(eng, front_atk, inter, front_atk.weapons[0], 15), 0)
        self.assertEqual(inter.uses["interdictor_barrier"], 15)

    def test_force_storm_requires_concentration_until_next_turn(self):
        b = Board(60, 60)
        wc = enemy("sith-warcaster", "w1", (10, 10, 0))
        pc = make_pc("p1", (25, 10, 0), hp=60)
        eng = Engine(b, [wc, pc], Dice(1, scripted=[5] * 8))
        eng.round = 1
        eng.begin(wc)
        ef.sith_force_storm_cast(eng, wc, pc.pos)
        self.assertEqual(pc.hp, 60)  # NO immediate damage on cast
        self.assertEqual(wc.concentrating, "Sith Force Storm")
        # Maintaining concentration until next turn detonates 6d10
        eng.end(wc)
        eng.round = 2
        eng.begin(wc)
        self.assertLess(pc.hp, 60)
        self.assertIsNone(wc.concentrating)

        # Breaking concentration cancels detonation with zero damage
        pc2 = make_pc("p2", (25, 15, 0), hp=60)
        eng2 = Engine(b, [wc, pc2], Dice(1))
        eng2.begin(wc)
        wc.resources["FP"] = 8
        wc.action_left = 1
        ef.sith_force_storm_cast(eng2, wc, pc2.pos)
        eng2.cancel_charge(wc, "damage")
        eng2.round = 3
        eng2.begin(wc)
        self.assertEqual(pc2.hp, 60)

    def test_apprentice_ambition_and_warcaster_feed_on_suffering(self):
        b = Board(60, 60)
        lord = enemy("sith-lord", "l1", (10, 10, 0))
        app = enemy("sith-apprentice", "a1", (20, 10, 0))
        wc = enemy("sith-warcaster", "w1", (15, 15, 0))
        wc.resources["FP"] = 4
        eng = Engine(b, [lord, app, wc], Dice(1))
        eng.hurt(lord, lord.hp)
        self.assertEqual(app.uses.get("ambition_bonus"), 1)
        self.assertEqual(wc.resources["FP"], 6)

    def test_juggernaut_unstoppable_advance(self):
        b = Board(60, 60, rough={(15, 10)})
        jg = enemy("sith-juggernaut", "j1", (10, 10, 0))
        eng = Engine(b, [jg], Dice(1))
        jg.uses["pinning_penalty"] = 15
        eng.begin(jg)
        self.assertEqual(jg.move_left, jg.speed)  # ignores pinning penalty
        eng.move(jg, [(15, 10, 0)])
        self.assertEqual(jg.move_left, jg.speed - 5)  # ignores rough terrain 2x cost

    def test_sith_trooper_breaching_charge_detonates_after_death(self):
        crate = Terrain("c1", frozenset({(15, 10)}), 10, 2, False, True)
        b = Board(60, 60, [crate])
        trp = enemy("sith-trooper", "t1", (10, 10, 0))
        eng = Engine(b, [trp], Dice(1, scripted=[5] * 10))
        eng.round = 1
        eng.begin(trp)
        ef.sith_trooper_breaching_charge(eng, trp, crate)
        eng.hurt(trp, trp.hp)
        self.assertTrue(trp.dead)
        eng.round = 2
        ef.resolve_breaching_charges(eng, round_num=2)
        self.assertEqual(crate.state, 2)


class TestOldRepublic(unittest.TestCase):
    def test_fire_discipline_locks_movement_and_boosts_attack(self):
        b = Board(60, 60)
        trp = enemy("republic-trooper", "r1", (10, 10, 0))
        pc = make_pc("p1", (30, 10, 0))
        eng = Engine(b, [trp, pc], Dice(1))
        eng.begin(trp)
        ef.activate_fire_discipline(eng, trp)
        self.assertEqual(trp.move_left, 0)
        bonus, _, _ = ef.attack_modifiers(eng, trp, pc, trp.weapons[0])
        self.assertEqual(bonus, 1)

    def test_suppressor_pinning_fire_and_trapper_single_net(self):
        b = Board(60, 60)
        sup = enemy("republic-suppressor", "s1", (10, 10, 0))
        trap = enemy("republic-trapper", "t1", (10, 15, 0))
        pc1 = make_pc("p1", (25, 10, 0))
        pc2 = make_pc("p2", (25, 15, 0))
        eng = Engine(b, [sup, trap, pc1, pc2], Dice(1, scripted=[15, 15]))
        ef.on_weapon_hit(eng, sup, pc1, sup.weapons[0])
        self.assertEqual(pc1.uses["pinning_penalty"], 10)
        eng.begin(pc1)
        self.assertEqual(pc1.move_left, 20)

        # Trapper net replaces previous net
        eng.begin(trap)
        self.assertTrue(ef.rep_electro_net(eng, trap, pc1))
        self.assertTrue(pc1.has("Restrained"))
        trap.action_left = 1
        self.assertTrue(ef.rep_electro_net(eng, trap, pc2))
        self.assertFalse(pc1.has("Restrained"))
        self.assertTrue(pc2.has("Restrained"))

    def test_concussive_rounds_blocks_dash(self):
        b = Board(60, 60)
        ct = enemy("republic-concussion-trooper", "c1", (10, 10, 0))
        pc = make_pc("p1", (25, 10, 0), hp=50)
        eng = Engine(b, [ct, pc], Dice(1, scripted=[4, 4, 2]))
        eng.begin(ct)
        ef.rep_concussive_rounds(eng, ct, pc.pos)
        eng.begin(pc)
        self.assertEqual(pc.move_left, 15)
        with self.assertRaises(IllegalAction):
            eng.dash(pc)

    def test_consular_battle_meditation_and_heavy_mount(self):
        b = Board(60, 60)
        cons = enemy("republic-jedi-consular", "j1", (10, 10, 0))
        frag = enemy("republic-fragmentation-team", "f1", (15, 10, 0))
        eng = Engine(b, [cons, frag], Dice(1))
        eng.begin(cons)
        ef.rep_battle_meditation(eng, cons)
        self.assertEqual(ef.target_ac_bonus(eng, frag), 2)
        bonus, _, _ = ef.attack_modifiers(eng, frag, cons, frag.weapons[0])
        self.assertEqual(bonus, 2)

        frag.uses["rep_deployed"] = 1
        eng.push(frag, (0, 10, 0), 15)
        self.assertEqual(frag.pos, (15, 10, 0))

    def test_suppressive_fire_triggers_attack_and_spends_single_reaction(self):
        b = Board(60, 60)
        trp = enemy("republic-trooper", "r1", (10, 10, 0))
        sup = enemy("republic-suppressor", "s1", (10, 15, 0))
        pc = make_pc("p1", (25, 10, 0), hp=80, ac=10)
        eng = Engine(b, [trp, sup, pc], Dice(1, scripted=[18, 4, 18, 4]))
        eng.begin(trp)
        ef.rep_suppressive_fire(eng, trp, pc.pos)
        eng.end(trp)
        eng.begin(sup)
        ef.rep_suppressive_fire(eng, sup, pc.pos)
        eng.end(sup)
        # Enemy moves out of suppression zone: BOTH fire, Trooper spends 1 reaction
        eng.begin(pc)
        ef.suppressive_fire_trigger(eng, pc, (25, 10, 0), (45, 10, 0))
        self.assertLess(pc.hp, 80)
        self.assertFalse(trp.reaction)
        self.assertFalse(sup.reaction)
        # Suppressor still has 1 extra specialized reaction left
        self.assertEqual(sup.uses.get("suppress_reactions"), 1)

    def test_fragmentation_cannon_requires_deployed_and_unmoved(self):
        b = Board(60, 60)
        frag = enemy("republic-fragmentation-team", "f1", (10, 10, 0))
        pc = make_pc("p1", (30, 10, 0), hp=60, ac=10)
        cannon = next(w for w in frag.weapons if w.name == "Fragmentation Cannon")
        eng = Engine(b, [frag, pc], Dice(1, scripted=[18, 4, 4, 4]))
        eng.begin(frag)
        self.assertFalse(eng.weapon_legal(frag, cannon))
        with self.assertRaises(IllegalAction):
            eng.attack(frag, pc, cannon, mode="free")
        ef.rep_toggle_deployed(eng, frag)
        self.assertTrue(eng.weapon_legal(frag, cannon))
        frag.moved = 5
        self.assertFalse(eng.weapon_legal(frag, cannon))

    def test_cone_weapons_blocked_by_solid_wall(self):
        wall = Terrain("w1", frozenset({(20, 10)}), 50, 4, True, True, height=10)
        b = Board(60, 60, [wall])
        rep = enemy("republic-repeater-team", "r1", (10, 10, 0))
        behind = make_pc("p1", (30, 10, 0), hp=60)
        clear = make_pc("p2", (20, 15, 0), hp=60)
        eng = Engine(b, [rep, behind, clear], Dice(1, scripted=[4, 4, 4, 4, 2, 2]))
        eng.begin(rep)
        ef.rep_cone_weapon(eng, rep, (30, 10, 0), "Repeating Blaster", 60, 14, "dex", Damage(4, 6))
        self.assertEqual(behind.hp, 60)  # blocked by opaque solid wall
        self.assertLess(clear.hp, 60)  # unblocked target hit

    def test_ai_uses_breaching_charge_and_suppressive_fire(self):
        # Sith Trooper adjacent to destructible obstacle uses Breaching Charge
        crate = Terrain("c1", frozenset({(15, 10)}), 20, 2, False, True)
        b = Board(60, 60, [crate])
        trp = enemy("sith-trooper", "t1", (10, 10, 0))
        pc = make_pc("p1", (35, 10, 0), hp=60)
        from bblab.policy import Policy
        eng = Engine(b, [trp, pc], Dice(1), trace=True)
        eng.round = 1
        eng.begin(trp)
        Policy("competent").turn(eng, trp)
        self.assertEqual(trp.uses.get("sith_breach"), 1)
        self.assertTrue(any(ev.kind == "ability" and ev.data.get("name") == "Breaching Charge" for ev in eng.events))

        # Republic Trooper establishes Suppressive Fire zone
        b2 = Board(60, 60)
        rt = enemy("republic-trooper", "r1", (10, 10, 0))
        pc2 = make_pc("p2", (40, 10, 0), hp=60)
        eng2 = Engine(b2, [rt, pc2], Dice(1), trace=True)
        eng2.round = 1
        eng2.begin(rt)
        Policy("competent").turn(eng2, rt)
        self.assertIsNotNone(rt.uses.get("suppress_zone"))
        self.assertTrue(any(ev.kind == "ability" and ev.data.get("name") == "Suppressive Fire" for ev in eng2.events))

    def test_generator_and_simulation_smoke_both_new_factions(self):
        self.assertIn("Old Republic", GENERATOR_FACTIONS)
        self.assertIn("Sith Empire", GENERATOR_FACTIONS)
        for fac in ("Old Republic", "Sith Empire"):
            res = generate_encounter(150, fac, style="Mixed")
            self.assertIn(res.status, ("success", "outside-range"))
            self.assertIsNotNone(res.roster)

        party = [
            ("Guardian", 5, "generalist"),
            ("Commando", 5, "generalist"),
            ("Operative", 5, "generalist"),
            ("Sage", 5, "generalist"),
        ]
        for idx, foes in enumerate([
            [("sith-trooper", 2, None), ("sith-interdictor", 1, None), ("sith-commissar", 1, None), ("sith-acolyte", 1, None)],
            [("sith-shock-trooper", 1, None), ("sith-apprentice", 1, None), ("sith-marauder", 1, None)],
            [("sith-juggernaut", 1, None), ("sith-inquisitor", 1, None), ("sith-warcaster", 1, None)],
            [("sith-lord", 1, None)],
            [("republic-trooper", 2, None), ("republic-suppressor", 1, None), ("republic-trapper", 1, None), ("republic-combat-engineer", 1, None)],
            [("republic-concussion-trooper", 1, None), ("republic-fire-controller", 1, None), ("republic-repeater-team", 1, None)],
            [("republic-sonic-gunner", 1, None), ("republic-fragmentation-team", 1, None)],
            [("republic-siege-walker", 1, None)],
            [("republic-jedi-padawan", 1, None), ("republic-jedi-consular", 1, None), ("republic-jedi-battle-master", 1, None)],
        ]):
            row, eng = custom_scenario(party, foes, map_name="cover", seed=50 + idx, trace=True)
            self.assertIn(row["outcome"], ("success", "failure", "timeout"), foes)
            self.assertGreater(len(eng.events), 0)


if __name__ == "__main__":
    unittest.main()
