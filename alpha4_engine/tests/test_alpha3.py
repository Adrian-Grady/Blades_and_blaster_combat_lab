import unittest
from bblab.model import Actor,Weapon,Damage,Dice,IllegalAction
from bblab.engine import Engine
from bblab.board import Board,Terrain
from bblab.catalogue import enemy,pregen,PREGENS
from bblab import vehicles as v, enemy_actions as ea, class_actions as ca
from bblab.gear import catalogue_weapon,configure_weapon,configure_armor,anchor,brawler_weapon,phase
from bblab.builds import profile,MILESTONES
from bblab.scenarios import scenario

def target(uid='t',pos=(20,10,0),team='pc',hp=100):
    return Actor(uid,uid,team,pos,hp,14,30,{},())

class Vehicles(unittest.TestCase):
    def test_walker_pilot_separate(self):
        a=enemy('AT-RT','v',(10,10,0));b=target();e=Engine(Board(40,40),[a,b],Dice(scripted=[10,10]))
        p=e.actors[a.pilot_id];self.assertEqual((p.hp,p.ac,p.mount_cover),(24,15,4));self.assertNotIn(p.id,e.initiative());self.assertTrue(v.operational(e,a))
        e.hurt(p,24,b);self.assertFalse(v.operational(e,a));e.round=1;self.assertFalse(e.begin(a))
    def test_walker_pilot_survives_wreck(self):
        a=enemy('AT-RT','v',(10,10,0));b=target();e=Engine(Board(40,40),[a,b]);p=e.actors[a.pilot_id];e.hurt(a,40,b)
        self.assertEqual(p.hp,19);self.assertIsNone(p.mounted_on);self.assertIn(p.id,e.order)
    def mounted(self):
        a=target('a',(5,10,0));b=target('b',(10,5,0));c=target('c',(15,10,0));s,cost=v.speeder('v','Landspeeder',(10,10,0));e=Engine(Board(40,40),[a,b,c,s]);v.mount(e,a,s,pilot=True,setup=True);v.mount(e,b,s,setup=True);v.mount(e,c,s,setup=True);return e,a,b,c,s
    def test_speeder_overflow_all(self):
        e,a,b,c,s=self.mounted();s.hp=5;e.hurt(s,10);self.assertEqual([a.hp,b.hp,c.hp],[95]*3);self.assertEqual(len({a.pos,b.pos,c.pos}),3)
    def test_exact_destruction_no_overflow(self):
        e,a,b,c,s=self.mounted();e.hurt(s,s.hp);self.assertEqual([a.hp,b.hp,c.hp],[100]*3)
    def test_drive_shared_position(self):
        e,a,b,c,s=self.mounted();e.round=1;e.begin(a);v.drive(e,a,s,[(15,10,0),(20,10,0)]);self.assertEqual(a.action_left,0);self.assertEqual([a.pos,b.pos,c.pos,s.pos],[(20,10,0)]*4)
    def test_speeder_modules(self):
        s,c=v.speeder('s','Cargo Speeder',(0,0,0),modules=('enhanced-engine','enhanced-engine','reinforced-chassis','armor-plating','passenger-compartment'))
        self.assertEqual((s.hp,s.ac,s.speed,s.vehicle_capacity,c),(60,13,120,4,41000))
        with self.assertRaises(IllegalAction):v.speeder('s','Swoop Bike',(0,0,0),modules=('enhanced-engine','enhanced-engine'))

class EnemyAbilities(unittest.TestCase):
    def test_tactical_override(self):
        a=enemy('ST-X Super Tactical Droid','s',(5,5,0));b=enemy('B1 Battle Droid','b',(10,5,0));t=target();e=Engine(Board(40,40),[a,b,t]);e.round=1;e.begin(b)
        self.assertEqual(ea.override(e,b,t,10,14,6),14);self.assertFalse(a.reaction);self.assertEqual(ea.override(e,b,t,10,14,6),10)
    def test_artillery_delayed(self):
        a=enemy('ST-X Super Tactical Droid','s',(0,0,0));t=target(pos=(30,30,0));e=Engine(Board(150,100),[a,t],Dice(scripted=[1]*60));e.round=1;e.begin(a)
        ea.artillery(e,a,[(30,30,0),(60,30,0),(90,30,0),(30,60,0),(60,60,0),(90,60,0)]);self.assertEqual(t.hp,100);self.assertEqual(a.action_left,0);e.end(a);e.round=2;e.begin(a);self.assertEqual(t.hp,90);self.assertFalse(e.scheduled_artillery)
    def test_shield_generator_removal(self):
        a=enemy('Clone Shieldbearer','s',(5,5,0));b=enemy('Clone Trooper','b',(10,5,0));e=Engine(Board(40,40),[a,b]);e.round=1;e.begin(a);ea.shield_generator(e,a);self.assertEqual(b.shields,15);e.hurt(b,7);self.assertEqual(b.shields,8);e.hurt(a,a.hp);self.assertEqual(b.shields,0)
    def test_riot_shield_threshold(self):
        a=enemy('Clone Shieldbearer','s',(5,5,0));e=Engine(Board(40,40),[a]);ac,speed=a.ac,a.speed;e.hurt(a,19);self.assertEqual(a.ac,ac);e.hurt(a,1);self.assertEqual((a.ac,a.speed),(ac-4,speed+10))
    def test_cull_healing(self):
        a=enemy('Sith Assassin','s',(5,5,0));b=target();e=Engine(Board(40,40),[a,b]);a.hp-=20;ea.cull(e,a,b,18,'Bloodthirst');self.assertEqual(a.hp,a.max_hp-11)
    def test_mark_for_death_spends_bonus(self):
        a=enemy('Sith Assassin','s',(5,5,0));b=target();e=Engine(Board(40,40),[a,b]);e.round=1;e.begin(a);ea.mark_for_death(e,a,b);self.assertEqual((a.uses['death_mark'],a.bonus_left),(b.id,0))
    def test_purge_after_force(self):
        a=pregen('Guardian','a',(5,5,0));b=enemy('Purge Trooper','b',(10,5,0));e=Engine(Board(40,40),[a,b],Dice(11));e.round=1;e.begin(a);a.hp-=10;ca.force(e,a,a,'Force Healing');self.assertFalse(b.reaction);self.assertEqual(e.metrics['attack'],1)

