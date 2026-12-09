"""북곰습격 catalogue: raider characters, gear and odds."""
from fishing_world import STAGES
from outfits import perk

# id: name, weight when several raiders wait in one place. Any number of users can play the same one. Add a row here and a builder in activity/raiders.js for one more.
MODELS = {
    "penguin": ("펭귄 해적", 40),
    "walrus": ("바다코끼리 전사", 25),
    "fox": ("북극여우 닌자", 35),
}
# name, price, bonus: battle power for weapons, % more training reward for the other two
GEAR = {
    "weapon": (("나무 몽둥이", 0, 2), ("고드름 단검", 40, 4), ("고래뼈 작살", 150, 10), ("빙하 망치", 400, 20)),
    "tool": (("맨몸 운동", 0, 0), ("얼음 아령", 225, 5), ("고래뼈 샌드백", 900, 7.5), ("빙하 바벨", 3000, 10)),
    "ground": (("빈 얼음판", 0, 0), ("눈벽 연무장", 450, 5), ("빙굴 체육관", 1800, 7.5), ("북극 투기장", 6000, 10)),
}
# id: name, price, description. The three named after a minigame are spent in its next raid, won or lost.
RESET_TICKETS = {
    "reset_a": ("강화 초기화권 A", 50_000, "북곰의 흔적과 북타포스를 모두 초기화"),
    "reset_b": ("강화 초기화권 B", 80_000, "북곰의 흔적만 초기화 · 북타포스 유지"),
}
ITEMS = {
    **RESET_TICKETS,
    "timeout": ("타임아웃권", 1000, "감시 대상에게 1분 적용 · 대상당 하루 3회, 최대 3분까지 누적"),
    "fish": ("엉킨 그물", 30, "낚시 습격에서 이기면 봉쇄 30분 추가, 져도 사라짐"),
    "dice": ("금 간 주사위", 30, "주사위 습격에서 이기면 봉쇄 30분 추가, 져도 사라짐"),
    "memory": ("안개 구슬", 30, "기억력 습격에서 이기면 봉쇄 30분 추가, 져도 사라짐"),
}
TARGET_ITEMS = {
    **RESET_TICKETS,
    "shield": ("타임아웃 방어권", 1000, "타임아웃권이 쓰이면 즉시 자동 사용되어 1분을 막음"),
    "escort": ("호위권", 200, "다음 습격 1회를 자동으로 막음"),
    "unlock": ("봉쇄 해제", 300, "습격으로 봉쇄된 미니게임을 바로 모두 해제"),
}
DISABLED_GAMES = ("dice", "memory")  # Cannot be played or ambushed. Empty this to bring them back.
GAME_STATS = {"fish": "str", "dice": "luk", "memory": "int"}
# Per-player minigame rewards are about one third of the bear's, for crews of up to three.
GAME_COINS, GAME_XP, MAX_STAKE = 33, 33, 2
GAME_ACTIONS = ("fish_start", "fish_hook", "fish_finish", "fish_travel", "fish_sell", "fish_sell_all", "rod_upgrade",
                "memory_start", "memory_finish", "dice")
