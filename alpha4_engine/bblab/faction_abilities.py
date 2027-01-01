"""Canonical combat handlers for v0.3.45–v0.3.47 Beasts, Criminals, and Security Forces.

Covers the high-impact faction traits, active specials, bonus actions, reactions,
delayed triggers, and passive modifiers across all 29 new faction enemies.
"""
from __future__ import annotations

from .board import Terrain, distance
from .geometry import circle_intersects, directional_intersects
from .model import Damage, IllegalAction, Weapon

# ---------------------------------------------------------------------------
# Geometry helpers
# ---------------------------------------------------------------------------
def in_front_arc(origin_pos, facing, target_pos) -> bool:
    """True if target_pos lies within origin_pos's forward 90-degree arc."""
    dx = target_pos[0] - origin_pos[0]
    dy = target_pos[1] - origin_pos[1]
    if dx == 0 and dy == 0:
        return True
    fx, fy = facing
    return dx * fx + dy * fy >= abs(dx * fy - dy * fx)


def is_turret_locked(actor) -> bool:
    return actor.name == "Automated Security Turret"


def turret_can_target(actor, target_pos) -> bool:
    if not is_turret_locked(actor):
        return True
    return in_front_arc(actor.pos, actor.faced, target_pos)


def skriton_pincer_blocked(attacker, weapon, target_pos) -> bool:
    return attacker.name == "Skriton" and weapon.name == "Pincer" and not in_front_arc(attacker.pos, attacker.faced, target_pos)


def skriton_immune(target, origin_pos) -> bool:
    """Skriton Armored Pincer: immune to directional damage from its forward 90° arc."""
    if target.name != "Skriton" or origin_pos is None:
        return False
    return in_front_arc(target.pos, target.faced, origin_pos)


# ---------------------------------------------------------------------------
# Grab / Pin state helpers (Mogu Grab, Veteran Jetpack Charge, Enforcer Droid Seize, Rancor Grab)
# ---------------------------------------------------------------------------
def release_grab(e, holder, reason="released") -> None:
    gid = holder.uses.pop("grab_target", None)
    holder.uses.pop("grab_kind", None)
    holder.uses.pop("grab_dmg", None)
    holder.uses.pop("grab_turn", None)
    if gid and gid in e.actors:
        victim = e.actors[gid]
        victim.effects.pop("Grabbed", None)
        victim.effects.pop("Pinned by Trident", None)
        e.emit("grab_released", holder, target=gid, reason=reason)


def on_holder_damaged(e, holder, amount: int) -> None:
    if amount <= 0 or "grab_target" not in holder.uses:
        return
    kind = holder.uses.get("grab_kind")
    limit = 30 if kind == "mogu" else 15 if kind == "veteran" else None
    if limit is None:
        return
    holder.uses["grab_dmg"] = holder.uses.get("grab_dmg", 0) + amount
    if holder.uses["grab_dmg"] >= limit:
        release_grab(e, holder, "damage threshold")


def follow_grab(e, holder) -> None:
    gid = holder.uses.get("grab_target")
    if not gid or gid not in e.actors:
        return
    victim = e.actors[gid]
    if not victim.active:
        release_grab(e, holder, "target down")
        return
    if distance(holder.pos, victim.pos) > 10:
        if holder.uses.get("grab_kind") == "enforcer_droid":
            release_grab(e, holder, "separated")
            return
        # Move victim adjacent to holder.
        occupied = {x.pos for x in e.actors.values() if not x.dead and x.id != victim.id}
        nbrs = [q for q, _ in e.board.neighbors(holder.pos) if q not in occupied]
        if nbrs:
            victim.pos = min(nbrs, key=lambda q: (distance(q, victim.pos), q))


