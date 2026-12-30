"""Pregen companion profiles. Movement and Horror attack modifier use declared GM conventions.
Companions act when commanded, not on independent initiative slots.
"""
from .model import Actor,Weapon,Damage,IllegalAction
from .board import distance

def spawn(owner,board,occupied):
    if owner.subclass not in ('Alchemist','Powertech') or owner.level!=5:return None
    point=next((q for q,_ in board.neighbors(owner.pos) if q not in occupied),None)
    if point is None:raise IllegalAction('no space for companion')
    if owner.subclass=='Powertech':
        return Actor(owner.id+':companion','Pip',owner.team,point,22,14+2*int('powertech-t1-a' in owner.build_talents or not owner.parent_class),30,dict(str=8,dex=18,con=10,int=16,wis=12,cha=10),(),frozenset({'Droid','Companion'}),size='Tiny',owner=owner.id,level=5)
    return Actor(owner.id+':companion','Mote',owner.team,point,33,12,30+10*int('alchemist-t1-b' in owner.build_talents),dict(str=16,dex=14,con=16,int=8,wis=6,cha=10),(Weapon('Rending Claws',6,Damage(1,10),5,ranged=False,electronic=False),Weapon('Grasping Tendrils',6,Damage(1,8),20,20,electronic=False)),frozenset({'Companion'}),owner=owner.id,level=5,attacks=2 if 'alchemist-t3-b' in owner.build_talents else 1)

def add(actors,board):
    for owner in list(actors):
        if owner.team!='pc' or owner.owner or not owner.active:continue
        x=spawn(owner,board,{a.pos for a in actors})
        if x:actors.append(x)
    return actors

def command(e,owner,policy,goal=None):
    c=next((a for a in e.allies(owner) if a.owner==owner.id and a.active),None)
    if not c or owner.subclass not in ('Alchemist','Powertech') or c.has('Jammed'):raise IllegalAction('companion unavailable')
    e.spend(owner,'bonus');e.emit('ability',owner,name='Command Companion',target=c.id)
    # The command defines the companion's local turn; not a bonus independent initiative.
    current=e.current
    try:
        if e.begin(c):
            if c.weapons:policy.turn(e,c,goal)
            elif goal:policy.relocate(e,c,goal)
        e.end(c)
    finally:e.current=current
    return c
