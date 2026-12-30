"""Matched doctrine comparison using frozen Alpha 4. Requires run_ep.py from previous validation."""
import csv,json,sys,time,argparse
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor, as_completed
from collections import Counter
from run_ep import safe, EP, LEVELS
# Counts in order of names below. All rosters are at or below target budget.
NAMES={
 'imperial': ['Stormtrooper','Stormtrooper Sergeant','Heavy Stormtrooper','Imperial Probe Droid','Death Trooper','Purge Trooper','AT-RT','AT-DP','TX-225 Occupier','AT-ST'],
 'republic': ['Clone Trooper','Clone Sergeant','Clone Heavy Gunner','Clone Shieldbearer','Clone Combat Engineer','ARC Trooper','Clone Sharpshooter'],
 'droids': ['B1 Battle Droid','B2 Super Battle Droid','T-1 Tactical Droid','BX Commando Droid','Droideka','Dwarf Spider Droid','MagnaGuard']}
# shorthand roster by index, repeated indices indicate repeated creatures.
quality={
 'imperial':[[0],[2,2],[4,0,3],[4,4,2],[4,4,4,1,0],[4,4,4,4,2,2],[4,4,4,4,4,0,3]],
 'republic':[[0],[5],[5,0,0],[5,5,0,0],[5]*4,[5]*5+[0],[5]*6],
 'droids':[[0,0],[4],[4,3],[4,4,3],[4,4,4,4,0,0],[4,4,4,4,4,3],[4]*6+[1,0]]}
combined={
 'imperial':[[0],[6,1],[6,1,0,0],[9,1,2,0],[9,8,1,2,0,0],[9,8,4,2,1,6,0],[9,8,4,7,6,1,0,0]],
 'republic':[[0],[1,3],[0,1,2,4],[5,1,3,0,0],[5,5,1,3,2,2],[5,5,5,1,3,2,2,0],[5,5,5,5,1,3,2,2]],
 'droids':[[0,0],[2,1,0],[2,5,1,0,0],[2,5,4,1,0,0],[2,5,4,3,1,1,1,0,0],[2,5,5,4,4,3,1,1,0,0,0],[2,5,5,4,4,3,3,1,1,0,0]]}
# Some droid mixed combinations above exceed target: replace with close under-budget mixes.
combined['droids'][2]=[2,5,1,0] # 95
combined['droids'][4]=[2,5,4,3,1,1,1,0] # 239
combined['droids'][5]=[2,5,5,4,4,3,1,1,0,0] # 320
combined['droids'][6]=[2,5,5,4,4,3,3,1,1,0] # 357
# Use line infantry only in quantity. Droid costs have 0-4 EP rounding gaps.
def roster(f,d,lv):
 i=LEVELS.index(lv); names=NAMES[f]
 indices=([0]*(20*lv//EP[names[0]]) if d=='quantity' else (quality if d=='quality' else combined)[f][i])
 ro=[(names[k],None) for k in indices]; total=sum(EP[n] for n,_ in ro)
 # fill spare points with ordinary infantry, but do not exceed budget.
 while total+EP[names[0]]<=20*lv:ro.append((names[0],None));total+=EP[names[0]]
 assert 0<total<=20*lv,(f,d,lv,total)
 return ro

def main():
 p=argparse.ArgumentParser();p.add_argument('--factions',nargs='+',default=list(NAMES));p.add_argument('--seeds',type=int,default=4);p.add_argument('--seed-start',type=int,default=12001);p.add_argument('--out',required=True);p.add_argument('--workers',type=int,default=4);p.add_argument('--levels',nargs='+',type=int,default=LEVELS);args=p.parse_args()
 jobs=[];rosters=[]
 for f in args.factions:
  for lv in args.levels:
   for d in ['quantity','quality','combined']:
    ro=roster(f,d,lv);ep=sum(EP[n] for n,_ in ro)
    rosters.append(dict(faction=f,level=lv,doctrine=d,budget=20*lv,ep=ep,units=len(ro),roster='; '.join(f'{n} x{c}' for n,c in Counter(n for n,_ in ro).items())))
    for party in ('mixed','mobile'):
     for mp in ('open','cover'):
      for seed in range(args.seed_start,args.seed_start+args.seeds):
       jobs.append(dict(group='doctrine',doctrine=d,level=lv,party=party,map=mp,faction=f,seed=seed,ro=ro,surprise=False,tier=100,approach='generalist',mode='competent',route=False))
 jobs.sort(key=lambda j:(j['seed'],j['level'],j['faction'],j['doctrine'],j['party'],j['map']))
 out=Path(args.out);out.mkdir(parents=True,exist_ok=True)
 with (out/'rosters.csv').open('w',newline='') as f:w=csv.DictWriter(f,fieldnames=list(rosters[0]));w.writeheader();w.writerows(rosters)
 t=time.monotonic();n=0;err=0
 with (out/'battles.csv').open('w',newline='') as bf,(out/'errors.jsonl').open('w') as ef,ProcessPoolExecutor(max_workers=args.workers) as pool:
  bw=None
  futures=[pool.submit(safe,j) for j in jobs]
  for fu in as_completed(futures):
   j,res,error=fu.result();n+=1
   if error:err+=1;ef.write(json.dumps({'job':j,'error':error})+'\n');ef.flush()
   else:
    rows,rr=res
    if bw is None:bw=csv.DictWriter(bf,fieldnames=list(rows[0]));bw.writeheader()
    bw.writerows(rows);bf.flush()
   if n%32==0 or n==len(jobs):print(f'{n}/{len(jobs)} errors={err} elapsed={time.monotonic()-t:.1f}s',flush=True)
if __name__=='__main__':main()
