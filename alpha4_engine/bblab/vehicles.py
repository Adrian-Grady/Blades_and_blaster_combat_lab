"""Ground vehicle occupancy; mount relations are explicit and do not add EP.
Grid convention: occupants share the vehicle center; on destruction they are
placed in nearest free squares. Speeder cover is scenario-defined (0/2/4).
"""
from .model import Actor, IllegalAction
from .board import distance

def occupants(e,v):return [a for a in e.actors.values() if a.mounted_on==v.id]
def operational(e,v):
    if not v.active or v.has('Jammed'):return False
    if v.name=='AT-RT' or v.vehicle_capacity:
        return any(a.id==v.pilot_id and a.active for a in occupants(e,v))
    return True

def add_walkers(actors):
    from .catalogue import enemy
    for v in list(actors):
        if v.name!='AT-RT' or v.pilot_id:continue
        p=enemy('Stormtrooper',v.id+':pilot',v.pos);p.team=v.team;p.mounted_on=v.id;p.mount_cover=4;v.pilot_id=p.id;actors.append(p)

def speeder(uid,name,pos,team='pc',modules=()):
    from collections import Counter
    from .gear import CATALOGUE
    base={x['name']:(x['hp'],x['ac'],x['movement'],x['occupants'],x['moduleSlots'],x['cost']) for x in CATALOGUE['speeders']}
    catalog={x['id']:(x['slots'],x['cost']) for x in CATALOGUE['speederModules']}
    if name not in base:raise IllegalAction('unknown chassis')
    hp,ac,speed,cap,slots,price=base[name];m=Counter(modules)
    if not set(m)<=set(catalog) or any(m[k]>1 for k in ('silent-engine','concealed-compartment')) or sum(catalog[k][0]*n for k,n in m.items())>slots:raise IllegalAction('invalid speeder modules')
    v=Actor(uid,name,team,pos,hp+10*m['reinforced-chassis'],ac+m['armor-plating'],speed+20*m['enhanced-engine'],{},(),traits=frozenset({'Vehicle'}),vehicle_capacity=cap+2*m['passenger-compartment'])
    v.gear=tuple(modules);return v,price+sum(catalog[k][1]*n for k,n in m.items())

def mount(e,a,v,pilot=False,cover=0,setup=False):
    if not setup or e.round!=0:raise IllegalAction('mounting midcombat requires a GM timing ruling; setup only')
    if v.vehicle_capacity<=0 or not v.active or not a.active or a.mounted_on or a.team!=v.team or distance(a.pos,v.pos)>5 or len(occupants(e,v))>=v.vehicle_capacity or cover not in (0,2,4) or (pilot and v.pilot_id):raise IllegalAction('cannot mount')
    a.mounted_on=v.id;a.mount_cover=cover;a.pos=v.pos
    if pilot:v.pilot_id=a.id

def drive(e,a,v,path):
    if a.mounted_on!=v.id or v.pilot_id!=a.id or not operational(e,v):raise IllegalAction('vehicle inoperable')
    # Validate entire route before spending an action.
    path=tuple(path);p=v.pos;cost=0
    for q in path:
        options=dict(e.board.neighbors(p))
        if q not in options or any(x.active and x.id!=v.id and x.mounted_on!=v.id and x.pos==q for x in e.actors.values()):raise IllegalAction('blocked vehicle route')
        cost+=options[q];p=q
    if cost>v.speed:raise IllegalAction('vehicle speed exceeded')
    e.spend(a,'action');old=e.current;e.current=v.id;v.move_left=v.speed
    try:e.move(v,path,vehicle_drive=True)
    finally:e.current=old

def wreck(e,v,excess,source):
    riders=occupants(e,v)
    occupied={x.pos for x in e.actors.values() if x.id!=v.id and x not in riders and not x.dead}
    for a in riders:
        a.mounted_on=None;a.mount_cover=0
        spots=[e.board.point(x,y) for x in range(0,e.board.width,5) for y in range(0,e.board.height,5)]
        free=[p for p in spots if e.board.passable(p) and p not in occupied]
        if free:a.pos=min(free,key=lambda p:(distance(v.pos,p),p));occupied.add(a.pos)
        if excess:e.hurt(a,excess,source,kind='vehicle_overflow')
        if v.name=='AT-RT' and a.active and a.id not in e.order:e.order.append(a.id)
        e.emit('vehicle_ejection',a,vehicle=v.id,overflow=excess)
    v.pilot_id=None

def pilot_attack(e,v,b,w):
    """AT-RT pilot can use the walker's Action instead of its own weapon."""
    if v.name!='AT-RT' or not operational(e,v):raise IllegalAction('AT-RT unavailable')
    a=e.actors[v.pilot_id]
    if w not in a.weapons or not e.weapon_legal(a,w):raise IllegalAction('pilot weapon unavailable')
    e.attack_position(a,b,w);e.spend(v,'action')
    return e.attack(a,b,w,mode='free')
