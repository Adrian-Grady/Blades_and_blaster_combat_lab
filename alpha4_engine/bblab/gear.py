"""Explicitly supported equipment configurations; unsupported modifications fail closed.
Source entries are extracted from the immutable TS snapshot for slot/cost validation.
"""
import json,re
from pathlib import Path
from dataclasses import replace
from .model import IllegalAction
SOURCE=(Path(__file__).resolve().parent.parent/'data/gameData.ts').read_text(encoding='utf-8')
def mods(label):
    block=SOURCE.split('export const '+label+':',1)[1].split('];',1)[0]
    return {x['id']:x for x in (json.loads(line.strip().rstrip(',')) for line in block.splitlines() if line.strip().startswith('{"id"'))}
CATALOGUE=json.loads((Path(__file__).resolve().parent.parent/'data/equipment_v0330.json').read_text(encoding='utf-8'))
WEAPON_MODS=mods('weaponModifications');ARMOR_MODS=mods('armorModifications')
WEAPON_SUPPORTED={'demolition-bolts','extended-barrel','excavation-emitter','expanded-dispersal','powered-motor','extended-shaft','inhibiting-crystal','unstable-crystal','concussive-bolts','disruptive-bolts','heavy-payload','explosive-bolts','interception-matrix','shield-dispersal'}
WEAPON_SUPPORTED.update({'ion-converter','stun-converter','fragmentation-emitter','repulsor-discharge','containment-emitter','phasing-emitter','bifurcating-emitter','cortosis-weave','weighted-construction','ionized-edge','extended-discharge'})
ARMOR_SUPPORTED={'kinetic-actuators','inertial-dampeners','blast-dampeners','cortosis-plating','volatile-plating'}

ARMOR_SUPPORTED.update({'gravity-amplifier','impact-amplifiers','grounding-circuit','anchoring-system','reinforced-gauntlets','recoil-transfer-system'})

def configure_weapon(w,ids,category,slots):
    if len(ids)!=len(set(ids)) or not set(ids)<=WEAPON_SUPPORTED:raise IllegalAction('duplicate or unsupported weapon modification')
    if sum(WEAPON_MODS[i]['slots'] for i in ids)>slots:raise IllegalAction('slots exceeded')
    tags=set(w.tags)
    if w.blast:tags.add('Blast')
    if w.spread:tags.add('Spread Shot')
    if w.electrowave:tags.add('Electrowave')
    if w.two_handed:tags.add('Two-Handed')
    # Resolve property-granting mods before dependent ones, independent of selection order.
    for i in sorted(ids,key=lambda x:(x not in ('stun-converter','extended-shaft'),x)):
        m=WEAPON_MODS[i]
        if m.get('weaponCategory',category)!=category or set(m.get('excludes',[]))&tags or (m.get('requiresAny') and not set(m['requiresAny'])&tags):raise IllegalAction('incompatible '+i)
        if i=='stun-converter':tags.add('Stun Rounds')
        if i=='containment-emitter' and 'Stun Rounds' not in tags:raise IllegalAction('Stun Rounds required')
        if i=='extended-discharge':w=replace(w,electrowave=w.electrowave+5)
        if i=='extended-shaft':tags.add('Reach');w=replace(w,normal=w.normal+5)
        if i=='expanded-dispersal':
            if w.spread:w=replace(w,spread=w.spread+5,normal=w.normal+5,long=w.long+5 if w.long else 0)
            elif w.blast:w=replace(w,blast=w.blast+5)
            else:raise IllegalAction('area property required')
        if i=='interception-matrix' and 'Reach' not in tags:raise IllegalAction('Reach required')
        if i in ('demolition-bolts','powered-motor'):w=replace(w,terrain_multiplier=w.terrain_multiplier*2)
        if i=='excavation-emitter':w=replace(w,terrain_multiplier=3)
        if i=='extended-barrel':w=replace(w,normal=int(w.normal*1.5),long=int(w.long*1.5))
    return replace(w,tags=frozenset(tags),mods=frozenset(ids)),sum(WEAPON_MODS[i]['cost'] for i in ids)

def configure_armor(a,ids,slots):
    if len(ids)!=len(set(ids)) or not set(ids)<=ARMOR_SUPPORTED or sum(ARMOR_MODS[i]['slots'] for i in ids)>slots:raise IllegalAction('invalid or unsupported armor configuration')
    a.gear=tuple(ids);return sum(ARMOR_MODS[i]['cost'] for i in ids)


def catalogue_weapon(a,key,two_handed=False):
    from .model import Weapon,Damage
    x=next((x for x in CATALOGUE['weapons'] if key in (x['id'],x['name'])),None)
    if x is None:raise IllegalAction('unknown weapon')
    properties=x['properties'];tags=frozenset(re.sub(r' \(.*','',p) for p in properties);ranged=x['category']=='blaster'
    def number(tag):return next((int(re.search(r'\d+',p)[0]) for p in properties if p.startswith(tag) and re.search(r'\d+',p)),0)
    damage=x['damage'];matches=re.findall(r'(\d+)d(\d+)',damage);n,d=map(int,matches[-1 if two_handed and 'Versatile' in tags else 0]);stat='str' if 'High Recoil' in tags or (not ranged and 'Finesse' not in tags) else 'dex';mod=a.mod(stat)
    ranges=[int(v) for v in re.findall(r'\d+',x.get('range',''))];normal=ranges[0] if ranges else 10 if 'Reach' in tags else 5;long=ranges[-1] if ranged else 0
    # Clumsy listing uses minimum/maximum rather than normal/long range.
    minimum=normal if 'Clumsy' in tags else 0
    if minimum:normal=long
    bonus=mod+(a.pb if 'Heavy' not in tags or a.scores.get('str',10)>=13 else 0)+int('Melting' in tags)
    if number('Electrowave'):tags=tags|{'Electrified'}
    return Weapon(x['name'],bonus,Damage(n,d,mod),normal,long,ranged,tags,crit=19 if 'Vibrocutter' in tags else 20,explosive='Grenade Launcher' in x['name'],blast=number('Blast'),terrain_multiplier=2 if 'Melting' in tags else 1,min_range=minimum,two_handed=two_handed or 'Two-Handed' in tags,spread=number('Spread Shot'),electrowave=number('Electrowave'))

def anchor(e,a):
    if 'anchoring-system' not in a.gear:raise IllegalAction('no anchoring system')
    e.spend(a,'bonus')
    if a.has('Anchored'):a.effects.pop('Anchored',None);a.move_left=max(0,a.speed-a.moved)
    else:e.effect(a,'Anchored',a,100000,'start');a.move_left=0

def phase(e,a,w):
    if 'phasing-emitter' not in w.mods or w not in a.weapons:raise IllegalAction('no phasing emitter')
    e.spend(a,'bonus');e.effect(a,'Phasing:'+w.name,a)

def brawler_weapon(a):
    from .model import Weapon,Damage
    if a.style!='Brawler':raise IllegalAction('Brawler required; ordinary unarmed damage not specified')
    return Weapon('Unarmed Strike',a.pb+a.mod('str'),Damage(1,6,a.mod('str')),5,ranged=False,electronic=False,terrain_multiplier=2 if 'reinforced-gauntlets' in a.gear else 1)
