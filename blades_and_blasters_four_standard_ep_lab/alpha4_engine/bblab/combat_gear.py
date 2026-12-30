"""Explicit consumable and physical-control commands, including Grenadier.
Grenade throw range and grapple contest/action conventions are scenario inputs,
where the source does not specify a single general value.
"""
from .model import IllegalAction,Damage
from .board import distance
from .geometry import circle_intersects

GRENADES={'Thermal Detonator':Damage(2,6,2),'Concussion Grenade':Damage(2,4),'Ion Grenade':Damage(1,6),'Smoke Grenade':None}

def throw(e,a,name,point,*,base_range,radius_delta=0):
    if name not in GRENADES or a.resources.get('grenade:'+name,0)<=0:raise IllegalAction('unavailable grenade')
    if radius_delta not in (-5,0,5) or radius_delta and (a.style!='Grenadier' or GRENADES[name] is None):raise IllegalAction('invalid Grenadier radius')
    rng=base_range+15*int(a.style=='Grenadier')
    if distance(a.pos,point)>rng+(10 if a.pos[2]-point[2]>=5 else 0) or not e.visible(a,point):raise IllegalAction('grenade out of range')
    e.spend(a,'action');a.resources['grenade:'+name]-=1;radius=10+radius_delta
    e.emit('consumable',a,name=name)
    if name=='Smoke Grenade':e.smoke.append((a.id,a.turn+1,point,10,False));return
    n=GRENADES[name].roll(e.dice)
    for b in list(e.actors.values()):
        if b.dead or not circle_intersects(point,b.pos,radius,b.size):continue
        dmg=n
        if name=='Ion Grenade':dmg=n*2 if 'Droid' in b.traits else n+min(n,(b.shields+1)//2) # lab split damage convention; see README
        e.hurt(b,dmg,a,kind='area')
        if name=='Concussion Grenade' and b.active:e.push(b,point,5)
    for t in e.board.terrain:
        if any(circle_intersects(point,(x,y,t.base_z),radius) for x,y in t.cells):e.damage_terrain(a,t,n,explosive=True)

def athletics(a):return a.mod('str')+ (a.pb if 'Athletics' in a.skills else 0)+2*int(a.style=='Brawler')-2*a.exhaustion

def shove(e,a,b,*,feet=5,timing='action',defender_stat='str'):
    # The source describes effects of Shove but does not specify universal contest or action cost.
    # Explicit scenario convention: opposed Athletics, or defender Dex if adjudicated.
    if not b.active or b.mounted_on or a.mounted_on or distance(a.pos,b.pos)>5 or not e.visible(a,b.pos) or feet not in (5,10) or defender_stat not in ('str','dex'):raise IllegalAction('invalid Shove')
    e.spend(a,timing)
    adv='gravity-amplifier' in b.gear or b.name in ('AT-DP','Dwarf Spider Droid','Clone Heavy Gunner')
    defender=b.mod(defender_stat)+(b.pb if defender_stat=='str' and 'Athletics' in b.skills else 0)-2*b.exhaustion
    if e.dice.roll(20)+athletics(a)<=e.dice.d20(adv)+defender:return False
    origin=b.pos;e.push(b,a.pos,feet)
    if 'impact-amplifiers' in a.gear and distance(origin,b.pos)<feet:
        dx=b.pos[0]-a.pos[0];dy=b.pos[1]-a.pos[1];q=e.board.point(b.pos[0]+(5 if dx>0 else -5) if abs(dx)>=abs(dy) else b.pos[0],b.pos[1]+(5 if dy>0 else -5) if abs(dx)<abs(dy) else b.pos[1]);
        if any(t.solid and q[:2] in t.cells for t in e.board.terrain):e.hurt(b,e.dice.roll(8),a,kind='ability')
    e.emit('ability',a,name='Shove');return True
