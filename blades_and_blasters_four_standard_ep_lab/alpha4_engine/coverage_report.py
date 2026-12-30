"""Generate conservative coverage inventories from the source export; no inferred full support."""
import csv
from bblab.catalogue import CLASSES,ENEMIES,CHARGES,AREAS,weapon_from_text

def write(path,rows):
    with open(path,'w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)

# All weapon actions are partial until extra effects and wielding/targeting semantics are audited.
implemented_enemy={
 ('MagnaGuard','Unyielding'),('MagnaGuard','Bodyguard'),('Sith Assassin','Predatory Opening'),
 ('Rebel Marksman','Prepared Shot'),('Death Trooper','Charged Shot'),('Rebel SpecForce Operative','Sniper — Precision Elimination'),
 ('Rebel Ambusher','Ambush'),('Rebel SpecForce Operative','Infiltrator — Shock Assault'),('Rebel SpecForce Operative','Sniper — Long-Range Training'),
 ('AT-DT','Siege Artillery'),('AT-DT','Firing Platform'),('AT-DT','Loading'),('Jedi Knight','Force Shove')}
partial_enemy={('Droideka','Deflector Shield'),('Droideka','Stable Firing Position'),('ARC Trooper','Recon Specialist'),('BX Commando Droid','Infiltration Programming'),('Clone Commando','Modular Weapons Systems'),('Rebel SpecForce Operative','Specialization')}
partial_enemy.update({
 ('T-1 Tactical Droid','Networked Leader'),('T-1 Tactical Droid','Fire!'),('T-1 Tactical Droid','Analyze Weakness'),
 ('ST-X Super Tactical Droid','Networked General'),('ST-X Super Tactical Droid','Fire Everything!'),('ST-X Super Tactical Droid','Analyze Vulnerabilities'),('ST-X Super Tactical Droid','Emergency Reinforcements'),
 ('Clone Sergeant','Inspire'),('Stormtrooper Sergeant','Direct Fire'),('AT-DP','Frontal Armor'),
 ('Clone Heavy Gunner','Suppressing Fire'),('Heavy Stormtrooper','Suppressing Fire'),('Rebel Heavy Gunner','Suppressing Fire'),
 ('Clone Combat Engineer','Blast Padding'),('Rebel SpecForce Operative','Demolitionist — Blast Padding'),
 ('Rebel Demolitionist','Demolitions Specialist'),('Rebel Demolitionist','Deploy Charge'),('Rebel Demolitionist','Remote Detonation'),
 ('Rebel SpecForce Operative','Demolitionist — Demolition Charges'),('Rebel SpecForce Operative','Demolitionist — Deploy Charge'),('Rebel SpecForce Operative','Demolitionist — Remote Detonation'),
 ('Rebel Saboteur','Ion Disruptor'),('Rebel Field Medic','Bacta Patch'),('Rebel Field Medic','Bacta Autoinjector'),('Rebel Cell Commander','Opening Volley'),('Rebel SpecForce Operative','Commander — Coordinated Strike'),
 ('Imperial Inquisitor','Spinning Deflection'),('Sith Assassin','Contemptuous Reflection'),('Jedi Knight','Saber Ward'),('Jedi Knight','Inspiring Presence')})
partial_enemy.update({
 ('ST-X Super Tactical Droid','Call Artillery'),('ST-X Super Tactical Droid','Tactical Override'),
 ('AT-RT','Exposed Pilot'),('Clone Shieldbearer','Riot Shield'),('Clone Shieldbearer','Shield Generator'),
 ('Purge Trooper','Anti-Force Training'),('Purge Trooper','Punishing Interruption'),
 ('Imperial Inquisitor','Sweeping Assault'),('Imperial Inquisitor','Force Pull'),('Imperial Inquisitor','Oppressive Presence'),
 ('Sith Assassin','Cull the Weak'),('Sith Assassin','Crippling Slash'),('Sith Assassin','Force Shroud'),('Sith Assassin','Mark for Death')})
rows=[]
for e in ENEMIES:
    for a in e['actions']:
        pair=(e['name'],a['name']);state='not implemented';note='Source retained; no automatic execution of prose.'
        if a['name'].endswith('Extra Attack') or pair in implemented_enemy or any(x[0]==a['name'] for x in AREAS.get(e['name'],[])):
            state='implemented subset';note='Explicit handler or shared rule; not necessarily optimized by policy.'
        elif pair in partial_enemy:
            state='partial';note='Some clauses represented; see README.'
        elif a['type']=='action' and weapon_from_text(a['name'],a['description']):
            state='partial';note='Attack bonus, dice, range and selected tags imported; extra effects need audit.'
        rows.append(dict(enemy=e['name'],ability=a['name'],timing=a['type'],coverage=state,notes=note,source=a['description']))
write('enemy_coverage.csv',rows)
rows=[]
for c in CLASSES['classes']:
    for owner,features in [(c['name'],c['features'])]+[(s['name'],s['features']) for s in c['subclasses']]:
        for f in features:
            n=f['name'];state='not implemented';note='Source retained; not executed.'
            if n in ('Ability Score Improvement','Subclass','Fighting Style','Lightsaber Stance','Charming Rogue','Quick Hands','Mobility Training'):
                state='profile data / partial';note='Some derived values or selections loaded; choices and full mechanics not generated.'
            if n in ('Extra Attack','Action Surge','Flow State','Dance of Blades','Crack Shot','Steady Aim'):
                state='implemented subset';note='Basic timing and mechanics represented; advanced interactions incomplete.'
            if n in ('Focus','Tactical Infiltrator'):
                state='partial';note='Focus hit generation/Flow State or Surprise immunity; conversion or initiative debuff not yet implemented.'
            if n in ('Inner Stillness','Defensive Ward','Balance Thresholds','Restorative Balance','One with the Force','Meditative Healing','There is no Death, There is the Force','Walking the Edge','Focus Abilities','Impulse Abilities','Specialized Shots','Shield Charge','Reactive Armor','Offhand Proficiency','Present in Your Pocket','Gadget Sequence','Deep Pockets, Deeper Stores','Companion Droid','Mercenary Arsenal','Contemptuous Reflection','Channel Hatred','Recklessness','Peace is a Lie, There is only Passion','Alchemical Horror','Ionizing Potential','Unlimited Power','Power Overcharge','Saber Ward'):
                state='partial';note='Alpha 2 adds explicit subsets, not all choices, scaling, triggers or interactions. See ALPHA2.md.'
            if n in ('Synergy','Emotion, yet Peace','Passion, yet Serenity','Chaos, yet Harmony','Death, yet the Force','There is no Passion, There is Serenity','Indomitable','Holo-Targeting','Relentless Assault','You Shot First','Quick Reflexes','Preternatural Targeting','Unnatural Might','Unrelenting Hatred','Contemptuous Strikes','Eternal Rage','Through Victory, my Chains are Broken','Improved Shields','Enhanced Shields','Superior Shields','Improved Extra Attack','Superior Extra Attack','Dead or Alive','Split Focus'):
                state='partial';note='Alpha 3 adds an executable or stat-profile subset; see ALPHA3.md for restrictions.'
            rows.append(dict(parent=c['name'],owner=owner,level=f['level'],feature=n,coverage=state,notes=note,source=f['description']))
write('class_coverage.csv',rows)
rows=[]
implemented={'Rifleman','Defense','Heavy Weapon Fighting','Close Quarters Shooter','Skirmisher','Suppressor','Siege Gunner','Interceptor','Bodyguard','Ambusher','Flanker','Duelist','Two-Weapon Fighting','Brawler'}
for s in CLASSES['fightingStyles']:
    state='partial' if s['name'] in implemented else 'not implemented'
    note='Shared resolver has relevant mechanics; not all equipment or target interactions implemented.' if state=='partial' else 'Not yet executed.'
    rows.append(dict(category='Fighting Style',name=s['name'],coverage=state,notes=note,source=s['description']))
for s in CLASSES['lightsaberStances']:
    state='partial' if s['name'] in {'Shii-Cho','Makashi','Soresu','Ataru','Niman','Djem So','Vapaad'} else 'not implemented'
    rows.append(dict(category='Lightsaber Stance',name=s['name'],coverage=state,notes='See README for pregen base AC and missing effects.',source=s['description']))
write('style_coverage.csv',rows)

from bblab.gear import WEAPON_MODS,ARMOR_MODS,WEAPON_SUPPORTED,ARMOR_SUPPORTED
rows=[]
for cat,mods,supported in [('weapon',WEAPON_MODS,WEAPON_SUPPORTED),('armor',ARMOR_MODS,ARMOR_SUPPORTED)]:
    for id,m in mods.items():
        rows.append(dict(category=cat,name=m['name'],coverage='partial' if id in supported else 'not implemented',notes='Explicit subset; caller supplies base category/slot capacity; see ALPHA3.md' if id in supported else 'Rejected by configuration API; no automatic effects.',source=m['description']))
write('equipment_coverage.csv',rows)

# Explicit catalogue coverage; no claim that imported choices execute automatically.
from bblab.class_actions import FORCE
from bblab.gear import CATALOGUE
rows=[]
for a in CATALOGUE['forceAbilities']:
    supported=[s for s,v in FORCE.items() if a['name'] in v]
    rows.append(dict(category='Force',name=a['name'],coverage='partial' if supported else 'not implemented',notes='Selected subclass handlers: '+', '.join(supported) if supported else 'No executable handler',source=a['description']))
for a in CATALOGUE['gadgets']:
    supported=a['name'] in ('Arc Projector','Personal Cloak','Micro-Missile Launcher','Targeting Visor')
    rows.append(dict(category='Gadget',name=a['name'],coverage='partial' if supported else 'not implemented',notes='Selected pregen handlers only' if supported else 'No executable handler',source=a['description']))
write('ability_catalogue_coverage.csv',rows)
rows=[]
for tree in CLASSES['talentTrees']:
    for tier in tree['tiers']:
        for opt in tier['options']:
            # Only direct evidence of an implemented clause; other choices are manifest-only.
            known=opt['id'] in ('sentinel-t1-a','guardian-t1-a','vanguard-t1-a','sniper-t1-a','sorcerer-t1-a')
            rows.append(dict(subclass=tree['name'],tier=tier['tier'],id=opt['id'],coverage='partial / needs audit' if known else 'manifest only / not verified',source=opt['description']))
write('talent_coverage.csv',rows)
