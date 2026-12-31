import unittest
from dataclasses import replace
from bblab.model import Actor,Damage,Weapon,Dice,IllegalAction
from bblab.engine import Engine
from bblab.board import Board,Terrain
from bblab.catalogue import pregen,enemy,PREGENS
from bblab import progression as pr,class_actions as ca,enemy_actions as ea
from bblab.gear import configure_weapon,configure_armor
from bblab.companions import add,command
from bblab.operations import rest
from bblab.policy import Policy

class Alpha2(unittest.TestCase):
    def setup_pair(self,sub,rolls=(),dist=5):
        a=pregen(sub,'a',(0,0,0));b=Actor('b','Target','enemy',(dist,0,0),100,12,30,{},())
        e=Engine(Board(100,60),[a,b],Dice(scripted=rolls));e.round=1;e.begin(a);return e,a,b
    def test_resource_initialization(self):
        for sub,key,n in [('Guardian','FP',5),('Sage','FP',10),('Shadow','Impulse',5),('Commando','EC',10),('Gunslinger','Energy',100),('Operative','arc',2),('Mercenary','Heat',0),('Marauder','Hatred',2),('Sorcerer','FP',10)]:
            with self.subTest(sub=sub):self.assertEqual(pregen(sub,'a',(0,0,0)).resources[key],n)
    def test_focus_exchange(self):
        e,a,b=self.setup_pair('Guardian');a.resources.update(Focus=80,FP=1);pr.convert_focus(e,a);self.assertEqual((a.resources['Focus'],a.resources['FP']),(60,2))
    def test_shadow_conservation(self):
        e,a,b=self.setup_pair('Shadow');pr.shadow_shift(e,a,'Explosive Movement');self.assertEqual((a.resources['Focus'],a.resources['Impulse'],a.bonus_left),(6,4,0))
    def test_shadow_no_knight_focus(self):
        e,a,b=self.setup_pair('Shadow',[12,5]);e.attack(a,b,a.weapons[0],mode='action');self.assertEqual(a.resources['Focus'],5)
    def test_sage_center(self):
        e,a,b=self.setup_pair('Sage');a.resources['FP']=5;e.end(a);e.begin(a);self.assertEqual(a.resources['FP'],6)
    def test_sage_force_cost(self):
        e,a,b=self.setup_pair('Sage',[1,4,4,4,4]);a.resources['Balance']=25;ca.force(e,a,b,'Force Shove');self.assertEqual((a.resources['FP'],a.resources['Balance']),(6,5))
    def test_sage_no_fp_below15(self):
        e,a,b=self.setup_pair('Sage');a.resources['Balance']=10
        with self.assertRaises(IllegalAction):ca.force(e,a,b,'Force Shove')
        self.assertEqual((a.resources['FP'],a.action_left),(10,1))
    def test_marauder_channel(self):
        e,a,b=self.setup_pair('Marauder');pr.channel(e,a);self.assertEqual((a.resources['Rage'],a.resources['Hatred'],a.attacks,a.bonus_left),(40,1,2,0));e.end(a);self.assertFalse(a.has('Channel Hatred'))
    def test_juggernaut_resistance(self):
        e,a,b=self.setup_pair('Juggernaut');pr.channel(e,a);self.assertEqual(e.hurt(a,11,b),5)
    def test_vanguard_cap_and_action(self):
        e,a,b=self.setup_pair('Vanguard');a.shields=45;pr.shield_charge(e,a);self.assertEqual((a.shields,a.resources['EC'],a.action_left),(50,8,0))
    def test_reactive_armor_friendly_fire(self):
        e,a,b=self.setup_pair('Vanguard',[3,4]);a.shields=5;e.hurt(a,5,b);self.assertEqual(b.hp,93)
    def test_ordinary_hits_regen_energy(self):
        e,a,b=self.setup_pair('Gunslinger',[12,3]);a.resources['Energy']=50;e.attack(a,b,a.weapons[0],mode='action');self.assertEqual(a.resources['Energy'],60)
    def test_offhand_damage(self):
        e,a,b=self.setup_pair('Gunslinger',[12,4]);r=ca.offhand(e,a,b);self.assertEqual((r.damage,a.bonus_left),(4,0))
    def test_present_plant_and_detonate(self):
        e,a,b=self.setup_pair('Scoundrel',[12,3,5,5,1]);w=a.melee;e.open_attack(a,w);ca.plant(e,a,b);self.assertEqual(a.attacks_left,1);e.attack(a,b,w);self.assertEqual(b.hp,83);self.assertIsNone(b.present)
    def test_arc_then_cloak_sequence(self):
        e,a,b=self.setup_pair('Operative',[1]);ca.gadget(e,a,'Arc Projector',b)
        # Action gadget after a BA requires a second BA, not a free Action.
        with self.assertRaises(IllegalAction):ca.gadget(e,a,'Personal Cloak')
        self.assertEqual(a.resources['cloak'],2)
    def test_cloak_then_arc_sequence(self):
        e,a,b=self.setup_pair('Operative',[1]);ca.gadget(e,a,'Personal Cloak');ca.gadget(e,a,'Arc Projector',b);self.assertEqual((a.bonus_left,a.resources['arc'],a.resources['cloak']),(1,1,1));self.assertTrue(b.has('Stunned'))
    def test_visor(self):
        e,a,b=self.setup_pair('Sniper',[4,3]);ca.gadget(e,a,'Targeting Visor',b);r=e.attack(a,b,a.weapons[0],mode='action');self.assertEqual(r.total,13)
    def test_force_lightning_cost(self):
        e,a,b=self.setup_pair('Sorcerer',[12,4,4,4,1]);ca.force(e,a,b,'Force Lightning');self.assertEqual((b.hp,a.resources['FP'],a.action_left),(86,8,0))
    def test_force_healing(self):
        e,a,b=self.setup_pair('Guardian',[3,4]);a.hp-=10;ca.force(e,a,a,'Force Healing',points=2);self.assertEqual(a.hp,a.max_hp-3)
    def test_weapon_mod_slots(self):
        w=Weapon('Blaster Rifle',5,Damage(1,8),150,600)
        q,c=configure_weapon(w,['extended-barrel','demolition-bolts'],'blaster',4);self.assertEqual((q.normal,q.long,q.terrain_multiplier,c),(225,900,2,9000))
        with self.assertRaises(IllegalAction):configure_weapon(w,['extended-barrel','demolition-bolts'],'blaster',2)
    def test_unsupported_mod_fails(self):
        w=Weapon('Rifle',5,Damage(1,8),150,600)
        with self.assertRaises(IllegalAction):configure_weapon(w,['suppressor'],'blaster',4)
    def test_kinetic_actuators(self):
        e,a,b=self.setup_pair('Vanguard');configure_armor(a,['kinetic-actuators'],6);a.move_left=0;e.effect(a,'Prone',b);e.stand(a);self.assertFalse(a.has('Prone'))
    def test_inhibiting_heal(self):
        e,a,b=self.setup_pair('Guardian');b.hp=50;e.effect(b,'Inhibited',a);self.assertEqual(e.heal(b,10,a),5)
    def test_supplies_rest(self):
        a=pregen('Operative','a',(0,0,0));a.resources.update(arc=0,bacta_patch=0);a.hp=5;a.exhaustion=3;rest(a,'long',Dice(1));self.assertEqual((a.resources['arc'],a.resources['bacta_patch'],a.hp,a.exhaustion,a.supplies),(2,0,a.max_hp,1,4))
    def test_short_rest_ec(self):
        a=pregen('Commando','a',(0,0,0));a.hp=5;a.resources.update(EC=0,surge=0);rest(a,'short',Dice(scripted=[5]));self.assertEqual((a.resources['EC'],a.resources['surge'],a.hp,a.hit_dice),(10,1,a.max_hp//2,5))
    def test_companion_no_initiative_slot(self):
        a=pregen('Alchemist','a',(5,5,0));actors=[a];add(actors,Board(40,40));e=Engine(Board(40,40),actors,Dice(scripted=[10]));self.assertEqual(e.initiative(),['a']);self.assertEqual(actors[1].owner,a.id)
    def test_commander_volley_spends_reactions(self):
        a=enemy('Rebel Cell Commander','a',(0,0,0));x=enemy('Rebel Ambusher','x',(5,0,0));b=Actor('b','Target','pc',(15,0,0),40,10,30,{},());e=Engine(Board(40,40),[a,x,b],Dice(scripted=[12,4,3,5]));e.round=1;e.begin(a);ea.coordinated(e,a,[(x,x.weapons[0],b)]);self.assertFalse(x.reaction);self.assertEqual(a.action_left,0)
    def test_stx_reinforce(self):
        a=enemy('ST-X Super Tactical Droid','a',(10,10,0));e=Engine(Board(40,40),[a]);e.round=1;e.begin(a);ea.reinforce(e,a);self.assertEqual(len(e.actors),5);self.assertEqual(a.uses['reinforce_turn'],5)
    def test_leader_death_stuns(self):
        a=enemy('T-1 Tactical Droid','a',(0,0,0));x=enemy('B1 Battle Droid','x',(5,0,0));e=Engine(Board(40,40),[a,x]);e.hurt(a,a.hp);self.assertTrue(x.has('Stunned'))
    def test_detonation_fourfold(self):
        a=enemy('Rebel Demolitionist','a',(0,0,0));t=Terrain('wall',frozenset({(5,0)}),20,4);e=Engine(Board(40,40,[t]),[a],Dice(scripted=[5,5,5,5,20]));ea.deploy(e,a,(5,0,0),True);e.round=1;e.begin(a);ea.detonate(e,a,(5,0,0));self.assertEqual(t.state,2)
