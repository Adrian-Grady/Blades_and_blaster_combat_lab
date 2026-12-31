import unittest
from dataclasses import replace
from bblab.model import Actor,Weapon,Damage,Dice,IllegalAction
from bblab.engine import Engine
from bblab.board import Board,Terrain
from bblab.abilities import Ability,steady_aim,action_surge
from bblab.catalogue import pregen,enemy,PREGENS,ENEMIES,CHARGES
from bblab.scenarios import scenario,legacy_roster,PARTIES,maps,level_proxy

RIFLE=Weapon('Rifle',5,Damage(1,8,3),150,600)
SWORD=Weapon('Sword',5,Damage(1,8,3),5,ranged=False,electronic=False)
SCORES=dict(str=14,dex=14,con=14,int=10,wis=10,cha=10)
def actor(id,team,pos,w=RIFLE,**kwargs):
    return Actor(id,id,team,pos,kwargs.pop('max_hp',40),kwargs.pop('ac',15),kwargs.pop('speed',30),SCORES.copy(),(w,),**kwargs)

def world(a,b,rolls=(),board=None,extra=()):
    e=Engine(board or Board(100,60),[a,b,*extra],Dice(scripted=rolls));e.round=1;return e

class TerrainTests(unittest.TestCase):
    def test_thresholds_all(self):
        for threshold in (5,10,20,30,50):
            with self.subTest(threshold=threshold):
                t=Terrain('wall',frozenset({(5,5)}),threshold)
                for _ in range(3):self.assertEqual(t.damage(threshold-1),0)
                self.assertEqual(t.damage(threshold),1);self.assertEqual(t.damage(threshold),1);self.assertEqual(t.state,2)
    def test_explosive_exactly_once(self):
        t=Terrain('wall',frozenset(),20);self.assertEqual(t.damage(10,explosive=True),1)
        t.state=0;self.assertEqual(t.damage(20,explosive=True,already_doubled=True),1)
    def test_two_stages(self):
        t=Terrain('wall',frozenset(),10);self.assertEqual(t.damage(10,explosive=True),2)
    def test_indestructible(self):
        t=Terrain('wall',frozenset(),None);self.assertEqual(t.damage(1000,explosive=True),0)
    def test_siege_gunner_after_multiplier(self):
        a=actor('a','pc',(0,0,0),style='Siege Gunner');b=actor('b','enemy',(20,0,0));e=world(a,b)
        w=replace(RIFLE,terrain_multiplier=2);t=Terrain('wall',frozenset(),30)
        self.assertEqual(e.damage_terrain(a,t,12,w),0);self.assertEqual(e.damage_terrain(a,t,13,w),1)
    def test_destroyed_wall_changes_los(self):
        t=Terrain('wall',frozenset({(5,0)}),10,4,True,True);board=Board(30,30,[t]);a=(0,0,0);b=(10,0,0)
        self.assertFalse(board.visible(a,b));self.assertFalse(board.passable((5,0,0)));t.damage(20)
        self.assertTrue(board.visible(a,b));self.assertTrue(board.passable((5,0,0)))
    def test_cover_not_full_los(self):
        t=Terrain('crate',frozenset({(5,0)}),10,4);board=Board(30,30,[t]);self.assertTrue(board.visible((0,0,0),(10,0,0)));self.assertEqual(board.cover((0,0,0),(10,0,0)),4)
        t.damage(10);self.assertEqual(board.cover((0,0,0),(10,0,0)),2)
    def test_rough_cost(self):
        board=Board(30,30,rough={(5,0)});self.assertNotIn((5,0,0),board.reachable((0,0,0),5));self.assertIn((5,0,0),board.reachable((0,0,0),10))
    def test_high_recoil_miss_only_terrain(self):
        w=replace(RIFLE,tags=frozenset({'High Recoil'}),damage=Damage(1,8,3),blast=5)
        a=actor('a','pc',(0,0,0),w);b=actor('b','enemy',(10,0,0));c=actor('c','enemy',(10,5,0));t=Terrain('cover',frozenset({(5,0)}),10,4)
        e=world(a,b,[1,8],Board(40,40,[t]),[c]);e.begin(a);r=e.attack(a,b,w,mode='action');self.assertFalse(r.hit);self.assertEqual((b.hp,c.hp,t.state),(40,40,1))

