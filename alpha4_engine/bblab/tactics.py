"""Ability choices used by the competent/cautious policies. Explicit heuristic, not optimal play."""
from . import class_actions as ca,progression as pr,enemy_actions as ea,enemy_extra as ex,force_extra as fx,gadgets_extra as gx,class_extra as cx,faction_abilities as fa,era_factions as ef
from .model import IllegalAction,Damage
from .board import distance

def attempt(fn,*args,**kw):
    try:fn(*args,**kw);return True
    except IllegalAction:return False

def pre_turn(policy,e,a):
    enemies=e.enemies(a)
    if not enemies:return
    near=min(enemies,key=lambda b:(distance(a.pos,b.pos),b.hp,b.id))
    if a.name=='Clone Sharpshooter' and a.bonus_left and any(w.ranged for _,w,b in policy.choices(e,a)):attempt(ex.aim,e,a)
    if a.name=='Rebel Pathfinder' and a.bonus_left:attempt(ex.observation,e,a,near)
    if a.name=='Sith Assassin' and a.bonus_left:attempt(ea.mark_for_death,e,a,near)
    if a.name=='Imperial Inquisitor' and a.bonus_left and distance(a.pos,near.pos)>5:attempt(ea.inquisitor_pull,e,a,near)
    if a.subclass=='Vanguard' and a.resources.get('EC',0)>=2 and a.shields<10:attempt(pr.shield_charge,e,a)
    if a.subclass in pr.SITH and a.bonus_left and distance(a.pos,near.pos)<=a.move_left+5:attempt(pr.channel,e,a)
    if a.subclass=='Shadow' and a.bonus_left and distance(a.pos,near.pos)>a.move_left+5:attempt(pr.shadow_shift,e,a,'Explosive Movement')
    if a.subclass in pr.KNIGHTS and a.resources.get('FP',0)<a.level and a.resources.get('Focus',0)>=80:attempt(pr.convert_focus,e,a)
    if a.subclass=='Sniper' and a.bonus_left and a.uses.get('visor_target')!=near.id:attempt(ca.gadget,e,a,'Targeting Visor',near)
    # Beasts / Criminals / Security bonus pre-turn setup
    if a.uses.get('electrotag_by') and a.bonus_left:attempt(fa.remove_electrotag,e,a,a)
    if a.name=='Gorger' and a.bonus_left and not a.uses.get('leap_pending') and 10<=distance(a.pos,near.pos)<=30:attempt(fa.gorger_leap_prep,e,a,near)
    if a.name=='Security Marshal' and a.bonus_left:
        if a.hp<a.max_hp*0.8 and not a.uses.get('emergency_shields'):attempt(fa.marshal_emergency_shields,e,a)
        elif not a.uses.get('lockdown_point'):attempt(fa.marshal_lockdown,e,a,near.pos)
    if a.name=='Patrol Droid' and a.bonus_left:attempt(fa.patrol_target_designation,e,a,near)
    if a.name=='Saboteur' and a.bonus_left and distance(a.pos,near.pos)<=30:attempt(fa.saboteur_scramble,e,a,near)
    if a.name=='Tagger' and a.bonus_left and distance(a.pos,near.pos)<=30:attempt(fa.tagger_electrotag,e,a,near)
    if a.name=='Security Technician' and a.bonus_left and not a.uses.get('barricade'):
        for q,_ in e.board.neighbors(a.pos):
            if e.board.passable(q) and not any(x.active and x.pos==q for x in e.actors.values()):
                if attempt(fa.tech_deploy_barricade,e,a,q):break
    if a.name=='Rapid Response Officer' and a.bonus_left and distance(a.pos,near.pos)>15:
        paths=e.board.reachable(a.pos,15,{x.pos for x in e.actors.values() if not x.dead})
        if paths:
            dest=min(paths,key=lambda p:distance(p,near.pos))
            if dest!=a.pos:attempt(fa.rro_tactical_advance,e,a,paths[dest])
    # Sith Empire & Old Republic bonus pre-turn actions
    if a.name=='Sith Trooper' and a.action_left and not a.uses.get('sith_breach'):
        for t in e.board.terrain:
            if t.state<2 and t.threshold is not None and any(distance(a.pos,(cx,cy,t.base_z))<=5 for cx,cy in t.cells):
                if attempt(ef.sith_trooper_breaching_charge,e,a,t):break
    if a.name in ('Sith Acolyte','Sith Apprentice','Jedi Padawan','Jedi Battle Master') and a.bonus_left and distance(a.pos,near.pos)>a.move_left+5:attempt(ef.sith_force_leap,e,a)
    if a.name=='Sith Inquisitor' and a.bonus_left:
        if a.concentrating=='Sith Force Choke':attempt(ef.sith_choke_bonus,e,a)
        elif sum(distance(a.pos,b.pos)<=10 for b in enemies)>=2:attempt(ef.sith_terror,e,a)
    if a.name=='Sith Lord' and a.bonus_left and distance(a.pos,near.pos)>20:attempt(ef.sith_lord_command_advance,e,a,e.allies(a))
    if a.name=='Republic Fire Controller' and a.bonus_left:attempt(ef.rep_coordinate_suppression,e,a)
    if a.name=='Republic Siege Walker' and a.bonus_left and not a.uses.get('rep_stabilizers') and distance(a.pos,near.pos)<=60:a.uses['rep_stabilizers']=1;a.move_left=0
    if a.name=='Republic Combat Engineer' and a.bonus_left and not a.uses.get('rapid_deploy'):
        for q,_ in e.board.neighbors(a.pos):
            if e.board.passable(q) and not any(x.active and x.pos==q for x in e.actors.values()):
                if attempt(ef.rep_deploy_barricade,e,a,q,True):break
    if 'Old Republic' in a.traits and a.moved==0 and a.name not in ('Jedi Padawan','Jedi Consular','Jedi Battle Master'):
        if policy.choices(e,a):attempt(ef.activate_fire_discipline,e,a)

