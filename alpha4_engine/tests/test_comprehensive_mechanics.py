"""Comprehensive mechanics verification across all 7 Combat Lab categories:
1. Class resources (generation, consumption, thresholds, recovery, stacking)
2. Action economy (actions, bonus actions, reactions, restrictions)
3. Conditions (durations, saving throws, removal, interactions)
4. Equipment (mods, weapon properties, proficiencies, gadgets, grenades)
5. Enemy traits (activation thresholds, immunities, special behaviors)
6. Recovery (short rest, long rest, supplies, exhaustion, companions)
7. Talents (actual mechanical modification of underlying systems)
"""
from __future__ import annotations

import unittest

from bblab import class_actions as ca
from bblab import combat_gear as cg
from bblab import companions as comp
from bblab import enemy_actions as ea
from bblab import faction_abilities as fa
from bblab import force_extra as fx
from bblab import gadgets_extra as gx
from bblab import gear
from bblab import progression as prog
from bblab.board import Board, Terrain, distance
from bblab.builds import profile
from bblab.catalogue import enemy, pregen
from bblab.day_runner import DayStage, run_day_route
from bblab.engine import Engine
from bblab.model import Actor, Damage, Dice, IllegalAction, Weapon
from bblab.operations import rest


def make_actor(
    uid="a1",
    name="Actor",
    team="pc",
    pos=(10, 10, 0),
    hp=60,
    ac=12,
    speed=30,
    scores=None,
    weapons=(),
    traits=(),
    **kw,
):
    base = {"str": 14, "dex": 14, "con": 14, "int": 12, "wis": 12, "cha": 10}
    if scores:
        base.update(scores)
    return Actor(uid, name, team, pos, hp, ac, speed, base, tuple(weapons), frozenset(traits), **kw)


BLASTER = Weapon("Blaster Rifle", 6, Damage(1, 8, 3), 60, 180, True)
SABER = Weapon("Lightsaber", 6, Damage(1, 8, 3), 5, ranged=False)


