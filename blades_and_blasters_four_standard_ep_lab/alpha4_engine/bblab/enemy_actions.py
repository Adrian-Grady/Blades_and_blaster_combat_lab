"""Explicit enemy support abilities. No implicit execution of stat-block prose."""
from .model import Damage,IllegalAction
from .board import distance
from .geometry import circle_intersects
from dataclasses import replace

def network(e,a):
    if 'Droid' not in a.traits:return []
    return [x for x in e.allies(a) if x.active and x.name in ('T-1 Tactical Droid','ST-X Super Tactical Droid') and distance(x.pos,a.pos)<=(300 if x.name.startswith('ST-X') else 60)]

def bonuses(e,a,b):
    bonus=0;ignore=0
    for x in network(e,a):
        if x.name.startswith('ST-X'):bonus=max(bonus,1)
        if b.id in x.marks:bonus+=2;ignore=max(ignore,2 if x.name.startswith('ST-X') else 0);break
    if any(x.name=='Jedi Knight' and x.active and distance(x.pos,a.pos)<=60 for x in e.allies(a)):bonus+=1
    if a.has('Inspired'):bonus+=2
    if any(x.name=='Stormtrooper Sergeant' and x.active and b.id in x.marks and distance(x.pos,a.pos)<=60 and ('Imperial' in a.traits or 'Vehicle' in a.traits) for x in e.allies(a)):bonus+=2
    return bonus,ignore

def direct(e,a,b):
    if a.name!='Stormtrooper Sergeant' or b.team==a.team or distance(a.pos,b.pos)>120 or not e.board.visible(a.pos,b.pos):raise IllegalAction('Direct Fire unavailable')
    e.spend(a,'action');a.marks={b.id};e.effect(a,'Direct Fire expiry');e.emit('ability',a,name='Direct Fire',target=b.id)

def analyze(e,a,targets):
    stx=a.name=='ST-X Super Tactical Droid';rng=300 if stx else 60
    if a.name not in ('T-1 Tactical Droid','ST-X Super Tactical Droid') or not 1<=len(targets)<=(3 if stx else 1) or any(b.team==a.team or not b.active or distance(a.pos,b.pos)>rng for b in targets):raise IllegalAction('invalid analysis')
    e.spend(a,'action');a.marks={b.id for b in targets}
    if stx:e.effect(a,'Analysis expiry')
    e.emit('ability',a,name='Analyze Vulnerabilities' if stx else 'Analyze Weakness',targets=sorted(a.marks))

def coordinated(e,a,orders):
    specs={'T-1 Tactical Droid':(3,60,False,'Fire!'),'ST-X Super Tactical Droid':(6,300,True,'Fire Everything!'),'Rebel Cell Commander':(2,60,True,'Opening Volley'),'Rebel SpecForce Operative: Commander':(2,60,True,'Coordinated Strike')}
    if a.name not in specs:raise IllegalAction('no volley')
    limit,rng,reaction,name=specs[a.name]
    if not 1<=len(orders)<=limit or len({x.id for x,w,b in orders})!=len(orders):raise IllegalAction('invalid orders')
    if a.name=='Rebel Cell Commander' and e.round!=1:raise IllegalAction('Opening Volley only in round one')
    if name in ('Opening Volley','Coordinated Strike') and a.uses.get(name):raise IllegalAction('volley already spent')
    if name=='Fire Everything!' and a.uses.get(name,0)>=a.turn:raise IllegalAction('volley cooldown')
    for x,w,b in orders:
        eligible=('Droid' in x.traits if 'Droid' in a.name else x.name.startswith('Rebel SpecForce') if 'SpecForce' in a.name else x.name.startswith('Rebel'))
        if not eligible or x.id==a.id or x.team!=a.team or not x.active or distance(x.pos,a.pos)>rng or (reaction and not e.can_react(x)) or not e.weapon_legal(x,w) or b.team==a.team or not b.active:raise IllegalAction('invalid ally/target')
        e.attack_position(x,b,w)
    e.spend(a,'action');a.uses[name]=a.turn+1 if name=='Fire Everything!' else 1;e.emit('ability',a,name=name)
    for x,w,b in orders:
        if not b.active:continue
        e.attack(x,b,w,mode='reaction' if reaction else 'free')