class TurnTests(unittest.TestCase):
    def test_extra_attack_substitution(self):
        a=actor('a','pc',(0,0,0),attacks=2,resources={'FP':1});b=actor('b','enemy',(10,0,0));e=world(a,b,[4,20,4,5]);e.begin(a);e.open_attack(a,RIFLE)
        Ability('test','attack',20,1,'FP',Damage(1,4),save=None).cast(e,a,b);self.assertEqual(a.attacks_left,1);self.assertEqual(a.resources['FP'],0);self.assertTrue(e.attack(a,b,RIFLE).hit)
        self.assertEqual(a.action_left,0)
    def test_reaction_outside_turn_and_refresh(self):
        a=actor('a','pc',(0,0,0));b=actor('b','enemy',(10,0,0));e=world(a,b);e.begin(a)
        self.assertFalse(e.can_react(a));e.react(b);self.assertFalse(e.can_react(b));e.end(a);e.begin(b);self.assertTrue(b.reaction);self.assertFalse(e.can_react(b));e.end(b);self.assertTrue(e.can_react(b))
    def test_surprise(self):
        a=actor('a','pc',(0,0,0),surprised=True);b=actor('b','enemy',(10,0,0));e=world(a,b);self.assertFalse(e.can_react(a));self.assertFalse(e.begin(a));self.assertEqual(a.action_left,0);e.end(a);e.round=2;self.assertTrue(e.begin(a))
    def test_fast_two_initiative_slots(self):
        a=actor('a','pc',(0,0,0));b=actor('b','enemy',(10,0,0),traits=frozenset({'Fast','Guerrilla Warfare'}));e=world(a,b,[10,5,15]);self.assertEqual(e.initiative(),['b','a','b'])
    def test_initiative_ties(self):
        a=actor('a','pc',(0,0,0));b=actor('b','enemy',(10,0,0));b.scores['dex']=16;e=world(a,b,[12,11]);self.assertEqual(e.initiative(),['b','a'])
    def test_loading(self):
        w=replace(RIFLE,tags=frozenset({'Loading'}),uses=2);a=actor('a','pc',(0,0,0),w,attacks=2);b=actor('b','enemy',(10,0,0));e=world(a,b,[10,3,10,3]);e.begin(a);e.open_attack(a,w);e.attack(a,b,w)
        with self.assertRaises(IllegalAction):e.attack(a,b,w)
        self.assertEqual(a.attacks_left,1);e.reload(a,w);e.attack(a,b,w);self.assertEqual(a.uses[w.name],0)
    def test_reaction_on_exit(self):
        a=actor('a','pc',(5,0,0));b=actor('b','enemy',(0,0,0),SWORD);e=world(a,b,[20,3,4]);e.begin(a);e.move(a,[(10,0,0)]);self.assertFalse(b.reaction);self.assertEqual(a.hp,30)
    def test_forced_move_no_oa(self):
        a=actor('a','pc',(5,0,0));b=actor('b','enemy',(0,0,0),SWORD);e=world(a,b);e.move(a,[(10,0,0)],forced=True);self.assertTrue(b.reaction);self.assertEqual(a.hp,40)
    def test_interceptor(self):
        a=actor('a','pc',(10,0,0));b=actor('b','enemy',(0,0,0),SWORD,style='Interceptor');e=world(a,b,[20,3,4]);e.begin(a);e.move(a,[(5,0,0)]);self.assertEqual(a.hp,30);self.assertFalse(b.reaction)
    def test_disengage(self):
        a=actor('a','pc',(5,0,0));b=actor('b','enemy',(0,0,0),SWORD);e=world(a,b);e.begin(a);e.disengage(a);e.move(a,[(10,0,0)]);self.assertTrue(b.reaction)
    def test_prone_stand(self):
        a=actor('a','pc',(0,0,0));b=actor('b','enemy',(10,0,0));e=world(a,b);e.effect(a,'Prone',b);e.begin(a);e.stand(a);self.assertEqual(a.move_left,20);self.assertFalse(a.has('Prone'))
    def test_slows_not_movement(self):
        a=actor('a','pc',(0,0,0));b=actor('b','enemy',(10,0,0));e=world(a,b);e.effect(a,'Slowed',b);e.begin(a);self.assertEqual(a.move_left,30);self.assertEqual(a.effective_ac,13);self.assertEqual(a.bonus_left,0)
    def test_action_surge(self):
        a=actor('a','pc',(0,0,0),resources={'surge':1});b=actor('b','enemy',(10,0,0));e=world(a,b);e.begin(a);action_surge(e,a);self.assertEqual(a.action_left,2)
        with self.assertRaises(IllegalAction):action_surge(e,a)