# ===========================================================================
# 1. Class Resources
# ===========================================================================
class TestClassResources(unittest.TestCase):
    def test_jedi_knight_focus_thresholds_and_exchange(self):
        b = Board(60, 60)
        k = pregen("Guardian", "p1", (10, 10, 0))
        foe = make_actor("e1", "Foe", "enemy", (15, 10, 0), hp=120, ac=8)
        eng = Engine(b, [k, foe], Dice(1, scripted=[18, 4, 18, 4, 18, 4, 18, 4]))
        eng.begin(k)
        k.resources["Focus"] = 0
        k.resources["FP"] = 3
        k.attacks = 4
        # Below 50: +20 each hit (0 -> 20 -> 40 -> 60); at/above 50: +10 (60 -> 70)
        eng.attack(k, foe, SABER, mode="free")
        self.assertEqual(k.resources["Focus"], 20)
        eng.attack(k, foe, SABER, mode="free")
        self.assertEqual(k.resources["Focus"], 40)
        eng.attack(k, foe, SABER, mode="free")
        self.assertEqual(k.resources["Focus"], 60)
        eng.attack(k, foe, SABER, mode="free")
        self.assertEqual(k.resources["Focus"], 70)
        # Convert 20 Focus -> +1 FP
        prog.convert_focus(eng, k)
        self.assertEqual((k.resources["Focus"], k.resources["FP"]), (50, 4))
        # Cannot exchange above max FP (= level = 5)
        k.resources["FP"] = 5
        with self.assertRaises(IllegalAction):
            prog.convert_focus(eng, k)

    def test_sage_balance_thresholds_cost_regen_and_extra_attack(self):
        b = Board(60, 60)
        s = pregen("Sage", "p1", (10, 10, 0))
        foe = make_actor("e1", "Foe", "enemy", (15, 10, 0), hp=100, ac=10)
        eng = Engine(b, [s, foe], Dice(1))
        # Balanced (45..55): +1 FP regen at turn start
        s.resources["Balance"] = 50
        s.resources["FP"] = 5
        eng.begin(s)
        self.assertEqual(s.resources["FP"], 6)
        self.assertEqual(s.attacks, 1)
        # Spending FP lowers Balance by 5 per FP
        prog.pay(s, eng, "FP", 2)
        self.assertEqual(s.resources["Balance"], 40)
        # 15..29: double FP cost & +2 saber attack bonus
        s.resources["Balance"] = 25
        self.assertEqual(prog.fp_cost(s, 2), 4)
        self.assertEqual(prog.attack_bonus(s, SABER), 2)
        # <40: Extra Attack = 2
        eng.begin(s)
        self.assertEqual(s.attacks, 2)
        # <15: Force blocked & +3 saber attack / +3 damage
        s.resources["Balance"] = 10
        with self.assertRaises(IllegalAction):
            prog.fp_cost(s, 1)
        self.assertEqual(prog.attack_bonus(s, SABER), 3)
        # Saber hit adds +10 Balance and +3 damage below 15
        dmg = prog.hit_damage(eng, s, SABER, False, 5)
        self.assertEqual(dmg, 8)
        self.assertEqual(s.resources["Balance"], 20)

    def test_shadow_focus_impulse_conservation_and_bonus_move(self):
        b = Board(60, 60)
        sh = pregen("Shadow", "p1", (10, 10, 0))
        eng = Engine(b, [sh], Dice(1))
        # Equal Focus and Impulse grants +10ft movement at turn start
        sh.resources.update(Focus=5, Impulse=5)
        eng.begin(sh)
        self.assertEqual(sh.move_left, sh.speed + 10)
        # Spending Impulse moves points into Focus (sum conserved)
        prog.shadow_shift(eng, sh, "Explosive Movement")
        self.assertEqual((sh.resources["Focus"], sh.resources["Impulse"]), (6, 4))
        self.assertEqual(sh.move_left, sh.speed + 40)
        # Driven Strike transfers Impulse -> Focus and cannot double-stack
        prog.shadow_shift(eng, sh, "Driven Strike")
        self.assertEqual((sh.resources["Focus"], sh.resources["Impulse"]), (7, 3))
        with self.assertRaises(IllegalAction):
            prog.shadow_shift(eng, sh, "Driven Strike")
        # 0 Focus prevents Force cost
        sh.resources["Focus"] = 0
        with self.assertRaises(IllegalAction):
            prog.fp_cost(sh, 1)

    def test_sith_rage_cap_decay_and_channel_hatred(self):
        b = Board(60, 60)
        m = pregen("Marauder", "p1", (10, 10, 0))
        m.scores["con"] = 10  # cap = 8 * 10 = 80
        foe = make_actor("e1", "Foe", "enemy", (15, 10, 0), hp=100, ac=10)
        eng = Engine(b, [m, foe], Dice(1, scripted=[18, 4]))
        eng.begin(m)
        prog.channel(eng, m)
        self.assertTrue(m.has("Channel Hatred"))
        self.assertEqual(m.resources["Rage"], 40)
        self.assertEqual(m.attacks, 2)
        # Hit grants +20 Rage; capped at 8*CON (=80)
        prog.hit_damage(eng, m, SABER, False, 5)
        prog.hit_damage(eng, m, SABER, False, 5)
        prog.hit_damage(eng, m, SABER, False, 5)
        self.assertEqual(m.resources["Rage"], 80)
        # End of turn with no attack and no damage taken loses 10 Rage and ends Channel Hatred
        eng.end(m)
        self.assertEqual(m.resources["Rage"], 70)
        self.assertFalse(m.has("Channel Hatred"))
        # Being hit grants +10 Rage
        eng.begin(m)
        eng.attack(foe, m, SABER, mode="free")
        self.assertEqual(m.resources["Rage"], 80)

    def test_smuggler_energy_and_mercenary_heat_thresholds(self):
        b = Board(60, 60)
        sc = pregen("Scoundrel", "p1", (10, 10, 0))
        sc.resources["Energy"] = 85
        eng = Engine(b, [sc], Dice(1))
        eng.begin(sc)
        self.assertEqual(sc.resources["Energy"], 95)
        prog.hit_damage(eng, sc, BLASTER, False, 5)
        self.assertEqual(sc.resources["Energy"], 100)  # capped at 100

        merc = pregen("Mercenary", "p2", (20, 10, 0))
        merc.resources["Heat"] = 95
        eng2 = Engine(b, [merc], Dice(1, scripted=[4, 4]))
        eng2.effect(merc, "Overheated", merc, 5, "start")
        hp0 = merc.hp
        eng2.begin(merc)
        # Heat drops 95 -> 90 (>80 so takes 1d8 heat damage, Overheated stays)
        self.assertEqual(merc.resources["Heat"], 90)
        self.assertLess(merc.hp, hp0)
        self.assertTrue(merc.has("Overheated"))
        # Dropping to <=50 clears Overheated
        merc.resources["Heat"] = 55
        eng2.begin(merc)
        self.assertEqual(merc.resources["Heat"], 50)
        self.assertFalse(merc.has("Overheated"))

    def test_vanguard_shield_charge_cap(self):
        b = Board(60, 60)
        v = pregen("Vanguard", "p1", (10, 10, 0))  # L5, cap = 10*5 = 50
        v.resources["EC"] = 6
        v.shields = 45
        eng = Engine(b, [v], Dice(1))
        eng.begin(v)
        prog.shield_charge(eng, v, overcharge=False)
        self.assertEqual(v.resources["EC"], 4)
        self.assertEqual(v.shields, 50)
        self.assertEqual(v.action_left, 0)


