"""Ability choices used by the competent/cautious policies. Explicit heuristic, not optimal play."""
from . import class_actions as ca,progression as pr,enemy_actions as ea,enemy_extra as ex,force_extra as fx,gadgets_extra as gx,class_extra as cx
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

def action(policy,e,a,best):
    enemies=e.enemies(a)
    if not enemies:return False
    targets=sorted(enemies,key=lambda b:(b.hp,b.id));near=min(targets,key=lambda b:distance(a.pos,b.pos))
    if a.has('Webbed') and attempt(gx.escape_web,e,a):return True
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
