"""Fishing catalogue, rod odds and weapon potential rules."""
import secrets
from collections import Counter
import raid
from fishing_world import stage_catalog


GRADES = ("노말", "레어", "에픽", "유니크", "레전더리")
# name, price, odds per grade, difficulty easing in %p
RODS = (
    ("삼끈 이빨 낚싯대", 0, (74.5, 23.4, 1.8, .3, 0), 0),
    ("청동실 이빨 낚싯대", 40, (63.9, 32.5, 2.8, .8, 0), 0),
    ("빙하실 이빨 낚싯대", 120, (53.6, 39.9, 4.5, 1.7, .3), 10),
    ("심해 합금실 이빨 낚싯대", 280, (43.5, 46.5, 5.8, 3.3, .9), 15),
    ("극광실 이빨 낚싯대", 650, (33, 53, 7, 5, 2), 20),
)
SPECIES = (
    ("모래 피라미", "갈대 붕어", "은빛 빙어", "진흙 미꾸리"),
    ("적송 송어", "흑점 농어", "유리 눈볼대", "푸른 쏘가리"),
    ("서리연어", "백야 장어", "성운 잉어", "암영 철갑상어"),
    ("빙벽 늑대고기", "달무늬 만타", "유성 금눈돔", "오로라 청새치"),
    ("황혼의 북해룡", "별무리 산갈치", "극야의 심해아귀", "태초의 백철갑"),
)
FISH = stage_catalog(SPECIES)
STAGE_FISH = {
    (stage, grade): [fish for fish in FISH.values() if fish["stage"] == stage and fish["grade"] == grade]
    for stage in range(10) for grade in range(5)
}
LABELS = {
    "fish": ("낚시 게이지 상승량", "%"),
    "fish_ease": ("낚시 난이도 완화", "%p"),
    "fish_grade": ("한 등급 높은 어종으로 판정될 확률", "%p"),
    "fish_xp": ("낚시 성공 경험치", "%"),
    "fish_sale": ("물고기 판매 토큰", "%"),
    "dice": ("주사위 승리 경험치", "%"),
    "memory": ("기억력 성공 보상", "%"),
    "daily": ("지급력", ""),
    "text": ("글자 묶음 비용", "토큰"),
    "screen_max": ("최대 화공 토큰", ""),
    "screen_daily": ("화공 토큰 일일 회복량", ""),
    "screen_luck": ("레전더리 판매 시 화공 토큰 확률", "%p"),
    "screen_bonus": ("판매로 얻는 화공 토큰", ""),
    "screen_free": ("화면 공유 시 화공 토큰을 쓰지 않을 확률", "%"),
    "media": ("이미지·이모지·GIF 비용", "토큰"),
    "fish_double": ("물고기 2마리 획득 확률", "%"),
    "fish_tip": ("물고기 1마리당 판매 토큰", ""),
    "bite": ("입질 대기 시간", "초"),
    "watched_xp": ("관전당하는 동안 경험치", "%"),
    "size": ("북극곰 크기", "%"),
    "links": ("스티커·멘션·링크 비용", "토큰"),
    "fish_time": ("낚시 제한시간", "초"),
    "head": ("북극곰 머리 크기", "%"),
    "nose": ("북극곰 코 크기", "%"),
    "butt": ("북극곰 엉덩이 크기", "%"),
    "blink": ("눈 깜빡이는 속도", "%"),
    "snow": ("내리는 눈송이", "개"),
    "laugh": ("낚시 실패 시 비웃는 물고기", "마리"),
    "night": ("새벽 3시에만 지급력", ""),
    "tasty": ("습격자에게 내 이름이 “맛있는 곰”으로 보임", ""),
    "yummy": ("물고기 설명이 전부 “맛있어 보인다”로 바뀜", ""),
}
RANGES = ((1, 3), (3, 5), (5, 8), (8, 11), (10, 14))
TENTHS = ("text", "fish_double", "bite", "watched_xp", "fish_time")  # Stored as tenths of the shown number.
DECREASE = ("text", "media", "links", "bite")
SWITCHES = ("tasty", "yummy")  # On or off, so no number is shown.
# What one, two and three lines of the same switch say.
BEAR_NAMES = ("맛있는 곰", "육즙 가득 맛있는 곰", "최고급 1++ 맛있는 곰")
FISH_NOTES = ("맛있어 보인다", "정말 맛있어 보인다. 침이 고인다", "너무 맛있어 보여서 이미 한 입 먹었다")
# Useful options, best first: the better one is, the rarer it is. Everything else is junk and the most common.
RANKING = ("text", "fish_grade", "screen_daily", "screen_max", "fish_ease", "fish_tip", "fish_sale", "fish_xp",
           "screen_free", "fish", "daily", "media", "links", "fish_time", "memory", "fish_double",
           "screen_bonus", "screen_luck", "dice", "bite")
