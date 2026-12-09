"""펫: animals that fight beside the bear, drawn for 30 tokens.

A pet shares the bear's side: its options raise the bear's numbers, and from 에픽 up it also acts on its own after the
bear every turn with skills and passives the bear does not have. 유니크 adds tricks (shields, piercing, passing damage on),
레전더리 adds conditions on the foe (stun, freeze, burn, sleep, curse) and wards for the bear (three-hit ward, undeath).
Pets also go on dispatches that bring back tokens and 화공 토큰. Only the watched player keeps pets.
"""
import secrets
import time

import carving

GRADES = ("노말", "레어", "에픽", "유니크", "레전더리")
DRAW_PRICE = 30
ODDS = (6200, 2900, 780, 110, 10)  # out of 10,000: 레전더리 is one draw in 1,000
MAX_PETS = 300
DISPATCH_SLOTS = 3
DISPATCH_DAILY = {"coins": 600, "screen": 20}
RELEASE = (3, 6, 15, 40, 120)  # tokens back for letting a pet go, by grade
GEAR_ACTIONS = ("pet_gear_make", "pet_trace", "pet_option", "pet_option_apply", "pet_carve")
ACTIONS = ("pet_draw", "pet_equip", "pet_release", "pet_dispatch", "pet_claim", "pet_select_ability", "pet_select_option", *GEAR_ACTIONS)
LEGEND_PITY = 500
ABILITY_COST = {2: 40, 3: 80, 4: 120}
OPTION_SELECTION_COST = 30

# 300 kinds, each of one grade. An animal is drawn on one of seven bodies and comes in grades up to its own top one;
# its prefix says the grade and paints its fur. The 도감 groups kinds by animal.
ANIMALS = (("물범", "seal", 4), ("해달", "seal", 4), ("북극토끼", "hare", 4), ("흰올빼미", "owl", 4), ("퍼핀", "owl", 4),
           ("순록", "reindeer", 4), ("사향소", "reindeer", 4), ("북극늑대", "wolf", 4), ("북극여우", "wolf", 4), ("설표", "leopard", 4),
           ("레밍", "hare", 3), ("스라소니", "leopard", 3), ("바다코끼리", "seal", 3), ("흰족제비", "hare", 3),
           ("갈매기", "owl", 2), ("엘크", "reindeer", 2), ("펭귄", "penguin", 1), ("북극다람쥐", "hare", 1), ("흰멧새", "owl", 0))
PREFIXES = (
    ("하얀", "회색", "갈색", "얼룩", "크림", "은빛", "잿빛", "눈송이", "꼬마", "털복숭이", "졸린"),
    ("서리", "눈보라", "빙판", "고드름", "함박눈", "유빙", "설원", "얼음꽃"),
    ("오로라", "백야", "빙정", "극광", "혹한"),
    ("영구동토", "극야", "빙하왕국"),
)
LEGENDS = ("빙하의 심장 물범", "심해 군주 해달", "영원한 겨울 토끼", "별을 삼킨 올빼미", "서리 날개 퍼핀", "오로라 수호수 순록",
           "천둥 발굽 사향소", "극야의 군주 늑대", "얼음 왕관 여우", "만년설 여제 설표")  # one for each of the first ten animals
KINDS_PER_GRADE = (110, 90, 60, 30, 10)
FURS = ("#f4f6f8", "#9aa4ae", "#8a6a4a", "#d8d0c0", "#efe2c4", "#cfd8e2", "#6a7078", "#e8f4ff", "#f0e8e0", "#c8b8a8", "#b8c0d8",
        "#bfe6ff", "#8fb8e8", "#a8d8f0", "#d0f0ff", "#e8f8ff", "#9fd0e0", "#c0e0f8", "#f0d8f8",
        "#7fffd0", "#fff2b0", "#a0f0ff", "#c8a0ff", "#5a6a9a", "#3a4a8a", "#1a2a5a", "#7a5aff")


def catalog():
    kinds = {}
    for grade, prefixes in enumerate(PREFIXES):
        names = [(f"{prefix} {animal}", body, animal, i) for i, prefix in enumerate(prefixes) for animal, body, top in ANIMALS if top >= grade]
        for name, body, animal, i in names[:KINDS_PER_GRADE[grade]]:
            kinds[f"p{len(kinds)}"] = dict(name=name, body=body, animal=animal, grade=grade, fur=FURS[(sum(map(len, PREFIXES[:grade])) + i) % len(FURS)])
    for i, name in enumerate(LEGENDS):
        animal, body, _ = ANIMALS[i]
        kinds[f"p{len(kinds)}"] = dict(name=name, body=body, animal=animal, grade=4, fur=("#fff6d0", "#d0f8ff", "#ffffff", "#2a1a5a", "#ffe08a")[i % 5])
    return kinds


KINDS = catalog()
assert len(KINDS) == 300
# Completing an animal's page pays by the best grade that animal comes in: tokens, 화공 토큰 maximum (and as much now),
# and 지급력 (daily token bonus). An animal with a 레전더리 pays handsomely; one that stops at 레어 pays a token gesture.
DEX_REWARDS = (dict(coins=20), dict(coins=50), dict(coins=300, screen=2), dict(coins=1200, screen=6, score=1),
               dict(coins=6000, screen=20, score=4))
MAX_OUT = 2  # pets that go along at once

# 두 펫의 장비가 합쳐져 무적·무한 회복·관통 역전이 되지 않도록 전투에서만 제한한다.
COMBAT_CAPS = {"atk": 35, "def": 25, "hp": 25, "crit": 15, "critdmg": 35, "dodge": 10,
               "regen": 3, "pierce": 40, "pvp": 15, "boss": 25, "status": 10, "cd": 1, "first": 25, "cut": 10}
CARVING_CAPS = dict(speed=10, crit=10, weak=10, block=10, counter=10, life=30)
PVP_CAPS = {**COMBAT_CAPS, "atk": 5, "def": 5, "hp": 15, "crit": 5,
            "critdmg": 10, "dodge": 3, "regen": 1, "pierce": 15, "first": 10, "cut": 3,
            "pvp": 5, "status": 5, "cd": 0}
PVP_CARVING_CAPS = dict(speed=5, crit=5, weak=5, block=5, counter=5, life=15)


def dex_pages():
    pages = {}
    for id, entry in KINDS.items():
        pages.setdefault(entry["animal"], []).append(id)
    return pages


PAGES = dex_pages()
TOPS = {animal: top for animal, _, top in ANIMALS}


