"""Reproducible scenario fixtures; not published adventure rules."""
from dataclasses import dataclass
from .board import Board,Terrain,distance
from .catalogue import pregen,enemy,ENEMIES,DATA
from .model import Dice
from .engine import Engine
from .vehicles import operational
from .policy import Policy
import json,csv,re
from dataclasses import replace,asdict

PARTIES={'mixed':('Guardian','Commando','Operative','Sage'),'mobile':('Sentinel','Marauder','Sniper','Powertech'),'defensive':('Vanguard','Juggernaut','Guardian','Mercenary'),'alternate':('Shadow','Gunslinger','Scoundrel','Sorcerer'),'companion':('Alchemist','Powertech','Sage','Vanguard')}
ROSTERS={'clones':[('Clone Trooper',None)]*5,'droids':[('B1 Battle Droid',None)]*7+[('B2 Super Battle Droid',None)]*2,'imperials':[('Stormtrooper',None)]*5,'rebels':[('Rebel Ambusher',None)]*2+[('Rebel Marksman',None),('Rebel Grenadier',None)],'specforce':[('Rebel SpecForce Operative',s) for s in ('Infiltrator','Sniper','Demolitionist','Commander')], 'commando':[('Clone Commando',None)]*4,'walker':[('AT-ST',None),('Stormtrooper',None)],'artillery':[('AT-DT',None),('Stormtrooper',None)],'beasts':[('Womp Rat',None)]*3+[('Gorger',None)]*2+[('Nydak',None)],'criminals':[('Gangster',None)]*3+[('Tagger',None),('Smasher',None)],'security':[('Security Guard',None)]*3+[('Patrol Droid',None),('Riot Officer',None)],'old-republic':[('Republic Trooper',None)]*2+[('Republic Suppressor',None),('Republic Trapper',None)],'sith-empire':[('Sith Trooper',None)]*3+[('Sith Interdictor',None),('Sith Acolyte',None)]}
LEVELS=json.loads((DATA/'builds.json').read_text(encoding='utf-8'))
EP={e['name']:e.get('encounterPoints',0) or 0 for e in ENEMIES}
BY_ID={e['id']:e['name'] for e in ENEMIES}

def ep_contribution(level):
    """Canonical v0.3.31+ Standard EP contribution of one character at level 1-18."""
    return 5 * level + 0.25 * max(0, level - 5) * (level - 18)