class AttackTests(unittest.TestCase):
    def test_nat_one_twenty_and_crit(self):
        a=actor('a','pc',(0,0,0));b=actor('b','enemy',(10,0,0),ac=100);e=world(a,b,[1,20,3,5]);e.begin(a);self.assertFalse(e.attack(a,b,RIFLE,mode='action').hit);e.end(a);e.begin(a);r=e.attack(a,b,RIFLE,mode='action');self.assertTrue(r.critical);self.assertEqual(r.damage,11)
    def test_critical_does_not_double_flat(self):
        self.assertEqual(Damage(2,6,4).roll(Dice(scripted=[3,3,3,3]),True),16)
    def test_cover_changes_hit(self):
        a=actor('a','pc',(0,0,0));b=actor('b','enemy',(10,0,0));t=Terrain('c',frozenset({(5,0)}),10,4);e=world(a,b,[12],Board(40,40,[t]));e.begin(a);r=e.attack(a,b,RIFLE,mode='action');self.assertEqual(r.cover,4);self.assertFalse(r.hit)
    def test_stunned_ordinary_auto_hit(self):
        a=actor('a','pc',(0,0,0));b=actor('b','enemy',(10,0,0));e=world(a,b,[2,3]);e.effect(b,'Stunned',a,2);e.begin(a);self.assertTrue(e.attack(a,b,RIFLE,mode='action').hit)
    def test_stunned_boss_advantage_not_auto(self):
        a=actor('a','pc',(0,0,0));b=actor('b','enemy',(10,0,0),traits=frozenset({'Boss'}));e=world(a,b,[2,4]);e.effect(b,'Stunned',a,2);e.begin(a);self.assertFalse(e.attack(a,b,RIFLE,mode='action').hit)
    def test_elevation(self):
        w=replace(RIFLE,normal=10,long=10);a=actor('a','pc',(0,0,5),w);b=actor('b','enemy',(15,0,0));e=world(a,b,[9,3],Board(40,40,elevations={(0,0):5}));e.begin(a);r=e.attack(a,b,w,mode='action');self.assertEqual(r.total,15);self.assertTrue(r.hit)
    def test_rifleman_physical_cover(self):
        a=actor('a','pc',(0,0,0),style='Rifleman');b=actor('b','enemy',(10,0,0));t=Terrain('c',frozenset({(5,0)}),10,2);e=world(a,b,[10,3],Board(40,40,[t]));e.begin(a);r=e.attack(a,b,RIFLE,mode='action');self.assertEqual(r.total,17);self.assertTrue(r.hit)
    def test_flanker_size_and_cover(self):
        for size,cover,expected in [('Medium',0,True),('Small',0,False),('Large',0,False),('Medium',2,False)]:
            with self.subTest(size=size,cover=cover):
                a=actor('a','pc',(0,0,0),style='Flanker');b=actor('b','enemy',(10,0,0),size=size);t=Terrain('c',frozenset({(5,0)}),10,cover);e=world(a,b,[19,3,4] if expected else [19,3],Board(40,40,[t]));e.begin(a);self.assertEqual(e.attack(a,b,RIFLE,mode='action').critical,expected)
    def test_double_strike_two_targets(self):
        w=replace(SWORD,tags=frozenset({'Double Strike'}));a=actor('a','pc',(5,5,0),w);b=actor('b','enemy',(10,5,0));c=actor('c','enemy',(5,10,0));e=world(a,b,[20,3,3,20,3,3],extra=[c]);e.begin(a);e.open_attack(a,w);e.attack(a,b,w,secondary=c);self.assertEqual(a.attacks_left,0);self.assertEqual((b.hp,c.hp),(31,31))
    def test_bodyguard(self):
        a=actor('a','enemy',(0,0,0));b=actor('b','pc',(10,0,0));c=actor('c','pc',(10,5,0),style='Bodyguard',pb=3);e=world(a,b,[20,5,5,4],extra=[c]);e.begin(a);e.attack(a,b,RIFLE,mode='action');self.assertEqual(b.hp,34);self.assertEqual(e.metrics['prevented_damage'],7)
    def test_blast_friendly_fire(self):
        w=replace(RIFLE,blast=5);a=actor('a','pc',(0,0,0),w);b=actor('b','enemy',(10,0,0));c=actor('c','pc',(10,5,0));e=world(a,b,[20,5,6],extra=[c]);e.begin(a);e.attack(a,b,w,mode='action');self.assertEqual(c.hp,33);self.assertEqual(e.metrics['attack'],1)
    def test_jammed_blaster(self):
        a=actor('a','pc',(0,0,0));b=actor('b','enemy',(10,0,0));e=world(a,b);e.effect(a,'Jammed',b);e.begin(a)
        with self.assertRaises(IllegalAction):e.attack(a,b,RIFLE,mode='action')
        self.assertEqual(a.action_left,1)
    def test_vibroweapon_jammed_half(self):
        w=replace(SWORD,name='Vibroknife',electronic=True);a=actor('a','pc',(0,0,0),w);b=actor('b','enemy',(5,0,0));e=world(a,b,[20,3,4]);e.effect(a,'Jammed',b);e.begin(a);self.assertEqual(e.attack(a,b,w,mode='action').damage,5)
    def test_anti_vehicle_double(self):
        w=replace(RIFLE,vehicle_multiplier=2);a=actor('a','pc',(0,0,0),w);b=actor('b','enemy',(10,0,0),traits=frozenset({'Vehicle'}));e=world(a,b,[20,3,4]);e.begin(a);self.assertEqual(e.attack(a,b,w,mode='action').damage,20)
    def test_imperial_bonus(self):
        a=actor('a','enemy',(0,0,0),traits=frozenset({'Imperial'}));b=actor('b','pc',(20,0,0));c=actor('c','enemy',(0,5,0),traits=frozenset({'Vehicle'}));e=world(a,b,[9,3],extra=[c]);e.begin(a);self.assertEqual(e.attack(a,b,RIFLE,mode='action').total,15)