def seen(player):
    """Every kind this player has ever owned, released ones too."""
    return set(player.get("dex", [])) | {pet["species"] for pet in player.get("pets", []) if pet["species"] in KINDS}


def record(player, drawn, screen):
    """Note new kinds in the 도감 and pay for every animal page this completes. Returns the new kinds and the pages done."""
    before = seen(player)
    new = [pet["species"] for pet in drawn if pet["species"] not in before]
    player["dex"] = sorted(before | set(new), key=lambda id: int(id[1:]))
    done = player.setdefault("dex_done", [])
    finished = []
    for animal, ids in PAGES.items():
        if animal not in done and set(ids) <= set(player["dex"]):
            done.append(animal)
            prize = DEX_REWARDS[TOPS[animal]]
            player["coins"] += prize["coins"]
            player["screen_bonus"] = player.get("screen_bonus", 0) + prize.get("screen", 0)
            if prize.get("screen"):
                screen(prize["screen"])
            player["dex_score"] = player.get("dex_score", 0) + prize.get("score", 0)
            finished.append(animal)
    return new, finished


def companions(player):
    """The pets going along (up to two). Older saves keep one id instead of a list."""
    ids = player.get("pet")
    ids = [ids] if isinstance(ids, str) else ids or []
    return [pet for id in ids for pet in player.get("pets", []) if pet["id"] == id]


def out_ids(player):
    return [pet["id"] for pet in companions(player)]
def kind(pet):
    """A pet's kind. Saves from before the catalog name a body: they read as that body's first kind of the grade."""
    found = KINDS.get(pet["species"])
    return found or next(entry for entry in KINDS.values() if entry["body"] == pet["species"] and entry["grade"] == pet["grade"])


def pet_name(pet):
    return f"{GRADES[pet['grade']]} {kind(pet)['name']}"


# ----- Pet gear: three pieces a pet wears, raised with 북펫의 흔적 and given a potential. -----
GEAR = {"claw": ("발톱", "atk"), "armor": ("갑주", "def"), "charm": ("방울", "hp")}  # piece: name, the option its power feeds
GEAR_PRICE = 40
TRACE_TRIES = 10  # 북펫의 흔적: ten tries a piece, failures use one up too; no 북타포스
TRACES = {100: (1, 6), 60: (2, 9), 30: (4, 14), 10: (8, 22)}  # success %: (gear power, tokens)
GEAR_RATE = .4  # each point of gear power is this many % of its option
POTENTIALS = ("레어", "에픽", "유니크", "레전더리")
POTENTIAL_PRICE = (20, 40, 80, 160)
PROMOTE = (800, 300, 100, 0)  # out of 10,000 per roll
# id: name, unit, (low, high) by potential grade, weight, lowest grade it rolls at. Weight 0 rows are 잡옵 at the junk weight.
LINES_POOL = {
    # 잡옵: plenty of them, they do nothing in a fight.
    "fluff": ("털 윤기", "%", ((1, 3), (2, 5), (3, 7), (5, 10)), 0, 0),
    "wag": ("꼬리 흔들기 속도", "%", ((1, 3), (2, 5), (3, 7), (5, 10)), 0, 0),
    "nap": ("낮잠 시간", "분", ((1, 5), (3, 8), (5, 12), (8, 20)), 0, 0),
    "cute": ("귀여움", "", ((1, 2), (1, 3), (2, 4), (3, 6)), 0, 0),
    "paw": ("발자국 크기", "%", ((1, 3), (2, 4), (3, 6), (4, 8)), 0, 0),
    "snack": ("간식 기억력", "%", ((1, 3), (2, 5), (3, 7), (5, 10)), 0, 0),
    "purr": ("골골송 음량", "dB", ((1, 2), (1, 3), (2, 4), (3, 5)), 0, 0),
    "snow": ("눈 위 미끄럼 거리", "cm", ((5, 20), (10, 30), (20, 50), (30, 80)), 0, 0),
    "fetch": ("공 물어오기 속도", "%", ((1, 3), (2, 4), (3, 6), (4, 8)), 0, 0),
    "sniff": ("냄새 맡기", "", ((1, 2), (1, 3), (2, 4), (3, 5)), 0, 0),
    # 유효옵
    "atk": ("공격력", "%", ((1, 2), (2, 3), (3, 5), (4, 7)), 6, 0),
    "def": ("방어력", "%", ((1, 2), (2, 3), (3, 5), (4, 7)), 6, 0),
    "hp": ("체력", "%", ((1, 2), (2, 4), (3, 6), (5, 8)), 6, 0),
    "crit": ("치명타 확률", "%p", ((1, 1), (1, 2), (2, 3), (3, 4)), 5, 0),
    "critdmg": ("치명타 피해", "%", ((2, 4), (3, 6), (5, 9), (7, 12)), 5, 0),
    "dodge": ("회피", "%p", ((1, 1), (1, 1), (1, 2), (2, 3)), 4, 1),
    "regen": ("턴마다 회복", "%", ((1, 1), (1, 1), (1, 2), (1, 2)), 3, 1),
    "pierce": ("방어 관통", "%", ((1, 3), (2, 4), (3, 6), (5, 9)), 4, 1),
    "loot": ("파견 보상", "%", ((2, 4), (3, 6), (5, 10), (8, 15)), 5, 0),
    "haste": ("파견 시간 단축", "%", ((1, 2), (2, 3), (3, 5), (5, 8)), 4, 0),
    # 좋은 옵션: 유니크부터, 드물게
    "pvp": ("PVP 피해", "%", (None, None, (4, 7), (7, 12)), 2, 2),
    "boss": ("보스 피해", "%", (None, None, (5, 8), (8, 14)), 2, 2),
    "status": ("상태이상 확률", "%p", (None, None, (3, 5), (5, 8)), 1, 2),
    "first": ("첫 턴 피해", "%", (None, None, (10, 20), (20, 35)), 2, 2),
    "cut": ("받는 피해 감소", "%", (None, None, (2, 4), (4, 7)), 1, 2),
    "cd": ("펫 스킬 대기 감소", "턴", (None, None, (1, 1), (1, 1)), 1, 3),
    "rush": ("파견 시간 대폭 단축", "%", (None, None, (8, 12), (12, 20)), 1, 2),
}
JUNK_WEIGHT = 7
GOOD = {"pvp", "boss", "status", "first", "cut", "cd", "rush"}


