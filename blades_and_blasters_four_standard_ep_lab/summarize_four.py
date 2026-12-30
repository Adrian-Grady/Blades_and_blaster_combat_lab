import csv,math,json
from pathlib import Path
from collections import defaultdict,Counter
from statistics import mean
O=Path('four_results')
def read(path):return list(csv.DictReader(open(path)))
def write(name,rr):
 with (O/name).open('w',newline='') as f:w=csv.DictWriter(f,fieldnames=list(rr[0]));w.writeheader();w.writerows(rr)
r=read(O/'routes.csv');b=read(O/'battles.csv');ids=lambda x:(x['cohort'],x['level'],x['party'],x['seed']);idx=defaultdict(list)
for x in b:idx[ids(x)].append(x)
assert len(r)==192==len(idx)==len(set(map(ids,r)))
for x in r:
 z=idx[ids(x)];assert len(z)==int(x['stages']) and int(x['deaths'])==int(z[-1]['deaths']);assert all(v['outcome']=='success' for v in z[:-1]);assert (int(x['completed'])==1)==(len(z)==4 and z[-1]['outcome']=='success');assert all(int(v['ep'])<=int(v['budget']) for v in z)
old=read('root18_results/route_battles.csv');base={(x['level'],x['party'],x['seed'],x['stage']):x for x in old};match=[x for x in b if x['cohort']=='matched_prior' and int(x['stage'])<=3];diff=[]
for x in match:
 key=tuple(x[k] for k in ('level','party','seed','stage'));p=base.get(key)
 if not p or any(x[k]!=p[k] for k in ('outcome','rounds','hp_remaining','deaths','downed','ep','roster')):diff.append(key)
print('prior prefix',len(match),len(base),'mismatches',len(diff))
print('battles',len(b))
def summary(group,label,stage):
 # Carry forward endpoint of failed/timeout route, so all started routes remain denominator.
 e=[idx[ids(x)][min(stage,len(idx[ids(x)]))-1] for x in group];n=len(e)
 ds=[int(x['deaths']) for x in e];dead=sum(d>0 for d in ds);tpk=sum(x['active_pcs']=='0' for x in e);completed=sum(int(g['stages'])>=stage and x['outcome']=='success' for g,x in zip(group,e));attempted=sum(int(x['stages'])>=stage for x in group)
 return dict(group=label,stage=stage,n=n,attempted=attempted,completed=completed,any_death=dead,any_down=sum(int(x['any_down']) for x in e),all_incapacitated=tpk,all_dead=sum(d==4 for d in ds),total_deaths=sum(ds),timeout=sum(x['outcome']=='timeout' for x in e),mean_hp_pct=round(mean(100*int(x['hp_remaining'])/int(x['hp_max']) for x in e),3),death_distribution=';'.join(f'{i}:{ds.count(i)}' for i in range(5)))
fresh=[x for x in r if x['cohort']=='fresh'];prior=[x for x in r if x['cohort']=='matched_prior'];groups=[('fresh_all',fresh),('fresh_mid',[x for x in fresh if int(x['level']) in (8,12,16)]),('matched_prior',prior)]+[(f'level_{l}',[x for x in fresh if int(x['level'])==l]) for l in (1,3,5,8,12,16,18)]
rows=[summary(g,label,s) for label,g in groups for s in range(1,5)];write('summary.csv',rows)
for x in rows:print(x)
(O/'verification.json').write_text(json.dumps(dict(routes=len(r),battles=len(b),fresh_routes=len(fresh),matched_routes=len(prior),prior_stage_count=len(base),matched_prefix_rows=len(match),prior_mismatch_keys=diff),indent=2))