# ---------------------------------------------------------------------------
# Turn start / end hooks
# ---------------------------------------------------------------------------
def begin_turn(e, a) -> None:
    # Burning (from Torch Incinerate) — 1d6 damage at start of turn
    if a.has("Burning") and a.active:
        src_id = a.effects["Burning"].source
        src = e.actors.get(src_id) if src_id else None
        dmg = Damage(1, 6).roll(e.dice)
        e.hurt(a, dmg, src, kind="fire")
        e.emit("burning_tick", a, damage=dmg)
        if not a.active:
            return

    # Electrotag activation at the start of the Tagger's next turn
    if a.name == "Tagger":
        for b in list(e.actors.values()):
            if b.active and b.uses.get("electrotag_by") == a.id:
                b.uses.pop("electrotag_by", None)
                b.effects.pop("Electrotagged", None)
                e.effect(b, "Stunned", b, 1, "end", a)
                e.emit("ability", a, name="Electrotag Trigger", target=b.id)

    # Clear Suppression / Ray Shield / Lockdown zones owned by this actor
    if a.name == "Suppressor":
        a.uses.pop("suppression_point", None)
    if a.name == "Security Technician":
        e.board.terrain = [t for t in e.board.terrain if t.id != f"ray:{a.id}"]
    if a.name == "Security Marshal":
        a.uses.pop("lockdown_point", None)

    # Release grab if Mogu/Veteran did not slam/shock on the turn following grab
    gid = a.uses.get("grab_target")
    if gid and gid in e.actors:
        if not e.actors[gid].active or distance(a.pos, e.actors[gid].pos) > 10:
            if a.uses.get("grab_kind") == "enforcer_droid":
                release_grab(e, a, "separated")

    # Clear Patrol Droid target designation on start of next turn
    if a.name == "Patrol Droid":
        for b in e.actors.values():
            b.effects.pop(f"Designated:{a.id}", None)

    # Check if actor starts turn inside Security Marshal's Lockdown zone
    a.uses.pop("locked_down", None)
    for m in e.actors.values():
        if m.active and m.team != a.team and m.name == "Security Marshal":
            pt = m.uses.get("lockdown_point")
            if pt is not None and distance(a.pos, pt) <= 15:
                a.uses["locked_down"] = 1
                break


def end_turn(e, a) -> None:
    # Mogu / Veteran: if they didn't consume the grab this turn, release at end of turn
    if a.uses.get("grab_kind") in ("mogu", "veteran") and a.uses.get("grab_turn", 0) < a.turn:
        release_grab(e, a, "expired")


def is_in_suppression_zone(e, a) -> bool:
    for x in e.actors.values():
        if x.active and x.team != a.team and x.name == "Suppressor":
            pt = x.uses.get("suppression_point")
            if pt is not None and distance(a.pos, pt) <= 15:
                return True
    return False


# ---------------------------------------------------------------------------
# Riot Officer directional Light Cover bonus
# ---------------------------------------------------------------------------
def riot_shield_cover(e, attacker, target) -> int:
    for ally in e.allies(target):
        if ally.active and ally.name == "Riot Officer" and distance(ally.pos, target.pos) <= 10:
            # Ally must be behind the officer relative to the attacker.
            if distance(attacker.pos, ally.pos) < distance(attacker.pos, target.pos) and in_front_arc(ally.pos, ally.faced, attacker.pos):
                return 2
    return 0


# ---------------------------------------------------------------------------
# Passive attack/damage modifiers
# ---------------------------------------------------------------------------
def attack_modifiers(e, a, b, w):
    """Return (bonus, adv, dis) from Beast/Criminal/Security passives."""
    bonus = 0
    adv = False
    dis = False
    if a.name == "Womp Rat":
        # Pack Tactics: Advantage if another Womp Rat attacked target this round
        if any(
            x.active and x.name == "Womp Rat" and x.id != a.id and b.id in x.attacked_targets
            for x in e.allies(a)
        ):
            adv = True
    if a.name == "Enforcer" and b.has("Prone") and distance(a.pos, b.pos) <= 10:
        adv = True
    if a.name == "Underworld Executioner":
        neg_count = len(b.effects)
        if neg_count >= 2:
            adv = True
    if a.has("Grabbed") or a.has("Pinned by Trident"):
        dis = True
    return bonus, adv, dis


