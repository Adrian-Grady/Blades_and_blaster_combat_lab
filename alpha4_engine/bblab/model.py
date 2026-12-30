from dataclasses import dataclass, field
from typing import Optional
from collections import Counter
import random

Point = tuple[int,int,int]  # coordinates in feet, on 5ft grid

class IllegalAction(ValueError): pass

class Dice:
    def __init__(self, seed=0, scripted=None):
        self.rng=random.Random(seed); self.scripted=None if scripted is None else iter(scripted)
    def roll(self,sides):
        n=self.rng.randint(1,sides) if self.scripted is None else next(self.scripted)
        if not 1<=n<=sides: raise ValueError(f'{n} is not a d{sides} result')
        return n
    def d20(self,adv=False,dis=False):
        a=self.roll(20)
        if adv==dis:return a
        b=self.roll(20);return max(a,b) if adv else min(a,b)

@dataclass(frozen=True)
class Damage:
    count:int; sides:int; flat:int=0
    def roll(self,dice,crit=False,reroll=False):
        result=0
        for _ in range(self.count*(2 if crit else 1)):
            d=dice.roll(self.sides)
            if reroll and d<=2:d=dice.roll(self.sides)
            result+=d
        return max(0,result+self.flat)
    @property
    def average(self):return self.count*(self.sides+1)/2+self.flat

@dataclass(frozen=True)
class Weapon:
    name:str; bonus:int; damage:Damage; normal:int; long:int=0
    ranged:bool=True; tags:frozenset[str]=frozenset(); uses:Optional[int]=None
    crit:int=20; attacks:Optional[int]=None; explosive:bool=False; blast:int=0
    terrain_multiplier:int=1; vehicle_multiplier:int=1; ignore_cover:int=0
    spread:int=0; electrowave:int=0
    min_range:int=0; electronic:bool=True; two_handed:bool=False; mods:frozenset[str]=frozenset()

@dataclass
class Effect:
    name:str; expires_actor:str; expires_turn:int; phase:str='start'; source:Optional[str]=None

@dataclass
class Charge:
    name:str; target:str; weapon:Weapon; release_turn:int; movement_breaks:bool=True

@dataclass
class Actor:
    id:str; name:str; team:str; pos:Point; max_hp:int; ac:int; speed:int
    scores:dict[str,int]; weapons:tuple[Weapon,...]; traits:frozenset[str]=frozenset()
    size:str='Medium'; saves:dict[str,int]=field(default_factory=dict); pb:int=2
    style:str=''; stance:str=''; subclass:str=''; level:int=5; attacks:int=1; actions_per_turn:int=1; initiative_bonus:int=0
    important:bool=False; hp:Optional[int]=None; shields:int=0; temp_hp:int=0
    exhaustion:int=0; dead:bool=False; stable:bool=False; death_success:int=0; death_failure:int=0
    effects:dict[str,Effect]=field(default_factory=dict); resources:dict[str,int]=field(default_factory=dict)
    resource_max:dict[str,int]=field(default_factory=dict); ability_attack:bool=False; took_damage:bool=False; owner:Optional[str]=None; recurring:dict=field(default_factory=dict); marks:set=field(default_factory=set); deployed:list=field(default_factory=list); present:Optional[tuple]=None; gear:tuple[str,...]=(); hit_dice:int=0; hit_die:int=8; supplies:int=5
    parent_class:str=""; known_force:Optional[frozenset[str]]=None; build_talents:tuple[str,...]=()
    skills:tuple[str,...]=(); gadgets:tuple[str,...]=(); selected_class_abilities:tuple[str,...]=()
    shield_grants:dict[str,int]=field(default_factory=dict)
    mounted_on:Optional[str]=None; mount_cover:int=0; vehicle_capacity:int=0; pilot_id:Optional[str]=None
    charge:Optional[Charge]=None; concentrating:Optional[str]=None
    uses:dict[str,int]=field(default_factory=dict); unloaded:set[str]=field(default_factory=set)
    turn:int=0; action_left:int=0; bonus_left:int=0; reaction:bool=True; move_left:int=0
    attacks_left:int=0; attack_weapon:Optional[str]=None; moved:int=0; disengaged:bool=False
    style_used:set[str]=field(default_factory=set); safe_move:int=0; surprised:bool=False
    faced:tuple[int,int]=(1,0); downed_count:int=0; attacked_targets:set[str]=field(default_factory=set); weapon_damaged_this_turn:set[str]=field(default_factory=set); resistances:set[str]=field(default_factory=set); immunities:set[str]=field(default_factory=set); weapon_jams:set[str]=field(default_factory=set); recovery_due:Optional[int]=None
    def __post_init__(self):
        if self.hp is None:self.hp=self.max_hp
        for w in self.weapons:
            if w.uses is not None:self.uses.setdefault(w.name,w.uses)
    @property
    def active(self):return self.hp>0 and not self.dead
    @property
    def dex(self):return self.mod('dex')
    def mod(self,stat):return (self.scores.get(stat,10)-10)//2
    def save_mod(self,stat):return self.saves.get(stat,self.mod(stat))+(4 if 'Boss' in self.traits else 0)-2*self.exhaustion+(self.flow+2*int(self.has('Sentinel dex bonus')) if stat=='dex' else 0)
    @property
    def flow(self):return sum(self.resources.get('Focus',0)>x for x in (50,70,90)) if self.subclass=='Sentinel' and self.level>=3 else 0
    def has(self,condition):return condition in self.effects
    @property
    def melee(self):return next((w for w in self.weapons if not w.ranged),None)
    @property
    def effective_ac(self):return self.ac+(1 if self.style=='Defense' else 0)-(2 if self.has('Slowed') else 0)+(1 if self.has('Soresu stationary') else 0)+(2 if self.subclass=='Vanguard' and self.shields and ("vanguard-t1-a" in self.build_talents or not self.parent_class and self.level>=4) else 0)+(2 if 'sage-t3-a' in self.build_talents and 45<=self.resources.get('Balance',0)<=55 else 0)+self.uses.get('sentinel_move_ac',0)-2*self.uses.get('recklessness',0)+(1 if self.has('Quick Turnaround') else 0)

@dataclass(frozen=True)
class Event:
    round:int; actor:str; kind:str; data:dict

@dataclass(frozen=True)
class AttackResult:
    hit:bool; critical:bool; damage:int; natural:int; total:int; cover:int; position:Point
