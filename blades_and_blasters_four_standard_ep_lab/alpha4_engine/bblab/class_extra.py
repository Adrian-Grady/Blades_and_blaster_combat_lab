"""Explicit class commands and selected talent-aware resource costs."""
from .model import IllegalAction,Damage
from .geometry import directional_intersects,circle_intersects
from .board import distance
from .progression import pay

def ward(e,a,name):
    if name=='Agile Ward':
        if a.subclass!='Sentinel' or a.moved<20 or a.resources.get('Focus',0)<10:raise IllegalAction('Agile Ward unavailable')
        e.spend(a,'bonus');pay(a,e,'Focus',10)
    elif name=='Defensive Ward':
        if a.subclass!='Guardian':raise IllegalAction('Defensive Ward unavailable')
        e.spend(a,'action')
    elif name=='Saber Ward':
        if a.level<2 or (a.parent_class!='Jedi Consular' and a.subclass not in ('Sage','Shadow')):raise IllegalAction('Saber Ward unavailable')
        e.spend(a,'action')
    else:raise IllegalAction('unknown ward')
    e.effect(a,name);e.emit('ability',a,name=name)

def sonic_shot(e,a,point,overcharge=False):
    if a.subclass!='Commando' or not a.attacks_left or distance(a.pos,point)==0 or 'Sonic Shot' not in a.selected_class_abilities:raise IllegalAction('Sonic Shot unavailable')
    # The shot modifies one attack, rather than granting another action.
    cost=ec_cost(a,4 if overcharge else 2,overcharge)
    if a.resources.get('EC',0)<cost:raise IllegalAction('insufficient EC')
    e.spend(a,'attack');pay(a,e,'EC',cost);record_ec(a,overcharge)
    for b in list(e.actors.values()):
        if b.id==a.id or not b.active or not directional_intersects(a.pos,point,b.pos,15,'cone',b.size) or not e.visible(a,b.pos):continue
        if not e.save(b,'str',8+a.pb+a.dex,e.board.cover(a.pos,b.pos)):
            e.push(b,a.pos,10)
            if overcharge:e.effect(b,'Slowed',a,1,'start',a)
    e.emit('ability',a,name='Sonic Shot')

def ec_cost(a,n,overcharge):
    if overcharge and 'commando-t3-a' in a.build_talents and 'first_overcharge' not in a.style_used:return max(2,n-2)
    if not overcharge and 'commando-t1-a' in a.build_talents and 'first_ec' not in a.style_used:return max(1,n-1)
    return n

def record_ec(a,overcharge):a.style_used.add('first_overcharge' if overcharge else 'first_ec')

def vent(e,a):
    if a.subclass!='Mercenary' or a.resources.get('vent',0)<1:raise IllegalAction('Emergency Vent unavailable')
    e.spend(a,'action');pay(a,e,'vent',1);a.resources['Heat']=max(0,a.resources['Heat']-50)
    if a.resources['Heat']<=50:a.effects.pop('Overheated',None)
    a.effects.pop('Overdrive',None);n=Damage(4 if a.level>=10 else 2,6).roll(e.dice)
    for b in list(e.actors.values()):
        if b.id!=a.id and b.active and (a.level<10 or b.team!=a.team) and circle_intersects(a.pos,b.pos,10,b.size):e.hurt(b,n,a,kind='area')
    e.emit('ability',a,name='Emergency Vent')

def dash_disengage(e,a):
    if 'sentinel-t2-a' not in a.build_talents:raise IllegalAction('talent not selected')
    e.dash(a,'bonus');a.disengaged=True

def heal_harpoon(e,a,b,redistribution=False):
    if a.subclass!='Vanguard' or 'Harpoon' not in a.selected_class_abilities or not b.active or b.team==a.team or distance(a.pos,b.pos)>30 or not e.visible(a,b.pos):raise IllegalAction('Harpoon unavailable')
    if a.resources.get('EC',0)<2:raise IllegalAction('insufficient EC')
    if redistribution:
        e.require_turn(a)
        if a.level<5 or not a.attacked_targets or 'redistribution' in a.style_used:raise IllegalAction('Power Redistribution unavailable')
        a.style_used.add('redistribution')
    else:e.spend(a,'action')
    pay(a,e,'EC',2)
    if not e.save(b,'str',8+a.pb+a.mod('str')) and not b.mounted_on:
        for _ in range(6):
            if distance(a.pos,b.pos)<=5:break
            qs=[q for q,c in e.board.neighbors(b.pos) if distance(q,a.pos)<distance(b.pos,a.pos) and not any(x.active and x.pos==q for x in e.actors.values())]
            if not qs:break
            old=b.pos;e.move(b,[min(qs,key=lambda q:distance(q,a.pos))],forced=True)
            if old==b.pos:break
    if 'vanguard-t1-b' in a.build_talents:e.effect(b,'Suppressed',a)
    e.emit('ability',a,name='Harpoon')
