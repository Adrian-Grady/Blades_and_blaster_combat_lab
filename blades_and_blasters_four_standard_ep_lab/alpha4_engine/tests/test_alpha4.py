"""Deterministic regressions for the six-pass implementation increment."""
import unittest
from bblab.model import Actor,Weapon,Damage,Dice,IllegalAction
from bblab.engine import Engine
from bblab.board import Board,Terrain
from bblab.catalogue import enemy,pregen,PREGENS
from bblab.builds import profile,MILESTONES
from bblab import enemy_extra as ex,force_extra as fx,gadgets_extra as gx,talent_effects as te,combat_gear as cg
from bblab.operations import rest
from bblab.gear import configure_armor

def actor(uid,pos=(15,10,0),team='pc',hp=100):return Actor(uid,uid,team,pos,hp,14,30,{},())
def start(actors,dice=None,terrain=()):
    e=Engine(Board(80,60,list(terrain)),actors,dice);e.round=1;e.begin(actors[0]);return e

def caster(name='Force Burden',sub='Guardian'):
    a=pregen(sub,'a',(5,10,0));a.known_force=frozenset({name});a.resources['FP']=20;return a

class EnemyPass(unittest.TestCase):
    def test_feed_single_use(self):
        a=enemy('Imperial Probe Droid','a',(5,10,0));v=enemy('AT-ST','v',(10,10,0));b=actor('b');e=start([a,v,b]);ex.observation(e,a,b)
        self.assertEqual(a.action_left,0);self.assertEqual(ex.observation_bonus(e,v,b,v.weapons[0]),2);self.assertEqual(ex.observation_bonus(e,v,b,v.weapons[0]),0)
    def test_forward_observation(self):
        a=enemy('Rebel Pathfinder','a',(5,10,0));v=enemy('Rebel Marksman','v',(10,10,0));b=actor('b');e=start([a,v,b]);ex.observation(e,a,b)
        self.assertEqual(a.bonus_left,0);self.assertEqual(ex.observation_bonus(e,v,b,v.weapons[0]),2);e.end(a);e.begin(a)
        with self.assertRaises(IllegalAction):ex.observation(e,a,b)
    def test_crush_threshold(self):
        a=enemy('TX-225 Occupier','a',(5,10,0));t=Terrain('wall',frozenset({(10,10)}),30);f=Terrain('fortified',frozenset({(5,15)}),50);e=start([a],terrain=(t,f));
        with self.assertRaises(IllegalAction):ex.crush(e,a,f)
        ex.crush(e,a,t);self.assertEqual((t.state,a.action_left),(1,0))
    def test_delayed_detonation(self):
        a=enemy('Clone Trooper','a',(5,10,0));b=actor('b',(30,10,0));t=Terrain('cover',frozenset({(30,15)}),10);e=start([a,b],Dice(scripted=[3]*4),[t]);ex.thermal(e,a,b.pos);self.assertEqual(b.hp,100);e.end(a);e.round=2;e.begin(a);self.assertEqual((b.hp,t.state),(88,2))
    def test_auxiliary_other_target(self):
        a=enemy('AT-ST','a',(5,10,0));b=actor('b');e=start([a,b]);a.attacked_targets.add(b.id)
        with self.assertRaises(IllegalAction):ex.auxiliary(e,a,b)
    def test_aim_bonus_action(self):
        a=enemy('Clone Sharpshooter','a',(5,10,0));b=actor('b');e=start([a,b]);ex.aim(e,a);self.assertTrue(a.has('Sharpshooter Aim'));self.assertEqual(a.bonus_left,0)
    def test_bx_dodge(self):
        a=actor('a',(5,10,0));b=enemy('BX Commando Droid','b',(15,10,0));e=start([a,b]);w=Weapon('test',5,Damage(1,6),30);self.assertTrue(ex.dodge(e,a,b,w,b.ac,0,12));self.assertFalse(b.reaction)

class ForcePass(unittest.TestCase):
    def test_unselected_rejected(self):
        a=caster();b=actor('b',team='enemy');e=start([a,b]);a.known_force=frozenset()
        with self.assertRaises(IllegalAction):fx.cast(e,a,'Force Burden',[b])
        self.assertEqual(a.resources['FP'],20)
    def test_burden(self):
        a=caster();b=actor('b',team='enemy');e=start([a,b]);fx.cast(e,a,'Force Burden',[b]);self.assertEqual(a.resources['FP'],19);e.end(a);e.begin(b);self.assertEqual(b.move_left,15);e.end(b);e.begin(a);self.assertFalse(b.has('Burdened'))
    def test_stabilize(self):
        a=caster('Force Stabilize');b=actor('b');e=start([a,b]);fx.cast(e,a,'Force Stabilize',[b]);e.hurt(b,200);self.assertEqual(b.hp,1);self.assertIsNone(a.concentrating);e.hurt(b,50);self.assertEqual(b.hp,1)
    def test_sanctuary_advantage_and_cleanup(self):
        a=caster('Force Sanctuary');b=actor('b');e=start([a,b],Dice(scripted=[1,20,1]));fx.cast(e,a,'Force Sanctuary');self.assertTrue(e.save(b,'dex',20));e.cancel_charge(a,'test');self.assertFalse(e.save(b,'dex',20));self.assertFalse(a.has('Force Sanctuary'))
    def test_crush_delayed(self):
        a=caster('Force Crush');b=actor('b',team='enemy');e=start([a,b],Dice(scripted=[1]+[3]*8));fx.cast(e,a,'Force Crush',[b],close_range=15);self.assertEqual(b.hp,100);e.end(a);e.begin(a);self.assertEqual(b.hp,76);self.assertIsNone(a.concentrating)
    def test_crush_interrupt(self):
        a=caster('Force Crush');b=actor('b',team='enemy');e=start([a,b],Dice(scripted=[1]));fx.cast(e,a,'Force Crush',[b],close_range=15);e.hurt(a,1,b);e.end(a);e.begin(a);self.assertEqual(b.hp,100);self.assertIsNone(a.concentrating)
    def test_wither_recovery(self):
        a=caster('Wither','Sorcerer');b=actor('b',team='enemy');e=start([a,b],Dice(scripted=[1]+[3]*5));fx.cast(e,a,'Wither',[b]);self.assertEqual((b.hp,b.max_hp),(85,85));rest(b,'long',Dice());self.assertEqual((b.hp,b.max_hp),(100,100))
    def test_scar_soul_round_save(self):
        a=caster('Scar Soul','Sorcerer');b=actor('b',team='enemy');b.hp=50;e=start([a,b],Dice(scripted=[1,20]));fx.cast(e,a,'Scar Soul',[b]);self.assertEqual(e.heal(b,10),0);e.round=2;fx.round_start(e);self.assertEqual(e.heal(b,10),10)

