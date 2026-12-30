"""EP diagnostic harness for the frozen Alpha 4 engine. Run with Python 3.10+.
Usage: PYTHONPATH=/path/to/alpha4 python run_ep.py --group all --workers 4
One CSV row per battle; routes.csv contains route-level outcomes.
"""
import argparse,csv,json,time,sys,traceback,os
from collections import Counter
from concurrent.futures import ProcessPoolExecutor,as_completed
from functools import lru_cache
from pathlib import Path
from bblab.scenarios import maps,spawn,PARTIES,ROSTERS,run,Objective,legacy_roster,EP
from bblab.builds import profile
from bblab.catalogue import enemy
from bblab.companions import add
from bblab.operations import rest
from bblab.model import Dice
LEVELS=(1,3,5,8,12,16,18)
FACTIONS=('republic','droids','imperial','rebel')
TIERS=(50,75,100,125,150,200)
# Cache geometry, never effects. Terrain list/cells remain fixed in these fixtures;
# terrain state is in key. No modification to engine resolution or RNG.
def board_for(name,cache=True):
    b=maps(name)
    if cache:
        orig=b.crossed; ray=b.ray
        b.ray=lru_cache(maxsize=16384)(ray)
        @lru_cache(maxsize=16384)
        def cached(a,z,state):return orig(a,z)
        b.crossed=lambda a,z:cached(a,z,tuple(t.state for t in b.terrain)) if b.terrain else []
    return b

def party_for(party,lv,b,approach):
    return [profile(s,f'p{i}',p,lv,approach)[0] for i,(s,p) in enumerate(zip(PARTIES[party],spawn(b,len(PARTIES[party]),'pc')))]
def roster_string(ro):return '; '.join(f'{n}{" / "+s if s else ""} x{c}' for (n,s),c in Counter(ro).items())

