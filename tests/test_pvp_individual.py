"""개인 체력·행동 순서·대상 검증·보상 경계의 회귀 검사."""
from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import pets
import pvp
import token_game


def companion(grade=2):
    species = next(key for key,info in pets.KINDS.items() if info['grade']==grade)
    return dict(id='동료',species=species,grade=grade,options={},gear={},skills=['pounce'],passives=[])


def battle(pet_count=2, crew_count=3):
    bear = pvp.unit('b','곰',100,30,{},stats={'speed':100},pets=[companion() for _ in range(pet_count)])
    crew = [pvp.unit(f'r{i}',f'습격자{i}',100,30,{},stats={}) for i in range(crew_count)]
    live = {}
    pvp.begin(live,bear,crew,time.time())
    return live


class IndividualPvpTests(unittest.TestCase):
    def test_every_living_combatant_has_one_turn_each_round(self):
        live = battle()
        actors = []
        with patch.object(pvp.tower,'use'),patch.object(pets,'move'):
            while live['round']==0:
                actors.append(pvp.actor(live)['id'])
                pvp.play(live,'auto')
        self.assertEqual(len(actors),6)
        self.assertEqual(set(actors),{one['id'] for one in live['units']})

    def test_damage_only_changes_the_selected_target(self):
        live = battle()
        before = {one['id']:one['hp'] for one in live['units']}
        pvp.play(live,'strike','r2')
        for one in live['units']:
            if one['id']=='r2':
                self.assertLess(one['hp'],before[one['id']])
            else:
                self.assertEqual(one['hp'],before[one['id']])

    def test_bear_hits_captain_based_on_crew_power(self):
        damages=[]
        for count in (1,2,3):
            live=battle(0,count)
            with patch.object(pvp.tower.secrets,'randbelow',return_value=5):
                events=pvp.play(live,'strike','r0')
            damages.append(next(e['dmg'] for e in events if e['skill']=='strike'))
        self.assertEqual(damages, [20, 21, 20])

    def test_distinct_power_values_are_combined_once_for_every_raider(self):
        bear = pvp.unit("b", "곰", 100, 30, {})
        crew = [pvp.unit(f"r{i}", "크루", power, 30, {}) for i, power in enumerate((100, 200, 60))]
        live = {}
        pvp.begin(live, bear, crew, time.time())
        self.assertEqual([unit["power"] for unit in live["units"] if unit["side"] == 1], [109, 109, 109])
        self.assertEqual(live["fight"]["power"], 109)

    def test_live_win_reward_uses_actual_participant_count(self):
        for count, expected in ((1, (400, 300)), (2, (300, 225)), (3, (200, 150))):
            with self.subTest(count=count), tempfile.TemporaryDirectory() as directory:
                game = token_game.TokenGame(Path(directory) / 'players.json')
                live = battle(0, count)
                live.update(target='b', won=True, id='first')
                game.pay_live(1, live)
                self.assertEqual(live['rewards'], {f'r{i}': expected for i in range(count)})
                live['id'] = 'repeat'
                game.pay_live(1, live)
                self.assertEqual(live['rewards'], {f'r{i}': tuple(amount // 2 for amount in expected) for i in range(count)})

    def test_healing_is_personal_and_does_not_heal_allies(self):
        live=battle()
        bear=pvp.actor(live)
        bear['actives']=['aurora_heal']
        bear['hp']=50
        ally=next(one for one in live['units'] if one['kind']=='pet')
        ally['hp']=20
        pvp.play(live,'aurora_heal','r0')
        self.assertEqual(bear['hp'],80)
        self.assertEqual(ally['hp'],20)

    def test_pet_options_do_not_inflate_the_bears_health(self):
        live=battle()
        bear=live['units'][0]
        self.assertEqual(bear['hp'],120)
        state,_=pvp.context(live,bear,next(one for one in live['units'] if one['side']==1))
        self.assertEqual(state['mods'],{})
        self.assertEqual(state['pets'],[])

    def test_dead_bear_does_not_end_the_fight_while_a_pet_lives(self):
        live=battle()
        live['units'][0]['hp']=0
        pvp.schedule(live)
        pvp.summary(live)
        with patch.object(pvp.tower,'use'),patch.object(pets,'move'):
            pvp.play(live,'auto')
        self.assertEqual(live['phase'],'fight')
        self.assertNotEqual(pvp.actor(live)['id'],'b')

    def test_one_crew_death_does_not_end_the_fight(self):
        live=battle(0,2)
        def kill_target(state,side,*args):
            state['hp'][1-side]=0
        with patch.object(pvp.tower,'use',side_effect=kill_target):
            pvp.play(live,'strike','r0')
        self.assertEqual(live['phase'],'fight')
        self.assertEqual(next(one for one in live['units'] if one['id']=='r0')['hp'],0)
        self.assertEqual(pvp.actor(live)['id'],'r1')

    def test_invalid_or_friendly_targets_do_not_consume_a_turn(self):
        for target in ('없음','b','pet:b:0'):
            live=battle()
            before=deepcopy(live)
            with self.assertRaises(ValueError):
                pvp.play(live,'strike',target)
            self.assertEqual(live,before)

    def test_dead_target_is_rejected(self):
        live=battle()
        next(one for one in live['units'] if one['id']=='r0')['hp']=0
        with self.assertRaises(ValueError):
            pvp.play(live,'strike','r0')

    def test_cooldowns_only_age_when_the_owner_acts(self):
        live=battle()
        for one in live['units']:
            one['cd']={'frost_slash':3}
        pvp.play(live,'strike','r0')
        self.assertEqual(live['units'][0]['cd']['frost_slash'],2)
        for one in live['units'][1:]:
            self.assertEqual(one['cd']['frost_slash'],3)

    def test_ai_does_not_focus_an_invulnerable_one_hp_unit(self):
        live=battle()
        vulnerable=next(one for one in live['units'] if one['id']=='r1')
        other=next(one for one in live['units'] if one['id']=='r0')
        other.update(hp=1,status={'undead':1})
        vulnerable['hp']=30
        self.assertEqual(pvp.pick_target(live)['id'],'r1')

    def test_pet_turns_are_automatic_and_cannot_be_impersonated(self):
        live=battle()
        selected=next(one for one in live['units'] if one['kind']=='pet')
        live['order']=[selected['id']]
        live['cursor']=0
        self.assertEqual(pvp.due(live,lambda _:True),live['last']+pvp.AUTO_SECONDS)
        with self.assertRaises(ValueError):
            pvp.choose(live,selected['id'],'strike',time.time())

    def test_pet_and_player_cooldowns_wait_the_same_number_of_personal_turns(self):
        for use_pet in (False,True):
            live=battle(1,1)
            one=next(one for one in live['units'] if (one['kind']=='pet')==use_pet and one['side']==0)
            skill='pounce' if use_pet else 'frost_slash'
            one['cd']={skill:2}
            one['actives']=[skill]
            if use_pet:
                one['pet']['skills']=[skill]
                one['pet']['cd']=one['cd']
            used=[]
            for _ in range(3):
                live['order']=[one['id']]
                live['cursor']=0
                events=pvp.play(live,'auto','r0')
                used.append(next(e['skill'] for e in events if 'dmg' in e))
            self.assertEqual(used,['pet_strike','pet_strike','pounce'] if use_pet else ['strike','strike','frost_slash'])

    def test_pet_wards_and_health_are_personal(self):
        live=battle()
        group=[one for one in live['units'] if one['kind']=='pet']
        for one in group:
            one['pet']['skills']=['triple_ward']
            one['hp']=50
        for one in group:
            live['order']=[one['id']]
            live['cursor']=0
            pvp.play(live,'auto','r0')
        self.assertEqual([one['status'].get('ward') for one in group],[2,2])
        self.assertEqual(live['units'][0]['status'],{})

    def test_inactive_fights_stop_at_the_round_limit(self):
        live=battle()
        with patch.object(pvp.tower,'use'),patch.object(pets,'move'):
            pvp.advance(live,time.time()+10000,lambda _:False)
        self.assertEqual(live['phase'],'done')
        self.assertEqual(live['round'],pvp.MAX_ROUNDS)
        self.assertFalse(live['won'])

    def test_pet_units_never_receive_player_rewards(self):
        with tempfile.TemporaryDirectory() as directory:
            game=token_game.TokenGame(Path(directory)/'players.json')
            game.players={'1:b':dict(token_game.new_player(),xp_curve=token_game.XP_CURVE_VERSION)}
            for id in ('r0','r1','r2'):
                game.players[f'1:{id}']=dict(token_game.new_player(),model='fox',xp_curve=token_game.XP_CURVE_VERSION)
            live=battle()
            live.update(target='b',won=True)
            game.pay_live(1,live)
            self.assertEqual(set(game.players),{'1:b','1:r0','1:r1','1:r2'})
            for id in ('r0','r1','r2'):
                self.assertEqual(game.players[f'1:{id}']['xp'],pvp.REWARDS[True][0])
                self.assertEqual(game.players[f'1:{id}']['coins'],pvp.REWARDS[True][1])


if __name__=='__main__':
    unittest.main()
