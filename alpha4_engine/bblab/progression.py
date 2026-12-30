"""Source-specific resources and selected Level 5 features. Policies are optional callers.
Only the named effects here are supported; no prose-to-mechanics guessing.
"""
from dataclasses import replace
from .model import Damage, Weapon, IllegalAction
from .board import distance

KNIGHTS={'Sentinel','Guardian'}; CONSULARS={'Sage','Shadow'}; SITH={'Marauder','Juggernaut'}; INQUISITORS={'Alchemist','Sorcerer'}

def initialize(a):
    s=a.subclass
    if s in KNIGHTS:a.resources.update(FP=a.level,Focus=0)
    if s in CONSULARS|INQUISITORS:a.resources['FP']=2*a.level
    if s=='Sage':a.resources['Balance']=50
    if s=='Shadow':a.resources.update(Focus=5,Impulse=5)
    if s in SITH:a.resources.update(FP=a.level,Rage=0,Hatred=(a.level-1)//2)
    if s in ('Commando','Vanguard'):a.resources.update(EC=2*a.level,surge=1)
    if s in ('Scoundrel','Gunslinger'):a.resources['Energy']=100
    if s=='Mercenary':a.resources.update(Heat=0,vent=2)
    if s=='Operative':a.resources.update(arc=2,cloak=2,web=1)
    if s in ('Powertech','Mercenary'):a.resources.update(missile=1,web=1,jetpack=3)
    a.resource_max=dict(a.resources)
    return a

def pay(a,e,key,n):
    if n<0 or a.resources.get(key,0)<n:raise IllegalAction('insufficient '+key)
    a.resources[key]-=n;e.metrics['resource:'+key]+=n
    if a.subclass=='Shadow' and key in ('Focus','Impulse'):
        other='Impulse' if key=='Focus' else 'Focus';a.resources[other]+=n
    if a.subclass=='Sage' and key=='FP':a.resources['Balance']=max(0,a.resources['Balance']-5*n)
    if key=='FP' and n and a.stance=='Niman':a.effects.pop('Niman range',None);e.effect(a,'Niman accuracy',a,1,'end')

def fp_cost(a,n):
    if a.subclass=='Sage':
        balance=a.resources.get('Balance',50)
        if balance<15:raise IllegalAction('Balance prevents Force use')
        if balance<30:n*=2
    if a.subclass=='Shadow' and not a.resources.get('Focus',0):raise IllegalAction('no Focus')
    return n

def convert_focus(e,a):
    e.require_turn(a)
    if a.subclass not in KNIGHTS or a.resources.get('FP',0)>=a.level:raise IllegalAction('cannot exchange Focus')
    pay(a,e,'Focus',20);a.resources['FP']+=1;e.emit('ability',a,name='Focus exchange')

def begin(e,a):
    r=a.resources
    if 'Energy' in r:r['Energy']=min(100,r['Energy']+10)
    if 'Heat' in r:
        r['Heat']=max(0,r['Heat']-(10 if 'mercenary-t3-a' in a.build_talents and r['Heat']>80 else 5))
        if r['Heat']<=50:a.effects.pop('Overheated',None)
        threshold=10 if 'mercenary-t2-a' in a.build_talents else 0
        if r['Heat']>80+threshold:e.hurt(a,Damage(2 if r['Heat']>90+threshold else 1,8).roll(e.dice),a,kind='heat')
    if a.subclass=='Sage' and 45<=r.get('Balance',-1)<=55:
        r['FP']=min(a.level*2,r['FP']+1+int('sage-t1-a' in a.build_talents))
        if a.level>=7:e.heal(a,e.dice.roll(8),a)
    if a.subclass=='Shadow' and r.get('Focus')==r.get('Impulse'):a.move_left+=10
    if a.subclass=='Sage' and a.level>=5:a.attacks=2 if r.get('Balance',50)<40 else 1
    if a.subclass=='Marauder' and a.level>=3:a.attacks=2 if a.has('Channel Hatred') else 1
    if a.subclass in CONSULARS and a.level>=18 and (a.active or not a.uses.get('consular_revived')):
        if not a.active:a.uses['consular_revived']=1
        e.heal(a,a.level,a)

def end(e,a):
    if 'Rage' in a.resources:
        a.resources['Rage']=max(0,a.resources['Rage']-10)
        if a.has('Channel Hatred'):
            if not a.attacked_targets and not a.took_damage:
                if a.level<10 or a.uses.get('hatred_idle'):a.effects.pop('Channel Hatred',None)
                else:a.uses['hatred_idle']=1
            else:a.uses.pop('hatred_idle',None)
    if a.subclass=='Guardian' and ('guardian-t1-a' in a.build_talents or not a.parent_class and a.level==5) and a.moved==0 and a.active and a.action_left+a.attacks_left+a.bonus_left>=0 and not a.has('Stunned') and not (a.surprised and e.round==1):e.effect(a,'Defensive Ward')

def attack_bonus(a,w):
    if a.subclass!='Sage' or 'saber' not in w.name.lower():return 0
    balance=a.resources.get('Balance',50);return 3 if balance<15 else 2 if balance<30 else 0

def hit_damage(e,a,w,crit,damage):
    saber='saber' in w.name.lower();r=a.resources
    if a.subclass=='Sage' and saber:
        bal=r['Balance']
        if 30<=bal<=44:damage+=Damage(1,6 if 'sage-t2-b' in a.build_talents else 4).roll(e.dice,crit)
        if bal<15:damage+=3
        r['Balance']=min(100,bal+10)
    if saber and 'Rage' in r:r['Rage']=min(8*a.scores['con'],r['Rage']+20+5*int(a.level>=10))
    if 'Energy' in r and not a.ability_attack:r['Energy']=min(100,r['Energy']+10)
    return damage

def channel(e,a):
    if a.subclass not in SITH or a.has('Channel Hatred'):raise IllegalAction('Channel Hatred unavailable')
    if a.resources.get('Hatred',0)<1:raise IllegalAction('no charges')
    e.spend(a,'bonus');pay(a,e,'Hatred',1);e.effect(a,'Channel Hatred',a,10,'start')
    if a.subclass=='Marauder':a.resources['Rage']=min(8*a.scores['con'],a.resources['Rage']+40);a.attacks=2
    e.emit('ability',a,name='Channel Hatred')

def shield_charge(e,a,overcharge=False):
    e.require_turn(a)
    if a.subclass!='Vanguard':raise IllegalAction('not Vanguard')
    n=4 if overcharge else 2
    if a.resources.get('EC',0)<n:raise IllegalAction('insufficient EC')
    e.spend(a,'action');pay(a,e,'EC',n);a.shields=min(10*a.level,a.shields+5*n+5*int(a.level>=7)+10*int(a.level>=9)+10*int(a.level>=13));e.emit('ability',a,name='Shield Charge')

def shadow_shift(e,a,name):
    if a.subclass!='Shadow':raise IllegalAction('not Shadow')
    if name=='Explosive Movement':
        if not a.resources.get('Impulse',0):raise IllegalAction('no Impulse')
        e.spend(a,'bonus');pay(a,e,'Impulse',1);a.move_left+=30
    elif name=='Driven Strike':
        e.require_turn(a)
        if a.has('Driven Strike'):raise IllegalAction('already prepared')
        pay(a,e,'Impulse',1);e.effect(a,'Driven Strike',a,1,'end')
    else:raise IllegalAction(name)
    e.emit('ability',a,name=name)