class ExposureTests(unittest.TestCase):
    def test_observed_position_reusable_until_next_turn(self):
        a=actor('a','pc',(0,0,0));b=actor('b','enemy',(10,0,0));t=Terrain('wall',frozenset({(5,5)}),None,4,True,True, height=10);e=world(a,b,[20,3,4],Board(40,40,[t]));e.begin(b);e.move(b,[(10,5,0),(10,10,0)]);e.end(b);e.begin(a)
        self.assertFalse(e.board.visible(a.pos,b.pos));self.assertIn((10,0,0),e.positions(a,b,RIFLE));self.assertNotIn(b.pos,e.positions(a,b,RIFLE));r=e.attack(a,b,RIFLE,mode='action');self.assertEqual(r.position,(10,0,0));e.end(a);e.begin(b);self.assertEqual(e.exposure[a.id,b.id],set())
    def test_unseen_position_not_remembered(self):
        a=actor('a','pc',(0,0,0));b=actor('b','enemy',(10,10,0));t=Terrain('wall',frozenset({(5,5)}),None,4,True,True,height=10);e=world(a,b,board=Board(40,40,[t]));e.begin(b);self.assertNotIn(b.pos,e.exposure[a.id,b.id]);self.assertEqual(e.positions(a,b,RIFLE),[])
    def test_melee_cannot_use_exposure(self):
        a=actor('a','pc',(0,0,0),SWORD);b=actor('b','enemy',(5,0,0));e=world(a,b);e.begin(b);e.move(b,[(10,0,0)],forced=True);e.end(b);self.assertEqual(e.positions(a,b,SWORD),[])

