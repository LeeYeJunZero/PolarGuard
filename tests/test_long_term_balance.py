"""Regression checks for economy, progression, and recovery rules."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import outfits
import pets
import pvp
import raid
from settings import read_json
import token_game as game
import tower


class BalanceTests(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "players.json"
        self.store = game.TokenGame(self.path)

    def test_same_weapon_cannot_claim_a_rank_twice(self):
        player = dict(game.new_player(), coins=1000)
        weapon = dict(used=7, bonus=7, rank=20, force_failures=99)
        with patch.object(game.secrets, "randbelow", return_value=9999):
            game.force(player, weapon, 20, lambda _: None, kind="wood")
            self.assertEqual(weapon["rank"], 19)
        with patch.object(game.secrets, "randbelow", return_value=0):
            game.force(player, weapon, 19, lambda _: None, kind="wood")
        self.assertEqual(player["coins"], 1000)
        self.assertEqual(weapon["rank"], 20)

    def test_breakthrough_mark_pays_the_regular_cost_and_guarantees_success(self):
        player = dict(game.new_player(), tower_marks=1)
        weapon = dict(used=7, bonus=7, rank=29)
        paid = []
        with patch.object(game.secrets, "randbelow", return_value=9999):
            game.force(player, weapon, 29, paid.append, use_mark=True)
        self.assertEqual((weapon["rank"], player["tower_marks"], paid), (30, 0, [165]))

    def test_advanced_tower_skill_can_be_saved(self):
        player = game.new_player()
        skill = max(tower.SKILLS, key=lambda key: tower.SKILLS[key]["power"])
        tower.act(player, dict(action="tower_skills", active=[skill], passive=[]), 500, 30, game.today())
        self.assertEqual(player["tower"]["skills"]["active"], [skill])

    def test_early_raider_tower_preview_matches_actual_fight(self):
        day = game.today()
        for floor in (1, 5, 10, 20, 21, 30, 60):
            raider = dict(game.new_player(), model="fox", tower={"floor": floor - 1})
            view = tower.view(raider, 24, 10, day)
            tower.act(raider, {"action": "tower_fight"}, 24, 10, day)
            actual = raider["tower"]["fight"]
            baseline = tower.start(24, 10, {}, floor)
            self.assertEqual(view["waves"][0]["power"], actual["power"])
            if floor <= 20:
                self.assertGreater(view["next"]["power"], tower.guardian(floor)["power"])
            else:
                self.assertEqual((actual["power"], actual["max"]), (baseline["power"], baseline["max"]))

    def test_tower_waves_keep_cooldowns_and_only_pay_after_the_boss(self):
        player = dict(game.new_player(), model="fox", tower={"floor": 19})
        day = game.today()
        tower.act(player, {"action": "tower_fight"}, 60, 20, day)
        fight = player["tower"]["fight"]
        self.assertEqual([wave["boss"] for wave in fight["waves"]], [False, False, True])
        self.assertEqual(len({wave["signature"] for wave in fight["waves"]}), 3)
        fight["cd"]["frost_slash"] = 2
        fight["status"][1]["mark"] = 9

        def defeat(current, *_):
            current["hp"][1] = 0

        action = {"action": "tower_turn", "skill": "auto"}
        with patch.object(tower, "use", side_effect=defeat), patch.object(tower, "foe_turn"):
            for wave in (2, 3):
                tower.act(player, action, 60, 20, day)
                self.assertEqual((fight["wave"], player["tower"]["floor"], player["coins"]), (wave, 19, 0))
                self.assertEqual(fight["cd"]["frost_slash"], 2)
                self.assertEqual(fight["status"][1], {})
            tower.act(player, action, 60, 20, day)
        self.assertIsNone(player["tower"]["fight"])
        self.assertEqual(player["tower"]["floor"], 20)
        self.assertEqual(player["coins"], tower.rewards(20)["coins"] + tower.rewards(20)["tokens"])
        self.assertEqual(player["tower"]["tickets"], tower.TICKETS - 1)
        self.assertEqual(len(tower.encounters(14)), 1)
        self.assertEqual(len(tower.encounters(15)), 2)

    def test_xp_migration_preserves_level_and_fraction(self):
        legacy = game.migrate_xp(525.0)
        self.assertEqual(game.xp_progress(legacy), (6, 103.75, 415))
        # Version 1 required 100, 120, 144, 173 and then 346 XP.
        old = 100 + 120 + 144 + 173 + 346 / 2
        new = game.migrate_xp(old, version=1)
        self.assertEqual(new, old)
        self.assertEqual(game.xp_progress(game.migrate_xp(626, version=2)), (5, 173, 346))

    def test_fishing_replays_inputs_and_each_region_has_an_xp_floor(self):
        fishing = dict(start=10, expires=18, interval=1, drain=10, taps=13)
        inputs = list(range(50, 1401, 90))
        self.assertTrue(game.fish_gauge_complete(fishing, inputs, 12))
        self.assertFalse(game.fish_gauge_complete(fishing, inputs, 11))
        self.assertFalse(game.fish_gauge_complete(fishing, list(range(14)), 12))
        self.assertFalse(game.fish_gauge_complete(fishing, [100] * 11 + [6000, 6100], 17))
        for low, high in zip(game.FISH_XP_FLOORS, game.FISH_XP_FLOORS[1:]):
            for before, after in zip(low, high):
                self.assertGreaterEqual(after, before * 1.10)

    def test_outfit_craft_and_pet_ability_use_their_actual_action_routes(self):
        bear = dict(game.new_player(), mileage=1600, pet_ability_points=120)
        pet = pets.new_pet(4)
        bear["pets"] = [pet]
        self.store.players["1:b"] = bear
        part = outfits.first_part(False) + 4 * outfits.SETS_PER_GRADE
        self.store.act(1, "b", dict(action="outfit_craft", part=part, slot=0))
        self.assertIn(part, self.store.state(1, "b")["parts"]["head"])
        choice = next(key for key, info in pets.SKILLS.items() if info["tier"] == 4 and key not in pet["skills"])
        self.store.act(1, "b", dict(action="pet_select_ability", group="skills", ability=choice, pet=pet["id"]))
        stored = self.store.state(1, "b")
        self.assertEqual(stored["pet_ability_points"], 0)
        self.assertIn(choice, stored["pets"][0]["skills"])

    def test_dispatch_budget_preserves_preexisting_claims(self):
        pet = pets.new_pet(2)
        spot = next(iter(pets.SPOTS))
        player = dict(game.new_player(), pets=[pet], dispatch={pet["id"]: dict(spot=spot, until=0, limited=True)})
        player["dispatch_daily"] = dict(day=1, coins=599, screen=19.9)
        screen = []
        pets.act(player, dict(action="pet_claim", pet=pet["id"]), lambda _: None, screen.append, 1)
        self.assertEqual((player["coins"], screen), (1, [0.1]))
        player["dispatch"][pet["id"]] = dict(spot=spot, until=0)
        pets.act(player, dict(action="pet_claim", pet=pet["id"]), lambda _: None, screen.append, 1)
        self.assertGreater(player["coins"], 1)

    def test_free_slots_count_unclaimed_dispatches(self):
        pet = pets.new_pet(2)
        spot = next(iter(pets.SPOTS))
        occupied = {str(i): dict(spot=spot, until=0) for i in range(pets.DISPATCH_SLOTS)}
        player = dict(game.new_player(), pets=[pet], dispatch=occupied)
        with self.assertRaisesRegex(ValueError, "슬롯"):
            pets.act(player, dict(action="pet_dispatch", pet=pet["id"], spot=spot), lambda _: None, lambda _: None, 1)

    def test_repeat_pvp_rewards_are_shared_between_modes(self):
        player = game.new_player()
        amounts = [self.store.pvp_reward_rate(player, target, 1) for target in ("b", "b", "b", "c", "d")]
        self.assertEqual(amounts, [100, 50, 0, 100, 0])
        self.assertEqual(self.store.pvp_reward_rate(player, "b", 2), 100)

    def test_live_requires_minimum_and_only_admits_accepted_crew(self):
        self.store.players = {
            "1:r": dict(game.new_player(), model="fox", coins=raid.ENTRY_CREDITS - 1, crew=["c", "d"]),
            "1:c": dict(game.new_player(), model="fox", coins=raid.ENTRY_CREDITS),
            "1:d": dict(game.new_player(), model="fox", coins=raid.ENTRY_CREDITS),
        }
        self.store.online["1:b"] = dict(seen=game.time.time())
        with self.assertRaisesRegex(ValueError, str(raid.ENTRY_CREDITS)):
            self.store.live_act(1, "r", dict(action="live_start"), "b")
        self.store.players["1:r"]["coins"] += 1
        self.store.live_act(1, "r", dict(action="live_start"), "b")
        self.store.live_act(1, "c", dict(action="live_join", accept=True), "b")
        prep = self.store.live_raids["1"]
        with patch.object(game.time, "time", return_value=prep["starts_at"]):
            started = self.store.live(1)
        self.assertEqual([one["id"] for one in started["units"] if one["side"] == 1], ["r", "c"])
        self.assertEqual(self.store.state(1, "r")["coins"], raid.ENTRY_CREDITS)

    def test_ambush_loss_charges_only_the_captain_without_xp(self):
        self.store.players["1:r"] = dict(game.new_player(), model="fox", coins=raid.ENTRY_CREDITS)
        victim = game.new_player()
        now = game.time.time()
        victim["pending"] = dict(game="raid", kind="fish", foe="1:r", taps=1, ready=now - 1,
                                 expires=now + 2, loss_fee=raid.LOSS_CREDITS)
        _, changes = self.store.finish_raid(1, "b", victim, dict(action="raid_finish", taps=1))
        self.assertEqual((changes["1:r"]["xp"], changes["1:r"]["coins"]), (0, raid.ENTRY_CREDITS - raid.LOSS_CREDITS))

    def test_checkout_rejects_unaffordable_surcharge(self):
        self.store.players["1:b"] = dict(game.new_player(), coins=200)
        with patch.object(self.store, "rush", return_value=20):
            with self.assertRaisesRegex(ValueError, "추가 비용"):
                self.store.act(1, "b", dict(action="shop_buy", item="escort"))
        self.assertEqual(self.store.state(1, "b")["coins"], 200)

    def test_upgrade_reset_tickets_preserve_external_weapon_data(self):
        for raider in (False, True):
            for item, price, rank in (("reset_a", 50_000, 0), ("reset_b", 80_000, 21)):
                with self.subTest(raider=raider, item=item):
                    original = dict(used=7, bonus=22, rank=21,
                                    potential={"grade": 3, "lines": []}, potential_candidate={"offer": "kept"})
                    player = dict(game.new_player(), coins=price, mileage=price, carves={"weapon": [["life", 6]]})
                    if raider:
                        player.update(model="fox", raid_forge=original)
                    else:
                        player["weapons"] = {"wood": original}
                    self.store.players["1:player"] = player
                    action = self.store.raid_act if raider else self.store.act
                    with patch.object(self.store, "rush", return_value=20):
                        with self.assertRaises(ValueError):
                            action(1, "player", {"action": "shop_buy", "item": item, "pay": "mileage"})
                        action(1, "player", {"action": "shop_buy", "item": item})
                    action(1, "player", {"action": "weapon_reset", "item": item, "weapon": "wood"})
                    result = self.store.state(1, "player")
                    weapon = result["raid_forge"] if raider else result["weapons"]["wood"]
                    self.assertEqual((weapon["used"], weapon["bonus"], weapon["rank"]), (0, 0, rank))
                    self.assertEqual((weapon["potential"], weapon["potential_candidate"], result["carves"]),
                                     (original["potential"], original["potential_candidate"], player["carves"]))
                    self.assertEqual((result["coins"], result["items"][item]), (0, 0))

    def test_top_fishing_pays_once_after_three_distinct_rounds(self):
        player = dict(game.new_player(), stats={})
        fish = game.STAGE_FISH[9, 0][0]
        player["pending"] = pending = dict(game="fish", stage=9, taps=15, fish=fish["id"], perfect=False)
        game.fishing_round(pending, 0, 100)
        options = game.equipped_options(player)
        previous = None

        for mode in ("qte", "captcha", "typing"):
            challenge = pending["challenge"]
            self.assertEqual(challenge["mode"], mode)
            if mode == "qte":
                entries = [[(index + 1) * 180, cue] for index, cue in enumerate(challenge["cues"])]
            elif mode == "captcha":
                self.assertTrue(challenge["image"].startswith("data:image/png;base64,"))
                self.assertNotIn("answer", challenge)
                entries = [[1_100, pending["captcha_answer"]]]
            else:
                self.assertGreaterEqual(len(challenge["text"]), 100)
                entries = [[25_000, challenge["text"]]]
            now = pending["start"] + entries[-1][0] / 1000 + .05
            with patch.object(game.time, "time", return_value=now):
                if previous:
                    with self.assertRaises(ValueError):
                        game.finish_game(player, "fish_finish", previous, options, 100, 100)
                previous = {"challenge_id": challenge["id"], "inputs": entries}
                game.finish_game(player, "fish_finish", previous, options, 100, 100)
            if mode != "typing":
                self.assertNotIn("fish_bag", player)
                self.assertEqual(player["xp"], 0)
        self.assertEqual(player["fish_bag"], {fish["id"]: 1})
        self.assertGreater(player["xp"], 0)
        self.assertNotIn("pending", player)
        pending = {"stage": 4}
        game.fishing_round(pending, 0, 100)
        self.assertEqual(pending["challenge"]["total"], 2)

    def test_fishing_qte_prepares_for_three_seconds_and_allows_one_missed_letter(self):
        pending = {"stage": 9}
        game.fishing_round(pending, 0, 100)
        challenge = pending["challenge"]
        cues = challenge["cues"]
        self.assertEqual(pending["start"], 103)
        self.assertTrue(all(cue.isascii() and cue.islower() for cue in cues))
        timeout = challenge["window"]
        entries = [[timeout, None]] + [[timeout + (index + 1) * 180, cue] for index, cue in enumerate(cues[1:])]
        self.assertTrue(game.fishing_round_passed(pending, entries, pending["expires"]))
        self.assertFalse(game.fishing_round_passed(pending, entries[1:], pending["expires"]))
        entries[0] = [timeout - 1, None]
        self.assertFalse(game.fishing_round_passed(pending, entries, pending["expires"]))
        self.assertFalse(game.fishing_round_passed(pending, entries, 102))

    def test_timeout_attempts_are_bounded_and_failed_attempt_can_be_refunded(self):
        self.store.players["1:r"] = dict(game.new_player(), model="fox", items={"timeout": 4})
        for _ in range(raid.TIMEOUT_DAILY):
            self.assertTrue(self.store.use_timeout(1, "r", "b"))
        with self.assertRaises(ValueError):
            self.store.use_timeout(1, "r", "b")
        self.store.refund_timeout(1, "r", "b", game.today())
        self.assertTrue(self.store.use_timeout(1, "r", "b"))
        self.assertEqual(self.store.state(1, "r")["items"]["timeout"], 1)

    def test_live_reward_resumes_after_restart_without_double_payment(self):
        self.store.players["1:r"] = dict(game.new_player(), model="fox", coins=raid.ENTRY_CREDITS)
        battle = dict(id="fight-1", phase="done", target="b", won=False, loss_fee=raid.LOSS_CREDITS,
                      units=[dict(id="r", side=1)])
        self.store.live_raids["1"] = deepcopy(battle)
        with patch.object(self.store, "pay_live", side_effect=OSError("failed save")):
            with self.assertRaises(OSError):
                self.store.live(1)
        restarted = game.TokenGame(self.path)
        restarted.live(1)
        restarted.pay_live(1, battle)
        self.assertEqual(restarted.state(1, "r")["coins"], raid.ENTRY_CREDITS - raid.LOSS_CREDITS)
        self.assertEqual(restarted.state(1, "r")["xp"], 0)
        self.assertEqual(restarted.players[game.LIVE_PAYMENTS], {})
        grant = restarted.prepare_grant(1, "b")
        again = game.TokenGame(self.path)
        self.assertEqual(again.prepare_grant(1, "b"), grant)
        again.acknowledge_grant(1, "b", grant)
        self.assertIsNone(again.prepare_grant(1, "b"))

    def test_game_save_larger_than_settings_limit_reloads(self):
        self.store.save({"padding": "x" * 5_000_000})
        with self.assertRaises(ValueError):
            read_json(self.path)
        self.assertEqual(len(game.TokenGame(self.path).players["padding"]), 5_000_000)