def post_move(policy,e,a):
    if not a.active:return
    enemies=e.enemies(a);near=min(enemies,key=lambda b:(distance(a.pos,b.pos),b.hp,b.id),default=None)
    if a.name=='Imperial Inquisitor' and a.bonus_left and sum(distance(a.pos,b.pos)<=10 for b in enemies)>=2:attempt(ea.presence,e,a)
    if a.subclass=='Sentinel' and a.moved>=20 and a.bonus_left and sum(w.ranged for b in enemies for w in b.weapons)>=2:attempt(cx.ward,e,a,'Agile Ward')
    if a.subclass=='Operative' and near and a.bonus_left and distance(a.pos,near.pos)<=15 and not near.has('Stunned'):attempt(ca.gadget,e,a,'Arc Projector',near)
    if a.subclass in ('Powertech','Mercenary') and a.bonus_left and near and a.resources.get('missile',0):
        for b in enemies:
            count=sum(distance(x.pos,b.pos)<=10 for x in enemies);friends=sum(distance(x.pos,b.pos)<=10 for x in [a]+e.allies(a) if x.active)
            if count>=2 and not friends and attempt(ca.gadget,e,a,'Micro-Missile Launcher',b):break
    if a.name=='Rebel Field Medic' and a.bonus_left:
        for b in sorted([a]+e.allies(a),key=lambda x:x.hp):
            if not b.dead and b.max_hp-b.hp>=6 and attempt(ea.medic,e,a,b):break
    if 'Demolitionist' in a.name and a.bonus_left:
        for p in a.deployed[:]:
            if sum(distance(x.pos,p)<=10 for x in enemies)>sum(distance(x.pos,p)<=10 for x in [a]+e.allies(a) if x.active):attempt(ea.detonate,e,a,p);break
    if a.subclass=='Gunslinger' and a.bonus_left and near and a.attacked_targets:attempt(ca.offhand,e,a,near)
    # Close-range Criminal / Security bonus actions
    if a.name=='Cutthroat' and near and a.bonus_left and distance(a.pos,near.pos)<=5:attempt(fa.cutthroat_cheap_shot,e,a,near)
    if a.name=='Underworld Executioner' and near and a.bonus_left:
        if distance(a.pos,near.pos)<=5:
            if not near.has('Disoriented'):attempt(fa.executioner_bonus,e,a,near,'pocket_sand')
            else:attempt(fa.executioner_bonus,e,a,near,'low_blow')
        elif distance(a.pos,near.pos)<=30:attempt(fa.executioner_bonus,e,a,near,'electro_net')