class GadgetPass(unittest.TestCase):
    def test_slots(self):
        a=pregen('Operative','a',(5,10,0));
        with self.assertRaises(IllegalAction):gx.equip(a,['Macro-Missile Launcher'],0)
    def test_missile_friendly_fire(self):
        a=pregen('Operative','a',(5,10,0));gx.equip(a,['Macro-Missile Launcher'],10);b=actor('b',(30,10,0),'enemy');c=actor('c',(30,15,0));e=start([a,b,c],Dice(scripted=[3]*4+[1,1]));gx.cast(e,a,'Macro-Missile Launcher',b.pos);self.assertEqual((b.hp,c.hp),(88,88));self.assertEqual(a.resources['gadget:Macro-Missile Launcher'],0)
    def test_smoke_sensor(self):
        a=pregen('Operative','a',(5,10,0));gx.equip(a,['Smoke Projector'],10);b=actor('b',(30,10,0),'enemy');e=start([a,b]);gx.cast(e,a,'Smoke Projector',(15,10,0),undefined_range=30);self.assertFalse(e.visible(a,b.pos));e.effect(a,'Enhanced Sensor Suite');self.assertTrue(e.visible(a,b.pos))
    def test_fire_once_per_entry(self):
        a=pregen('Operative','a',(5,10,0));gx.equip(a,['Flamethrower'],10);b=actor('b',(30,10,0),'enemy');e=start([a,b],Dice(scripted=[3]*6));gx.cast(e,a,'Flamethrower',(20,10,0));gx.fire_contact(e,b,(25,10,0),(30,10,0));gx.fire_contact(e,b,(20,10,0),(25,10,0));self.assertEqual(b.hp,91);gx.fire_contact(e,b,(20,10,0));self.assertEqual(b.hp,82)

class TalentAndGearPass(unittest.TestCase):
    def test_selected_sentinel(self):
        a=pregen('Sentinel','a',(5,10,0));b=actor('b',team='enemy');e=start([a,b]);te.after_hit(e,a,b,a.melee,False);self.assertFalse(b.has('No Reactions'));a.build_talents=('sentinel-t1-b',);te.after_hit(e,a,b,a.melee,False);self.assertTrue(b.has('No Reactions'))
    def test_centered_selected(self):
        a=pregen('Sage','a',(5,10,0));a.resources.update(FP=0,Balance=50);a.build_talents=();e=start([a]);self.assertEqual(a.resources['FP'],1);e.end(a);a.build_talents=('sage-t1-a',);e.begin(a);self.assertEqual(a.resources['FP'],3)
    def test_grenadier_range_radius(self):
        a=actor('a',(5,10,0));a.style='Grenadier';a.resources['grenade:Thermal Detonator']=1;b=actor('b',(40,10,0),'enemy');e=start([a,b],Dice(scripted=[3,3]));cg.throw(e,a,'Thermal Detonator',(30,10,0),base_range=15,radius_delta=5);self.assertEqual(b.hp,92);self.assertEqual(a.resources['grenade:Thermal Detonator'],0)
    def test_brawler_shove(self):
        a=actor('a',(5,10,0));a.style='Brawler';a.skills=('Athletics',);b=actor('b',(10,10,0),'enemy');e=start([a,b],Dice(scripted=[9,10]));self.assertTrue(cg.shove(e,a,b));self.assertEqual(b.pos,(15,10,0))
    def test_profile_gadget_slots(self):
        for sub in ('Operative','Sniper','Powertech','Mercenary'):
            for lv in MILESTONES:
                for approach in ('generalist','combat','utility'):
                    a,m=profile(sub,'a',(5,10,0),lv,approach);self.assertLessEqual(sum(gx.DATA[n]['slots'] for n in a.gadgets)+int(sub=='Sniper' and lv>=3),m['gadget_capacity']);self.assertEqual(len(a.gadgets),len(set(a.gadgets)))
    def test_profile_skills(self):
        a,m=profile('Sentinel','a',(5,10,0),5);self.assertIn('Athletics',a.skills)