def extra_damage_bonus(e, a, b, negative_conditions) -> int:
    bonus = 0
    # Cutthroat Backstab: +3 damage if target is within 5ft of another allied Criminal
    if a.name == "Cutthroat":
        if any(
            x.active and "Dirty Fighter" in x.traits and x.id != a.id and distance(x.pos, b.pos) <= 5
            for x in e.allies(a)
        ):
            bonus += 3
    # Underworld Executioner Ruthless: Dirty Fighter grants +4 instead of +2 (add +2 extra)
    if a.name == "Underworld Executioner":
        if any(k in negative_conditions for k in b.effects):
            bonus += 2
    return bonus


# ---------------------------------------------------------------------------
# On-hit rider effects for parsed enemy weapon attacks
# ---------------------------------------------------------------------------
def on_weapon_hit(e, a, b, w, crit: bool) -> None:
    if not b.active:
        return
    if a.name == "Vornskyr" and w.name == "Venomous Tail":
        if not e.save(b, "con", 14):
            e.hurt(b, Damage(2, 6).roll(e.dice, crit), a, kind="poison", poison=True)
    elif a.name == "Smasher" and w.name == "Electrohammer":
        if not e.save(b, "con", 14):
            e.effect(b, "Prone", b, 100000, "start", a)
    elif a.name == "Riot Officer" and w.name == "Electrobaton":
        if not e.save(b, "con", 13):
            e.effect(b, "Slowed", b, 1, "end", a)
    elif a.name == "Riot Officer" and w.name == "Shield Bash":
        e.push(b, a.pos, 5)
    elif a.name == "Enforcer" and w.name == "Kick":
        e.push(b, a.pos, 10)
    elif a.name == "Cutthroat" and w.name == "Cheap Shot":
        e.effect(b, "Disoriented", b, 1, "end", a)
    elif a.name == "Underworld Executioner" and w.name == "Low Blow":
        if not e.save(b, "con", 15):
            e.effect(b, "Prone", b, 100000, "start", a)
    elif a.name == "Rancor" and w.name == "Crushing Claw" and crit:
        pass


# ---------------------------------------------------------------------------
# Reaction hooks
# ---------------------------------------------------------------------------
def opportunist_reaction(e, target, source=None) -> None:
    """Mercenary Opportunist: when a creature within 20ft gains a negative condition."""
    for x in list(e.actors.values()):
        if not x.active or x.name != "Mercenary" or x.team == target.team or not e.can_react(x):
            continue
        if distance(x.pos, target.pos) <= 20 and x.weapons:
            w = next((wp for wp in x.weapons if wp.ranged and e.positions(x, target, wp, True)), None) or x.weapons[0]
            try:
                e.attack(x, target, w, mode="reaction")
                e.emit("ability", x, name="Opportunist", target=target.id)
            except IllegalAction:
                pass


def melee_miss_counter(e, attacker, defender) -> None:
    """Underworld Executioner Playing Dirty / Security Marshal Counterattack."""
    if defender.name not in ("Underworld Executioner", "Security Marshal") or not e.can_react(defender):
        return
    if distance(attacker.pos, defender.pos) > (10 if defender.name == "Security Marshal" else 5):
        return
    wname = "Electrostaff" if defender.name == "Security Marshal" else "Vibroblade"
    w = next((wp for wp in defender.weapons if wp.name == wname), defender.melee)
    if not w:
        return
    try:
        e.attack(defender, attacker, w, mode="reaction")
        e.emit("ability", defender, name="Counterattack" if defender.name == "Security Marshal" else "Playing Dirty", target=attacker.id)
    except IllegalAction:
        pass


def block_heal_reaction(e, target) -> bool:
    """Underworld Executioner Not So Fast: hit cancels heal within 10ft."""
    for x in list(e.actors.values()):
        if not x.active or x.name != "Underworld Executioner" or x.team == target.team or not e.can_react(x):
            continue
        if distance(x.pos, target.pos) <= 10:
            w = next((wp for wp in x.weapons if wp.name == "Heavy Blaster Pistol"), None)
            if w and e.positions(x, target, w, True):
                try:
                    res = e.attack(x, target, w, mode="reaction")
                    if res.hit:
                        e.emit("ability", x, name="Not So Fast", target=target.id)
                        return True
                except IllegalAction:
                    pass
    return False


