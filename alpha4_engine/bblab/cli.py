import argparse,csv,json
from dataclasses import asdict
from pathlib import Path
from .scenarios import scenario,PARTIES,ROSTERS
from .catalogue import ENEMIES,CLASSES,PREGENS,CHARGES,AREAS,weapon_from_text

def main():
    p=argparse.ArgumentParser(description='B&B experimental shared engine. Partial mechanics only; do not use for final balance pricing.')
    p.add_argument('--party',choices=PARTIES,default='mixed');p.add_argument('--roster',default='clones')
    p.add_argument('--map',choices=['open','cover','urban','fortified','industrial','long','corridor'],default='cover')
    p.add_argument('--level',type=int,choices=[1,3,5,8,12,16,18],help='use legacy proxy and faction roster rather than pregens')
    p.add_argument('--profile',choices=['legacy','source'],default='legacy',help='source: derived stat profiles, not full legal loadouts');p.add_argument('--approach',choices=['generalist','combat','utility'],default='generalist')
    p.add_argument('--surprise',action='store_true');p.add_argument('--mode',choices=['basic','competent','cautious','coordinated'],default='competent')
    p.add_argument('--objective',choices=['clear','extract','hold'],default='clear');p.add_argument('--seed',type=int,default=1);p.add_argument('--trials',type=int,default=1)
    p.add_argument('--out',default='trial_results.csv');p.add_argument('--trace',help='write the last trial event log JSON')
    args=p.parse_args();rows=[]
    for seed in range(args.seed,args.seed+args.trials):
        row,e=scenario(args.party,args.roster,args.map,args.surprise,args.level,seed,args.mode,args.objective,bool(args.trace),args.profile,args.approach);rows.append(row)
    with open(args.out,'w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    if args.trace:Path(args.trace).write_text(json.dumps([asdict(x) for x in e.events],indent=2),encoding='utf-8')
    print(json.dumps({'trials':len(rows),'successes':sum(r['outcome']=='success' for r in rows),'output':args.out,'warning':'Partial implementations; diagnostic only.'},indent=2))
if __name__=='__main__':main()