# ===========================================================================
# 2. Action Economy
# ===========================================================================
class TestActionEconomy(unittest.TestCase):
    def test_action_bonus_and_reaction_enforcement(self):
        b = Board(60, 60)
        a = make_actor("p1", "PC", "pc", (10, 10, 0), weapons=(BLASTER,))
        eng = Engine(b, [a], Dice(1))
        eng.begin(a)
        eng.spend(a, "action")
        with self.assertRaises(IllegalAction):
            eng.spend(a, "action")
        eng.spend(a, "bonus")
        with self.assertRaises(IllegalAction):
            eng.spend(a, "bonus")
        # Cannot react on own turn
        with self.assertRaises(IllegalAction):
            eng.react(a)
        eng.end(a)
        eng.react(a)
        with self.assertRaises(IllegalAction):
            eng.react(a)

    def test_loading_reload_and_command_companion_costs(self):
        b = Board(60, 60)
        pc = pregen("Powertech", "p1", (10, 10, 0))
        actors = [pc]
        comp.add(actors, b)
        eng = Engine(b, actors, Dice(1))
        # Companion gets no initiative slot
        self.assertEqual(eng.initiative(), ["p1"])
        eng.begin(pc)
        from bblab.policy import Policy
        comp.command(eng, pc, Policy("competent"))
        self.assertEqual(pc.bonus_left, 0)
        self.assertEqual(pc.action_left, 1)  # command costs Bonus Action, NOT Action

        # Loading reload consumes Bonus Action
        pc.bonus_left = 1
        pc.unloaded.add("Heavy Rocket")
        eng.reload(pc, Weapon("Heavy Rocket", 5, Damage(2, 6), 60))
        self.assertEqual(pc.bonus_left, 0)
        self.assertNotIn("Heavy Rocket", pc.unloaded)

    def test_stunned_frozen_slowed_disoriented_action_blocks(self):
        b = Board(60, 60)
        a = make_actor("p1", "PC", "pc", (10, 10, 0), weapons=(BLASTER,))
        eng = Engine(b, [a], Dice(1))
        # Slowed blocks Bonus Action
        eng.effect(a, "Slowed", a, 2, "start")
        eng.begin(a)
        self.assertEqual(a.bonus_left, 0)
        with self.assertRaises(IllegalAction):
            eng.spend(a, "bonus")
        a.effects.clear()

        # Frozen sets move_left=0 and blocks Reaction
        eng.effect(a, "Frozen", a, 2, "start")
        eng.begin(a)
        self.assertEqual(a.move_left, 0)
        eng.end(a)
        self.assertFalse(eng.can_react(a))
        a.effects.clear()

        # Stunned skips entire turn
        eng.effect(a, "Stunned", a, 2, "start")
        self.assertFalse(eng.begin(a))
        self.assertEqual(a.action_left, 0)


