import csv,itertools,math,json,time
from fractions import Fraction
from pathlib import Path
from collections import Counter
from concurrent.futures import ProcessPoolExecutor,as_completed
from run_quadratic import adjust,budget
from run_doctrines import NAMES
from run_ep import safe,EP,LEVELS
from run_ep_routes import safe as route_safe
OUT=Path('root18_results')
def budget18(lv):return 20*lv+max(0,lv-5)*(lv-18)
def read(path):return list(csv.DictReader(open(path)))
def write(name,rows):
 with (OUT/name).open('w',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def key(r):return (r['faction'],r['doctrine'],int(r['level']),r['party'],r['map'],int(r['seed']))
def main():
 OUT.mkdir(exist_ok=True)
 existing={}
 for r in read('quadratic_results/battles.csv'):
  f,d,lv,p,mp,seed=key(r);ro=tuple(adjust(f,d,lv,budget(lv,Fraction(r['k']))));existing[(f,lv,p,mp,seed,ro)]=r
 refs=[];jobs={};rosters=[]
 for f,d,lv in itertools.product(NAMES,('quantity','quality','combined'),LEVELS):
  target=budget18(lv);ro=tuple(adjust(f,d,lv,target));ep=sum(EP[n] for n,s in ro);assert 0<ep<=target
  rosters.append(dict(faction=f,doctrine=d,level=lv,target=target,ep=ep,units=len(ro),roster='; '.join(f'{n} x{v}' for n,v in Counter(n for n,s in ro).items())))
  for p,mp,seed in itertools.product(('mixed','mobile'),('open','cover'),range(12001,12005)):
   sk=(f,lv,p,mp,seed,ro);refs.append((d,target,sk))
   if sk not in existing and sk not in jobs:jobs[sk]=dict(group='root18',doctrine=d,level=lv,party=p,map=mp,faction=f,seed=seed,ro=ro,surprise=False,tier=100,approach='generalist',mode='competent',route=False)
 write('rosters.csv',rosters)
 print('New unique standalone jobs',len(jobs),'records',len(refs),flush=True)
 done={};errors=[];t=time.monotonic()
 with ProcessPoolExecutor(max_workers=4) as pool:
  fs={pool.submit(safe,j):sk for sk,j in jobs.items()}
  for i,fu in enumerate(as_completed(fs),1):
   j,res,err=fu.result();sk=fs[fu]
   if err:errors.append((sk,err))
   else:done[sk]=res[0][0]
   if i%32==0 or i==len(fs):print('standalone',i,len(fs),'errors',len(errors),'seconds',round(time.monotonic()-t,1),flush=True)
 (OUT/'errors.json').write_text(json.dumps(errors,indent=2));assert not errors
 rows=[]
 for d,target,sk in refs:
  reused=sk in existing;r=dict(existing[sk] if reused else done[sk]);r.update(k='root18',target=target,budget=target,actual_pct=100*int(r['ep'])/target,doctrine=d,reused_baseline=int(reused));rows.append(r)
 assert len(rows)==1008 and len({key(r) for r in rows})==1008
 write('battles.csv',rows)
 routes=[];stages=[];rjobs=[]
 for lv,p,seed in itertools.product((8,12,16),('mixed','mobile'),range(13001,13005)):
  target=budget18(lv);ro=[(f,adjust(f,'combined',lv,target),False) for f in ('republic','droids','imperial')]
  rjobs.append(dict(group='quadratic_route',level=lv,k='root18',target=target,party=p,map='cover',faction='mixed',seed=seed,ro=[],surprise=False,tier=100,approach='generalist',mode='competent',route=True,route_rosters=ro))
 with ProcessPoolExecutor(max_workers=4) as pool:
  for i,fu in enumerate(as_completed([pool.submit(route_safe,j) for j in rjobs]),1):
   j,res,err=fu.result()
   if err:errors.append((j,err))
   else:stages.extend(res[0]);routes.append(res[1])
   if i%8==0 or i==len(rjobs):print('routes',i,len(rjobs),'errors',len(errors),'seconds',round(time.monotonic()-t,1),flush=True)
 (OUT/'route_errors.json').write_text(json.dumps(errors,indent=2));assert not errors and len(routes)==24
 write('routes.csv',routes);write('route_battles.csv',stages)
 (OUT/'counts.json').write_text(json.dumps(dict(new_standalone=len(done),matched_records=len(rows),reused_records=sum(int(r['reused_baseline']) for r in rows),new_routes=len(routes),new_route_battles=len(stages)),indent=2))
if __name__=='__main__':main()
