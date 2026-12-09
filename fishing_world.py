"""Fishing regions and reproducible species profiles for the renderer."""

# name, prefix, habitat, map x, map y, taps to land a fish, bite window in seconds, colour
STAGES = [
    ("달빛 호수", "달빛", "잔잔한 갈대밭", 14, 68, 24, 3.0, "#75b8b7"),
    ("적송 계류", "적송", "바위 사이로 급류가 흐르는 계류", 24, 43, 26, 2.8, "#94ad79"),
    ("서리 협만", "서리", "흰 파도가 부서지는 얼음 절벽", 34, 64, 28, 2.6, "#89cbe1"),
    ("유리 산호초", "유리", "햇빛이 잘게 꺾이는 산호 군락", 42, 26, 30, 2.4, "#5fbac9"),
    ("침몰항", "침몰항", "침몰선과 오래된 닻이 뒤엉킨 항구", 49, 46, 32, 2.2, "#a5a188"),
    ("폭풍 해협", "폭풍", "해류가 서로 충돌하는 좁은 해협", 59, 18, 34, 2.0, "#7890c2"),
    ("흑요 분화구", "흑요", "물속 열기가 피어오르는 분화구", 61, 72, 36, 1.8, "#d08665"),
    ("백야 빙원", "백야", "얼음 아래 푸른 빛이 도는 수로", 75, 20, 39, 1.6, "#b4d4f1"),
    ("심연 해구", "심연", "수면의 빛이 닿지 않는 깊은 수역", 78, 53, 42, 1.4, "#9b80c6"),
    ("극광의 끝", "극광", "오로라 아래 난류와 한류가 만나는 바다", 89, 32, 43, 1.25, "#9cd5b9"),
]
FAMILIES = (
    ("은어", "minnow", "가느다란 몸으로 물살을 가른다"),
    ("붕어", "bream", "넓적한 몸을 비스듬히 세워 먹이를 찾는다"),
    ("장어", "eel", "긴 몸을 바닥에 붙인 채 굴을 탐색한다"),
    ("가오리", "ray", "날개 같은 가슴지느러미를 펄럭이며 흐름을 탄다"),
    ("아귀", "angler", "이마의 발광 미끼와 커다란 턱으로 먹이를 사냥한다"),
    ("철갑상어", "sturgeon", "등줄기의 뼈판으로 몸을 보호하며 바닥을 훑는다"),
    ("청새치", "billfish", "창처럼 긴 주둥이를 앞세워 무리를 가른다"),
    ("복어", "puffer", "위협을 느끼면 둥근 몸을 더 크게 부풀린다"),
    ("해마", "seahorse", "말린 꼬리로 돌출부를 감고 몸을 세운 채 떠 있다"),
    ("산갈치", "oarfish", "리본 같은 몸과 긴 등지느러미로 수직에 가깝게 헤엄친다"),
)
MARKS = ("줄무늬", "가는점", "반달", "서리빛", "갈고리", "바늘등", "검은테", "쌍꼬리")
BEHAVIORS = ("그늘에 숨어 해가 기울 때 움직인다", "작은 돌 사이에 알을 붙인다",
             "급격한 수온 변화가 오기 전 깊은 곳으로 내려간다", "물가의 진동에 민감하다",
             "먹이를 찾을 때만 지느러미를 펼친다", "어린 개체는 얕은 수역에 머문다",
             "밤이 되면 작은 무리를 만든다", "같은 은신처에 반복해서 돌아온다")
GRADE_REWARDS = (100, 180, 300, 500, 800)
# Share of the gauge (%) a hooked fish takes back every second, before any easing.
MIN_DRAIN = 5  # Easing never stops the fish completely.
STAGE_DRAIN = (5, 6, 8, 10, 14, 18, 22, 27, 31, 34)
STAGE_XP = ((1, 3), (1, 4), (2, 3), (2, 4), (2, 5),
            (3, 5), (3, 6), (4, 6), (4, 7), (5, 8))

