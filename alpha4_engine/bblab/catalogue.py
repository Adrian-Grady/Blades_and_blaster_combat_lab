"""Source-backed adapters. Unsupported ability prose is retained, never executed implicitly."""
import json,re
from pathlib import Path
from dataclasses import replace
from .model import Actor,Weapon,Damage
DATA=Path(__file__).resolve().parent.parent/'data'
ENEMIES=json.loads((DATA/'enemies_v0385.json').read_text(encoding='utf-8')) if (DATA/'enemies_v0385.json').exists() else json.loads((DATA/'enemies_v0330.json').read_text(encoding='utf-8'))
CLASSES=json.loads((DATA/'class_rules_v0330.json').read_text(encoding='utf-8'))
STATS=('str','dex','con','int','wis','cha')
TAGS=('High Recoil','Loading','Vibrocutter','Electrified','Melting','Double Strike','Two-Handed','Finesse','Light','Luminous','Stun Rounds')

def weapon_from_text(name,text):
    if 'Weapon Attack.' not in text:return None
    b=re.search(r'([+-]\d+) to hit',text);d=re.search(r'(\d+)d(\d+)\s*([+-]\s*\d+)? damage',text)
    ranged='Ranged Weapon Attack.' in text
    r=re.search(r'(\d+)\s*/\s*(\d+)\s*(?:ft|feet)',text) if ranged else re.search(r'(\d+)\s*(?:ft|feet)',text)
    if not all((b,d,r)):return None
    tags=frozenset(t for t in TAGS if t in text)
    u=re.search(r'(\d+) uses per combat',text,re.I);uses=int(u[1]) if u else 1 if 'Once per combat' in text else None
    blast=re.search(r'Blast (\d+)',text)
    return Weapon(name,int(b[1]),Damage(int(d[1]),int(d[2]),int((d[3] or '0').replace(' ',''))),int(r[1]),int(r[2]) if ranged else 0,ranged,tags,uses,19 if 'Vibrocutter' in tags else 20,explosive=('Rocket' in name or 'Grenade Launcher' in name),blast=int(blast[1]) if blast else 0,terrain_multiplier=2 if 'Melting' in tags else 1,vehicle_multiplier=2 if 'double damage against Vehicles' in text else 1,electronic=name not in ('Kick','Stomp','Crushing Blow','Unarmed Strike'),two_handed='Two-Handed' in tags)

# Small explicit registry; actions not listed remain unsupported or partial.
CHARGES={
 'Rebel Marksman':('Prepared Shot',Weapon('Prepared Shot',7,Damage(3,10,3),300,900,ignore_cover=2),1,True),
 'Death Trooper':('Charged Shot',Weapon('Charged Shot',7,Damage(5,10,4),150,600,ignore_cover=4),None,False),
 'Rebel SpecForce Operative: Sniper':('Precision Elimination',Weapon('Precision Elimination',9,Damage(4,12,4),300,900,ignore_cover=4),1,True)}
# range, radius, damage, DC, stat, uses, push, minimum range
AREAS={
 'B2 Super Battle Droid': [('Wrist Rocket',60,10,Damage(2,6),12,'dex',1,0,0)],
 'Rebel Grenadier':[('Fragmentation Rocket',100,10,Damage(3,6),13,'dex',2,0,0),('Concussion Grenade',30,10,Damage(2,4),13,'str',1,10,0)],
 'Death Trooper':[('Concussion Grenade',30,10,Damage(2,4),14,'str',1,10,0)],
 'AT-DT':[('Artillery Cannon',300,10,Damage(4,6),15,'dex',None,0,40)],
 'AT-ST':[('Concussion Launcher',90,10,Damage(3,6),15,'str',2,10,0)]}

def enemy(key,uid,pos,specialization=None):
    e=next(e for e in ENEMIES if key in (e['id'],e['name']))
    if e['name']=='Rebel SpecForce Operative' and specialization not in ('Infiltrator','Sniper','Demolitionist','Commander'):raise ValueError('SpecForce specialization required')
    actions=[a for a in e['actions'] if ' — ' not in a['name'] or a['name'].startswith(str(specialization)+' — ')]
    weapons=[]
    for action in actions:
        if action['type']!='action':continue
        w=weapon_from_text(action['name'],action['description'])
        if w:
            if e['name']=='Clone Commando':w=replace(w,attacks=2 if 'twice per Attack action' in action['description'] else 1)
            if e['name']=='Sith Assassin':w=replace(w,crit=19)
            if e['name'] in ('Heavy Stormtrooper','TX-225 Occupier'):w=replace(w,terrain_multiplier=w.terrain_multiplier*2)
            if e['name']=='Purge Trooper':w=replace(w,mods=w.mods|{'cortosis-weave'})
            if e['name']=='Rebel SpecForce Operative' and specialization=='Sniper' and 'Sniper Rifle' in w.name:w=replace(w,normal=w.long)
            weapons.append(w)
    traits=set(e['traits']);name=e['name']+(': '+specialization if specialization else '')
    if e['name']=='Sith Assassin':traits.add('Initiative Advantage')
    if e['name']=='MagnaGuard':traits.add('Unyielding HP')
    if e['name']=='Rebel Ambusher':traits.add('Rebel Ambush')
    if specialization=='Infiltrator':traits.add('SpecForce Ambush')
    if e['name'] in ['ARC Trooper','BX Commando Droid']:traits.add('Opening Advantage')
    if e['name']=='Droideka':traits.add('Stationary Accuracy')
    attack_count=4 if any('Four-Armed Assault' in a['name'] for a in actions) else 2 if any(a['name'].endswith('Extra Attack') for a in actions) else 1
    a=Actor(uid,name,'enemy',pos,e['hp'],e['ac'],int(re.search(r'\d+',e['speed'])[0]),{s:e[s] for s in STATS},tuple(weapons),frozenset(traits),size=e['size'],attacks=attack_count,shields=e.get('shields',0))
    return a

