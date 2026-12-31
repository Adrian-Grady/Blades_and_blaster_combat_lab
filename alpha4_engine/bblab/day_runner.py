"""Multi-encounter adventuring-day runner with persistent resource depletion.

Supports:
- Preset or custom 1–6 PC parties (using source stat profiles or Level 5 pregens)
- Generated encounters via bblab.encounter_generator (matching the website's ±10% EP algorithm)
- Preset rosters (clones, droids, imperials, rebels, specforce, beasts, criminals, security, etc.)
- Optional Short Rest / Long Rest between encounters via operations.rest
- Persistent HP, deaths, exhaustion, Bacta Patches, Hit Dice, supplies, and class/gadget resources
"""
from __future__ import annotations

import random
from dataclasses import dataclass

from .builds import profile as build_profile
from .catalogue import enemy, pregen
from .companions import spawn as companion_spawn
from .encounter_generator import (
    available_encounter_styles,
    format_roster_summary,
    generate_encounter,
    roster_to_enemy_specs,
)
from .model import Dice
from .operations import rest
from .scenarios import (
    BY_ID,
    EP,
    ROSTERS,
    Objective,
    calculate_ep_budget,
    maps,
    run,
    spawn,
)


@dataclass(frozen=True)
class DayStage:
    source: str = "generated"  # "generated" | "preset" | "rest"
    faction: str = "Droid Forces"  # used when source == "generated"
    difficulty_pct: int = 100  # EP budget multiplier when source == "generated"
    style: str = "Mixed"  # Horde | Mixed | Elite | Command Group
    bosses: str = "automatic"  # automatic | exclude | require
    max_enemies: int | None = None
    roster: str = "droids"  # used when source == "preset"
    map_name: str = "cover"
    objective: str = "clear"
    max_rounds: int = 12
    surprise: bool = False
    rest_before: str = "none"  # legacy hook: none | short | long
    rest_kind: str = "short"  # used when source == "rest": short | long


def _apply_rest_safe(actor, kind: str, dice: Dice) -> str:
    if kind == "none" or actor.dead:
        return "none"
    if kind == "long" and actor.supplies <= 0:
        rest(actor, "long", dice)  # grants Short Rest benefits per v0.3.85 supplies rule
        return "short (no supplies)"
    rest(actor, kind, dice)
    return kind


def _reset_encounter_state(actor, pos) -> None:
    actor.pos = pos
    actor.effects.clear()
    actor.recurring.clear()
    actor.present = None
    actor.charge = None
    actor.concentrating = None
    actor.turn = 0
    actor.reaction = True
    actor.attacked_targets.clear()
    actor.weapon_damaged_this_turn.clear()
    actor.style_used.clear()
    actor.unloaded.clear()
    actor.uses = {
        k: v
        for k, v in actor.uses.items()
        if k in ("consular_revived", "indomitable", "death_yet_force", "wither_loss")
    }


def _snapshot_resources(pcs: list) -> dict[str, int]:
    return {
        "fp_remaining": sum(a.resources.get("FP", 0) for a in pcs if not a.dead),
        "ec_remaining": sum(a.resources.get("EC", 0) for a in pcs if not a.dead),
        "energy_remaining": sum(a.resources.get("Energy", 0) for a in pcs if not a.dead),
        "bacta_remaining": sum(a.resources.get("bacta_patch", 0) for a in pcs if not a.dead),
        "hit_dice_remaining": sum(a.hit_dice for a in pcs if not a.dead),
        "supplies_remaining": sum(a.supplies for a in pcs if not a.dead),
        "exhaustion_total": sum(a.exhaustion for a in pcs if not a.dead),
    }


