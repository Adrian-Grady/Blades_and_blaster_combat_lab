"""No-rest operational harness. Explicitly retains casualties, HP, exhaustion and tracked resources."""
from copy import deepcopy
from dataclasses import dataclass
from .scenarios import maps,spawn,PARTIES,ROSTERS,run,Objective
from .catalogue import pregen,enemy
from .model import Dice,IllegalAction
from .companions import spawn as companion_spawn

@dataclass(frozen=True)
class Stage:
    roster:str; map_name:str='cover'; surprise:bool=False; objective:str='clear'; rounds:int=12; rest_before:str='none'

def rest(a,kind,dice):
    """Explicit lab recovery convention: full supplied LR restores HP and hit dice; no unsupplied LR."""
    if a.dead or kind=='none':return
    if kind=='short':
        if not a.active:return
        while a.hit_dice and (a.hp<a.max_hp or (a.subclass=='Sage' and a.resources.get('FP',0)<2*a.level)):
            a.hit_dice-=1;a.hp=min(a.max_hp,a.hp+max(0,dice.roll(a.hit_die)+a.mod('con')))
            if a.subclass=='Sage':a.resources['FP']=min(2*a.level,a.resources['FP']+1)
        for key in ('EC','surge')+ (('vent',) if 'mercenary-t4-a' in a.build_talents else ()):
            if key in a.resource_max:a.resources[key]=a.resource_max[key]
    elif kind=='long':
        if a.supplies<=0:raise IllegalAction('unsupplied rest not implemented')
        a.max_hp+=a.uses.pop('wither_loss',0)
        a.supplies-=1;a.hp=a.max_hp;a.hit_dice=a.level;a.exhaustion=max(0,a.exhaustion-2);a.stable=False;a.death_success=a.death_failure=0
        # Purchased consumables do not refresh.
        for key in ('FP','EC','surge','Hatred','arc','cloak','web','missile','jetpack','vent','Focus','Impulse','Balance','Energy','Rage','Heat'):
            if key in a.resource_max:a.resources[key]=a.resource_max[key]
        for key in a.resource_max:
            if key.startswith('gadget:'):a.resources[key]=a.resource_max[key]
        for key in ('consular_revived','indomitable','death_yet_force'):a.uses.pop(key,None)
    else:raise ValueError(kind)

def route(stages,party='mixed',seed=1,mode='competent'):
    pcs=None;results=[];companions=[];dice=Dice(seed+991)
    for i,stage in enumerate(stages):
        board=maps(stage.map_name);positions=spawn(board,len(PARTIES[party]),'pc')
        if pcs is None:pcs=[pregen(sub,f'p{j}',p) for j,(sub,p) in enumerate(zip(PARTIES[party],positions))]
        else:
            for a,p in zip(pcs,positions):
                a.pos=p;a.effects.clear();a.recurring.clear();a.present=None;a.charge=None;a.concentrating=None;a.turn=0;a.reaction=True;a.attacked_targets.clear();a.style_used.clear();a.unloaded.clear();a.uses={k:v for k,v in a.uses.items() if k in ('consular_revived','indomitable','death_yet_force','wither_loss')}
                # Encounter-scoped counters clear; HP, death status, exhaustion and explicit resources persist.
        for a in pcs:
            rest(a,stage.rest_before,dice);a.surprised=stage.surprise
        if i==0:
            for a in pcs:
                c=companion_spawn(a,board,{x.pos for x in pcs+companions})
                if c:companions.append(c)
        else:
            occupied={x.pos for x in pcs}
            for c in companions:
                o=next(a for a in pcs if a.id==c.owner);c.pos=next(q for q,_ in board.neighbors(o.pos) if q not in occupied);occupied.add(c.pos);c.effects.clear();c.recurring.clear();c.turn=0;c.present=None
        ro=ROSTERS[stage.roster];foes=[enemy(n,f'e{j}',p,s) for j,((n,s),p) in enumerate(zip(ro,spawn(board,len(ro),'enemy')))]
        dest=board.point(board.width-15,board.height//10*5) if stage.objective=='extract' else board.point(15,15)
        row,e=run(board,pcs+companions+foes,seed+1009*i,Objective(stage.objective,stage.rounds,dest),mode);row['stage']=i+1;row['roster']=stage.roster;results.append(row)
        if row['outcome']!='success':break
    return results,pcs