class ClassAndGear(unittest.TestCase):
    def test_synergy_spends_fp_not_second_action(self):
        a=pregen('Sage','a',(5,5,0));b=target(pos=(10,5,0),team='enemy');e=Engine(Board(40,40),[a,b],Dice(21));e.round=1;e.begin(a);e.attack(a,b,a.melee,mode='action');a.hp-=10;fp=a.resources['FP'];ca.force(e,a,a,'Force Healing',synergy=True);self.assertEqual((a.action_left,a.resources['FP'],a.uses['synergy_credit']),(0,fp-1,0));self.assertGreater(a.hp,a.max_hp-10)
        with self.assertRaises(IllegalAction):ca.force(e,a,a,'Force Healing',synergy=True)
    def test_sage_synergy_low_balance(self):
        a=pregen('Sage','a',(5,5,0));e=Engine(Board(40,40),[a]);e.round=1;e.begin(a);a.resources['Balance']=30;a.uses['synergy_credit']=1
        with self.assertRaises(IllegalAction):ca.force(e,a,a,'Force Healing',synergy=True)
    def test_ion_shields_only_bonus(self):
        a=target('a',(5,5,0));w=Weapon('Blaster Rifle',5,Damage(1,8,3),150,600);w,_=configure_weapon(w,['ion-converter'],'blaster',4);a.weapons=(w,);b=target(pos=(15,5,0),team='enemy');b.shields=5;e=Engine(Board(40,40),[a,b],Dice(scripted=[15,2,6]));e.round=1;e.begin(a);e.attack(a,b,w,mode='action');self.assertEqual((b.hp,b.shields),(100,0))
    def test_stun_prerequisite_order(self):
        w=Weapon('Blaster',5,Damage(1,8),150,600);q,_=configure_weapon(w,['containment-emitter','stun-converter'],'blaster',4);self.assertIn('Stun Rounds',q.tags)
        with self.assertRaises(IllegalAction):configure_weapon(w,['containment-emitter'],'blaster',4)
    def test_anchoring(self):
        a=target('a',(5,5,0));b=target(pos=(0,5,0),team='enemy');e=Engine(Board(40,40),[a,b]);configure_armor(a,['anchoring-system'],6);e.round=1;e.begin(a);anchor(e,a);e.push(a,b.pos,15);self.assertEqual(a.pos,(5,5,0));self.assertEqual(a.move_left,0)
    def test_brawler_gauntlets(self):
        a=target();a.style='Brawler';configure_armor(a,['reinforced-gauntlets'],6);w=brawler_weapon(a);self.assertEqual((w.damage.sides,w.terrain_multiplier),(6,2))
    def test_source_spread_shot(self):
        a=target('a',(0,0,0));a.scores['str']=16;w=catalogue_weapon(a,'Sonic Cannon');a.weapons=(w,);b=target(pos=(10,0,0),team='enemy');t=Terrain('barrier',frozenset({(15,0)}),10,2);e=Engine(Board(40,40,[t]),[a,b],Dice(scripted=[10,1]));e.round=1;e.begin(a);e.spread_shot(a,w,b.pos,'action');self.assertLess(b.hp,100);self.assertGreater(t.state,0)
    def test_all_profile_variants(self):
        count=0
        for s in PREGENS:
            for level in MILESTONES:
                for approach in ('generalist','combat','utility'):
                    a,m=profile(s,'p',(5,5,0),level,approach);count+=1;self.assertEqual(a.pb,2+(level-1)//4);self.assertEqual(len(m['asi']),sum(level>=x for x in (4,8,12,16)));self.assertTrue(all(x<=20 for x in a.scores.values()));self.assertEqual(bool(a.subclass),level>=3)
                    if level==5:self.assertEqual((a.hp,a.ac),(PREGENS[s]['hp'],PREGENS[s]['ac']))
        self.assertEqual(count,336)
    def test_source_scenario_alternate(self):
        r,e=scenario('alternate','rebels','cover',level=3,profile_kind='source',seed=37);self.assertEqual(r['profile'],'source_stat_partial');self.assertGreater(r['rounds'],0)
