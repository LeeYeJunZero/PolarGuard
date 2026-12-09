"""Outfit parts: the gacha, synthesis and what complete sets do. Their looks and names are in activity/outfits.js."""
import secrets

# Part n of every slot belongs to set n, twelve sets per grade: 0-59 are the raiders', 60-119 the bear's.
SLOTS = ("head", "body", "legs")
SETS_PER_GRADE, ROLE_SETS = 12, 60
PRICE, DUPLICATE = 300, 10  # tokens for a draw, mileage for a part already owned
ODDS = (820, 128, 30, 13, 9)  # per mille and grade
FUSION = (10, 8, 6, 5)  # parts of a grade for one part of the next: a tree that narrows towards the top
STARS = (3, 9, 18, 30, 45)  # duplicates of a set's parts for each star; every star adds a fifth to its effect
ACTIONS = ("gacha", "fuse", "wear", "outfit_craft")
CRAFT_MILEAGE = (100, 200, 400, 800, 1600)
# One per set, all different: key, value, what players read.
EFFECTS = (
    # Raiders, normal
    ("xp_grade0", 10, "노말 물고기 경험치 +{}%"),
    ("refund_raid_gear_weapon", 10, "무기를 사면 토큰 {}% 환급"),
    ("refund_basic", 10, "북곰의 흔적을 쓰면 토큰 {}% 환급"),
    ("refund_shop_buy_fish", 20, "엉킨 그물을 사면 토큰 {}% 환급"),
    ("xp_hour1", 6, "아침(6~12시) 낚시 경험치 +{}%"),
    ("win_coins", 5, "습격에서 이기면 토큰 +{}"),
    ("refund_rod_upgrade", 10, "낚싯대를 사면 토큰 {}% 환급"),
    ("xp_hour0", 6, "새벽(0~6시) 낚시 경험치 +{}%"),
    ("ambush_time", 15, "매복 설치 시간 −{}초"),
    ("refund_raid_gear_tool", 10, "훈련 기구를 사면 토큰 {}% 환급"),
    ("refund_raid_gear_ground", 10, "훈련장을 사면 토큰 {}% 환급"),
    ("refund_mend", 20, "무기를 복구하면 토큰 {}% 환급"),
    # Raiders, rare
    ("win_coins", 10, "습격에서 이기면 토큰 +{}"),
    ("place", 3, "매복 권장 전투력 −{}"),
    ("trace50", 3, "50% 흔적 성공 확률 +{}%p"),
    ("xp_grade1", 10, "레어 물고기 경험치 +{}%"),
    ("duplicate", 3, "의상 뽑기 중복 마일리지 +{}"),
    ("perfect_window", 5, "정확한 챔질로 인정되는 시간 +{}%p"),
    ("treasure", 5, "낚시에 성공하면 {}% 확률로 토큰 5"),
    ("xp_hour3", 6, "저녁(18~24시) 낚시 경험치 +{}%"),
    ("fail_xp", 1, "물고기를 놓쳐도 경험치 +{}"),
    ("train_xp", 8, "훈련 경험치 +{}%p"),
    ("win_xp", 10, "습격에서 이기면 경험치 +{}"),
    ("xp_hour2", 6, "낮(12~18시) 낚시 경험치 +{}%"),
    # Raiders, epic
    ("perfect_gain", 4, "정확한 챔질의 게이지 상승량 +{}%p"),
    ("win_xp", 15, "습격에서 이기면 경험치 +{}"),
    ("refund_advanced", 8, "북타포스를 쓰면 토큰 {}% 환급"),
    ("xp_grade2", 15, "에픽 물고기 경험치 +{}%"),
    ("train_time", 3, "훈련 시간 −{}분"),
    ("train_twice", 10, "훈련 1회가 {}% 확률로 2회로 계산"),
    ("refund_gacha", 5, "의상 뽑기 토큰 {}% 환급"),
    ("item_keep", 25, "습격 아이템이 {}% 확률로 사라지지 않음"),
    ("trace30", 3, "30% 흔적 성공 확률 +{}%p"),
    ("raid_drain", 1, "습격 중 북극곰의 게이지 감소 속도 +{}%p"),
    ("crowd", 2, "접속 중인 다른 사람 1명마다 낚시 경험치 +{}% (최대 5명)"),
    ("raid_weight", 30, "여럿이 매복했을 때 내가 습격할 비중 +{}%"),
    # Raiders, unique
    ("win_mileage", 3, "습격에서 이기면 마일리지 +{}"),
    ("train_coins", 12, "훈련 토큰 +{}%p"),
    ("xp_perfect", 12, "정확한 챔질로 낚으면 경험치 +{}%"),
    ("rest", 2, "습격 후 휴식 시간 −{}분"),
    ("xp_grade3", 25, "유니크 물고기 경험치 +{}%"),
    ("raid_power", 3, "습격할 때 전투력 +{}"),
    ("refund_mileage", 10, "마일리지로 사면 마일리지 {}% 환급"),
    ("trace_keep", 4, "흔적이 실패해도 {}% 확률로 횟수를 쓰지 않음"),
    ("rest_lost", 4, "습격에서 지면 휴식 시간 −{}분"),
    ("trace15", 3, "15% 흔적 성공 확률 +{}%p"),
    ("tenth", 1, "낚시에 10번 성공할 때마다 물고기 +{}마리"),
    ("lock", 3, "습격에서 이기면 봉쇄 시간 +{}분"),
    # Raiders, legendary
    ("raid_taps", 2, "습격 때 북극곰이 눌러야 하는 횟수 +{}"),
    ("level_coins", 30, "낚시로 레벨이 오르면 토큰 +{}"),
    ("refund_shop_buy_timeout", 12, "타임아웃권을 사면 토큰 {}% 환급"),
    ("xp_grade4", 50, "레전더리 물고기 경험치 +{}%"),
    ("fusion", 1, "파츠 합성 재료 −{}개"),
    ("force_hold", 25, "북타포스 하락을 {}% 확률로 막음"),
    ("force_up", 2, "북타포스 성공 확률 +{}%p"),
    ("timeout_back", 50, "방어권에 막힌 타임아웃권을 {}% 확률로 돌려받음"),
    ("double_perfect", 5, "정확한 챔질로 낚으면 {}% 확률로 1마리 더"),
    ("raid_time", .4, "습격 때 북극곰의 제한 시간 −{}초"),
    ("trace5", 3, "5% 흔적 성공 확률 +{}%p"),
    ("rush", 1, "토큰 가속화 · 북극곰이 토큰을 쓸 때마다 {}% 더 지불"),
    # The bear, normal
    ("sale_stage0", 4, "달빛 호수 물고기 판매 토큰 +{}%"),
    ("sale_stage1", 4, "적송 계류 물고기 판매 토큰 +{}%"),
    ("sale_grade0", 8, "노말 물고기 판매 토큰 +{}%"),
    ("xp_day0", 5, "월요일 낚시 경험치 +{}%"),
    ("xp_day1", 5, "화요일 낚시 경험치 +{}%"),
    ("refund_replace", 20, "파괴된 무기를 다시 만들면 토큰 {}% 환급"),
    ("refund_shop_buy_escort", 8, "호위권을 사면 토큰 {}% 환급"),
    ("lost_coins", 15, "습격에서 지면 위로 토큰 +{}"),
    ("sale_single", 3, "1마리씩 팔면 판매 토큰 +{}%"),
    ("first_coins", 5, "처음 낚은 어종마다 토큰 +{}"),
    ("hook_time", .1, "낚아챌 수 있는 시간 +{}초"),
    ("defend_xp", 4, "습격을 막으면 경험치 +{}"),
    # The bear, rare
    ("sale_stage2", 5, "서리 협만 물고기 판매 토큰 +{}%"),
    ("sale_stage3", 5, "유리 산호초 물고기 판매 토큰 +{}%"),
    ("sale_grade1", 8, "레어 물고기 판매 토큰 +{}%"),
    ("xp_day2", 6, "수요일 낚시 경험치 +{}%"),
    ("xp_day3", 6, "목요일 낚시 경험치 +{}%"),
    ("refund_shop_buy_shield", 6, "타임아웃 방어권을 사면 토큰 {}% 환급"),
    ("refund_shop_buy_unlock", 10, "봉쇄를 해제하면 토큰 {}% 환급"),
    ("defend_coins", 20, "습격을 막으면 토큰 +{}"),
    ("sale_bulk", 3, "한 번에 10마리 이상 팔면 판매 토큰 +{}%"),
    ("xp_first", 50, "처음 낚은 어종의 경험치 +{}%"),
    ("refund_option_keep", 8, "기존 잠재능력을 유지하면 토큰 {}% 환급"),
    ("duel_time", .4, "습격을 막는 제한 시간 +{}초"),
    # The bear, epic
    ("sale_stage4", 6, "침몰항 물고기 판매 토큰 +{}%"),
    ("sale_stage5", 6, "폭풍 해협 물고기 판매 토큰 +{}%"),
    ("sale_grade2", 8, "에픽 물고기 판매 토큰 +{}%"),
    ("xp_day4", 8, "금요일 낚시 경험치 +{}%"),
    ("refund_option", 5, "잠재능력을 재설정하면 토큰 {}% 환급"),
    ("refund_buy_weapon", 4, "이빨을 사면 토큰 {}% 환급"),
    ("xp_daily", 300, "매일 첫 낚시 성공 경험치 +{}%"),
    ("catalog", 20, "어종 도감 완성 보상 +{}%"),
    ("defend_mileage", 3, "습격을 막으면 마일리지 +{}"),
    ("duel_taps", 1, "습격을 막을 때 눌러야 하는 횟수 −{}"),
    ("fish_taps", 1, "낚을 때 눌러야 하는 횟수 −{}"),
    ("screen_use", 5, "화면 공유에 쓰는 화공 토큰 −{}%"),
    # The bear, unique
    ("sale_stage6", 7, "흑요 분화구 물고기 판매 토큰 +{}%"),
    ("sale_stage7", 7, "백야 빙원 물고기 판매 토큰 +{}%"),
    ("sale_grade3", 8, "유니크 물고기 판매 토큰 +{}%"),
    ("xp_day5", 10, "토요일 낚시 경험치 +{}%"),
    ("lock_less", 5, "습격에서 져도 봉쇄 시간 −{}분"),
    ("escort_keep", 15, "호위권이 {}% 확률로 사라지지 않음"),
    ("duel_drain", 1, "습격 중 게이지 감소 속도 −{}%p"),
    ("sale_daily", 60, "매일 첫 판매 토큰 +{}"),
    ("junk", 15, "잠재능력에서 장난 옵션이 나올 비중 −{}%"),
    ("defend_more", 1, "습격 방어로 화공 토큰을 얻는 횟수 하루 +{}"),
    ("daily", 1, "매일 받는 일일 토큰 +{}"),
    ("land", 1, "게이지를 못 채워도 낚일 확률 +{}%p"),
    # The bear, legendary
    ("sale_stage8", 8, "심연 해구 물고기 판매 토큰 +{}%"),
    ("sale_stage9", 8, "극광의 끝 물고기 판매 토큰 +{}%"),
    ("sale_grade4", 10, "레전더리 물고기 판매 토큰 +{}%"),
    ("xp_day6", 12, "일요일 낚시 경험치 +{}%"),
    ("ambush_less", 2, "습격당할 확률 −{}%p"),
    ("duel_power", 5, "습격을 막을 때 전투력 +{}"),
    ("shield_keep", 15, "타임아웃 방어권이 {}% 확률로 사라지지 않음"),
    ("promotion", 10, "잠재능력 등급 상승 확률 {}% 증가"),
    ("rush_less", 30, "습격자의 토큰 가속화 {}% 감소"),
    ("force_save", 20, "북타포스 단계 하락을 {}% 확률로 막음"),
    ("mend_rank", 1, "복구한 무기가 북타포스 +{}에서 시작"),
    ("defend_screen", 1, "습격 방어로 얻는 화공 토큰 +{}"),
)


