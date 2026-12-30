"""Alpha 4 integration matrix; deliberately NOT an EP balance test."""
import csv,json
from dataclasses import asdict
from collections import Counter
from bblab.scenarios import maps,run,scenario,Objective,PARTIES
from bblab.catalogue import enemy,pregen,PREGENS,ENEMIES
from bblab.companions import add
from bblab.operations import route,Stage
from bblab.gear import configure_weapon,configure_armor
rows=[];counts=Counter()
def record(label,row,e):
    rows.append({'case':label,**row});counts.update(e.metrics);print(label,flush=True)
import sys
output="alpha4_part_"+sys.argv[1]+".json"
parts=["for i,sub in enumerate(PREGENS):\n    board=maps('open');p=pregen(sub,'p',(5,15,0));a=[p,enemy('B1 Battle Droid','b',(25,15,0))];add(a,board)\n    r,e=run(board,a,seed=200+i,objective=Objective('clear',8));record('subclass:'+sub,r,e)\n", "for i,data in enumerate(ENEMIES):\n    name=data['name'];specs=['Infiltrator','Sniper','Demolitionist','Commander'] if name=='Rebel SpecForce Operative' else [None]\n    for j,s in enumerate(specs):\n        board=maps('cover');a=[pregen(sub,f'p{k}',(5,10+5*k,0)) for k,sub in enumerate(PARTIES['mixed'])]\n        a.append(enemy(name,'e',(45,15,0),s))\n        if name in ('T-1 Tactical Droid','ST-X Super Tactical Droid','Clone Sergeant','Stormtrooper Sergeant','Rebel Cell Commander') or s=='Commander':\n            escort='B1 Battle Droid' if 'Droid' in name else 'Clone Trooper' if name.startswith('Clone') else 'Stormtrooper' if name.startswith('Storm') else 'Rebel Ambusher' if not s else 'Rebel SpecForce Operative'\n            for k in range(3):a.append(enemy(escort,f'e{k}',(45,20+5*k,0),'Infiltrator' if s else None))\n        r,e=run(board,a,seed=300+i*4+j,objective=Objective('clear',8));record('enemy:'+name+((':'+s) if s else ''),r,e)\n", "for party in ('mixed','mobile','defensive','alternate','companion'):\n    for surprise in (False,True):\n        r,e=scenario(party,'rebels','cover',surprise,seed=450,mode='competent');record('party:'+party+':'+str(surprise),r,e)\n", "for level in (1,3,5,8,12,16,18):\n    for faction in ('republic','droids','imperials','rebels'):\n        r,e=scenario('mixed',faction,'cover',False,level,seed=500+level,mode='competent');record(f'level:{level}:{faction}',r,e)\n", "for boardname in ('open','cover','urban','fortified','industrial','long','corridor'):\n    r,e=scenario('mobile','rebels',boardname,seed=600,mode='cautious');record('map:'+boardname,r,e)\n", "for objective in ('extract','hold'):\n    r,e=scenario('alternate','clones','urban',seed=700,mode='competent',objective_kind=objective);record('objective:'+objective,r,e)\n", "board=maps('cover');a=pregen('Commando','p',(5,15,0));w,cost=configure_weapon(a.weapons[0],['extended-barrel','demolition-bolts'],'blaster',4);a.weapons=(w,)+a.weapons[1:];configure_armor(a,['kinetic-actuators','inertial-dampeners'],6);r,e=run(board,[a,enemy('Clone Trooper','b',(45,15,0))],800,trace=True);record('gear:configured',r,e)\n"]
exec(parts[int(sys.argv[1])])

with open(output,'w') as f:json.dump(rows,f)
print('completed',len(rows))
