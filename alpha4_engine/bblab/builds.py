"""Source-derived benchmark stat profiles (not fully executable character sheets).
Fixed pregen starting arrays; additional ASIs and sequential talent selections are
explicit. Base-only levels do not receive subclass actions. No campaign wealth
or magic ability completion is inferred from level.
"""
import re
from .catalogue import CLASSES,PREGENS,DATA,STATS,pregen
from .gear import CATALOGUE,catalogue_weapon
from .progression import initialize
from .model import IllegalAction
from .class_actions import FORCE
MILESTONES=(1,3,5,8,12,16,18)
PARENT={s['name']:c for c in CLASSES['classes'] for s in c['subclasses']}
TALENTS={s['name']:s for s in CLASSES['talentTrees']}
BLOCKS={b.splitlines()[0].split(' — ')[1]:b for b in re.split(r'^## ',(DATA/'pregens.md').read_text(encoding='utf-8'),flags=re.M)[2:] if ' — ' in b.splitlines()[0]}

def profile(sub,uid,pos,level,approach='generalist'):
    if sub not in PREGENS or level not in range(1,19) or approach not in ('generalist','combat','utility'):raise IllegalAction('unknown profile')
    c=PARENT[sub];block=BLOCKS[sub];p=PREGENS[sub];a=pregen(sub,uid,pos)
    match=re.search(r'Starting array: ([\d, ]+) \(STR/DEX/CON/INT/WIS/CHA\)\. ASI: (\w+) \+2',block)
    scores=dict(zip(STATS,map(int,match[1].split(','))));first=match[2].lower();asis=[]
    # First ASI is the published pregen choice. Later increases cap scores at 20.
    prefs={'generalist':[first,'con','dex','wis','int','cha','str'],'combat':[first,'dex','con','str','wis','cha','int'],'utility':[first,'int','wis','cha','con','dex','str']}[approach]
    for milestone in (4,8,12,16):
        if level<milestone:break
        choices=[]
        for _ in range(2):
            stat=next(k for k in prefs if scores[k]<20);scores[stat]+=1;choices.append(stat)
        asis.append({'level':milestone,'increases':choices})
    a.level=level;a.scores=scores;a.pb=2+(level-1)//4;a.hit_die=int(c['hitDie'][2:]);a.hit_dice=level
    a.max_hp=a.hp=a.hit_die+a.mod('con')+(level-1)*(a.hit_die//2+1+a.mod('con'))
    a.saves={k:a.mod(k)+(a.pb if any(x.lower().startswith(k) for x in c['savingThrows']) else 0) for k in STATS}
    gearline=re.search(r'\*\*Starting gear:\*\* ([^\n]+)',block)[1];armor=next((x for x in sorted(CATALOGUE['armors'],key=lambda x:-len(x['name'])) if x['name'] in gearline),None)
    a.ac=int(armor['ac'].split()[0]) if armor else 10
    if armor and 'Dex' in armor['ac']:a.ac+=min(2,a.dex) if 'max +2' in armor['ac'] else a.dex
    if not armor:a.ac+=a.dex+(a.mod('cha') if c['name']=='Smuggler' else 0)
    if a.stance=='Soresu':a.ac+=1
    a.weapons=tuple(catalogue_weapon(a,w.name,w.two_handed) for w in p['weapons']);a.speed=30+(10 if sub=='Sentinel' and level>=3 else 0)+(10 if sub=='Sentinel' and level>=4 else 0)
    # Shadow Centered movement is applied by the engine, not baked into speed.
    a.initiative_bonus=2 if c['name']=='Smuggler' and level>=2 else 0
    a.attacks=2 if level>=5 and c['name'] in ('Jedi Knight','Smuggler','Bounty Hunter') else 1
    if sub=='Commando' and level>=5:a.attacks=4 if level>=18 else 3 if level>=11 else 2
    if sub=='Vanguard' and level>=11:a.attacks=2
    a.actions_per_turn=2 if c['name']=='Trooper' and level>=18 else 1
    a.resources={'bacta_patch':1};a.traits=frozenset(({'Surprise immune'} if c['name']=='Agent' and level>=5 else set())|({'Sniper half cover talent'} if sub=='Sniper' and level>=4 else set()))
    a.subclass=sub if level>=3 else ''
    if level>=3:initialize(a)
    else:
        if c['name'] in ('Jedi Knight','Sith Warrior'):a.resources['FP']=level
        if c['name'] in ('Jedi Consular','Sith Inquisitor'):a.resources['FP']=2*level
        if c['name']=='Jedi Knight' and level>=2:a.resources['Focus']=0
        if c['name']=='Sith Warrior':a.resources['Rage']=0
        if c['name']=='Trooper':a.resources['EC']=2*level;a.resources['surge']=int(level>=2)
        if c['name']=='Smuggler':a.resources['Energy']=100
    if sub=='Shadow' and level>=10:a.resources.update(Focus=8,Impulse=8)
    a.resource_max=dict(a.resources)
    first_talent=re.search(r'### Tier 1 Talent ([AB])',block)[1];talents=[]
    for i,m in enumerate((4,8,12,16)):
        if level>=m:
            opt=TALENTS[sub]['tiers'][i]['options'][0 if (i and approach!='utility') or (not i and first_talent=='A') else 1];talents.append({'id':opt['id'],'description':opt['description']})
    # All known Force slots are accounted for in the manifest. Unimplemented selections
    # are never considered executable merely because they are known.
    available=CATALOGUE['forceAbilities'];allowed={'universal','light'} if c['name'].startswith('Jedi') else {'universal','dark'}
    selected=[n for n in re.findall(r'^\*\*(.*?)\*\* — Cost:',block,re.M) if any(x['name']==n and x['alignment'] in allowed for x in available)]
    known=[]
    if c['name'] in ('Jedi Knight','Jedi Consular','Sith Warrior','Sith Inquisitor'):
        limit=level+2 if c['name']=='Jedi Consular' else level
        # First choose supported pregen abilities when possible; remaining slots favor original selection.
        chosen=list(dict.fromkeys([n for n in selected if n in FORCE.get(sub,set())]+selected+[x['name'] for x in available if x['alignment'] in allowed]))
        known=chosen[:limit]
    a.known_force=frozenset(known);a.build_talents=tuple(t['id'] for t in talents);a.parent_class=c['name']
    a.speed=30+10*int(sub=='Sentinel' and level>=3)+10*int('sentinel-t1-a' in a.build_talents)
    a.traits=frozenset(t for t in a.traits if t!='Sniper half cover talent')
    if sub=='Mercenary' and level>=3:a.resources['vent']=a.resource_max['vent']=1+int('mercenary-t1-a' in a.build_talents)
    if sub=='Commando' and level>=3:a.selected_class_abilities=('Piercing Shot','Full Auto')+ (('Sonic Shot','Shredding Shot') if level>=7 else ())
    if sub=='Vanguard' and level>=3:a.selected_class_abilities=('Harpoon','Riot Strike')
    if 'guardian-t4-b' in a.build_talents:a.known_force|={'Battle Meditation'}
    if 'sentinel-t4-a' in a.build_talents:a.known_force|={'Force Leap'}
    # Source-derived alternative combat loadouts. Replaces the legacy gadget pool rather than granting free gadgets.
    if c['name'] in ('Agent','Bounty Hunter'):
        from .gadgets_extra import equip,DATA as GADGETS
        cap=level*(2 if sub=='Operative' and level>=3 else 1)
        for key in ('arc','cloak','web','missile','jetpack'):
            a.resources.pop(key,None);a.resource_max.pop(key,None)
        if sub=='Sniper' and level>=3:cap=max(0,cap-1) # reserve Targeting Visor slot
        prefs_g={'generalist':('Micro-Missile Launcher','Web Launcher','Grappling Hook','Smoke Projector','Enhanced Sensor Suite'), 'combat':('Macro-Missile Launcher','Carbonite Capsule','Flamethrower','Ionic Pulsar','Micro-Missile Launcher'), 'utility':('Enhanced Sensor Suite','Smoke Projector','Grappling Hook','Web Launcher','Micro-Missile Launcher')}[approach]
        chosen_g=[];remaining=cap
        for name in prefs_g:
            if GADGETS[name]['slots']<=remaining:chosen_g.append(name);remaining-=GADGETS[name]['slots']
        equip(a,chosen_g,cap)
    a.skills=tuple([n.strip() for n in re.findall(r'([A-Za-z ]+) [+-]\d+',re.search(r'\*\*Skills:\*\* ([^\n]+)',block)[1])]) if re.search(r'\*\*Skills:\*\* ([^\n]+)',block) else ()
    return a,{'subclass_path':sub,'class':c['name'],'subclass':a.subclass,'level':level,'approach':approach,'scores':scores,'pb':a.pb,'hp':a.hp,'ac':a.ac,'movement_base':a.speed,'weapons':[w.name for w in a.weapons],'starting_gear':gearline,'asi':asis,'talents':talents,'known_force':sorted(a.known_force),'equipped_catalogue_gadgets':list(a.gadgets), 'selected_class_abilities':list(a.selected_class_abilities),'supported_force_subset':[x for x in known if x in FORCE.get(sub,set()) and level>=3],'gadget_capacity':level*(2 if sub=='Operative' and level>=3 else 1) if c['name'] in ('Agent','Bounty Hunter') else 3 if c['name']=='Trooper' and level>=7 else 0,'warning':'Statistical profile, not a complete legal loadout or complete talent execution.'}
