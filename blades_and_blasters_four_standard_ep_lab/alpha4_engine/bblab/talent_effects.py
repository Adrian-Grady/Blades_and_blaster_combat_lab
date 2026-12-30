"""Combat talent hooks. Explicit selections only; no implicit tier unlocks."""
from .model import Damage
from .board import distance

SUPPORTED={
'sentinel-t1-a','sentinel-t1-b','sentinel-t2-a','sentinel-t2-b','sentinel-t3-a','sentinel-t3-b','sentinel-t4-b',
'guardian-t1-a','guardian-t1-b','guardian-t2-b','guardian-t3-b','guardian-t4-b',
'sage-t1-a','sage-t2-b','sage-t3-a','sage-t4-a','shadow-t1-b',
'commando-t1-a','commando-t2-a','commando-t3-a','commando-t4-a',
'vanguard-t1-a','vanguard-t1-b','vanguard-t2-a','vanguard-t2-b','vanguard-t4-a',
'gunslinger-t1-a','gunslinger-t1-b','gunslinger-t2-b','gunslinger-t3-b','gunslinger-t4-a','gunslinger-t4-b',
'operative-t2-a','sniper-t1-b','sniper-t2-b','sniper-t3-b','sniper-t4-b',
'powertech-t1-a','powertech-t1-b','powertech-t3-b','mercenary-t1-a','mercenary-t2-a','mercenary-t3-a','mercenary-t4-a',
'marauder-t1-a','marauder-t2-a','marauder-t4-b','juggernaut-t1-a','juggernaut-t1-b','juggernaut-t2-a','juggernaut-t2-b','juggernaut-t3-a',
'alchemist-t1-b','alchemist-t2-b','alchemist-t3-b','alchemist-t4-a','sorcerer-t1-a','sorcerer-t1-b'}

def begin(e,a):
    a.uses.pop('sentinel_move_ac',None)
    if 'alchemist-t4-a' in a.build_talents and a.active:e.heal(a,Damage(2,8).roll(e.dice),a)

def end(e,a):
    if 'sentinel-t2-b' in a.build_talents and a.moved>=30:e.effect(a,'Sentinel dex bonus',a)
    if 'sentinel-t4-b' in a.build_talents:a.uses['sentinel_move_ac']=a.moved//20

def before_attack(e,a,b,w,first):
    t=a.build_talents;saber='saber' in w.name.lower();reaction=e.current!=a.id
    bonus=2*int('shadow-t1-b' in t and saber and a.resources.get('Impulse',0)>a.resources.get('Focus',0))
    if 'gunslinger-t4-b' in t and not first:bonus+=2
    if 'gunslinger-t4-a' in t and reaction:bonus+=2
    if a.has('Guardian accuracy'):bonus+=2
    dis=any(key.startswith('Guardian challenge:') and eff.source!=b.id for key,eff in a.effects.items())
    adv='sniper-t3-b' in t and any(b.has(x) for x in ('Suppressed','Pinned','Burdened','Tethered','Immobilized','Frozen','Webbed'))
    if saber and 'sentinel-t3-b' in t and e.current==a.id:
        a.uses['sentinel_attacks']=a.uses.get('sentinel_attacks',0)+1
        if a.uses['sentinel_attacks']>=2:e.effect(a,'Sentinel dex bonus',a)
    return bonus,adv,dis

def damage(e,a,b,w,crit,first,damage):
    t=a.build_talents;reaction=e.current!=a.id;saber='saber' in w.name.lower()
    if 'gunslinger-t1-b' in t and not reaction and b.id not in e.acted_this_round:damage+=Damage(1,6).roll(e.dice,crit)
    if 'gunslinger-t2-b' in t and not first:damage+=2
    if 'gunslinger-t3-b' in t and a.uses.get('first_hit_round')!=e.round:
        a.uses['first_hit_round']=e.round;damage+=Damage(1,8).roll(e.dice,crit)
    if 'gunslinger-t4-a' in t and reaction:damage+=2
    if 'marauder-t4-b' in t and saber and a.has('Channel Hatred'):damage+=sum(distance(a.pos,x.pos)<=10 for x in e.enemies(a))
    if 'juggernaut-t1-b' in t:damage+=a.uses.get('juggernaut_damage',0)
    if a.owner and 'alchemist-t2-b' in e.actors[a.owner].build_talents:damage+=Damage(1,6).roll(e.dice)
    return damage