def parse_pregens():
    text=(DATA/'pregens.md').read_text(encoding='utf-8');out={}
    for block in re.split(r'^## ',text,flags=re.M)[2:]:
        header=block.splitlines()[0]
        if ' — ' not in header:continue
        name,sub=header.split(' — ',1)
        m=re.search(r'\*\*HP\*\* (\d+) · \*\*AC\*\* (\d+) · \*\*Initiative\*\* ([+-]\d+) · \*\*Movement\*\* (\d+)ft',block)
        if not m:continue
        scores=re.search(r'^\| (\d+) \([+-]\d+\) \| (\d+) \([+-]\d+\) \| (\d+) \([+-]\d+\) \| (\d+) \([+-]\d+\) \| (\d+) \([+-]\d+\) \| (\d+) \([+-]\d+\) \|',block,re.M)
        saves=re.search(r'\*\*Saving throws:\*\* ([^\n]+)',block)
        weapons=[]
        for line in block.split('### Weapon attacks\n')[1].split('\n### ')[0].splitlines():
            wm=re.match(r'- (.*?): ([+-]\d+) to hit; (\d+)d(\d+)\s*([+-]\d+)?(?: / (\d+)d(\d+)([+-]\d+) \(2H\))?; (\d+)(?:/(\d+))?\s*ft[^;]*;\s*(.*)',line)
            if not wm or 'GM loan' in wm[1]:continue
            # group indexes: 1 name,2 attack,3 count,4 sides,5 flat,6/7/8 versatile,9 normal,10 long,11 tags
            tags=frozenset(t for t in TAGS if t in wm[11]);melee=not wm[10]
            count,sides,flat=(int(wm[6]),int(wm[7]),int(wm[8])) if wm[6] else (int(wm[3]),int(wm[4]),int(wm[5] or 0))
            weapons.append(Weapon(wm[1],int(wm[2])+(1 if 'Melting' in tags else 0),Damage(count,sides,flat),int(wm[9]),int(wm[10] or 0),not melee,tags,crit=19 if 'Vibrocutter' in tags else 20,terrain_multiplier=2 if 'Melting' in tags else 1,two_handed=bool(wm[6] or 'Two-Handed' in tags or wm[1] in ['Blaster Rifle','Shard Cannon'])))
        style=next((s['name'] for s in CLASSES['fightingStyles'] if '\n### '+s['name']+'\n' in block),'')
        out[sub]={'name':name,'hp':int(m[1]),'ac':int(m[2]),'initiative':int(m[3]),'speed':int(m[4]),'scores':dict(zip(STATS,map(int,scores.groups()))),'saves':{s.lower():int(v) for s,v in re.findall(r'(STR|DEX|CON|INT|WIS|CHA) ([+-]\d+)',saves[1])},'weapons':tuple(weapons),'style':style,'stance':next((s['name'] for s in CLASSES['lightsaberStances'] if '\n### '+s['name']+'\n' in block),'')}
    return out
PREGENS=parse_pregens()

def pregen(sub,uid,pos,loan=False):
    p=PREGENS[sub];weapons=p['weapons']
    if sub=='Sniper' and loan:weapons+=(Weapon('Blaster Rifle (GM loan)',7,Damage(1,8,4),150,600,two_handed=True),)
    a=Actor(uid,p['name'],'pc',pos,p['hp'],p['ac'],p['speed'],p['scores'].copy(),weapons,saves=p['saves'].copy(),pb=3,style=p['style'],stance=p['stance'],subclass=sub,attacks=2 if sub in ('Sentinel','Guardian','Commando','Powertech','Mercenary','Gunslinger','Scoundrel') else 1,important=True,initiative_bonus=p['initiative']-(p['scores']['dex']-10)//2,resources={'bacta_patch':1,**({'Focus':0,'FP':5} if sub in ('Sentinel','Guardian') else {}),**({'surge':1} if sub in ('Commando','Vanguard') else {})},traits=frozenset(({'Surprise immune'} if sub in ('Operative','Sniper') else set()) | ({'Sniper half cover talent'} if sub=='Sniper' else set())))
    from .progression import initialize
    a.hit_dice=5;a.hit_die=10 if sub in ('Sentinel','Guardian','Commando','Vanguard','Marauder','Juggernaut') else 8
    return initialize(a)
PATCH=Damage(2,4,2)
