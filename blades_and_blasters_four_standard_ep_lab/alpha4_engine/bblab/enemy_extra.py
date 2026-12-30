"""Source-backed enemy commands. Explicit tactical choices; no automatic prose parsing."""
from dataclasses import replace
from .model import IllegalAction,Damage,Weapon
from .board import distance

def aim(e,a):
    if a.name!='Clone Sharpshooter' or a.moved:raise IllegalAction('Aim unavailable')
    e.spend(a,'bonus');e.effect(a,'Sharpshooter Aim',a,1,'end');e.emit('ability',a,name='Aim')

def observation(e,a,b):
    specs={'Imperial Probe Droid':('Targeting Feed','action',False),'Rebel Pathfinder':('Forward Observation','bonus',True)}
    if a.name not in specs or b.team==a.team or not b.active or distance(a.pos,b.pos)>120 or not e.visible(a,b.pos):raise IllegalAction('invalid observation')
    name,timing,limited=specs[a.name]
    if limited and a.uses.get(name):raise IllegalAction('observation spent')
    e.spend(a,timing);a.uses[name]=1;e.effect(b,name+':'+a.id,a,1,'start',a);e.emit('ability',a,name=name,target=b.id)

def observation_bonus(e,a,b,w):
    for key,eff in list(b.effects.items()):
        if not key.startswith(('Targeting Feed:','Forward Observation:')):continue
        source=e.actors[eff.source]
        if source.team!=a.team or source.id==a.id:continue
        if key.startswith('Targeting Feed:') and 'Vehicle' not in a.traits:continue
        if key.startswith('Forward Observation:') and (not w.ranged or not a.name.startswith('Rebel')):continue
        b.effects.pop(key);return 2
    return 0

def crush(e,a,t):
    if a.name!='TX-225 Occupier' or t.state>=2 or t.threshold is None or t.threshold>=50 or not any(distance(a.pos,(x,y,t.base_z))<=5 for x,y in t.cells):raise IllegalAction('invalid obstacle')
    e.spend(a,'action');t.state+=1;e.metrics['terrain_stages']+=1;e.emit('terrain_changed',a,terrain=t.id,state=t.state);e.emit('ability',a,name='Crush Obstacle')

def reposition(e,a,orders):
    specs={'Rebel Cell Commander':(2,10,'Fall Back!'),'Rebel SpecForce Operative: Commander':(1,20,'Tactical Repositioning')}
    if a.name not in specs:raise IllegalAction('no reposition ability')
    limit,budget,name=specs[a.name]
    if not 1<=len(orders)<=limit or len({b.id for b,p in orders})!=len(orders):raise IllegalAction('invalid orders')
    for b,path in orders:
        if b.team!=a.team or b.id==a.id or not b.name.startswith('Rebel') or ('SpecForce' in a.name and 'SpecForce' not in b.name) or distance(a.pos,b.pos)>60 or not e.can_react(b):raise IllegalAction('invalid ally')
        paths=e.board.reachable(b.pos,budget,{x.pos for x in e.actors.values() if not x.dead and x.id!=b.id})
        if not path or tuple(path)!=paths.get(path[-1]):raise IllegalAction('invalid movement path')
    e.spend(a,'bonus')
    for b,path in orders:e.react(b);e.free_move(b,path,budget)
    e.emit('ability',a,name=name)

def auxiliary(e,a,b):
    if a.name!='AT-ST' or b.id in a.attacked_targets:raise IllegalAction('auxiliary must target a different creature')
    return e.attack(a,b,Weapon('Auxiliary Blaster',6,Damage(1,8,3),60,240),mode='bonus')

def thermal(e,a,point):
    if a.name not in ('Clone Trooper','ARC Trooper') or distance(a.pos,point)>30 or not e.visible(a,point):raise IllegalAction('invalid Thermal Detonator')
    limit=1 if a.name=='Clone Trooper' else 2 if a.uses.get('mission_loadout')=='Demolitions' else 0
    if a.uses.get('thermal',0)>=limit:raise IllegalAction('no Thermal Detonators')
    e.spend(a,'action');a.uses['thermal']=a.uses.get('thermal',0)+1
    e.delayed_blasts.append((a.id,a.turn+1,e.round+1,point));e.emit('ability',a,name='Thermal Detonator',point=point)

def resolve_thermal(e,a=None):
    from .geometry import circle_intersects
    for event in e.delayed_blasts[:]:
        uid,turn,round_,p=event;owner=e.actors[uid]
        if not ((a is owner and a.turn>=turn) or (a is None and owner.dead and e.round>=round_)):continue
        e.delayed_blasts.remove(event);n=Damage(4,6).roll(e.dice)
        # Stat block specifies no saving throw. Do not substitute the purchased grenade's rules.
        for b in list(e.actors.values()):
            if not b.dead and circle_intersects(p,b.pos,10,b.size):e.hurt(b,n,owner,kind='area')
        for t in e.board.terrain:
            if any(circle_intersects(p,(x,y,t.base_z),10) for x,y in t.cells):e.damage_terrain(owner,t,n,explosive=True)
        e.emit('detonation',owner,point=p,damage=n)

def dodge(e,a,b,w,total,cover,natural):
    if b.name!='BX Commando Droid' or natural==20 or not e.can_react(b) or total>=b.effective_ac+cover+3:return False
    e.react(b);e.emit('ability',b,name='Dodge')
    # The optional step is resolved after the attack; this policy takes it only if safer.
    candidates=[q for q,c in e.board.neighbors(b.pos) if not any(x.active and x.pos==q for x in e.actors.values()) and e.board.cover(a.pos,q)>e.board.cover(a.pos,b.pos)]
    if candidates:e.free_move(b,[sorted(candidates)[0]],5,avoid_oa=False)
    return True
