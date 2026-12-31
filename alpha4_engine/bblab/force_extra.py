"""Additional combat Force commands. Catalogue costs/alignment are authoritative.
No arbitrary narrative effects; close-range Crush requires an explicit lab distance.
"""
from .model import Damage,IllegalAction
from .board import distance
from .gear import CATALOGUE
from .progression import pay,fp_cost

FORCE_DATA={x['name']:x for x in CATALOGUE['forceAbilities']}
SUPPORTED={'Force Burden','Battle Meditation','Force Sanctuary','Force Stabilize','Force Suspend','Force Crush','Burn Memory','Deceive Senses','Scar Soul','Wither','Feed on Fear','Heightened Awareness','Force Leap','Force Gust','Viral Madness','Siphon Strength','Dominate Will','Static Cage','Shared Burden','Force Torment'}

def known(a,name):
    x=FORCE_DATA[name]; parent=a.parent_class or {'Sentinel':'Jedi Knight','Guardian':'Jedi Knight','Sage':'Jedi Consular','Shadow':'Jedi Consular','Marauder':'Sith Warrior','Juggernaut':'Sith Warrior','Alchemist':'Sith Inquisitor','Sorcerer':'Sith Inquisitor'}.get(a.subclass,'')
    if not parent.startswith(('Jedi','Sith')) or x['alignment'] not in ('universal','light' if parent.startswith('Jedi') else 'dark'):return False
    return a.known_force is not None and name in a.known_force

def spend(e,a,name,timing=None):
    if not known(a,name):raise IllegalAction('Force ability not selected or aligned')
    x=FORCE_DATA[name];n=fp_cost(a,int(x['cost'].split()[0]));timing=timing or {'Action':'action','Bonus Action':'bonus','Reaction':'reaction'}[x['actionType']]
    if a.resources.get('FP',0)<n:raise IllegalAction('insufficient FP')
    if timing=='reaction':e.react(a)
    elif timing=='free':e.require_turn(a)
    else:e.spend(a,timing)
    pay(a,e,'FP',n);a.effects.pop('Invisible',None);e.emit('ability',a,name=name)