# One creature per region for each of the two top grades, so none of them appears elsewhere.
FANTASY = (
    (
        ("mothveil", "달천 나방어", "갈라진 천 날개 안으로 물을 빨아들여 소리 없이 방향을 바꾼다"),
        ("stilt", "네발 해측자", "길이가 다른 네 개의 지느러미 발로 바닥을 디디며, 발자국마다 작은 수평선이 남는다"),
        ("frostfan", "얼음부채 은령", "꼬리에서 펼친 다섯 장의 얼음날로 물을 얼려 그 위를 미끄러진다"),
        ("mirrorbud", "쌍거울 꽃짐승", "크고 작은 두 꽃판 사이에 빈 공간을 품고, 접근한 먹이의 그림자를 먼저 삼킨다"),
        ("bellseam", "종울림 유영체", "속이 빈 종 두 개가 꼬리에 매달려 있고, 종소리가 닿은 물결만 거꾸로 흐른다"),
        ("scissor", "틈새 가위령", "두 칼날 모양의 턱을 벌려 물살을 가른 뒤 잘린 소용돌이만 먹는다"),
        ("magmashell", "용암굴뚝 거북어", "등껍질의 굴뚝으로 열기를 뿜어 주변 물을 끓인다"),
        ("clockseed", "초침 씨앗령", "껍질 주위를 세 개의 바늘이 반대로 돌며, 바늘이 멈추면 몸이 투명해진다"),
        ("inktail", "먹구름 꼬리술사", "몸체보다 긴 세 갈래 먹물 띠가 서로 다른 방향으로 헤엄친다"),
        ("lanternchain", "삼등 사슬령", "서로 떨어진 등불 세 개가 쇠사슬 대신 푸른 자국으로 연결된다"),
    ),
    (
        ("moonmaw", "달을 삼키는 무저턱", "위턱과 아래턱 사이에 달 모양의 미끼가 자력으로 떠 있다. 두 턱은 끝내 서로 닿지 않는다"),
        ("worldroot", "뿌리왕관으로 걷는 심해", "물을 걷는 여섯 뿌리 위에 머리 없는 왕관이 떠 있고, 그 밑으로 뿌리 끝에서 나온 별들이 떨어진다"),
        ("cathedral", "빙하 성채 유영왕", "떠 있는 성문 일곱 개가 척추를 이루며, 가장 안쪽 문에서는 낚싯줄을 당기는 손의 그림자가 먼저 보인다"),
        ("chorus", "아홉 입의 조류 합창체", "한 몸에서 분리된 입들이 각자 다른 음으로 물결을 부르면, 방향이 없는 파도가 합쳐져 그 몸을 옮긴다"),
        ("ghostship", "배를 삼킨 유령선왕", "집어삼킨 난파선의 돛대가 등을 뚫고 솟았고, 닻을 끌며 다음 배를 기다린다"),
        ("riftwings", "갈라진 하늘의 운반자", "날개처럼 보이는 네 개의 단층은 실제 틈으로, 날갯짓할 때마다 위아래가 뒤집힌 바다가 비친다"),
        ("eclipse", "일식 고리의 섭정", "몸은 검은 핵 하나지만, 부유하는 궤도가 서로 다른 속도로 돌아 그 전체가 하나의 생물처럼 이동한다"),
        ("icewhale", "빙산을 진 백야고래", "등에 얼어붙은 빙산이 자라 있어, 떠오를 때마다 새 섬으로 오인된다"),
        ("procession", "별관을 짊어진 망각군", "앞장서는 지느러미의 뒤로 기억을 품은 빈 껍질들이 행렬을 이룬다. 껍질 수는 바라볼 때마다 달라진다"),
        ("leviathan", "지평선을 접는 항로룡", "여러 번 접힌 몸 사이마다 다른 시간대의 수평선이 이어진다. 꼬리가 지나간 뒤에야 머리가 모습을 드러낸다"),
    ),
)
# Order matches the ornaments in activity/mythShapes.js.
FORMS = ("외뿔", "칼꼬리", "가시등", "별고리", "긴수염", "돛등", "부서진", "왕관")
OMENS = (
    "숨을 고를 때마다 갈대의 그림자가 지느러미처럼 펼쳐진다",
    "상류로 향하는 붉은 결이 투명한 몸 사이로 비친다",
    "차가운 숨이 닿은 자리에서 얇은 얼음꽃이 떨어진다",
    "산호의 빛을 받아 움직일 때마다 분리된 색 띠를 남긴다",
    "수명 다한 부표의 불빛을 몸 주변에 하나씩 걸고 다닌다",
    "번개보다 먼저 몸 가장자리에 푸른 흉터 같은 빛이 솟는다",
    "몸이 돌을 스치면 얇은 흑요석 조각이 공중에 남는다",
    "얼음판 아래에서는 그림자 대신 한낮의 밝기가 따라다닌다",
    "가까운 발광 생물이 먼저 꺼져 어두운 윤곽으로 접근을 알 수 있다",
    "몸 사이의 빈 공간에 자리를 바꾸는 극광 무늬가 맺힌다",
)

def stage_catalog(legacy):
    fish = {}
    for area, (region, prefix, habitat, _, _, _, _, _) in enumerate(STAGES):
        xp_min, xp_max = STAGE_XP[area]
        for grade in range(5):
            for slot in range(8):
                is_legacy = area == 0 and slot < 4
                name_word, family, anatomy = FAMILIES[(area * 3 + grade * 2 + slot) % len(FAMILIES)]
                fish_id = f"{grade}-{slot}" if is_legacy else f"{area}-{grade}-{slot}"
                name = legacy[grade][slot] if is_legacy else f"{prefix} {MARKS[slot]} {name_word}"
                if is_legacy:
                    for text, index in (("아귀", 4), ("장어", 2), ("만타", 3), ("청새치", 6),
                                        ("철갑", 5), ("산갈치", 9), ("붕어", 1), ("잉어", 1),
                                        ("미꾸리", 2), ("피라미", 0), ("빙어", 0)):
                        if text in name:
                            _, family, anatomy = FAMILIES[index]
                            break
                seed = area * 40 + grade * 8 + slot
                myth = None
                description = f"{region}의 {habitat}에 정착한 어종. {anatomy}. {BEHAVIORS[slot]}."
                if grade >= 3:
                    myth, title, anatomy = FANTASY[grade - 3][area]
                    name = f"{FORMS[slot]} {title}"
                    description = f"{region}에서만 관측되는 환상종. {anatomy}. {OMENS[area]}."
                length = 85 + ((seed * 31 + seed // 9) % 43)
                depth = 80 + ((seed * 23 + seed // 4) % 54)
                fish[fish_id] = dict(
                    id=fish_id, stage=area, name=name, grade=grade, family=family,
                    shape=dict(length=length, depth=depth, fin=75 + seed * 17 % 65,
                               tail=73 + seed * 37 % 63, mark=seed % 8, hue=(170 + seed * 47) % 360),
                    description=description, myth=myth,
                    value=(6, 15, 40, 105, 260)[grade] + slot * (2, 3, 7, 14, 40)[grade] + area * 3,
                    xp=xp_min + ((xp_max - xp_min) * grade + 2) // 4,
                )
    return fish


def world_stages():
    return [
        dict(id=i, name=name, habitat=habitat, x=x, y=y, taps=taps, window=window,
             color=color, xp_range=STAGE_XP[i], drain=STAGE_DRAIN[i])
        for i, (name, _, habitat, x, y, taps, window, color) in enumerate(STAGES)
    ]
