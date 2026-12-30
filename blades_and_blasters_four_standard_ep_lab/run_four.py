import csv,itertools,json,time,os
from concurrent.futures import ProcessPoolExecutor,as_completed
from pathlib import Path
from run_root18 import budget18
from run_quadratic import adjust
from run_ep_routes4 import safe,EP,LEVELS,roster_string
OUT=Path('four_results')
SEQ=('republic','droids','imperial','republic')
def write(name,rows):
 with (OUT/name).open('w',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def main():
 OUT.mkdir(exist_ok=True);jobs=[];rs=[]
 for lv in LEVELS:
  target=budget18(lv);ro=[(f,adjust(f,'combined',lv,target),False) for f in SEQ]
  for i,(f,r,_) in enumerate(ro,1):
   ep=sum(EP[n] for n,s in r);assert 0<ep<=target
   rs.append(dict(level=lv,stage=i,faction=f,target=target,ep=ep,roster=roster_string(r)))
  for p in ('mixed','mobile'):
   for seed in range(17001,17013):
    jobs.append(dict(group='four_standard',cohort='fresh',level=lv,k='root18',target=target,party=p,map='cover',faction='mixed',seed=seed,ro=[],surprise=False,tier=100,approach='generalist',mode='competent',route=True,route_rosters=ro))
   if lv in (8,12,16):
    for seed in range(13001,13005):
     jobs.append(dict(group='four_standard',cohort='matched_prior',level=lv,k='root18',target=target,party=p,map='cover',faction='mixed',seed=seed,ro=[],surprise=False,tier=100,approach='generalist',mode='competent',route=True,route_rosters=ro))
 write('rosters.csv',rs);jobs.sort(key=lambda j:(j['seed'],j['level'],j['party']))
 t=time.monotonic();routes=[];stages=[];errors=[]
 with ProcessPoolExecutor(max_workers=4) as pool:
  for i,fu in enumerate(as_completed([pool.submit(safe,j) for j in jobs]),1):
   j,res,err=fu.result()
   if err:errors.append((j,err))
   else:
    a,b=res;stages.extend(a);routes.append(b)
   if i%16==0 or i==len(jobs):print(i,len(jobs),'errors',len(errors),'secs',round(time.monotonic()-t,1),flush=True)
 (OUT/'errors.json').write_text(json.dumps(errors,indent=2));assert not errors and len(routes)==len(jobs)
 write('routes.csv',sorted(routes,key=lambda r:(r['cohort'],r['level'],r['party'],r['seed'])))
 write('battles.csv',sorted(stages,key=lambda r:(r['cohort'],r['level'],r['party'],r['seed'],r['stage'])))
if __name__=='__main__':main()
