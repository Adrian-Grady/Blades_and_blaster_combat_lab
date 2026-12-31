"""Selected pregen combat actions. Explicit selection, cost, and timing; unsupported abilities are rejected.
Unspecified DC conventions use pregen reference (Gadget INT for Operative; DEX for BH).
"""
from dataclasses import replace
from .model import Damage,Weapon,IllegalAction
from .board import distance
from .geometry import circle_intersects
from .progression import pay,fp_cost,KNIGHTS,CONSULARS,SITH,INQUISITORS,channel,shield_charge,shadow_shift,convert_focus

FORCE={
 'Sentinel':{'Saber Throw','Force Healing'},'Guardian':{'Saber Throw','Force Healing','Force Shove'},
 'Sage':{'Saber Throw','Force Healing','Force Shove','Force Stasis'},'Shadow':{'Saber Throw','Induce Sleep'},
 'Marauder':{'Saber Throw','Force Lightning','Dread Mark'},'Juggernaut':{'Saber Throw','Force Choke','Dread Mark'},
 'Alchemist':{'Force Lightning','Drain Life','Warp Flesh','Dark Infusion'},'Sorcerer':{'Force Lightning','Drain Life','Dread Mark','Force Scream'}}

def force_mod(a):return a.mod('wis' if a.subclass in KNIGHTS|CONSULARS or a.parent_class in ('Jedi Knight','Jedi Consular') else 'str' if a.subclass in SITH or a.parent_class=='Sith Warrior' else 'cha')+a.pb

def force_stats(a):
    m=force_mod(a);bal=a.resources.get('Balance',50);reck=a.uses.get('recklessness',0);passion=a.uses.get('passion',0)
    b=3 if bal>=86 else 2 if bal>=71 else 0
    return m+b+2*reck+passion,8+m+b+reck+passion+2*int(a.has('Guardian DC'))

def legal_target(e,a,b,rng,ally=False):
    if b.dead or (not ally and not b.active) or (b.team==a.team)!=ally:raise IllegalAction('invalid target')
    if distance(a.pos,b.pos)>rng or not e.visible(a,b.pos):raise IllegalAction('target out of range or sight')

def ready_force(e,a,name,b,cost,timing,rng,ally=False,overcharge=0):
    if a.known_force is not None:
        from .force_extra import known
        if not known(a,name) or name not in set.union(*FORCE.values()):raise IllegalAction('not selected or not supported')
    elif name not in FORCE.get(a.subclass,set()):raise IllegalAction('not selected or not supported')
    if a.subclass=='Sage' and a.resources.get('Balance',0)>=86:rng*=2
    if 'sorcerer-t1-b' in a.build_talents:rng+=15
    if a.has('Niman range'):rng+=10
    if rng>5 and a.pos[2]-b.pos[2]>=5:rng+=10
    legal_target(e,a,b,rng,ally)
    n=fp_cost(a,cost+overcharge)
    if a.resources.get('FP',0)<n:raise IllegalAction('insufficient FP')
    if a.uses.get('synergy_cast'):
        if timing not in ('action','bonus'):raise IllegalAction('Attack-timed Force abilities not supported through Synergy')
        e.require_turn(a)
        if not a.uses.get('synergy_credit'):raise IllegalAction('no Synergy trigger')
        a.uses['synergy_credit']=0
    else:
        if timing=='action' and 'sage-t4-a' in a.build_talents and a.bonus_left and not a.action_left:timing='bonus'
        e.spend(a,timing)
    pay(a,e,'FP',n)
    if name in ('Force Stasis','Force Choke','Warp Flesh'):
        e.concentration(a,name);e.effect(a,'Concentration duration',a,2 if name=='Force Stasis' else 10,'start',a)
    e.emit('ability',a,name=name,target=b.id)
    a.effects.pop('Invisible',None)
    return rng

def force(e,a,b,name,*,points=1,overcharge=0,synergy=False):
    if synergy and ((a.subclass=='Sage' and a.resources.get('Balance',50)<40) or a.subclass not in CONSULARS or a.level<5 or not a.uses.get('synergy_credit') or e.current!=a.id):raise IllegalAction('Synergy unavailable')
    a.uses['synergy_cast']=int(synergy)
    prior=e.force_context;e.force_context=True
    try:
        r=_force(e,a,b,name,points=points,overcharge=overcharge)
        e.force_context=prior
        from .enemy_actions import purge_interrupt
        purge_interrupt(e,a)
        from .talent_effects import force_used
        force_used(e,a)
        return r
    finally:a.uses.pop('synergy_cast',None);e.force_context=prior

