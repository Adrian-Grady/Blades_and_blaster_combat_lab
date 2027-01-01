"""Shared resolution, deliberately independent of tactical policies and content loaders."""
from collections import Counter,defaultdict
from math import floor
from .model import Actor,Weapon,Damage,Effect,Charge,Dice,Event,AttackResult,IllegalAction
from .board import Board,distance
from .geometry import circle_intersects,directional_intersects
from . import progression as prog
from . import class_actions as ca
from . import enemy_actions as ea
from . import vehicles as veh
from . import enemy_extra as ex
from . import force_extra as forcex
from . import gadgets_extra as gx
from . import talent_effects as te
from . import faction_abilities as fa
from . import era_factions as ef
from . import gamedata_loader as gl

NEGATIVE_CONDITIONS = frozenset({
    'Restrained', 'Grappled', 'Incapacitated', 'Blinded', 'Unconscious',
    'Prone', 'Burning', 'Disoriented', 'Frozen', 'Slowed', 'Stunned',
    'Frightened', 'Jammed', 'Pinned', 'Suppressed', 'Webbed', 'Demoralized',
})

class Engine:
    def __init__(self,board,actors,dice=None,trace=True,ruleset=None):
        veh.add_walkers(actors)
        self.ruleset=ruleset or f'v{gl.VERSION}'
        self.board=board; self.actors={a.id:a for a in actors}; self.dice=dice or Dice(); self.round=0; self.current=None
        self.trace=trace; self.events=[]; self.metrics=Counter(); self.exposure=defaultdict(set); self.order=[];self.skipped=set();self.scheduled_artillery=[];self.delayed_blasts=[];self.smoke=[];self.fire_zones=[];self.force_context=False;self.initiative_scores={};self.acted_this_round=set();self.acted_round=0
        if len(self.actors)!=len(actors):raise ValueError('duplicate actor id')
        if any(not board.passable(a.pos) for a in actors):raise ValueError('invalid starting position')
        if len({a.pos for a in actors if not a.mounted_on})!=sum(not a.mounted_on for a in actors):raise ValueError('overlapping spawn')
    def emit(self,kind,a,**data):
        self.metrics[kind]+=1
        if self.trace:self.events.append(Event(self.round,a.id if isinstance(a,Actor) else a,kind,data))
    def allies(self,a):return [b for b in self.actors.values() if b.team==a.team and b.id!=a.id]
    def enemies(self,a):return [b for b in self.actors.values() if b.team!=a.team and b.active]
    def can_react(self,a):return a.active and not (a.mounted_on and self.actors[a.mounted_on].name=='AT-RT') and (not a.pilot_id or veh.operational(self,a)) and self.current!=a.id and a.reaction and not a.has('Stunned') and not a.has('Frozen') and not a.has('Disoriented') and not a.has('No Reactions') and not a.has('Distracted') and not(a.surprised and 'Surprise immune' not in a.traits and self.round==1)
    def beast_enraged(self,a):return 'Beast' in a.traits and a.active and a.hp<=a.max_hp//2
    def target_ac(self,a,b,cover):
        ac=b.effective_ac
        if b.style=='Defense':
            # Defense grants +1 AC only while benefiting from physical Cover against the attacker.
            ac-=1
            if cover>0 and any(o.physical for o in self.board.cover_objects(a.pos,b.pos)):
                ac+=1
        if self.beast_enraged(b):
            # Beasts lose 2 AC at half HP or below.
            ac-=2
        ac+=ef.target_ac_bonus(self,b)
        return ac
    def gadget_dc_bonus(self,a,b):
        if a.style in ('Combined Arsenal','Gadgeteer') and b.id in a.weapon_damaged_this_turn:
            return 2
        return 0
    def react(self,a):
        if not self.can_react(a):raise IllegalAction('Reaction unavailable')
        a.reaction=False;self.emit('reaction',a)
    def initiative(self):
        order=[]
        for a in self.actors.values():
            if a.owner or a.vehicle_capacity or (a.mounted_on and self.actors[a.mounted_on].name=='AT-RT'):continue
            for slot in range(2 if 'Fast' in a.traits else 1):
                score=self.dice.d20('Initiative Advantage' in a.traits or (a.subclass in ('Gunslinger','Scoundrel') and a.level>=6))+a.dex+a.initiative_bonus-2*a.exhaustion+(2 if 'Guerrilla Warfare' in a.traits else 0)
                order.append((score,a.scores.get('dex',10),a.name,a.id,slot))
        self.initiative_scores={a.id:max((r[0] for r in order if r[3]==a.id),default=0) for a in self.actors.values()}
        self.order=[r[3] for r in sorted(order,key=lambda r:(-r[0],-r[1],r[2],r[3],r[4]))];return self.order
    def expire(self,a,phase):
        for b in self.actors.values():
            for k,e in list(b.effects.items()):
                if e.expires_actor==a.id and e.phase==phase and e.expires_turn<=a.turn:
                    b.effects.pop(k,None)
                    if k=='Concentration duration':self.cancel_charge(b,'duration ended',log=False)
                    if k=='Death Mark expiry':b.uses.pop('death_mark',None);b.uses.pop('death_mark_used',None)
                    if k=='Makashi duration':b.uses.pop('makashi_target',None)
                    if k=='Recklessness expiry':b.uses.pop('recklessness',None)
                    if k=='Juggernaut damage expiry':b.uses.pop('juggernaut_damage',None)
                    if k=='Passion expiry':b.uses.pop('passion',None)
                    if k in ('Direct Fire expiry','Analysis expiry'):b.marks.clear()
                    if k.startswith('weapon jam:'):b.weapon_jams.discard(k.split(':',1)[1])
                    self.emit('effect_expired',b,effect=k)
    def effect(self,b,name,clock=None,turns=1,phase='start',source=None):
        clock=clock or b
        if name=='Prone' and b.has('Anchored'):return
        if name=='Frightened' and b.subclass in prog.KNIGHTS and b.level>=6:return
        if name in ('Confused','Stunned') and b.has('Unrelenting immunity'):return
        b.effects[name]=Effect(name,clock.id,clock.turn+turns,phase,source.id if source else None);self.emit('effect',b,effect=name)
        if name in NEGATIVE_CONDITIONS:fa.opportunist_reaction(self,b,source)
    def visible(self,a,p):
        if not self.board.visible(a.pos,p):return False
        if a.has('Enhanced Sensor Suite'):return True
        for uid,expiry,center,radius,square in self.smoke:
            if self.actors[uid].turn>=expiry:continue
            if any((abs(c[0]-center[0])<radius+2.5 and abs(c[1]-center[1])<radius+2.5 if square else distance((c[0],c[1],center[2]),center)<=radius) and abs(z-center[2])<=10 for c,z in self.board.ray(a.pos,p)):return False
        return True
    def remember(self,a):
        if self.current!=a.id:return
        for b in self.enemies(a):
            if self.visible(b,a.pos):self.exposure[b.id,a.id].add(a.pos)
    def begin(self,a):
        if self.acted_round!=self.round:self.acted_this_round.clear();self.acted_round=self.round
        self.acted_this_round.add(a.id)
        self.current=a.id;a.turn+=1;self.expire(a,'start');ea.resolve_artillery(self,a);ex.resolve_thermal(self,a);a.reaction=True;a.style_used.clear();a.attacked_targets.clear();a.safe_move=0;a.moved=0;a.disengaged=False
        a.action_left=a.actions_per_turn;a.bonus_left=1;a.attacks_left=0;a.attack_weapon=None;a.move_left=max(0,a.speed-(10 if a.has('Suppressed') else 0))
        a.weapon_damaged_this_turn.clear()
        if a.has('Frozen') or a.has('Restrained') or a.has('Webbed') or a.has('Immobilized') or a.has('Anchored') or a.has('Grabbed') or a.has('Pinned by Trident') or fa.is_turret_locked(a) or ef.is_firing_locked(a):a.move_left=0
        if not ef.is_unstoppable(a):
            if a.has('Pinned') or a.has('Burdened'):a.move_left//=2
            if a.has('Tethered'):a.move_left=max(0,a.move_left-15)
        a.uses.pop('gadget_first',None);a.uses.pop('synergy_credit',None)
        a.took_damage=False
        if a.has('Slowed') or a.has('Disoriented'):a.bonus_left=0
        for key in list(self.exposure):
            if key[1]==a.id:del self.exposure[key]
        self.remember(a);self.emit('turn_start',a,turn=a.turn)
        a.uses.pop('sentinel_attacks',None);te.begin(self,a);prog.begin(self,a)
        if a.name=='Droideka' and a.turn-a.uses.get('last_damage_turn',0)>=2 and a.shields<20:a.shields=min(20,a.shields+self.dice.roll(8))
        if a.active:gx.fire_contact(self,a,a.pos)
        if a.active:fa.begin_turn(self,a)
        if a.active:ef.begin_turn(self,a)
        if a.active:ca.recurring_begin(self,a)
        if not a.active:
            if not a.dead and not a.stable and a.important:self.death_save(a)
            if not a.active:self.skip(a,'down');return False
        if a.surprised and 'Surprise immune' not in a.traits and self.round==1:
            self.skipped.add(a.id);self.skip(a,'surprise');return False
        if 'Vehicle' in a.traits and not veh.operational(self,a):self.skip(a,'inoperable vehicle');return False
        if a.has('Asleep'):self.skip(a,'sleep');return False
        if a.has('Incapacitated'):self.skip(a,'incapacitated');return False
        if a.has('Stunned'):
            self.unrelenting(a);self.skip(a,'stunned');return False
        if a.has('Confused'):
            roll=self.dice.roll(10);self.emit('confusion',a,roll=roll)
            if roll<9:
                if roll>=7:
                    targets=[b for b in self.actors.values() if b.id!=a.id and b.active and a.melee and distance(a.pos,b.pos)<=a.melee.normal and self.board.visible(a.pos,b.pos)]
                    if targets:self.attack(a,targets[self.dice.roll(len(targets))-1],a.melee,mode='free')
                else:
                    neighbors=list(self.board.neighbors(a.pos));budget=a.move_left
                    if neighbors:
                        q,_=neighbors[self.dice.roll(len(neighbors))-1]; dx=q[0]-a.pos[0];dy=q[1]-a.pos[1]
                        for _ in range(budget//5):
                            try:self.move(a,[self.board.point(a.pos[0]+dx,a.pos[1]+dy)])
                            except IllegalAction:break
                self.unrelenting(a);self.skip(a,'confused');return False
        forcex.release(self,a)
        if a.charge and a.charge.release_turn<=a.turn:
            charge=a.charge;self.cancel_charge(a,'release',log=False);target=self.actors[charge.target]
            if target.active:
                try:self.attack(a,target,charge.weapon,mode='free',consume=False);self.emit('charge_released',a,target=target.id)
                except IllegalAction:self.emit('charge_failed_target',a,target=target.id)
        return True
    def unrelenting(self,a):
        if 'Unrelenting' in a.traits:
            a.effects.pop('Stunned',None)
            self.effect(a,'Unrelenting immunity',phase='end')
    def skip(self,a,why):
        a.action_left=a.bonus_left=a.move_left=a.attacks_left=0
        if (a.charge and a.charge.release_turn<=a.turn) or a.concentrating=='Force Crush':self.cancel_charge(a,'missed release turn')
        self.emit('turn_skipped',a,reason=why)
    def end(self,a):
        if a.stance=='Soresu' and a.active and a.moved<=10 and not(a.surprised and self.round==1 and a.id in self.skipped):self.effect(a,'Soresu stationary')
        if a.active:
            te.end(self,a)
            fa.end_turn(self,a)
            ef.end_turn(self,a)
            if not (a.surprised and self.round==1 and a.id in self.skipped):prog.end(self,a)
            ca.recurring_end(self,a)
        self.expire(a,'end');self.emit('turn_end',a);self.current=None
    def require_turn(self,a):
        if self.current!=a.id or not a.active or a.has('Stunned'):raise IllegalAction('not an active turn')
    def spend(self,a,timing):
        self.require_turn(a)
        attr={'action':'action_left','bonus':'bonus_left','attack':'attacks_left'}[timing]
        if getattr(a,attr)<=0 or (timing=='bonus' and (a.has('Slowed') or a.has('Disoriented'))):raise IllegalAction(f'No {timing} available')
        if timing=='action' and a.has('Disoriented') and a.moved>0:raise IllegalAction('Disoriented: cannot both move and take an Action')
        setattr(a,attr,getattr(a,attr)-1)
        if timing=='action' and a.has('Disoriented'):a.move_left=0
        self.emit('spend',a,timing=timing)
    def open_attack(self,a,w):
        if a.attacks_left:raise IllegalAction('finish existing Attack action')
        self.spend(a,'action');a.attacks_left=(w.attacks if w.attacks is not None else a.attacks)+int(bool(a.uses.get('summary_exec_active')));a.attack_weapon=w.name
    def dash(self,a,timing='action'):
        if a.uses.get('locked_down') or a.uses.get('concussed_no_dash'):raise IllegalAction('Cannot Dash')
        self.spend(a,timing);a.move_left+=0 if a.has('Frozen') or a.has('Steady Aim') or a.has('Anchored') or a.has('Immobilized') or ef.is_firing_locked(a) else max(0,a.speed-(10 if a.has('Suppressed') and not ef.is_unstoppable(a) else 0))
    def disengage(self,a,timing='action'):self.spend(a,timing);a.disengaged=True
    def stand(self,a):
        self.require_turn(a)
        cost=0 if 'kinetic-actuators' in a.gear else 10
        if not a.has('Prone') or a.move_left<cost:raise IllegalAction('cannot stand')
        a.move_left-=cost;a.effects.pop('Prone');self.emit('stand',a)
    def reload(self,a,w):
        if w.name not in a.unloaded:raise IllegalAction('already loaded')
        self.spend(a,'bonus');a.unloaded.remove(w.name);self.emit('reload',a,weapon=w.name)
    def move(self,a,path,forced=False,vehicle_drive=False):
        if fa.is_turret_locked(a):
            if forced:return
            raise IllegalAction('Fixed Emplacement cannot move')
        if forced and (a.has('Anchored') or (a.subclass in prog.INQUISITORS and a.level>=14)):return
        if a.mounted_on:raise IllegalAction('mounted creature cannot move independently')
        if a.vehicle_capacity and not (vehicle_drive or forced):raise IllegalAction('pilot Action required')
        if not forced:self.require_turn(a)
        for index,q in enumerate(path):
            if not a.active:break
            options=dict(self.board.neighbors(a.pos))
            if q not in options:
                if forced:break
                raise IllegalAction('blocked movement')
            occupied=[b for b in self.actors.values() if b.id!=a.id and not b.dead and b.pos==q]
            if occupied and (forced or index==len(path)-1 or any(b.team!=a.team for b in occupied)):
                if forced:break
                raise IllegalAction('occupied')
            cost=options[q];old=a.pos
            if not forced and ef.is_unstoppable(a) and q[:2] in self.board.rough:cost=5+abs(q[2]-self.board.ground(a.pos[0],a.pos[1]))
            if not forced and fa.is_in_suppression_zone(self,a) and not ef.is_unstoppable(a):cost*=2
            if not forced and a.has('Frightened'):
                f=self.actors.get(a.effects['Frightened'].source)
                if f and self.board.visible(a.pos,f.pos) and distance(q,f.pos)<distance(a.pos,f.pos):raise IllegalAction('frightened movement')
            if not forced and (a.has('Frozen') or a.has('Restrained') or a.has('Webbed') or a.has('Immobilized') or a.has('Anchored') or a.has('Grabbed') or a.has('Pinned by Trident') or cost>a.move_left):raise IllegalAction('movement exhausted')
            if not forced and a.has('Disoriented'):a.action_left=0
            safe=forced or a.disengaged or a.safe_move>=5 or (a.subclass in prog.INQUISITORS and a.level>=14)
            if not safe:
                fa.overwatch_trigger(self,a,old,q)
                ef.suppressive_fire_trigger(self,a,old,q)
                for b in self.enemies(a):
                    w=b.melee
                    if not w or not self.can_react(b):continue
                    if distance(b.pos,old)<=w.normal<distance(b.pos,q) and self.board.visible(b.pos,old):
                        try:
                            result=self.attack(b,a,w,mode='reaction',damage_scale=ef.opportunity_attack_scale(a))
                            if result.hit and 'interception-matrix' in w.mods:a.move_left=max(0,a.move_left-10)
                        except IllegalAction:pass
            if not a.active or (not forced and a.move_left<cost):break
            if not forced:a.move_left-=cost;a.moved+=5;a.safe_move=max(0,a.safe_move-5)
            a.pos=q
            fa.follow_grab(self,a)
            ef.gravitic_mine_trigger(self,a)
            gx.fire_contact(self,a,q,old)
            for rider in veh.occupants(self,a):
                rider.pos=q
                if rider.charge and rider.charge.movement_breaks:self.cancel_charge(rider,'vehicle movement')
                for observer in self.enemies(rider):
                    if self.board.visible(observer.pos,q):self.exposure[observer.id,rider.id].add(q)
            if a.charge and a.charge.movement_breaks:self.cancel_charge(a,'movement')
            self.remember(a);self.emit('move',a,position=q,forced=forced)
            if not safe:
                fa.overwatch_trigger(self,a,old,q)
                for b in self.enemies(a):
                    w=b.melee
                    if b.style=='Interceptor' and w and self.can_react(b) and distance(b.pos,q)<=w.normal<distance(b.pos,old) and self.board.visible(b.pos,q):
                        try:
                            result=self.attack(b,a,w,mode='reaction')
                            if result.hit and 'interception-matrix' in w.mods:a.move_left=max(0,a.move_left-10)
                        except IllegalAction:pass
    def free_move(self,a,path,budget,avoid_oa=True):
        # Immediate voluntary movement allowed by a specific feature; no OAs, no normal budget expenditure.
        old=(self.current,a.move_left,a.disengaged,a.moved)
        self.current=a.id;a.move_left=budget;a.disengaged=avoid_oa or a.disengaged
        try:self.move(a,path)
        finally:self.current,a.move_left,a.disengaged,a.moved=old
    def face(self,a,direction):
        self.require_turn(a)
        if direction not in [(1,0),(-1,0),(0,1),(0,-1)]:raise IllegalAction('invalid facing')
        a.faced=direction
    def save(self,b,stat,dc,cover=0,adv=False,dis=False):
        if stat=='wis' and 'Clone' in b.traits and any('Clone' in a.traits and a.active and distance(a.pos,b.pos)<=10 for a in self.allies(b)):cover+=2
        if any(x.active and x.name=='Jedi Knight' and distance(x.pos,b.pos)<=60 for x in self.allies(b)):cover+=2
        if stat=='wis':adv|=b.has('Inspired');dis|=b.has('Demoralized')
        adv|=(stat=='wis' and b.subclass in prog.KNIGHTS|prog.CONSULARS and b.level>=11) or (stat=='str' and b.subclass in prog.SITH and b.level>=6) or (self.force_context and b.name=='Purge Trooper')
        adv|=forcex.aura(self,b,'Force Sanctuary',15)
        dis=dis or (stat=='wis' and b.has('Mindbroken'))
        n=self.dice.d20(adv,dis);total=n+b.save_mod(stat)+cover;ok=n==20 or (n!=1 and total>=dc)
        if not ok and b.subclass in ('Commando','Vanguard') and b.level>=9:
            cap=1+int(b.level>=12)+int(b.level>=17)
            if b.uses.get('indomitable',0)<cap:
                b.uses['indomitable']=b.uses.get('indomitable',0)+1;n=self.dice.d20(adv,dis);total=n+b.save_mod(stat)+cover;ok=n==20 or (n!=1 and total>=dc);self.emit('ability',b,name='Indomitable')
        self.emit('save',b,stat=stat,dc=dc,natural=n,total=total,success=ok)
        if not ok:
            for key in list(b.effects):
                if key.startswith('Feed on Fear:'):
                    caster=self.actors[key.split(':',1)[1]]
                    if caster.active and caster.uses.get('feed_round')!=self.round:caster.uses['feed_round']=self.round;self.heal(caster,self.dice.roll(6),caster)
        return ok
    def cancel_charge(self,a,why,log=True):
        if a.concentrating is not None and log:self.emit('concentration_broken',a,reason=why)
        forcex.cleanup(self,a);ef.cleanup_concentration(self,a);a.charge=None;a.concentrating=None
    def concentration(self,a,name):self.cancel_charge(a,'replacement');a.concentrating=name
    def start_charge(self,a,target,w,name,uses=1,movement_breaks=True):
        if uses is not None and a.uses.get(name,uses)<=0:raise IllegalAction('charge spent')
        self.attack_position(a,target,w,visible_only=True);self.spend(a,'action')
        if uses is not None:a.uses[name]=a.uses.get(name,uses)-1
        self.concentration(a,name);a.charge=Charge(name,target.id,w,a.turn+1,movement_breaks);self.emit('charge_started',a,target=target.id,name=name)
    def hurt(self,b,amount,source=None,kind='direct',poison=False,organic=False,nonlethal=False):
        if b.dead:return 0
        if kind in b.immunities:return 0
        if kind=='secondary' and 'blast-dampeners' in b.gear:amount//=2
        if kind in b.resistances or (b.subclass=='Juggernaut' and b.has('Channel Hatred')):amount//=2
        if (poison or organic) and ('Droid' in b.traits or 'Vehicle' in b.traits):return 0
        if source and source.team!=b.team and 'Clone' in b.traits:
            for guard in self.allies(b):
                if guard.name=='Clone Sergeant' and distance(guard.pos,b.pos)<=60 and self.can_react(guard) and amount>0:
                    self.react(guard);reduction=min(amount,self.dice.roll(6));amount-=reduction;self.metrics['prevented_damage']+=reduction;break
        if source and source.team!=b.team and kind in ('direct','melee','ranged','area','force','gadget') and fa.skriton_immune(b,source.pos):return 0
        amount=forcex.stabilize(self,b,max(0,int(te.incoming(self,b,amount,source,kind))))
        if amount>1 and kind!='shared_burden':amount=forcex.shared_burden(self,b,amount)
        original=amount
        if not amount:return 0
        b.effects.pop('Asleep',None)
        b.took_damage=True;old_shields=b.shields
        for layer in ['shields','temp_hp']:
            used=min(getattr(b,layer),amount);setattr(b,layer,getattr(b,layer)-used);amount-=used
            if layer=='shields':
                left=used
                for key in list(b.shield_grants):
                    n=min(left,b.shield_grants[key]);b.shield_grants[key]-=n;left-=n
                    if not left:break
        old=b.hp;b.hp=max(0,b.hp-amount)
        if old>0 and b.hp==0 and 'Unyielding HP' in b.traits and not b.uses.get('unyielding_used'):
            b.hp=1;b.uses['unyielding_used']=1;self.emit('unyielding',b)
        if old>0 and b.hp==0 and b.subclass in prog.KNIGHTS and b.level>=18 and not b.uses.get('death_yet_force'):
            b.uses['death_yet_force']=1;b.hp=b.max_hp//2;b.resources['Focus']=100;self.emit('ability',b,name='Death, yet the Force')
        loss=old-b.hp
        fa.on_holder_damaged(self,b,loss)
        if b.name=='Clone Shieldbearer' and not b.uses.get('riot_broken'):
            b.uses['riot_loss']=b.uses.get('riot_loss',0)+loss
            if b.uses['riot_loss']>=20:b.ac-=4;b.speed+=10;b.uses['riot_broken']=1;self.emit('riot_shield_destroyed',b)
        self.emit('damage',b,source=source.id if source else None,amount=original,hp_loss=loss,damage_kind=kind);self.metrics[f'hp_damage:{source.team if source else "environment"}']+=loss
        if old>0 and b.hp==0:
            b.downed_count+=1;b.death_success=b.death_failure=0;b.stable=nonlethal;b.dead=not b.important and not nonlethal
            b.recovery_due=600 if nonlethal else None;self.cancel_charge(b,'unconscious');self.emit('downed',b)
            if b.dead:ea.leader_down(self,b);ea.remove_shield_grants(self,b);fa.release_grab(self,b,'holder died');ef.on_ally_death(self,b)
            if 'Vehicle' in b.traits:veh.wreck(self,b,max(0,amount-old),source)
        elif old==0 and amount>0:
            b.stable=False;b.death_failure+=1
            if b.death_failure>=3:b.dead=True;self.emit('death',b)
        elif b.active and b.concentrating is not None:
            if not self.save(b,'con',max(10,original//2)):self.cancel_charge(b,'damage')
        if source and source.team!=b.team and b.subclass in prog.KNIGHTS and b.level>=14 and b.uses.get('harmony_round')!=self.round:
            b.uses['harmony_round']=self.round;b.resources['Focus']=min(100,b.resources.get('Focus',0)+10)
        b.uses['last_damage_turn']=b.turn
        if old_shields and not b.shields and b.subclass=='Vanguard' and source and source.team!=b.team:
            n=Damage(2,6).roll(self.dice)
            for other in list(self.actors.values()):
                if other.id!=b.id and not other.dead and circle_intersects(b.pos,other.pos,5,other.size):self.hurt(other,n,b,kind='area')
        return loss
    def heal(self,b,amount,source=None):
        if b.dead or b.has('Scar Soul'):return 0
        if amount>0 and fa.block_heal_reaction(self,b):return 0
        if b.has('Inhibited'):amount//=2
        old=b.hp;b.hp=min(b.max_hp,b.hp+max(0,amount));delta=b.hp-old
        if old==0 and b.hp>0:
            b.exhaustion+=0 if b.recovery_due is not None else 1;b.stable=False;b.recovery_due=None;b.death_success=b.death_failure=0;self.emit('revived',b)
        self.metrics['healing_hp']+=delta;self.emit('heal',b,amount=delta,source=source.id if source else None);return delta
    def death_save(self,b):
        n=self.dice.roll(20);self.emit('death_save',b,natural=n)
        if n==20:self.heal(b,1);return
        if n!=1 and n-2*b.exhaustion>=10:b.death_success+=1
        else:b.death_failure+=2 if n==1 else 1
        if b.death_failure>=3:b.dead=True;self.emit('death',b)
        elif b.death_success>=3:b.stable=True;self.emit('stabilized',b)
    def positions(self,a,b,w,visible_only=False):
        if not fa.turret_can_target(a,b.pos) or fa.skriton_pincer_blocked(a,w,b.pos):return []
        points={b.pos}
        if w.ranged and not visible_only:points|=self.exposure[a.id,b.id]
        return [p for p in sorted(points) if self.visible(a,p) and distance(a.pos,p)<=((w.long or w.normal) if w.ranged else w.normal+(5 if a.has('Phasing:'+w.name) else 0))+(10 if w.ranged and a.pos[2]-p[2]>=5 else 0)]
    def attack_position(self,a,b,w,visible_only=False,position=None):
        ps=self.positions(a,b,w,visible_only)
        if position is not None:ps=[p for p in ps if p==position]
        if not ps:raise IllegalAction('no legal attack position')
        return min(ps,key=lambda p:(self.cover_for(a,w,p),distance(a.pos,p),p))
    def cover_for(self,a,w,p):
        cover=self.board.cover(a.pos,p)
        target_actor=next((x for x in self.actors.values() if x.active and x.pos==p),None)
        if target_actor is not None:cover=max(cover,fa.riot_shield_cover(self,a,target_actor))
        if ('sniper-t1-b' in a.build_talents or 'Sniper half cover talent' in a.traits) and a.has('Steady Aim') and w.ranged and cover==2:cover=0
        if cover<=w.ignore_cover or (a.style=='Close Quarters Shooter' and w.ranged and distance(a.pos,p)<=15):return 0
        return cover
    def weapon_legal(self,a,w):
        return (ef.is_weapon_allowed(a,w) and not ((a.has('Jammed') or w.name in a.weapon_jams) and w.electronic and not ('Vibro' in w.name or 'Electro' in w.name)) and w.name not in a.unloaded and a.uses.get(w.name,1)>0)
    def attack(self,a,b,w,mode='attack',consume=True,position=None,secondary=None,adv=False,dis=False,nonlethal=False,damage_scale=1):
        if w.spread:raise IllegalAction('use Spread Shot command')
        if not ef.is_weapon_allowed(a,w):raise IllegalAction('weapon requires deployment and no prior movement')
        if not a.active or a.has('Stunned') or b.dead or (a.pilot_id and not veh.operational(self,a)):raise IllegalAction('inactive combatant')
        if nonlethal and w.ranged and not ('Stun Rounds' in w.tags or (a.subclass in ('Powertech','Mercenary') and a.level>=6 and 'blaster' in w.name.lower())):raise IllegalAction('nonlethal ranged unavailable')
        if consume and not self.weapon_legal(a,w):raise IllegalAction('weapon unavailable')
        if (a.has('Jammed') or w.name in a.weapon_jams) and w.electronic and not ('Vibro' in w.name or 'Electro' in w.name):raise IllegalAction('jammed')
        p=self.attack_position(a,b,w,position=position)
        if nonlethal and w.ranged and not(a.subclass in ('Powertech','Mercenary') and a.level>=6 and 'blaster' in w.name.lower()) and distance(a.pos,p)>w.normal/2:raise IllegalAction('outside Stun Rounds range')
        if secondary is not None:
            if 'Double Strike' not in w.tags or secondary.id==b.id:raise IllegalAction('invalid Double Strike target')
            self.attack_position(a,secondary,w)
        if mode=='attack':
            if a.attack_weapon!=w.name:raise IllegalAction('weapon not selected for Attack action')
            self.spend(a,'attack')
        elif mode=='reaction':self.react(a)
        elif mode=='bonus':self.spend(a,'bonus')
        elif mode=='action':self.spend(a,'action')
        elif mode!='free':raise IllegalAction('unknown attack timing')
        if consume:
            if w.name in a.uses:a.uses[w.name]-=1
            if 'Loading' in w.tags:a.unloaded.add(w.name)
        b=fa.rapid_response_intercept(self,a,b,w)
        b=ef.battle_master_intercept(self,a,b,w)
        if b.pos!=p and self.positions(a,b,w,True):p=b.pos
        result=self.resolve_attack(a,b,w,p,adv,dis,nonlethal,damage_scale)
        if a.subclass in prog.CONSULARS and a.level>=5 and self.current==a.id and not a.uses.get('synergy_cast'):a.uses['synergy_credit']=1
        if secondary is not None and secondary.active and a.active:
            second=self.resolve_attack(a,secondary,w,self.attack_position(a,secondary,w),adv,dis,nonlethal)
            if result.hit and second.hit and 'bifurcating-emitter' in w.mods:
                self.hurt(b,self.dice.roll(4),a,kind='secondary');self.hurt(secondary,self.dice.roll(4),a,kind='secondary')
        if w.electrowave:
            # Directly behind the original target along the attack ray, using a 5ft-wide grid line.
            from .geometry import directional_intersects
            dx=p[0]-a.pos[0];dy=p[1]-a.pos[1];dz=p[2]-a.pos[2];length=max(1,distance(a.pos,p));end=tuple(p[i]+(p[i]-a.pos[i])*w.electrowave/length for i in range(3))
            extra=__import__('dataclasses').replace(w,normal=w.normal+w.electrowave,electrowave=0)
            for x in list(self.actors.values()):
                if x.id not in (a.id,b.id) and not x.dead and directional_intersects(p,end,x.pos,w.electrowave,'line',x.size) and self.positions(a,x,extra,True):self.resolve_attack(a,x,extra,x.pos,adv,dis,nonlethal)
        if 'recoil-transfer-system' in a.gear and 'High Recoil' in w.tags and self.current==a.id and 'recoil_transfer' not in a.style_used and a.active and not a.mounted_on:
            options=[q for q,c in self.board.neighbors(a.pos) if distance(q,p)>distance(a.pos,p) and not any(x.active and x.id!=a.id and x.pos==q for x in self.actors.values())]
            if options:
                a.style_used.add('recoil_transfer');self.free_move(a,[max(options,key=lambda q:distance(q,p))],5,avoid_oa=False)
        return result
    def resolve_attack(self,a,b,w,p,adv,dis,nonlethal,damage_scale=1):
        d=distance(a.pos,p);cover=self.cover_for(a,w,p);
        if b.mounted_on and b.mount_cover>w.ignore_cover and not (a.style=='Close Quarters Shooter' and w.ranged and d<=15):cover=max(cover,b.mount_cover)
        bonus=w.bonus-2*a.exhaustion+a.flow+prog.attack_bonus(a,w)+2*int(forcex.aura(self,a,'Battle Meditation',30))
        meditation_ac=2*int(forcex.aura(self,b,'Battle Meditation',30))
        dis|=a.has('Blinded') or a.has('Distracted')
        adv|=b.has('Blinded')
        support,ignore=ea.bonuses(self,a,b);bonus+=support+ex.observation_bonus(self,a,b,w)
        sharpshooter_aim=a.has('Sharpshooter Aim') and w.name=='Disruptor Rifle'
        if sharpshooter_aim:bonus+=2;a.effects.pop('Sharpshooter Aim',None)
        if cover<=ignore:cover=0
        if any(x.name.startswith('ST-X') for x in ea.network(self,b)):cover+=1
        saber='Saber' in w.name or 'saber' in w.name
        first_shii=a.stance=='Shii-Cho' and saber and b.id not in a.attacked_targets and self.current==a.id
        if first_shii:bonus+=1
        if saber and a.stance=='Makashi' and a.uses.get('makashi_target')==b.id:bonus+=2
        if saber and a.stance=='Makashi' and a.uses.get('makashi_target')!=b.id:a.uses.pop('makashi_target',None)
        aimed=a.has('Steady Aim') and w.ranged and 'aim_used' not in a.style_used
        if aimed:bonus+=4 if 'sniper-t4-b' in a.build_talents else 2
        if a.stance=='Niman' and saber and a.has('Niman accuracy'):bonus+=2;a.effects.pop('Niman accuracy',None)
        first_target=b.id not in a.attacked_targets
        talent_bonus,talent_adv,talent_dis=te.before_attack(self,a,b,w,first_target);bonus+=talent_bonus;adv|=talent_adv;dis|=talent_dis
        fa_bonus,fa_adv,fa_dis=fa.attack_modifiers(self,a,b,w);bonus+=fa_bonus;adv|=fa_adv;dis|=fa_dis
        ef_bonus,ef_adv,ef_dis=ef.attack_modifiers(self,a,b,w);bonus+=ef_bonus;adv|=ef_adv;dis|=ef_dis
        if a.subclass in ('Gunslinger','Scoundrel') and a.level>=6 and first_target and self.initiative_scores.get(b.id,0)>self.initiative_scores.get(a.id,0) and not a.uses.get('shot_first:'+b.id):adv=True;a.uses['shot_first:'+b.id]=1
        if a.subclass in ('Operative','Sniper') and a.level>=14 and b.id not in self.acted_this_round:adv=True
        if any(x.active and x.team==a.team and b.has('Holo-Targeting:'+x.id) for x in self.actors.values()):bonus+=2
        a.attacked_targets.add(b.id)
        if a.uses.get('death_mark'):
            if a.uses['death_mark']!=b.id:dis=True
            elif not a.uses.get('death_mark_used'):adv=True;a.uses['death_mark_used']=1
        if saber and a.has('Frenzied Strike'):adv=True;a.effects.pop('Frenzied Strike',None)
        if a.subclass=='Shadow' and saber and not a.resources.get('Impulse',0):dis=True
        if a.has('Next attack disadvantage'):dis=True;a.effects.pop('Next attack disadvantage',None)
        if a.has('Dark Infusion'):bonus+=2
        if a.has('Invisible'):adv=True;a.effects.pop('Invisible',None)
        if b.has('Invisible'):dis=True
        if a.uses.get('visor_target')==b.id:bonus+=2
        if b.name=='AT-DP':
            dx=a.pos[0]-b.pos[0];dy=a.pos[1]-b.pos[1];fx,fy=b.faced
            if dx*fx+dy*fy>=abs(dx*fy-dy*fx):bonus-=2
        elevated=w.ranged and a.pos[2]-p[2]>=5
        bonus+=int(elevated)
        if w.ranged:
            dis|=(d>w.normal+(10 if elevated else 0) and not(a.subclass=='Sniper' and a.level>=3)) or (a.style!='Close Quarters Shooter' and any(x.melee and distance(a.pos,x.pos)<=x.melee.normal and not x.has('Stunned') for x in self.enemies(a)))
            if a.style=='Close Quarters Shooter' and any(distance(a.pos,x.pos)>5 and x.melee and distance(a.pos,x.pos)<=x.melee.normal for x in self.enemies(a)):dis=True
        dis|=bool(w.min_range and d<w.min_range)
        if a.has('Frightened'):
            e=a.effects['Frightened'];f=self.actors.get(e.source);dis|=bool(f and self.board.visible(a.pos,f.pos))
        if 'cortosis-plating' in b.gear and 'Melting' in w.tags:bonus-=1
        if a.style=='Rifleman' and w.ranged and self.board.cover(p,a.pos,True):bonus+=2
        if a.style=='Duelist' and not w.ranged and not w.two_handed:bonus+=2 # single wielded weapon abstraction
        if 'Imperial' in a.traits and any('Vehicle' in x.traits and veh.operational(self,x) and distance(a.pos,x.pos)<=15 for x in self.allies(a)):bonus+=1
        if b.has('Prone') and not w.ranged:adv=True
        if 'Stationary Accuracy' in a.traits and w.ranged and a.moved==0 and self.current==a.id:bonus+=1
        if self.beast_enraged(a):bonus+=2
        if b.turn==0 and ('Opening Advantage' in a.traits or (self.round==1 and ('Rebel Ambush' in a.traits or 'SpecForce Ambush' in a.traits))):adv=True
        for guard in self.allies(b):
            if guard.name=='MagnaGuard' and distance(guard.pos,b.pos)<=5 and self.can_react(guard):
                self.react(guard);dis=True;break
        if b.has('Stunned') and 'Boss' in b.traits:adv=True
        if a.name in ('Clone Heavy Gunner','Heavy Stormtrooper','Rebel Heavy Gunner') and not self.save(b,'wis',14):self.effect(b,'Pinned',b,1,'end',a)
        eff_ac=self.target_ac(a,b,cover)
        n=self.dice.d20(adv,dis);total=n+bonus;total=ea.override(self,a,b,total,eff_ac+cover+meditation_ac,n);crit_range=(min(w.crit,19) if sharpshooter_aim else w.crit)-(1 if a.style=='Flanker' and b.size=='Medium' and not max(self.board.cover(a.pos,p),b.mount_cover if b.mounted_on else 0) else 0)-(1 if a.subclass=='Marauder' and a.has('Channel Hatred') else 0)-(1 if a.subclass in prog.SITH and a.level>=11 else 0)
        hit=(b.has('Stunned') and 'Boss' not in b.traits) or n==20 or (n!=1 and total>=eff_ac+cover+meditation_ac)
        if hit and ex.dodge(self,a,b,w,total,cover,n):hit=False
        crit=hit and n>=crit_range-int(a.has('Marauder critical')) and not ('juggernaut-t3-a' in b.build_talents and b.has('Channel Hatred')); damage=0
        self.emit('attack',a,target=b.id,weapon=w.name,natural=n,total=total,cover=cover,hit=hit,critical=crit,position=p)
        if aimed:a.style_used.add('aim_used')
        if hit and self.deflect(a,b,w,total):
            te.deflected(self,b)
            if b.stance=='Djem So':self.effect(b,'Djem So',b,1,'end')
            return AttackResult(False,False,0,n,total,cover,p)
        if not hit and saber and a.stance=='Vapaad' and self.current==a.id and a.reaction and a.uses.get('vapaad_round')!=self.round:
            a.reaction=False;a.uses['vapaad_round']=self.round;self.emit('reaction',a);n=self.dice.d20(adv,dis);total=n+bonus;hit=(n==20 or n!=1 and total>=eff_ac+cover+meditation_ac);crit=hit and n>=crit_range
            self.emit('reroll',a,natural=n,total=total,hit=hit)
        if not hit:
            if b.stance=='Djem So':self.effect(b,'Djem So',b,1,'end')
            if saber and a.stance=='Makashi':a.uses.pop('makashi_target',None)
            if not w.ranged:fa.melee_miss_counter(self,a,b)
            objects=[o for o in self.board.cover_objects(a.pos,p) if o.physical]
            if 'High Recoil' in w.tags and objects:self.damage_terrain(a,objects[0],w.damage.roll(self.dice),w)
            return AttackResult(hit,crit,0,n,total,cover,p)
        damage=(w.damage.count*w.damage.sides*(2 if crit else 1)+w.damage.flat if a.subclass in ('Sniper','Operative') and a.level>=18 else w.damage.roll(self.dice,crit,a.style=='Heavy Weapon Fighting' and w.two_handed))+int(first_shii)
        if saber and a.stance=='Djem So' and a.has('Djem So'):damage+=Damage(1,8).roll(self.dice,crit);a.effects.pop('Djem So',None)
        if a.has('Driven Strike'):damage+=Damage(1,8).roll(self.dice,crit);a.effects.pop('Driven Strike',None)
        damage=te.damage(self,a,b,w,crit,first_target,prog.hit_damage(self,a,w,crit,damage))
        if saber and (a.subclass in ('Marauder','Juggernaut') or a.name=='Sith Assassin'):self.effect(a,'Saber hit')
        if 'Rage' in b.resources:b.resources['Rage']=min(8*b.scores['con'],b.resources['Rage']+10+5*int(b.level>=10))
        if aimed:damage+=min(9,2+(a.level-3)//2)*8*(2 if crit else 1) if a.level>=18 else Damage(min(9,2+(a.level-3)//2),8).roll(self.dice,crit)
        if saber and a.stance=='Ataru' and self.current==a.id:
            a.move_left+=5
            if a.moved>=20 and 'ataru' not in a.style_used:damage+=Damage(1,6).roll(self.dice,crit);a.style_used.add('ataru')
        if saber and a.stance=='Makashi':a.uses['makashi_target']=b.id;self.effect(a,'Makashi duration',a,1,'end')
        if 'Focus' in a.resources and a.subclass!='Shadow':a.resources['Focus']=min(100,a.resources['Focus']+(20 if a.resources['Focus']<50 else 10))
        if saber and a.stance=='Niman':self.effect(a,'Niman range',a,1,'end')
        if self.round==1 and not a.uses.get('opening_bonus_spent'):
            extra=Damage(2,6) if 'SpecForce Ambush' in a.traits or (a.style=='Ambusher' and b.turn==0) else Damage(1,10) if 'Rebel Ambush' in a.traits else None
            if extra:damage+=extra.roll(self.dice,crit);a.uses['opening_bonus_spent']=1
        if (a.has('Jammed') or w.name in a.weapon_jams) and ('Vibro' in w.name or 'Electro' in w.name):damage//=2
        if 'Vehicle' in b.traits:damage*=w.vehicle_multiplier
        for ally in sorted(self.allies(b),key=lambda x:x.id):
            if ally.style=='Bodyguard' and distance(ally.pos,b.pos)<=5 and self.can_react(ally) and damage>0:
                self.react(ally);reduction=min(damage,self.dice.roll(6)+ally.pb);damage-=reduction;self.metrics['prevented_damage']+=reduction;break
        if a.has('Dark Infusion'):damage+=2
        if self.beast_enraged(a):damage+=2
        if 'Dirty Fighter' in a.traits and any(k in NEGATIVE_CONDITIONS for k in b.effects):damage+=2
        damage+=fa.extra_damage_bonus(self,a,b,NEGATIVE_CONDITIONS)
        damage+=ef.extra_damage(self,a,b,w)
        if b.has('Dread Mark:'+a.id) and 'dread_mark' not in a.style_used:damage+=Damage(1,6).roll(self.dice,crit);a.style_used.add('dread_mark')
        if 'heavy-payload' in w.mods and 'Vehicle' in b.traits:damage+=Damage(1,8).roll(self.dice,crit)
        damage=int(damage*damage_scale)
        if {'ion-converter','ionized-edge'} & w.mods and ('Droid' in b.traits or b.shields):
            ion=Damage(1,6).roll(self.dice,crit);damage+=ion if 'Droid' in b.traits else min(ion,max(0,b.shields-damage))
        if 'shield-dispersal' in w.mods and 0<b.shields<damage:damage+=min(damage-b.shields,b.shields)
        was_active=b.active;prev_shields=b.shields;prev_temp=b.temp_hp
        damage=ef.directional_barrier_absorb(self,a,b,w,damage)
        dealt=self.hurt(b,forcex.absorb(self,b,w,damage),a,nonlethal=nonlethal)
        if (dealt>0 or b.shields<prev_shields or b.temp_hp<prev_temp) and self.current==a.id:a.weapon_damaged_this_turn.add(b.id)
        if a.subclass in ('Commando','Vanguard') and a.level>=14 and b.active:self.effect(b,'Holo-Targeting:'+a.id,a,1,'start',a)
        if was_active and not b.active and a.subclass in prog.SITH and a.level>=14:a.resources['Rage']=min(8*a.scores['con'],a.resources.get('Rage',0)+40)
        if nonlethal and not b.active and 'containment-emitter' in w.mods:b.recovery_due=1200
        te.after_hit(self,a,b,w,crit)
        fa.on_weapon_hit(self,a,b,w,crit)
        ef.on_weapon_hit(self,a,b,w)
        if was_active and not b.active:te.on_kill(self,a,b);ef.on_kill(self,a,b)
        if a.name=='Sith Assassin' and (crit or (was_active and not b.active)):ea.cull(self,a,b,damage)
        if damage>0 and b.present:ca.detonate(self,b)
        if not nonlethal:
            if 'inhibiting-crystal' in w.mods and damage>0:self.effect(b,'Inhibited',a,1,'start',a)
            if crit and 'concussive-bolts' in w.mods:self.push(b,a.pos,10)
            if crit and 'disruptive-bolts' in w.mods and 'Droid' in b.traits:self.effect(b,'Jammed',a,1,'start',a)
            if crit and not w.ranged and 'volatile-plating' in b.gear:
                n=self.dice.roll(8);self.hurt(a,n,b,kind='secondary');self.hurt(b,n,b,kind='secondary')
            if 'explosive-bolts' in w.mods or (crit and 'unstable-crystal' in w.mods):
                n=w.damage.roll(self.dice) if 'explosive-bolts' in w.mods and 'Loading' in w.tags else self.dice.roll(4 if 'explosive-bolts' in w.mods else 6)
                for x in self.actors.values():
                    if x.id!=b.id and not x.dead and circle_intersects(p,x.pos,5,x.size):self.hurt(x,n,a,kind='secondary')
        if a.style=='Skirmisher' and self.current==a.id and 'skirmisher' not in a.style_used:a.safe_move=10;a.style_used.add('skirmisher')
        if a.style=='Suppressor' and damage>0 and 'High Recoil' in w.tags and 'suppressor' not in a.style_used:
            self.effect(b,'Suppressed',a);a.style_used.add('suppressor')
        if crit and 'weighted-construction' in w.mods and ['Tiny','Small','Medium','Large','Huge','Gargantuan'].index(b.size)<=['Tiny','Small','Medium','Large','Huge','Gargantuan'].index(a.size):self.effect(b,'Prone',b,100000,'start',a)
        if crit and 'Electrified' in w.tags:
            if 'grounding-circuit' in b.gear and self.can_react(b):
                self.react(b)
                if self.save(b,'con',14):self.effect(b,'Slowed',a)
                else:self.effect(b,'Stunned',a)
            else:self.effect(b,'Stunned',a)
        if w.blast:
            if 'fragmentation-emitter' in w.mods:
                for t in self.board.terrain:
                    if any(circle_intersects(p,(x,y,t.base_z),w.blast) for x,y in t.cells):self.damage_terrain(a,t,damage//2,w)
            for x in self.actors.values():
                if x.id!=b.id and not x.dead and circle_intersects(p,x.pos,w.blast,x.size):self.hurt(x,damage//2,a,kind='secondary')
        return AttackResult(hit,crit,damage,n,total,cover,p)
    def deflect(self,a,b,w,total):
        if not b.active or b.has('Stunned') or b.has('Asleep'):return False
        blaster=w.ranged and ('blaster' in w.name.lower() or 'laser' in w.name.lower() or w.name in ('Rifle','Twin Blasters','Arm Cannon','Integrated Blaster'))
        focus=b.resources.get('Focus',0)
        if b.subclass=='Guardian' and focus>50:
            bonus=4 if focus>90 else 2 if focus>70 else 0
            if self.save(b,'dex',total,bonus):self.emit('deflect',b,attacker=a.id);return True
        if blaster:
            if ef.saber_deflection(self,a,b,w,total):return True
            if b.has('Agile Ward') or b.has('Defensive Ward') or b.has('Saber Ward') or (b.subclass=='Sage' and b.resources.get('Balance',50)<15):
                if self.save(b,'dex',total):self.emit('deflect',b,attacker=a.id);return True
            modifier={'Imperial Inquisitor':8,'Jedi Knight':8,'Sith Assassin':9}.get(b.name)
            if modifier is not None and self.can_react(b) and (b.name!='Sith Assassin' or b.has('Saber hit')):
                self.react(b)
                if self.dice.roll(20)+modifier>=total:
                    self.emit('deflect',b,attacker=a.id)
                    if b.name=='Jedi Knight' and 'cortosis-weave' not in w.mods:
                        reflected=Weapon('Reflected Blaster',9,Damage(1,8,5),w.normal,w.long,electronic=False)
                        candidates=[x for x in self.enemies(b) if self.positions(b,x,reflected,True)]
                        if candidates:self.attack(b,min(candidates,key=lambda x:(x.hp,x.id)),reflected,mode='free',consume=False)
                    return True
            if b.subclass in ('Marauder','Juggernaut') and b.has('Saber hit') and self.can_react(b):
                self.react(b)
                if self.save(b,'dex',total):self.emit('deflect',b,attacker=a.id);return True
        return False
    def damage_terrain(self,a,t,amount,w=None,*,explosive=False,already_doubled=False,multiplier=1):
        change=t.damage(amount,explosive=explosive or bool(w and w.explosive),already_doubled=already_doubled,multiplier=multiplier*(w.terrain_multiplier if w else 1),flat=5 if w and a.style=='Siege Gunner' else 0)
        if change:
            self.emit('terrain_changed',a,terrain=t.id,state=t.state);self.metrics['terrain_stages']+=change
            if t.state==2:ef.on_terrain_destroyed(self,a,t)
        return change
    def area(self,a,center,radius,damage,dc,stat,range_,timing='action',half=True,explosive=False,already_doubled=False,uses=None,name='Area',push=0,minimum=0,loading=False,stationary=False,shape='circle'):
        if shape not in ('circle','cone','line'):raise IllegalAction('unknown area shape')
        if distance(a.pos,center)<minimum or (stationary and a.moved) or (loading and name in a.unloaded):raise IllegalAction('area weapon unavailable')
        if distance(a.pos,center)>range_+(10 if a.pos[2]-center[2]>=5 else 0) or not self.visible(a,center):raise IllegalAction('area target unavailable')
        if uses is not None and a.uses.get(name,uses)<=0:raise IllegalAction('ability spent')
        self.spend(a,timing)
        if uses is not None:a.uses[name]=a.uses.get(name,uses)-1
        if loading:a.unloaded.add(name)
        if stationary:a.move_left=0
        rolled=damage.roll(self.dice);self.emit('area',a,name=name,point=center,roll=rolled)
        for b in list(self.actors.values()):
            if b.dead or (shape!='circle' and b.id==a.id) or not (circle_intersects(center,b.pos,radius,b.size) if shape=='circle' else directional_intersects(a.pos,center,b.pos,radius,shape,b.size)):continue
            ok=self.save(b,stat,dc,max(self.board.cover(center if shape=='circle' else a.pos,b.pos),b.mount_cover if b.mounted_on else 0));self.hurt(b,(rolled//2 if not ok else 0) if b.name in ('Clone Combat Engineer','Rebel SpecForce Operative: Demolitionist') and half else rolled//2 if ok and half else 0 if ok else rolled,a,kind='area')
            if push and not ok and b.active:self.push(b,center,push)
        if explosive:
            for t in self.board.terrain:
                if any((circle_intersects(center,(x,y,t.base_z),radius) if shape=='circle' else directional_intersects(a.pos,center,(x,y,t.base_z),radius,shape)) for x,y in t.cells):self.damage_terrain(a,t,rolled,explosive=True,already_doubled=already_doubled)
    def spread_shot(self,a,w,point,timing='attack'):
        if not w.spread or not self.weapon_legal(a,w) or distance(a.pos,point)==0:raise IllegalAction('invalid Spread Shot')
        if timing=='attack' and a.attack_weapon!=w.name:raise IllegalAction('weapon not selected')
        self.spend(a,timing)
        if w.name in a.uses:a.uses[w.name]-=1
        if 'Loading' in w.tags:a.unloaded.add(w.name)
        dc=8+w.bonus;rolled=w.damage.roll(self.dice,False,a.style=='Heavy Weapon Fighting' and w.two_handed)
        # Source specifies a save but not success damage; lab convention: half on success.
        for b in list(self.actors.values()):
            if b.id==a.id or b.dead or not directional_intersects(a.pos,point,b.pos,w.spread,'cone',b.size) or not self.board.visible(a.pos,b.pos):continue
            ok=self.save(b,'dex',dc,self.board.cover(a.pos,b.pos));n=rolled//2 if ok else rolled
            if b.subclass in ('Scoundrel','Gunslinger') and b.level>=10:n=0 if ok else rolled//2
            self.hurt(b,n,a,kind='area')
            if not ok and 'repulsor-discharge' in w.mods:self.push(b,a.pos,5)
        if 'High Recoil' in w.tags:
            for t in self.board.terrain:
                if any(directional_intersects(a.pos,point,(x,y,t.base_z),w.spread,'cone') for x,y in t.cells):self.damage_terrain(a,t,rolled,w)
        self.emit('area',a,name=w.name,point=point,roll=rolled)
    def attack_obstacle(self,a,t,w,timing='attack'):
        # Deliberate terrain strike: object attack roll/AC is not specified by core terrain rules.
        # This lab command assumes a reachable, stationary obstacle is hit; not a new production rule.
        if timing=='attack' and a.attack_weapon!=w.name:raise IllegalAction('weapon not selected for Attack action')
        if t.state==2 or t.threshold is None or not self.weapon_legal(a,w):raise IllegalAction('invalid terrain target')
        if not any(distance(a.pos,(x,y,t.base_z))<=(w.long or w.normal) and all(o.id==t.id or not o.opaque for o in self.board.crossed(a.pos,(x,y,t.base_z))) for x,y in t.cells):raise IllegalAction('terrain out of reach')
        self.spend(a,timing)
        if w.name in a.uses:a.uses[w.name]-=1
        if 'Loading' in w.tags:a.unloaded.add(w.name)
        return self.damage_terrain(a,t,w.damage.roll(self.dice),w)
    def push(self,b,center,feet):
        if fa.is_turret_locked(b) or ef.is_heavy_mount_immune(b):return
        dx=b.pos[0]-center[0];dy=b.pos[1]-center[1]
        if 'inertial-dampeners' in b.gear:feet=max(0,feet-10)
        if dx==dy==0 or b.mounted_on or b.has('Anchored') or (b.subclass in prog.INQUISITORS and b.level>=14):return
        vx,vy=((5 if dx>0 else -5),0) if abs(dx)>=abs(dy) else (0,(5 if dy>0 else -5))
        self.move(b,[self.board.point(b.pos[0]+vx*i,b.pos[1]+vy*i) for i in range(1,feet//5+1)],forced=True)