def action(policy,e,a,best):
    enemies=e.enemies(a)
    if not enemies:return False
    targets=sorted(enemies,key=lambda b:(b.hp,b.id));near=min(targets,key=lambda b:distance(a.pos,b.pos))
    if a.has('Webbed') and attempt(gx.escape_web,e,a):return True
    if a.has('Burning') and a.hp<=max(12,a.max_hp*0.4) and attempt(fa.extinguish,e,a,a):return True
    if any(x.uses.get('grab_target')==a.id and x.uses.get('grab_kind')=='enforcer_droid' for x in e.actors.values()) and attempt(fa.escape_seize,e,a):return True
    # Beasts / Criminals / Security signature actions
    if a.name=='Gorger' and a.uses.get('leap_pending') and attempt(fa.gorger_leap,e,a,near):return True
    if a.name=='Mogu' and a.uses.get('grab_kind')=='mogu' and attempt(fa.mogu_ground_slam,e,a):return True
    if a.name=='Veteran' and a.uses.get('grab_kind')=='veteran' and attempt(fa.veteran_shock_release,e,a):return True
    if a.name=='Security Enforcer Droid' and a.uses.get('grab_kind')=='enforcer_droid' and attempt(fa.enforcer_droid_throw,e,a):return True
    if a.name=='Nydak' and 10<=distance(a.pos,near.pos)<=30 and attempt(fa.nydak_clumsy_leap,e,a,near):return True
    if a.name=='Mogu' and distance(a.pos,near.pos)<=10 and near.size not in ('Large','Huge','Gargantuan') and not a.uses.get('grab_target') and attempt(fa.grab_target,e,a,near,'mogu'):return True
    if a.name=='Rancor' and sum(distance(a.pos,x.pos)<=15 for x in enemies)>=2 and attempt(fa.rancor_sweeping_strike,e,a,near.pos):return True
    if a.name=='Veteran' and 10<=distance(a.pos,near.pos)<=30 and attempt(fa.veteran_jetpack_charge,e,a,near):return True
    if a.name=='Torch' and distance(a.pos,near.pos)<=20 and attempt(fa.torch_incinerate,e,a,near.pos):return True
    if a.name=='Mercenary' and not a.uses.get('concussive_shot') and attempt(fa.mercenary_concussive_shot,e,a,near):return True
    if a.name=='Detention Officer' and not near.has('Frozen') and distance(a.pos,near.pos)<=30 and attempt(fa.detention_restraint,e,a,near):return True
    if a.name=='Rapid Response Officer' and not a.uses.get('stun_grenade') and sum(distance(x.pos,near.pos)<=10 for x in enemies)>=2 and attempt(fa.rro_stun_grenade,e,a,near.pos):return True
    if a.name=='Suppressor' and not a.uses.get('suppression_point') and sum(distance(x.pos,near.pos)<=15 for x in enemies)>=2 and attempt(fa.suppressor_zone,e,a,near.pos):return True
    if a.name=='Security Enforcer Droid' and distance(a.pos,near.pos)<=10 and not a.uses.get('grab_target') and near.size not in ('Large','Huge','Gargantuan') and attempt(fa.grab_target,e,a,near,'enforcer_droid'):return True
    # Sith Empire & Old Republic signature actions
    if a.name=='Sith Trooper' and not a.uses.get('sith_breach'):
        for t in e.board.terrain:
            if t.state<2 and t.threshold is not None and any(distance(a.pos,(cx,cy,t.base_z))<=5 for cx,cy in t.cells):
                if attempt(ef.sith_trooper_breaching_charge,e,a,t):return True
    if a.name=='Sith Interdictor' and not a.uses.get('barrier_deployed') and attempt(ef.sith_interdictor_barrier,e,a):return True
    if a.name=='Sith Commissar' and not a.uses.get('summary_exec_used'):
        for x in e.allies(a):
            if x.active and x.name=='Sith Trooper' and distance(a.pos,x.pos)<=5 and attempt(ef.sith_commissar_execute,e,a,x):return True
    if a.name in ('Sith Acolyte','Jedi Padawan') and 10<distance(a.pos,near.pos)<=30 and a.uses.get('force_pull',2)>0 and attempt(ef.sith_force_pull,e,a,near):return True
    if a.name in ('Sith Apprentice','Sith Inquisitor') and not best and a.uses.get('sith_lightning',3 if a.name=='Sith Inquisitor' else 2)>0 and attempt(ef.sith_force_lightning,e,a,near):return True
    if a.name=='Sith Inquisitor' and not a.concentrating and a.uses.get('sith_choke',2)>0 and distance(a.pos,near.pos)<=30 and attempt(ef.sith_force_choke,e,a,near):return True
    if a.name=='Sith Marauder' and a.uses.get('sith_scream',2)>0 and sum(distance(a.pos,x.pos)<=15 for x in enemies)>=2 and attempt(ef.sith_force_scream,e,a,near.pos):return True
    if a.name=='Sith Juggernaut' and a.uses.get('sith_repulse',2)>0 and sum(distance(a.pos,x.pos)<=10 for x in enemies)>=2 and attempt(ef.sith_force_repulse,e,a):return True
    if a.name=='Sith Warcaster' and a.resources.get('FP',0)>=4 and sum(distance(near.pos,x.pos)<=15 for x in enemies)>=2 and attempt(ef.sith_force_storm_cast,e,a,near.pos):return True
    if a.name=='Sith Lord':
        if a.hp<a.max_hp*0.5 and not a.uses.get('lord_sacrifice'):
            for x in e.allies(a):
                if x.active and 'Sith Empire' in x.traits and distance(a.pos,x.pos)<=30 and attempt(ef.sith_lord_sacrifice,e,a,x):return True
        if not a.uses.get('dark_bm') and len([x for x in e.allies(a) if x.active and 'Sith Empire' in x.traits and distance(a.pos,x.pos)<=30])>=2 and attempt(ef.sith_dark_battle_meditation,e,a):return True
    if a.name in ('Republic Trooper','Republic Suppressor') and not a.uses.get('suppress_zone') and distance(a.pos,near.pos)<=150 and e.visible(a,near.pos):
        rad=15 if a.name=='Republic Suppressor' else 10
        if not any(x.active and x.team==a.team and distance(x.pos,near.pos)<=rad for x in e.actors.values()) and attempt(ef.rep_suppressive_fire,e,a,near.pos):return True
    if a.name=='Republic Fragmentation Team' and not a.uses.get('rep_deployed') and distance(a.pos,near.pos)<=60 and e.visible(a,near.pos) and attempt(ef.rep_toggle_deployed,e,a):return True
    if a.name=='Republic Trapper' and not near.has('Restrained') and distance(a.pos,near.pos)<=60 and attempt(ef.rep_electro_net,e,a,near):return True
    if a.name=='Republic Concussion Trooper' and sum(distance(near.pos,x.pos)<=10 for x in enemies)>=2 and attempt(ef.rep_concussive_rounds,e,a,near.pos):return True
    if a.name=='Republic Fire Controller' and not any(k.startswith('DesignatedSave:') for k in near.effects) and attempt(ef.rep_target_designation,e,a,near):return True
    if a.name=='Republic Repeater Team' and a.moved==0 and distance(a.pos,near.pos)<=60 and attempt(ef.rep_cone_weapon,e,a,near.pos,'Repeating Blaster',60,14,'dex',Damage(4,6)):return True
    if a.name=='Republic Sonic Gunner' and a.moved==0 and distance(a.pos,near.pos)<=20 and attempt(ef.rep_cone_weapon,e,a,near.pos,'Heavy Sonic Cannon',20,14,'con',Damage(4,8),prone=True):return True
    if a.name=='Republic Siege Walker' and a.moved==0 and a.uses.get('rep_stabilizers') and distance(a.pos,near.pos)<=60 and attempt(ef.rep_cone_weapon,e,a,near.pos,'Heavy Repeating Cannon',60,16,'dex',Damage(6,8)):return True
    if a.name=='Jedi Consular':
        if not a.uses.get('rep_bm') and len([x for x in e.allies(a) if x.active and distance(x.pos,a.pos)<=30])>=2 and attempt(ef.rep_battle_meditation,e,a):return True
        if not a.concentrating and distance(a.pos,near.pos)<=60 and attempt(ef.rep_force_anchor,e,a,near):return True
    if a.name=='Jedi Battle Master':
        if a.uses.get('mass_stasis',2)>0 and sum(distance(a.pos,x.pos)<=30 for x in enemies)>=2 and attempt(ef.rep_mass_stasis,e,a,enemies):return True
        if a.uses.get('tk_sweep',2)>0 and sum(distance(a.pos,x.pos)<=20 for x in enemies)>=2 and attempt(ef.rep_telekinetic_sweep,e,a,near.pos):return True
    if a.subclass=='Mercenary' and a.resources.get('Heat',0)>=90 and attempt(cx.vent,e,a):return True
    if a.name=='Imperial Probe Droid' and any('Vehicle' in x.traits and x.active for x in e.allies(a)) and attempt(ex.observation,e,a,near):return True
    if a.name=='Clone Trooper' and sum(distance(x.pos,near.pos)<=10 for x in enemies)>=2 and not any(distance(x.pos,near.pos)<=15 for x in [a]+e.allies(a) if x.active) and attempt(ex.thermal,e,a,near.pos):return True
    if a.name=='TX-225 Occupier' and not best:
        for t in e.board.terrain:
            if attempt(ex.crush,e,a,t):return True
    if a.known_force is not None:
        if 'Battle Meditation' in a.known_force and len([x for x in e.allies(a) if x.active and distance(x.pos,a.pos)<=30])>=2 and not a.concentrating and attempt(fx.cast,e,a,'Battle Meditation'):return True
        if 'Wither' in a.known_force and near.hp>=50 and attempt(fx.cast,e,a,'Wither',(near,)):return True
    if a.gadgets:
        for name in ('Macro-Missile Launcher','Micro-Missile Launcher','Carbonite Capsule','Ionic Pulsar','Flamethrower'):
            if name not in a.gadgets or not a.resources.get('gadget:'+name,0):continue
            radius=15 if name in ('Macro-Missile Launcher','Ionic Pulsar') else 5 if name=='Flamethrower' else 10
            affected=[x for x in enemies if distance(x.pos,near.pos)<=radius]
            if len(affected)>=2 and not any(distance(x.pos,near.pos)<=radius+5 for x in [a]+e.allies(a) if x.active) and attempt(gx.cast,e,a,name,near.pos):return True
    if a.name=='Clone Shieldbearer' and len([x for x in e.allies(a) if x.active and distance(x.pos,a.pos)<=30])>=2 and attempt(ea.shield_generator,e,a):return True
    if a.name=='Imperial Inquisitor' and sum(distance(a.pos,b.pos)<=5 for b in enemies)>=3 and attempt(ea.sweep,e,a):return True
    if a.name=='Sith Assassin' and distance(a.pos,near.pos)<=5 and near.speed>=30 and near.hp>=20 and attempt(ea.crippling,e,a,near):return True
    if a.subclass in ('Guardian','Sentinel','Sage') and a.resources.get('FP',0)>=1:
        for b in e.allies(a):
            if not b.active and not b.dead and distance(a.pos,b.pos)<=5 and attempt(ca.force,e,a,b,'Force Healing',points=min(3,a.resources['FP'])):return True
    if a.subclass in ca.INQUISITORS and a.resources.get('FP',0)>=2:
        for b in targets:
            if distance(a.pos,b.pos)<=60 and e.board.visible(a.pos,b.pos):
                if a.hp>=a.max_hp*.65 and a.uses.get('recklessness',0)<1:attempt(ca.reckless,e,a)
                if a.hp<a.max_hp*.5 and attempt(ca.force,e,a,b,'Drain Life'):return True
                if attempt(ca.force,e,a,b,'Force Lightning',overcharge=min(a.pb,max(0,a.resources['FP']-2),1) if a.subclass=='Sorcerer' else 0):return True
    if a.subclass in ('Guardian','Sage') and (not best or best[0]<5) and attempt(ca.force,e,a,near,'Force Shove'):return True
    if a.subclass=='Sage' and not near.has('Stunned') and near.hp>=25 and not best and attempt(ca.force,e,a,near,'Force Stasis'):return True
    if a.subclass=='Shadow' and near.hp>=20 and not near.has('Asleep') and attempt(ca.force,e,a,near,'Induce Sleep'):return True
    if a.subclass=='Marauder' and not best and attempt(ca.force,e,a,near,'Force Lightning'):return True
    if a.subclass=='Juggernaut' and not best and not near.has('Restrained') and attempt(ca.force,e,a,near,'Force Choke'):return True
    if a.name=='Rebel Saboteur' and ('Droid' in near.traits or 'Vehicle' in near.traits or not best) and attempt(ea.ion,e,a,near):return True
    if a.name=='Rebel Field Medic':
        for b in sorted([a]+e.allies(a),key=lambda x:x.hp):
            if not b.dead and b.max_hp-b.hp>=12 and attempt(ea.medic,e,a,b,True):return True
    if a.name in ('T-1 Tactical Droid','ST-X Super Tactical Droid','Rebel Cell Commander','Rebel SpecForce Operative: Commander'):
        orders=[]
        for x in e.allies(a):
            opts=policy.choices(e,x) if x.active else []
            if opts and (e.can_react(x) or a.name=='T-1 Tactical Droid'):
                score,w,b=opts[0];orders.append((score,x,w,b))
        orders.sort(key=lambda z:(-z[0],z[1].id));limit=6 if a.name.startswith('ST-X') else 3 if a.name.startswith('T-1') else 2
        rng=300 if a.name.startswith('ST-X') else 60
        orders=[z for z in orders if distance(z[1].pos,a.pos)<=rng and ('Droid' in z[1].traits if 'Droid' in a.name else z[1].name.startswith('Rebel SpecForce') if 'SpecForce' in a.name else z[1].name.startswith('Rebel'))][:limit]
        if len(orders)>=2 and sum(z[0] for z in orders)>(best[0]*a.attacks if best else 0) and attempt(ea.coordinated,e,a,[(x,w,b) for score,x,w,b in orders]):return True
        if a.name.startswith('ST-X') and not e.scheduled_artillery and len(enemies)>=3 and not best:
            pts=[b.pos for b in enemies if distance(a.pos,b.pos)<=300 and not any(distance(x.pos,b.pos)<=10 for x in [a]+e.allies(a) if x.active)]
            if len(pts)>=3:
                pts=list(dict.fromkeys(pts))
                for x in range(0,e.board.width,10):
                    for y in range(0,e.board.height,10):
                        p=e.board.point(x,y)
                        if len(pts)<6 and distance(a.pos,p)<=300 and all(distance(p,q)>20 for q in pts) and all(distance(p,z.pos)>15 for z in [a]+e.allies(a) if z.active):pts.append(p)
                if len(pts)>=6 and attempt(ea.artillery,e,a,pts[:6]):return True
        if a.name.startswith('ST-X') and len([x for x in e.allies(a) if x.active])<4 and attempt(ea.reinforce,e,a):return True
        if 'Droid' in a.name and not a.marks and len(orders)>=2 and attempt(ea.analyze,e,a,[near]):return True
    if a.name=='Clone Sergeant' and len([b for b in e.allies(a) if b.active and 'Clone' in b.traits and not b.has('Inspired') and distance(a.pos,b.pos)<=60])>=3 and attempt(ea.inspire,e,a):return True
    if a.name=='Stormtrooper Sergeant' and len([x for x in e.allies(a) if x.active and distance(a.pos,x.pos)<=60])>=3 and attempt(ea.direct,e,a,near):return True
    if 'Demolitionist' in a.name and a.uses.get('charges',2)>0 and distance(a.pos,near.pos)<=15 and not a.deployed and attempt(ea.deploy,e,a,a.pos):return True
    return False