def _build_stage_enemies(stage: DayStage, levels: list[int], rng: random.Random):
    if stage.source == "generated":
        budget = calculate_ep_budget(levels, stage.difficulty_pct)
        style = stage.style
        if style not in available_encounter_styles(stage.faction):
            style = "Mixed"
        res = generate_encounter(
            budget=budget,
            faction=stage.faction,
            style=style,
            bosses=stage.bosses,
            max_enemies=stage.max_enemies,
            rng=rng.random,
        )
        if res.roster is None:
            raise ValueError(f"Could not generate {stage.faction} encounter ({budget} EP): {res.reason}")
        specs = roster_to_enemy_specs(res.roster.counts, rng.random)
        expanded: list[tuple[str, str | None]] = []
        for name, qty, role in specs:
            expanded.extend([(name, role)] * qty)
        return expanded, res.roster.spent, budget, format_roster_summary(res.roster.counts), res.status, res.roster.notes
    else:
        ro = ROSTERS[stage.roster]
        spent = sum(EP.get(BY_ID.get(n, n), 0) for n, _ in ro)
        budget = calculate_ep_budget(levels, 100)
        counts: dict[str, int] = {}
        for n, _ in ro:
            counts[n] = counts.get(n, 0) + 1
        summary = ", ".join(f"{q}× {n}" for n, q in counts.items())
        return list(ro), spent, budget, summary, "preset", []