def vornskyr_interrupt(e, actor) -> bool:
    """Vornskyr Interrupt: 1/combat reaction within 5ft cancels activated ability."""
    for x in list(e.actors.values()):
        if not x.active or x.name != "Vornskyr" or x.team == actor.team or x.uses.get("vornskyr_interrupt") or not e.can_react(x):
            continue
        if distance(x.pos, actor.pos) <= 5:
            e.react(x)
            x.uses["vornskyr_interrupt"] = 1
            e.emit("ability", x, name="Interrupt", target=actor.id)
            return True
    return False


def rapid_response_intercept(e, attacker, target, w):
    """Rapid Response Officer Interception: redirect attack targeting ally within 10ft."""
    for x in list(e.actors.values()):
        if not x.active or x.name != "Rapid Response Officer" or x.team != target.team or x.id == target.id or not e.can_react(x):
            continue
        if distance(x.pos, target.pos) <= 10 and e.positions(attacker, x, w, True):
            e.react(x)
            # Step toward ally (up to 10ft)
            nbrs = [q for q, _ in e.board.neighbors(x.pos) if not any(o.active and o.id != x.id and o.pos == q for o in e.actors.values())]
            if nbrs:
                best = min(nbrs, key=lambda q: (distance(q, target.pos), q))
                if distance(best, target.pos) < distance(x.pos, target.pos):
                    x.pos = best
            e.emit("ability", x, name="Interception", target=target.id)
            return x
    return target


def overwatch_trigger(e, mover, old_pos, new_pos) -> None:
    """Security Forces Overwatch: reaction shot when enemy moves inside 30ft line of sight."""
    for x in list(e.actors.values()):
        if not x.active or "Overwatch" not in x.traits or x.team == mover.team or not e.can_react(x):
            continue
        if distance(x.pos, new_pos) > 30 or not e.board.visible(x.pos, new_pos):
            continue
        if distance(x.pos, old_pos) <= distance(x.pos, new_pos) and distance(x.pos, old_pos) <= 30:
            continue
        if not turret_can_target(x, new_pos):
            continue
        w = next((wp for wp in x.weapons if wp.ranged and e.weapon_legal(x, wp) and distance(x.pos, new_pos) <= (wp.long or wp.normal)), None)
        if not w:
            continue
        if x.name == "Automated Security Turret":
            w = Weapon(**{**w.__dict__, "bonus": w.bonus + 2})
        try:
            e.attack(x, mover, w, mode="reaction")
            e.emit("ability", x, name="Overwatch", target=mover.id)
        except IllegalAction:
            pass


# ---------------------------------------------------------------------------
# Explicit active ability commands (called by tactics.py and tests)
# ---------------------------------------------------------------------------
def gorger_leap_prep(e, a, target):
    if a.name != "Gorger" or a.uses.get("leap_pending"):
        raise IllegalAction("Leap Preparation unavailable")
    e.spend(a, "bonus")
    a.uses["leap_pending"] = target.pos
    a.uses["leap_turn"] = a.turn + 1
    e.emit("ability", a, name="Leap Preparation", target=target.id)


def gorger_leap(e, a, target):
    if a.name != "Gorger" or not a.uses.get("leap_pending"):
        raise IllegalAction("Leap not prepared")
    if distance(a.pos, target.pos) > 35:
        raise IllegalAction("Leap target out of range")
    occupied = {x.pos for x in e.actors.values() if not x.dead and x.id != a.id}
    nbrs = [q for q, _ in e.board.neighbors(target.pos) if q not in occupied and distance(a.pos, q) <= 30]
    w = Weapon("Leap", 5, Damage(3, 6, 2), 5, ranged=False, electronic=False)
    old_pos = a.pos
    landing = min(nbrs, key=lambda q: (distance(old_pos, q), q)) if nbrs else old_pos
    if distance(landing, target.pos) > 5 or not e.board.visible(landing, target.pos):
        raise IllegalAction("no valid landing square for Leap")
    e.spend(a, "action")
    a.uses.pop("leap_pending", None)
    a.pos = landing
    e.emit("ability", a, name="Leap", target=target.id)
    try:
        return e.attack(a, target, w, mode="free", consume=False)
    except IllegalAction:
        return None


