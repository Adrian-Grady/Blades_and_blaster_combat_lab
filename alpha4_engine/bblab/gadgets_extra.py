"""Explicit catalogue gadgets with legal equipped slots and remaining uses.
Undefined throwing distances are supplied by the scenario, not invented defaults.
"""
from .gear import CATALOGUE
from .model import IllegalAction,Damage
from .board import distance
from .geometry import circle_intersects
from .progression import pay
DATA={x['name']:x for x in CATALOGUE['gadgets']}
SUPPORTED={'Flamethrower','Macro-Missile Launcher','Micro-Missile Launcher','Grappling Hook','Web Launcher','Ionic Pulsar','Carbonite Capsule','Smoke Projector','Enhanced Sensor Suite','Jetpack','Breaching Charge','Quick-Seal Paste'}
USES={'Flamethrower':2,'Macro-Missile Launcher':1,'Micro-Missile Launcher':1,'Grappling Hook':5,'Web Launcher':1,'Ionic Pulsar':1,'Carbonite Capsule':1,'Smoke Projector':2,'Enhanced Sensor Suite':1,'Jetpack':1,'Breaching Charge':1,'Quick-Seal Paste':1}

def equip(a,names,capacity):
    if len(names)!=len(set(names)) or not set(names)<=SUPPORTED or sum(DATA[n]['slots'] for n in names)>capacity:raise IllegalAction('invalid or unsupported gadget configuration')
    if a.parent_class not in ('Agent','Bounty Hunter','Trooper') and a.subclass not in ('Operative','Sniper','Powertech','Mercenary','Commando','Vanguard'):raise IllegalAction('not gadget proficient')
    a.gadgets=tuple(names)
    for name in names:
        key='gadget:'+name;a.resources[key]=USES[name];a.resource_max[key]=USES[name]

def dc(a):return 8+a.pb+a.mod('int' if a.subclass=='Operative' or a.parent_class=='Agent' else 'dex')

def begin_use(e,a,name):
    if a.has('Jammed') or name not in a.gadgets or a.resources.get('gadget:'+name,0)<=0:raise IllegalAction('gadget unavailable')
    timing='action' if DATA[name]['actionType']=='Action' else 'bonus'
    sequence=a.subclass=='Operative' and a.uses.get('gadget_first') and a.uses['gadget_first']!=name and 'sequence' not in a.style_used
    if sequence:
        if timing=='action':e.spend(a,'bonus')
        else:e.require_turn(a)
        a.style_used.add('sequence')
    else:e.spend(a,timing)
    pay(a,e,'gadget:'+name,1)
    if a.subclass=='Operative' and not a.uses.get('gadget_first'):a.uses['gadget_first']=name
    if 'powertech-t1-b' in a.build_talents:e.effect(a,'Gadget guard')
    e.emit('ability',a,name=name)