def reinforce(e,a,kind='B1 Battle Droid'):
    from .catalogue import enemy
    if a.name!='ST-X Super Tactical Droid' or kind not in ('B1 Battle Droid','MagnaGuard') or a.uses.get('reinforce_turn',0)>a.turn:raise IllegalAction('reinforcements unavailable')
    occupied={b.pos for b in e.actors.values() if not b.dead};pts=[]
    for x in range(0,e.board.width,5):
        for y in range(0,e.board.height,5):
            p=e.board.point(x,y)
            if p not in occupied and distance(a.pos,p)<=300 and e.board.passable(p):pts.append(p)
    count=4 if kind.startswith('B1') else 1
    if len(pts)<count:raise IllegalAction('no room')
    e.spend(a,'action');a.uses['reinforce_turn']=a.turn+4
    for i,p in enumerate(sorted(pts,key=lambda p:(distance(a.pos,p),p))[:count]):
        x=enemy(kind,f'{a.id}:reinforcement:{a.turn}:{i}',p);x.team=a.team;e.actors[x.id]=x;e.order.append(x.id);e.emit('reinforcement',a,unit=x.id)
    e.emit('ability',a,name='Emergency Reinforcements')

def leader_down(e,a):
    if a.name in ('T-1 Tactical Droid','ST-X Super Tactical Droid'):
        rng=300 if a.name.startswith('ST-X') else 60
        for x in e.allies(a):
            if x.active and 'Droid' in x.traits and distance(a.pos,x.pos)<=rng:e.effect(x,'Stunned',x,2 if a.name.startswith('ST-X') else 1,'end',a)
    if a.name=='Clone Sergeant':
        for x in e.allies(a):
            if x.has('Inspired') and x.effects['Inspired'].source==a.id:x.effects.pop('Inspired');e.effect(x,'Demoralized',x,3,'end',a)

def inspire(e,a):
    if a.name!='Clone Sergeant':raise IllegalAction('not sergeant')
    e.spend(a,'action')
    for b in e.allies(a):
        if 'Clone' in b.traits and b.active and distance(a.pos,b.pos)<=60:e.effect(b,'Inspired',b,3,'end',a)
    e.emit('ability',a,name='Inspire')

def medic(e,a,b,auto=False):
    name='Bacta Autoinjector' if auto else 'Bacta Patch';limit=1 if auto else 2
    if a.name!='Rebel Field Medic' or b.team!=a.team or b.dead or 'Droid' in b.traits or 'Vehicle' in b.traits or distance(a.pos,b.pos)>5 or a.uses.get(name,limit)<=0:raise IllegalAction('medical treatment unavailable')
    e.spend(a,'action' if auto else 'bonus');a.uses[name]=a.uses.get(name,limit)-1;e.heal(b,Damage(4,4,4).roll(e.dice) if auto else Damage(2,4,2).roll(e.dice),a);e.emit('consumable',a,name=name)

def deploy(e,a,point,prepared=False):
    if 'Demolitionist' not in a.name or a.uses.get('charges',2)<=0 or distance(a.pos,point)>5 or not e.board.passable(point):raise IllegalAction('cannot deploy')
    if not prepared:e.spend(a,'action')
    elif e.round!=0:raise IllegalAction('preparation only before combat')
    a.uses['charges']=a.uses.get('charges',2)-1;a.deployed.append(point);e.emit('ability',a,name='Deploy Charge',point=point)

