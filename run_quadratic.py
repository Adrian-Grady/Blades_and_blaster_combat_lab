import csv,itertools,math,json,time,argparse
from collections import Counter
from fractions import Fraction
from concurrent.futures import ProcessPoolExecutor,as_completed
from pathlib import Path
from run_doctrines import roster,NAMES
from run_ep import safe,EP,LEVELS
KS=tuple(map(Fraction,['0','.10','.15','.25']))
def budget(lv,k):return math.floor(20*lv+4*k*max(0,lv-5)*(lv-17))
def adjust(f,d,lv,target):
 base=roster(f,d,lv);line=NAMES[f][0]
 if target==20*lv:return base
 if d=='quantity':return [(line,None)]*(target//EP[line])
 if target>20*lv:return base+[(line,None)]*((target-sum(EP[n] for n,s in base))//EP[line])
 counts=Counter(n for n,s in base);names=list(counts);ratio=target/(20*lv);best=None;winner=None
 for vals in itertools.product(*(range(counts[n]+1) for n in names)):
  c=Counter(dict(zip(names,vals)));cost=sum(EP[n]*v for n,v in c.items())
  if cost>target:continue
  c[line]+=(target-cost)//EP[line];cost=sum(EP[n]*v for n,v in c.items())
  if not cost or not any(v for n,v in c.items() if n!=line):continue
  distinct=sum(v>0 for n,v in c.items() if n!=line)
  delta=sum(abs(c[n]-counts[n]*ratio)*EP[n] for n in set(c)|set(counts))
  score=(-round(delta,8),distinct,cost,-sum(abs(c[n]-counts[n]) for n in set(c)|set(counts)))
  if best is None or score>best:best=score;winner=c
 if winner is None:return [(line,None)]*(target//EP[line])
 rem=winner.copy();out=[]
 for n,s in base:
  if rem[n]>0:out.append((n,s));rem[n]-=1
 out.extend((n,None) for n,v in rem.items() for _ in range(v));return out

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--out',default='quadratic_results');ap.add_argument('--workers',type=int,default=4);a=ap.parse_args();out=Path(a.out);out.mkdir(exist_ok=True)
 old=list(csv.DictReader(open('results/battles.csv')))
 def rowkey(r):return (r['faction'],r['doctrine'],int(r['level']),r['party'],r['map'],int(r['seed']))
 existing={rowkey(r):r for r in old};jobs={};refs=[];rosters=[]
 for k in KS:
  for f,d,lv in itertools.product(NAMES,('quantity','quality','combined'),LEVELS):
   base=roster(f,d,lv);target=budget(lv,k);ro=adjust(f,d,lv,target);ep=sum(EP[n] for n,s in ro);assert 0<ep<=target
   rosters.append(dict(k=str(float(k)),faction=f,doctrine=d,level=lv,target=target,ep=ep,units=len(ro),roster='; '.join(f'{n} x{v}' for n,v in Counter(n for n,s in ro).items())))
   for p,mp,seed in itertools.product(('mixed','mobile'),('open','cover'),range(12001,12005)):
    key=(f,d,lv,p,mp,seed);simkey=(f,lv,p,mp,seed,tuple(ro));reused=(ro==base);refs.append((str(float(k)),target,key,simkey,reused))
    if not reused and simkey not in jobs:jobs[simkey]=dict(group='quadratic',doctrine=d,level=lv,party=p,map=mp,faction=f,seed=seed,ro=ro,surprise=False,tier=100,approach='generalist',mode='competent',route=False)
 with (out/'rosters.csv').open('w',newline='') as f:w=csv.DictWriter(f,fieldnames=list(rosters[0]));w.writeheader();w.writerows(rosters)
 print(f'{len(refs)} curve records; {len(jobs)} new unique jobs; {sum(r[-1] for r in refs)} baseline reuse',flush=True)
 t=time.monotonic();done={};errors=[]
 with ProcessPoolExecutor(max_workers=a.workers) as pool:
  fs={pool.submit(safe,j):key for key,j in jobs.items()}
  for i,fu in enumerate(as_completed(fs),1):
   j,res,err=fu.result();key=fs[fu]
   if err:errors.append((key,err))
   else:done[key]=res[0][0]
   if i%64==0 or i==len(fs):print(i,len(fs),'errors',len(errors),'seconds',round(time.monotonic()-t,1),flush=True)
 (out/'errors.json').write_text(json.dumps(errors,indent=2));assert not errors
 rows=[]
 for k,target,key,simkey,reused in refs:
  r=dict(existing[key] if reused else done[simkey]);r.update(k=k,target=target,budget=target,actual_pct=100*int(r['ep'])/target,doctrine=key[1],reused_baseline=int(reused));rows.append(r)
 with (out/'battles.csv').open('w',newline='') as f:w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
 (out/'counts.json').write_text(json.dumps(dict(records=len(rows),new_jobs=len(jobs),reused_baseline=sum(r[-1] for r in refs),unique_new=len(done)),indent=2))
if __name__=='__main__':main()