def after_hit(e,a,b,w,crit):
    t=a.build_talents;saber='saber' in w.name.lower()
    if saber and 'sentinel-t1-b' in t:e.effect(b,'No Reactions',a,1,'start',a)
    if saber and 'sentinel-t3-a' in t and e.current==a.id:a.move_left+=5
    if saber and 'guardian-t2-b' in t:e.effect(b,'Guardian challenge:'+a.id,a,1,'start',a)
    if 'sniper-t2-b' in t:e.effect(b,'Suppressed',a)
    if 'gunslinger-t1-a' in t and e.current!=a.id and e.current==b.id:
        b.bonus_left=0;e.effect(b,'No Reactions',b,0,'end',a)
    if crit and 'commando-t2-a' in t:a.resources['EC']=min(a.resource_max.get('EC',2*a.level),a.resources.get('EC',0)+1)
    if 'commando-t4-a' in t and not a.ability_attack and 'ec_on_hit' not in a.style_used:
        a.style_used.add('ec_on_hit');a.resources['EC']=min(a.resource_max.get('EC',2*a.level),a.resources.get('EC',0)+1)
    if 'vanguard-t2-b' in t:
        sizes=['Tiny','Small','Medium','Large','Huge','Gargantuan']
        if b.active and sizes.index(b.size)<=sizes.index(a.size)+2:e.push(b,a.pos,5)
    if 'Rage' in b.resources and 'juggernaut-t2-b' in b.build_talents:b.resources['Rage']=min(8*b.scores['con'],b.resources['Rage']+5)

def on_kill(e,a,b):
    t=a.build_talents
    if 'marauder-t1-a' in t:a.resources['Rage']=min(8*a.scores['con'],a.resources.get('Rage',0)+15)
    if 'marauder-t2-a' in t:e.effect(a,'Marauder critical',a,2,'start')

def incoming(e,b,amount,source,kind):
    t=b.build_talents
    if 'vanguard-t4-a' in t and b.shields and not (kind in b.resistances or b.has('Vanguard shield recovery')):amount//=2
    if b.has('Vanguard shield recovery'):amount//=2
    if 'vanguard-t2-a' in t and source and source.team!=b.team and 0<b.shields<=amount and not b.has('Vanguard shield recovery'):
        amount=b.shields+(amount-b.shields)//2;e.effect(b,'Vanguard shield recovery',b)
    if 'juggernaut-t1-a' in t and b.uses.get('juggernaut_reduced')!=(e.current,e.actors[e.current].turn if e.current in e.actors else e.round):
        b.uses['juggernaut_reduced']=(e.current,e.actors[e.current].turn if e.current in e.actors else e.round);amount=max(0,amount-e.dice.roll(6))
    if 'juggernaut-t2-a' in t and b.has('Channel Hatred') and kind in ('area','gadget'):amount=max(0,amount-e.dice.roll(6))
    if b.has('Gadget guard'):amount=max(0,amount-b.pb);b.effects.pop('Gadget guard')
    if amount>0 and 'juggernaut-t1-b' in t:b.uses['juggernaut_damage']=b.uses.get('juggernaut_damage',0)+1;e.effect(b,'Juggernaut damage expiry',b,1,'end')
    return amount

def force_used(e,a):
    if 'guardian-t3-b' in a.build_talents:
        for b in e.allies(a):
            if b.active and distance(a.pos,b.pos)<=15:e.effect(b,'Guardian DC',a,1,'start',a)

def deflected(e,b):
    if 'guardian-t1-b' in b.build_talents and e.dice.roll(20)+b.mod('wis')-2*b.exhaustion>=14:
        for a in e.allies(b):
            if a.active and distance(a.pos,b.pos)<=15:e.effect(a,'Guardian accuracy',b,1,'start',b)
