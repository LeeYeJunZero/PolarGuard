"""전투 상한·행동권·보상 판정의 회귀 검사. 실제 사용자 데이터는 사용하지 않는다."""
from copy import deepcopy
from pathlib import Path
import random
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pets
import pvp
import raid
import tower
import token_game
from tools.balance_sim import make_unit


def fight(pvp_mode=True):
    result = dict(ours=100, power=100, hp=[100, 100], max=[100, 100], stats=[{}, {}],
                  passives=[], foe_passives=[], buffs=[{}, {}], guard=[False, False], turn=0, cd={}, pvp=pvp_mode)
    pets.setup(result, [])
    return result


def pet(**options):
    return dict(grade=4, options=options, skills=[], passives=[], gear={})


class CombatBalanceTests(unittest.TestCase):
    def test_both_modes_cap_combined_options_without_changing_saved_pets(self):
        for mode, caps in ((True, pets.PVP_CAPS), (False, pets.COMBAT_CAPS)):
            group = [pet(**{key: 500 for key in caps}) for _ in range(2)]
            saved = deepcopy(group)
            state = fight(mode)
            pets.setup(state, group)
            self.assertEqual(group, saved)
            self.assertEqual(state['mods'], caps)

    def test_gear_hp_is_applied_and_capped(self):
        state = fight()
        one = pet()
        one['gear'] = {'charm': dict(bonus=140, potential=dict(lines=[]), carves=[])}
        pets.setup(state, [one, one])
        self.assertEqual(state['max'][0], 115)

    def test_combined_pet_carvings_are_capped(self):
        state = fight()
        one = pet()
        one['gear'] = {'armor': dict(bonus=0, potential=dict(lines=[]), carves=[['life',60],['block',30]])}
        pets.setup(state, [one, one])
        self.assertEqual(state['stats'][0], {'life':15, 'block':5})
        self.assertEqual(state['max'][0], 115)

    def test_defence_and_pierce_cannot_make_negative_damage(self):
        state = fight()
        state['mods'] = {'def':1000, 'pierce':1000}
        state['guard'][1] = True
        state['buffs'][1]['armor'] = 1
        self.assertEqual(pets.incoming(state, 0, 100, False), 100)
        self.assertEqual(pets.incoming(state, 1, 100, False), 25)

    def test_attack_passives_are_owned_by_each_pet(self):
        state = fight()
        first, second = pet(), pet()
        second['passives'] = ['hunter', 'ambush', 'curse_claw']
        pets.setup(state, [first, second])
        hit = unittest.mock.Mock(return_value=1)
        with patch.object(pets, 'roll', return_value=True):
            pets.pet_hit(state, 1, [], 'pet_strike', hit)
        self.assertAlmostEqual(hit.call_args.args[2], .25)
        self.assertNotIn('curse', state['status'][1])

    def test_pvp_control_guarantees_the_following_action(self):
        for kind in pets.DISABLES:
            state, events = fight(), []
            pets.inflict(state, kind, events)
            self.assertTrue(pets.skip(state, 1, events))
            pets.tick(state, events)
            pets.inflict(state, kind, events)
            self.assertFalse(pets.skip(state, 1, events))
            pets.tick(state, events)
            pets.inflict(state, kind, events)
            self.assertTrue(pets.skip(state, 1, events))

    def test_curse_is_not_instant_death_in_pvp(self):
        state = fight()
        for _ in range(3):
            pets.inflict(state, 'curse', [])
        self.assertEqual(state['hp'][1], 75)
        self.assertNotIn('curse', state['status'][1])

    def test_two_wards_cannot_be_rotated_to_become_invulnerable(self):
        for mode, charges in ((True,2),(False,3)):
            state, events = fight(mode), []
            group = [pet(), pet()]
            for one in group:
                one['skills'] = ['triple_ward']
            pets.setup(state, group)
            state['hp'][0] = 50
            pets.move(state, events, tower.hit)
            self.assertEqual(state['status'][0]['ward'], charges)
            del state['status'][0]['ward']
            state['pet'] = state['pets'][1]
            state['turn'] = 1
            self.assertEqual(pets.choose(state), 'pet_strike')
            state['turn'] = 6
            self.assertEqual(pets.choose(state), 'triple_ward')

    def test_pve_curse_rules_are_preserved(self):
        for boss, remaining in ((False,0), (True,95)):
            state = fight(False)
            for _ in range(3):
                pets.inflict(state, 'curse', [], boss)
            self.assertEqual(state['hp'][1], remaining)

    def test_crew_members_keep_personal_health_with_shared_power_rates(self):
        bear = pvp.unit('곰','곰',100,30,{},stats={})
        crew = [pvp.unit(str(i),'크루',100,30,{},stats={}) for i in range(3)]
        live = {}
        pvp.begin(live, bear, crew, 0)
        raiders = [one for one in live['units'] if one['side']==1]
        self.assertEqual([one['hp'] for one in raiders], [120,120,120])
        self.assertEqual([one['power'] for one in raiders], [100,100,100])
        self.assertEqual(live['fight']['power'], 100)
        self.assertEqual([one['power'] for one in crew], [100,100,100])
        pvp.play(live, 'strike')
        self.assertEqual(live['seq'], 1)

    def test_party_limit_includes_the_captain_and_legacy_saves_are_capped(self):
        self.assertEqual(raid.RAID_MAX,3)
        self.assertEqual(raid.CREW_MAX,2)
        old = {'crew':['1','2','3']}
        self.assertEqual(raid.crew_ids(old),['1','2'])
        self.assertEqual(old['crew'],['1','2','3'])
        self.assertEqual(raid.team_power(100,[100,100,100]),100)
        self.assertEqual(raid.team_power(100,[200]),100)
        self.assertEqual(raid.team_power(100,[100]),85)
        self.assertEqual(raid.team_power(100,[]),100)
        bear = pvp.unit('곰','곰',100,30,{},stats={})
        crew = [pvp.unit(str(i),'크루',100,30,{},stats={}) for i in range(4)]
        with self.assertRaises(ValueError):
            pvp.begin({},bear,crew,0)

    def test_server_rejects_a_fourth_raider_and_caps_legacy_invitations(self):
        with tempfile.TemporaryDirectory() as directory:
            game = token_game.TokenGame(Path(directory)/'players.json')
            game.players = {f'1:{id}':dict(model='fox',xp=0,xp_curve=token_game.XP_CURVE_VERSION,coins=raid.ENTRY_CREDITS)
                            for id in ('대장','1','2','3')}
            with self.assertRaises(ValueError):
                game.raid_act(1,'대장',dict(action='raid_crew',crew=['1','2','3']))
            game.raid_act(1,'대장',dict(action='raid_crew',crew=['1','2']))
            game.players['1:대장']['crew'] = ['1','2','3']
            self.assertEqual(len(game.crew_powers(1,game.players['1:대장'])),2)
            game.online['1:곰'] = {'seen':time.time()}
            game.live_act(1,'대장',dict(action='live_start'),'곰')
            self.assertEqual([one['id'] for one in game.live_raids['1']['members']],['대장','1','2'])

    def test_pvp_fatigue_applies_to_all_recovery(self):
        state = fight()
        state['hp'][0] = 10
        for turn, amount in ((9,20),(10,18),(19,0),(60,0)):
            state['turn'] = turn
            self.assertEqual(pets.recovery(state,0,20),amount)
        state['pvp'] = False
        self.assertEqual(pets.recovery(state,0,20),20)

    def test_recovery_does_not_resurrect_a_dead_unit(self):
        state = fight()
        state['hp'][0] = 0
        tower.heal(state,0,100,[],'drain')
        self.assertEqual(state['hp'][0],0)

    def test_simultaneous_death_is_a_defence(self):
        bear = pvp.unit('곰','곰',100,30,{},stats={})
        crew = [pvp.unit('크루','크루',100,30,{},stats={})]
        live = {}
        pvp.begin(live, bear, crew, 0)
        def kill_both(state, *args):
            state['hp'] = [0,0]
        with patch.object(tower, 'use', side_effect=kill_both):
            pvp.play(live, 'strike')
        self.assertFalse(live['won'])

    def test_damage_range_is_95_to_105_percent(self):
        for roll, expected in ((0,17),(10,19)):
            state = fight()
            with patch.object(tower.secrets, 'randbelow', return_value=roll):
                tower.hit(state,0,1,[],'strike')
            self.assertEqual(state['hp'][1],100-expected)

    def test_fixtures_never_exceed_level_30_or_unlock_higher_passives(self):
        for tier in ('하위','중위','상위'):
            for bear in (False,True):
                for seed in range(30):
                    unit = make_unit(random.Random(seed),tier,bear)
                    self.assertLessEqual(unit['level'],30)
                    self.assertNotIn('rhythm', unit['passives'])
                    self.assertNotIn('executioner', unit['passives'])


if __name__ == '__main__':
    unittest.main()