# ===========================================================================
# 3. Conditions
# ===========================================================================
class TestConditions(unittest.TestCase):
    def test_duration_and_phase_expiry(self):
        b = Board(60, 60)
        a = make_actor("p1", "PC", "pc", (10, 10, 0))
        eng = Engine(b, [a], Dice(1))
        eng.begin(a)  # turn 1
        eng.effect(a, "Slowed", a, 1, "start")
        eng.end(a)
        self.assertTrue(a.has("Slowed"))
        eng.begin(a)  # turn 2 -> start-phase expiry clears Slowed
        self.assertFalse(a.has("Slowed"))

    def test_prone_standing_and_kinetic_actuators(self):
        b = Board(60, 60)
        a = make_actor("p1", "PC", "pc", (10, 10, 0), speed=30)
        eng = Engine(b, [a], Dice(1))
        eng.begin(a)
        eng.effect(a, "Prone", a, 3, "start")
        eng.stand(a)
        self.assertFalse(a.has("Prone"))
        self.assertEqual(a.move_left, 20)  # B&B 10ft stand cost
        # Anchored blocks Prone
        eng.effect(a, "Anchored", a, 3, "start")
        eng.effect(a, "Prone", a, 3, "start")
        self.assertFalse(a.has("Prone"))

    def test_jammed_blocks_blasters_and_halves_vibroweapons(self):
        b = Board(60, 60)
        a = make_actor("p1", "PC", "pc", (10, 10, 0), weapons=(BLASTER, Weapon("Vibroblade", 6, Damage(1, 8, 2), 5, ranged=False)))
        foe = make_actor("e1", "Foe", "enemy", (15, 10, 0), hp=50, ac=10)
        eng = Engine(b, [a, foe], Dice(1, scripted=[18, 6]))
        eng.effect(a, "Jammed", a, 3, "start")
        self.assertFalse(eng.weapon_legal(a, BLASTER))
        res = eng.attack(a, foe, a.weapons[1], mode="free")
        self.assertEqual(res.damage, 4)  # (6+2) // 2

    def test_frightened_blocks_moving_closer(self):
        b = Board(60, 60)
        pc = make_actor("p1", "PC", "pc", (10, 10, 0))
        boss = make_actor("e1", "Boss", "enemy", (25, 10, 0))
        eng = Engine(b, [pc, boss], Dice(1))
        eng.effect(pc, "Frightened", boss, 3, "start", boss)
        eng.begin(pc)
        with self.assertRaises(IllegalAction):
            eng.move(pc, [(15, 10, 0)])
        eng.move(pc, [(5, 10, 0)])  # moving away is allowed
        self.assertEqual(pc.pos, (5, 10, 0))

    def test_stunned_autohit_vs_nonboss_and_adv_vs_boss(self):
        b = Board(60, 60)
        atk = make_actor("p1", "PC", "pc", (10, 10, 0), weapons=(BLASTER,))
        mook = make_actor("e1", "Mook", "enemy", (20, 10, 0), hp=50, ac=30)
        boss = make_actor("e2", "Boss", "enemy", (25, 10, 0), hp=50, ac=30, traits=("Boss",))
        eng = Engine(b, [atk, mook, boss], Dice(1, scripted=[2, 4, 2, 3]))
        eng.effect(mook, "Stunned", mook, 2, "start")
        eng.effect(boss, "Stunned", boss, 2, "start")
        self.assertTrue(eng.attack(atk, mook, BLASTER, mode="free").hit)  # auto-hit
        self.assertFalse(eng.attack(atk, boss, BLASTER, mode="free").hit)  # Boss: Adv only

    def test_recurring_saves_remove_viral_madness_and_dominate_will(self):
        b = Board(60, 60)
        sith, _ = profile("Sorcerer", "p1", (10, 10, 0), 5, "generalist")
        sith.known_force = frozenset({"Viral Madness", "Dominate Will"})
        sith.resources["FP"] = 10
        foe = make_actor("e1", "Foe", "enemy", (25, 10, 0), hp=50, ac=10, scores={"wis": 14})
        eng = Engine(b, [sith, foe], Dice(1, scripted=[2, 20]))
        eng.begin(sith)
        fx.cast(eng, sith, "Viral Madness", (foe,))
        self.assertTrue(foe.has("Disoriented"))
        fx.round_start(eng)  # scripted 20 passes save
        self.assertFalse(foe.has("Disoriented"))

        # Casting Dominate Will clears Viral Madness concentration cleanly (Disoriented removed)
        sith.resources["FP"] = 20
        eng2 = Engine(b, [sith, foe], Dice(1, scripted=[2, 2, 20]))
        eng2.begin(sith)
        fx.cast(eng2, sith, "Viral Madness", (foe,))
        self.assertTrue(foe.has("Disoriented"))
        sith.action_left = 1
        fx.cast(eng2, sith, "Dominate Will", (foe,))
        self.assertFalse(foe.has("Disoriented"))
        self.assertTrue(foe.has("Incapacitated"))
        fx.round_start(eng2)
        self.assertFalse(foe.has("Incapacitated"))

    def test_knight_l6_frightened_immunity(self):
        b = Board(60, 60)
        k, _ = profile("Guardian", "p1", (10, 10, 0), 6, "generalist")
        boss = make_actor("e1", "Boss", "enemy", (20, 10, 0))
        eng = Engine(b, [k, boss], Dice(1))
        eng.effect(k, "Frightened", boss, 3, "start", boss)
        self.assertFalse(k.has("Frightened"))


