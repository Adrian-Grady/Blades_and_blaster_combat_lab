"""Small, reproducible integration matrix, not a balance study."""
import csv,json,time
from dataclasses import asdict
from bblab.scenarios import scenario
from bblab.operations import route,Stage
rows=[]
# Full roster smoke, both PC and enemy implementations are partial.
for level in [1,3,5,8,12,16,18]:
    for seed in [101,102]:
        for faction in ['republic','rebels']:
            r,e=scenario('mixed',faction,'cover',faction=='rebels',level,seed,'basic');rows.append(r)
for map_name in ['open','cover','urban','fortified','industrial','long','corridor']:
    r,e=scenario('mobile','rebels',map_name,False,None,123,'competent');rows.append(r)
for roster in ['droids','imperials','specforce','commando','walker','artillery']:
    r,e=scenario('defensive',roster,'cover',False,None,124,'basic');rows.append(r)
for objective in ['extract','hold']:
    r,e=scenario('alternate','clones','urban',False,None,125,'competent',objective,True);rows.append(r)
# Exercise Alchemist loader too, though companion is intentionally not implemented yet.
r,e=scenario('companion','rebels','open',True,None,126,'basic');rows.append(r)
with open('smoke_results.csv','w',newline='') as f:
    w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
rr,pcs=route([Stage('clones','open'),Stage('rebels','cover',True)],seed=127,mode='basic')
with open('smoke_route.json','w') as f:json.dump(rr,f,indent=2)
row,e=scenario('mobile','rebels','cover',True,None,128,'competent',trace=True)
with open('example_event_log.json','w') as f:json.dump({'summary':row,'events':[asdict(x) for x in e.events]},f,indent=2)
print('completed',len(rows),'scenarios;',len(rr),'route stages; 1 traced scenario')