def attack_substitute(policy,e,a,w,b):
    if a.subclass=='Scoundrel' and not w.ranged and a.attacks_left>=2 and not b.present and b.hp>=10:
        return attempt(ca.plant,e,a,b,'Ticklestick' if 'Droid' in b.traits else 'Kick up the Ass')
    if a.subclass=='Mercenary' and a.resources.get('Heat',0)<80 and not a.has('Overheated') and b.hp>=10 and distance(a.pos,b.pos)<=30:
        return attempt(ca.ionic_tether,e,a,b)
    return False

def after_attack(policy,e,a,w,b,result):
    if a.subclass in pr.CONSULARS and a.level>=5 and a.active and a.uses.get('synergy_credit'):
        wounded=sorted([x for x in e.allies(a)+[a] if not x.dead and x.max_hp-x.hp>=6 and distance(a.pos,x.pos)<=5],key=lambda x:(x.hp,x.id))
        for ally in wounded:
            if attempt(ca.force,e,a,ally,'Force Healing',points=min(3,a.resources.get('FP',0)),synergy=True):break
        if a.uses.get('synergy_credit') and b.active and not b.has('Stunned') and a.subclass=='Sage':attempt(ca.force,e,a,b,'Force Shove',synergy=True)
        if a.uses.get('synergy_credit') and b.active and not b.has('Asleep') and a.subclass=='Shadow':attempt(ca.force,e,a,b,'Induce Sleep',synergy=True)
    if a.subclass=='Vanguard' and a.level>=5 and b.active and a.resources.get('EC',0)>=2 and distance(a.pos,b.pos)>5:attempt(cx.heal_harpoon,e,a,b,True)
    if a.subclass=='Commando' and w.ranged and a.resources.get('EC',0)>=2:
        for score,other,target in policy.choices(e,a):
            if other==w and target.id!=b.id and attempt(ca.full_auto,e,a,target,w):break
    if a.subclass=='Shadow' and a.resources.get('Impulse',0)>0 and a.attacks_left:attempt(pr.shadow_shift,e,a,'Driven Strike')