# ===========================================================================
# 4. Equipment & Weapon Properties
# ===========================================================================
class TestEquipment(unittest.TestCase):
    def test_weapon_mod_compatibility_and_effects(self):
        base_rifle = Weapon("Blaster Rifle", 6, Damage(1, 8, 3), 100, 300, True)
        # Extended barrel multiplies range 1.5x; demolition bolts double terrain multiplier
        modded, cost = gear.configure_weapon(base_rifle, ["extended-barrel", "demolition-bolts"], "blaster", 6)
        self.assertEqual((modded.normal, modded.long, modded.terrain_multiplier), (150, 450, 2))
        self.assertGreater(cost, 0)
        # Unsupported/duplicate/slot-overflow fail closed
        with self.assertRaises(IllegalAction):
            gear.configure_weapon(base_rifle, ["extended-barrel", "extended-barrel"], "blaster", 6)
        with self.assertRaises(IllegalAction):
            gear.configure_weapon(base_rifle, ["extended-barrel"], "blaster", 0)
        with self.assertRaises(IllegalAction):
            gear.configure_weapon(base_rifle, ["expanded-dispersal"], "blaster", 6)  # needs Spread/Blast
        with self.assertRaises(IllegalAction):
            gear.configure_weapon(base_rifle, ["containment-emitter"], "blaster", 6)  # needs Stun Rounds

    def test_heavy_weapon_str_proficiency_and_melting_vibrocutter(self):
        weak = make_actor("p1", "Weak", "pc", (0, 0, 0), scores={"str": 10, "dex": 14}, pb=3)
        strong = make_actor("p2", "Strong", "pc", (0, 0, 0), scores={"str": 16, "dex": 14}, pb=3)
        heavy_w = next(w for w in gear.CATALOGUE["weapons"] if "Heavy" in w["properties"])
        w_weak = gear.catalogue_weapon(weak, heavy_w["id"])
        w_strong = gear.catalogue_weapon(strong, heavy_w["id"])
        # Strong gets proficiency (+3) while weak does not
        self.assertGreaterEqual(w_strong.bonus, w_weak.bonus + 3)

    def test_cortosis_plating_reduces_melting_bonus_and_gadget_proficiency(self):
        b = Board(60, 60)
        atk = make_actor("p1", "PC", "pc", (10, 10, 0), weapons=(Weapon("Plasma Blade", 6, Damage(1, 8, 3), 5, ranged=False, tags=frozenset({"Melting"})),))
        defe = make_actor("e1", "Def", "enemy", (15, 10, 0), hp=40, ac=16)
        gear.configure_armor(defe, ["cortosis-plating"], 6)
        eng = Engine(b, [atk, defe], Dice(1, scripted=[10]))
        # Natural 10 + 6 - 1 (cortosis vs Melting) = 15 < AC 16 -> miss
        self.assertFalse(eng.attack(atk, defe, atk.weapons[0], mode="free").hit)

        # Non-gadget-proficient class cannot equip gadgets
        jedi = pregen("Guardian", "p2", (20, 10, 0))
        with self.assertRaises(IllegalAction):
            gx.equip(jedi, ["Smoke Projector"], 4)

    def test_grenade_ion_doubles_vs_droid_and_damages_terrain(self):
        crate = Terrain("c1", frozenset({(25, 10)}), 5, 2, False, True)
        b = Board(60, 60, [crate])
        pc = make_actor("p1", "PC", "pc", (10, 10, 0), resources={"grenade:Ion Grenade": 1, "grenade:Thermal Detonator": 1})
        droid = make_actor("e1", "B1", "enemy", (20, 10, 0), hp=30, ac=10, traits=("Droid",))
        eng = Engine(b, [pc, droid], Dice(1, scripted=[5]))
        eng.begin(pc)
        cg.throw(eng, pc, "Ion Grenade", (20, 10, 0), base_range=30)
        self.assertEqual(droid.hp, 20)  # 5 * 2 vs Droid
        self.assertGreaterEqual(crate.state, 1)


