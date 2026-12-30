"""Explicit ability commands. New class abilities should use these primitives, not duplicate resolution."""
from dataclasses import dataclass
from .board import distance
from .model import IllegalAction,Damage

@dataclass(frozen=True)
class Ability:
    name:str; timing:str; range:int; cost:int=0; resource:str|None=None
    damage:Damage|None=None; save:str|None=None; dc:int=0; half:bool=False
    condition:str|None=None; condition_turns:int=1; push:int=0; healing:Damage|None=None
    uses:int|None=None; size:str|None=None; target_team:str='any'

    def cast(self,e,a,b):
        if not b.active and not self.healing:raise IllegalAction('target inactive')
        if b.dead or (self.size and b.size!=self.size):raise IllegalAction('invalid target')
        if self.target_team=='ally' and b.team!=a.team:raise IllegalAction('not ally')
        if self.target_team=='enemy' and b.team==a.team:raise IllegalAction('not enemy')
        extra=10 if a.pos[2]-b.pos[2]>=5 and self.range>5 else 0
        if self.resource=='FP' and a.has('Niman range'):extra+=10
        if distance(a.pos,b.pos)>self.range+extra or not e.board.visible(a.pos,b.pos):raise IllegalAction('not in range or line of sight')
        if self.resource and a.resources.get(self.resource,0)<self.cost:raise IllegalAction('insufficient resource')
        if self.uses is not None and a.uses.get(self.name,self.uses)<=0:raise IllegalAction('ability spent')
        e.spend(a,self.timing)
        if self.resource:a.resources[self.resource]-=self.cost;e.metrics['resource:'+self.resource]+=self.cost
        if self.resource=='FP' and self.cost and a.stance=='Niman':a.effects.pop('Niman range',None);e.effect(a,'Niman accuracy',a,1,'end')
        if self.uses is not None:a.uses[self.name]=a.uses.get(self.name,self.uses)-1
        e.emit('ability',a,name=self.name,target=b.id)
        ok=e.save(b,self.save,self.dc) if self.save else False
        if self.damage:
            n=self.damage.roll(e.dice);e.hurt(b,n//2 if ok and self.half else 0 if ok else n,a,kind='ability')
        if self.healing:e.heal(b,self.healing.roll(e.dice),a)
        if not ok and self.condition and b.active:e.effect(b,self.condition,b,self.condition_turns,'end',a)
        if not ok and self.push and b.active:e.push(b,a.pos,self.push)
        return not ok

# Exact stat-block Force Shove. PC version can specify a different DC and FP cost.
JEDI_SHOVE=Ability('Force Shove','action',30,damage=Damage(4,6),save='str',dc=16,half=True,push=15,uses=2,target_team='enemy')

def action_surge(e,a):
    e.require_turn(a)
    if a.resources.get('surge',0)<=0:raise IllegalAction('Action Surge unavailable')
    a.resources['surge']-=1;a.action_left+=1;e.emit('ability',a,name='Action Surge')

def steady_aim(e,a):
    e.require_turn(a)
    if a.subclass!='Sniper' or a.level<3 or a.moved or a.attacked_targets or 'steady_aim' in a.style_used:raise IllegalAction('Steady Aim must be chosen at start of turn')
    a.style_used.add('steady_aim');a.move_left=0;e.effect(a,'Steady Aim');e.emit('ability',a,name='Steady Aim')
