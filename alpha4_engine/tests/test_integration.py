import unittest
from bblab.geometry import circle_intersects,directional_intersects
from bblab.scenarios import legacy_roster,scenario,EP,level_proxy
from bblab.model import Actor,Weapon,Damage,Dice,IllegalAction
from bblab.board import Board,Terrain
from bblab.engine import Engine
from bblab.abilities import Ability
from bblab.operations import Stage,route

class Geometry(unittest.TestCase):
    def test_circle_intersects_footprint_not_center(self):
        self.assertTrue(circle_intersects((0,0,0),(10,10,0),12,'Medium'))
        self.assertFalse(circle_intersects((0,0,0),(20,20,0),12,'Medium'))
    def test_cone_width(self):
        self.assertTrue(directional_intersects((0,0,0),(30,0,0),(25,10,0),30,'cone'))
        self.assertFalse(directional_intersects((0,0,0),(30,0,0),(5,15,0),30,'cone'))
    def test_line_width(self):
        self.assertTrue(directional_intersects((0,0,0),(30,0,0),(15,5,0),30,'line'))
        self.assertFalse(directional_intersects((0,0,0),(30,0,0),(15,10,0),30,'line'))
    def test_direct_terrain_strike(self):
        w=Weapon('Lightsaber',7,Damage(1,8,4),5,ranged=False,terrain_multiplier=2)
        a=Actor('a','a','pc',(0,0,0),30,14,30,{},(w,));t=Terrain('wall',frozenset({(5,0)}),10,4,True,True)
        e=Engine(Board(30,30,[t]),[a],Dice(scripted=[6]));e.round=1;e.begin(a);e.open_attack(a,w);self.assertEqual(e.attack_obstacle(a,t,w),2);self.assertEqual(a.attacks_left,0)
    def test_illegal_ability_does_not_spend(self):
        a=Actor('a','a','pc',(0,0,0),30,14,30,{},(),resources={'FP':2});b=Actor('b','b','enemy',(20,0,0),30,14,30,{},())
        e=Engine(Board(30,30),[a,b]);e.begin(a)
        with self.assertRaises(IllegalAction):Ability('test','action',5,2,'FP',Damage(1,6)).cast(e,a,b)
        self.assertEqual((a.resources['FP'],a.action_left),(2,1))
    def test_all_legacy_rosters(self):
        for faction in ('republic','droids','imperials','rebels'):
            for level in (1,3,5,8,12,16,18):
                with self.subTest(faction=faction,level=level):self.assertGreater(sum(EP[n] for n,_ in legacy_roster(faction,level)),0)
    def test_legacy_sniper_does_not_inherit_talent(self):
        a=level_proxy('Sniper','s',(0,0,0),8);self.assertNotIn('Sniper half cover talent',a.traits)
    def test_route_resources_persist(self):
        rows,pcs=route([Stage('clones','open'),Stage('rebels','cover',True)],seed=127,mode='basic')
        self.assertEqual(len(rows),2);self.assertLess(sum(a.hp for a in pcs),sum(a.max_hp for a in pcs));self.assertEqual(rows[0]['consumables']+rows[1]['consumables'],4-sum(a.resources['bacta_patch'] for a in pcs))
    def test_objectives_run(self):
        for objective in ('hold','extract'):
            r,e=scenario('alternate','clones','urban',False,None,125,'competent',objective);self.assertIn(r['outcome'],('success','failure','timeout'));self.assertEqual(r['objective'],objective)