def roll_potential(grade):
    if secrets.randbelow(10000) < PROMOTE[grade]:
        grade += 1
    pool = [id for id, (_, _, ranges, weight, lowest) in LINES_POOL.items() if grade >= lowest and ranges[grade]
            for _ in range(weight or JUNK_WEIGHT)]
    lines = []
    for _ in range(3):
        id = secrets.choice(pool)
        low, high = LINES_POOL[id][2][grade]
        lines.append([id, low + secrets.randbelow(high - low + 1)])
    return dict(grade=grade, lines=lines)


def gear_mods(pet):
    """Gear power feeds each piece's option; potential lines add their own numbers."""
    totals = {}
    for piece, gear in pet.get("gear", {}).items():
        option = GEAR[piece][1]
        totals[option] = totals.get(option, 0) + gear["bonus"] * GEAR_RATE
        for id, value in gear.get("potential", {}).get("lines", []):
            if id in LINES_POOL and LINES_POOL[id][3]:
                totals[id] = totals.get(id, 0) + value
    return totals


def gear_act(player, pet, data, spend):
    action, piece = data["action"], data.get("piece")
    if piece not in GEAR:
        raise ValueError("장비 부위를 선택하세요.")
    gear = pet.setdefault("gear", {}).get(piece)
    label = f"{kind(pet)['name']} {GEAR[piece][0]}"
    if action == "pet_gear_make":
        if gear:
            raise ValueError("이미 만든 장비입니다.")
        spend(GEAR_PRICE)
        pet["gear"][piece] = dict(used=0, bonus=0, potential=dict(grade=0, lines=[]))
        return f"{label} 제작"
    if not gear:
        raise ValueError("장비를 먼저 만드세요.")
    if action == "pet_trace":
        rate = data.get("rate")
        if gear["used"] >= TRACE_TRIES or type(rate) is not int or rate not in TRACES:
            raise ValueError("북펫의 흔적 조건을 확인하세요.")
        bonus, price = TRACES[rate]
        spend(price)
        gear["used"] += 1
        if secrets.randbelow(100) >= rate:
            return f"{label} 북펫의 흔적 실패 · 남은 횟수 {TRACE_TRIES - gear['used']}"
        gear["bonus"] += bonus
        return f"{label} 북펫의 흔적 성공 · 장비 전투력 +{bonus}"
    if action == "pet_carve":
        # 세공: 발톱 and 방울 take weapon carvings, 갑주 armour ones; the pet's grade sets how high they roll.
        allowed = carving.ARMOR_STATS if piece == "armor" else carving.WEAPON_STATS
        return f"{label} " + carving.carve(gear.setdefault("carves", [None, None]), data.get("slot"), data.get("stat"),
                                           carving.PET_LEVELS[pet["grade"]], allowed, spend)
    if action == "pet_option":
        spend(POTENTIAL_PRICE[gear["potential"]["grade"]])
        gear["candidate"] = roll_potential(gear["potential"]["grade"])
        return f"{label} 잠재능력 3줄을 뽑았습니다."
    candidate = gear.pop("candidate", None)
    if not candidate:
        raise ValueError("선택할 새 잠재능력이 없습니다.")
    if data.get("keep"):
        return "기존 잠재능력 유지"
    gear["potential"] = candidate
    return f"{label} 새 잠재능력 적용 · {POTENTIALS[candidate['grade']]}"

# id: name, unit, best roll by grade. A roll lands between half the best and the best.
OPTIONS = {
    "atk": ("공격력", "%", (4, 7, 10, 14, 20)),
    "def": ("방어력", "%", (4, 7, 10, 14, 20)),
    "hp": ("체력", "%", (5, 8, 12, 16, 22)),
    "crit": ("치명타 확률", "%p", (3, 5, 7, 9, 12)),
    "critdmg": ("치명타 피해", "%", (10, 16, 22, 30, 40)),
    "dodge": ("회피", "%p", (2, 3, 5, 7, 9)),
    "regen": ("턴마다 회복", "%", (1, 2, 2, 3, 4)),
    "pierce": ("방어 관통", "%", (5, 8, 12, 16, 22)),
}
LINES = (1, 2, 2, 3, 3)
PET_HIT = (.4, .45, .5, .55, .6)  # the pet's own basic attack by grade
POWER = (10, 20, 40, 70, 110)