def nydak_clumsy_leap(e, a, target):
    if a.name != "Nydak" or distance(a.pos, target.pos) > 30:
        raise IllegalAction("Clumsy Leap unavailable")
    e.spend(a, "action")
    # Move toward target up to 30ft, cleaving at 10ft/20ft/30ft intervals, then fall Prone.
    e.emit("ability", a, name="Clumsy Leap", target=target.id)
    for _ in range(3):
        occupied = {x.pos for x in e.actors.values() if not x.dead and x.id != a.id}
        best = None
        for _step in range(2):
            nbrs = [q for q, _ in e.board.neighbors(a.pos) if q not in occupied]
            if not nbrs:
                break
            nxt = min(nbrs, key=lambda q: (distance(q, target.pos), q))
            if distance(nxt, target.pos) >= distance(a.pos, target.pos):
                break
            a.pos = nxt
            best = nxt
        for foe in list(e.enemies(a)):
            if foe.active and distance(a.pos, foe.pos) <= 5:
                w = Weapon("Clumsy Cleave", 5, Damage(1, 8, 4), 5, ranged=False, electronic=False)
                if e.positions(a, foe, w, True):
                    try:
                        e.attack(a, foe, w, mode="free", consume=False)
                    except IllegalAction:
                        pass
        if not best:
            break
    e.effect(a, "Prone", a, 100000, "start", a)


def grab_target(e, a, b, kind: str):
    if b.size in ("Large", "Huge", "Gargantuan") and kind in ("mogu", "enforcer_droid"):
        raise IllegalAction("target too large to grab")
    if a.uses.get("grab_target"):
        raise IllegalAction("already holding a creature")
    bonus = 9 if kind == "mogu" else 7 if kind == "enforcer_droid" else 10
    reach = 10 if kind in ("mogu", "enforcer_droid") else 5
    if distance(a.pos, b.pos) > reach:
        raise IllegalAction("out of reach")
    timing = "attack" if a.attacks_left else "action"
    if timing == "attack":
        e.spend(a, "attack")
    else:
        e.spend(a, "action")
    n = e.dice.d20()
    total = n + bonus
    hit = n == 20 or (n != 1 and total >= e.target_ac(a, b, 0))
    e.emit("attack", a, target=b.id, weapon=f"Grab ({kind})", natural=n, total=total, hit=hit)
    if hit:
        a.uses["grab_target"] = b.id
        a.uses["grab_kind"] = kind
        a.uses["grab_dmg"] = 0
        a.uses["grab_turn"] = a.turn
        e.effect(b, "Grabbed", b, 100000, "start", a)
        e.emit("ability", a, name="Grab", target=b.id)
    return hit


def mogu_ground_slam(e, a):
    if a.name != "Mogu" or a.uses.get("grab_kind") != "mogu":
        raise IllegalAction("no grabbed target")
    b = e.actors[a.uses["grab_target"]]
    e.spend(a, "action")
    dmg = Damage(5, 10, 5).roll(e.dice)
    e.hurt(b, dmg, a, kind="melee")
    if b.active:
        e.effect(b, "Prone", b, 100000, "start", a)
    release_grab(e, a, "Ground Slam")
    e.emit("ability", a, name="Ground Slam", target=b.id, damage=dmg)


def enforcer_droid_throw(e, a):
    if a.name != "Security Enforcer Droid" or a.uses.get("grab_kind") != "enforcer_droid":
        raise IllegalAction("no seized target")
    b = e.actors[a.uses["grab_target"]]
    e.spend(a, "attack" if a.attacks_left else "action")
    dmg = Damage(2, 6, 5).roll(e.dice)
    e.hurt(b, dmg, a, kind="melee")
    if b.active:
        e.effect(b, "Prone", b, 100000, "start", a)
        e.push(b, a.pos, 15)
    release_grab(e, a, "Throw")
    e.emit("ability", a, name="Throw", target=b.id, damage=dmg)