START_ACTIONS = {"fish_start": "fish", "dice": "dice", "memory_start": "memory", "tower_fight": "tower"}
GAME_NAMES = {"fish": "낚시", "dice": "주사위", "memory": "기억력", "tower": "빙하 탑", "live": "실시간 습격"}
# Where a raider can wait: name, what it takes (a stat, or the combat power recommended there), how much of it.
# Every fishing spot is open; below its recommended power the duel leans against the raider (see BIAS).
# The tower takes a floor the raider has cleared this season.
PLACES = {
    "dice": ("주사위", "luk", 5), "memory": ("기억력", "int", 5),
    **{f"fish{i}": (f"낚시 · {STAGES[i][0]}", "power", need)
       for i, need in enumerate((5, 10, 20, 30, 40, 50, 60, 70, 85, 100))},
    "tower": ("빙하 탑", "floor", 1),
}
# Duel power (%) for (crew stronger than the bear, crew at the recommended power or above).
BIAS = {(True, True): ("유리", 120), (True, False): ("약 유리", 108), (False, True): ("불리", 90), (False, False): ("강 불리", 75)}
RAID_MAX = 3  # 대장을 포함한 습격자 총인원
CREW_MAX, CAPTAIN_SHARE, CREW_SHARE = RAID_MAX - 1, 70, 15
# Combat power each 북타포스 rank adds, by rank: the high ranks are worth much more.
FORCE_POWER = (3,) * 10 + (4,) * 5 + (6,) * 5 + (9,) * 5 + (13,) * 5
FORGE_PRICE = 1  # Each crew member pays to enhance their own weapon.
DUEL_SECONDS = 10
CHANCE = 12
LOCK_SECONDS = 30 * 60
AMBUSH_SECONDS = 60  # From choosing a place until raids can happen there.
REST_SECONDS = 10 * 60  # After a raid, before the same raider can raid again.
TIMEOUT_DAILY = 3
TIMEOUT_STACK_MINUTES = 3
TRAIN_MINUTES = (720, 690, 660, 630)  # by tool tier
TRAIN_REWARD = (165, 100)  # xp, coins
TRAIN_LEVEL_EVERY, TRAIN_LEVEL_BONUS, TRAIN_LEVEL_MAX = 3, 5, 10  # sessions per level, % per level
RAID_REWARDS = {True: (60, 60), False: (0, 0)}
ENTRY_CREDITS = 30
LOSS_CREDITS = (3 * ENTRY_CREDITS + 1) // 2


def fish_value(value, raider):
    return max(1, value * GAME_COINS // 100) if raider else value


def power(stats, game, gear):
    return 1 + stats.get(GAME_STATS[game], 0) + gear


def bonus(player, kind):
    return GEAR[kind][player.get(f"raid_{kind}", 0)][2]


def forged(weapon):
    return weapon.get("bonus", 0) + sum(FORCE_POWER[:weapon.get("rank", 0)])


def team_power(captain, crew):
    """A solo captain uses their full power. In a crew, each member contributes 15%."""
    crew = crew[:CREW_MAX]
    if not crew:
        return captain
    return max(1, round((captain * CAPTAIN_SHARE + sum(crew) * CREW_SHARE) / 100))


def crew_ids(player):
    """예전 저장 파일에 동료 3명이 있어도 현재 제한인 2명까지만 참가한다."""
    return player.get("crew", [])[:CREW_MAX]


def bias(player, crew, bear, need):
    """Label and duel power (%) for a crew of power `crew` against a bear of power `bear` where `need` is recommended."""
    return BIAS[crew > bear, crew >= need - perk(player, "place")]


def weapon_parts(player):
    return bonus(player, "weapon"), forged(player.get("raid_forge", {}))


def weapon_power(player):
    return sum(weapon_parts(player))


def open_stats():
    return [stat for game, stat in GAME_STATS.items() if game not in DISABLED_GAMES]


def shop():
    return {item: row for item, row in ITEMS.items() if item not in DISABLED_GAMES}


def can_ambush(player, place):
    if place in DISABLED_GAMES:
        return False
    _, kind, need = PLACES[place]
    if kind == "power":
        return True
    if kind == "floor":
        return player.get("tower", {}).get("floor", 0) >= need
    stats = player.get("stats", {})
    return (power(stats, "fish", weapon_power(player)) if kind == "power" else stats.get(kind, 0)) >= need - perk(player, "place")


def duel(ours, theirs):
    """Taps to fill the gauge and the share of it (%) lost every second."""
    ratio = (theirs + 9) / (ours + 9)  # Keeps a few points from deciding a fight between beginners.
    return round(min(60, max(14, 24 * ratio))), min(34, max(5, 9 * ratio))


def training_plan(player):
    level = min(TRAIN_LEVEL_MAX, 1 + player.get("trained", 0) // TRAIN_LEVEL_EVERY)
    rate = 100 + (level - 1) * TRAIN_LEVEL_BONUS
    # Use tenths of a percent to retain the half-percent gear bonuses and round only at payout.
    tool_rate = 1_000 + int(bonus(player, "tool") * 10)
    ground_rate = 1_000 + int(bonus(player, "ground") * 10)
    xp, coins = (reward * (rate + perk(player, key)) * tool_rate * ground_rate // 100_000_000
                 for reward, key in zip(TRAIN_REWARD, ("train_xp", "train_coins")))
    minutes = TRAIN_MINUTES[player.get("raid_tool", 0)] - perk(player, "train_time")
    return dict(level=level, xp=xp, coins=coins, minutes=minutes)