# tier 2 = 에픽 (attacks), 3 = 유니크 (tricks), 4 = 레전더리 (conditions and wards). Each grade adds one of its tier.
SKILLS = {
    "fury_claws": dict(name="연속 할퀴기", tier=2, cd=3, text="0.45배 피해를 3번"),
    "vital_strike": dict(name="급소 찌르기", tier=2, cd=3, text="1.5배 피해, 치명타 확률 +30%p"),
    "pounce": dict(name="도약 덮치기", tier=2, cd=4, text="1.8배 피해"),
    "frenzy_bite": dict(name="광란의 이빨", tier=2, cd=4, text="1.1배 피해, 적 체력이 낮을수록 최대 2.2배"),
    "ice_shield": dict(name="얼음 보호막", tier=3, cd=5, text="2턴 동안 북극곰이 받는 피해를 막는 보호막(최대 체력 30%)"),
    "pierce_strike": dict(name="관통 일격", tier=3, cd=3, text="방어·보호 효과를 무시하고 1.2배 피해"),
    "pain_link": dict(name="고통 전이", tier=3, cd=5, text="2턴 동안 북극곰이 받는 피해의 50%를 적에게 전이"),
    "hunter_mark": dict(name="사냥 표식", tier=3, cd=4, text="3턴 동안 적이 받는 피해 +25%"),
    "silence_howl": dict(name="침묵의 울음", tier=3, cd=5, text="2턴 동안 적이 스킬을 쓰지 못함"),
    "steal": dict(name="강탈", tier=3, cd=4, text="적의 이로운 효과를 빼앗아 북극곰에게 걸고 0.8배 피해"),
    "triple_ward": dict(name="삼중 방벽", tier=4, cd=6, text="피해 3회 무효. PVE 팀 대기 6턴 공유. PVP는 자신에게 2회 차단·개인 대기 6턴"),
    "thunder_stomp": dict(name="천둥 발구르기", tier=4, cd=7, text="0.8배 피해, 60% 확률로 3턴 기절(PVP·보스 1턴)"),
    "deep_freeze": dict(name="절대 영도", tier=4, cd=6, text="0.8배 피해와 빙결. 피격 시 50% 확률로 해제. PVP 행동 불가는 최대 1회"),
    "hellfire": dict(name="지옥불", tier=4, cd=5, text="1배 피해와 3턴 화상(매 턴 공격력의 15%)"),
    "lullaby": dict(name="자장가", tier=4, cd=7, text="피격 전까지 수면. PVP 행동 불가는 최대 1회"),
    "doom_brand": dict(name="저주의 낙인", tier=4, cd=4, text="저주 1중첩. 1중첩 공격력 −20%, 2중첩 받는 피해 +20%, 3중첩 즉사(PVP 최대 체력 25% 피해, 보스 남은 체력 5% 피해)"),
}
PASSIVES = {
    "hunter": dict(name="사냥 본능", tier=2, text="적 체력이 50% 이상이면 펫 피해 +25%"),
    "double": dict(name="연격", tier=2, text="펫 공격 뒤 25% 확률로 0.4배 추가 공격"),
    "keen": dict(name="약점 포착", tier=2, text="북극곰과 펫의 치명타 피해 +35%"),
    "bloodlust": dict(name="피 냄새", tier=2, text="적에게 해로운 효과가 있으면 펫 피해 +30%"),
    "ambush": dict(name="기습", tier=2, text="첫 턴 펫 피해 2배"),
    "decoy": dict(name="분신", tier=3, text="15% 확률로 북극곰 대신 공격을 맞고 흩어짐(피해 무효)"),
    "comeback": dict(name="역전", tier=3, text="북극곰 체력이 30% 이하면 펫 피해 2배"),
    "siphon": dict(name="흡수", tier=3, text="펫이 준 피해의 30%만큼 북극곰 회복"),
    "counter": dict(name="반격", tier=3, text="북극곰이 맞으면 25% 확률로 펫이 0.6배 반격"),
    "gambler": dict(name="도박사", tier=3, text="펫 피해가 0.3~2.2배로 무작위"),
    "oath": dict(name="불사의 서약", tier=4, text="쓰러지면 3턴 불사(PVP 2턴). 종료 시 쓰러짐. 전투당 1회"),
    "curse_claw": dict(name="저주 손톱", tier=4, text="펫 공격 시 20% 확률로 저주 1중첩"),
    "frost_claw": dict(name="서리 발톱", tier=4, text="펫 공격 시 15% 확률로 빙결"),
    "ember": dict(name="불씨", tier=4, text="펫 공격 시 30% 확률로 3턴 화상"),
    "dream": dict(name="몽환", tier=4, text="펫 공격 시 12% 확률로 수면"),
}
# Conditions shown on a side, with what they mean, for the client.
STATUS = {
    "stun": "기절: 행동 불가(PVP 최대 1회)", "freeze": "빙결: 행동 불가, 피격 시 50% 확률로 해제(PVP 최대 1회)", "sleep": "수면: 피격 전까지 행동 불가(PVP 최대 1회)",
    "burn": "화상: 매 턴 공격력 15% 피해", "curse": "저주: 1 공격력 −20%, 2 받는 피해 +20%, 3 즉사(PVP 최대 체력 25%, 보스 남은 체력 5% 피해)", "silence": "침묵: 스킬 봉인",
    "mark": "표식: 받는 피해 +25%", "shield": "보호막: 피해 흡수", "ward": "방벽: 피해를 막는 횟수", "link": "고통 전이: 받는 피해 50% 전이",
    "undead": "불사: 죽지 않지만 턴이 다하면 쓰러짐", "control_guard": "행동 불가 저항: 다음 차례의 행동을 보장",
}
DISABLES = ("stun", "freeze", "sleep")
# Dispatch spots: name, hours, pet power needed. Rewards grow with hours and the pet's grade.
SPOTS = {
    "floe": ("유빙 순찰", 1, 40), "cave": ("얼음 동굴 탐사", 2, 70), "ridge": ("설산 능선 정찰", 4, 100),
    "abyss": ("심해 해구 수색", 8, 140), "aurora": ("오로라 성지 순례", 12, 190),
}
DISPATCH_COINS, DISPATCH_SCREEN = 12, .5  # per hour for an 에픽 pet
DISPATCH_GRADE = (0, 0, 100, 160, 250)  # % of that by grade; 노말 and 레어 cannot go


def roll(chance):
    return secrets.randbelow(100) < chance


def draw_grade():
    pick = secrets.randbelow(10000)
    for grade, odds in enumerate(ODDS):
        pick -= odds
        if pick < 0:
            return grade
    return 0


def new_pet(grade=None):
    grade = draw_grade() if grade is None else grade
    choose = lambda pool, count: [pool.pop(secrets.randbelow(len(pool))) for _ in range(min(count, len(pool)))]
    options = {}
    for id in choose(list(OPTIONS), LINES[grade]):
        best = OPTIONS[id][2][grade]
        options[id] = best // 2 + secrets.randbelow(best - best // 2 + 1) if best > 1 else 1
    kit = lambda table: [choose([id for id, info in table.items() if info["tier"] == tier], 1)[0] for tier in range(2, grade + 1)]
    return dict(id=secrets.token_hex(4), species=secrets.choice([id for id, entry in KINDS.items() if entry["grade"] == grade]), grade=grade, options=options,
                skills=kit(SKILLS), passives=kit(PASSIVES))


def power(pet):
    gear = pet.get("gear", {}).values()
    return (POWER[pet["grade"]] + sum(pet["options"].values()) + 10 * (len(pet["skills"]) + len(pet["passives"]))
            + sum(piece["bonus"] for piece in gear) + sum(5 * piece["potential"]["grade"] for piece in gear))


def dispatch_reward(pet, spot):
    hours, rate = SPOTS[spot][1], DISPATCH_GRADE[pet["grade"]] / 100 * (1 + gear_mods(pet).get("loot", 0) / 100)
    return dict(coins=round(DISPATCH_COINS * hours * rate), screen=round(DISPATCH_SCREEN * hours * rate, 1))


def dispatch_hours(pet, spot):
    """Gear can cut a trip by up to half."""
    cut = gear_mods(pet)
    return SPOTS[spot][1] * (1 - min(50, cut.get("haste", 0) + cut.get("rush", 0)) / 100)


