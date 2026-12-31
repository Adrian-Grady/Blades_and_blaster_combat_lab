"""Interchangeable, inspectable policy. Never bypasses public action APIs."""
from .model import IllegalAction,Damage,Weapon
from .board import distance
from .catalogue import CHARGES,AREAS
from .abilities import steady_aim,action_surge,JEDI_SHOVE
from . import tactics

class Policy:
    def __init__(self,mode='competent'):
        if mode not in ('basic','competent','cautious','coordinated'):raise ValueError(mode)
        self.mode=mode
    def choices(self,e,a):
        out=[]
        for w in a.weapons:
            if not e.weapon_legal(a,w) or w.spread:continue
            for b in e.enemies(a):
                if not e.positions(a,b,w):continue
                p=e.attack_position(a,b,w);cover=e.cover_for(a,w,p);d=distance(a.pos,p)
                bonus=w.bonus+(1 if w.ranged and a.pos[2]-p[2]>=5 else 0)+(2 if a.style=='Rifleman' and w.ranged and e.board.cover(p,a.pos,True) else 0)
                hit=max(.05,min(.95,(21+bonus-b.effective_ac-cover)/20))
                if w.ranged and d>w.normal+(10 if a.pos[2]-p[2]>=5 else 0):hit*=hit
                if w.ranged and any(x.melee and distance(a.pos,x.pos)<=x.melee.normal for x in e.enemies(a)) and a.style!='Close Quarters Shooter':hit*=hit
                damage=w.damage.average*(w.vehicle_multiplier if 'Vehicle' in b.traits else 1)
                expected=hit*(min(damage,b.hp+b.shields)+ (3 if self.mode!='basic' and damage>=b.hp+b.shields else 0))
                if self.mode!='basic' and (b.charge or b.concentrating):expected+=2
                if self.mode=='coordinated':
                    expected+=2*int(b.took_damage)+2*int(b.hp<=damage)+2*int(b.name in ('ST-X Super Tactical Droid','T-1 Tactical Droid','Rebel Cell Commander'))
                out.append((expected,w,b))
        return sorted(out,key=lambda x:(-x[0],x[1].name,x[2].id))
    def relocate(self,e,a,goal=None):
        if not a.move_left or a.has('Frozen') or a.mounted_on:return
        if not e.enemies(a) and goal is None:return
        occupied={b.pos for b in e.actors.values() if b.id!=a.id and not b.dead}
        paths=e.board.reachable(a.pos,a.move_left,{b.pos for b in e.enemies(a)})
        candidates=[p for p in paths if p not in occupied]
        if not candidates:return
        targets=e.enemies(a)
        nearest=min(targets,key=lambda b:distance(a.pos,b.pos)) if targets else None
        if goal is not None:dest=min(candidates,key=lambda p:(distance(p,goal),len(paths[p]),p))
        elif not a.weapons: return
        else:
            melee=not any(w.ranged for w in a.weapons)
            # Cheap positional heuristic: line of sight, cover, range, and remaining distance.
            def score(p):
                if melee:return -distance(p,nearest.pos)-.05*len(paths[p])
                best=-10000
                for b in targets:
                    d=distance(p,b.pos); visible=e.board.visible(p,b.pos)
                    for w in a.weapons:
                        if not e.weapon_legal(a,w):continue
                        rng=w.long or w.normal
                        value=(20 if visible and d<=rng else -max(0,d-rng)/5-10 if not visible else -max(0,d-rng)/5)
                        if visible and d<=w.normal:value+=4
                        if self.mode!='basic':value+=e.board.cover(b.pos,p)*(2 if self.mode=='cautious' else 1)+ (3 if p[2]-b.pos[2]>=5 else 0)-e.board.cover(p,b.pos)
                        if self.mode!='basic' and w.ranged and b.melee and d<=b.melee.normal:value-=5
                        if melee:value-=d/5
                        best=max(best,value)
                return best-.1*len(paths[p])
            # Basic policy holds any usable shot; otherwise seek range.
            if self.mode=='basic' and self.choices(e,a):return
            # Limit to 48 deterministic candidates for larger battlefields, including current.
            ranked=sorted(candidates,key=lambda p:(distance(p,nearest.pos),len(paths[p]),p));candidates=list(dict.fromkeys([a.pos]+ranked[:32]+sorted(candidates,key=lambda p:(-distance(p,nearest.pos),p))[:15]))
            dest=max(candidates,key=lambda p:(score(p),-len(paths[p]),p))
        if dest!=a.pos:
            try:e.move(a,paths[dest])
            except IllegalAction:pass
    def area_choice(self,e,a):
        choices=[]
        for name,rng,radius,dmg,dc,stat,uses,push,minimum in AREAS.get(a.name,[]):
            if uses is not None and a.uses.get(name,uses)<=0:continue
            if name in a.unloaded or (a.name=='AT-DT' and a.moved):continue
            for b in e.enemies(a):
                p=b.pos;d=distance(a.pos,p)
                if not minimum<=d<=rng or not e.board.visible(a.pos,p):continue
                score=sum((1 if x.team!=a.team else -1.5)*min(dmg.average*.75,x.hp) for x in e.actors.values() if x.active and distance(x.pos,p)<=radius)
                choices.append((score,name,rng,radius,dmg,dc,stat,uses,push,minimum,p))
        return max(choices,key=lambda x:(x[0],x[1],x[-1]),default=None)
    def turn(self,e,a,goal=None):
        if a.name in ('Rebel Ambusher','Rebel SpecForce Operative: Infiltrator') and a.bonus_left and any(x.melee and distance(x.pos,a.pos)<=x.melee.normal for x in e.enemies(a)):e.disengage(a,'bonus')
        if a.has('Prone') and a.move_left>=10:e.stand(a)
        if a.bonus_left and a.unloaded:
            name=sorted(a.unloaded)[0]
            e.reload(a,next((w for w in a.weapons if w.name==name),Weapon(name,0,Damage(1,1),0)))
        # Bacta Patch uses exact source dice provided below; action chosen by policy, not automatic HP reset.
        if a.bonus_left and a.resources.get('bacta_patch',0)>0:
            from .catalogue import PATCH
            wounded=[b for b in e.allies(a)+[a] if not b.dead and b.max_hp-b.hp>=PATCH.average and distance(a.pos,b.pos)<=5]
            if wounded:
                b=min(wounded,key=lambda x:(x.hp,x.id));e.spend(a,'bonus');a.resources['bacta_patch']-=1;e.heal(b,PATCH.roll(e.dice),a);e.emit('consumable',a,name='Bacta Patch')
        if a.subclass=='Sniper' and a.level>=3 and any(w.ranged for _,w,b in self.choices(e,a)) and goal is None:steady_aim(e,a)
        if self.mode!='basic':tactics.pre_turn(self,e,a)
        if a.active and a.name!='AT-DT':self.relocate(e,a,goal)
        if self.mode!='basic':tactics.post_move(self,e,a)
        if a.resources.get('surge',0) and len(e.enemies(a))>=2 and self.choices(e,a):action_surge(e,a)
        while a.action_left and a.active:
            choices=self.choices(e,a);best=choices[0] if choices else None
            if self.mode!='basic' and tactics.action(self,e,a,best):continue
            ar=self.area_choice(e,a)
            if ar and ar[0]>(best[0]*a.attacks if best else 0) and ar[0]>0:
                _,name,rng,radius,dmg,dc,stat,uses,push,minimum,p=ar
                try:e.area(a,p,radius,dmg,dc,stat,rng,explosive=True,uses=uses,name=name,push=push,minimum=minimum,loading=name in ('Artillery Cannon','Fragmentation Rocket'),stationary=a.name=='AT-DT');continue
                except IllegalAction:pass
            if a.name in CHARGES and not a.charge:
                name,w,uses,breaks=CHARGES[a.name]
                visible=[b for b in e.enemies(a) if e.positions(a,b,w,True)]
                if visible and (uses is None or a.uses.get(name,uses)>0):
                    b=min(visible,key=lambda b:(b.hp,b.id))
                    try:e.start_charge(a,b,w,name,uses,breaks);continue
                    except IllegalAction:pass
            if a.name=='Jedi Knight' and not best and a.uses.get('Force Shove',2)>0:
                for b in e.enemies(a):
                    try:JEDI_SHOVE.cast(e,a,b);break
                    except IllegalAction:continue
                if a.action_left==0:continue
            spread=next((w for w in a.weapons if w.spread and e.weapon_legal(a,w)),None)
            if spread:
                from .geometry import directional_intersects
                targets=e.enemies(a);scores=[(sum((1 if x.team!=a.team else -2) for x in e.actors.values() if x.active and x.id!=a.id and directional_intersects(a.pos,b.pos,x.pos,spread.spread,'cone',x.size)),b) for b in targets if distance(a.pos,b.pos)>0]
                if scores:
                    count,b=max(scores,key=lambda x:(x[0],x[1].id))
                    if count>0:
                        e.open_attack(a,spread)
                        while a.attacks_left:e.spread_shot(a,spread,b.pos)
                        continue
            if not best:
                if a.move_left==0 or not e.enemies(a) or not a.action_left or a.uses.get('locked_down') or (a.has('Disoriented') and a.moved>0):break
                e.dash(a);self.relocate(e,a,goal);break
            _,w,b=best;e.open_attack(a,w)
            while a.attacks_left and a.active:
                options=[c for c in self.choices(e,a) if c[1]==w]
                if not options:break
                _,_,b=options[0];second=next((x[2] for x in options if x[2].id!=b.id),None) if 'Double Strike' in w.tags else None
                if self.mode!='basic' and tactics.attack_substitute(self,e,a,w,b):continue
                try:
                    result=e.attack(a,b,w,secondary=second)
                    if self.mode!='basic':tactics.after_attack(self,e,a,w,b,result)
                except IllegalAction:break
            a.attacks_left=0
        if a.subclass=='Sentinel' and a.level>=3 and a.bonus_left and a.active:
            opt=next((v for v in self.choices(e,a) if not v[1].ranged and 'saber' in v[1].name.lower()),None)
            if opt:
                try:e.attack(a,opt[2],opt[1],mode='bonus')
                except IllegalAction:pass
        if self.mode!='basic' and a.active:tactics.finish(self,e,a)
        # End-of-turn reload for a spent Loading weapon.
        if a.bonus_left and a.unloaded:
            name=sorted(a.unloaded)[0];e.reload(a,next((w for w in a.weapons if w.name==name),Weapon(name,0,Damage(1,1),0)))
