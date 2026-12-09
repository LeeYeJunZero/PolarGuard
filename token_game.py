"""Persistent game rules shared by the Activity and the Discord bot."""
import math
import secrets
import string
import time
import unicodedata
from copy import deepcopy

import carving
from fishing_challenges import PASSAGES, captcha
import outfits
import pets
import pvp
import raid
import tower
from outfits import lucky, perk
from settings import read_json, write_json
from fishing import (
    BEAR_NAMES, FISH, FISH_NOTES, GRADES, PROMOTION, RODS, STAGE_FISH, catch_fish, potential,
    potential_keep_price, potential_options, potential_price, roll_potential, switch_text, visible_potential,
)
from fishing_world import GRADE_REWARDS, MIN_DRAIN, STAGE_DRAIN, STAGES, world_stages


BASE_UPGRADES = {
    100: (1, 8), 50: (2, 10), 30: (3, 12), 15: (5, 16), 5: (10, 20),
}
WEAPONS = {
    "wood": ("북극곰의 이빨", 1, 0, 140, 0),
    "iron": ("북극곰의 크라운 이빨", 5, 10, 140, 5_000),
    "silver": ("북극곰의 임플란트 이빨", 10, 25, 140, 20_000),
    "iron_implant": ("북극곰의 철제 임플란트 이빨", 15, 38, 140, 35_000),
    "gold_tooth": ("북극곰의 황금니", 20, 52, 140, 60_000),
    "steel_tooth": ("북극곰의 강철이빨", 25, 70, 120, 90_000),
}
WEAPON_LEVELS = {kind: info[1] for kind, info in WEAPONS.items()}  # a weapon's level sets how high its 세공 rolls
REPLACE_PRICE = 25
FRESH_WEAPON = {"used": 0, "bonus": 0, "rank": 0}
FIGHT_SECONDS = 8
ONLINE_SECONDS = 10
SCREENS = ("forge", "style", "weapon", "train", "fish", "dice", "memory", "tower", "shop", "bag", "watch", "pvp", "pet")
TRAINING = "훈련 중에는 아무 행동도 할 수 없습니다."
POINTS_PER_LEVEL = 4
STARTING_XP_GOAL = 100
XP_CURVE_VERSION = 3
SCREEN_TOKENS = 80
SCREEN_DAILY = 5
SCREEN_DEFENSE = 3  # For beating a raider, up to SCREEN_DEFENSES times a day.
SCREEN_DEFENSES = 5
SCREEN_CHANCE = 5  # % for each legendary fish sold
LIVE_PAYMENTS = "_live_payments"


def next_xp_goal(level, current):
    """Return the requirement upon entering level."""
    return current * 2 if level % 5 == 0 else (current * 6 + 2) // 5


def xp_progress(xp):
    level, required = 1, STARTING_XP_GOAL
    while xp >= required:
        xp -= required
        level += 1
        required = next_xp_goal(level, required)
    return level, round(xp, 2), required


def migrate_xp(xp, version=0):
    """Preserve level and bar progress for both previous experience curves."""
    if version == 1:
        return xp
    level, old_goal, goal, total = 1, STARTING_XP_GOAL, STARTING_XP_GOAL, 0
    while xp >= old_goal:
        xp -= old_goal
        total += goal
        level += 1
        goal = next_xp_goal(level, goal)
        if version == 2:
            old_goal = 100 + 8 * (level - 1) ** 2
    return total + min(goal - .01, round(xp * goal / old_goal, 2))


def stat_points(player):
    return POINTS_PER_LEVEL * (xp_progress(player["xp"])[0] - 1) - sum(player.get("stats", {}).get(stat, 0) for stat in raid.open_stats())


def raise_stat(player, stat):
    if stat not in raid.open_stats():
        raise ValueError("올릴 스탯을 선택하세요.")
    if stat_points(player) <= 0:
        raise ValueError("스탯 포인트가 부족합니다.")
    stats = player.setdefault("stats", {})
    stats[stat] = stats.get(stat, 0) + 1
    return f"{stat.upper()} {stats[stat]}"


def pressed_at(data, now):
    """When the player pressed, by their screen. Slow connections get up to two seconds."""
    at = data.get("at")
    return max(now - 2, min(now, at)) if type(at) in (int, float) else now


def discord_tokens(score):
    """Daily Discord tokens for an in-game score: 10 -> 7, 50 -> 18, 100 -> 24, 200 -> 30."""
    return round(10 * math.log1p(score / 10))