class HealthTests(unittest.TestCase):
    def test_concentration_failure_consumes_charge(self):
        a=actor('a','pc',(0,0,0));b=actor('b','enemy',(10,0,0));e=world(a,b,[2]);e.begin(a);e.start_charge(a,b,RIFLE,'test');e.hurt(a,4,b);self.assertIsNone(a.charge);self.assertEqual(a.uses['test'],0)
    def test_charge_release_free(self):
        a=actor('a','pc',(0,0,0));b=actor('b','enemy',(10,0,0));e=world(a,b,[20,3,4]);e.begin(a);e.start_charge(a,b,RIFLE,'test');e.end(a);e.begin(a);self.assertEqual(a.action_left,1);self.assertEqual(b.hp,30);self.assertEqual(e.metrics['charge_released'],1)
    def test_charge_move_break(self):
        a=actor('a','pc',(0,0,0));b=actor('b','enemy',(10,0,0));e=world(a,b);e.begin(a);e.start_charge(a,b,RIFLE,'test');e.move(a,[(0,5,0)]);self.assertIsNone(a.charge)
    def test_large_damage_dc(self):
        a=actor('a','pc',(0,0,0),max_hp=60);b=actor('b','enemy',(10,0,0));e=world(a,b,[11]);e.concentration(a,'test');e.hurt(a,30,b);self.assertIsNone(a.concentrating)
    def test_boss_save_plus_four(self):
        a=actor('a','pc',(0,0,0));b=actor('b','enemy',(10,0,0),traits=frozenset({'Boss'}));e=world(a,b,[10]);self.assertTrue(e.save(b,'con',16))
    def test_nat_save_one_twenty(self):
        a=actor('a','pc',(0,0,0));b=actor('b','enemy',(10,0,0));e=world(a,b,[1,20]);self.assertFalse(e.save(b,'con',1));self.assertTrue(e.save(b,'con',100))
    def test_death_save_one_two_failures(self):
        a=actor('a','pc',(0,0,0),important=True);b=actor('b','enemy',(10,0,0));e=world(a,b,[1]);e.hurt(a,40,b);e.death_save(a);self.assertEqual(a.death_failure,2);e.hurt(a,1,b);self.assertTrue(a.dead)
    def test_death_save_twenty_revives_exhausted(self):
        a=actor('a','pc',(0,0,0),important=True);b=actor('b','enemy',(10,0,0));e=world(a,b,[20]);e.hurt(a,40,b);e.death_save(a);self.assertEqual((a.hp,a.exhaustion),(1,1))
    def test_nonlethal_recovery(self):
        a=actor('a','pc',(0,0,0),important=True);b=actor('b','enemy',(10,0,0));e=world(a,b);e.hurt(a,40,b,nonlethal=True);e.heal(a,5,b);self.assertEqual(a.exhaustion,0);self.assertFalse(a.stable)
    def test_stabilize(self):
        a=actor('a','pc',(0,0,0),important=True);b=actor('b','enemy',(10,0,0));e=world(a,b,[10,11,12]);e.hurt(a,40,b)
        for _ in range(3):e.death_save(a)
        self.assertTrue(a.stable);self.assertFalse(a.dead);self.assertEqual(a.hp,0)
    def test_heal_cannot_overflow(self):
        a=actor('a','pc',(0,0,0));b=actor('b','enemy',(10,0,0));e=world(a,b);e.hurt(a,1,b);self.assertEqual(e.heal(a,10),1);self.assertEqual(a.hp,40)
    def test_temporary_hp(self):
        a=actor('a','pc',(0,0,0),temp_hp=5,shields=4);b=actor('b','enemy',(10,0,0));e=world(a,b);e.hurt(a,12,b);self.assertEqual((a.hp,a.shields,a.temp_hp),(37,0,0))
    def test_magna_guard_once(self):
        a=actor('a','pc',(0,0,0));b=enemy('MagnaGuard','b',(10,0,0));e=world(a,b);e.hurt(b,100,a);self.assertEqual(b.hp,1);e.hurt(b,1,a);self.assertTrue(b.dead)
    def test_resistance_and_immunity(self):
        a=actor('a','pc',(0,0,0));b=actor('b','enemy',(10,0,0),resistances={'ability'},immunities={'area'});e=world(a,b);e.hurt(b,10,a,'ability');e.hurt(b,10,a,'area');self.assertEqual(b.hp,35)
    def test_vehicle_not_organic(self):
        a=actor('a','pc',(0,0,0));b=actor('b','enemy',(10,0,0),traits=frozenset({'Vehicle'}));e=world(a,b);e.hurt(b,10,a,poison=True);self.assertEqual(b.hp,40);self.assertNotIn('Droid',b.traits)
    def test_area_saves_cover_and_friendly_fire(self):
        a=actor('a','pc',(0,0,0));b=actor('b','enemy',(15,0,0));c=actor('c','pc',(10,5,0));t=Terrain('cover',frozenset({(15,0)}),10,4,False,False);e=world(a,b,[6,8,8],Board(40,40,[t]),[c]);e.begin(a);e.area(a,(10,0,0),5,Damage(1,6),13,'dex',20,explosive=True)
        self.assertEqual((b.hp,c.hp),(37,34));self.assertEqual(t.state,1)

