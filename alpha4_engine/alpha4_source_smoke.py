"""Exercise source-derived profiles; not a balance test."""
import csv
from bblab.builds import profile, MILESTONES, PREGENS
from bblab.scenarios import maps,run,scenario,Objective
from bblab.catalogue import enemy
from bblab.companions import add
rows=[]
for i,sub in enumerate(PREGENS):
    for lv in MILESTONES:
        board=maps('open');a,m=profile(sub,'p',(5,15,0),lv);actors=[a,enemy('B1 Battle Droid','b',(25,15,0))];add(actors,board)
        r,e=run(board,actors,seed=100+i*19+lv,objective=Objective('clear',6));rows.append({'case':sub,'level':lv,'profile':'source_stat_partial',**r})
for lv in MILESTONES:
    r,e=scenario('alternate','rebels','cover',level=lv,profile_kind='source',seed=200+lv);rows.append({'case':'alternate party',**r})
with open('alpha4_source_results.csv','w',newline='') as f:
    w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in rows for k in r)));w.writeheader();w.writerows(rows)
print('completed',len(rows),'source profile fixtures')