def cast(e,a,name,targets=(),*,choice='Blinded',close_range=None):
    from .class_actions import force_stats
    from .enemy_actions import purge_interrupt
    if name not in SUPPORTED:raise IllegalAction('unsupported Force ability')
    if name in ('Battle Meditation','Force Sanctuary','Heightened Awareness','Force Leap'):
        if targets:raise IllegalAction('self aura has no selected targets')
    elif name=='Force Gust':
        if targets:raise IllegalAction('cone uses close_range point/direction')
    else:
        if not 1<=len(targets)<=(3 if name=='Force Suspend' else 1) or len({b.id for b in targets})!=len(targets):raise IllegalAction('invalid target count')
        src=FORCE_DATA[name]['range'];rng=close_range if (name=='Force Crush' and close_range is not None) else int(src.split('ft')[0]) if 'ft' in src else close_range
        if rng is None:raise IllegalAction('GM must specify range for '+name)
        if 'sorcerer-t1-b' in a.build_talents:rng+=15
        if a.has('Niman range'):rng+=10
        for b in targets:
            if not b.active or (name in ('Force Stabilize','Shared Burden') and b.team!=a.team) or (name not in ('Force Stabilize','Force Burden','Shared Burden') and b.team==a.team) or distance(a.pos,b.pos)>rng or not e.visible(a,b.pos):raise IllegalAction('invalid target')
    if name=='Deceive Senses' and choice not in ('Blinded','Frightened','Distracted'):raise IllegalAction('invalid perception effect')
    _,dc=force_stats(a);timing='bonus' if name=='Battle Meditation' and 'guardian-t4-b' in a.build_talents else None
    spend(e,a,name,timing)
    from . import faction_abilities as fa
    if fa.vornskyr_interrupt(e,a):return
    if 'Concentration' in FORCE_DATA[name]['tags']:
        e.concentration(a,name);e.effect(a,'Concentration duration',a,3600 if name=='Force Stabilize' else 2 if name=='Force Crush' else 10,'start',a)
    if name in ('Battle Meditation','Force Sanctuary','Heightened Awareness'):
        e.effect(a,name,a,10,'start',a)
    elif name=='Force Leap':
        a.move_left+=30;a.safe_move=max(a.safe_move,30)
    elif name=='Force Gust':
        # Clears Burning on nearby creatures and disperses smoke clouds.
        e.smoke=[s for s in e.smoke if distance(a.pos,s[2])>15]
        for b in e.actors.values():
            if b.active and distance(a.pos,b.pos)<=15:b.effects.pop('Burning',None)
    for b in targets:
        if name=='Force Burden':e.effect(b,'Burdened',a,1,'start',a)
        elif name=='Force Crush':a.uses['force_crush_target']=b.id;a.uses['force_crush_dc']=dc;e.effect(a,'Force Crush pending',a,2,'start',a)
        elif name=='Force Stabilize':e.effect(b,'Force Stabilize:'+a.id,a,3600,'start',a)
        elif name=='Force Suspend':
            b.recurring[name]=(a.id,dc,b.turn+10)
            if not e.save(b,'str',dc):e.effect(b,'Stunned',b,1,'end',a)
        elif name=='Burn Memory':e.hurt(b,Damage(2,6).roll(e.dice),a,kind='force');e.save(b,'int',dc) # memory consequence outside combat
        elif name=='Wither':
            ok=e.save(b,'con',dc);n=Damage(5,6).roll(e.dice);n=min(b.max_hp-1,n//2 if ok else n);b.max_hp-=n;b.hp=min(b.hp,b.max_hp);b.uses['wither_loss']=b.uses.get('wither_loss',0)+n
        elif name=='Scar Soul':
            if not e.save(b,'con',dc):e.effect(b,'Scar Soul',a,10,'start',a);b.recurring[name]=(a.id,dc,b.turn+10)
        elif name=='Feed on Fear':e.effect(b,'Feed on Fear:'+a.id,a,10,'start',a)
        elif name=='Deceive Senses':
            if not e.save(b,'wis',dc):
                e.effect(b,choice,a,10,'start',a);b.recurring[name]=(a.id,dc,b.turn+10);b.uses['deceive_effect']=choice
        elif name=='Viral Madness':
            cond='Disoriented'
            if not e.save(b,'wis',dc):
                e.effect(b,cond,a,10,'start',a);b.recurring[name]=(a.id,dc,b.turn+10);b.uses['viral_cond']=cond
        elif name=='Dominate Will':
            if not e.save(b,'wis',dc):
                e.effect(b,'Incapacitated',a,10,'start',a);b.recurring[name]=(a.id,dc,b.turn+10)
        elif name=='Siphon Strength':
            if not e.save(b,'wis',dc):
                delta=e.dice.roll(4)
                b.scores['str']=max(1,b.scores.get('str',10)-delta)
                a.scores['str']=a.scores.get('str',10)+delta
                e.emit('siphon_strength',a,target=b.id,amount=delta)
        elif name=='Static Cage':
            e.fire_zones.append((a.id,a.turn+10,b.pos))
            if not e.save(b,'dex',dc):e.hurt(b,Damage(2,8).roll(e.dice),a,kind='force')
        elif name=='Force Torment':
            if not e.save(b,'wis',dc):e.hurt(b,Damage(2,8).roll(e.dice),a,kind='force')
    purge_interrupt(e,a)
    from .talent_effects import force_used
    force_used(e,a)

def release(e,a):
    if a.concentrating!='Force Crush' or not a.has('Force Crush pending'):return
    b=e.actors[a.uses['force_crush_target']];dc=a.uses['force_crush_dc'];e.cancel_charge(a,'release',log=False)
    if b.active:
        ok=e.save(b,'str',dc);n=Damage(8,6).roll(e.dice);e.hurt(b,n//2 if ok else n,a,kind='force');e.emit('charge_released',a,target=b.id)

def cleanup(e,a):
    name=a.concentrating
    if name is None:return
    for b in e.actors.values():
        for key,eff in list(b.effects.items()):
            if eff.source!=a.id:continue
            if key=='Concentration duration' or key==name or key.startswith(name+':') or (name=='Force Crush' and key=='Force Crush pending') or (name in ('Force Stasis','Force Suspend') and key=='Stunned') or (name in ('Force Choke','Warp Flesh') and key=='Restrained') or (name=='Dominate Will' and key=='Incapacitated') or (name=='Viral Madness' and key==b.uses.get('viral_cond','Disoriented')) or (name=='Deceive Senses' and key==b.uses.get('deceive_effect')):b.effects.pop(key,None)
        if name in b.recurring and b.recurring[name][0]==a.id:b.recurring.pop(name,None)

def aura(e,a,name,rng):return any(x.active and x.team==a.team and x.concentrating==name and x.has(name) and distance(a.pos,x.pos)<=rng for x in e.actors.values() if x.id!=a.id)

def stabilize(e,b,amount):
    if b.has('Stabilize protection'):return min(amount,max(0,b.hp+b.shields+b.temp_hp-1))
    if amount<b.hp+b.shields+b.temp_hp:return amount
    for key in list(b.effects):
        if key.startswith('Force Stabilize:'):
            a=e.actors[key.split(':',1)[1]]
            if a.concentrating=='Force Stabilize':
                e.cancel_charge(a,'triggered',log=False);e.effect(b,'Stabilize protection',b,1,'start');return min(amount,max(0,b.hp+b.shields+b.temp_hp-1))
    return amount

def absorb(e,b,w,amount):
    if amount<=0 or not known(b,'Energy Absorption') or not e.can_react(b) or not ('blaster' in w.name.lower() or 'laser' in w.name.lower()):return amount
    try:spend(e,b,'Energy Absorption')
    except IllegalAction:return amount
    return 0 if e.save(b,'wis',max(10,amount//2)) else amount//2


def shared_burden(e,b,amount):
    """Shared Burden (light, 1 FP, Reaction, 30ft): ally takes half, caster takes half."""
    if amount<=1 or not b.active:return amount
    for x in list(e.actors.values()):
        if not x.active or x.id==b.id or x.team!=b.team or not known(x,'Shared Burden') or not e.can_react(x) or distance(x.pos,b.pos)>30:continue
        try:spend(e,x,'Shared Burden','reaction')
        except IllegalAction:continue
        half=amount//2
        e.hurt(x,amount-half,None,kind='shared_burden')
        e.emit('ability',x,name='Shared Burden',target=b.id,redirected=amount-half)
        return half
    return amount

def round_start(e):
    for b in list(e.actors.values()):
        if not b.active:continue
        if 'Scar Soul' in b.recurring:
            source,dc,end=b.recurring['Scar Soul']
            if e.save(b,'con',dc):b.recurring.pop('Scar Soul',None);b.effects.pop('Scar Soul',None)
        if 'Viral Madness' in b.recurring:
            source,dc,end=b.recurring['Viral Madness']
            if e.save(b,'wis',dc):
                b.recurring.pop('Viral Madness',None);b.effects.pop(b.uses.pop('viral_cond','Disoriented'),None)
        if 'Dominate Will' in b.recurring:
            source,dc,end=b.recurring['Dominate Will']
            if e.save(b,'wis',dc):b.recurring.pop('Dominate Will',None);b.effects.pop('Incapacitated',None)