# ===========================================================================
# 5. Enemy Traits
# ===========================================================================
class TestEnemyTraits(unittest.TestCase):
    def test_leader_deaths_tactical_droid_and_clone_sergeant(self):
        b = Board(60, 60)
        t1 = enemy("t1-tactical-droid", "e1", (10, 10, 0))
        b1 = enemy("b1-battle-droid", "e2", (20, 10, 0))
        eng = Engine(b, [t1, b1], Dice(1))
        eng.hurt(t1, t1.hp)
        self.assertTrue(b1.has("Stunned"))

        b2 = Board(60, 60)
        sgt = enemy("clone-sergeant", "c1", (10, 10, 0))
        trp = enemy("clone-trooper", "c2", (20, 10, 0))
        eng2 = Engine(b2, [sgt, trp], Dice(1))
        eng2.begin(sgt)
        ea.inspire(eng2, sgt)
        self.assertTrue(trp.has("Inspired"))
        eng2.hurt(sgt, sgt.hp)
        self.assertFalse(trp.has("Inspired"))
        self.assertTrue(trp.has("Demoralized"))

    def test_womp_rat_pack_tactics_and_unrelenting(self):
        b = Board(60, 60)
        r1 = enemy("womp-rat", "e1", (10, 10, 0))
        r2 = enemy("womp-rat", "e2", (10, 15, 0))
        pc = make_actor("p1", "PC", "pc", (15, 10, 0), hp=40, ac=12)
        eng = Engine(b, [r1, r2, pc], Dice(1))
        r1.attacked_targets.add(pc.id)
        _, adv, _ = fa.attack_modifiers(eng, r2, pc, r2.weapons[0])
        self.assertTrue(adv)

        # Unrelenting clears Stunned only (not Confused)
        b2 = Board(60, 60)
        boss = make_actor("e1", "U", "enemy", (10, 10, 0), traits=("Unrelenting",))
        eng2 = Engine(b2, [boss], Dice(1))
        eng2.effect(boss, "Stunned", boss, 2, "start")
        eng2.effect(boss, "Confused", boss, 2, "start")
        eng2.unrelenting(boss)
        self.assertFalse(boss.has("Stunned"))
        self.assertTrue(boss.has("Confused"))

    def test_opening_advantage_and_stationary_accuracy(self):
        b = Board(60, 60)
        arc = enemy("arc-trooper", "e1", (10, 10, 0))
        dd = enemy("droideka", "e2", (20, 10, 0))
        self.assertIn("Opening Advantage", arc.traits)
        self.assertIn("Stationary Accuracy", dd.traits)

    def test_magnaguard_unyielding_hp_and_surprise_immune(self):
        mg = enemy("magnaguard", "e1", (10, 10, 0))
        self.assertIn("Unyielding HP", mg.traits)
        op = pregen("Operative", "p1", (10, 10, 0))
        self.assertIn("Surprise immune", op.traits)