def escape_seize(e, b):
    holder = next((x for x in e.actors.values() if x.uses.get("grab_target") == b.id and x.uses.get("grab_kind") == "enforcer_droid"), None)
    if not holder:
        raise IllegalAction("not seized")
    e.spend(b, "action")
    if e.save(b, "str", 15):
        release_grab(e, holder, "escaped")


def veteran_jetpack_charge(e, a, b):
    if a.name != "Veteran" or a.uses.get("grab_target") or distance(a.pos, b.pos) > 35:
        raise IllegalAction("Jetpack Charge unavailable")
    occupied = {x.pos for x in e.actors.values() if not x.dead and x.id != a.id}
    nbrs = [q for q, _ in e.board.neighbors(b.pos) if q not in occupied and distance(a.pos, q) <= 30]
    w = Weapon("Electrotrident", 6, Damage(2, 8, 3), 10, ranged=False)
    landing = min(nbrs, key=lambda q: (distance(a.pos, q), q)) if nbrs else a.pos
    if distance(landing, b.pos) > 10 or not e.board.visible(landing, b.pos):
        raise IllegalAction("no valid landing square for Jetpack Charge")
    e.spend(a, "action")
    a.pos = landing
    res = e.attack(a, b, w, mode="free", consume=False)
    if res.hit and b.active:
        a.uses["grab_target"] = b.id
        a.uses["grab_kind"] = "veteran"
        a.uses["grab_dmg"] = 0
        a.uses["grab_turn"] = a.turn
        e.effect(b, "Pinned by Trident", b, 100000, "start", a)
        e.emit("ability", a, name="Jetpack Charge", target=b.id)
    return res


def veteran_shock_release(e, a):
    if a.name != "Veteran" or a.uses.get("grab_kind") != "veteran":
        raise IllegalAction("no pinned target")
    b = e.actors[a.uses["grab_target"]]
    e.spend(a, "action")
    dmg = Damage(3, 8, 3).roll(e.dice)
    e.hurt(b, dmg, a, kind="lightning")
    release_grab(e, a, "Shock Release")
    e.emit("ability", a, name="Shock Release", target=b.id, damage=dmg)


def rancor_sweeping_strike(e, a, point):
    if a.name != "Rancor":
        raise IllegalAction("not Rancor")
    e.spend(a, "attack" if a.attacks_left else "action")
    e.emit("ability", a, name="Sweeping Strike", point=point)
    for b in list(e.actors.values()):
        if b.id == a.id or not b.active or b.team == a.team:
            continue
        if directional_intersects(a.pos, point, b.pos, 15, "cone", b.size) and e.board.visible(a.pos, b.pos):
            if not e.save(b, "str", 16):
                e.hurt(b, Damage(3, 6, 6).roll(e.dice), a, kind="melee")
                if b.active:
                    e.effect(b, "Prone", b, 100000, "start", a)


def tagger_electrotag(e, a, b):
    if a.name != "Tagger" or b.uses.get("electrotag_by") or distance(a.pos, b.pos) > 30 or not e.visible(a, b.pos):
        raise IllegalAction("Electrotag unavailable")
    e.spend(a, "bonus")
    n = e.dice.d20()
    hit = n == 20 or (n != 1 and n + 5 >= e.target_ac(a, b, e.board.cover(a.pos, b.pos)))
    e.emit("attack", a, target=b.id, weapon="Electrotag", natural=n, total=n + 5, hit=hit)
    if hit:
        b.uses["electrotag_by"] = a.id
        e.effect(b, "Electrotagged", a, 2, "start", a)
        e.emit("ability", a, name="Electrotag", target=b.id)
    return hit


def remove_electrotag(e, a, target=None):
    target = target or a
    if not target.uses.get("electrotag_by") or distance(a.pos, target.pos) > 5:
        raise IllegalAction("no electrotag to remove")
    e.spend(a, "bonus")
    target.uses.pop("electrotag_by", None)
    target.effects.pop("Electrotagged", None)
    e.emit("ability", a, name="Remove Electrotag", target=target.id)