def detonate(e,a,p):
    if p not in a.deployed or distance(a.pos,p)>120:raise IllegalAction('charge unavailable')
    e.spend(a,'bonus');a.deployed.remove(p);elite='SpecForce' in a.name;n=Damage(5 if elite else 4,6).roll(e.dice)
    for b in list(e.actors.values()):
        if not b.dead and circle_intersects(p,b.pos,10,b.size):
            ok=e.save(b,'dex',16 if elite else 14,e.board.cover(p,b.pos));e.hurt(b,n//2 if ok else n,a,kind='area')
    for t in e.board.terrain:
        if any(circle_intersects(p,(x,y,t.base_z),10) for x,y in t.cells):e.damage_terrain(a,t,n,explosive=True,multiplier=2)
    e.emit('ability',a,name='Remote Detonation',point=p)

def ion(e,a,b):
    if a.name!='Rebel Saboteur' or b.team==a.team or not b.active or distance(a.pos,b.pos)>60 or not e.board.visible(a.pos,b.pos) or a.uses.get('ion',2)<=0:raise IllegalAction('ion unavailable')
    mechanical='Vehicle' in b.traits or 'Droid' in b.traits
    weapons=[w for w in b.weapons if w.electronic]
    if not mechanical and not weapons:raise IllegalAction('no supported target')
    e.spend(a,'action');a.uses['ion']=a.uses.get('ion',2)-1;ok=e.save(b,'con',14)
    if mechanical:
        n=Damage(2,8).roll(e.dice);e.hurt(b,n//2 if ok else n,a,kind='ion')
        if not ok:e.effect(b,'Jammed',b,1,'end',a)
    elif not ok:
        w=weapons[0];b.weapon_jams.add(w.name);e.effect(b,'weapon jam:'+w.name,b,1,'end',a)
    e.emit('ability',a,name='Ion Disruptor')

def artillery(e,a,points):
    if a.name!='ST-X Super Tactical Droid' or len(points)!=6 or len(set(points))!=6 or any(not (0<=p[0]<e.board.width and 0<=p[1]<e.board.height) or distance(a.pos,p)>300 for p in points):raise IllegalAction('invalid artillery designation')
    e.spend(a,'action');e.scheduled_artillery.append((a.id,a.turn+1,e.round+1,tuple(points)));e.emit('ability',a,name='Call Artillery',points=points)

def resolve_artillery(e,a=None):
    # Barrage is off-map and cannot be cancelled by killing the commander.
    # On the designated caster's next turn, or at end of next round if dead.
    for item in e.scheduled_artillery[:]:
        uid,turn,round_,points=item;caster=e.actors[uid]
        if not ((a is not None and a.id==uid and a.turn>=turn) or (a is None and e.round>=round_ and caster.dead)):continue
        e.scheduled_artillery.remove(item);e.emit('artillery_impact',caster,points=points)
        # One roll per circle; overlap applies each independent impact (lab interpretation).
        for p in points:
            n=Damage(10,6).roll(e.dice)
            for b in list(e.actors.values()):
                if not b.dead and circle_intersects(p,b.pos,10,b.size):e.hurt(b,n,caster,kind='area')
            for t in e.board.terrain:
                if any(circle_intersects(p,(x,y,t.base_z),10) for x,y in t.cells):e.damage_terrain(caster,t,n,explosive=True)

def override(e,a,b,total,ac,natural):
    if natural==1 or total>=ac or total+4<ac or 'Droid' not in a.traits:return total
    for x in sorted(e.allies(a),key=lambda z:z.id):
        if x.name=='ST-X Super Tactical Droid' and distance(x.pos,a.pos)<=60 and e.can_react(x):
            e.react(x);e.emit('ability',x,name='Tactical Override',target=a.id);return total+4
    return total

def mark_for_death(e,a,b):
    if a.name!='Sith Assassin' or b.team==a.team or not b.active or distance(a.pos,b.pos)>60:raise IllegalAction('invalid mark')
    e.spend(a,'bonus');a.uses['death_mark']=b.id;e.effect(a,'Death Mark expiry');e.emit('ability',a,name='Mark for Death',target=b.id)

def cull(e,a,b,damage,choice=None):
    if a.name!='Sith Assassin' or not a.active:return
    # Policy choice uses Bloodthirst if injured; otherwise advantage/movement or fear.
    choice=choice or ('Bloodthirst' if a.max_hp-a.hp>=damage//2 and damage>=2 else 'Brutal Execution' if sum(distance(x.pos,a.pos)<=10 for x in e.enemies(a))>=2 else 'Frenzied Strike')
    if choice=='Bloodthirst':e.heal(a,damage//2,a)
    elif choice=='Brutal Execution':
        for x in e.enemies(a):
            if distance(x.pos,a.pos)<=10 and not e.save(x,'wis',16):e.effect(x,'Frightened',x,1,'end',a)
    elif choice=='Frenzied Strike':
        e.effect(a,'Frenzied Strike',a,10000,'start')
        # Voluntary immediate movement, does not spend normal budget or trigger OAs.
        targets=e.enemies(a)
        if targets:
            target=min(targets,key=lambda x:(x.hp,x.id));blocked={x.pos for x in e.actors.values() if x.active and x.id!=a.id}
            paths=e.board.reachable(a.pos,30,blocked);dest=min(paths,key=lambda p:(distance(p,target.pos),len(paths[p]),p));e.free_move(a,paths[dest],30)
    else:raise IllegalAction('unknown Cull the Weak option')
    e.emit('ability',a,name='Cull the Weak: '+choice)

def crippling(e,a,b):
    if a.name!='Sith Assassin' or a.uses.get('crippling_round')==e.round:raise IllegalAction('Crippling Slash unavailable')
    w=next(w for w in a.weapons if w.name=='Lightsaber');e.attack_position(a,b,w);a.uses['crippling_round']=e.round
    # Same d8 damage die, one additional die on a hit.
    r=e.attack(a,b,replace(w,damage=replace(w.damage,count=w.damage.count+1)),mode='action')
    if r.hit and b.active:e.effect(b,'Immobilized',b,1,'end',a);b.move_left=0
    e.emit('ability',a,name='Crippling Slash');return r

def shroud(e,a):
    if a.name!='Sith Assassin' or a.uses.get('shroud'):raise IllegalAction('Force Shroud unavailable')
    e.spend(a,'action');a.uses['shroud']=1;e.effect(a,'Invisible',a,10,'start');e.emit('ability',a,name='Force Shroud')

def inquisitor_pull(e,a,b):
    if a.name!='Imperial Inquisitor' or a.uses.get('pull',3)<=0 or not b.active or b.team==a.team or distance(a.pos,b.pos)>30 or not e.board.visible(a.pos,b.pos):raise IllegalAction('Force Pull unavailable')
    e.spend(a,'bonus');a.uses['pull']=a.uses.get('pull',3)-1
    if not e.save(b,'str',16):
        for _ in range(3):
            if not b.active or b.mounted_on:break
            pts=[p for p,c in e.board.neighbors(b.pos) if distance(p,a.pos)<distance(b.pos,a.pos) and not any(x.active and x.pos==p for x in e.actors.values() if x.id!=b.id)]
            if not pts:break
            old=b.pos;e.move(b,[min(pts,key=lambda p:distance(p,a.pos))],forced=True)
            if b.pos==old:break
    e.emit('ability',a,name='Force Pull')

def presence(e,a):
    if a.name!='Imperial Inquisitor' or a.uses.get('presence',2)<=0:raise IllegalAction('Oppressive Presence unavailable')
    e.spend(a,'bonus');a.uses['presence']=a.uses.get('presence',2)-1
    for b in e.enemies(a):
        if distance(a.pos,b.pos)<=10 and not e.save(b,'wis',16):e.effect(b,'Frightened',b,1,'end',a)
    e.emit('ability',a,name='Oppressive Presence')

def sweep(e,a):
    if a.name!='Imperial Inquisitor' or a.uses.get('sweep',2)<=0:raise IllegalAction('Sweeping Assault unavailable')
    w=a.melee;targets=[b for b in e.enemies(a) if distance(a.pos,b.pos)<=5 and e.positions(a,b,w,True)]
    if not targets:raise IllegalAction('no sweep targets')
    e.spend(a,'action');a.uses['sweep']=a.uses.get('sweep',2)-1
    for b in targets:
        if b.active:e.attack(a,b,w,mode='free')
    e.emit('ability',a,name='Sweeping Assault')

def shield_generator(e,a):
    if a.name!='Clone Shieldbearer' or a.uses.get('riot_broken') or a.uses.get('shield_generator'):raise IllegalAction('shield generator unavailable')
    e.spend(a,'action');a.uses['shield_generator']=1
    for b in e.allies(a):
        if b.active and distance(a.pos,b.pos)<=30:b.shields+=15;b.shield_grants[a.id]=15
    e.emit('ability',a,name='Shield Generator')

def remove_shield_grants(e,a):
    for b in e.allies(a):b.shields=max(0,b.shields-b.shield_grants.pop(a.id,0))

def purge_interrupt(e,a):
    if not a.active:return
    for b in e.enemies(a):
        if b.name=='Purge Trooper' and e.can_react(b) and e.weapon_legal(b,b.melee) and e.positions(b,a,b.melee,True):
            e.attack(b,a,b.melee,mode='reaction');e.emit('ability',b,name='Punishing Interruption')
            if not a.active:break
