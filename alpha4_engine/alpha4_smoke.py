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
for i,sub in enumerate(PREGENS):
    board=maps('open');p=pregen(sub,'p',(5,15,0));a=[p,enemy('B1 Battle Droid','b',(25,15,0))];add(a,board)
    r,e=run(board,a,seed=200+i,objective=Objective('clear',8));record('subclass:'+sub,r,e)
for i,data in enumerate(ENEMIES):
    name=data['name'];specs=['Infiltrator','Sniper','Demolitionist','Commander'] if name=='Rebel SpecForce Operative' else [None]
    for j,s in enumerate(specs):
        board=maps('cover');a=[pregen(sub,f'p{k}',(5,10+5*k,0)) for k,sub in enumerate(PARTIES['mixed'])]
        a.append(enemy(name,'e',(45,15,0),s))
        if name in ('T-1 Tactical Droid','ST-X Super Tactical Droid','Clone Sergeant','Stormtrooper Sergeant','Rebel Cell Commander') or s=='Commander':
            escort='B1 Battle Droid' if 'Droid' in name else 'Clone Trooper' if name.startswith('Clone') else 'Stormtrooper' if name.startswith('Storm') else 'Rebel Ambusher' if not s else 'Rebel SpecForce Operative'
            for k in range(3):a.append(enemy(escort,f'e{k}',(45,20+5*k,0),'Infiltrator' if s else None))
        r,e=run(board,a,seed=300+i*4+j,objective=Objective('clear',8));record('enemy:'+name+((':'+s) if s else ''),r,e)
for party in ('mixed','mobile','defensive','alternate','companion'):
    for surprise in (False,True):
        r,e=scenario(party,'rebels','cover',surprise,seed=450,mode='competent');record('party:'+party+':'+str(surprise),r,e)
for level in (1,3,5,8,12,16,18):
    for faction in ('republic','droids','imperials','rebels'):
        r,e=scenario('mixed',faction,'cover',False,level,seed=500+level,mode='competent');record(f'level:{level}:{faction}',r,e)
for boardname in ('open','cover','urban','fortified','industrial','long','corridor'):
    r,e=scenario('mobile','rebels',boardname,seed=600,mode='cautious');record('map:'+boardname,r,e)
for objective in ('extract','hold'):
    r,e=scenario('alternate','clones','urban',seed=700,mode='competent',objective_kind=objective);record('objective:'+objective,r,e)
board=maps('cover');a=pregen('Commando','p',(5,15,0));w,cost=configure_weapon(a.weapons[0],['extended-barrel','demolition-bolts'],'blaster',4);a.weapons=(w,)+a.weapons[1:];configure_armor(a,['kinetic-actuators','inertial-dampeners'],6);r,e=run(board,[a,enemy('Clone Trooper','b',(45,15,0))],800,trace=True);record('gear:configured',r,e)
with open('alpha4_trace.json','w') as f:json.dump([asdict(x) for x in e.events],f,indent=2)
fields=list(dict.fromkeys(k for r in rows for k in r));
with open('alpha4_results.csv','w',newline='') as f:
    w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
routes={}
for rest_kind in ('none','short','long'):
    rr,pcs=route([Stage('clones','open'),Stage('rebels','cover',False,rest_before=rest_kind)],seed=127,mode='competent');routes[rest_kind]=rr
with open('alpha4_routes.json','w') as f:json.dump(routes,f,indent=2)
print('completed',len(rows),'standalone battles;',sum(map(len,routes.values())),'route stages')
print('event counters:',dict(counts))