def grade(part):
    return part % ROLE_SETS // SETS_PER_GRADE


def perk(player, *keys):
    """The value of the complete set someone wears, if it does one of these things."""
    style = player.get("style") or [None]
    if style[0] is None or len(set(style)) > 1:
        return 0
    key, value, _ = EFFECTS[style[0]]
    return boosted(value, stars(player, style[0])) if key in keys else 0


def stars(player, set_id):
    return sum(player.get("stars", {}).get(str(set_id), 0) >= need for need in STARS)


def boosted(value, star):
    value = value * (5 + star) / 5
    return int(value) if value >= 1 else round(value, 3)


def lucky(player, *keys):
    chance = perk(player, *keys)
    return chance > 0 and secrets.randbelow(100) < chance


def first_part(raider):
    return 0 if raider else ROLE_SETS


def owned(player, slot):
    return player.get("parts", {}).get(SLOTS[slot], [])


def fusion_price(player):
    return [price - perk(player, "fusion") for price in FUSION]


def pay_mileage(player, amount):
    if player.get("mileage", 0) < amount:
        raise ValueError("마일리지가 부족합니다.")
    player["mileage"] -= amount - amount * perk(player, "refund_mileage") // 100


def view(player, raider):
    start = first_part(raider)
    return dict(first=start, style=player.get("style") or [None] * len(SLOTS), parts=[owned(player, slot) for slot in range(len(SLOTS))],
                mileage=player.get("mileage", 0), prize=player.get("prize"), price=PRICE, duplicate=DUPLICATE + perk(player, "duplicate"),
                odds=[odds / 10 for odds in ODDS], fusion=fusion_price(player), craft_prices=CRAFT_MILEAGE,
                effects=[text.format(boosted(value, stars(player, start + i))) for i, (_, value, text) in enumerate(EFFECTS[start:start + ROLE_SETS])],
                stars=[stars(player, start + i) for i in range(ROLE_SETS)],
                shards=[player.get("stars", {}).get(str(start + i), 0) for i in range(ROLE_SETS)], star_needs=STARS)