def tier_roster(lv,pct):
    # Nested Republic fixtures: same roster ordering within a level. Keep actual EP explicit.
    # Troopers at level 3, alternating ARC / Troopers at later levels, then closest 20EP increments.
    target=20*lv*pct//100
    # Every group is made with 60-point ARCs and 20-point Clones; nearest multiple of 20.
    # At low level only line infantry. At higher levels every 80 EP includes one ARC.
    units=max(1,(target+10)//20)
    arc=units//4 if lv>=8 else 0
    return [('ARC Trooper',None)]*arc+[('Clone Trooper',None)]*(units-3*arc)

def make(group):
    jobs=[]
    def add_job(g,lv,p,mp,fac,seed,ro,surprise=False,tier=100,approach='generalist',mode='competent',route=False):
        jobs.append(dict(group=g,level=lv,party=p,map=mp,faction=fac,seed=seed,ro=ro,surprise=surprise,tier=tier,approach=approach,mode=mode,route=route))
    if group in ('all','standard'):
        for lv in LEVELS:
            for fac in FACTIONS:
                for p in ('mixed','mobile'):
                    for mp in ('open','cover'):
                        for seed in range(4101,4109):add_job('standard',lv,p,mp,fac,seed,legacy_roster(fac,lv))
    if group in ('all','surprise'):
        for lv in LEVELS:
            for p in ('mixed','mobile'):
                for mp in ('open','cover'):
                    for seed in range(4101,4109):add_job('surprise',lv,p,mp,'rebel',seed,legacy_roster('rebel',lv),True)
    if group in ('all','tiers'):
        for lv in (3,8,16):
            for pct in TIERS:
                for p in ('mixed','mobile'):
                    for seed in range(5201,5209):add_job('tier',lv,p,'cover','republic',seed,tier_roster(lv,pct),tier=pct)
    if group in ('all','bosses'):
        for lv in (5,8,12,16,18):
            for fac,ro in [('inquisitor',[('Imperial Inquisitor',None)]),('specforce',ROSTERS['specforce']),('commando',ROSTERS['commando']),('jedi',[('Jedi Knight',None)]),('assassin',[('Sith Assassin',None)]),('stx',[('ST-X Super Tactical Droid',None)]+[('B1 Battle Droid',None)]*6+[('B2 Super Battle Droid',None)]*2+[('MagnaGuard',None)])]:
                for p in ('mixed','mobile'):
                    for seed in range(6301,6305):add_job('boss',lv,p,'cover',fac,seed,ro)
    if group in ('all','routes'):
        for lv in LEVELS:
            for p in ('mixed','mobile'):
                for s in (False,True):
                    for seed in range(7401,7409):add_job('route',lv,p,'cover','mixed',seed,[],s,route=True)
    if group in ('all','sensitivity'):
        for lv in (5,12):
            for p in ('alternate','defensive','companion'):
                for fac in FACTIONS:
                    for seed in range(8501,8505):add_job('sensitivity',lv,p,'cover',fac,seed,legacy_roster(fac,lv))
    if group in ('all','composition'):
        # Deliberately different, approximately 100 EP formations; do not conflate individual prices with roster strength.
        formations={'clones_line':[('Clone Trooper',None)]*5,'clones_command':[('Clone Trooper',None)]*2+[('Clone Sergeant',None),('Clone Shieldbearer',None)],'clones_elite':[('ARC Trooper',None)]+[('Clone Trooper',None)]*2,'droids_line':[('B1 Battle Droid',None)]*7+[('B2 Super Battle Droid',None)]*2,'droids_commander':[('T-1 Tactical Droid',None),('B2 Super Battle Droid',None)]+[('B1 Battle Droid',None)]*7,'droids_droideka':[('Droideka',None),('BX Commando Droid',None)],'imperial_line':[('Stormtrooper',None)]*5,'imperial_mech':[('Stormtrooper',None)]*2+[('Stormtrooper Sergeant',None),('AT-RT',None)],'imperial_walker':[('AT-DP',None),('Heavy Stormtrooper',None),('Stormtrooper',None)],'rebel_mixed':legacy_roster('rebel',5),'rebel_marksmen':[('Rebel Marksman',None)]*4,'rebel_antiarmor':[('Rebel Rocketeer',None)]*2+[('Rebel Saboteur',None)]}
        for fac,ro in formations.items():
            for p in ('mixed','mobile'):
                for seed in range(9601,9605):add_job('composition',5,p,'cover',fac,seed,ro)
    return jobs

def one(j,cache=True):
    lv=j['level'];p=j['party'];mp=j['map'];seed=j['seed']; meta={k:v for k,v in j.items() if k not in ('ro','route','route_rosters')};meta['budget']=j.get('target',20*lv)
    b=board_for(mp,cache);pcs=party_for(p,lv,b,j['approach']); actors=add(list(pcs),b);companions=[a for a in actors if a.owner];rows=[]
    rosters=[(j['faction'],j['ro'],j['surprise'])] if not j['route'] else [(f,legacy_roster(f,lv),j['surprise'] and i==2) for i,f in enumerate(('republic','droids','rebel'))]
    if j.get('route_rosters'):rosters=j['route_rosters']
    initial=sum(a.hp for a in pcs); hpmax=sum(a.max_hp for a in pcs)
    for i,(fac,ro,surprise) in enumerate(rosters):
        if i:
            b=board_for(mp,cache); positions=spawn(b,len(pcs),'pc')
            for a,pos in zip(pcs,positions):
                a.pos=pos;a.effects.clear();a.recurring.clear();a.present=None;a.charge=None;a.concentrating=None;a.turn=0;a.reaction=True;a.attacked_targets.clear();a.style_used.clear();a.unloaded.clear();a.uses={k:v for k,v in a.uses.items() if k in ('consular_revived','indomitable','death_yet_force','wither_loss')}
            occupied={x.pos for x in pcs}
            for c in companions:
                o=next(a for a in pcs if a.id==c.owner);c.pos=next(q for q,_ in b.neighbors(o.pos) if q not in occupied);occupied.add(c.pos);c.effects.clear();c.recurring.clear();c.turn=0;c.present=None
        for a in pcs+companions:a.surprised=surprise
        ep=sum(EP[n] for n,s in ro)
        foes=[enemy(n,f'e{k}',pos,s) for k,((n,s),pos) in enumerate(zip(ro,spawn(b,len(ro),'enemy')))]
        start_hp=sum(a.hp for a in pcs);start_down=sum(a.downed_count for a in pcs)
        r,e=run(b,pcs+companions+foes,seed+1009*i,Objective('clear',12),j['mode'])
        rows.append({**meta,'faction':fac,'surprise':surprise,'route_surprise':j['surprise'] if j['route'] else False,'stage':i+1,'ep':ep,'actual_pct':100*ep/meta['budget'],'roster':roster_string(ro),'hp_start':start_hp,'new_downs':r['downed']-start_down,**r,'seed':seed,'battle_seed':seed+1009*i,'active_pcs':sum(a.active for a in pcs),'pc_count':len(pcs)})
        if r['outcome']!='success':break
    rr=None
    if j['route']:
        rr={**meta,'stages':len(rows),'completed':int(len(rows)==len(rosters) and rows[-1]['outcome']=='success'),'outcome':rows[-1]['outcome'],'hp_start':initial,'hp_max':hpmax,'hp_remaining':sum(a.hp for a in pcs),'any_down':int(any(a.downed_count for a in pcs)),'deaths':sum(a.dead for a in pcs),'fp_spent':sum(r['fp_spent'] for r in rows),'ec_spent':sum(r['ec_spent'] for r in rows),'consumables':sum(r['consumables'] for r in rows)}
    return rows,rr

def safe(j):
    try:return j,one(j),None
    except Exception:return j,None,traceback.format_exc()

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--group',default='all');ap.add_argument('--workers',type=int,default=4);ap.add_argument('--seeds',type=int,default=8);ap.add_argument('--out',default=str(Path(__file__).parent));args=ap.parse_args()
    jobs=make(args.group);bases={'standard':4101,'surprise':4101,'tier':5201,'boss':6301,'route':7401,'sensitivity':8501,'composition':9601};jobs=[j for j in jobs if j['seed']-bases[j['group']]<args.seeds]
    # interleave across level/faction for early representative results, deterministic sort by seed then level.
    jobs.sort(key=lambda j:(j['seed']-bases[j['group']],j['level'],j['group'],j['party'],j['faction'],j['map']))
    out=Path(args.out);out.mkdir(exist_ok=True,parents=True);t=time.monotonic();n=0;nb=0;err=0
    with (out/f'{args.group}_battles.csv').open('w',newline='') as bf,(out/f'{args.group}_routes.csv').open('w',newline='') as rf,(out/f'{args.group}_errors.jsonl').open('w') as ef:
        bw=rw=None
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            for j,res,error in pool.map(safe,jobs,chunksize=1):
                n+=1
                if error:ef.write(json.dumps({'job':j,'error':error})+'\n');ef.flush();err+=1
                else:
                    rows,rr=res
                    if bw is None:bw=csv.DictWriter(bf,fieldnames=list(rows[0]));bw.writeheader()
                    bw.writerows(rows);bf.flush();nb+=len(rows)
                    if rr:
                        if rw is None:rw=csv.DictWriter(rf,fieldnames=list(rr));rw.writeheader()
                        rw.writerow(rr);rf.flush()
                if n%20==0 or n==len(jobs):print(f'{args.group} jobs {n}/{len(jobs)} battles {nb} errors {err} elapsed {time.monotonic()-t:.1f}s',flush=True)
if __name__=='__main__':main()