def cast(e,a,name,point=None,target=None,*,undefined_range=None):
    from .enemy_actions import purge_interrupt
    from . import faction_abilities as fa
    if name not in SUPPORTED:raise IllegalAction('unsupported gadget')
    if name=='Enhanced Sensor Suite':
        begin_use(e,a,name)
        if fa.vornskyr_interrupt(e,a):return
        e.effect(a,'Enhanced Sensor Suite',a,300,'start');return
    if name=='Jetpack':
        begin_use(e,a,name)
        if fa.vornskyr_interrupt(e,a):return
        a.move_left+=45;a.safe_move=max(a.safe_move,45);return
    if name=='Quick-Seal Paste':
        from .board import Terrain
        if point is None or distance(a.pos,point)>5 or not e.board.passable(point):raise IllegalAction('invalid paste cell')
        begin_use(e,a,name)
        if fa.vornskyr_interrupt(e,a):return
        e.board.terrain.append(Terrain(f'paste:{a.id}:{a.turn}',frozenset({(point[0],point[1])}),30,2,False,True));return
    if name=='Breaching Charge':
        from .geometry import directional_intersects
        if point is None or distance(a.pos,point)>5:raise IllegalAction('invalid breach point')
        begin_use(e,a,name)
        if fa.vornskyr_interrupt(e,a):return
        n=Damage(2,6).roll(e.dice)
        for t in list(e.board.terrain):
            if any(distance(point,(x,y,t.base_z))<=5 for x,y in t.cells):e.damage_terrain(a,t,max(n,30),explosive=True)
        for b in list(e.actors.values()):
            if b.active and b.id!=a.id and directional_intersects(a.pos,point,b.pos,20,'cone',b.size) and e.board.visible(a.pos,b.pos):
                ok=e.save(b,'dex',dc(a)+e.gadget_dc_bonus(a,b),e.board.cover(point,b.pos))
                e.hurt(b,n//2 if ok else n,a,kind='gadget')
        purge_interrupt(e,a);return
    rng={'Flamethrower':60,'Macro-Missile Launcher':60,'Micro-Missile Launcher':60,'Grappling Hook':30,'Ionic Pulsar':30,'Carbonite Capsule':45}.get(name,undefined_range)
    if rng is None:raise IllegalAction('scenario must specify range')
    if name=='Grappling Hook':
        if target is None or not target.active or target.size in ('Huge','Gargantuan') or target.mounted_on:raise IllegalAction('invalid hook target')
        point=target.pos
    if point is None or distance(a.pos,point)>rng+(10 if a.pos[2]-point[2]>=5 else 0) or not e.visible(a,point):raise IllegalAction('invalid gadget target')
    begin_use(e,a,name)
    if fa.vornskyr_interrupt(e,a):return
    if name=='Smoke Projector':
        # 10x10ft square, 6 caster turns. Board stores smoke separately from physical obstacles.
        e.smoke.append((a.id,a.turn+6,point,5,True));purge_interrupt(e,a);return
    if name=='Flamethrower':
        e.fire_zones.append((a.id,a.turn+2,point));purge_interrupt(e,a);return
    if name=='Grappling Hook':
        sizes=['Tiny','Small','Medium','Large','Huge','Gargantuan']
        if not e.save(target,'str',dc(a),adv=sizes.index(target.size)>sizes.index(a.size)):
            for _ in range(3):
                qs=[q for q,c in e.board.neighbors(target.pos) if distance(q,a.pos)<distance(target.pos,a.pos) and not any(x.active and x.pos==q for x in e.actors.values())]
                if not qs:break
                e.move(target,[min(qs,key=lambda p:(distance(p,a.pos),p))],forced=True)
        purge_interrupt(e,a);return
    radius=15 if name in ('Macro-Missile Launcher','Ionic Pulsar') else 10
    damage={'Macro-Missile Launcher':Damage(4,6),'Micro-Missile Launcher':Damage(2,6),'Ionic Pulsar':Damage(3,6),'Carbonite Capsule':Damage(1,8)}.get(name)
    if damage and 'operative-t2-a' in a.build_talents:damage=Damage(damage.count,{4:6,6:8,8:10,10:12}.get(damage.sides,12),damage.flat)
    n=damage.roll(e.dice) if damage else 0
    for b in list(e.actors.values()):
        if not b.active or not circle_intersects(point,b.pos,radius,b.size):continue
        if name=='Ionic Pulsar' and 'Droid' not in b.traits:continue
        if name=='Carbonite Capsule' and b.team==a.team:continue # source says enemies
        stat='str' if name in ('Web Launcher','Carbonite Capsule') else 'con' if name=='Ionic Pulsar' else 'dex'
        ok=e.save(b,stat,dc(a)+e.gadget_dc_bonus(a,b),e.board.cover(point,b.pos),dis='powertech-t3-b' in a.build_talents and b.team!=a.team)
        if n:e.hurt(b,n if name=='Carbonite Capsule' else n//2 if ok and 'Missile' in name else 0 if ok else n,a,kind='gadget')
        if not ok and b.active and name in ('Web Launcher','Carbonite Capsule'):
            effect='Webbed' if name=='Web Launcher' else 'Frozen';e.effect(b,effect,b,100000 if name=='Web Launcher' else 2,'end',a)
            if name=='Web Launcher':b.uses['web_dc']=dc(a)
    if name.endswith('Missile Launcher'):
        for t in e.board.terrain:
            if any(circle_intersects(point,(x,y,t.base_z),radius) for x,y in t.cells):e.damage_terrain(a,t,n,explosive=True)
    purge_interrupt(e,a)

def escape_web(e,a):
    if not a.has('Webbed'):raise IllegalAction('not webbed')
    e.spend(a,'action') # source does not specify cost; explicit lab convention
    if e.save(a,'str',a.uses['web_dc']):a.effects.pop('Webbed');a.move_left=max(0,a.speed-a.moved)

def fire_contact(e,a,point,old=None):
    for uid,expiry,p in e.fire_zones:
        caster=e.actors[uid]
        if a.team!=caster.team and caster.turn<expiry and circle_intersects(p,point,5,a.size) and (old is None or not circle_intersects(p,old,5,a.size)):e.hurt(a,Damage(3,6).roll(e.dice),caster,kind='gadget')
