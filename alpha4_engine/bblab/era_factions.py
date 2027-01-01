"""Canonical combat handlers for v0.3.86–v0.3.89 Old Republic (13) and Sith Empire (11) enemies.

Covers both faction traits (Sith Empire death-momentum, Old Republic Fire Discipline),
directional barriers, breaching charges (surviving caster death), Summary Execution,
Ambition, Feed on Suffering, Bloodlust, Unstoppable Advance, Suppressive Fire,
Electro-Net, Gravitic Mine, Target Designation, Firing Position / Stabilizers / Deployed
Weapon, Battle Meditation / Dark Battle Meditation, Force barriers/storms/crush/choke,
and Saber Deflection / Protective Interception reactions.
"""
from __future__ import annotations

from .board import Terrain, distance
from .faction_abilities import in_front_arc
from .geometry import circle_intersects, directional_intersects
from .model import Damage, IllegalAction, Weapon

HIGHER_SITH = frozenset({
    "Sith Marauder",
    "Sith Juggernaut",
    "Sith Inquisitor",
    "Sith Warcaster",
    "Sith Lord",
})


# ---------------------------------------------------------------------------
# Passive / state queries
# ---------------------------------------------------------------------------
def is_unstoppable(actor) -> bool:
    return actor.name == "Sith Juggernaut"


def is_braced(actor) -> bool:
    """Braced Position (Adv vs forced movement while stationary)."""
    return actor.name in ("Republic Repeater Team", "Republic Sonic Gunner") and actor.moved == 0


def is_heavy_mount_immune(actor) -> bool:
    """Heavy Mount: Fragmentation Team is immune to forced movement while deployed."""
    return actor.name == "Republic Fragmentation Team" and bool(actor.uses.get("rep_deployed"))


def is_firing_locked(actor) -> bool:
    """Deployed Weapon, deployed Stabilizers, or activated Fire Discipline lock movement."""
    return bool(
        actor.uses.get("fire_discipline")
        or (actor.name == "Republic Fragmentation Team" and actor.uses.get("rep_deployed"))
        or (actor.name == "Republic Siege Walker" and actor.uses.get("rep_stabilizers"))
    )


def is_weapon_allowed(actor, weapon) -> bool:
    """Enforce Deployed Weapon / Firing Position rules for Fragmentation Cannon."""
    if actor.name == "Republic Fragmentation Team" and weapon.name == "Fragmentation Cannon":
        return bool(actor.uses.get("rep_deployed")) and actor.moved == 0
    return True


def _orient_toward(actor, target_pos) -> None:
    dx = target_pos[0] - actor.pos[0]
    dy = target_pos[1] - actor.pos[1]
    if dx == 0 and dy == 0:
        return
    if abs(dx) >= abs(dy):
        actor.faced = (1, 0) if dx > 0 else (-1, 0)
    else:
        actor.faced = (0, 1) if dy > 0 else (0, -1)


def cleanup_concentration(e, a) -> None:
    """Clear era-faction Concentration effects when concentration ends or breaks."""
    name = a.concentrating
    if name == "Sith Force Storm":
        a.uses.pop("sith_force_storm", None)
    elif name == "Sith Force Choke":
        for b in e.actors.values():
            if b.uses.get("sith_choked_by", (None,))[0] == a.id:
                b.uses.pop("sith_choked_by", None)
                b.effects.pop("Restrained", None)
    elif name == "Force Anchor":
        for b in e.actors.values():
            if b.uses.get("force_anchor_by", (None,))[0] == a.id:
                b.uses.pop("force_anchor_by", None)
                b.effects.pop("Force Anchored", None)


def init_actor(actor) -> None:
    """Initialize encounter-scoped resources for newly spawned Old Republic / Sith Empire units."""
    if actor.name == "Sith Warcaster":
        actor.resources.setdefault("FP", 8)
        actor.resource_max.setdefault("FP", 8)