def win(player, choices, fused=False):
    slot, part = secrets.choice(choices)
    new = part not in owned(player, slot)
    if new:
        player.setdefault("parts", {}).setdefault(SLOTS[slot], []).append(part)
    mileage = 0 if new else DUPLICATE + perk(player, "duplicate")
    player["mileage"] = player.get("mileage", 0) + mileage
    if not new:
        shards = player.setdefault("stars", {})
        shards[str(part)] = shards.get(str(part), 0) + 1
    player["prize"] = dict(slot=slot, part=part, mileage=mileage, fused=fused, star=stars(player, part))


def parts_of(level, raider):
    start = first_part(raider) + level * SETS_PER_GRADE
    return [(slot, part) for slot in range(len(SLOTS)) for part in range(start, start + SETS_PER_GRADE)]


def gacha(player, raider, spend):
    spend(PRICE)
    roll = secrets.randbelow(sum(ODDS))
    for level, odds in enumerate(ODDS):
        roll -= odds
        if roll < 0:
            break
    win(player, parts_of(level, raider))
    return "의상을 뽑았습니다."


def fuse(player, raider, picked):
    if (not isinstance(picked, list) or not picked
            or not all(isinstance(item, list) and len(item) == 2 and all(type(n) is int for n in item) and 0 <= item[0] < len(SLOTS) for item in picked)
            or len({tuple(item) for item in picked}) < len(picked) or not all(part in owned(player, slot) for slot, part in picked)):
        raise ValueError("합성할 파츠를 선택하세요.")
    levels = {grade(part) for _, part in picked}
    level = levels.pop()
    if levels or level >= len(FUSION) or len(picked) != fusion_price(player)[level]:
        raise ValueError("같은 등급의 파츠를 필요한 수만큼 고르세요.")
    if any(player.get("style", [None] * len(SLOTS))[slot] == part for slot, part in picked):
        raise ValueError("장착 중인 파츠는 합성할 수 없습니다.")
    choices = [(slot, part) for slot, part in parts_of(level + 1, raider) if part not in owned(player, slot)]
    if not choices:
        raise ValueError("다음 등급의 파츠를 이미 모두 모았습니다.")
    for slot, part in picked:
        player["parts"][SLOTS[slot]].remove(part)
    win(player, choices, fused=True)
    return "파츠를 합성했습니다."


def wear(player, style):
    if (not isinstance(style, list) or len(style) != len(SLOTS)
            or any(part is not None and (type(part) is not int or part not in owned(player, slot)) for slot, part in enumerate(style))):
        raise ValueError("보유한 파츠를 선택하세요.")
    player["style"] = style
    return "꾸미기를 저장했습니다."


def act(player, data, raider, spend):
    if data["action"] == "gacha":
        return gacha(player, raider, spend)
    if data["action"] == "outfit_craft":
        slot, part = data.get("slot"), data.get("part")
        start = first_part(raider)
        if type(slot) is not int or not 0 <= slot < len(SLOTS) or type(part) is not int or not start <= part < start + ROLE_SETS:
            raise ValueError("제작할 파츠를 선택하세요.")
        if part in owned(player, slot):
            raise ValueError("이미 보유한 파츠입니다.")
        pay_mileage(player, CRAFT_MILEAGE[grade(part)])
        win(player, [(slot, part)])
        return "선택한 의상 파츠를 제작했습니다."
    return fuse(player, raider, data.get("parts")) if data["action"] == "fuse" else wear(player, data.get("style"))