def calculate_ep_budget(levels, percent=100):
    """Sum individual contributions, apply difficulty percent, then round down once."""
    return int(sum(ep_contribution(lvl) for lvl in levels) * percent // 100)

def maps(name):
    def obs(id,cells,threshold=20,cover=4,wall=False,height=5):return Terrain(id,frozenset(cells),threshold,cover,wall,True,height=height,damaged_blocks_sight=False if wall else None,damaged_blocks_move=False if wall else None)
    if name=='open':return Board(100,60)
    if name=='cover':return Board(100,60,[obs('crate1',[(25,20)],10,2),obs('crate2',[(25,35)],10,2),obs('barricade',[(65,20),(65,25)],20),obs('barricade2',[(65,40)],20)])
    if name=='urban':return Board(120,80,[obs('building1',[(x,y) for x in range(35,55,5) for y in range(10,30,5)],30,4,True,15),obs('building2',[(x,y) for x in range(65,85,5) for y in range(50,70,5)],30,4,True,15)])
    if name=='fortified':return Board(100,60,[obs('bulkhead',[(50,y) for y in range(0,60,5) if y not in (25,30)],30,4,True,10),obs('defense',[(70,25),(70,30)],20,4)])
    if name=='industrial':return Board(100,60,[obs('machine',[(40,10),(40,15),(40,20)],20,4,True,10),obs('cargo',[(65,35)],10,2)],elevations={(x,y):5 for x in range(15,35,5) for y in range(35,55,5)},rough={(x,y) for x in range(45,60,5) for y in range(25,35,5)})
    if name=='long':return Board(350,80,[obs('rocks',[(95,30),(95,35)],20,4),obs('rocks2',[(260,35),(260,40)],20,4)])
    if name=='corridor':return Board(80,35,[obs('wall',[(35,y) for y in range(0,35,5) if y not in (15,20)],None,4,True,10)])
    raise ValueError(name)

def spawn(board,n,team):
    x=5 if team=='pc' else board.width-10
    rows=max(1, board.height//5-2)
    step_x=5 if team=='pc' else -5
    points=[]
    i=0
    while len(points)<n:
        px=x+step_x*(i//rows)
        py=5+5*(i%rows)
        i+=1
        if not (0<=px<board.width and 0<=py<board.height):
            raise ValueError('not enough room to spawn team on this map')
        q=board.point(px,py)
        if board.passable(q):
            points.append(q)
    return points

def level_proxy(sub,uid,pos,level):
    """Adapter for historical benchmark inputs, not legal complete builds."""
    p=next(x for x in LEVELS if x['name']==sub and x['level']==level);a=pregen(sub,uid,pos,loan=sub=='Sniper')
    a.level=level;a.max_hp=a.hp=p['hp'];a.ac=p['ac'];a.pb=p['prof'];a.scores['dex']=10+2*p['dex'];a.scores['con']=p['con'];a.saves={'dex':p['dex_save']}
    # Use the legacy proxy main weapon stat for all weapons, explicitly approximate.
    a.weapons=tuple(replace(w,bonus=p['prof']+p['weapon_mod']+(1 if 'Melting' in w.tags else 0),damage=replace(w.damage,flat=p['weapon_mod'])) for w in a.weapons)
    a.speed=30+(10 if sub=='Sentinel' and level>=3 else 0);a.style=p['style'] if p['style']!='none' else '';a.stance=p['stance'] if sub in ('Guardian','Sentinel','Sage','Marauder') else ''
    a.attacks=1
    if level>=5 and sub in ('Guardian','Sentinel','Powertech','Commando'):a.attacks=2
    if sub=='Commando' and level>=11:a.attacks=3 if level<18 else 4
    if sub=='Commando' and level==18:a.actions_per_turn=2
    a.traits=frozenset(t for t in a.traits if t!='Sniper half cover talent')
    if level<3:a.subclass='';a.traits=frozenset()
    if level<5:a.traits=frozenset()
    if level<2:a.resources.pop('Focus',None);a.resources.pop('surge',None)
    from .progression import initialize
    a.resources={'bacta_patch':1};a.hit_dice=level
    if level>=3:initialize(a)
    elif sub in ('Sentinel','Guardian','Marauder','Sage'):a.resources['FP']=level*(2 if sub=='Sage' else 1)
    if level==1:a.style='' if sub not in ('Commando','Powertech') else a.style
    a.resource_max=dict(a.resources)
    return a

def legacy_roster(faction,level):
    with (DATA/'level_rosters.csv').open(encoding='utf-8') as f:
        faction={'rebels':'rebel','imperials':'imperial'}.get(faction,faction);row=next(r for r in csv.DictReader(f) if r['scene']==f'{faction}_{level}')
    out=[]
    for count,name,id in re.findall(r'(\d+) x ([^(]+) \(([^)]+)\)',row['roster']):
        special={'inf':'Infiltrator','snip':'Sniper','sdemo':'Demolitionist','scmd':'Commander'}.get(id)
        out.extend([(BY_ID.get(id,name),special)]*int(count))
    if not out:raise ValueError(f'roster parse mismatch: {row}')
    return out

@dataclass(frozen=True)
class Objective:
    kind:str='clear'; rounds:int=12; destination:tuple[int,int,int]|None=None; hold_radius:int=10
    def outcome(self,e,at_end=False):
        pcs=[a for a in e.actors.values() if a.team=='pc' and a.active and not a.owner and not a.vehicle_capacity];foes=[a for a in e.actors.values() if a.team=='enemy' and a.active and (a.name!='AT-RT' or operational(e,a))]
        if not pcs:return 'failure'
        if self.kind=='clear' and not foes:return 'success'
        if self.kind=='extract' and all(distance(a.pos,self.destination)<=self.hold_radius for a in pcs):return 'success'
        if self.kind=='hold' and at_end and e.round==self.rounds:
            return 'success' if any(distance(a.pos,self.destination)<=self.hold_radius for a in pcs) and not any(distance(a.pos,self.destination)<=self.hold_radius for a in foes) else 'failure'
        if at_end and e.round>=self.rounds:return 'timeout'
        return None

def run(board,actors,seed=1,objective=None,mode='competent',enemy_mode='competent',trace=False,ruleset=None):
    from . import gamedata_loader as gl
    objective=objective or Objective();e=Engine(board,actors,Dice(seed),trace=trace,ruleset=ruleset or f'v{gl.VERSION}');policies={'pc':Policy(mode),'enemy':Policy(enemy_mode)};e.initiative();outcome=None
    for r in range(1,objective.rounds+1):
        e.round=r
        from .force_extra import round_start
        round_start(e)
        for uid in list(e.order):
            a=e.actors[uid]
            if a.dead:continue
            if e.begin(a):
                goal=objective.destination if a.team=='pc' and objective.kind in ('extract','hold') else None
                policies[a.team].turn(e,a,goal)
            e.end(a)
            outcome=objective.outcome(e)
            if outcome:break
        if not outcome:
            from .enemy_actions import resolve_artillery
            resolve_artillery(e)
            from .enemy_extra import resolve_thermal
            resolve_thermal(e);outcome=objective.outcome(e,True)
        if outcome:break
    pcs=[a for a in actors if a.team=='pc' and not a.owner and not a.vehicle_capacity]
    row={'seed':seed,'outcome':outcome or 'timeout','rounds':e.round,'hp_remaining':sum(a.hp for a in pcs),'hp_max':sum(a.max_hp for a in pcs),'any_down':int(any(a.downed_count for a in pcs)),'downed':sum(a.downed_count for a in pcs),'deaths':sum(a.dead for a in pcs),'attacks':e.metrics['attack'],'terrain_stages':e.metrics['terrain_stages'],'reactions':e.metrics['reaction'],'hp_damage_to_enemies':e.metrics['hp_damage:pc'],'hp_damage_to_pcs':e.metrics['hp_damage:enemy'],'healing':e.metrics['healing_hp'],'consumables':e.metrics['consumable'],'charges_started':e.metrics['charge_started'],'charges_released':e.metrics['charge_released'],'concentration_broken':e.metrics['concentration_broken'],'prevented_damage':e.metrics['prevented_damage'],'skipped_turns':e.metrics['turn_skipped'],'ability_uses':e.metrics['ability'],'fp_spent':e.metrics['resource:FP'],'ec_spent':e.metrics['resource:EC'],'energy_spent':e.metrics['resource:Energy'],'companion_deaths':sum(a.dead for a in actors if a.owner),'deflections':e.metrics['deflect']}
    return row,e

def scenario(party='mixed',roster='clones',map_name='cover',surprise=False,level=None,seed=1,mode='competent',objective_kind='clear',trace=False,profile_kind='legacy',approach='generalist',ruleset=None):
    from . import gamedata_loader as gl
    ruleset=ruleset or f'v{gl.VERSION}'
    board=maps(map_name);subs=PARTIES[party];ro=ROSTERS[roster] if level is None else legacy_roster(roster,level)
    if level is not None and profile_kind=='source':
        from .builds import profile
        actors=[profile(s,f'p{i}',p,level,approach)[0] for i,(s,p) in enumerate(zip(subs,spawn(board,len(subs),'pc')))]
    else:
        actors=[(pregen(s,f'p{i}',p) if level is None else level_proxy(s,f'p{i}',p,level)) for i,(s,p) in enumerate(zip(subs,spawn(board,len(subs),'pc')))]
    if level is None or profile_kind=='source':
        from .companions import add
        add(actors,board)
    for a in actors:a.surprised=surprise
    actors += [enemy(n,f'e{i}',p,s) for i,((n,s),p) in enumerate(zip(ro,spawn(board,len(ro),'enemy')))]
    dest=board.point(board.width-15,board.height//10*5) if objective_kind=='extract' else board.point(15,15)
    result,e=run(board,actors,seed,Objective(objective_kind,12,dest),mode,trace=trace,ruleset=ruleset)
    return {'party':party,'roster':roster,'map':map_name,'surprise':surprise,'level':level or 5,'profile':'pregen_partial' if level is None else 'source_stat_partial' if profile_kind=='source' else 'legacy_proxy_partial','mode':mode,'objective':objective_kind,'ruleset':ruleset,'ep':sum(EP[n] for n,s in ro),**result},e

def custom_scenario(party_specs,enemy_specs,map_name='cover',surprise=False,seed=1,mode='competent',enemy_mode='competent',objective_kind='clear',max_rounds=12,profile_kind='source',trace=False,ruleset=None):
    from . import gamedata_loader as gl
    ruleset=ruleset or f'v{gl.VERSION}'
    """Run a custom trial from explicit PC and enemy lists.
    party_specs: list of (subclass, level, approach) tuples
    enemy_specs: list of (enemy_name_or_id, count, specialization_or_none) tuples
    """
    board=maps(map_name)
    pc_positions=spawn(board,len(party_specs),'pc')
    actors=[]
    levels=[]
    for i,((sub,lvl,approach),pos) in enumerate(zip(party_specs,pc_positions)):
        levels.append(lvl)
        if profile_kind=='source':
            from .builds import profile
            a=profile(sub,f'p{i}',pos,lvl,approach)[0]
        elif lvl==5 and profile_kind=='pregen':
            a=pregen(sub,f'p{i}',pos)
        else:
            a=level_proxy(sub,f'p{i}',pos,lvl)
        a.surprised=surprise
        actors.append(a)
    if profile_kind in ('pregen','source'):
        from .companions import add
        add(actors,board)
    expanded=[]
    for name,count,spec in enemy_specs:
        canonical=BY_ID.get(name,name)
        for _ in range(int(count)):
            expanded.append((canonical,spec))
    foe_positions=spawn(board,len(expanded),'enemy')
    for i,((name,spec),pos) in enumerate(zip(expanded,foe_positions)):
        actors.append(enemy(name,f'e{i}',pos,spec))
    dest=board.point(board.width-15,board.height//10*5) if objective_kind=='extract' else board.point(15,15)
    result,e=run(board,actors,seed,Objective(objective_kind,max_rounds,dest),mode=mode,enemy_mode=enemy_mode,trace=trace,ruleset=ruleset)
    budget=calculate_ep_budget(levels,100)
    spent=sum(EP.get(n,0) for n,_ in expanded)
    return {'party':'custom','roster':'custom','map':map_name,'surprise':surprise,'level':round(sum(levels)/len(levels),1) if levels else 0,'profile':profile_kind,'mode':mode,'enemy_mode':enemy_mode,'objective':objective_kind,'ruleset':ruleset,'ep':spent,'ep_budget':budget,**result},e