def torch_incinerate(e, a, point):
    if a.name != "Torch" or distance(a.pos, point) > 20:
        raise IllegalAction("Incinerate unavailable")
    e.spend(a, "action")
    dmg = Damage(3, 6).roll(e.dice)
    e.emit("ability", a, name="Incinerate", point=point)
    for b in list(e.actors.values()):
        if b.id == a.id or not b.active:
            continue
        if directional_intersects(a.pos, point, b.pos, 20, "cone", b.size) and e.board.visible(a.pos, b.pos):
            ok = e.save(b, "dex", 14, e.board.cover(a.pos, b.pos))
            e.hurt(b, dmg // 2 if ok else dmg, a, kind="fire")
            if not ok and b.active:
                e.effect(b, "Burning", b, 100000, "start", a)


def extinguish(e, a, target=None):
    target = target or a
    if not target.has("Burning") or distance(a.pos, target.pos) > 5:
        raise IllegalAction("not burning")
    e.spend(a, "action")
    target.effects.pop("Burning", None)
    e.emit("ability", a, name="Extinguish", target=target.id)


def saboteur_scramble(e, a, b):
    if a.name != "Saboteur" or b.team == a.team or distance(a.pos, b.pos) > 30 or not e.visible(a, b.pos):
        raise IllegalAction("Scramble unavailable")
    e.spend(a, "bonus")
    if not e.save(b, "int", 14):
        e.effect(b, "Jammed", b, 1, "end", a)
    e.emit("ability", a, name="Scramble", target=b.id)


def cutthroat_cheap_shot(e, a, b):
    if a.name != "Cutthroat" or a.uses.get("cheap_shot") or distance(a.pos, b.pos) > 5:
        raise IllegalAction("Cheap Shot unavailable")
    w = Weapon("Cheap Shot", 7, Damage(1, 6, 4), 5, ranged=False)
    if not e.positions(a, b, w, True):
        raise IllegalAction("Cheap Shot target blocked")
    e.spend(a, "bonus")
    a.uses["cheap_shot"] = 1
    res = e.attack(a, b, w, mode="free", consume=False)
    if res.hit and b.active:
        e.effect(b, "Disoriented", b, 1, "end", a)
    return res


def executioner_bonus(e, a, b, kind: str):
    if a.name != "Underworld Executioner":
        raise IllegalAction("not Underworld Executioner")
    if kind == "pocket_sand":
        if distance(a.pos, b.pos) > 5:
            raise IllegalAction("out of range")
        e.spend(a, "bonus")
        if not e.save(b, "dex", 15):
            e.effect(b, "Disoriented", b, 1, "end", a)
        e.emit("ability", a, name="Pocket Sand", target=b.id)
    elif kind == "low_blow":
        if distance(a.pos, b.pos) > 5:
            raise IllegalAction("out of range")
        w = Weapon("Low Blow", 8, Damage(1, 6, 4), 5, ranged=False)
        if not e.positions(a, b, w, True):
            raise IllegalAction("Low Blow target blocked")
        e.spend(a, "bonus")
        res = e.attack(a, b, w, mode="free", consume=False)
        if res.hit and b.active and not e.save(b, "con", 15):
            e.effect(b, "Prone", b, 100000, "start", a)
    elif kind == "electro_net":
        if a.uses.get("electro_net") or distance(a.pos, b.pos) > 30:
            raise IllegalAction("Electro-Net unavailable")
        e.spend(a, "bonus")
        a.uses["electro_net"] = 1
        if not e.save(b, "dex", 15):
            e.effect(b, "Frozen", b, 2, "end", a)
        e.emit("ability", a, name="Electro-Net", target=b.id)


def mercenary_concussive_shot(e, a, b):
    if a.name != "Mercenary" or a.uses.get("concussive_shot"):
        raise IllegalAction("Concussive Shot unavailable")
    w = next((wp for wp in a.weapons if wp.name == "Heavy Blaster"), None)
    if not w or not e.weapon_legal(a, w) or not e.positions(a, b, w, True):
        raise IllegalAction("no legal Heavy Blaster shot")
    e.spend(a, "attack" if a.attacks_left else "action")
    a.uses["concussive_shot"] = 1
    res = e.attack(a, b, w, mode="free", consume=False)
    if res.hit and b.active and not e.save(b, "str", 15):
        e.effect(b, "Prone", b, 100000, "start", a)
    return res


def detention_restraint(e, a, b):
    if a.name != "Detention Officer" or distance(a.pos, b.pos) > 30 or not e.visible(a, b.pos):
        raise IllegalAction("Restraint Launcher unavailable")
    e.spend(a, "action")
    n = e.dice.d20()
    hit = n == 20 or (n != 1 and n + 5 >= e.target_ac(a, b, e.board.cover(a.pos, b.pos)))
    e.emit("attack", a, target=b.id, weapon="Restraint Launcher", natural=n, total=n + 5, hit=hit)
    if hit:
        e.effect(b, "Frozen", b, 2, "end", a)
        e.emit("ability", a, name="Restraint Launcher", target=b.id)
    return hit


def tech_deploy_barricade(e, a, point):
    if a.name != "Security Technician" or a.uses.get("barricade") or distance(a.pos, point) > 5 or not e.board.passable(point):
        raise IllegalAction("Deploy Barricade unavailable")
    e.spend(a, "bonus")
    a.uses["barricade"] = 1
    e.board.terrain.append(Terrain(f"bar:{a.id}", frozenset({(point[0], point[1])}), 20, 2, False, True))
    e.emit("ability", a, name="Deploy Barricade", point=point)


def tech_deploy_ray_shield(e, a, point):
    if a.name != "Security Technician" or a.uses.get("ray_shield") or distance(a.pos, point) > 30:
        raise IllegalAction("Deploy Ray Shield unavailable")
    e.spend(a, "action")
    a.uses["ray_shield"] = 1
    e.board.terrain.append(Terrain(f"ray:{a.id}", frozenset({(point[0], point[1])}), None, 4, True, True))
    e.emit("ability", a, name="Deploy Ray Shield", point=point)


def suppressor_zone(e, a, point):
    if a.name != "Suppressor" or distance(a.pos, point) > 100 or not e.visible(a, point):
        raise IllegalAction("Suppression unavailable")
    e.spend(a, "action")
    a.uses["suppression_point"] = point
    e.emit("ability", a, name="Suppression", point=point)


def rro_stun_grenade(e, a, point):
    if a.name != "Rapid Response Officer" or a.uses.get("stun_grenade") or distance(a.pos, point) > 60:
        raise IllegalAction("Stun Grenade unavailable")
    e.spend(a, "action")
    a.uses["stun_grenade"] = 1
    e.emit("ability", a, name="Stun Grenade", point=point)
    for b in list(e.actors.values()):
        if b.active and circle_intersects(point, b.pos, 10, b.size):
            if not e.save(b, "dex", 15, e.board.cover(point, b.pos)):
                e.effect(b, "Stunned", b, 1, "end", a)


def rro_tactical_advance(e, a, path):
    if a.name != "Rapid Response Officer":
        raise IllegalAction("not Rapid Response Officer")
    e.spend(a, "bonus")
    e.free_move(a, path, 15, avoid_oa=True)
    e.emit("ability", a, name="Tactical Advance")


def marshal_lockdown(e, a, point):
    if a.name != "Security Marshal" or distance(a.pos, point) > 60:
        raise IllegalAction("Lockdown unavailable")
    e.spend(a, "bonus")
    a.uses["lockdown_point"] = point
    e.emit("ability", a, name="Lockdown", point=point)


def marshal_emergency_shields(e, a):
    if a.name != "Security Marshal" or a.uses.get("emergency_shields"):
        raise IllegalAction("Emergency Shields unavailable")
    e.spend(a, "bonus")
    a.uses["emergency_shields"] = 1
    a.shields += 25
    e.emit("ability", a, name="Emergency Shields")


def patrol_target_designation(e, a, b):
    if a.name != "Patrol Droid" or distance(a.pos, b.pos) > 60 or not e.visible(a, b.pos):
        raise IllegalAction("Target Designation unavailable")
    e.spend(a, "bonus")
    e.effect(b, f"Designated:{a.id}", a, 1, "start", a)
    e.emit("ability", a, name="Target Designation", target=b.id)