class DataTests(unittest.TestCase):
    def test_pregen_all_sixteen(self):
        self.assertEqual(len(PREGENS),16)
        for i,name in enumerate(PREGENS):
            a=pregen(name,str(i),(0,0,0));self.assertTrue(a.weapons);self.assertEqual(len(a.saves),6)
    def test_enemy_all_41(self):
        # Live catalogue (41 original + 29 Beasts/Criminals/Security + 24 Old Republic/Sith Empire = 94).
        self.assertGreaterEqual(len(ENEMIES),94)
        for e in ENEMIES:
            a=enemy(e['id'],'a',(0,0,0),'Infiltrator' if e['name']=='Rebel SpecForce Operative' else None);self.assertEqual(a.max_hp,e['hp']);self.assertEqual(a.ac,e['ac']);self.assertGreater(e['encounterPoints'],0)
    def test_specforce_variants(self):
        for s in ('Infiltrator','Sniper','Demolitionist','Commander'):
            a=enemy('Rebel SpecForce Operative','a',(0,0,0),s);self.assertEqual(a.attacks,2 if s in ('Infiltrator','Commander') else 1)
            self.assertTrue(all(' — ' not in w.name or w.name.startswith(s+' — ') for w in a.weapons))
    def test_roster_all_levels(self):
        for level in (1,3,5,8,12,16,18):
            self.assertTrue(legacy_roster('republic',level));self.assertEqual(level_proxy('Guardian','g',(0,0,0),level).level,level)
    def test_reproducible_seed(self):
        a,_=scenario(seed=92,map_name='open');b,_=scenario(seed=92,map_name='open');self.assertEqual(a,b)
    def test_all_maps_spawn(self):
        for name in ('open','cover','urban','fortified','industrial','long','corridor'):
            b=maps(name);self.assertGreater(b.width,0)
    def test_sniper_start_timing(self):
        a=pregen('Sniper','a',(0,0,0));b=actor('b','enemy',(20,0,0));e=world(a,b,[10,3,3,3,3]);e.begin(a);steady_aim(e,a);self.assertEqual(a.move_left,0);r=e.attack(a,b,a.weapons[0],mode='action');self.assertEqual(r.damage,16)

if __name__=='__main__':unittest.main()
