import random
import unittest

from bblab.day_runner import DayStage, run_day_route
from bblab.encounter_generator import (
    BY_ID,
    GENERATOR_FACTIONS,
    available_encounter_styles,
    encounter_tolerance,
    generate_encounter,
    roster_to_enemy_specs,
)


class TestEncounterGenerator(unittest.TestCase):
    def test_all_factions_generate_within_band(self):
        self.assertGreaterEqual(len(GENERATOR_FACTIONS), 10)
        for fac in GENERATOR_FACTIONS:
            res = generate_encounter(100, fac, style="Mixed", rng=random.Random(42).random)
            self.assertIn(res.status, ("success", "outside-range"), fac)
            self.assertIsNotNone(res.roster)
            if res.status == "success":
                lo, hi = encounter_tolerance(100)
                self.assertTrue(lo <= res.roster.spent <= hi, f"{fac}: {res.roster.spent} not in {lo}..{hi}")

    def test_command_group_disallowed_for_beasts_and_criminals(self):
        for fac in ("Beasts", "Criminals"):
            self.assertNotIn("Command Group", available_encounter_styles(fac))
            res = generate_encounter(100, fac, style="Command Group")
            self.assertEqual(res.status, "impossible")

    def test_beasts_prefers_pure_species(self):
        res = generate_encounter(100, "Beasts", style="Mixed", rng=random.Random(7).random)
        self.assertEqual(res.status, "success")
        self.assertIsNotNone(res.roster)
        self.assertEqual(len(res.roster.counts), 1)

    def test_boss_require_and_exclude(self):
        res_ex = generate_encounter(150, "Galactic Empire", bosses="exclude", rng=random.Random(3).random)
        self.assertIsNotNone(res_ex.roster)
        for eid in res_ex.roster.counts:
            self.assertNotIn("Boss", BY_ID[eid]["traits"])

        res_req = generate_encounter(200, "Criminals", bosses="require", rng=random.Random(5).random)
        self.assertIsNotNone(res_req.roster)
        self.assertTrue(any("Boss" in BY_ID[eid]["traits"] for eid in res_req.roster.counts))

    def test_locked_quantity_preserved_and_outside_range_fallback(self):
        res = generate_encounter(100, "Droid Forces", locked={"b2-super-battle-droid": 2}, rng=random.Random(9).random)
        self.assertEqual(res.status, "success")
        self.assertEqual(res.roster.counts["b2-super-battle-droid"], 2)

        # Tiny impossible budget with max_enemies=1 returns closest feasible outside-range fallback
        res_out = generate_encounter(1, "Galactic Empire", max_enemies=1, rng=random.Random(1).random)
        self.assertEqual(res_out.status, "outside-range")
        self.assertIsNotNone(res_out.roster)
        self.assertEqual(res_out.roster.count, 1)

    def test_seeded_reproducibility_and_specforce_roles(self):
        r1 = generate_encounter(120, "Rebel Alliance", style="Mixed", rng=random.Random(123).random)
        r2 = generate_encounter(120, "Rebel Alliance", style="Mixed", rng=random.Random(123).random)
        self.assertEqual(r1.roster.counts, r2.roster.counts)

        specs = roster_to_enemy_specs({"rebel-specforce-operative": 3}, random.Random(11).random)
        self.assertEqual(sum(q for _, q, _ in specs), 3)
        for name, qty, role in specs:
            self.assertEqual(name, "Rebel SpecForce Operative")
            self.assertIn(role, ("Infiltrator", "Sniper", "Demolitionist", "Commander"))


class TestDayRunner(unittest.TestCase):
    def test_multi_encounter_day_tracks_resources_and_rests(self):
        party = [
            ("Guardian", 5, "generalist"),
            ("Commando", 5, "generalist"),
            ("Operative", 5, "generalist"),
            ("Sage", 5, "generalist"),
        ]
        stages = [
            DayStage(source="generated", faction="Droid Forces", difficulty_pct=75, style="Mixed", rest_before="none"),
            DayStage(source="generated", faction="Criminals", difficulty_pct=75, style="Mixed", rest_before="short"),
            DayStage(source="generated", faction="Beasts", difficulty_pct=75, style="Mixed", rest_before="long"),
        ]
        summary, srows, eng = run_day_route(stages, party, seed=42, ruleset="v0.3.85", trace_last=True)
        self.assertGreaterEqual(len(srows), 1)
        self.assertEqual(summary["stages_configured"], 3)
        self.assertIn(summary["final_outcome"], ("success", "failure", "timeout"))
        self.assertIsNotNone(eng)
        # Ensure every stage preserves the route seed (not overwritten by stage_seed).
        for idx, sr in enumerate(srows):
            self.assertEqual(sr["seed"], 42)
            self.assertEqual(sr["stage_seed"], 42 + 1009 * idx)
        if len(srows) >= 2:
            self.assertEqual(srows[1]["rest_before"], "short")
        if len(srows) >= 3:
            self.assertEqual(srows[2]["rest_before"], "long")
            # Long rest consumes supplies (started with 4 PCs * 5 supplies = 20)
            self.assertLess(srows[2]["supplies_remaining"], 20)

    def test_standalone_rest_stages_do_not_inflate_fight_count(self):
        party = [
            ("Guardian", 5, "generalist"),
            ("Commando", 5, "generalist"),
            ("Operative", 5, "generalist"),
            ("Sage", 5, "generalist"),
        ]
        stages = [
            DayStage(source="generated", faction="Droid Forces", difficulty_pct=75, style="Mixed"),
            DayStage(source="rest", rest_kind="short"),
            DayStage(source="generated", faction="Criminals", difficulty_pct=75, style="Mixed"),
            DayStage(source="rest", rest_kind="long"),
        ]
        summary, srows, _eng = run_day_route(stages, party, seed=7, ruleset="v0.3.85")
        self.assertEqual(summary["stages_configured"], 2)
        if len(srows) >= 2:
            self.assertEqual(srows[1]["source"], "rest")
            self.assertEqual(srows[1]["outcome"], "rest")
            self.assertEqual(srows[1]["rest_before"], "short")
            self.assertEqual(srows[1]["rounds"], 0)
            self.assertGreaterEqual(summary["rests_taken"], 1)
        if len(srows) >= 4:
            self.assertEqual(srows[3]["source"], "rest")
            self.assertEqual(srows[3]["rest_before"], "long")
            self.assertLess(srows[3]["supplies_remaining"], 20)


if __name__ == "__main__":
    unittest.main()
