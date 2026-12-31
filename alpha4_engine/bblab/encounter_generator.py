"""Exact Python port of the Blades & Blasters website encounter generator.

Mirrors client/src/lib/encounterGenerator.ts and client/src/lib/encounterProfiles.ts.
Uses Python native arbitrary-precision ints for the exact EP-sum reachability bitsets.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Callable

from .catalogue import ENEMIES
from .scenarios import calculate_ep_budget

ENCOUNTER_STYLES = ("Horde", "Mixed", "Elite", "Command Group")
BOSS_PREFERENCES = ("automatic", "exclude", "require")
SPECFORCE_ROLES = ("Infiltrator", "Sniper", "Demolitionist", "Commander")

ROLES: dict[str, str] = {
    "b1-battle-droid": "infantry",
    "b2-super-battle-droid": "heavy",
    "t1-tactical-droid": "commander",
    "bx-commando-droid": "specialist",
    "droideka": "heavy",
    "dwarf-spider-droid": "support",
    "magnaguard": "elite",
    "st-x-super-tactical-droid": "commander",
    "clone-trooper": "infantry",
    "clone-sergeant": "commander",
    "clone-heavy-gunner": "heavy",
    "clone-sharpshooter": "specialist",
    "clone-shieldbearer": "support",
    "clone-combat-engineer": "support",
    "arc-trooper": "elite",
    "clone-commando": "elite",
    "stormtrooper": "infantry",
    "stormtrooper-sergeant": "commander",
    "heavy-stormtrooper": "heavy",
    "imperial-probe-droid": "support",
    "at-rt": "vehicle",
    "at-dp": "vehicle",
    "tx-225-occupier": "vehicle",
    "death-trooper": "elite",
    "purge-trooper": "elite",
    "at-dt": "vehicle",
    "at-st": "vehicle",
    "imperial-inquisitor": "elite",
    "rebel-ambusher": "infantry",
    "rebel-pathfinder": "support",
    "rebel-marksman": "specialist",
    "rebel-rocketeer": "heavy",
    "rebel-grenadier": "specialist",
    "rebel-demolitionist": "specialist",
    "rebel-saboteur": "specialist",
    "rebel-heavy-gunner": "heavy",
    "rebel-field-medic": "support",
    "rebel-cell-commander": "commander",
    "rebel-specforce-operative": "elite",
    "womp-rat": "infantry",
    "gorger": "infantry",
    "nydak": "heavy",
    "mogu": "heavy",
    "skriton": "elite",
    "wampa": "elite",
    "vornskyr": "specialist",
    "gundark": "elite",
    "rancor": "elite",
    "gangster": "infantry",
    "veteran": "elite",
    "smasher": "heavy",
    "tagger": "specialist",
    "torch": "heavy",
    "saboteur": "support",
    "enforcer": "heavy",
    "cutthroat": "specialist",
    "mercenary": "elite",
    "underworld-executioner": "elite",
    "security-guard": "infantry",
    "patrol-droid": "specialist",
    "riot-officer": "support",
    "suppressor": "heavy",
    "detention-officer": "specialist",
    "security-technician": "support",
    "automated-security-turret": "support",
    "security-enforcer-droid": "heavy",
    "rapid-response-officer": "elite",
    "security-marshal": "commander",
    "sith-assassin": "elite",
    "jedi-knight-enemy": "elite",
    # Sith Empire (v0.3.86+)
    "sith-trooper": "infantry",
    "sith-interdictor": "support",
    "sith-commissar": "commander",
    "sith-shock-trooper": "elite",
    "sith-acolyte": "specialist",
    "sith-apprentice": "specialist",
    "sith-marauder": "elite",
    "sith-juggernaut": "heavy",
    "sith-inquisitor": "elite",
    "sith-warcaster": "elite",
    "sith-lord": "commander",
    # Old Republic (v0.3.86+)
    "republic-trooper": "infantry",
    "republic-suppressor": "heavy",
    "republic-trapper": "specialist",
    "republic-concussion-trooper": "specialist",
    "republic-combat-engineer": "support",
    "republic-fire-controller": "commander",
    "republic-repeater-team": "heavy",
    "republic-sonic-gunner": "heavy",
    "republic-fragmentation-team": "heavy",
    "republic-siege-walker": "vehicle",
    "republic-jedi-padawan": "specialist",
    "republic-jedi-consular": "support",
    "republic-jedi-battle-master": "elite",
}

DEFAULT_PROFILE = {"mixed_size": 0.4, "infantry_share": 0.35, "command_support": 2}
PROFILES: dict[str, dict[str, float]] = {
    "Droid Forces": {"mixed_size": 0.55, "infantry_share": 0.6, "command_support": 3},
    "Clones": {"mixed_size": 0.35, "infantry_share": 0.35, "command_support": 2},
    "Galactic Empire": {"mixed_size": 0.4, "infantry_share": 0.4, "command_support": 2},
    "Rebel Alliance": {"mixed_size": 0.35, "infantry_share": 0.2, "command_support": 2},
    "Beasts": {"mixed_size": 0.3, "infantry_share": 0.0, "command_support": 0},
    "Criminals": {"mixed_size": 0.48, "infantry_share": 0.22, "command_support": 0},
    "Security Forces": {"mixed_size": 0.4, "infantry_share": 0.35, "command_support": 2},
    "Force Users": {"mixed_size": 0.1, "infantry_share": 0.0, "command_support": 0},
}

RATED_ENEMIES = [
    e for e in ENEMIES if isinstance(e.get("encounterPoints"), int) and e["encounterPoints"] > 0
]
GENERATOR_FACTIONS = list(dict.fromkeys(e["faction"] for e in RATED_ENEMIES))
BY_ID = {e["id"]: e for e in RATED_ENEMIES}
MAX_BUDGET = calculate_ep_budget([18] * 12, 200)


def encounter_role(enemy: dict) -> str:
    traits = enemy.get("traits", ())
    if "Commander" in traits:
        return "commander"
    if "Vehicle" in traits:
        return "vehicle"
    if enemy["id"] in ROLES:
        return ROLES[enemy["id"]]
    return "elite" if ("Boss" in traits or "Commando" in traits) else "infantry"


def encounter_profile(faction: str) -> dict[str, float]:
    return PROFILES.get(faction, DEFAULT_PROFILE)


def available_encounter_styles(faction: str) -> tuple[str, ...]:
    if faction in ("Beasts", "Criminals"):
        return ("Horde", "Mixed", "Elite")
    return ENCOUNTER_STYLES


def _is_boss(enemy: dict) -> bool:
    return "Boss" in enemy.get("traits", ())


def _is_commander(enemy: dict) -> bool:
    return "Commander" in enemy.get("traits", ())


def encounter_tolerance(budget: int) -> tuple[int, int]:
    """Integer arithmetic matching encounterTolerance() (±10%)."""
    return math.ceil(budget * 9 / 10), math.floor(budget * 11 / 10)


@dataclass
class GeneratedRoster:
    counts: dict[str, int]
    spent: int
    count: int
    deviation: float
    notes: list[str] = field(default_factory=list)


@dataclass
class GenerationResult:
    status: str  # "success" | "outside-range" | "impossible"
    min_ep: int
    max_ep: int
    roster: GeneratedRoster | None = None
    reason: str = ""


def _reachability(pool: list[dict], limit: int, ceiling: int) -> list[tuple[int, int]]:
    mask = (1 << (ceiling + 1)) - 1
    rows: list[tuple[int, int]] = [(1, 0)]  # (plain_bits, boss_bits)
    shifts = [(e["encounterPoints"], _is_boss(e)) for e in pool]
    for _ in range(limit):
        prev_plain, prev_boss = rows[-1]
        plain = 0
        boss = 0
        for shift, is_b in shifts:
            if is_b:
                boss |= (prev_plain | prev_boss) << shift
            else:
                plain |= prev_plain << shift
                boss |= prev_boss << shift
        plain &= mask
        boss &= mask
        if not (plain | boss):
            break
        rows.append((plain, boss))
    return rows


def _weighted(items: list, weights: list[float], rng: Callable[[], float]):
    total = sum(weights)
    if total <= 0:
        return items[-1]
    draw = rng() * total
    for item, w in zip(items[:-1], weights[:-1]):
        draw -= w
        if draw < 0:
            return item
    return items[-1]


def _sample(
    target: tuple[int, int, bool],
    rows: list[tuple[int, int]],
    pool: list[dict],
    locked: dict[str, int],
    style: str,
    rng: Callable[[], float],
) -> dict[str, int]:
    counts = dict(locked)
    n, ep, boss = target
    while n > 0:
        candidates: list[tuple[dict, bool]] = []
        weights: list[float] = []
        prev_plain, prev_boss = rows[n - 1]
        for enemy in pool:
            cost = enemy["encounterPoints"]
            remaining = ep - cost
            if remaining < 0:
                continue
            eboss = _is_boss(enemy)
            for previous_boss in (False, True):
                if (previous_boss or eboss) != boss:
                    continue
                bits = prev_boss if previous_boss else prev_plain
                if not ((bits >> remaining) & 1):
                    continue
                role = encounter_role(enemy)
                copies = counts.get(enemy["id"], 0)
                weight = 1.0
                if style == "Horde" and role == "infantry":
                    weight *= 2.5
                if style == "Elite" and role == "elite":
                    weight *= 1.7
                if style == "Command Group" and _is_commander(enemy) and not copies:
                    weight *= 2.0
                if role != "infantry" or style != "Horde":
                    weight /= 1.0 + 0.3 * copies
                if _is_commander(enemy) and copies:
                    weight *= 0.25
                candidates.append((enemy, previous_boss))
                weights.append(weight)
        chosen, prev_b = _weighted(candidates, weights, rng)
        cid = chosen["id"]
        counts[cid] = counts.get(cid, 0) + 1
        ep -= chosen["encounterPoints"]
        boss = prev_b
        n -= 1
    return counts


def _describe(counts: dict[str, int], budget: int, faction: str, style: str) -> GeneratedRoster:
    spent = 0
    count = 0
    leaders = 0
    bosses = 0
    for eid, qty in counts.items():
        e = BY_ID[eid]
        spent += qty * e["encounterPoints"]
        count += qty
        if _is_commander(e):
            leaders += qty
        if _is_boss(e):
            bosses += qty

    notes: list[str] = []
    if faction == "Beasts" and len(counts) > 1:
        notes.append(
            "Mixed species: no single-species roster fits the requested range and constraints."
        )
    if faction == "Criminals":
        if counts.get("tagger", 0) + counts.get("saboteur", 0) >= 3:
            notes.append(
                "High disruption density: multiple Taggers or Saboteurs add strong action-economy pressure."
            )
    if faction == "Security Forces":
        notes.append("Entrenched Overwatch: review cover, approaches, and objectives.")
        if counts.get("automated-security-turret"):
            notes.append("Fixed emplacement: establish each turret's 90° firing arc.")
    if leaders and count - leaders < leaders * encounter_profile(faction)["command_support"]:
        notes.append("Commanders have limited subordinate support.")
    if leaders > 1:
        notes.append("Multiple commanders: review overlapping command abilities.")
    if bosses > 1:
        notes.append("Multiple Boss enemies: review combined threat and action economy.")
    if style == "Command Group" and not leaders:
        notes.append("No commander in this roster (Command Group is a preference, not required).")
    if counts.get("rebel-specforce-operative"):
        notes.append("SpecForce Operatives are assigned roles when spawned in the simulator.")
    if counts.get("st-x-super-tactical-droid"):
        notes.append("ST-X EP includes Emergency Reinforcements; starting retinue is separate.")
    if count >= 10:
        notes.append("Large formation: review action economy and turn time.")

    return GeneratedRoster(
        counts=counts,
        spent=spent,
        count=count,
        deviation=(spent - budget) / budget * 100.0,
        notes=notes,
    )


def _score(roster: GeneratedRoster, faction: str, style: str, size_min: int, size_max: int) -> float:
    profile = encounter_profile(faction)
    position = 0.5 if size_max == size_min else (roster.count - size_min) / (size_max - size_min)
    desired = 0.9 if style == "Horde" else 0.08 if style == "Elite" else profile["mixed_size"]
    result = -9.0 * abs(position - desired) - abs(roster.deviation) * 0.04

    if faction == "Beasts":
        bosses = sum(qty for eid, qty in roster.counts.items() if _is_boss(BY_ID[eid]))
        return result - 12.0 * (len(roster.counts) - 1) - 3.0 * max(0, bosses - 1)

    infantry = leaders = bosses = elites = vehicles = 0
    roles_seen: set[str] = set()
    for eid, qty in roster.counts.items():
        e = BY_ID[eid]
        role = encounter_role(e)
        roles_seen.add(role)
        if role == "infantry":
            infantry += qty
        if role == "elite":
            elites += qty
        if role == "vehicle":
            vehicles += qty
        if _is_commander(e):
            leaders += qty
        if _is_boss(e):
            bosses += qty
        if role != "infantry":
            result -= max(0, qty - 2) * 0.25

    share = infantry / roster.count
    if style in ("Mixed", "Command Group"):
        result += min(len(roles_seen), 4) * 0.8
        result -= 3.0 * abs(share - profile["infantry_share"])

    if faction == "Criminals":
        result += min(len(roles_seen), 5) * 1.1
        supports = roster.counts.get("tagger", 0) + roster.counts.get("saboteur", 0)
        heavies = sum(roster.counts.get(k, 0) for k in ("smasher", "veteran", "torch", "enforcer"))
        bosses_here = roster.counts.get("underworld-executioner", 0)
        if supports and heavies:
            result += 2.2
        if supports > 2:
            result -= (supports - 2) * 1.5
        if roster.counts.get("mercenary", 0) > 1:
            result -= (roster.counts["mercenary"] - 1) * 0.8
        if bosses_here and roster.count > bosses_here:
            result += min(2, roster.count - bosses_here) * 0.8
        if style == "Horde":
            result += 2.5 * (roster.counts.get("gangster", 0) / roster.count)
        if style == "Elite":
            elite_sum = sum(roster.counts.get(k, 0) for k in ("mercenary", "underworld-executioner", "enforcer"))
            result += 1.8 * elite_sum / roster.count

    if faction == "Security Forces":
        turrets = roster.counts.get("automated-security-turret", 0)
        result -= 5.0 * max(0, turrets - 1)
        if turrets == roster.count:
            result -= 7.0
        if style in ("Mixed", "Command Group"):
            if roster.counts.get("security-guard") and roster.counts.get("riot-officer"):
                result += 1.8
            if roster.counts.get("riot-officer") and roster.counts.get("suppressor"):
                result += 1.6
            if roster.counts.get("security-technician") and any(
                roster.counts.get(k)
                for k in (
                    "security-guard",
                    "suppressor",
                    "automated-security-turret",
                    "rapid-response-officer",
                    "security-marshal",
                )
            ):
                result += 1.8
            if roster.counts.get("detention-officer") and roster.counts.get("security-enforcer-droid"):
                result += 1.6
            if turrets and roster.count > turrets:
                result += 0.6

    if faction == "Galactic Empire" and style in ("Mixed", "Command Group"):
        if vehicles and infantry:
            result += 2.0
        if vehicles and not infantry:
            result -= 1.0

    if faction == "Rebel Alliance":
        result -= 0.6 * roster.counts.get("rebel-heavy-gunner", 0)

    if style == "Horde":
        result += 3.0 * share
    if style == "Elite":
        result += 2.0 * elites / roster.count
    if leaders:
        support = roster.count - leaders
        result += min(1.0, support / max(1.0, leaders * profile["command_support"]))
        result -= max(0.0, leaders * profile["command_support"] - support) * 1.5
        result -= 2.0 * max(0, leaders - 1)
    if style == "Command Group":
        result += 6.0 if leaders else -6.0
    result -= max(0, bosses - 1) * (0.4 if faction == "Force Users" else 2.0)
    return result


def generate_encounter(
    budget: int,
    faction: str,
    style: str = "Mixed",
    bosses: str = "automatic",
    max_enemies: int | None = None,
    locked: dict[str, int] | None = None,
    rng: Callable[[], float] | None = None,
) -> GenerationResult:
    """Generate a faction roster matching the website's ±10% EP-band algorithm."""
    if rng is None:
        rng = random.random
    min_ep, max_ep = encounter_tolerance(budget)

    def impossible(reason: str) -> GenerationResult:
        return GenerationResult("impossible", min_ep, max_ep, reason=reason)

    if not isinstance(budget, int) or isinstance(budget, bool) or budget < 1 or budget > MAX_BUDGET:
        return impossible(f"Target EP must be an integer from 1 to {MAX_BUDGET}.")
    if style not in ENCOUNTER_STYLES or bosses not in BOSS_PREFERENCES:
        return impossible("Invalid composition or Boss preference.")
    if faction not in GENERATOR_FACTIONS:
        return impossible("Choose a faction with rated enemies.")
    if style not in available_encounter_styles(faction):
        return impossible(f"{style} is not available for {faction}.")
    if max_enemies is not None and (not isinstance(max_enemies, int) or max_enemies < 1):
        return impossible("Maximum enemies must be a positive integer.")

    clean_locked: dict[str, int] = {}
    locked_ep = 0
    locked_count = 0
    locked_boss = False
    for eid, qty in (locked or {}).items():
        if not isinstance(qty, int) or qty < 0:
            return impossible("Locked quantities must be nonnegative integers.")
        if not qty:
            continue
        e = BY_ID.get(eid)
        if not e or e["faction"] != faction:
            return impossible("A locked enemy is unrated or belongs to a different faction.")
        if bosses == "exclude" and _is_boss(e):
            return impossible("A locked Boss conflicts with Exclude bosses.")
        clean_locked[eid] = qty
        locked_count += qty
        locked_ep += qty * e["encounterPoints"]
        locked_boss = locked_boss or _is_boss(e)

    if max_enemies is not None and locked_count > max_enemies:
        return impossible("Locked enemies exceed the maximum enemy count.")

    pool = [
        e
        for e in RATED_ENEMIES
        if e["faction"] == faction and e["id"] not in clean_locked and (bosses != "exclude" or not _is_boss(e))
    ]
    if bosses == "require" and not locked_boss and not any(_is_boss(e) for e in pool):
        return impossible("No eligible Boss is available under these settings.")
    if not pool and not locked_count:
        return impossible("No rated enemies match these settings.")

    # For Beasts, prove pure-species feasibility before sampling mixed rosters.
    if faction == "Beasts" and len(clean_locked) <= 1:
        pure: list[GeneratedRoster] = []
        if locked_count:
            if min_ep <= locked_ep <= max_ep and (bosses != "require" or locked_boss):
                pure.append(_describe(clean_locked, budget, faction, style))
        else:
            for e in pool:
                if bosses == "require" and not _is_boss(e):
                    continue
                cost = e["encounterPoints"]
                lo = max(1, math.ceil(min_ep / cost))
                hi = min(max_enemies if max_enemies is not None else 10**9, math.floor(max_ep / cost))
                for n in range(lo, hi + 1):
                    pure.append(_describe({e["id"]: n}, budget, faction, style))
        if pure:
            sizes = [r.count for r in pure]
            smin, smax = min(sizes), max(sizes)
            scores = [_score(r, faction, style, smin, smax) for r in pure]
            best = max(scores)
            by_species: dict[str, int] = {}
            for r in pure:
                sp = next(iter(r.counts))
                by_species[sp] = by_species.get(sp, 0) + 1
            weights = [
                math.exp((sc - best) / 1.5) / by_species[next(iter(r.counts))]
                for r, sc in zip(pure, scores)
            ]
            return GenerationResult("success", min_ep, max_ep, roster=_weighted(pure, weights, rng))

    biggest = max((e["encounterPoints"] for e in pool), default=0)
    if not pool:
        if min_ep <= locked_ep <= max_ep:
            return GenerationResult("success", min_ep, max_ep, roster=_describe(clean_locked, budget, faction, style))
        return GenerationResult("outside-range", min_ep, max_ep, roster=_describe(clean_locked, budget, faction, style))

    cheapest = min(e["encounterPoints"] for e in pool)
    ceiling = max(0, max_ep - locked_ep, budget - locked_ep) + biggest
    limit = min(max(0, (max_enemies if max_enemies is not None else 10**9) - locked_count), ceiling // cheapest)
    rows = _reachability(pool, limit, ceiling)

    valid: list[list[tuple[int, int, bool]]] = []
    closest: list[tuple[int, int, bool]] = []
    closest_dist = 10**18
    for n, (plain_bits, boss_bits) in enumerate(rows):
        if n + locked_count == 0:
            continue
        matching: list[tuple[int, int, bool]] = []
        for boss_flag in (False, True):
            if bosses == "require" and not locked_boss and not boss_flag:
                continue
            bits = boss_bits if boss_flag else plain_bits
            while bits:
                lsb = bits & -bits
                ep = lsb.bit_length() - 1
                bits ^= lsb
                total = ep + locked_ep
                target = (n, ep, boss_flag)
                if min_ep <= total <= max_ep:
                    matching.append(target)
                dist = abs(total - budget)
                if dist < closest_dist:
                    closest = [target]
                    closest_dist = dist
                elif dist == closest_dist:
                    closest.append(target)
        if matching:
            valid.append(matching)

    if not valid and not closest:
        return impossible("No nonempty roster satisfies the boss and enemy-count constraints.")

    outside = not valid
    if outside:
        by_n: dict[int, list[tuple[int, int, bool]]] = {}
        for t in closest:
            by_n.setdefault(t[0], []).append(t)
        groups = [by_n[k] for k in sorted(by_n)]
    else:
        groups = valid

    size_min = groups[0][0][0] + locked_count
    size_max = groups[-1][0][0] + locked_count
    desired = 0.9 if style == "Horde" else 0.08 if style == "Elite" else encounter_profile(faction)["mixed_size"]
    group_weights = [
        math.exp(
            -4.0
            * abs(
                (0.5 if size_min == size_max else (g[0][0] + locked_count - size_min) / (size_max - size_min))
                - desired
            )
        )
        for g in groups
    ]

    candidates: dict[tuple, GeneratedRoster] = {}
    for _ in range(96):
        group = _weighted(groups, group_weights, rng)
        target = group[int(rng() * len(group))]
        counts = _sample(target, rows, pool, clean_locked, style, rng)
        key = tuple(sorted(counts.items()))
        if key not in candidates:
            candidates[key] = _describe(counts, budget, faction, style)

    rosters = list(candidates.values())
    if faction == "Beasts":
        fewest = min(len(r.counts) for r in rosters)
        rosters = [r for r in rosters if len(r.counts) == fewest]

    scores = [_score(r, faction, style, size_min, size_max) for r in rosters]
    best = max(scores)
    chosen = _weighted(rosters, [math.exp((sc - best) / 1.5) for sc in scores], rng)
    return GenerationResult("outside-range" if outside else "success", min_ep, max_ep, roster=chosen)


def roster_to_enemy_specs(
    counts: dict[str, int],
    rng: Callable[[], float] | None = None,
) -> list[tuple[str, int, str | None]]:
    """Expand generated ID->qty dict into [(enemy_name, qty, spec_or_none)]."""
    if rng is None:
        rng = random.random
    specs: list[tuple[str, int, str | None]] = []
    for eid, qty in counts.items():
        if qty <= 0:
            continue
        e = BY_ID[eid]
        if e["name"] == "Rebel SpecForce Operative":
            for _ in range(qty):
                role = SPECFORCE_ROLES[int(rng() * len(SPECFORCE_ROLES))]
                specs.append((e["name"], 1, role))
        else:
            specs.append((e["name"], qty, None))
    return specs


def format_roster_summary(counts: dict[str, int]) -> str:
    parts = []
    for eid, qty in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])):
        name = BY_ID[eid]["name"] if eid in BY_ID else eid
        parts.append(f"{qty}× {name}")
    return ", ".join(parts)