# ---------------------------------------------------------------------------
# Turn start / end / round hooks
# ---------------------------------------------------------------------------
def begin_turn(e, a) -> None:
    # Detonate pending Sith Trooper Breaching Charges belonging to this actor
    resolve_breaching_charges(e, a.id)

    # Resolve Sith Warcaster Force Storm if Concentration was maintained until next turn
    if a.active and a.uses.get("sith_force_storm"):
        point, due_turn = a.uses["sith_force_storm"]
        if a.turn >= due_turn:
            a.uses.pop("sith_force_storm", None)
            if a.concentrating == "Sith Force Storm":
                e.cancel_charge(a, "release", log=False)
                dmg = Damage(6, 10).roll(e.dice)
                for b in list(e.actors.values()):
                    if b.active and circle_intersects(point, b.pos, 15, b.size):
                        ok = e.save(b, "dex", 16, e.board.cover(point, b.pos))
                        e.hurt(b, dmg // 2 if ok else dmg, a, kind="force")
                e.emit("ability", a, name="Force Storm Detonate", point=point)

    # Reorient Sith Interdictor's directional barrier toward nearest visible enemy at turn start
    if a.active and a.name == "Sith Interdictor" and a.uses.get("interdictor_barrier", 0) > 0:
        enemies = e.enemies(a)
        if enemies:
            _orient_toward(a, min(enemies, key=lambda b: distance(a.pos, b.pos)).pos)

    # Clear Fire Discipline from previous turn
    a.uses.pop("fire_discipline", None)

    # Apply stacked Sith Empire death-momentum bonus (+10ft per allied death within 30ft)
    bonus_move = a.uses.pop("sith_death_move", 0)
    if bonus_move and a.active:
        a.move_left += bonus_move
        e.emit("ability", a, name="Sith Empire Momentum", bonus_move=bonus_move)

    # Apply Pinning Fire / Concussive Rounds movement penalty from previous round
    pin_pen = a.uses.pop("pinning_penalty", 0)
    if pin_pen and a.active and not is_unstoppable(a):
        a.move_left = max(0, a.move_left - pin_pen)
    a.uses.pop("concussed_no_dash", None)
    if a.uses.pop("concussed_no_dash_next", 0):
        a.uses["concussed_no_dash"] = 1

    # Clear Old Republic Suppressive Fire / Target Designation owned by this actor
    a.uses.pop("suppress_zone", None)
    a.uses.pop("suppress_reactions", None)
    if a.name == "Republic Fire Controller":
        for b in e.actors.values():
            b.effects.pop(f"DesignatedSave:{a.id}", None)

    # Clear expired Summary Execution turns
    if a.uses.get("summary_exec_turns", 0) > 0:
        a.uses["summary_exec_turns"] -= 1
        a.attacks_bonus_turn = 1
        if a.uses["summary_exec_turns"] == 0:
            a.uses.pop("summary_exec_turns", None)
    else:
        a.uses.pop("summary_exec_active", None)

    # Clear Force Anchor / Choke recurring damage
    if a.active and a.uses.get("sith_choked_by"):
        src_id, dc = a.uses["sith_choked_by"]
        src = e.actors.get(src_id)
        if not src or not src.active or src.concentrating != "Sith Force Choke":
            a.uses.pop("sith_choked_by", None)
            a.effects.pop("Restrained", None)
        else:
            if e.save(a, "con", dc):
                a.uses.pop("sith_choked_by", None)
                a.effects.pop("Restrained", None)
                src.concentrating = None
            else:
                e.hurt(a, Damage(3, 8).roll(e.dice), src, kind="force")

    # Reset per-round reaction counters
    if a.uses.get("sith_round_reset") != e.round:
        a.uses["sith_round_reset"] = e.round
        a.uses.pop("storm_breach_used", None)
        a.uses.pop("bloodlust_used", None)
        a.uses.pop("exploit_used", None)
        a.uses.pop("warcaster_feed_used", None)


def end_turn(e, a) -> None:
    a.uses.pop("fire_discipline", None)
    # Force Anchor repeating save at end of target's turn
    if a.active and a.uses.get("force_anchor_by"):
        src_id, dc = a.uses["force_anchor_by"]
        src = e.actors.get(src_id)
        if not src or not src.active or src.concentrating != "Force Anchor" or e.save(a, "str", dc):
            a.uses.pop("force_anchor_by", None)
            a.effects.pop("Force Anchored", None)


def resolve_breaching_charges(e, owner_id: str | None = None, round_num: int | None = None) -> None:
    remaining = []
    for entry in getattr(e, "sith_charges", []):
        uid, trigger_round, point, target_terrain = entry
        due = (owner_id is not None and uid == owner_id and e.round >= trigger_round) or (
            owner_id is None and round_num is not None and round_num >= trigger_round
        )
        if due:
            src = e.actors.get(uid)
            if target_terrain and target_terrain.state < 2:
                e.damage_terrain(src or uid, target_terrain, Damage(8, 6).roll(e.dice))
                on_terrain_destroyed(e, src, target_terrain)
            dmg = Damage(2, 6).roll(e.dice)
            for b in list(e.actors.values()):
                if b.active and circle_intersects(point, b.pos, 5, b.size):
                    ok = e.save(b, "dex", 12, e.board.cover(point, b.pos))
                    e.hurt(b, dmg // 2 if ok else dmg, src, kind="area")
            e.emit("ability", src or uid, name="Breaching Charge Detonate", point=point)
        else:
            remaining.append(entry)
    e.sith_charges = remaining


# ---------------------------------------------------------------------------
# Event hooks: death, terrain destruction, movement, attacks, damage
# ---------------------------------------------------------------------------
def on_ally_death(e, dead_actor) -> None:
    # Collapse Sith Interdictor barrier immediately
    if dead_actor.name == "Sith Interdictor":
        dead_actor.uses["interdictor_barrier"] = 0
    # Detonate any pending Breaching Charge if owner dies? (Wait until scheduled round!)
    for x in list(e.actors.values()):
        if not x.active or x.id == dead_actor.id or x.team != dead_actor.team:
            continue
        if distance(x.pos, dead_actor.pos) > 30:
            continue
        if "Sith Empire" in x.traits:
            x.uses["sith_death_move"] = x.uses.get("sith_death_move", 0) + 10
            e.emit("ability", x, name="Sith Empire", trigger=dead_actor.id)
        if x.name == "Sith Apprentice" and dead_actor.name in HIGHER_SITH:
            x.uses["ambition_bonus"] = 1
            e.emit("ability", x, name="Ambition", trigger=dead_actor.id)
        if x.name == "Sith Warcaster" and x.uses.get("warcaster_feed_round") != e.round:
            x.uses["warcaster_feed_round"] = e.round
            x.resources["FP"] = min(8, x.resources.get("FP", 0) + 2)
            e.emit("ability", x, name="Feed on Suffering", trigger=dead_actor.id)


def on_terrain_destroyed(e, destroyer, terrain) -> None:
    if terrain.state != 2 or not destroyer or not hasattr(destroyer, "team"):
        return
    for x in list(e.actors.values()):
        if (
            not x.active
            or x.name != "Sith Shock Trooper"
            or x.team != destroyer.team
            or x.uses.get("storm_breach_round") == e.round
            or not e.can_react(x)
        ):
            continue
        if distance(x.pos, destroyer.pos) <= 30:
            e.react(x)
            x.uses["storm_breach_round"] = e.round
            x.safe_move = max(x.safe_move, 15)
            target_cell = next(iter(terrain.cells), None)
            if target_cell:
                dest_pt = (target_cell[0], target_cell[1], terrain.base_z)
                nbrs = [q for q, _ in e.board.neighbors(x.pos) if not any(o.active and o.id != x.id and o.pos == q for o in e.actors.values())]
                if nbrs:
                    nxt = min(nbrs, key=lambda q: (distance(q, dest_pt), q))
                    if distance(nxt, dest_pt) < distance(x.pos, dest_pt):
                        x.pos = nxt
            e.emit("ability", x, name="Storm the Breach")


def on_weapon_hit(e, a, b, w) -> None:
    if not b.active:
        return
    if a.name == "Republic Suppressor" and w.name == "Blaster Cannon":
        b.uses["pinning_penalty"] = max(b.uses.get("pinning_penalty", 0), 10)
    if a.name == "Republic Siege Walker" and w.name == "Stomp":
        if not e.save(b, "str", 16):
            e.effect(b, "Prone", b, 100000, "start", a)


def on_kill(e, a, b) -> None:
    if a.name == "Sith Marauder" and a.active and a.uses.get("bloodlust_round") != e.round:
        a.uses["bloodlust_round"] = e.round
        a.move_left += 15
        w = next((wp for wp in a.weapons if "Lightsaber" in wp.name), a.melee)
        if w:
            for foe in list(e.enemies(a)):
                if foe.active and distance(a.pos, foe.pos) <= 5 and e.positions(a, foe, w, True):
                    try:
                        e.attack(a, foe, w, mode="free", consume=False)
                        e.emit("ability", a, name="Bloodlust", target=foe.id)
                    except IllegalAction:
                        pass
                    break


def attack_modifiers(e, a, b, w):
    bonus = 0
    if a.uses.get("fire_discipline"):
        bonus += 1
    if a.uses.get("ambition_bonus"):
        bonus += 2
    if a.uses.get("summary_exec_active"):
        bonus += 2
    if any(
        x.active and x.name == "Jedi Consular" and x.team == a.team and x.concentrating == "Battle Meditation" and distance(x.pos, a.pos) <= 30
        for x in e.actors.values()
    ):
        bonus += 2
    return bonus, False, False


def target_ac_bonus(e, target) -> int:
    if any(
        x.active and x.name == "Jedi Consular" and x.team == target.team and x.concentrating == "Battle Meditation" and distance(x.pos, target.pos) <= 30
        for x in e.actors.values()
    ):
        return 2
    return 0


def extra_damage(e, a, b, w) -> int:
    dmg = 0
    if a.uses.get("ambition_bonus"):
        dmg += 2
    if any(
        x.active
        and x.name == "Sith Lord"
        and x.id != a.id
        and x.team == a.team
        and x.concentrating == "Dark Battle Meditation"
        and "Sith Empire" in a.traits
        and distance(x.pos, a.pos) <= 30
        for x in e.actors.values()
    ):
        dmg += 2
    if (
        a.name == "Sith Inquisitor"
        and a.uses.get("exploit_round") != e.round
        and (b.has("Frightened") or b.has("Restrained"))
    ):
        a.uses["exploit_round"] = e.round
        dmg += Damage(1, 6).roll(e.dice)
    return dmg


def target_save_penalty(e, target) -> int:
    return 2 if any(k.startswith("DesignatedSave:") for k in target.effects) else 0


def opportunity_attack_scale(target) -> float:
    return 0.5 if target.name == "Sith Shock Trooper" else 1.0


def directional_barrier_absorb(e, attacker, target, w, damage: int) -> int:
    """Sith Interdictor Directional Shield Projector (30 HP moving barrier, forward arc only)."""
    if damage <= 0 or not w.ranged or attacker.team == target.team:
        return damage
    for x in list(e.actors.values()):
        hp = x.uses.get("interdictor_barrier", 0)
        if not x.active or x.name != "Sith Interdictor" or x.team != target.team or hp <= 0:
            continue
        # Only intercept projectiles coming from the front of the shield toward the Interdictor/allies behind it.
        if not in_front_arc(x.pos, x.faced, attacker.pos):
            continue
        if target.id != x.id and in_front_arc(x.pos, x.faced, target.pos):
            continue
        if distance(x.pos, target.pos) <= 10 and distance(attacker.pos, x.pos) <= distance(attacker.pos, target.pos):
            absorbed = min(hp, damage)
            x.uses["interdictor_barrier"] = hp - absorbed
            e.emit("ability", x, name="Directional Shield Projector", absorbed=absorbed, remaining=x.uses["interdictor_barrier"])
            # Excess damage from destroying the barrier does NOT carry through.
            return 0
    return damage


def saber_deflection(e, attacker, defender, w, attack_total: int) -> bool:
    """Saber Deflection / Protective Deflection reaction against Blaster attacks."""
    if not w.ranged or "blaster" not in w.name.lower():
        return False
    candidates = []
    if defender.name in ("Sith Lord", "Jedi Battle Master", "Jedi Padawan") and e.can_react(defender):
        candidates.append((defender, 9 if defender.name == "Sith Lord" else 8 if defender.name == "Jedi Battle Master" else 5))
    for ally in e.allies(defender):
        if ally.active and ally.name == "Jedi Padawan" and distance(ally.pos, defender.pos) <= 5 and e.can_react(ally):
            candidates.append((ally, 5))
    for actor, mod in candidates:
        e.react(actor)
        total = e.dice.d20() + mod
        if total >= attack_total:
            e.emit("deflect", actor, target=defender.id, total=total, against=attack_total)
            return True
    return False


def battle_master_intercept(e, attacker, target, w):
    """Jedi Battle Master Protective Interception (15ft move + redirect Blaster attack)."""
    if not w.ranged or "blaster" not in w.name.lower():
        return target
    for x in list(e.actors.values()):
        if not x.active or x.name != "Jedi Battle Master" or x.team != target.team or x.id == target.id or not e.can_react(x):
            continue
        if distance(x.pos, target.pos) <= 15 and e.positions(attacker, x, w, True):
            e.react(x)
            nbrs = [q for q, _ in e.board.neighbors(target.pos) if not any(o.active and o.id != x.id and o.pos == q for o in e.actors.values())]
            if nbrs:
                x.pos = min(nbrs, key=lambda q: (distance(x.pos, q), q))
            e.emit("ability", x, name="Protective Interception", target=target.id)
            return x
    return target


def suppressive_fire_trigger(e, mover, old_pos, new_pos) -> None:
    """Old Republic Suppressive Fire (Trooper 10ft / Suppressor 15ft with 2 specialized reactions)."""
    for x in list(e.actors.values()):
        if not x.active or x.team == mover.team:
            continue
        pt = x.uses.get("suppress_zone")
        if pt is None:
            continue
        rad = 15 if x.name == "Republic Suppressor" else 10
        if distance(old_pos, pt) <= rad and distance(new_pos, pt) > rad:
            w = next((wp for wp in x.weapons if wp.ranged and e.weapon_legal(x, wp)), None)
            if not w or not e.positions(x, mover, w, True):
                continue
            if e.can_react(x):
                # mode="reaction" spends x.reaction atomically inside e.attack()
                try:
                    e.attack(x, mover, w, mode="reaction")
                    e.emit("ability", x, name="Suppressive Fire", target=mover.id)
                except IllegalAction:
                    pass
            elif x.name == "Republic Suppressor" and x.uses.get("suppress_reactions", 0) > 0:
                x.uses["suppress_reactions"] -= 1
                try:
                    e.attack(x, mover, w, mode="free")
                    e.emit("ability", x, name="Suppressive Fire", target=mover.id)
                except IllegalAction:
                    pass


def gravitic_mine_trigger(e, mover) -> None:
    mines = getattr(e, "gravitic_mines", [])
    if not mines:
        return
    remaining = []
    for owner_id, pt in mines:
        owner = e.actors.get(owner_id)
        if owner and owner.team != mover.team and mover.active and distance(mover.pos, pt) <= 5:
            if not e.save(mover, "str", 14):
                mover.move_left = 0
                e.emit("ability", owner, name="Gravitic Mine Trigger", target=mover.id)
        else:
            remaining.append((owner_id, pt))
    e.gravitic_mines = remaining


# ---------------------------------------------------------------------------
# Active ability commands
# ---------------------------------------------------------------------------
def activate_fire_discipline(e, a) -> None:
    if "Old Republic" not in a.traits or a.moved > 0 or a.uses.get("fire_discipline"):
        raise IllegalAction("Fire Discipline unavailable")
    a.uses["fire_discipline"] = 1
    a.move_left = 0
    e.emit("ability", a, name="Fire Discipline")


def sith_trooper_breaching_charge(e, a, terrain) -> None:
    if a.name != "Sith Trooper" or a.uses.get("sith_breach"):
        raise IllegalAction("Breaching Charge unavailable")
    cell = next((c for c in terrain.cells if distance(a.pos, (c[0], c[1], terrain.base_z)) <= 5), None)
    if cell is None or terrain.state >= 2:
        raise IllegalAction("no adjacent destructible obstacle")
    e.spend(a, "action")
    a.uses["sith_breach"] = 1
    pt = (cell[0], cell[1], terrain.base_z)
    if not hasattr(e, "sith_charges"):
        e.sith_charges = []
    e.sith_charges.append((a.id, e.round + 1, pt, terrain))
    e.emit("ability", a, name="Breaching Charge", point=pt)


def sith_interdictor_barrier(e, a, target_pos=None) -> None:
    if a.name != "Sith Interdictor" or a.uses.get("barrier_deployed"):
        raise IllegalAction("Directional Shield Projector unavailable")
    e.spend(a, "action")
    a.uses["barrier_deployed"] = 1
    a.uses["interdictor_barrier"] = 30
    if target_pos is not None:
        _orient_toward(a, target_pos)
    else:
        enemies = e.enemies(a)
        if enemies:
            _orient_toward(a, min(enemies, key=lambda b: distance(a.pos, b.pos)).pos)
    e.emit("ability", a, name="Directional Shield Projector")


def sith_commissar_execute(e, a, victim) -> None:
    if a.name != "Sith Commissar" or a.uses.get("summary_exec_used"):
        raise IllegalAction("Summary Execution unavailable")
    if victim.name != "Sith Trooper" or not victim.active or victim.team != a.team or distance(a.pos, victim.pos) > 5:
        raise IllegalAction("requires living allied Sith Trooper within 5ft")
    e.spend(a, "action")
    a.uses["summary_exec_used"] = 1
    e.hurt(victim, victim.hp + victim.shields + victim.temp_hp, a, kind="direct")
    for ally in list(e.actors.values()):
        if ally.active and ally.team == a.team and "Sith Empire" in ally.traits and distance(a.pos, ally.pos) <= 30:
            ally.uses["summary_exec_active"] = 1
            ally.uses["summary_exec_turns"] = 2
    e.emit("ability", a, name="Summary Execution", target=victim.id)


def sith_force_leap(e, a) -> None:
    if a.name not in ("Sith Acolyte", "Sith Apprentice", "Jedi Padawan", "Jedi Battle Master"):
        raise IllegalAction("Force Leap unavailable")
    e.spend(a, "bonus")
    a.move_left += 20
    a.safe_move = max(a.safe_move, 20)
    e.emit("ability", a, name="Force Leap")


def sith_force_pull(e, a, target) -> None:
    if a.name not in ("Sith Acolyte", "Jedi Padawan") or a.uses.get("force_pull", 2) <= 0:
        raise IllegalAction("Force Pull unavailable")
    if not target.active or target.team == a.team or distance(a.pos, target.pos) > 30:
        raise IllegalAction("invalid Force Pull target")
    e.spend(a, "action")
    a.uses["force_pull"] = a.uses.get("force_pull", 2) - 1
    if not e.save(target, "str", 13):
        for _ in range(3):
            nbrs = [q for q, _ in e.board.neighbors(target.pos) if distance(q, a.pos) < distance(target.pos, a.pos) and not any(x.active and x.pos == q for x in e.actors.values())]
            if not nbrs:
                break
            e.move(target, [min(nbrs, key=lambda q: (distance(q, a.pos), q))], forced=True)
    e.emit("ability", a, name="Force Pull", target=target.id)


def sith_force_lightning(e, a, target) -> None:
    if a.name not in ("Sith Apprentice", "Sith Inquisitor"):
        raise IllegalAction("Force Lightning unavailable")
    max_uses = 3 if a.name == "Sith Inquisitor" else 2
    if a.uses.get("sith_lightning", max_uses) <= 0 or not target.active or distance(a.pos, target.pos) > 60 or not e.visible(a, target.pos):
        raise IllegalAction("Force Lightning unavailable")
    e.spend(a, "action")
    a.uses["sith_lightning"] = a.uses.get("sith_lightning", max_uses) - 1
    atk_bonus = 7 if a.name == "Sith Inquisitor" else 5
    dc = 15 if a.name == "Sith Inquisitor" else 13
    n = e.dice.d20()
    hit = n == 20 or (n != 1 and n + atk_bonus >= e.target_ac(a, target, e.board.cover(a.pos, target.pos)))
    if hit:
        e.hurt(target, Damage(3, 10).roll(e.dice, n == 20), a, kind="force")
        if target.active and not e.save(target, "dex", dc):
            e.effect(target, "No Reactions", target, 1, "start", a)
    e.emit("ability", a, name="Force Lightning", target=target.id, hit=hit)


def sith_force_scream(e, a, point) -> None:
    if a.name != "Sith Marauder" or a.uses.get("sith_scream", 2) <= 0:
        raise IllegalAction("Force Scream unavailable")
    e.spend(a, "action")
    a.uses["sith_scream"] = a.uses.get("sith_scream", 2) - 1
    dmg = Damage(3, 8).roll(e.dice)
    for b in list(e.actors.values()):
        if b.active and b.id != a.id and b.team != a.team and directional_intersects(a.pos, point, b.pos, 15, "cone", b.size) and e.board.visible(a.pos, b.pos):
            e.hurt(b, dmg, a, kind="force")
            if b.active and not e.save(b, "con", 14):
                e.effect(b, "Frightened", b, 1, "end", a)
    e.emit("ability", a, name="Force Scream", point=point)


def sith_force_repulse(e, a) -> None:
    if a.name != "Sith Juggernaut" or a.uses.get("sith_repulse", 2) <= 0:
        raise IllegalAction("Force Repulse unavailable")
    e.spend(a, "action")
    a.uses["sith_repulse"] = a.uses.get("sith_repulse", 2) - 1
    dmg = Damage(3, 6).roll(e.dice)
    for b in list(e.enemies(a)):
        if distance(a.pos, b.pos) <= 10:
            ok = e.save(b, "str", 15)
            e.hurt(b, dmg // 2 if ok else dmg, a, kind="force")
            if not ok and b.active:
                e.push(b, a.pos, 15)
                if b.active:
                    e.effect(b, "Prone", b, 100000, "start", a)
    e.emit("ability", a, name="Force Repulse")


def sith_terror(e, a) -> None:
    if a.name != "Sith Inquisitor" or a.uses.get("sith_terror", 2) <= 0:
        raise IllegalAction("Terror unavailable")
    e.spend(a, "bonus")
    a.uses["sith_terror"] = a.uses.get("sith_terror", 2) - 1
    for b in list(e.enemies(a)):
        if distance(a.pos, b.pos) <= 10 and not e.save(b, "wis", 15):
            e.effect(b, "Frightened", b, 1, "end", a)
    e.emit("ability", a, name="Terror")


def sith_force_choke(e, a, target) -> None:
    if a.name != "Sith Inquisitor" or a.uses.get("sith_choke", 2) <= 0 or not target.active or distance(a.pos, target.pos) > 30:
        raise IllegalAction("Force Choke unavailable")
    e.spend(a, "action")
    a.uses["sith_choke"] = a.uses.get("sith_choke", 2) - 1
    if not e.save(target, "con", 15):
        e.concentration(a, "Sith Force Choke")
        e.effect(target, "Restrained", a, 10, "start", a)
        target.uses["sith_choked_by"] = (a.id, 15)
    e.emit("ability", a, name="Force Choke", target=target.id)


def sith_choke_bonus(e, a) -> None:
    if a.name != "Sith Inquisitor" or a.concentrating != "Sith Force Choke":
        raise IllegalAction("not choking")
    target = next((b for b in e.actors.values() if b.active and b.uses.get("sith_choked_by", (None,))[0] == a.id), None)
    if not target:
        raise IllegalAction("choke target missing")
    e.spend(a, "bonus")
    e.hurt(target, Damage(1, 8).roll(e.dice), a, kind="force")
    e.emit("ability", a, name="Force Choke Squeeze", target=target.id)


def sith_lord_sacrifice(e, a, ally) -> None:
    if a.name != "Sith Lord" or a.uses.get("lord_sacrifice"):
        raise IllegalAction("Sacrifice unavailable")
    if not ally.active or ally.id == a.id or ally.team != a.team or "Sith Empire" not in ally.traits or distance(a.pos, ally.pos) > 30:
        raise IllegalAction("invalid Sacrifice target")
    e.spend(a, "action")
    a.uses["lord_sacrifice"] = 1
    drain = min(20, ally.hp)
    ally.hp = max(0, ally.hp - drain)
    if ally.hp == 0:
        ally.dead = True
        on_ally_death(e, ally)
    e.heal(a, drain, a)
    e.emit("ability", a, name="Sacrifice", target=ally.id, drained=drain)


def sith_lord_command_advance(e, a, allies) -> None:
    if a.name != "Sith Lord" or a.uses.get("cmd_advance", 2) <= 0 or a.uses.get("cmd_advance_round") == e.round:
        raise IllegalAction("Command the Advance unavailable")
    valid = [x for x in allies if x.active and x.id != a.id and x.team == a.team and "Sith Empire" in x.traits and distance(a.pos, x.pos) <= 30][:3]
    if not valid:
        raise IllegalAction("no eligible allies")
    e.spend(a, "bonus")
    a.uses["cmd_advance"] = a.uses.get("cmd_advance", 2) - 1
    a.uses["cmd_advance_round"] = e.round
    enemies = e.enemies(a)
    for x in valid:
        if not enemies:
            break
        tgt = min(enemies, key=lambda b: distance(x.pos, b.pos))
        steps = max(1, (x.speed // 2) // 5)
        for _ in range(steps):
            nbrs = [q for q, _ in e.board.neighbors(x.pos) if not any(o.active and o.id != x.id and o.pos == q for o in e.actors.values())]
            if not nbrs:
                break
            nxt = min(nbrs, key=lambda q: (distance(q, tgt.pos), q))
            if distance(nxt, tgt.pos) >= distance(x.pos, tgt.pos):
                break
            x.pos = nxt
    e.emit("ability", a, name="Command the Advance", count=len(valid))


def sith_dark_battle_meditation(e, a) -> None:
    if a.name != "Sith Lord" or a.uses.get("dark_bm"):
        raise IllegalAction("Dark Battle Meditation unavailable")
    e.spend(a, "action")
    a.uses["dark_bm"] = 1
    e.concentration(a, "Dark Battle Meditation")
    e.effect(a, "Concentration duration", a, 10, "start", a)
    e.emit("ability", a, name="Dark Battle Meditation")


def sith_force_storm_cast(e, a, point) -> None:
    """Start concentrating on Force Storm; detonates at start of Warcaster's next turn."""
    if a.name != "Sith Warcaster" or a.resources.get("FP", 0) < 4 or distance(a.pos, point) > 60 or not e.visible(a, point):
        raise IllegalAction("Force Storm unavailable")
    e.spend(a, "action")
    a.resources["FP"] -= 4
    e.concentration(a, "Sith Force Storm")
    a.uses["sith_force_storm"] = (point, a.turn + 1)
    e.emit("charge_started", a, name="Force Storm", point=point)
    e.emit("ability", a, name="Force Storm", point=point)


def rep_suppressive_fire(e, a, point) -> None:
    if a.name not in ("Republic Trooper", "Republic Suppressor") or distance(a.pos, point) > 150 or not e.visible(a, point):
        raise IllegalAction("Suppressive Fire unavailable")
    e.spend(a, "action")
    a.uses["suppress_zone"] = point
    if a.name == "Republic Suppressor":
        a.uses["suppress_reactions"] = 1  # +1 extra specialized reaction
    e.emit("ability", a, name="Suppressive Fire", point=point)


def rep_electro_net(e, a, target) -> bool:
    if a.name != "Republic Trapper" or distance(a.pos, target.pos) > 60 or not e.visible(a, target.pos):
        raise IllegalAction("Electro-Net unavailable")
    e.spend(a, "action")
    prev_id = a.uses.get("rep_net_target")
    if prev_id and prev_id in e.actors:
        e.actors[prev_id].effects.pop("Restrained", None)
    n = e.dice.d20()
    hit = n == 20 or (n != 1 and n + 5 >= e.target_ac(a, target, e.board.cover(a.pos, target.pos)))
    if hit:
        a.uses["rep_net_target"] = target.id
        e.effect(target, "Restrained", target, 2, "end", a)
    e.emit("ability", a, name="Electro-Net Launcher", target=target.id, hit=hit)
    return hit


def rep_concussive_rounds(e, a, point) -> None:
    if a.name not in ("Republic Concussion Trooper", "Republic Siege Walker"):
        raise IllegalAction("Concussive Rounds unavailable")
    rng = 90 if a.name == "Republic Siege Walker" else 60
    rad = 15 if a.name == "Republic Siege Walker" else 10
    dc = 15 if a.name == "Republic Siege Walker" else 13
    dice_spec = Damage(3, 6) if a.name == "Republic Siege Walker" else Damage(2, 6)
    if distance(a.pos, point) > rng or not e.visible(a, point):
        raise IllegalAction("out of range")
    e.spend(a, "action")
    dc += 1 if a.uses.get("fire_discipline") else 0
    dmg = dice_spec.roll(e.dice)
    for b in list(e.actors.values()):
        if b.active and circle_intersects(point, b.pos, rad, b.size):
            ok = e.save(b, "con", dc - target_save_penalty(e, b))
            e.hurt(b, dmg // 2 if ok else dmg, a, kind="area")
            if not ok and b.active:
                b.uses["pinning_penalty"] = max(b.uses.get("pinning_penalty", 0), 15)
                b.uses["concussed_no_dash_next"] = 1
    e.emit("ability", a, name="Concussive Rounds", point=point)


def rep_deploy_barricade(e, a, point, bonus: bool = False) -> None:
    if a.name != "Republic Combat Engineer" or distance(a.pos, point) > 5 or not e.board.passable(point):
        raise IllegalAction("Deploy Barricade unavailable")
    if bonus and a.uses.get("rapid_deploy"):
        raise IllegalAction("Rapid Deployment spent")
    e.spend(a, "bonus" if bonus else "action")
    if bonus:
        a.uses["rapid_deploy"] = 1
    existing = [t for t in e.board.terrain if t.id.startswith(f"repbar:{a.id}:")]
    if len(existing) >= 2:
        e.board.terrain.remove(existing[0])
    e.board.terrain.append(Terrain(f"repbar:{a.id}:{a.turn}", frozenset({(point[0], point[1])}), 20, 4, False, True))
    e.emit("ability", a, name="Deploy Barricade", point=point)


def rep_gravitic_mine(e, a, point, bonus: bool = False) -> None:
    if a.name != "Republic Combat Engineer" or distance(a.pos, point) > 5 or not e.board.passable(point):
        raise IllegalAction("Gravitic Mine unavailable")
    if bonus and a.uses.get("rapid_deploy"):
        raise IllegalAction("Rapid Deployment spent")
    e.spend(a, "bonus" if bonus else "action")
    if bonus:
        a.uses["rapid_deploy"] = 1
    if not hasattr(e, "gravitic_mines"):
        e.gravitic_mines = []
    mine_list = [m for m in e.gravitic_mines if m[0] == a.id]
    if len(mine_list) >= 2:
        e.gravitic_mines.remove(mine_list[0])
    e.gravitic_mines.append((a.id, point))
    e.emit("ability", a, name="Gravitic Mine", point=point)


def rep_target_designation(e, a, target) -> None:
    if a.name != "Republic Fire Controller" or distance(a.pos, target.pos) > 120 or not e.visible(a, target.pos):
        raise IllegalAction("Target Designation unavailable")
    e.spend(a, "action")
    e.effect(target, f"DesignatedSave:{a.id}", a, 1, "start", a)
    e.emit("ability", a, name="Target Designation", target=target.id)


def rep_coordinate_suppression(e, a) -> None:
    if a.name != "Republic Fire Controller" or a.uses.get("coord_supp"):
        raise IllegalAction("Coordinate Suppression unavailable")
    spent = [x for x in e.allies(a) if x.active and "Old Republic" in x.traits and not x.reaction and distance(a.pos, x.pos) <= 60][:2]
    if not spent:
        raise IllegalAction("no allies with spent Reaction")
    e.spend(a, "bonus")
    a.uses["coord_supp"] = 1
    for x in spent:
        x.reaction = True
    e.emit("ability", a, name="Coordinate Suppression", count=len(spent))


def rep_toggle_deployed(e, a) -> None:
    """Deploy or pack up the Fragmentation Cannon (Action)."""
    if a.name != "Republic Fragmentation Team":
        raise IllegalAction("not Republic Fragmentation Team")
    e.spend(a, "action")
    deployed = not bool(a.uses.get("rep_deployed"))
    a.uses["rep_deployed"] = int(deployed)
    if deployed:
        a.move_left = 0
        enemies = e.enemies(a)
        if enemies:
            _orient_toward(a, min(enemies, key=lambda b: distance(a.pos, b.pos)).pos)
    e.emit("ability", a, name="Deploy Fragmentation Cannon" if deployed else "Pack Fragmentation Cannon")


def rep_cone_weapon(e, a, point, name: str, rng: int, dc: int, stat: str, dmg: Damage, prone: bool = False) -> None:
    if a.moved > 0:
        raise IllegalAction("Firing Position prohibits moving before firing")
    if a.name == "Republic Siege Walker" and not a.uses.get("rep_stabilizers"):
        raise IllegalAction("Stabilizers must be deployed")
    e.spend(a, "action")
    a.uses["fire_discipline"] = 1
    a.move_left = 0
    eff_dc = dc + 1
    rolled = dmg.roll(e.dice)
    for b in list(e.actors.values()):
        if b.active and b.id != a.id and directional_intersects(a.pos, point, b.pos, rng, "cone", b.size) and e.board.visible(a.pos, b.pos):
            ok = e.save(b, stat, eff_dc - target_save_penalty(e, b))
            e.hurt(b, rolled // 2 if ok else rolled, a, kind="area")
            if prone and not ok and b.active:
                e.effect(b, "Prone", b, 100000, "start", a)
    e.emit("ability", a, name=name, point=point)


def rep_mass_stasis(e, a, targets) -> None:
    if a.name != "Jedi Battle Master" or a.uses.get("mass_stasis", 2) <= 0:
        raise IllegalAction("Mass Stasis unavailable")
    valid = [b for b in targets if b.active and b.team != a.team and distance(a.pos, b.pos) <= 30][:3]
    if not valid:
        raise IllegalAction("no valid Mass Stasis targets")
    e.spend(a, "action")
    a.uses["mass_stasis"] = a.uses.get("mass_stasis", 2) - 1
    for b in valid:
        if not e.save(b, "str", 16):
            e.effect(b, "Frozen", b, 1, "end", a)
    e.emit("ability", a, name="Mass Stasis", count=len(valid))


def rep_telekinetic_sweep(e, a, point) -> None:
    if a.name != "Jedi Battle Master" or a.uses.get("tk_sweep", 2) <= 0:
        raise IllegalAction("Telekinetic Sweep unavailable")
    e.spend(a, "action")
    a.uses["tk_sweep"] = a.uses.get("tk_sweep", 2) - 1
    dmg = Damage(3, 6).roll(e.dice)
    for b in list(e.actors.values()):
        if b.active and b.id != a.id and directional_intersects(a.pos, point, b.pos, 20, "cone", b.size) and e.board.visible(a.pos, b.pos):
            ok = e.save(b, "str", 16)
            e.hurt(b, dmg // 2 if ok else dmg, a, kind="force")
            if not ok and b.active:
                e.push(b, a.pos, 15)
    e.emit("ability", a, name="Telekinetic Sweep", point=point)


def rep_battle_meditation(e, a) -> None:
    if a.name != "Jedi Consular" or a.uses.get("rep_bm"):
        raise IllegalAction("Battle Meditation unavailable")
    e.spend(a, "action")
    a.uses["rep_bm"] = 1
    e.concentration(a, "Battle Meditation")
    e.effect(a, "Concentration duration", a, 10, "start", a)
    e.emit("ability", a, name="Battle Meditation")


def rep_force_anchor(e, a, target) -> None:
    if a.name != "Jedi Consular" or not target.active or target.team == a.team or distance(a.pos, target.pos) > 60:
        raise IllegalAction("Force Anchor unavailable")
    e.spend(a, "action")
    if not e.save(target, "str", 15):
        e.concentration(a, "Force Anchor")
        e.effect(target, "Force Anchored", a, 10, "start", a)
        target.uses["force_anchor_by"] = (a.id, 15)
    e.emit("ability", a, name="Force Anchor", target=target.id)