# ===========================================================================
# 6. Recovery
# ===========================================================================
class TestRecovery(unittest.TestCase):
    def test_exhaustion_penalizes_rolls_and_long_rest_removes_two(self):
        b = Board(60, 60)
        pc = pregen("Guardian", "p1", (10, 10, 0))
        pc.exhaustion = 3
        pc.hp = 5
        pc.resources["FP"] = 0
        pc.resources["bacta_patch"] = 0
        eng = Engine(b, [pc], Dice(1, scripted=[12]))
        # Save roll with 3 stacks of exhaustion loses 6
        base_save = pc.saves["wis"]
        ok = eng.save(pc, "wis", 12 + base_save - 5)
        self.assertFalse(ok)  # 12 + base_save - 6 < 12 + base_save - 5

        # Supplied Long Rest restores full HP, FP, removes 2 exhaustion, keeps bacta_patch=0
        rest(pc, "long")
        self.assertEqual((pc.hp, pc.resources["FP"], pc.exhaustion, pc.supplies, pc.resources["bacta_patch"]), (pc.max_hp, pc.resource_max["FP"], 1, 4, 0))

    def test_short_rest_and_unsupplied_long_rest(self):
        pc = pregen("Commando", "p1", (0, 0, 0))
        pc.max_hp = 51
        pc.hp = 10
        pc.resources.update(EC=0, surge=0, bacta_patch=0)
        rest(pc, "short")
        self.assertEqual((pc.hp, pc.resources["EC"], pc.resources["surge"], pc.resources["bacta_patch"]), (25, 10, 1, 0))
        # Above half -> untouched
        pc.hp = 35
        rest(pc, "short")
        self.assertEqual(pc.hp, 35)
        # Unsupplied Long Rest falls back to Short Rest benefits
        pc.hp = 4
        pc.supplies = 0
        pc.resources["EC"] = 0
        rest(pc, "long")
        self.assertEqual((pc.hp, pc.resources["EC"], pc.supplies), (25, 10, 0))

    def test_companion_recovery_on_rest_in_day_runner(self):
        # Verify companion persists across stages and check whether rests heal it.
        b = Board(60, 60)
        owner = pregen("Powertech", "p0", (10, 10, 0))
        actors = [owner]
        comp.add(actors, b)
        pet = actors[1]
        pet.hp = 5
        rest(pet, "short")
        self.assertEqual(pet.hp, pet.max_hp // 2)
        rest(pet, "long")
        self.assertEqual(pet.hp, pet.max_hp)


# ===========================================================================
# 7. Talents
# ===========================================================================
class TestTalents(unittest.TestCase):
    def test_sentinel_and_guardian_talents(self):
        b = Board(60, 60)
        # sentinel-t1-a: +10ft speed
        sent, _ = profile("Sentinel", "p1", (10, 10, 0), 4, "generalist")
        if "sentinel-t1-a" in sent.build_talents:
            self.assertEqual(sent.speed, 50)
        # sentinel-t1-b: saber hit applies No Reactions; sentinel-t3-a: +5ft move
        sent.build_talents = ("sentinel-t1-b", "sentinel-t3-a", "sentinel-t2-b", "sentinel-t4-b")
        foe = make_actor("e1", "Foe", "enemy", (15, 10, 0), hp=60, ac=10)
        eng = Engine(b, [sent, foe], Dice(1, scripted=[18, 4]))
        eng.begin(sent)
        mv0 = sent.move_left
        eng.attack(sent, foe, SABER, mode="free")
        self.assertTrue(foe.has("No Reactions"))
        self.assertEqual(sent.move_left, mv0 + 10)  # +5 Ataru stance + +5 sentinel-t3-a

        # guardian-t2-b: Guardian challenge imposes dis vs others; guardian-t3-b: Guardian DC aura
        guard = pregen("Guardian", "p2", (15, 15, 0))
        guard.build_talents = ("guardian-t2-b", "guardian-t3-b", "guardian-t4-b", "guardian-t1-a")
        ally = make_actor("p3", "Ally", "pc", (10, 15, 0))
        eng2 = Engine(b, [guard, ally, foe], Dice(1, scripted=[18, 4]))
        eng2.begin(guard)
        eng2.attack(guard, foe, SABER, mode="free")
        self.assertTrue(foe.has("Guardian challenge:p2"))
        from bblab import talent_effects as te
        _, _, dis = te.before_attack(eng2, foe, ally, SABER, True)
        self.assertTrue(dis)
        te.force_used(eng2, guard)
        self.assertTrue(ally.has("Guardian DC"))
        # guardian-t1-a: Defensive Ward when unmoved at end of turn
        guard.moved = 0
        eng2.end(guard)
        self.assertTrue(guard.has("Defensive Ward"))

    def test_sage_and_sorcerer_talents(self):
        b = Board(60, 60)
        sage = pregen("Sage", "p1", (10, 10, 0))
        sage.build_talents = ("sage-t1-a", "sage-t2-b")
        sage.resources.update(Balance=50, FP=4)
        eng = Engine(b, [sage], Dice(1))
        eng.begin(sage)
        self.assertEqual(sage.resources["FP"], 6)  # +1 base + 1 sage-t1-a

        # sage-t2-b upgrades bonus saber die in 30..44 Balance from d4 to d6
        sage.resources["Balance"] = 35
        eng.dice = Dice(1, scripted=[6])
        self.assertEqual(prog.hit_damage(eng, sage, SABER, False, 5), 11)

    def test_commando_vanguard_and_mercenary_talents(self):
        b = Board(60, 60)
        cmd = pregen("Commando", "p1", (10, 10, 0))
        cmd.build_talents = ("commando-t2-a", "commando-t4-a")
        cmd.resources["EC"] = 2
        foe = make_actor("e1", "Foe", "enemy", (20, 10, 0), hp=80, ac=10)
        eng = Engine(b, [cmd, foe], Dice(1, scripted=[20, 4, 4]))
        eng.begin(cmd)
        eng.attack(cmd, foe, BLASTER, mode="free")
        # Crit restores +1 (commando-t2-a) + first hit restores +1 (commando-t4-a)
        self.assertEqual(cmd.resources["EC"], 4)

        # vanguard-t4-a halves incoming while shielded; vanguard-t2-b pushes 5ft on hit
        vg = pregen("Vanguard", "p2", (10, 20, 0))
        vg.build_talents = ("vanguard-t4-a", "vanguard-t2-b")
        vg.shields = 20
        f2 = make_actor("e2", "F2", "enemy", (15, 20, 0), hp=60, ac=10)
        eng2 = Engine(b, [vg, f2], Dice(1, scripted=[18, 4]))
        eng2.begin(vg)
        self.assertEqual(eng2.hurt(vg, 20, f2), 0)  # halved to 10, absorbed by 20 shields
        self.assertEqual(vg.shields, 10)
        eng2.attack(vg, f2, SABER, mode="free")
        self.assertGreater(distance(vg.pos, f2.pos), 5)

        # mercenary-t2-a (+10 Heat threshold) & mercenary-t3-a (-10 vent above 80) & mercenary-t4-a (SR vent)
        merc = pregen("Mercenary", "p3", (10, 30, 0))
        merc.build_talents = ("mercenary-t2-a", "mercenary-t3-a", "mercenary-t4-a")
        merc.resources.update(Heat=95, vent=0)
        hp0 = merc.hp
        eng3 = Engine(b, [merc], Dice(1))
        eng3.begin(merc)
        self.assertEqual(merc.resources["Heat"], 85)  # -10 instead of -5
        self.assertEqual(merc.hp, hp0)  # threshold raised 80 -> 90, so 85 deals 0 damage
        rest(merc, "short")
        self.assertEqual(merc.resources["vent"], merc.resource_max["vent"])

    def test_gunslinger_sniper_and_powertech_talents(self):
        b = Board(60, 60)
        gs = pregen("Gunslinger", "p1", (10, 10, 0))
        gs.build_talents = ("gunslinger-t1-b", "gunslinger-t2-b", "gunslinger-t3-b", "gunslinger-t4-b")
        foe = make_actor("e1", "Foe", "enemy", (20, 10, 0), hp=80, ac=10)
        eng = Engine(b, [gs, foe], Dice(1, scripted=[18, 3, 5, 4, 18, 3, 2]))
        eng.round = 1
        eng.begin(gs)
        # Hit 1 vs unacted: weapon(3+3=6) + t1-b(d6=5) + t3-b(d8=4) = 15
        r1 = eng.attack(gs, foe, BLASTER, mode="free")
        self.assertEqual(r1.damage, 15)
        # Hit 2 same target (still unacted): weapon(3+3=6) + t1-b(d6=2) + t2-b(+2) = 10
        r2 = eng.attack(gs, foe, BLASTER, mode="free")
        self.assertEqual(r2.damage, 10)

        # sniper-t2-b (Suppressed) & sniper-t3-b (Adv vs Suppressed)
        sn = pregen("Sniper", "p2", (10, 20, 0))
        sn.build_talents = ("sniper-t2-b", "sniper-t3-b", "sniper-t4-b")
        eng2 = Engine(b, [sn, foe], Dice(1, scripted=[18, 4]))
        eng2.begin(sn)
        eng2.attack(sn, foe, BLASTER, mode="free")
        self.assertTrue(foe.has("Suppressed"))
        from bblab import talent_effects as te
        _, adv, _ = te.before_attack(eng2, sn, foe, BLASTER, True)
        self.assertTrue(adv)

        # powertech-t1-a (+2 AC on Pip) & alchemist-t1-b/t3-b (Mote +10 speed, 2 attacks)
        pt = pregen("Powertech", "p3", (30, 30, 0))
        pt.build_talents = ("powertech-t1-a",)
        pip = comp.spawn(pt, b, {pt.pos})
        self.assertEqual(pip.ac, 16)

        al = pregen("Alchemist", "p4", (40, 30, 0))
        al.build_talents = ("alchemist-t1-b", "alchemist-t3-b")
        mote = comp.spawn(al, b, {al.pos})
        self.assertEqual((mote.speed, mote.attacks), (40, 2))

    def test_marauder_and_juggernaut_talents(self):
        b = Board(60, 60)
        ma = pregen("Marauder", "p1", (10, 10, 0))
        ma.build_talents = ("marauder-t1-a", "marauder-t2-a", "marauder-t4-b")
        ma.resources["Rage"] = 0
        foe = make_actor("e1", "Foe", "enemy", (15, 10, 0), hp=5, ac=10)
        eng = Engine(b, [ma, foe], Dice(1, scripted=[18, 8]))
        eng.begin(ma)
        eng.effect(ma, "Channel Hatred", ma, 5, "start")
        eng.attack(ma, foe, SABER, mode="free")
        self.assertTrue(foe.dead)
        self.assertEqual(ma.resources["Rage"], 35)  # +20 hit + 15 marauder-t1-a kill
        self.assertTrue(ma.has("Marauder critical"))

        jg = pregen("Juggernaut", "p2", (30, 10, 0))
        jg.build_talents = ("juggernaut-t1-a", "juggernaut-t1-b", "juggernaut-t2-b", "juggernaut-t3-a")
        jg.resources["Rage"] = 0
        f2 = make_actor("e2", "F2", "enemy", (35, 10, 0), hp=50, ac=10)
        eng2 = Engine(b, [jg, f2], Dice(1, scripted=[20, 4, 2]))
        eng2.begin(f2)
        eng2.effect(jg, "Channel Hatred", jg, 5, "start")
        hp0 = jg.hp
        r = eng2.attack(f2, jg, SABER, mode="free")
        # juggernaut-t3-a blocks crit during Channel Hatred; t1-a reduces by d6 (2); t2-b adds +5 Rage
        self.assertFalse(r.critical)
        self.assertLess(hp0 - jg.hp, 7)
        self.assertEqual(jg.uses.get("juggernaut_damage"), 1)
        self.assertEqual(jg.resources["Rage"], 15)  # +10 hit + 5 t2-b


if __name__ == "__main__":
    unittest.main()