def act(player, data, spend, screen, day):
    """Draw, equip, release, dispatch or bring back. `screen` gets 화공 토큰 a dispatch brings back."""
    action, pets = data["action"], player.setdefault("pets", [])
    now = time.time()
    if action == "pet_draw":
        count = data.get("count")
        if type(count) is not int or count not in (1, 10):
            raise ValueError("1회 또는 10회 뽑기만 할 수 있습니다.")
        if len(pets) + count > MAX_PETS:
            raise ValueError(f"펫은 {MAX_PETS}마리까지 데리고 있을 수 있습니다. 놓아줄 펫을 정리하세요.")
        spend(DRAW_PRICE * count)
        drawn = []
        pity = player.get("pet_pity", 0)
        for _ in range(count):
            pet = new_pet(4) if pity + 1 >= LEGEND_PITY else new_pet()
            drawn.append(pet)
            pity = 0 if pet["grade"] == 4 else pity + 1
        player["pet_pity"] = pity
        player["pet_ability_points"] = player.get("pet_ability_points", 0) + count
        new, finished = record(player, drawn, screen)  # before they join the list, or nothing reads as new
        pets.extend(drawn)
        player["pet_draw"] = dict(id=secrets.token_hex(4), pets=[pet["id"] for pet in drawn], new=new, done=finished)
        best = max(drawn, key=lambda pet: pet["grade"])
        pages = f" · 도감 완성: {', '.join(finished)}" if finished else ""
        return f"펫 뽑기 · {pet_name(best)}{f' 외 {count - 1}마리' if count > 1 else ''}{f' · NEW {len(new)}' if new else ''}{pages}"
    pet = next((pet for pet in pets if pet["id"] == data.get("pet")), None)
    if pet is None:
        raise ValueError("펫을 선택하세요.")
    away = player.setdefault("dispatch", {}).get(pet["id"])
    name = pet_name(pet)
    if action in GEAR_ACTIONS:
        return gear_act(player, pet, data, spend)
    if action == "pet_equip":
        if away:
            raise ValueError("파견 중인 펫은 데려갈 수 없습니다.")
        out = out_ids(player)
        if pet["id"] in out:
            out.remove(pet["id"])
        elif len(out) >= MAX_OUT:
            raise ValueError(f"동행은 {MAX_OUT}마리까지입니다. 한 마리를 먼저 해제하세요.")
        else:
            out.append(pet["id"])
        player["pet"] = out
        return f"{name} {'동행' if pet['id'] in out else '동행 해제'}"
    if action == "pet_release":
        if away or pet["id"] in out_ids(player):
            raise ValueError("동행하거나 파견 중인 펫은 놓아줄 수 없습니다.")
        pets.remove(pet)
        player["coins"] += RELEASE[pet["grade"]]
        return f"{name}을(를) 놓아주었습니다 · 토큰 +{RELEASE[pet['grade']]}"
    if action == "pet_select_ability":
        group, choice = data.get("group"), data.get("ability")
        table = SKILLS if group == "skills" else PASSIVES if group == "passives" else {}
        if not isinstance(choice, str) or choice not in table:
            raise ValueError("교체할 펫 능력을 선택하세요.")
        tier = table[choice]["tier"]
        cost = ABILITY_COST[tier]
        current = pet[group]
        if tier > pet["grade"] or choice in current or not any(table[key]["tier"] == tier for key in current):
            raise ValueError("보유 펫의 같은 등급 능력만 교체할 수 있습니다.")
        if away or player.get("pet_ability_points", 0) < cost:
            raise ValueError("파견 중이거나 펫 교체 포인트가 부족합니다.")
        player["pet_ability_points"] -= cost
        pet[group] = [choice if table[key]["tier"] == tier else key for key in current]
        return f"{table[choice]['name']}으로 교체했습니다."
    if action == "pet_select_option":
        current, choice = data.get("current"), data.get("option")
        options = pet["options"]
        if not isinstance(current, str) or current not in options or not isinstance(choice, str) or choice not in OPTIONS or choice in options:
            raise ValueError("교체할 기본 옵션을 선택하세요.")
        if away or player.get("pet_ability_points", 0) < OPTION_SELECTION_COST:
            raise ValueError("파견 중이거나 펫 교체 포인트가 부족합니다.")
        old_max = OPTIONS[current][2][pet["grade"]]
        new_max = OPTIONS[choice][2][pet["grade"]]
        old_min, new_min = max(1, old_max // 2), max(1, new_max // 2)
        old_value = options.pop(current)
        options[choice] = min(new_max, new_min + round((old_value - old_min) * (new_max - new_min) / max(1, old_max - old_min)))
        player["pet_ability_points"] -= OPTION_SELECTION_COST
        return f"{OPTIONS[choice][0]} 옵션으로 교체했습니다."
    if action == "pet_dispatch":
        spot = data.get("spot")
        if spot not in SPOTS:
            raise ValueError("파견할 곳을 선택하세요.")
        if pet["grade"] < 2:
            raise ValueError("에픽 등급부터 파견할 수 있습니다.")
        if away or pet["id"] in out_ids(player):
            raise ValueError("동행하거나 이미 파견 중인 펫입니다.")
        if len(player["dispatch"]) >= DISPATCH_SLOTS:
            raise ValueError(f"파견 대기·진행 슬롯은 계정당 {DISPATCH_SLOTS}개입니다.")
        name_, hours, need = SPOTS[spot]
        if power(pet) < need:
            raise ValueError(f"{name_}에는 펫 전투력 {need} 이상이 필요합니다.")
        hours = dispatch_hours(pet, spot)
        player["dispatch"][pet["id"]] = dict(spot=spot, until=now + hours * 3600, limited=True)
        return f"{name} → {name_} 파견 ({hours:g}시간)"
    if action == "pet_claim":
        if not away or away["until"] > now:
            raise ValueError("아직 돌아오지 않았습니다.")
        prize = dispatch_reward(pet, away["spot"])
        if away.get("limited"):
            budget = player.get("dispatch_daily", {})
            if budget.get("day") != day:
                budget = player["dispatch_daily"] = dict(day=day, coins=0, screen=0)
            for kind, limit in DISPATCH_DAILY.items():
                prize[kind] = round(min(prize[kind], max(0, limit - budget[kind])), 1) if kind == "screen" else min(prize[kind], max(0, limit - budget[kind]))
                budget[kind] += prize[kind]
        del player["dispatch"][pet["id"]]
        player["coins"] += prize["coins"]
        screen(prize["screen"])
        return f"{name} 귀환 · 토큰 +{prize['coins']} · 화공 토큰 +{prize['screen']:g}"
    raise ValueError("지원하지 않는 행동입니다.")


def book():
    """Names and texts the client needs to show any pet, in any fight."""
    return dict(grades=GRADES, kinds=KINDS, gear=GEAR, traces={rate: list(prize) for rate, prize in TRACES.items()}, trace_tries=TRACE_TRIES, gear_price=GEAR_PRICE, gear_rate=GEAR_RATE,
                potentials=POTENTIALS, potential_price=POTENTIAL_PRICE, lines={id: [name, unit, id in GOOD, bool(weight)] for id, (name, unit, _, weight, _) in LINES_POOL.items()}, options={id: [name, unit] for id, (name, unit, _) in OPTIONS.items()}, status=STATUS,
                skills=SKILLS, passives=PASSIVES,
                combat_note="PVP 펫은 개인 체력과 차례를 가지며 북극곰 전투력과 펫 등급에 따라 전투력이 정해집니다. 옵션·세공·보호·회복·패시브는 해당 펫 자신에게 적용됩니다. PVP 펫 기본 공격 1배, 공격 스킬 계수 70%(연속 할퀴기 80%). PVE 펫 직접 공격 계수 35%. PVP는 11라운드부터 회복 효율이 감소해 20라운드에 0이 됩니다.",
                combat_caps=COMBAT_CAPS, pvp_caps=PVP_CAPS, carving_caps=CARVING_CAPS, pvp_carving_caps=PVP_CARVING_CAPS)


def view(player):
    pets = player.get("pets", [])
    return dict(list=[dict(pet, power=power(pet), pvp_options={key: min(value, PVP_CAPS[key])
                     for key, value in mods(pet).items() if key in PVP_CAPS}) for pet in pets], equipped=out_ids(player), max_out=MAX_OUT, dex=sorted(seen(player), key=lambda id: int(id[1:])),
                dex_done=player.get("dex_done", []), pages=[dict(animal=animal, top=TOPS[animal], kinds=ids, reward=DEX_REWARDS[TOPS[animal]])
                                                            for animal, ids in PAGES.items()], dispatch=player.get("dispatch", {}),
                dispatch_slots=DISPATCH_SLOTS, dispatch_daily_limit=DISPATCH_DAILY,
                pity=player.get("pet_pity", 0), pity_limit=LEGEND_PITY,
                ability_points=player.get("pet_ability_points", 0), ability_cost=ABILITY_COST, option_cost=OPTION_SELECTION_COST,
                draw=player.get("pet_draw"), price=DRAW_PRICE, odds=[odds / 100 for odds in ODDS], max=MAX_PETS, release=RELEASE, **book(),
                spots={id: dict(name=name, hours=hours, need=need, rewards=[dispatch_reward({"grade": grade}, id) for grade in range(5)])
                       for id, (name, hours, need) in SPOTS.items()})


# ----- In battle. Side 0 is the bear with the pet, side 1 the guardian or the raid crew. -----

def carved_stats(pet):
    """The carvings on a pet's gear, added to the bear's own."""
    totals = {}
    for gear in (pet or {}).get("gear", {}).values():
        carving.add(totals, gear.get("carves"))
    return totals


def mods(pet):
    """What the pet adds to the bear's numbers, by option id."""
    if not pet:
        return {}
    totals = dict(pet["options"])
    for id, value in gear_mods(pet).items():
        totals[id] = totals.get(id, 0) + value
    return totals


def team(fight):
    """The pets in a fight; fights saved before pairs hold one."""
    return fight.get("pets") or ([fight["pet"]] if fight.get("pet") else [])


def setup(fight, pet):
    """Put the pets (one, a list of up to two, or none) into a fresh fight: their numbers, cooldowns and both sides' conditions."""
    group = [dict(one, cd={}) for one in (pet if isinstance(pet, list) else [pet] if pet else [])]
    total = {}
    for one in group:
        for id, value in mods(one).items():
            total[id] = total.get(id, 0) + value
    caps = PVP_CAPS if fight.get("pvp") else COMBAT_CAPS
    total = {key: min(value, caps.get(key, value)) for key, value in total.items()}
    fight.update(pets=group, pet=group[0] if group else None, pet_slot=0, mods=total, status=[{}, {}], oath=False)
    carved = {}
    for one in group:
        carving.add(carved, [[id, value] for id, value in carved_stats(one).items()])
    carve_caps = PVP_CARVING_CAPS if fight.get("pvp") else CARVING_CAPS
    carved = {key: min(value, carve_caps[key]) for key, value in carved.items()}
    fight.setdefault("stats", [{}, {}])
    fight["stats"][0] = carving.add(dict(fight["stats"][0]), [[id, value] for id, value in carved.items()])
    fight["max"][0] = fight["hp"][0] = fight["max"][0] + carved.get("life", 0)
    hp = total.get("hp", 0)
    if hp:
        fight["max"][0] = fight["hp"][0] = round(fight["max"][0] * (1 + hp / 100))


def has(fight, passive):
    """Pet passives work for the whole team: either pet having one is enough."""
    return any(passive in one["passives"] for one in team(fight))


def attack(fight, side):
    """공격력: 50 at equal power, the scale burns are measured on."""
    ours, theirs = (fight["ours"], fight["power"]) if side == 0 else (fight["power"], fight["ours"])
    return 50 * (max(1, ours) / max(1, theirs)) ** .5


def disabled(fight, side):
    status = fight.get("status", [{}, {}])[side]
    return next((kind for kind in DISABLES if status.get(kind)), None)


def harmful(status):
    return any(status.get(kind) for kind in ("stun", "freeze", "sleep", "burn", "curse", "silence", "mark"))


def recovery(fight, side, amount):
    """PVP 11라운드부터 회복 효율이 10%p씩 감소해 20라운드에는 0이 된다."""
    if fight["hp"][side] <= 0:
        return 0
    scale = max(0, 1 - .1 * max(0, fight["turn"] - 9)) if fight.get("pvp") else 1
    return min(max(0, fight["max"][side] - fight["hp"][side]), max(0, round(amount * scale)))


def outgoing(fight, by, damage, crit_chance, crit_mult):
    """Pet options and curses on the attacking side. Returns damage, crit chance, crit multiplier."""
    status = fight.get("status", [{}, {}])[by]
    if by == 0:
        options = fight.get("mods", {})
        damage *= 1 + options.get("atk", 0) / 100
        crit_chance += options.get("crit", 0)
        crit_mult += options.get("critdmg", 0) / 100 + .35 * has(fight, "keen")
        damage *= 1 + (options.get("boss", 0) * fight.get("boss", False) + options.get("pvp", 0) * fight.get("pvp", False)
                       + options.get("first", 0) * (fight["turn"] == 0)) / 100
    if status.get("curse", 0) >= 1:
        damage *= .8
    return damage, crit_chance, crit_mult


def incoming(fight, by, damage, pierce):
    """Marks, curses, armour and the pet's defence on the side being hit."""
    foe = 1 - by
    status = fight.get("status", [{}, {}])[foe]
    damage *= 1.25 if status.get("mark") else 1
    damage *= 1.2 if status.get("curse", 0) >= 2 else 1
    cut = min(100, max(0, fight.get("mods", {}).get("pierce", 0))) / 100 if by == 0 else 0
    soften = lambda factor: factor + (1 - factor) * cut
    if not pierce:
        damage *= soften(.3) if fight["guard"][foe] else 1
        damage *= soften(.65) if fight["buffs"][foe].get("armor") else 1
        damage *= 1 - min(75, max(0, fight.get("mods", {}).get("def", 0))) / 100 if foe == 0 else 1
    damage *= 1 - min(30, fight.get("mods", {}).get("cut", 0)) / 100 if foe == 0 else 1
    return damage


def dodge_chance(fight, side):
    return fight.get("mods", {}).get("dodge", 0) if side == 0 else 0


def guard_hit(fight, by, damage, pierce, event):
    """Wards, decoys and shields on the side being hit. Returns the damage that gets through."""
    foe = 1 - by
    status = fight.get("status", [{}, {}])[foe]
    if pierce:
        return damage
    if status.get("ward"):
        status["ward"] -= 1
        if not status["ward"]:
            del status["ward"]
        event["warded"] = True
        return 0
    if foe == 0 and has(fight, "decoy") and roll(15):
        event["decoy"] = True
        return 0
    shield = status.get("shield")
    if shield:
        soaked = min(shield["hp"], damage)
        shield["hp"] -= soaked
        event["absorbed"] = soaked
        if shield["hp"] <= 0:
            del status["shield"]
        return damage - soaked
    return damage


def after_hit(fight, by, damage, event):
    """What landing a blow sets off: passing damage back, waking and thawing, undeath."""
    foe = 1 - by
    status = fight.get("status", [{}, {}])[foe]
    if damage > 0 and status.get("link"):
        event["linked"] = max(1, round(damage * .5))
        fight["hp"][by] -= event["linked"]
    if damage > 0 and status.pop("sleep", None):
        event["woke"] = True
    if damage > 0 and status.get("freeze") and roll(50):
        del status["freeze"]
        event["thawed"] = True
    hold(fight, foe, event)
    hold(fight, by, event)


def hold(fight, side, event):
    """불사: a fallen side stays at 1 until its turns run out. The pet's oath starts it once a fight."""
    status = fight.get("status", [{}, {}])[side]
    if fight["hp"][side] > 0:
        return
    if status.get("undead"):
        fight["hp"][side] = 1
    elif side == 0 and has(fight, "oath") and not fight.get("oath"):
        fight["oath"] = True
        status["undead"] = 2 if fight.get("pvp") else 3
        fight["hp"][0] = 1
        event["undead"] = True


def inflict(fight, kind, events, boss=False):
    """Put a condition on the foe (side 1)."""
    status = fight["status"][1]
    if fight.get("pvp") and kind in DISABLES and (disabled(fight, 1) or status.get("control_guard")):
        return
    if kind == "stun":
        status["stun"] = 1 if boss or fight.get("pvp") else 3
    elif kind in ("freeze", "sleep"):
        status[kind] = True
    elif kind == "burn":
        status["burn"] = dict(turns=3, dmg=max(1, round(attack(fight, 0) * .15)))
    elif kind == "curse":
        status["curse"] = status.get("curse", 0) + 1
        if status["curse"] >= 3:
            del status["curse"]
            # 저주사: instant death, except a boss loses 5% of the health it has left.
            loss = (min(fight["hp"][1], max(1, round(fight["max"][1] * .25))) if fight.get("pvp")
                    else max(1, round(fight["hp"][1] * .05)) if boss else fight["hp"][1])
            fight["hp"][1] -= loss
            events.append(dict(by=0, pet=True, slot=fight.get("pet_slot", 0), skill="doom", dmg=loss, hp=list(fight["hp"])))
            return
    events.append(dict(by=0, pet=True, slot=fight.get("pet_slot", 0), skill=f"inflict_{kind}", status=kind, hp=list(fight["hp"])))


def pet_hit(fight, mult, events, skill, hit, crit=0, pierce=False):
    """One blow from the pet, with its passives."""
    pet = fight["pet"]
    own = pet["passives"]
    hp, most = fight["hp"][1], fight["max"][1]
    # 펫 두 마리는 별도 행동을 얻으므로 PVP 기여도를 제한한다. 등급별 성장은 유지한다.
    mult *= ((1 if skill == "pet_strike" else .8 if skill == "fury_claws" else .7)
             if fight.get("pvp_individual") else .25 if fight.get("pvp") else .35)
    mult *= 1.25 if "hunter" in own and hp >= most * .5 else 1
    mult *= 1.3 if "bloodlust" in own and harmful(fight["status"][1]) else 1
    mult *= 2 if "ambush" in own and fight["turn"] == 0 else 1
    mult *= 2 if "comeback" in own and fight["hp"][0] <= fight["max"][0] * .3 else 1
    mult *= (30 + secrets.randbelow(191)) / 100 if "gambler" in own else 1
    damage = hit(fight, 0, mult, events, skill, pierce=pierce, crit=crit, pet=True)
    if damage and "siphon" in own:
        gained = recovery(fight, 0, damage * .3)
        if gained > 0:
            fight["hp"][0] += gained
            events.append(dict(by=0, pet=True, slot=fight.get("pet_slot", 0), skill="siphon", heal=gained, hp=list(fight["hp"])))
    boss = fight.get("boss", False)
    for passive, chance, kind in (("curse_claw", 20, "curse"), ("frost_claw", 15, "freeze"), ("ember", 30, "burn"), ("dream", 12, "sleep")):
        if damage and fight["hp"][1] > 0 and passive in own and roll(chance + fight["mods"].get("status", 0)):
            inflict(fight, kind, events, boss)
    return damage


def choose(fight):
    """The pet's pick: guard the bear when it is hurt, lock the foe down, mark it, then hit hardest."""
    pet, ours, theirs = fight["pet"], fight["status"][0], fight["status"][1]
    ready = lambda id: (id in pet["skills"] and not pet["cd"].get(id)
                        and (id != "triple_ward" or fight["turn"] >= fight.get("ward_ready", 0)))
    hp = fight["hp"][0] / fight["max"][0]
    foe_buffs = any(fight["buffs"][1].values())
    wants = [("triple_ward", not ours.get("ward") and hp < .8), ("ice_shield", not ours.get("shield") and hp < .6),
             ("pain_link", not ours.get("link") and (fight["buffs"][1].get("rage") or fight.get("charging"))),
             ("thunder_stomp", not disabled(fight, 1)), ("deep_freeze", not disabled(fight, 1)), ("lullaby", not disabled(fight, 1) and hp < .7),
             ("doom_brand", True), ("hellfire", not theirs.get("burn")), ("steal", foe_buffs), ("silence_howl", not theirs.get("silence")),
             ("hunter_mark", not theirs.get("mark")), ("pounce", True), ("vital_strike", True), ("frenzy_bite", True), ("fury_claws", True), ("pierce_strike", True)]
    return next((id for id, good in wants if good and ready(id)), "pet_strike")


def turn(fight, events, hit):
    """Each pet moves after the bear, in order. `hit` is tower.hit."""
    for slot, pet in enumerate(team(fight)):
        fight["pet"], fight["pet_slot"] = pet, slot
        move(fight, events, hit)
    fight["pet_slot"] = 0


def move(fight, events, hit):
    """One pet's move: fight["pet"] is the one moving."""
    pet = fight.get("pet")
    if not pet or fight["hp"][1] <= 0 or fight["hp"][0] <= 0:
        return
    # 개인전에서는 사람과 동일하게, 현재 대기 중인 기술을 이번 차례에 바로 재사용하지 않는다.
    skill = choose(fight) if fight.get("pvp_individual") else None
    pet["cd"] = {id: left - 1 for id, left in pet["cd"].items() if left > 1}
    if skill is None:
        skill = choose(fight)
    grade, ours, theirs = pet["grade"], fight["status"][0], fight["status"][1]
    base = 1 if fight.get("pvp_individual") else PET_HIT[grade]
    boss = fight.get("boss", False)
    if skill == "pet_strike":
        pet_hit(fight, base, events, skill, hit)
    elif skill == "fury_claws":
        for _ in range(3):
            if fight["hp"][1] > 0:
                pet_hit(fight, .45, events, skill, hit)
    elif skill == "vital_strike":
        pet_hit(fight, 1.5, events, skill, hit, crit=30)
    elif skill == "pounce":
        pet_hit(fight, 1.8, events, skill, hit)
    elif skill == "frenzy_bite":
        pet_hit(fight, 1.1 * (2 - fight["hp"][1] / fight["max"][1]), events, skill, hit)
    elif skill == "pierce_strike":
        pet_hit(fight, 1.2, events, skill, hit, pierce=True)
    elif skill in ("ice_shield", "triple_ward", "pain_link"):
        if skill == "ice_shield":
            ours["shield"] = dict(hp=round(fight["max"][0] * .3), turns=2)
        elif skill == "triple_ward":
            ours["ward"] = 2 if fight.get("pvp") else 3
            fight["ward_ready"] = fight["turn"] + SKILLS[skill]["cd"]
        else:
            ours["link"] = 2
        events.append(dict(by=0, pet=True, slot=fight.get("pet_slot", 0), skill=skill, buff=skill, hp=list(fight["hp"])))
    elif skill in ("hunter_mark", "silence_howl"):
        theirs["mark" if skill == "hunter_mark" else "silence"] = 3 if skill == "hunter_mark" else 2
        events.append(dict(by=0, pet=True, slot=fight.get("pet_slot", 0), skill=skill, status="mark" if skill == "hunter_mark" else "silence", hp=list(fight["hp"])))
    elif skill == "steal":
        taken = {buff: left for buff, left in fight["buffs"][1].items() if left}
        fight["buffs"][1] = {}
        fight["buffs"][0].update(taken)
        events.append(dict(by=0, pet=True, slot=fight.get("pet_slot", 0), skill=skill, dispelled=list(taken), hp=list(fight["hp"])))
        pet_hit(fight, .8, events, skill, hit)
    else:
        mult = {"thunder_stomp": .8, "deep_freeze": .8, "hellfire": 1, "doom_brand": .6}.get(skill, 0)
        if mult:
            pet_hit(fight, mult, events, skill, hit)
        landed = fight["hp"][1] > 0
        if landed and skill == "thunder_stomp" and roll(60 + fight["mods"].get("status", 0)):
            inflict(fight, "stun", events, boss)
        elif landed and skill in ("deep_freeze", "hellfire", "lullaby", "doom_brand"):
            inflict(fight, {"deep_freeze": "freeze", "hellfire": "burn", "lullaby": "sleep", "doom_brand": "curse"}[skill], events, boss)
    if skill in SKILLS:
        pet["cd"][skill] = max(1, SKILLS[skill]["cd"] - fight["mods"].get("cd", 0))
    if skill != "steal" and fight["hp"][1] > 0 and "double" in pet["passives"] and roll(25):
        pet_hit(fight, .4, events, "double", hit)


def counter(fight, events, hit):
    """반격: the pet answers a blow on the bear."""
    for slot, pet in enumerate(team(fight)):
        if "counter" in pet["passives"] and fight["hp"][1] > 0 and roll(25):
            fight["pet"], fight["pet_slot"] = pet, slot
            pet_hit(fight, .6, events, "counter", hit)
            fight["pet_slot"] = 0
            return


def skip(fight, side, events):
    """Whether a side loses its move to a condition; adds the event."""
    kind = disabled(fight, side)
    if kind:
        events.append(dict(by=side, skill=f"skip_{kind}", status=kind, hp=list(fight["hp"])))
        if fight.get("pvp"):
            del fight["status"][side][kind]
            fight["status"][side]["control_guard"] = 2
    return bool(kind)


def silenced(fight, side):
    return bool(fight.get("status", [{}, {}])[side].get("silence"))


def tick(fight, events):
    """End of a round: burns hurt, conditions and wards count down, undeath runs out."""
    if "status" not in fight:
        return
    foe = fight["status"][1]
    burn = foe.get("burn")
    if burn and min(fight["hp"]) > 0:
        fight["hp"][1] -= burn["dmg"]
        events.append(dict(by=0, pet=True, slot=fight.get("pet_slot", 0), skill="burn_tick", dmg=burn["dmg"], hp=list(fight["hp"])))
        burn["turns"] -= 1
        if burn["turns"] <= 0:
            del foe["burn"]
    for status in fight["status"]:
        for kind in ("stun", "silence", "mark", "link", "control_guard"):
            if status.get(kind):
                status[kind] -= 1
                if not status[kind]:
                    del status[kind]
        if status.get("shield"):
            status["shield"]["turns"] -= 1
            if status["shield"]["turns"] <= 0:
                del status["shield"]
    ours = fight["status"][0]
    if ours.get("undead") and fight["hp"][1] > 0:
        ours["undead"] -= 1
        if not ours["undead"]:
            del ours["undead"]
            fight["hp"][0] = 0
            events.append(dict(by=1, skill="undead_end", hp=list(fight["hp"])))