def run_day_route(
    stages: list[DayStage],
    party_specs: list[tuple[str, int, str]],
    seed: int = 1,
    mode: str = "competent",
    enemy_mode: str = "competent",
    profile_kind: str = "source",
    ruleset: str | None = None,
    trace_last: bool = False,
):
    """Run a multi-encounter adventuring day with persistent attrition.

    Returns (route_summary, stage_rows, last_engine).
    """
    if not stages:
        raise ValueError("At least one stage is required.")
    if not party_specs:
        raise ValueError("At least one PC is required.")

    levels = [lvl for _, lvl, _ in party_specs]
    pcs = None
    companions: list = []
    stage_rows: list[dict] = []
    last_eng = None
    rest_dice = Dice(seed + 991)
    gen_rng = random.Random(seed * 7919 + 17)
    stopped = False

    for idx, stage in enumerate(stages):
        board = maps(stage.map_name)
        pc_positions = spawn(board, len(party_specs), "pc")

        if pcs is None:
            pcs = []
            for i, ((sub, lvl, approach), pos) in enumerate(zip(party_specs, pc_positions)):
                if profile_kind == "source":
                    a = build_profile(sub, f"p{i}", pos, lvl, approach)[0]
                else:
                    a = pregen(sub, f"p{i}", pos)
                pcs.append(a)
            for a in pcs:
                c = companion_spawn(a, board, {x.pos for x in pcs + companions})
                if c:
                    companions.append(c)
        else:
            for a, pos in zip(pcs, pc_positions):
                _reset_encounter_state(a, pos)
            occupied = {x.pos for x in pcs}
            for c in companions:
                if c.dead:
                    continue
                owner = next((a for a in pcs if a.id == c.owner), None)
                if not owner:
                    continue
                nbr = next((q for q, _ in board.neighbors(owner.pos) if q not in occupied), owner.pos)
                _reset_encounter_state(c, nbr)
                occupied.add(nbr)

        rest_applied = "none"
        if stage.source == "rest":
            statuses = {_apply_rest_safe(a, stage.rest_kind, rest_dice) for a in pcs}
            for c in companions:
                if not c.dead:
                    owner_had_sup = stage.rest_kind == "long" and any(a.id == c.owner and not a.dead for a in pcs)
                    if owner_had_sup and "long" in statuses:
                        c.hp = c.max_hp
                        c.exhaustion = max(0, c.exhaustion - 2)
                    else:
                        rest(c, "short", rest_dice)
            rest_applied = stage.rest_kind if stage.rest_kind in statuses else next(iter(statuses))
            res_snap = _snapshot_resources(pcs)
            hp_max = sum(a.max_hp for a in pcs)
            hp_rem = sum(a.hp for a in pcs if not a.dead)
            deaths_now = sum(a.dead for a in pcs)
            label = "Short Rest" if stage.rest_kind == "short" else "Long Rest"
            note = "No supplies remaining — long rest skipped" if rest_applied == "skipped_no_supplies" else ""
            stage_rows.append(
                {
                    "seed": seed,
                    "stage_seed": seed + 1009 * idx,
                    "stage": idx + 1,
                    "source": "rest",
                    "faction_or_roster": label,
                    "difficulty_pct": 0,
                    "rest_before": rest_applied,
                    "outcome": "rest",
                    "rounds": 0,
                    "hp_remaining": hp_rem,
                    "hp_max": hp_max,
                    "hp_pct": (hp_rem / hp_max * 100.0) if hp_max else 0.0,
                    "any_down": 0,
                    "downed": 0,
                    "deaths": deaths_now,
                    "healing": 0,
                    "consumables": 0,
                    "ep": 0,
                    "ep_budget": 0,
                    "gen_status": "rest",
                    "roster_summary": label,
                    "notes": note,
                    **res_snap,
                }
            )
            continue

        if idx > 0 and stage.rest_before != "none":
            statuses = {_apply_rest_safe(a, stage.rest_before, rest_dice) for a in pcs}
            rest_applied = stage.rest_before if stage.rest_before in statuses else next(iter(statuses))

        for a in pcs:
            a.surprised = stage.surprise

        expanded, spent_ep, budget_ep, roster_summary, gen_status, gen_notes = _build_stage_enemies(
            stage, levels, gen_rng
        )
        foe_positions = spawn(board, len(expanded), "enemy")
        foes = [enemy(n, f"e{j}", p, s) for j, ((n, s), p) in enumerate(zip(expanded, foe_positions))]

        dest = board.point(board.width - 15, board.height // 10 * 5) if stage.objective == "extract" else board.point(15, 15)
        want_trace = trace_last
        row, eng = run(
            board,
            pcs + companions + foes,
            seed=seed + 1009 * idx,
            objective=Objective(stage.objective, stage.max_rounds, dest),
            mode=mode,
            enemy_mode=enemy_mode,
            trace=want_trace,
            ruleset=ruleset,
        )
        last_eng = eng
        res_snap = _snapshot_resources(pcs)
        hp_max = row["hp_max"]
        stage_seed = row["seed"]
        actor_names = {a.id: a.name for a in eng.actors.values()}
        stage_row = {
            **row,
            **res_snap,
            "seed": seed,
            "stage_seed": stage_seed,
            "stage": idx + 1,
            "source": stage.source,
            "faction_or_roster": stage.faction if stage.source == "generated" else stage.roster,
            "difficulty_pct": stage.difficulty_pct if stage.source == "generated" else 100,
            "rest_before": rest_applied,
            "ep": spent_ep,
            "ep_budget": budget_ep,
            "gen_status": gen_status,
            "roster_summary": roster_summary,
            "notes": "; ".join(gen_notes),
            "hp_pct": (row["hp_remaining"] / hp_max * 100.0) if hp_max else 0.0,
            "_actor_names": actor_names,
            "_events": [
                {"round": ev.round, "actor": ev.actor, "kind": ev.kind, "data": ev.data}
                for ev in eng.events
            ] if want_trace else [],
        }
        stage_rows.append(stage_row)
        if row["outcome"] != "success":
            stopped = True
            break

    last_stage = stage_rows[-1]
    combat_configured = sum(1 for st in stages if st.source != "rest")
    combat_rows = [r for r in stage_rows if r["source"] != "rest"]
    rest_rows = [r for r in stage_rows if r["source"] == "rest"]
    hp_max = last_stage["hp_max"]
    route_summary = {
        "seed": seed,
        "stages_configured": combat_configured,
        "stages_attempted": len(combat_rows),
        "stages_cleared": sum(1 for r in combat_rows if r["outcome"] == "success"),
        "rests_taken": sum(1 for r in rest_rows if r["rest_before"] in ("short", "long")),
        "completed_all": int(not stopped and len(combat_rows) == combat_configured),
        "final_outcome": combat_rows[-1]["outcome"] if combat_rows else "rest",
        "any_down": int(any(r["any_down"] for r in combat_rows)),
        "any_death": int(any(r["deaths"] > 0 for r in stage_rows)),
        "total_deaths": last_stage["deaths"],
        "final_hp": last_stage["hp_remaining"],
        "hp_max": hp_max,
        "final_hp_pct": (last_stage["hp_remaining"] / hp_max * 100.0) if hp_max else 0.0,
        "total_rounds": sum(r["rounds"] for r in combat_rows),
        "total_healing": sum(r["healing"] for r in combat_rows),
        "total_consumables": sum(r["consumables"] for r in combat_rows),
        "fp_remaining": last_stage["fp_remaining"],
        "ec_remaining": last_stage["ec_remaining"],
        "bacta_remaining": last_stage["bacta_remaining"],
        "hit_dice_remaining": last_stage["hit_dice_remaining"],
        "supplies_remaining": last_stage["supplies_remaining"],
    }
    return route_summary, stage_rows, last_eng