def _force(e,a,b,name,*,points=1,overcharge=0):
    """Supported combat subset. No implicit support for unknown Force abilities."""
    if overcharge and (a.subclass!='Sorcerer' or not 0<=overcharge<=a.pb or name not in ('Force Lightning','Drain Life')):raise IllegalAction('invalid Power Overcharge')
    prior=e.metrics['hp_damage:'+a.team];atk,dc=force_stats(a);bal=a.resources.get('Balance',50)
    if name=='Force Healing':
        if points<1:raise IllegalAction('positive FP required')
        ready_force(e,a,name,b,points,'action',5,True)
        from . import faction_abilities as fa
        if fa.vornskyr_interrupt(e,a):return 0
        return e.heal(b,Damage(points,4).roll(e.dice),a)
    if name=='Saber Throw':
        w=next((w for w in a.weapons if 'saber' in w.name.lower()),None)
        if not w:raise IllegalAction('no saber')
        rng=ready_force(e,a,name,b,1,'attack',30)
        from . import faction_abilities as fa
        if fa.vornskyr_interrupt(e,a):return None
        thrown=replace(w,normal=rng,long=rng,ranged=True,two_handed=False,damage=replace(w.damage,sides=8 if w.two_handed and w.damage.sides==10 else w.damage.sides))
        r=e.attack(a,b,thrown,mode='free',consume=False)
        if not r.hit:
            others=[x for x in e.enemies(a) if x.id!=b.id and e.positions(a,x,thrown,True)]
            if others:e.attack(a,others[0],thrown,mode='free',consume=False)
        return r
    specs={'Force Shove':(2,'action',30),'Force Stasis':(3,'action',30),'Induce Sleep':(2,'action',10),'Force Choke':(4,'action',30),'Force Lightning':(2,'action',60),'Drain Life':(3,'action',30),'Dread Mark':(2,'bonus',60),'Warp Flesh':(4,'action',30),'Dark Infusion':(3,'bonus',30),'Force Scream':(3,'action',15)}
    if name not in specs:raise IllegalAction('unsupported Force ability')
    cost,timing,rng=specs[name];rng=ready_force(e,a,name,b,cost,timing,rng,name=='Dark Infusion',overcharge)
    from . import faction_abilities as fa
    if fa.vornskyr_interrupt(e,a):return None
    def dmg(n,s,flat=0,crit=False):
        return Damage(n,s,flat).roll(e.dice,crit)+(Damage(overcharge,10,overcharge if ('sorcerer-t1-a' in a.build_talents or not a.parent_class and a.level>=4) else 0).roll(e.dice,crit) if overcharge else 0)+(e.dice.roll(8 if 'sage-t2-b' in a.build_talents else 6) if 56<=bal<=70 else 0)
    if name=='Force Lightning':
        target=b;seen=0
        while target.active:
            natural=e.dice.d20(False,a.has('Blinded'));total=natural+atk+(1 if a.pos[2]-target.pos[2]>=5 else 0)-2*a.exhaustion
            hit=natural==20 or natural!=1 and total>=target.effective_ac+e.board.cover(a.pos,target.pos)
            critical=hit and natural>=(19 if a.subclass=='Sorcerer' and a.uses.get('recklessness',0) else 20)
            e.emit('force_attack',a,target=target.id,natural=natural,total=total,hit=hit,critical=critical)
            if not hit:break
            n=dmg(3,10,2 if a.subclass=='Sorcerer' else 0,critical) if not seen else Damage(3,10,2).roll(e.dice,critical)
            e.hurt(target,n,a,kind='force')
            if target.active and not e.save(target,'dex',dc):e.effect(target,'No Reactions',target,1,'start',a)
            seen+=1
            if not critical or a.subclass!='Sorcerer':break
            others=[x for x in e.enemies(a) if x.id!=target.id and distance(target.pos,x.pos)<=60]
            if not others:break
            target=min(others,key=lambda x:(x.hp,x.id))
    elif name=='Force Shove':
        ok=e.save(b,'str',dc);n=dmg(4,6);e.hurt(b,n//2 if ok else n,a,kind='force')
        if not ok and b.active:e.push(b,a.pos,15)
    elif name=='Drain Life':
        ok=e.save(b,'con',dc);n=dmg(4,8);loss=e.hurt(b,n//2 if ok else n,a,kind='force');e.heal(a,loss//4,a)
        if not ok and b.active:e.effect(b,'Next attack disadvantage',b,1,'end',a)
    elif name=='Force Stasis':
        b.recurring['Force Stasis']=(a.id,dc,b.turn+2)
        if not e.save(b,'str',dc):e.effect(b,'Stunned',b,1,'end',a)
    elif name=='Force Choke':
        if not e.save(b,'con',dc):b.recurring[name]=(a.id,dc,b.turn+10);e.effect(b,'Restrained',b,10,'end',a)
    elif name=='Warp Flesh':
        if not e.save(b,'con',dc):b.recurring[name]=(a.id,dc,b.turn+10);e.effect(b,'Restrained',b,10,'end',a)
    elif name=='Induce Sleep':
        if not e.save(b,'wis',dc):e.effect(b,'Asleep',b,100,'end',a)
    elif name=='Dread Mark':e.effect(b,'Dread Mark:'+a.id,a,10,'start',a)
    elif name=='Dark Infusion':e.effect(b,'Dark Infusion',a,10,'start',a)
    elif name=='Force Scream':
        from .geometry import directional_intersects
        n=Damage(3,8).roll(e.dice)
        for x in list(e.actors.values()):
            if x.id!=a.id and not x.dead and directional_intersects(a.pos,b.pos,x.pos,15,'cone',x.size):
                e.hurt(x,n,a,kind='force')
                if x.active and not e.save(x,'con',dc,e.board.cover(a.pos,x.pos)):e.effect(x,'Frightened',x,1,'end',a)
    if name in ('Force Lightning','Drain Life','Force Shove','Force Scream') and a.subclass in INQUISITORS and a.level>=5 and 'passion' not in a.style_used and e.metrics['hp_damage:'+a.team]>prior:
        a.style_used.add('passion');a.uses['passion']=min(2,a.uses.get('passion',0)+1);e.effect(a,'Passion expiry',a,1,'end')

def recurring_begin(e,a):
    for name,(source,dc,end) in list(a.recurring.items()):
        caster=e.actors[source]
        if a.turn>end or caster.dead:
            a.recurring.pop(name,None);a.effects.pop('Restrained',None);continue
        if name in ('Force Stasis','Force Suspend') and a.turn<=end:
            if not e.save(a,'str',dc):e.effect(a,'Stunned',a,0,'end',caster)
            elif a.has('Stunned') and a.effects['Stunned'].source==source:a.effects.pop('Stunned',None)
        elif name=='Force Choke':
            e.hurt(a,Damage(3,8).roll(e.dice),caster,kind='force')
            if e.save(a,'con',dc):a.recurring.pop(name,None);a.effects.pop('Restrained',None)

def recurring_end(e,a):
    for name,(source,dc,end) in list(a.recurring.items()):
        if name=='Arc Projector' and a.turn==end:
            if e.save(a,'con',dc):a.effects.pop('Stunned',None)
            a.recurring.pop(name,None)
        if name=='Deceive Senses' and e.save(a,'wis',dc):
            a.recurring.pop(name,None);a.effects.pop(a.uses.get('deceive_effect',''),None)
        if name=='Warp Flesh' and e.save(a,'con',dc):a.recurring.pop(name,None);a.effects.pop('Restrained',None)
    if a.has('Dark Infusion') and a.active:e.hurt(a,e.dice.roll(6),a,kind='infusion')

def reckless(e,a):
    e.require_turn(a)
    if a.subclass not in INQUISITORS or 'reckless' in a.style_used:raise IllegalAction('Recklessness unavailable')
    a.style_used.add('reckless');a.uses['recklessness']=a.uses.get('recklessness',0)+1;e.effect(a,'Recklessness expiry',a,1,'end');e.emit('ability',a,name='Recklessness')

def gadget(e,a,name,b=None):
    result=_gadget(e,a,name,b)
    from .enemy_actions import purge_interrupt
    purge_interrupt(e,a)
    return result

def _gadget(e,a,name,b=None):
    s=a.subclass;dc=8+a.pb+a.mod('int' if s=='Operative' else 'dex')
    if a.has('Jammed'):raise IllegalAction('Jammed')
    specs={'Arc Projector':('arc','bonus',15),'Personal Cloak':('cloak','action',0),'Micro-Missile Launcher':('missile','bonus',60),'Targeting Visor':(None,'bonus',None)}
    if name not in specs:raise IllegalAction('not supported')
    allowed={'Operative':{'Arc Projector','Personal Cloak'},'Sniper':{'Targeting Visor'},'Powertech':{'Micro-Missile Launcher'},'Mercenary':{'Micro-Missile Launcher'}}
    if name not in allowed.get(s,set()):raise IllegalAction('not equipped')
    key,timing,rng=specs[name];sequence=s=='Operative' and a.uses.get('gadget_first') and 'sequence' not in a.style_used and a.uses['gadget_first']!=name
    if key and a.resources.get(key,0)<=0:raise IllegalAction('gadget exhausted')
    if b is not None:legal_target(e,a,b,rng if rng is not None else float('inf'))
    if b is None and name!='Personal Cloak':raise IllegalAction('target required')
    if name=='Micro-Missile Launcher':
        e.area(a,b.pos,10,Damage(2,6),dc,'dex',60,timing='bonus',explosive=True,name=name);pay(a,e,key,1);return
    if sequence:
        if timing=='action':e.spend(a,'bonus')
        else:e.require_turn(a)
        a.style_used.add('sequence')
    else:e.spend(a,timing)
    if key:pay(a,e,key,1)
    if s=='Operative' and not a.uses.get('gadget_first'):a.uses['gadget_first']=name
    e.emit('ability',a,name=name,target=b.id if b else None)
    if name=='Arc Projector' and not e.save(b,'con',dc):
        e.effect(b,'Stunned',b,2,'end',a);b.recurring['Arc Projector']=(a.id,dc,b.turn+1)
    elif name=='Personal Cloak':e.effect(a,'Invisible',a,10,'start')
    elif name=='Targeting Visor':a.uses['visor_target']=b.id

def offhand(e,a,b):
    if a.subclass!='Gunslinger':raise IllegalAction('no configured offhand')
    w=next(w for w in a.weapons if w.name=='Blaster Pistol');w=replace(w,name='Offhand pistol',damage=replace(w.damage,flat=a.dex if a.style=='Two-Weapon Fighting' else 0))
    return e.attack(a,b,w,mode='bonus',consume=False)

def full_auto(e,a,b,w,overcharge=False):
    if a.subclass!='Commando' or not w.ranged or not a.attacked_targets or b.id in a.attacked_targets:raise IllegalAction('invalid Full Auto follow-up')
    e.require_turn(a);e.attack_position(a,b,w)
    if 'full_auto' in a.style_used:raise IllegalAction('lab policy supports one follow-up per turn')
    from .class_extra import ec_cost,record_ec
    pay(a,e,'EC',ec_cost(a,4 if overcharge else 2,overcharge));record_ec(a,overcharge);a.style_used.add('full_auto');a.ability_attack=True
    try:return e.attack(a,b,w,mode='free',consume=False,damage_scale=1 if overcharge else .5)
    finally:a.ability_attack=False

def plant(e,a,b,name='Ticklestick'):
    if a.subclass!='Scoundrel' or name not in ('Ticklestick','Kick up the Ass'):raise IllegalAction('unsupported Present')
    legal_target(e,a,b,5)
    if b.present:raise IllegalAction('target already carrying a Present (lab limit)')
    if a.resources.get('Energy',0)<20:raise IllegalAction('insufficient Energy')
    e.spend(a,'attack');pay(a,e,'Energy',20);b.present=(a.id,name);e.emit('ability',a,name=name,target=b.id)

def detonate(e,b):
    if not b.present:return
    uid,name=b.present;b.present=None;a=e.actors[uid];dc=8+a.pb+a.dex
    n=Damage(2,6).roll(e.dice)
    if name=='Ticklestick':
        e.hurt(b,n*(2 if 'Droid' in b.traits else 1),a,kind='present')
        if b.active and not e.save(b,'int',dc):e.effect(b,'Jammed',b,1,'end',a)
    else:
        e.hurt(b,n,a,kind='present');e.push(b,a.pos,5)
    if b.active:e.effect(b,'Suppressed',a,1,'start',a)

def ionic_tether(e,a,b):
    if a.subclass!='Mercenary' or a.has('Overheated'):raise IllegalAction('arsenal unavailable')
    legal_target(e,a,b,30);e.spend(a,'attack');a.resources['Heat']=min(100,a.resources['Heat']+15)
    heat=a.resources['Heat'];w=Weapon('Ionic Tether',a.pb+a.dex,Damage(2 if heat>=70 else 1,8),30,30,electronic=False)
    if heat==100:e.effect(a,'Overheated',a,10000)
    a.ability_attack=True
    try:r=e.attack(a,b,w,mode='free',consume=False)
    finally:a.ability_attack=False
    if r.hit and b.active:
        e.effect(b,'Restrained' if heat>=50 else 'Tethered',a,1,'start',a)
        if heat>=70:e.effect(b,'No Reactions',a,1,'start',a)
    return r