def finish(policy,e,a):
    if a.name=='AT-ST' and a.bonus_left:
        for b in e.enemies(a):
            if attempt(ex.auxiliary,e,a,b):break
    if a.subclass in ('Alchemist','Powertech') and a.bonus_left:
        from .companions import command
        attempt(command,e,a,policy)
    if a.subclass=='Gunslinger' and a.bonus_left and a.attacked_targets:
        for _,w,b in policy.choices(e,a):
            if w.name=='Blaster Pistol' and attempt(ca.offhand,e,a,b):break
    if a.subclass=='Operative' and a.bonus_left and a.resources.get('arc',0):
        for b in e.enemies(a):
            if not b.has('Stunned') and attempt(ca.gadget,e,a,'Arc Projector',b):break
    if a.name=='Enforcer' and a.bonus_left:
        w=next((wp for wp in a.weapons if wp.name=='Kick'),None)
        if w:
            for b in e.enemies(a):
                if distance(a.pos,b.pos)<=5 and attempt(e.attack,a,b,w,mode='bonus'):break
    if a.name=='Riot Officer' and a.bonus_left:
        w=next((wp for wp in a.weapons if wp.name=='Shield Bash'),None)
        if w:
            for b in e.enemies(a):
                if distance(a.pos,b.pos)<=5 and attempt(e.attack,a,b,w,mode='bonus'):break