WEIGHTS = {key: 10 + 2 * rank for rank, key in enumerate(RANKING)}
JUNK_WEIGHT = 50
STEPS = tuple((n, n) for n in range(1, 6))
# Lowest and highest roll per grade where RANGES does not apply; None means the grade cannot roll it.
OWN_RANGES = {
    "text": ((1, 1), (1, 2), (1, 3), (1, 4), (5, 5)),
    "fish_ease": ((1, 1), (1, 1), (2, 2), (3, 3), (4, 4)),
    "screen_max": (None, None, None, (5, 5), (7, 7)),
    "screen_daily": ((1, 1), (1, 1), (1, 1), (1, 1), (2, 2)),
    "screen_luck": ((2, 2), (2, 2), (2, 3), (2, 4), (2, 4)),
    "screen_bonus": (None, None, (1, 1), (2, 2), (2, 3)),
    "screen_free": STEPS,
    "media": (None, None, (1, 1), (2, 2), (3, 3)),
    "fish_double": ((1, 3), (3, 8), (8, 15), (15, 22), (22, 30)),
    "fish_tip": ((1, 2), (2, 4), (4, 6), (6, 8), (8, 10)),
    "bite": ((1, 1), (1, 1), (1, 2), (2, 2), (2, 3)),
    "watched_xp": ((3, 3), (3, 5), (5, 7), (7, 8), (8, 10)),
    "size": STEPS,
    "links": (None, None, (1, 1), (2, 2), (3, 3)),
    "fish_time": STEPS,
    "head": ((1, 2), (3, 4), (5, 6), (7, 8), (9, 10)),
    "nose": tuple((n, n) for n in range(10, 60, 10)),
    "butt": tuple((n, n) for n in range(4, 24, 4)),
    "blink": tuple((n, n) for n in range(10, 60, 10)),
    "snow": STEPS,
    "laugh": STEPS,
    "night": STEPS,
    "tasty": ((1, 1),) * 5,
    "yummy": ((1, 1),) * 5,
}
PROMOTION_BPS = (2500, 238, 98, 70, 0)
PROMOTION = tuple(points / 100 for points in PROMOTION_BPS)
ROLL_PRICE = 30
STARTING_GRADE = 1
LEGACY = {"daily": 5, "text": 1, "fish": .9, "dice": 3, "memory": 10}


def potential_price(grade):
    steps = max(grade - STARTING_GRADE, 0)
    denominator = 2 ** steps
    return (ROLL_PRICE * 3 ** steps + denominator // 2) // denominator


def potential_keep_price(weapon):
    candidate = weapon.get("potential_candidate") or {}
    paid = candidate.get("paid", ROLL_PRICE)
    return (paid * 3 + 1) // 2


def potential(weapon, candidate=False):
    key = "candidate" if candidate else "option"
    val = weapon.get("potential_candidate" if candidate else "potential")
    if val is not None:
        return val
    old = weapon.get(key)
    if old in LEGACY:
        return {"grade": 0, "lines": {old: LEGACY[old]}}
    return {"grade": STARTING_GRADE, "lines": {}}


def potential_lines(value):
    lines = value["lines"]  # Saves from before repeated options hold a dict.
    ease = OWN_RANGES["fish_ease"][value["grade"]][1]  # Older saves hold a stronger one.
    return [(key, min(points, ease) if key == "fish_ease" else points)
            for key, points in (lines.items() if isinstance(lines, dict) else lines)]


def potential_options(weapon):
    total = Counter()
    for key, points in potential_lines(potential(weapon)):
        total[key] += points
    return total


def switch_text(texts, lines):
    return texts[min(lines, len(texts)) - 1] if lines else None


def visible_potential(value):
    return {"grade": value["grade"], "lines": [
        {"label": LABELS[key][0], "value": None if key in SWITCHES else points / 10 if key in TENTHS else points,
         "unit": LABELS[key][1], "decrease": key in DECREASE}
        for key, points in potential_lines(value)
    ]}


def roll_potential(grade, luck=0, less_junk=0):
    """luck: % better odds of promotion. less_junk: % fewer useless options."""
    if grade < 4 and secrets.randbelow(10_000) < PROMOTION_BPS[grade] * (100 + luck) // 100:
        grade += 1
    ranges = {key: OWN_RANGES.get(key, RANGES)[grade] for key in LABELS}
    keys = [key for key in LABELS if ranges[key] and key not in raid.DISABLED_GAMES for _ in range(WEIGHTS.get(key, JUNK_WEIGHT * (100 - less_junk) // 100))]
    lines = []
    for _ in range(3):
        key = keys[secrets.randbelow(len(keys))]
        low, high = ranges[key]
        lines.append([key, low + secrets.randbelow(high - low + 1)])
    return {"grade": grade, "lines": lines}


def catch_fish(rod, boost, stage=0, strength=0):
    if secrets.randbelow(10_000) < strength // 10:
        return STAGE_FISH[stage, 4][secrets.randbelow(8)]
    draw = secrets.randbelow(1000)
    grade = 0
    for grade, odds in enumerate(RODS[rod][2]):
        odds = round(odds * 10)
        if draw < odds:
            break
        draw -= odds
    if grade < 4 and secrets.randbelow(100) < boost:
        grade += 1
    return STAGE_FISH[stage, grade][secrets.randbelow(8)]
