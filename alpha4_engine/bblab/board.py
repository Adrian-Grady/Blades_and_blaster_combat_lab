from dataclasses import dataclass,field
from math import dist,ceil
from collections import deque
from .model import Point

THRESHOLDS={'Fragile':5,'Light':10,'Standard':20,'Reinforced':30,'Fortified':50}

def distance(a,b):return dist(a,b)

def tile(x,y):return (int((x+2.5)//5)*5,int((y+2.5)//5)*5)

@dataclass
class Terrain:
    id:str; cells:frozenset[tuple[int,int]]; threshold:int|None
    cover:int=2; blocks_sight:bool=False; blocks_move:bool=False; physical:bool=True
    base_z:int=0; height:int=5; damaged_cover:int|None=None; damaged_blocks_sight:bool|None=None
    damaged_blocks_move:bool|None=None; state:int=0
    @property
    def protection(self):return 0 if self.state==2 else self.cover if self.state==0 else (self.damaged_cover if self.damaged_cover is not None else max(0,self.cover-2))
    @property
    def opaque(self):return self.state!=2 and (self.blocks_sight if self.state==0 or self.damaged_blocks_sight is None else self.damaged_blocks_sight)
    @property
    def solid(self):return self.state!=2 and (self.blocks_move if self.state==0 or self.damaged_blocks_move is None else self.damaged_blocks_move)
    def damage(self,amount,*,explosive=False,already_doubled=False,multiplier=1,flat=0):
        if self.threshold is None or self.state==2:return 0
        total=amount*multiplier*(2 if explosive and self.physical and not already_doubled else 1)+flat
        before=self.state; self.state=min(2,self.state+min(2,total//self.threshold));return self.state-before

@dataclass
class Board:
    width:int; height:int; terrain:list[Terrain]=field(default_factory=list)
    elevations:dict[tuple[int,int],int]=field(default_factory=dict)
    rough:set[tuple[int,int]]=field(default_factory=set)
    # 5ft center-point abstraction; not a full creature-volume or corner visibility model.
    def ground(self,x,y):return self.elevations.get((x,y),0)
    def point(self,x,y):return (x,y,self.ground(x,y))
    def ray(self,a,b):
        n=max(1,ceil(distance(a,b)/1.25))
        return [(tile(a[0]+(b[0]-a[0])*i/n,a[1]+(b[1]-a[1])*i/n),a[2]+(b[2]-a[2])*i/n+2.5) for i in range(1,n+1)]
    def crossed(self,a,b):
        ray=self.ray(a,b);origin=a[:2]
        return [t for t in self.terrain if t.state!=2 and any(c!=origin and c in t.cells and t.base_z<=z<=t.base_z+t.height for c,z in ray)]
    def visible(self,a,b):return not any(t.opaque for t in self.crossed(a,b))
    def cover_objects(self,a,b):return sorted((t for t in self.crossed(a,b) if t.protection),key=lambda t:(-t.protection,t.id))
    def cover(self,a,b,physical=False):return max((t.protection for t in self.cover_objects(a,b) if not physical or t.physical),default=0)
    def passable(self,p):
        x,y,z=p
        return 0<=x<self.width and 0<=y<self.height and x%5==y%5==0 and z==self.ground(x,y) and not any(t.solid and (x,y) in t.cells and t.base_z<=z<t.base_z+t.height for t in self.terrain)
    def neighbors(self,p):
        for dx,dy in [(5,0),(-5,0),(0,5),(0,-5)]:
            q=self.point(p[0]+dx,p[1]+dy)
            if self.passable(q) and abs(q[2]-p[2])<=5:yield q, (5+abs(q[2]-p[2]))*(2 if q[:2] in self.rough else 1)
    def reachable(self,start,budget,blocked=frozenset()):
        costs={start:0}; paths={start:()}; queue=deque([start])
        while queue:
            p=queue.popleft()
            for q,c in self.neighbors(p):
                cost=costs[p]+c
                if q in blocked or cost>budget or cost>=costs.get(q,float('inf')):continue
                costs[q]=cost;paths[q]=paths[p]+(q,);queue.append(q)
        return paths