def today():
    return int((time.time() + 9 * 3600) // 86400)  # Korean days


def first_today(player, key):
    days = player.setdefault("today", {})
    first = days.get(key) != today()
    days[key] = today()
    return first


def refund(player, data, spent):
    """What a worn set gives back of the tokens just spent."""
    action = data["action"]
    back = int(spent * perk(player, f"refund_{action}", f"refund_{action}_{data.get('kind' if action == 'raid_gear' else 'item')}") // 100)
    player["coins"] += back
    return f" · 토큰 {back} 환급" if back else ""


def refill(left, gain, most):
    return max(left, min(most, round(left + gain, 3)))


def equipped_options(player):
    return potential_options(player["weapons"].get(player["equipped"], {}))


def screen_tokens(player):
    """화공 토큰: what screen sharing costs, with the recovery since the last Korean midnight paid in."""
    options = equipped_options(player)
    most, daily = SCREEN_TOKENS + options["screen_max"] + player.get("screen_bonus", 0), SCREEN_DAILY + options["screen_daily"]
    day = today()
    saved = player.get("screen", {"left": SCREEN_TOKENS, "day": day})
    return dict(left=refill(saved["left"], daily * (day - saved["day"]), most), max=most, daily=daily, day=day,
                defended=saved.get("defended", 0) if saved["day"] == day else 0)


def bear_look(player):
    options = equipped_options(player)
    return {**{key: options[key] for key in ("size", "head", "nose", "butt", "blink", "snow", "laugh")},
            "style": player.get("style") or [None] * len(outfits.SLOTS), "armor": player.get("armor", "fur")}


def daily_score(player):
    kind = player["equipped"]
    score = xp_progress(player["xp"])[0] - 1 + player.get("dex_score", 0)  # 도감 pages add 지급력
    if kind is None:
        return score
    weapon = player["weapons"].get(kind, {})
    options = potential_options(weapon)
    night = options["night"] if int(time.time() // 3600 + 9) % 24 == 3 else 0
    return score + WEAPONS[kind][2] + raid.forged(weapon) + options["daily"] + night


def bear_weapon(player):
    kind = player["equipped"]
    return (4 * list(WEAPONS).index(kind), raid.forged(player["weapons"].get(kind, {}))) if kind else (0, 0)


def bear_power(player):
    weak = 100 - pvp.WEAKEN if player.get("weak_until", 0) > time.time() else 100  # lost a live raid
    return {game: max(1, raid.power(player.get("stats", {}), game, sum(bear_weapon(player))) * weak // 100) for game in raid.GAME_STATS}


def force_daily(rank):
    """Daily tokens a 북타포스 rank adds on top of its combat power: +15 gives 1, +25 13, +30 28."""
    return max(0, rank - 14) + 2 * max(0, rank - 24)


def force_prize(rank):
    """First-time token reward for a high 북타포스 rank, 3,400 coins in total."""
    return 25 * max(0, rank - 14)


def force_next(rank, scale=1, bear=True, rewarded=0):
    """What the next 북타포스 success adds: combat power, a one-time token prize and (for the watched player) daily tokens."""
    if rank >= 30:
        return None
    return dict(power=raid.FORCE_POWER[rank], prize=force_prize(rank + 1) * scale if rank + 1 > rewarded else 0, daily=force_daily(rank + 1) - force_daily(rank) if bear else 0)


def carving_view(player):
    """What the client needs to show and carve items: the stats, each carvable item with its slots, armour to buy."""
    carves = player.get("carves", {})
    owned = carving.items(player, WEAPON_LEVELS)
    return dict(stats={id: [name, unit] for id, (name, unit, _, _) in carving.STATS.items()}, weapon_stats=list(carving.WEAPON_STATS),
                armor_stats=list(carving.ARMOR_STATS), second=carving.SECOND_SLOT, recarve=carving.RECARVE, pet_levels=carving.PET_LEVELS,
                best={id: [carving.best(id, level) for level in range(1, carving.TOP_LEVEL + 1)] for id in carving.STATS},
                items={key: dict(name=name, level=level, kind=kind, carves=carves.get(key, [None, None])) for key, (name, level, kind) in owned.items()},
                total=carving.stats(player), bear_armors=carving.BEAR_ARMORS, raid_armors=carving.RAID_ARMORS, raid_levels=carving.RAID_LEVELS,
                armor=player.get("raid_armor", 0) if "model" in player else player.get("armor", "fur"), armors=player.get("armors", ["fur"]))


def stage_xp(stage):
    """Fishing XP (%) by spot: from the fifth spot each one further gives 25% more."""
    return 100 + 25 * max(0, stage - 3)


def fishing_base_xp():
    rows = []
    for stage in range(len(STAGES)):
        base = [min(fish["xp"] for fish in STAGE_FISH[stage, grade]) * stage_xp(stage) / 100
                for grade in range(len(GRADES))]
        rows.append(base if not rows else [max(value, prior * 1.10) for value, prior in zip(base, rows[-1])])
    return rows


FISH_XP_FLOORS = fishing_base_xp()


def fishing_notes(stage):
    difficulty = stage - 4
    return [secrets.choice(string.ascii_lowercase) for _ in range(6 + difficulty)]


def fishing_round(pending, index, now):
    """Create and time a single server-owned round after the previous one clears."""
    difficulty = pending["stage"] - 4
    modes = ("qte", "captcha", "typing") if pending["stage"] >= 7 else ("qte", "captcha")
    mode = modes[index]
    challenge = dict(id=secrets.token_hex(8), mode=mode, round=index + 1, total=len(modes))
    assist = pending.get("round_assist", 0)
    if mode == "qte":
        cues = pending.get("qte_notes") or fishing_notes(pending["stage"])
        window = 1_400 - 95 * difficulty + assist // 4
        challenge.update(window=window, cues=cues)
        challenge["required"] = len(challenge["cues"]) - 1
        milliseconds = len(cues) * (window + 150)
    elif mode == "captcha":
        answer, challenge["image"] = captcha(difficulty)
        pending["captcha_answer"] = answer
        challenge["length"] = len(answer)
        milliseconds = 14_000 - difficulty * 800 + assist
    else:
        pending.pop("captcha_answer", None)
        challenge["text"] = secrets.choice(PASSAGES)
        milliseconds = 75_000 - difficulty * 4_000 + assist
    pending["challenge"] = challenge
    pending["start"] = pending["ready"] = now + (3 if mode == "qte" else .55)
    pending["expires"] = pending["start"] + milliseconds / 1000


def fishing_round_passed(pending, inputs, now):
    challenge = pending["challenge"]
    mode = challenge["mode"]
    available = max(0, (min(now, pending["expires"]) - pending["start"]) * 1000)
    if mode in ("captcha", "typing"):
        if not isinstance(inputs, list) or len(inputs) != 1 or not isinstance(inputs[0], list) or len(inputs[0]) != 2:
            return False
        at, answer = inputs[0]
        if type(at) is not int or not isinstance(answer, str) or len(answer) > 250:
            return False
        if mode == "captcha":
            return 700 <= at <= available + 1 and answer.strip().upper() == pending.get("captcha_answer")
        return 8_000 <= at <= available + 1 and unicodedata.normalize("NFC", answer.strip()) == challenge["text"]
    if mode != "qte":
        return False
    expected = challenge["cues"]
    required = challenge.get("required", len(expected))
    if not isinstance(inputs, list) or len(inputs) != len(expected):
        return False
    points, previous = 0, 0
    for cue, entry in zip(expected, inputs):
        if not isinstance(entry, list) or len(entry) != 2:
            return False
        at, answer = entry
        if type(at) is not int or not 0 <= at <= available + 1:
            return False
        elapsed = at - previous
        if answer is None:
            if elapsed < challenge["window"]:
                return False
        elif not isinstance(answer, str) or len(answer) != 1 or answer not in string.ascii_lowercase or not 65 <= elapsed <= challenge["window"]:
            return False
        points += answer == cue
        previous = at
    return points >= required


def trace(player, weapon, rate, spend, gain, scale=1):
    if weapon["used"] >= 7 or type(rate) is not int or rate not in BASE_UPGRADES:
        raise ValueError("기본 강화 조건을 확인하세요.")
    bonus, price = BASE_UPGRADES[rate]
    spend(price * scale)
    if secrets.randbelow(100) >= rate + perk(player, f"trace{rate}"):
        if lucky(player, "trace_keep"):
            return "실패 · 세트 효과로 횟수를 쓰지 않음"
        weapon["used"] += 1
        return "실패 · 기본 강화 횟수 1회 소모"
    weapon["used"] += 1
    weapon["bonus"] += bonus
    return f"성공 · {gain} +{bonus}"


def force_price(rank, scale=1):
    return (20 + rank * 5) * scale


def force(player, weapon, seen_rank, spend, scale=1, *, kind="raid", use_mark=False):
    """Apply one attempt and award each milestone once per account and weapon kind."""
    rank = weapon["rank"]
    if weapon["used"] != 7 or rank >= 30:
        raise ValueError("기본 강화 7회를 마친 +30 미만 무기만 추가 강화할 수 있습니다.")
    if seen_rank != rank:
        raise ValueError("무기 단계가 바뀌었습니다. 확률을 확인하고 다시 시도하세요.")
    if use_mark and (rank < 15 or not player.get("tower_marks", 0)):
        raise ValueError("+15 이상부터 빙하 탑 돌파 증표를 사용할 수 있습니다.")
    spend(force_price(rank, scale))
    success, hold, _, _ = advanced_basis(rank)
    records = player.setdefault("force_rewarded", {})
    previous = max(rank, records.get(str(kind), 0))
    records[str(kind)] = previous
    roll = secrets.randbelow(10000)
    if use_mark:
        player["tower_marks"] -= 1
    if use_mark or roll < success + 100 * perk(player, "force_up"):
        weapon["rank"] += 1
        prize = force_prize(weapon["rank"]) * scale if weapon["rank"] > previous else 0
        records[str(kind)] = max(previous, weapon["rank"])
        player["coins"] += prize
        return f"성공 · +{weapon['rank']}{f' · 달성 보상 토큰 +{prize:,}' if prize else ''}"
    if roll < success + hold or lucky(player, "force_hold", "force_save"):
        return f"실패 · +{rank} 유지"
    weapon["rank"] -= 1
    return f"하락 · +{weapon['rank']}"


def mend(player, kind, piece):
    husk = next((husk for husk in player.get("broken", []) if husk["id"] == piece), None)
    if husk is None:
        raise ValueError("복구할 무기를 선택하세요.")
    if husk["weapon"] != kind:
        raise ValueError("같은 종류의 원본 무기로만 복구할 수 있습니다.")
    player["broken"].remove(husk)
    return {**husk["item"], "rank": perk(player, "mend_rank")}


def finish_training(player):
    """Pay out a raider's training once its time is up."""
    training = player.get("training")
    if not training or training["until"] > time.time():
        return player
    xp, coins = training["xp"], training["coins"]
    done = {**player, "xp": round(player["xp"] + xp, 2), "coins": player["coins"] + coins,
            "trained": player.get("trained", 0) + training.get("count", 1),
            "log": [dict(game="train", at=training["until"], xp=xp, coins=coins), *player.get("log", [])][:5]}
    del done["training"]
    return done


def buy_item(player, shop, item, spend):
    if not isinstance(item, str) or item not in shop:
        raise ValueError("아이템을 선택하세요.")
    name, price, _ = shop[item]
    if item == "unlock":
        if not any(until > time.time() for until in player.get("locks", {}).values()):
            raise ValueError("봉쇄된 게임이 없습니다.")
        spend(price)
        player["locks"] = {}
        return "봉쇄를 해제했습니다."
    spend(price)
    items = player.setdefault("items", {})
    items[item] = items.get(item, 0) + 1
    return f"{name} 구매 완료"


def owns_weapon(player, kind):
    return kind == "wood" or kind == player["equipped"] or kind in player["weapons"]
def advanced_basis(rank):
    """Success, hold, drop and destruction in hundredths of a percent."""
    success = max(1800, 8000 - rank * 250)
    fail = 10000 - success
    drop = min(fail, 800) if rank >= 5 else 0
    return [success, fail - drop, drop, 0]


def advanced_rates(rank):
    return [part / 100 for part in advanced_basis(rank)]


def reset_weapon_upgrade(player, weapon, item):
    if not isinstance(item, str) or item not in raid.RESET_TICKETS:
        raise ValueError("사용할 강화 초기화권을 선택하세요.")
    items = player.get("items", {})
    if not items.get(item, 0):
        raise ValueError("사용할 강화 초기화권이 없습니다.")
    fields = ("used", "bonus", "rank") if item == "reset_a" else ("used", "bonus")
    if not any(weapon.get(field, 0) for field in fields):
        raise ValueError("초기화할 강화 기록이 없습니다.")
    weapon.update(dict.fromkeys(fields, 0))
    items[item] -= 1
    return f"{raid.RESET_TICKETS[item][0]} 사용 완료"


def weapon_action(player, action, data, spend):
    kind = data.get("weapon")
    level = xp_progress(player["xp"])[0]
    if not isinstance(kind, str) or kind not in WEAPONS or level < WEAPONS[kind][1]:
        raise ValueError("무기의 요구 레벨에 도달해야 합니다.")
    owned = owns_weapon(player, kind)
    if not owned and action != "buy_weapon":
        raise ValueError("먼저 무기를 구매하세요.")
    weapon = player["weapons"].setdefault(kind, dict(FRESH_WEAPON))
    if action == "buy_weapon":
        if owned:
            raise ValueError("이미 보유한 무기입니다.")
        spend(WEAPONS[kind][4])
        message = f"{WEAPONS[kind][0]} 구매 완료"
    elif action == "replace":
        if not weapon.get("destroyed"):
            raise ValueError("파괴된 무기만 다시 제작할 수 있습니다.")
        spend(REPLACE_PRICE)
        player["weapons"][kind] = dict(FRESH_WEAPON)
        message = "같은 종류의 새 무기를 제작했습니다."
    elif weapon.get("destroyed"):
        raise ValueError("파괴된 무기입니다. 새 무기를 제작하세요.")
    elif action == "equip":
        player["equipped"] = kind
        message = "무기를 장착했습니다."
    elif action == "mend":
        player["weapons"][kind] = mend(player, kind, data.get("piece"))
        message = f"성공 · {WEAPONS[kind][0]} 복구 완료"
    elif action == "basic":
        message = trace(player, weapon, data.get("rate"), spend, "지급력")
    elif action == "weapon_reset":
        message = reset_weapon_upgrade(player, weapon, data.get("item"))
    elif action == "advanced":
        message = force(player, weapon, data.get("rank"), spend, kind=kind, use_mark=data.get("use_mark") is True)
    elif action == "option":
        grade = potential(weapon)["grade"]
        price = potential_price(grade)
        spend(price)
        weapon.pop("candidate", None)
        weapon["potential_candidate"] = {
            **roll_potential(grade, perk(player, "promotion"), perk(player, "junk")), "paid": price, "offer": secrets.token_hex(8),
        }
        message = "잠재능력 3줄을 뽑았습니다. 적용할 세트를 선택하세요."
    else:
        if "potential_candidate" not in weapon and "candidate" not in weapon:
            raise ValueError("선택할 새 옵션이 없습니다.")
        candidate = potential(weapon, candidate=True)
        if data.get("offer") != candidate.get("offer"):
            raise ValueError("새 옵션이 바뀌었습니다. 화면을 새로고침해 확인하세요.")
        if action == "option_keep":
            price = potential_keep_price(weapon)
            spend(price)
        weapon.pop("potential_candidate", None)
        weapon.pop("candidate", None)
        if action == "option_apply":
            weapon["potential"] = {"grade": candidate["grade"], "lines": candidate["lines"]}
            weapon.pop("option", None)
        message = "새 잠재능력 적용" if action == "option_apply" else f"기존 잠재능력 유지 · 누적 토큰 −{price}"
    return message


def sell_fish(player, action, data, options, raider):
    bag = player.setdefault("fish_bag", {})
    fish_id = data.get("fish")
    if action == "fish_sell":
        if not isinstance(fish_id, str) or fish_id not in FISH or not bag.get(fish_id):
            raise ValueError("판매할 물고기가 없습니다.")
        selling = {fish_id: 1}
    else:
        selling = {fish_id: count for fish_id, count in bag.items() if count > 0}
    if not selling:
        raise ValueError("판매할 물고기가 없습니다.")
    base = sum(raid.fish_value(FISH[fish_id]["value"], raider) * count for fish_id, count in selling.items())
    count = sum(selling.values())
    size = "sale_single" if count == 1 else "sale_bulk" if count >= 10 else None
    extra = sum(raid.fish_value(FISH[fish_id]["value"], raider) * number * perk(player, f"sale_stage{FISH[fish_id]['stage']}", f"sale_grade{FISH[fish_id]['grade']}", size)
                for fish_id, number in selling.items()) // 100
    if perk(player, "sale_daily") and first_today(player, "sale"):
        extra += perk(player, "sale_daily")
    earned = base * (100 + options["fish_sale"]) // 100 + options["fish_tip"] * count + extra
    for fish_id, number in selling.items():
        bag[fish_id] -= number
        if bag[fish_id] == 0:
            del bag[fish_id]
    player["coins"] += earned
    player["sale_receipt"] = dict(count=count, base=base, bonus=earned-base, earned=earned)
    message = f"물고기 {count}마리 판매 · +{earned:,} 크레딧"
    if not raider:
        rare = sum(count for fish_id, count in selling.items() if FISH[fish_id]["grade"] == 4)
        won = sum(secrets.randbelow(100) < SCREEN_CHANCE + options["screen_luck"] for _ in range(rare))
        screen = player["screen"]
        left = refill(screen["left"], won * (1 + options["screen_bonus"]), screen["max"])
        if left > screen["left"]:
            message += f" · 화공 토큰 +{left - screen['left']:.3g}"
            screen["left"] = left
    return message


def rod_materials(player):
    tier = player.get("rod", 0) + 1
    if tier >= len(RODS):
        return None
    stage = tier - 1
    bag = player.get("fish_bag", {})
    fish = sorted((species for species in STAGE_FISH[stage, 0] if bag.get(species["id"], 0) > 0),
                  key=lambda species: (species["value"], species["id"]))
    return dict(tier=tier, stage=stage, count=1 + 2 * tier, have=sum(bag[species["id"]] for species in fish),
                price=RODS[tier][1] // 2), fish


def start_game(player, action, options):
    game = action.split("_")[0]
    now = time.time()
    stage = player.get("fish_stage", 0)
    ready = now + (4.8 if game == "memory" else 2.7 + secrets.randbelow(24) / 10 - options["bite"] / 10)
    player["pending"] = {"game": game, "start": now, "ready": ready,
                         "expires": ready + (90 if game == "memory" else STAGES[stage][6] + perk(player, "hook_time"))}
    if game == "fish":
        player["pending"]["stage"] = stage
        if stage >= 4:
            player["pending"]["qte_notes"] = fishing_notes(stage)
    player.pop("round_result", None)
    if game == "memory":
        player["pending"]["pattern"] = "".join(str(secrets.randbelow(4) + 1) for _ in range(4))
    message = "낚싯대를 던졌습니다." if game == "fish" else "숫자 순서를 기억하세요."
    return message


def hook_fish(player, data, options):
    stats = player["stats"]
    pending = player.get("pending", {})
    now = time.time()
    pressed = pressed_at(data, now)
    if pending.get("game") != "fish" or "taps" in pending or not pending["ready"] <= pressed <= pending["expires"]:
        raise ValueError("입질이 온 순간에 낚아채야 합니다.")
    stage = pending.get("stage", player.get("fish_stage", 0))
    rod = player.get("rod", 0)
    perfect = pressed - pending["ready"] <= STAGES[stage][6] * (28 + perk(player, "perfect_window")) / 100
    gain = 100 + 3 * rod + (14 + perk(player, "perfect_gain") if perfect else 0) + options.get("fish", 0)
    taps = max(1, -(-STAGES[stage][5] * 100 // gain) - perk(player, "fish_taps"))
    # Deeper regions make the fish pull back both more often and harder.
    interval = 1 - .05 * stage
    drain = max(MIN_DRAIN, STAGE_DRAIN[stage] - RODS[rod][3] - options.get("fish_ease", 0)) * interval
    player["pending"] = dict(game="fish", stage=stage, start=now, ready=now,
                             expires=now + FIGHT_SECONDS + options["fish_time"] / 10, taps=taps, drain=drain, interval=interval, perfect=perfect,
                             fish=catch_fish(rod, options.get("fish_grade", 0), stage, stats.get("str", 0))["id"])
    if stage >= 4:
        player["pending"]["qte_notes"] = pending.get("qte_notes") or fishing_notes(stage)
        player["pending"]["round_assist"] = min(600, max(0, 3 * (gain - 100) + 4 * (RODS[rod][3] + options.get("fish_ease", 0))
                                                     + 100 * options["fish_time"] + 12 * perk(player, "fish_taps")))
        fishing_round(player["pending"], 0, now)
        return "챔질 성공 · 3초 후 라운드 1 문자키 QTE"
    message = "정확한 챔질! 게이지가 더 빨리 오릅니다." if perfect else "챔질 성공! 스페이스바를 연타하세요."
    return message


def fishing_perk(player, fish, perfect):
    """% more XP for this catch from a worn set."""
    now = time.gmtime(time.time() + 9 * 3600)
    return perk(player, f"xp_grade{fish['grade']}", f"xp_day{now.tm_wday}", f"xp_hour{now.tm_hour // 6}",
                "xp_perfect" if perfect else None, None if fish["id"] in player.get("fish_discovered", []) else "xp_first",
                "xp_daily" if perk(player, "xp_daily") and first_today(player, "fish") else None)


def fish_gauge_complete(pending, times, now):
    """Replay the submitted input offsets using server timing and drain parameters."""
    if not isinstance(times, list) or not times or len(times) > 240:
        return False
    duration_ms = (min(now, pending["expires"]) - pending["start"]) * 1000
    target = max(1, pending["taps"])
    gauge, phase, previous = 0.0, 0, -1
    for index, offset in enumerate(times):
        if type(offset) is not int or not 0 <= offset <= duration_ms + 1 or offset < previous:
            return False
        if index >= 12 and offset - times[index - 12] < 1000:
            return False
        current_phase = int(offset // round(pending["interval"] * 1000))
        gauge = max(0, gauge - (current_phase - phase) * pending["drain"] * target / 100) + 1
        phase, previous = current_phase, offset
    return gauge >= target - 1e-9


def finish_game(player, action, data, options, coin_share, xp_share):
    stats = player["stats"]
    game = action.split("_")[0]
    pending = player.get("pending", {})
    now = time.time()
    if pending.get("game") != game or now < pending["ready"] or (game == "fish" and "taps" not in pending):
        raise ValueError("게임을 시작하고 준비가 끝날 때까지 기다리세요.")
    if game == "fish" and not isinstance(data.get("inputs"), list):
        raise ValueError("Activity를 다시 열어 새 낚시 화면을 불러오세요.")
    challenge = pending.get("challenge") if game == "fish" else None
    passed = False
    if challenge:
        if data.get("challenge_id") != challenge["id"]:
            raise ValueError("현재 진행 중인 낚시 라운드를 확인하세요.")
        passed = now <= pending["expires"] + 1 and fishing_round_passed(pending, data["inputs"], now)
        if passed and challenge["round"] < challenge["total"]:
            fishing_round(pending, challenge["round"], now)
            return f"라운드 {challenge['round']} 성공"
    del player["pending"]
    # A finished gauge may arrive late over a slow connection.
    if now > pending.get("expires", pending["ready"] + 15) + (1.5 if game == "fish" else 0):
        message = "실패 · 기회를 놓쳤습니다."
        player["round_result"] = dict(game=game, won=False, coins=0, xp=0, detail="시간 초과")
    else:
        first = False
        reward = found = 0
        if game == "fish":
            stage = pending["stage"]
            won = passed if challenge else fish_gauge_complete(pending, data.get("inputs"), now)
            # Each point of STR gives a 0.1% chance to land a fish the gauge would have lost.
            won = won or (not challenge and now >= pending["expires"] and secrets.randbelow(1000) < stats.get("str", 0) + 10 * perk(player, "land"))
            detail = "낚시 성공" if won else "힘이 부족해 놓쳤습니다."
            fish = FISH[pending["fish"]] if won else None
            coins = 0
            xp = perk(player, "fail_xp")
            if fish:
                base_xp = max(fish["xp"] * stage_xp(stage) / 100, FISH_XP_FLOORS[stage][fish["grade"]])
                xp = round(base_xp * (100 + options.get("fish_xp", 0) + fishing_perk(player, fish, pending.get("perfect"))) / 100, 2)
            if fish:
                bag = player.setdefault("fish_bag", {})
                caught = 1 + (secrets.randbelow(1000) < options["fish_double"]) + (bool(pending.get("perfect")) and lucky(player, "double_perfect"))
                if perk(player, "tenth"):
                    player["tenth"] = (player.get("tenth", 0) + 1) % 10
                    caught += player["tenth"] == 0
                found = 5 * lucky(player, "treasure")
                bag[fish["id"]] = bag.get(fish["id"], 0) + caught
                discovered = player.setdefault("fish_discovered", [])
                if fish["id"] not in discovered:
                    first = True
                    discovered.append(fish["id"])
                    found += perk(player, "first_coins")
                    grade = fish["grade"]
                    completed = player.setdefault("fish_grade_rewards", [])
                    stamp = f"{stage}:{grade}"
                    if stamp not in completed and {item["id"] for item in STAGE_FISH[stage, grade]}.issubset(discovered):
                        completed.append(stamp)
                        reward = GRADE_REWARDS[grade] * (100 + perk(player, "catalog")) // 100
                        coins += reward
        else:
            fish = None
            won = data.get("answer") == pending["pattern"]
            detail = "룬 순서 일치" if won else "룬 순서 불일치"
            coins = (100 + options.get("memory", 0) + stats.get("int", 0)) // 10 if won else 0
            xp = round(5 * (100 + stats.get("int", 0)) / 100, 2) if won else 0
        coins, reward = coins * coin_share // 100 + found, reward * coin_share // 100
        xp = round(xp * xp_share / 100, 2)
        player["coins"] += coins
        player["xp"] = round(player["xp"] + xp, 2)
        player["round_result"] = dict(game=game, won=won, coins=coins, xp=xp, detail=detail,
                                      fish=fish, first=first, catalog_reward=reward)
        if game == "fish":
            message = f"낚시 성공 ! · {fish['name']}{f' {caught}마리' if caught > 1 else ''} · 경험치 +{xp:g}" if fish else "실패 · 물고기를 놓쳤습니다."
        else:
            message = f"성공 · 경험치 +{xp:g}, 누적 토큰 +{coins}" if won else "실패 · 보상 없음"
    return message


def roll_dice(player, data, options, raider, xp_share, spend):
    stats = player["stats"]
    stake = data.get("stake")
    limit = raid.MAX_STAKE if raider else 20
    if type(stake) is not int or not 1 <= stake <= limit:
        raise ValueError(f"판돈은 1~{limit} 누적 토큰입니다.")
    spend(stake)
    roll = secrets.randbelow(6) + 1
    # Half of all rolls lose, so 1 in 500 of those per LUK adds 0.1%p to the win rate.
    if roll < 4 and secrets.randbelow(500) < stats.get("luk", 0):
        roll += 3
    won = roll >= 4
    # A roll takes under a second, so even the top stake must not out-level fishing.
    xp = min(5, (roll - 1) * (100 + options["dice"]) / 100) * stake / limit / 5 if won else 0
    xp = round(xp * xp_share / 100, 2)
    if won:
        player["coins"] += 2 * stake
    player["xp"] = round(player["xp"] + xp, 2)
    player["round_result"] = dict(game="dice", won=won, face=roll,
                                  coins=stake if won else -stake,
                                  xp=xp,
                                  detail=f"주사위 {roll} · {'승리' if won else '패배'}")
    message = f"주사위 {roll} · {'승리' if won else '패배'}"
    return message


def new_player():
    return {"xp": 0, "xp_curve": XP_CURVE_VERSION, "coins": 0, "equipped": "wood", "weapons": {}}


class TokenGame:
    def __init__(self, path):
        self.path = path
        self.players = read_json(path, max_bytes=None) if path.exists() else {}
        self.online = {}
        # shortcut: live raids live in memory only, so a restart drops one in progress; save them if restarts get common.
        self.live_raids = {}

    def state(self, guild, user):
        player = self.players.get(f"{guild}:{user}")
        if player is None:
            return new_player()
        if player.get("xp_curve") != XP_CURVE_VERSION:
            return finish_training({**player, "xp": migrate_xp(player["xp"], player.get("xp_curve", 0)), "xp_curve": XP_CURVE_VERSION})
        return finish_training(player)

    def take_role(self, guild, user, role):
        """Keep what someone earned as the watched player apart from what they earn as a raider."""
        key = f"{guild}:{user}"
        player = self.players.get(key)
        if player is None or player.get("role") == role:
            return
        if "role" in player:
            player = {**player.get("other", new_player()), "other": {k: v for k, v in player.items() if k != "other"}}
        self.save({key: {**player, "role": role}})

    def effects(self, guild, user):
        player = self.state(guild, user)
        kind = player["equipped"]
        bonus = discord_tokens(daily_score(player)) + perk(player, "daily")
        if kind is None:
            return bonus, None
        bonus += force_daily(player["weapons"].get(kind, {}).get("rank", 0))
        options = potential_options(player["weapons"].get(kind, {}))
        return bonus, max(1, WEAPONS[kind][3] - options["text"])

    def media_cut(self, guild, user, kind):
        return equipped_options(self.state(guild, user))["media" if kind in ("image", "emoji", "gif") else "links"]

    def share_screen(self, guild, user, minutes=0):
        player = self.state(guild, user)
        screen = screen_tokens(player)
        if minutes and secrets.randbelow(100) >= equipped_options(player)["screen_free"]:
            screen["left"] = max(0, round(screen["left"] - minutes * (1 + self.rush(guild, user) / 100) * (100 - perk(player, "screen_use")) / 100, 3))
            self.save({f"{guild}:{user}": {**player, "screen": screen}})
        return screen

    def view(self, guild, user, raider=False):
        player = self.state(guild, user)
        level, progress, xp_required = xp_progress(player["xp"])
        equipped = equipped_options(player)
        weapons = []
        for kind, (name, required, bonus, cost, price) in WEAPONS.items():
            weapon = player["weapons"].get(kind, {})
            rank = weapon.get("rank", 0)
            current_potential = potential(weapon)
            candidate = "potential_candidate" in weapon or "candidate" in weapon
            weapons.append(dict(id=kind, name=name, required=required, base=bonus,
                                price=price, owned=owns_weapon(player, kind),
                                text_cost=cost / 10, used=weapon.get("used", 0),
                                bonus=weapon.get("bonus", 0), rank=rank, rates=advanced_rates(rank),
                                next=force_next(rank, rewarded=player.get('force_rewarded', {}).get(kind, 0)),
                                potential=visible_potential(current_potential),
                                roll_price=potential_price(current_potential["grade"]),
                                keep_price=potential_keep_price(weapon) if candidate else None,
                                offer=weapon.get("potential_candidate", {}).get("offer"),
                                candidate=(visible_potential(potential(weapon, candidate=True))
                                           if candidate else None),
                                destroyed=weapon.get("destroyed", False)))
        bonus, cost = self.effects(guild, user)
        pending = player.get("pending", {})
        now = time.time()
        discovered = player.get("fish_discovered", [])
        known = set(discovered)
        note = None if raider else switch_text(FISH_NOTES, equipped["yummy"])
        yummy = {"description": note} if note else {}
        catalog = [{**fish, **yummy, "value": raid.fish_value(fish["value"], raider)} if fish["id"] in known else
                   {key: fish[key] for key in ("id", "stage", "grade", "family", "shape", "myth")}
                   for fish in FISH.values()]
        result = player.get("round_result")
        if result and result.get("fish"):
            fish_id = result["fish"]["id"]
            result = {**result, "fish": {**FISH.get(fish_id, result["fish"]), **yummy}}
        duel = pending if pending.get("game") == "raid" else None
        materials = rod_materials(player)
        return dict(role="target", live_raid=self.live_view(guild, user), pets=pets.view(player), carving=carving_view(player), weak_until=player.get("weak_until", 0), bear=bear_look(player), screen=screen_tokens(player), rush=0 if raider else self.rush(guild, user), raid=player.get("raid"), power=bear_power(player), power_gear=bear_weapon(player),
                    duel=duel and {key: duel.get(key) for key in ("model", "name", "tier", "style", "kind", "power", "foe_power")}, locks=player.get("locks", {}),
                    shop=raid.TARGET_ITEMS, items=player.get("items", {}), outfit=outfits.view(player, raider), tower={**tower.view(player, bear_power(player)["fish"], xp_progress(player["xp"])[0], today()), "ranking": self.ranking(guild)},
                    level=level, xp=player["xp"], xp_progress=progress, xp_required=xp_required,
                    coins=player["coins"], weapons=weapons, stat_points=stat_points(player),
                    stats={stat: player.get("stats", {}).get(stat, 0) for stat in raid.open_stats()}, disabled=raid.DISABLED_GAMES,
                    # Raiders number their weapons, the watched player names them.
                    broken=[dict(id=husk["id"], weapon=husk["weapon"], used=husk["item"]["used"], bonus=husk["item"]["bonus"])
                            for husk in player.get("broken", []) if isinstance(husk["weapon"], int) == raider],
                    mend_price=REPLACE_PRICE * raid.FORGE_PRICE if raider else 0,
                    equipped=player["equipped"], bonus=bonus, score=daily_score(player), text_cost=None if cost is None else cost / 10,
                    upgrades=BASE_UPGRADES, pending=pending.get("game"),
                    server_time=now, start_at=pending.get("start"), ready_at=pending.get("ready"),
                    expires_at=pending.get("expires", pending.get("ready", 0) + 15),
                    pattern=pending.get("pattern") if now < pending.get("ready", 0) else None,
                    fight={key: pending.get(key) for key in ("taps", "fish", "drain", "interval", "challenge")} if "taps" in pending else None,
                    round_result=result, max_stake=raid.MAX_STAKE if raider else 20, sale_receipt=player.get("sale_receipt"), grades=GRADES,
                    promotion=PROMOTION,
                    fishing=dict(rod=player.get("rod", 0), bag=player.get("fish_bag", {}),
                                 discovered=discovered, catalog=catalog, stage=player.get("fish_stage", 0),
                                 stages=world_stages(), grade_rewards=GRADE_REWARDS,
                                 rods=RODS, material_offer=materials[0] if materials else None, boosts={key: equipped[key]
                                                   for key in ("fish", "fish_ease", "fish_grade", "fish_xp", "fish_sale", "fish_tip")}))

    def act(self, guild, user, data, raider=False):
        if data.get("action") == "live_turn":
            return self.live_act(guild, user, data, None)
        player = deepcopy(self.state(guild, user))
        action = data.get("action")
        options = equipped_options(player)
        if not raider:
            player["screen"] = screen_tokens(player)

        player.setdefault("stats", {})

        spent = extra_spent = 0
        item = data.get("item")
        reset_purchase = action == "shop_buy" and isinstance(item, str) and item in raid.RESET_TICKETS

        def spend(amount):
            nonlocal spent, extra_spent
            if action == "shop_buy" and data.get("pay") == "mileage":
                if reset_purchase:
                    raise ValueError("강화 초기화권은 토큰으로만 구매할 수 있습니다.")
                return outfits.pay_mileage(player, amount)
            rush = 0 if raider or reset_purchase else self.rush(guild, user)
            owed = round(player.get("rush_owed", 0) + amount * rush / 100, 6) if rush else 0
            extra = int(owed)
            if player["coins"] < amount + extra:
                raise ValueError("추가 비용을 포함한 누적 토큰이 부족합니다.")
            if rush:
                player["rush_owed"] = owed - extra
            spent += amount
            extra_spent += extra
            player["coins"] -= amount + extra

        if player.get("pending", {}).get("game") == "raid":
            message, changes = self.finish_raid(guild, user, player, data)
            self.save({**changes, f"{guild}:{user}": player}, source="ambush")
            return message
        coin_share, xp_share = (raid.GAME_COINS, raid.GAME_XP) if raider else (100, 100)
        if self.watched(guild, user):
            xp_share *= 1 + options["watched_xp"] / 1000
        xp_share *= 1 + perk(player, "crowd") * min(5, len(self.near(guild, user))) / 100
        level = xp_progress(player["xp"])[0]
        starting = raid.START_ACTIONS.get(action) if isinstance(action, str) else None
        if starting in raid.DISABLED_GAMES:
            raise ValueError("지금은 할 수 없는 게임입니다.")
        game = None if raider else starting
        if game and player.get("locks", {}).get(game, 0) > time.time():
            raise ValueError("습격에서 패배해 아직 할 수 없는 게임입니다.")
        if game == "fish" and player.get("locks", {}).get(f"fish{player.get('fish_stage', 0)}", 0) > time.time():
            raise ValueError("실시간 습격으로 봉쇄된 낚시터입니다. 다른 낚시터로 이동하세요.")
        escorts = player.get("items", {}).get("escort", 0)
        if game and self.ambush(guild, user, player, game):
            message = f"{player['pending']['name']}의 습격! 스페이스바를 연타하세요."
        elif action in ("buy_weapon", "equip", "basic", "advanced", "weapon_reset", "option", "option_keep", "option_apply", "replace", "mend"):
            message = weapon_action(player, action, data, spend)
        elif action == "stat_up":
            message = raise_stat(player, data.get("stat"))
        elif action == "shop_buy":
            message = buy_item(player, raid.TARGET_ITEMS, data.get("item"), spend)
        elif action in outfits.ACTIONS:
            message = outfits.act(player, data, raider, spend)
        elif action in tower.ACTIONS:
            message = tower.act(player, data, bear_power(player)["fish"], xp_progress(player["xp"])[0], today(), carving.stats(player))
        elif action in carving.ACTIONS and not raider:
            message = carving.act(player, data, spend, WEAPON_LEVELS, xp_progress(player["xp"])[0])
        elif action in pets.ACTIONS and not raider:
            def screen(amount):
                player["screen"]["left"] = round(player["screen"]["left"] + amount, 3)  # a dispatch may go past the maximum
            message = pets.act(player, data, spend, screen, today())
        elif action == "fish_travel":
            stage = data.get("stage")
            if type(stage) is not int or not 0 <= stage < len(STAGES):
                raise ValueError("이동할 지역을 선택하세요.")
            player["fish_stage"] = stage
            if player.get("pending", {}).get("game") == "fish":
                player.pop("pending")
            if player.get("round_result", {}).get("game") == "fish":
                player.pop("round_result")
            message = f"{STAGES[stage][0]} 도착"
        elif action == "rod_upgrade":
            rod = player.get("rod", 0) + 1
            if rod >= len(RODS):
                raise ValueError("낚싯대가 최고 등급입니다.")
            if data.get("with_fish") is True:
                offer, fish = rod_materials(player)
                if data.get("rod_tier") != rod or offer["have"] < offer["count"]:
                    raise ValueError("현재 단계에 필요한 지역의 노말 어종이 부족합니다.")
                spend(offer["price"])
                remaining = offer["count"]
                bag = player["fish_bag"]
                for species in fish:
                    key = species["id"]
                    use = min(remaining, bag[key])
                    remaining -= use
                    bag[key] -= use
                    if not bag[key]:
                        del bag[key]
                    if not remaining:
                        break
            else:
                spend(RODS[rod][1])
            player["rod"] = rod
            message = f"{RODS[rod][0]} 장착 · {GRADES[rod]}"
        elif action in ("fish_sell", "fish_sell_all"):
            message = sell_fish(player, action, data, options, raider)
        elif action in ("fish_start", "memory_start"):
            message = start_game(player, action, options)
        elif action == "fish_hook":
            message = hook_fish(player, data, options)
        elif action in ("fish_finish", "memory_finish"):
            message = finish_game(player, action, data, options, coin_share, xp_share)
        elif action == "dice":
            message = roll_dice(player, data, options, raider, xp_share, spend)
        else:
            raise ValueError("지원하지 않는 행동입니다.")

        if action != "shop_buy" and player.get("items", {}).get("escort", 0) < escorts:
            message += " · 호위권이 습격을 막았습니다."
        message += refund(player, data, spent)
        player["coins"] += perk(player, "level_coins") * (xp_progress(player["xp"])[0] - level)
        self.save({f"{guild}:{user}": player}, source=action, spends={f"{guild}:{user}": spent + extra_spent})
        return message

    def save(self, changes, *, source=None, spends=None):
        if source:
            day = str(today())
            for key, player in changes.items():
                if key == LIVE_PAYMENTS:
                    continue
                previous = self.players.get(key, {})
                delta = player["coins"] - previous.get("coins", 0)
                training = previous.get("training")
                rows = []
                if training and "training" not in player:
                    rows.append(("training", training["coins"], 0))
                    delta -= training["coins"]
                outflow = max((spends or {}).get(key, 0), -delta)
                if delta or outflow:
                    rows.append((source, delta + outflow, outflow))
                if rows:
                    ledger = player.setdefault("coin_ledger", {})
                    buckets = ledger.setdefault(day, {})
                    for activity, earned, spent in rows:
                        bucket = buckets.setdefault(activity, {"earned": 0, "spent": 0})
                        bucket["earned"] += earned
                        bucket["spent"] += spent
                    for old in list(ledger):
                        if int(day) - int(old) >= 90:
                            del ledger[old]
        players = {**self.players, **changes}
        write_json(self.path, players)
        self.players = players

    def raiders(self, guild):
        return {key: finish_training(player) for key, player in self.players.items()
                if key.startswith(f"{guild}:") and "model" in player}

    def rush(self, guild, target):
        """What the watched player pays on top (%) for every token spent, because of raiders in complete sets."""
        total = sum(perk(foe, "rush") for key, foe in self.raiders(guild).items() if key != f"{guild}:{target}")
        return min(20, round(total * (100 - perk(self.state(guild, target), "rush_less")) / 100, 1))

    def ranking(self, guild):
        """This season's tower climbers of a server, highest first."""
        season = tower.season(today())[0]
        rows = [dict(id=key.split(":", 1)[1], name=player.get("name") or raid.MODELS.get(player.get("model"), ("북극곰",))[0],
                     raider="model" in player, floor=player["tower"]["floor"])
                for key, player in self.players.items() if key.startswith(f"{guild}:") and player.get("tower", {}).get("floor")
                and player["tower"].get("season", 1) == season]
        return sorted(rows, key=lambda row: -row["floor"])[:10]

    def report(self, guild, user, name, data):
        """Remember where a connected player is. Only a changed name is saved, for the tower ranking."""
        player = self.players.get(f"{guild}:{user}")
        if player is not None and isinstance(name, str) and player.get("name") != name:
            self.save({f"{guild}:{user}": {**player, "name": name}})
        screen, reel = data.get("screen"), data.get("reel")
        self.online.setdefault(f"{guild}:{user}", {"message": "", "said": 0}).update(
            name=name, seen=time.time(), screen=screen if screen in SCREENS else "forge",
            watching=data.get("watching") if screen == "watch" else None,
            reel=max(0, min(1, reel)) if type(reel) in (int, float) else 0)

    def near(self, guild, user):
        """The other connected players."""
        own, now = f"{guild}:{user}", time.time()
        return [seen for key, seen in self.online.items()
                if key != own and key.startswith(f"{guild}:") and now - seen["seen"] <= ONLINE_SECONDS]

    def watched(self, guild, user):
        return any(seen.get("watching") == str(user) for seen in self.near(guild, user))

    def say(self, guild, user, data, message):
        seen = self.online.get(f"{guild}:{user}")
        # The place of an ambush stays secret.
        if seen and data.get("action") != "raid_ambush":
            seen.update(message=message, said=time.time())

    def others(self, guild, user, target):
        """What the other connected players are doing, without anything that would give them away."""
        now, people = time.time(), []
        for key, seen in self.online.items():
            server, _, other = key.partition(":")
            if server != str(guild) or other == str(user) or now - seen["seen"] > ONLINE_SECONDS:
                continue
            player = self.state(guild, other)
            pending = player.get("pending", {})
            if now >= pending.get("expires", 0):
                pending = {}
            result = player.get("round_result", {})
            caught = result.get("fish") or {}
            people.append(dict(
                id=other, bear=other == str(target), level=xp_progress(player["xp"])[0],
                **{field: seen[field] for field in ("screen", "reel", "message", "said")},
                name=other == str(target) and switch_text(BEAR_NAMES, equipped_options(player)["tasty"]) or seen["name"],
                model=player.get("model"), style=player.get("style"), tier=player.get("raid_weapon", 0),
                ground=player.get("raid_ground", 0), training="training" in player, tooth=player["equipped"],
                stage=player.get("fish_stage", 0), rod=player.get("rod", 0),
                pending=pending.get("game"), ready_at=pending.get("ready"), fight="taps" in pending,
                duel={field: pending.get(field) for field in ("model", "name", "tier", "style")} if pending.get("game") == "raid" else None,
                result=dict(game=result.get("game"), face=result.get("face"), fish=caught.get("id"), grade=caught.get("grade"))))
        return people

    def ambush(self, guild, user, player, game):
        """Maybe start a duel with a raider waiting here instead of the game."""
        place = f"fish{player.get('fish_stage', 0)}" if game == "fish" else game
        floor = player.get("tower", {}).get("floor", 0) + 1
        raiders = {key: foe for key, foe in self.raiders(guild).items()
                   if foe.get("ambush") == place and foe.get("ambush_at", 0) <= time.time() and "training" not in foe
                   and foe.get("ambush_fee") == raid.LOSS_CREDITS and foe.get("coins", 0) >= raid.ENTRY_CREDITS
                   and self.live_levels_allowed(guild, user, key.split(":", 1)[1])
                   and (game != "tower" or foe.get("ambush_floor") == floor)}
        raiders.pop(f"{guild}:{user}", None)
        if not raiders or secrets.randbelow(100) >= raid.CHANCE - perk(player, "ambush_less"):
            return False
        if player.get("items", {}).get("escort", 0):
            player["items"]["escort"] -= not lucky(player, "escort_keep")
            return False
        weights = {key: raid.MODELS[foe["model"]][1] * (100 + perk(foe, "raid_weight")) // 100 for key, foe in raiders.items()}
        draw = secrets.randbelow(sum(weights.values()))
        for key, foe in raiders.items():
            draw -= weights[key]
            if draw < 0:
                break
        now = time.time()
        stat = "fish" if game == "tower" else game
        ours = bear_power(player)[stat] + perk(player, "duel_power")
        crew = self.crew_powers(guild, foe, stat, target=user)
        theirs = raid.team_power(raid.power(foe.get("stats", {}), stat, raid.weapon_power(foe)) + perk(foe, "raid_power"), crew)
        need = tower.guardian(floor)["power"] if game == "tower" else raid.PLACES[place][2]
        label, rate = raid.bias(foe, theirs, ours, need)
        theirs = max(1, theirs * rate // 100)
        taps, drain = raid.duel(ours, theirs)
        taps += perk(foe, "raid_taps") - perk(player, "duel_taps")
        drain += perk(foe, "raid_drain") - perk(player, "duel_drain")
        player["pending"] = dict(game="raid", kind=game, foe=key, model=foe["model"], name=raid.MODELS[foe["model"]][0],
                                 tier=foe.get("raid_weapon", 0), style=foe.get("style"), power=ours, foe_power=theirs, start=now, bias=label, crew=len(crew),
                                 ready=now + taps / 20, expires=now + raid.DUEL_SECONDS + perk(player, "duel_time") - perk(foe, "raid_time"),
                                 taps=taps, drain=drain, interval=1, loss_fee=foe["ambush_fee"])
        return True

    def crew_powers(self, guild, captain, stat="fish", *, target=None):
        """Combat power of a captain's crew who are free to come along."""
        raiders = self.raiders(guild)
        crew = [raiders.get(f"{guild}:{id}") for id in raid.crew_ids(captain)
                if target is None or self.live_levels_allowed(guild, target, id)]
        return [raid.power(mate.get("stats", {}), stat, raid.weapon_power(mate)) + perk(mate, "raid_power")
                for mate in crew if mate and "training" not in mate]

    def finish_raid(self, guild, user, player, data):
        duel = player["pending"]
        now = time.time()
        won = False
        # Leaving the duel counts as losing it, at the moment its time ran out.
        if now <= duel["expires"] + 1.5:
            taps = data.get("taps")
            won = type(taps) is int and taps >= duel["taps"]
            if data.get("action") != "raid_finish" or (won and now < duel["ready"]):
                raise ValueError("습격자와 싸우는 중입니다.")
        del player["pending"]
        game = duel["kind"]
        foe = deepcopy(self.raiders(guild)[duel["foe"]])
        until = None
        item = foe.get("items", {}).get(game, 0) > 0
        if item:
            foe["items"][game] -= not lucky(foe, "item_keep")
        gain = 0
        if won:
            screen = player["screen"] = screen_tokens(player)
            if screen["defended"] < SCREEN_DEFENSES + perk(player, "defend_more"):
                left = refill(screen["left"], SCREEN_DEFENSE + perk(player, "defend_screen"), screen["max"])
                gain = round(left - screen["left"], 1)
                screen.update(left=left, defended=screen["defended"] + (gain > 0))
            player["xp"] = round(player["xp"] + perk(player, "defend_xp"), 2)
            player["coins"] += perk(player, "defend_coins")
            player["mileage"] = player.get("mileage", 0) + perk(player, "defend_mileage")
        else:
            until = min(now, duel["expires"]) + raid.LOCK_SECONDS * (2 if item else 1) + 60 * (perk(foe, "lock") - perk(player, "lock_less"))
            player["coins"] += perk(player, "lost_coins")
            player.setdefault("locks", {})[game] = until
        player["raid"] = dict(id=secrets.token_hex(4), won=won, screen=gain, until=until,
                              **{key: duel.get(key) for key in ("model", "name", "tier", "style", "kind", "power", "foe_power")})
        xp, coins = 0, -duel.get("loss_fee", 0)
        if not won:
            rate = self.pvp_reward_rate(foe, user, today())
            xp, coins = ((amount + perk(foe, f"win_{kind}")) * rate // 100
                         for amount, kind in zip(raid.RAID_REWARDS[True], ("xp", "coins")))
            foe["mileage"] = foe.get("mileage", 0) + perk(foe, "win_mileage") * rate // 100
        foe["xp"] = round(foe["xp"] + xp, 2)
        foe["coins"] += coins
        foe["ambush_at"] = foe["rest"] = now + raid.REST_SECONDS - 60 * perk(foe, "rest", "rest_lost" if won else None)
        foe["log"] = [dict(game=game, won=not won, at=now, xp=xp, coins=coins,
                           item=raid.ITEMS[game][0] if item else None), *foe.get("log", [])][:5]
        message = f"습격을 막아냈습니다.{f' 화공 토큰 +{gain:g}.' if gain else ''} 다시 시작하세요." if won else "습격 패배 · 이 게임이 봉쇄됐습니다."
        return message, {duel["foe"]: foe}

    def raid_view(self, guild, user, target):
        player = self.state(guild, user)
        level, progress, required = xp_progress(player["xp"])
        victim = self.state(guild, target or 0)
        forge = player.get("raid_forge", FRESH_WEAPON)
        stats = player.get("stats", {})
        bear = bear_power(victim)["fish"]
        team = raid.team_power(raid.power(stats, "fish", raid.weapon_power(player)) + perk(player, "raid_power"),
                              self.crew_powers(guild, player, target=target))
        return self.view(guild, user, raider=True) | dict(
            role="raider", bear=bear_look(victim), server_time=time.time(), carving=carving_view(player), game_coin_share=raid.GAME_COINS,
            level=level, xp_progress=progress, xp_required=required, coins=player["coins"], weapons=[],
            stats={stat: stats.get(stat, 0) for stat in raid.open_stats()}, stat_points=stat_points(player),
            model=player.get("model"), gear=raid.GEAR, tiers={kind: player.get(f"raid_{kind}", 0) for kind in raid.GEAR},
            places={place: dict(name=name, open=raid.can_ambush(player, place),
                                need=f"권장 전투력 {need}" if kind == "power" else "클리어한 층" if kind == "floor" else f"{kind.upper()} {need}",
                                bias=raid.bias(player, team, bear, need)[0] if kind == "power" else None)
                    for place, (name, kind, need) in raid.PLACES.items() if place not in raid.DISABLED_GAMES},
            ambush_floor=player.get("ambush_floor"), team_power=team, crew=raid.crew_ids(player), crew_max=raid.CREW_MAX, raid_max=raid.RAID_MAX,
            captain_share=raid.CAPTAIN_SHARE, crew_share=raid.CREW_SHARE,
            crew_pool=[dict(id=key.split(":", 1)[1], name=mate.get("name") or raid.MODELS[mate["model"]][0], model=mate["model"],
                            level=xp_progress(mate["xp"])[0], power=raid.power(mate.get("stats", {}), "fish", raid.weapon_power(mate)) + perk(mate, "raid_power"), training="training" in mate)
                       for key, mate in self.raiders(guild).items() if key != f"{guild}:{user}"],
            forge={**forge, "rates": advanced_rates(forge["rank"]), "price": force_price(forge["rank"], raid.FORGE_PRICE),
                   "next": force_next(forge["rank"], raid.FORGE_PRICE, bear=False)},
            upgrades={rate: (gain, price * raid.FORGE_PRICE) for rate, (gain, price) in BASE_UPGRADES.items()},
            ambush=None if player.get("ambush") in raid.DISABLED_GAMES else player.get("ambush"), ambush_at=player.get("ambush_at", 0), items=player.get("items", {}), shop=raid.shop(),
            power={game: raid.power(stats, game, raid.weapon_power(player)) for game in raid.GAME_STATS},
            power_gear=raid.weapon_parts(player),
            tower={**tower.view(player, raid.power(stats, "fish", raid.weapon_power(player)), xp_progress(player["xp"])[0], today()), "ranking": self.ranking(guild)},
            training=player.get("training"), plan=raid.training_plan(player), log=player.get("log", []), games=raid.GAME_NAMES,
            entry_credits=raid.ENTRY_CREDITS, loss_credits=raid.LOSS_CREDITS,
            ambush_rearm=bool(player.get("ambush") and player.get("ambush_fee") != raid.LOSS_CREDITS),
            target=dict(name=switch_text(BEAR_NAMES, equipped_options(victim)["tasty"]) or "북극곰", level=xp_progress(victim["xp"])[0], power=bear_power(victim), locks=victim.get("locks", {})),
            models=[dict(id=model, name=name) for model, (name, _) in raid.MODELS.items()],
        )

    def prepare_grant(self, guild, user):
        """Move earned chat tokens to a durable transfer before writing Discord settings."""
        key = f"{guild}:{user}"
        player = self.players.get(key, {})
        pending = player.get("pending_token_grant")
        if pending or not player.get("token_grant"):
            return pending
        player = deepcopy(player)
        pending = dict(id=secrets.token_hex(12), amount=player.pop("token_grant"))
        player["pending_token_grant"] = pending
        self.save({key: player})
        return pending

    def acknowledge_grant(self, guild, user, grant):
        key = f"{guild}:{user}"
        player = self.players.get(key, {})
        if player.get("pending_token_grant") == grant:
            player = deepcopy(player)
            del player["pending_token_grant"]
            self.save({key: player})

    def is_online(self, guild, user):
        seen = self.online.get(f"{guild}:{user}")
        return bool(seen) and time.time() - seen["seen"] <= ONLINE_SECONDS

    def present(self, guild, live, user):
        """Whether a fighter picks their own skills: the bear while the game is open, raiders who accepted and stayed."""
        joined = user == live["target"] or any(member["id"] == user and member["status"] == "joined" for member in live["members"])
        return joined and self.is_online(guild, user)

    def live_unit(self, guild, user, bear):
        player = self.state(guild, user)
        level = xp_progress(player["xp"])[0]
        if bear:
            name = switch_text(BEAR_NAMES, equipped_options(player)["tasty"]) or "북극곰"
            return pvp.unit(user, name, bear_power(player)["fish"], level, player.get("tower"), bear=player["equipped"] or "wood", pets=pets.companions(player),
                            stats=carving.stats(player))
        power = raid.power(player.get("stats", {}), "fish", raid.weapon_power(player)) + perk(player, "raid_power")
        name = player.get("name") or raid.MODELS[player["model"]][0]
        return pvp.unit(user, name, power, level, player.get("tower"), model=player["model"], tier=player.get("raid_weapon", 0), style=player.get("style"),
                        stats=carving.stats(player))

    def live_levels_allowed(self, guild, target, raider_id):
        levels = [xp_progress(self.state(guild, user)["xp"])[0] for user in (target, raider_id)]
        return min(levels) > 10 or max(levels) - min(levels) <= 10

    def live(self, guild):
        """The live raid of a server, moved on to now."""
        guild_id = str(guild)
        live = self.live_raids.get(guild_id)
        if not live and guild_id in self.players.get(LIVE_PAYMENTS, {}):
            live = self.live_raids[guild_id] = deepcopy(self.players[LIVE_PAYMENTS][guild_id])
        if not live:
            return None
        now = time.time()
        if live["phase"] == "prep" and now >= live["starts_at"]:
            raiders = self.raiders(guild)
            crew = [self.live_unit(guild, member["id"], False) for member in live["members"]
                    if member["status"] == "joined" and "training" not in raiders.get(f"{guild}:{member['id']}", {"training": 1})
                    and raiders[f"{guild}:{member['id']}"].get("coins", 0) >= live.get("entry_minimum", 0)
                    and self.live_levels_allowed(guild, live["target"], member["id"])]
            if not any(one["id"] == live["captain"] for one in crew):
                del self.live_raids[str(guild)]
                return None
            pvp.begin(live, self.live_unit(guild, live["target"], True), crew, now)
        if live["phase"] == "fight":
            pvp.advance(live, now, lambda user: self.present(guild, live, user))
        if live["phase"] == "done" and "ended" not in live:
            pending = self.players.get(LIVE_PAYMENTS, {})
            if guild_id not in pending:
                self.save({LIVE_PAYMENTS: {**pending, guild_id: deepcopy(live)}})
            self.pay_live(guild, live)
            live["ended"] = now
        if live["phase"] == "done" and now > live["ended"] + pvp.SHOW_SECONDS:
            del self.live_raids[str(guild)]
            return None
        return live

    def pay_live(self, guild, live):
        now, won = time.time(), live["won"]
        day = today()
        key = f"{guild}:{live['target']}"
        victim = deepcopy(self.state(guild, live["target"]))
        payout_id = live.get("id")
        if payout_id and victim.get("live_paid") == payout_id:
            return
        if won:
            spots = secrets.SystemRandom().sample(range(len(STAGES)), min(pvp.LOCKS, len(STAGES)))
            victim.setdefault("locks", {}).update({f"fish{spot}": now + pvp.LOCK_SECONDS for spot in spots})
            victim["weak_until"] = now + pvp.WEAK_SECONDS
            live["spots"] = [STAGES[spot][0] for spot in sorted(spots)]
        else:
            season = tower.season(day)[0]
            defence = victim.get("live_defence", {})
            daily = defence.get("daily", 0) if defence.get("day") == day else 0
            total = defence.get("total", 0) if defence.get("season") == season else 0
            lifetime = defence.get("lifetime", defence.get("total", 0))
            reward = pvp.DEFENCE if daily < pvp.DEFENCE_DAILY else 0
            permanent = min(reward, max(0, pvp.DEFENCE_SEASON_CAP - total), max(0, pvp.DEFENCE_LIFETIME_CAP - lifetime))
            victim["live_defence"] = dict(day=day, daily=daily + bool(reward), season=season,
                                        total=total + permanent, lifetime=lifetime + permanent)
            victim["screen_bonus"] = victim.get("screen_bonus", 0) + permanent
            screen = victim["screen"] = screen_tokens(victim)
            screen["left"] = round(screen["left"] + reward, 3)
            victim["token_grant"] = victim.get("token_grant", 0) + reward
        if payout_id:
            victim["live_paid"] = payout_id
        victim["live_guard"] = now + pvp.GUARD_SECONDS
        changes = {key: victim}
        results = {}
        participants = [one for one in live["units"] if one["side"] == 1]
        crew_rate = pvp.CREW_REWARD_RATES.get(len(participants), 100)
        for fighter in participants:
            mate = deepcopy(self.state(guild, fighter["id"]))
            xp, coins = 0, -live.get("loss_fee", 0)
            if won:
                rate = self.pvp_reward_rate(mate, live["target"], day)
                xp, coins = (amount * rate * crew_rate // 10_000 for amount in pvp.REWARDS[True])
            mate["xp"] = round(mate["xp"] + xp, 2)
            mate["coins"] += coins
            mate["rest"] = now + raid.REST_SECONDS
            mate["ambush_at"] = max(mate.get("ambush_at", 0), mate["rest"])
            mate["log"] = [dict(game="live", won=won, at=now, xp=xp, coins=coins, item=None), *mate.get("log", [])][:5]
            changes[f"{guild}:{fighter['id']}"] = mate
            results[fighter["id"]] = (xp, coins)
        if str(guild) in self.players.get(LIVE_PAYMENTS, {}):
            changes[LIVE_PAYMENTS] = {key: value for key, value in self.players[LIVE_PAYMENTS].items() if key != str(guild)}
        self.save(changes, source="live_raid")
        live["rewards"] = results

    @staticmethod
    def pvp_reward_rate(player, target, day):
        rewards = player.get("live_rewards", {})
        if rewards.get("day") != day:
            rewards = player["live_rewards"] = dict(day=day, total=0, targets={})
        target = str(target)
        repeats = rewards["targets"].get(target, 0)
        if rewards["total"] >= pvp.REWARD_DAILY or repeats >= len(pvp.REPEAT_REWARD_RATES):
            return 0
        rewards["total"] += 1
        rewards["targets"][target] = repeats + 1
        return pvp.REPEAT_REWARD_RATES[repeats]

    def live_act(self, guild, user, data, target):
        """Start a live raid, answer a crew call, or pick a skill on your turn in one."""
        action, user, now = data["action"], str(user), time.time()
        live = self.live(guild)
        if action == "live_turn":
            if not live:
                raise ValueError("진행 중인 실시간 습격이 없습니다.")
            pvp.choose(live, user, data.get("skill"), now, data.get("target"))
            self.live(guild)  # pays out at once when this move ended it
            return ""
        if action == "live_join":
            member = next((member for member in live["members"] if member["id"] == user), None) if live else None
            if not member or member["status"] != "invited" or live["phase"] != "prep":
                raise ValueError("응답할 크루 모집이 없습니다.")
            accepted = data.get("accept") is True
            if accepted:
                player = self.state(guild, user)
                if "training" in player:
                    raise ValueError(TRAINING)
                if player.get("coins", 0) < live.get("entry_minimum", raid.ENTRY_CREDITS):
                    raise ValueError(f"습격에 참가하려면 크레딧이 최소 {live.get('entry_minimum', raid.ENTRY_CREDITS)} 필요합니다.")
            member["status"] = "joined" if accepted else "declined"
            return "습격 준비 완료 · PVP 전투장으로 이동합니다." if accepted else "크루 모집을 거절했습니다."
        player = self.state(guild, user)
        if "model" not in player:
            raise ValueError("캐릭터가 있어야 습격에 참여할 수 있습니다.")
        if "training" in player:
            raise ValueError(TRAINING)
        if player.get("coins", 0) < raid.ENTRY_CREDITS:
            raise ValueError(f"습격을 시작하려면 크레딧이 최소 {raid.ENTRY_CREDITS} 필요합니다.")
        if target is None:
            raise ValueError("습격할 북극곰이 없습니다.")
        if live:
            raise ValueError("이미 실시간 습격이 진행 중입니다.")
        if not self.is_online(guild, target):
            raise ValueError("북극곰이 게임을 하고 있을 때만 실시간 습격할 수 있습니다.")
        if not self.live_levels_allowed(guild, target, user):
            raise ValueError("10레벨 이하 전투원이 있으면 레벨 차이가 10 이하여야 합니다.")
        guard = self.state(guild, target).get("live_guard", 0)
        if guard > now:
            raise ValueError(f"북극곰이 방금 실시간 습격을 받았습니다. {int((guard - now) // 60) + 1}분 뒤에 다시 할 수 있습니다.")
        if player.get("rest", 0) > now:
            raise ValueError(f"습격 후 쉬는 중입니다. {int((player['rest'] - now) // 60) + 1}분 남았습니다.")
        raiders = self.raiders(guild)
        crew = [id for id in raid.crew_ids(player) if "training" not in raiders.get(f"{guild}:{id}", {"training": 1})
                and self.live_levels_allowed(guild, target, id)]
        self.live_raids[str(guild)] = dict(id=secrets.token_hex(4), phase="prep", target=str(target), captain=user, starts_at=now + pvp.PREP_SECONDS,
                                           entry_minimum=raid.ENTRY_CREDITS, loss_fee=raid.LOSS_CREDITS,
                                           members=[dict(id=user, status="joined"), *(dict(id=id, status="invited") for id in crew)])
        return f"실시간 습격 준비 · {pvp.PREP_SECONDS // 60}분 뒤 PVP 전투장에서 시작합니다."

    def live_view(self, guild, user):
        """What one player sees of the live raid: everything is public except whose turn waits on whom."""
        live = self.live(guild)
        if not live:
            return None
        user = str(user)
        member = next((member for member in live["members"] if member["id"] == user), None)
        bear = self.state(guild, live["target"])
        name = lambda id: self.players.get(f"{guild}:{id}", {}).get("name") or raid.MODELS.get(self.players.get(f"{guild}:{id}", {}).get("model"), ("북극곰",))[0]
        view = dict(id=live["id"], me=user, phase=live["phase"], starts_at=live["starts_at"], server_time=time.time(), captain=name(live["captain"]),
                    entry_minimum=live.get("entry_minimum", 0), loss_fee=live.get("loss_fee", 0),
                    role="bear" if user == live["target"] else "crew" if member else None, status=member and member["status"],
                    members=[dict(member, name=name(member["id"]), model=mate.get("model"), tier=mate.get("raid_weapon", 0), style=mate.get("style"))
                             for member in live["members"] for mate in [self.players.get(f"{guild}:{member['id']}", {})]],
                    bear=bear["equipped"] or "wood", bear_pets=pets.companions(bear), pet_book=pets.book(), bear_name=switch_text(BEAR_NAMES, equipped_options(bear)["tasty"]) or "북극곰")
        if live["phase"] != "prep":
            fight, acting = live["fight"], pvp.actor(live)
            view.update(units=live["units"], hp=fight["hp"], max=fight["max"], buffs=fight["buffs"], guard=fight["guard"], turn=fight["turn"], conditions=fight.get("status"), pets=[one["pet"] for one in live["units"] if one["kind"] == "pet"],
                        power=[fight["ours"], fight["power"]], side=live["side"], actor=acting["id"], seq=live["seq"], log=live["log"][-12:],
                        deadline=pvp.due(live, lambda id: self.present(guild, live, id)) if live["phase"] == "fight" else None,
                        manual=acting["kind"] == "player" and self.present(guild, live, acting["id"]), targets=[one["id"] for one in pvp.targets(live)] if live["phase"] == "fight" else [],
                        individual=True, default_target=pvp.pick_target(live)["id"] if live["phase"] == "fight" else None,
                        won=live.get("won"), spots=live.get("spots"),
                        reward=live.get("rewards", {}).get(user) if live["phase"] == "done" else None)
        return view

    def use_timeout(self, guild, user, target):
        """Spend a raider's ticket. Returns whether the timeout gets past the target's shields."""
        player = deepcopy(self.state(guild, user))
        if "model" not in player or not player.get("items", {}).get("timeout", 0):
            raise ValueError("사용할 타임아웃권이 없습니다.")
        if "training" in player:
            raise ValueError(TRAINING)
        victim = deepcopy(self.state(guild, target))
        day = today()
        attempts = victim.get("timeout_daily", {})
        count = attempts.get("count", 0) if attempts.get("day") == day else 0
        if count >= raid.TIMEOUT_DAILY:
            raise ValueError("이 대상의 오늘 타임아웃권 사용 한도에 도달했습니다.")
        victim["timeout_daily"] = dict(day=day, count=count + 1)
        shielded = victim.get("items", {}).get("shield", 0) > 0
        player["items"]["timeout"] -= not (shielded and lucky(player, "timeout_back"))
        changes = {f"{guild}:{user}": player, f"{guild}:{target}": victim}
        if shielded:
            victim["items"]["shield"] -= not lucky(victim, "shield_keep")
            changes[f"{guild}:{target}"] = victim
        self.save(changes)
        return not shielded

    def refund_timeout(self, guild, user, target, day):
        player = deepcopy(self.state(guild, user))
        player["items"]["timeout"] += 1
        victim = deepcopy(self.state(guild, target))
        attempts = victim.get("timeout_daily", {})
        if attempts.get("day") == day and attempts["count"] > 0:
            attempts["count"] -= 1
        self.save({f"{guild}:{user}": player, f"{guild}:{target}": victim})

    def raid_act(self, guild, user, data, target=None):
        if data.get("action") in ("live_start", "live_join", "live_turn"):
            return self.live_act(guild, user, data, target)
        player = deepcopy(self.state(guild, user))
        action = data.get("action")

        spent = 0

        def spend(amount):
            nonlocal spent
            if action in ("shop_buy", "raid_gear") and data.get("pay") == "mileage":
                item = data.get("item")
                if action == "shop_buy" and isinstance(item, str) and item in raid.RESET_TICKETS:
                    raise ValueError("강화 초기화권은 토큰으로만 구매할 수 있습니다.")
                return outfits.pay_mileage(player, amount)
            if player["coins"] < amount:
                raise ValueError("토큰이 부족합니다.")
            spent += amount
            player["coins"] -= amount

        if action == "raid_pick":
            model = data.get("model")
            if "model" in player:
                raise ValueError("이미 캐릭터가 있습니다.")
            if not isinstance(model, str) or model not in raid.MODELS:
                raise ValueError("캐릭터를 선택하세요.")
            player["model"] = model
            message = f"{raid.MODELS[model][0]} 캐릭터를 만들었습니다."
        elif "model" not in player:
            raise ValueError("캐릭터가 있어야 습격에 참여할 수 있습니다.")
        elif "training" in player:
            raise ValueError(TRAINING)
        elif action in raid.GAME_ACTIONS:
            return self.act(guild, user, data, raider=True)
        elif action == "stat_up":
            message = raise_stat(player, data.get("stat"))
        elif action in outfits.ACTIONS:
            message = outfits.act(player, data, True, spend)
        elif action in tower.ACTIONS:
            message = tower.act(player, data, raid.power(player.get("stats", {}), "fish", raid.weapon_power(player)), xp_progress(player["xp"])[0], today(),
                                carving.stats(player))
        elif action in carving.ACTIONS:
            message = carving.act(player, data, spend, WEAPON_LEVELS, xp_progress(player["xp"])[0])
        elif action == "raid_train":
            plan = raid.training_plan(player)
            player["training"] = dict(until=time.time() + 60 * plan["minutes"], xp=plan["xp"], coins=plan["coins"],
                                      count=1 + lucky(player, "train_twice"))
            message = "훈련을 시작했습니다."
        elif action == "raid_ambush":
            place = data.get("place")
            if not isinstance(place, str) or place not in raid.PLACES:
                raise ValueError("매복할 곳을 선택하세요.")
            floor = data.get("floor") if place == "tower" else None
            if place == "tower" and (type(floor) is not int or not 1 <= floor <= player.get("tower", {}).get("floor", 0)):
                raise ValueError("빙하 탑은 이번 시즌에 클리어한 층에만 매복할 수 있습니다.")
            same_place = player.get("ambush") == place and player.get("ambush_floor") == floor
            can_pay = player.get("coins", 0) >= raid.ENTRY_CREDITS
            if same_place and (player.get("ambush_fee") == raid.LOSS_CREDITS or not can_pay):
                del player["ambush"]
                message = "매복을 취소했습니다."
            elif not can_pay:
                raise ValueError(f"매복을 설치하려면 크레딧이 최소 {raid.ENTRY_CREDITS} 필요합니다.")
            elif not raid.can_ambush(player, place):
                raise ValueError("이곳에 매복하기에는 능력이 부족합니다.")
            else:
                player["ambush"], player["ambush_floor"] = place, floor
                player["ambush_fee"] = raid.LOSS_CREDITS
                player["ambush_at"] = max(time.time() + raid.AMBUSH_SECONDS - perk(player, "ambush_time"), player.get("rest", 0))
                message = f"{raid.PLACES[place][0]}{f' {floor}층' if floor else ''}에 매복을 설치하고 있습니다."
        elif action == "raid_crew":
            crew, raiders = data.get("crew"), self.raiders(guild)
            if (not isinstance(crew, list) or len(crew) > raid.CREW_MAX or len(set(map(str, crew))) < len(crew)
                    or any(not isinstance(id, str) or id == str(user) or f"{guild}:{id}" not in raiders for id in crew)):
                raise ValueError(f"대장을 포함해 최대 {raid.RAID_MAX}명입니다. 동료는 최대 {raid.CREW_MAX}명까지 고르세요.")
            player["crew"] = crew
            message = f"크루원 {len(crew)}명" if crew else "크루를 비웠습니다."
        elif action in ("basic", "advanced", "weapon_reset"):
            weapon = player.setdefault("raid_forge", dict(FRESH_WEAPON))
            if action == "basic":
                message = trace(player, weapon, data.get("rate"), spend, "전투력", raid.FORGE_PRICE)
            elif action == "weapon_reset":
                message = reset_weapon_upgrade(player, weapon, data.get("item"))
            else:
                message = force(player, weapon, data.get("rank"), spend, raid.FORGE_PRICE,
                                kind=f"raid:{player.get('raid_weapon', 0)}", use_mark=data.get("use_mark") is True)
        elif action == "mend":
            restored = mend(player, player.get("raid_weapon", 0), data.get("piece"))
            spend(REPLACE_PRICE * raid.FORGE_PRICE)
            player["raid_forge"] = restored
            message = "성공 · 무기 복구 완료"
        elif action == "raid_gear":
            kind = data.get("kind")
            if not isinstance(kind, str) or kind not in raid.GEAR:
                raise ValueError("장비를 선택하세요.")
            tier = player.get(f"raid_{kind}", 0) + 1
            if tier >= len(raid.GEAR[kind]):
                raise ValueError("이미 최고 등급입니다.")
            name, price, _ = raid.GEAR[kind][tier]
            spend(price)
            player[f"raid_{kind}"] = tier
            message = f"{name} 구매 완료"
        elif action == "shop_buy":
            message = buy_item(player, raid.shop(), data.get("item"), spend)
        else:
            raise ValueError("지원하지 않는 행동입니다.")
        message += refund(player, data, spent)
        self.save({f"{guild}:{user}": player}, source=action, spends={f"{guild}:{user}": spent})
        return message
