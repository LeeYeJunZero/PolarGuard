"""실제 전투 엔진을 사용하는 30레벨 기준 재현 가능한 밸런스 실험."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import random
import secrets
import statistics
import sys
import tempfile
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
ORIGINAL = tempfile.TemporaryDirectory() if "--original" in sys.argv else None
if ORIGINAL:
    with zipfile.ZipFile(ROOT / "balance_results/original_combat.zip") as archive:
        archive.extractall(ORIGINAL.name)
    sys.path.insert(0, ORIGINAL.name)
import carving
import pets
import pvp
import raid
import token_game
import tower

TIERS = {"하위": (1, 10, 0, 5, 0, 14, 0, 1),
         "중위": (11, 20, 5, 15, 14, 35, 2, 3),
         "상위": (21, 30, 15, 30, 35, 70, 3, 4)}


def carvings(rng, allowed, level, maximum=False):
    result = []
    for _ in range(2):
        key = rng.choice(list(allowed))
        top = carving.best(key, level)
        result.append([key, top if maximum else rng.randint(max(1, top // 2), top)])
    return result


def make_pet(rng, grade, tier, stress=None):
    pet = pets.new_pet(grade)
    if stress:
        pet["options"] = {key: pets.OPTIONS[key][2][grade] for key in ("atk", "def", "hp")}
        pet["skills"] = ["pounce", "pierce_strike", "doom_brand" if stress == "저주" else "triple_ward"]
        pet["passives"] = ["keen", "siphon", "curse_claw" if stress == "저주" else "oath"]
    bonus_range = {"하위": (0, 10), "중위": (10, 40), "상위": (40, 80)}[tier]
    potential_range = {"하위": (0, 0), "중위": (0, 2), "상위": (2, 3)}[tier]
    for piece in pets.GEAR:
        grade_p = 3 if stress else rng.randint(*potential_range)
        keys = [key for key, info in pets.LINES_POOL.items() if info[2][grade_p]]
        lines = []
        for _ in range(3):
            key = {"방어": "def", "관통": "pierce", "회복": "regen", "대기": "cd", "저주": "status"}.get(stress) or rng.choice(keys)
            low, high = pets.LINES_POOL[key][2][grade_p]
            lines.append([key, high if stress else rng.randint(low, high)])
        allowed = carving.ARMOR_STATS if piece == "armor" else carving.WEAPON_STATS
        pet.setdefault("gear", {})[piece] = dict(bonus=80 if stress else rng.randint(*bonus_range),
            potential=dict(grade=grade_p, lines=lines), carves=carvings(rng, allowed, carving.PET_LEVELS[grade], bool(stress)))
    return pet


def make_unit(rng, tier, bear, count=0, stress=None):
    low, high, rank_low, rank_high, bonus_low, bonus_high, pet_low, pet_high = TIERS[tier]
    level = 30 if stress else rng.randint(low, high)
    rank = 30 if stress else rng.randint(rank_low, rank_high)
    bonus = 70 if stress else rng.randint(bonus_low, bonus_high)
    weapon = [info for info in token_game.WEAPONS.values() if info[1] <= level][-1]
    weapon_level = weapon[1] if bear else carving.RAID_LEVELS[min(3, (level - 1) // 8)]
    power = 1 + (level - 1) * 4 + (4 * (list(token_game.WEAPONS.values()).index(weapon)) if bear else raid.GEAR["weapon"][min(3, (level - 1) // 8)][2]) + bonus + sum(raid.FORCE_POWER[:rank])
    armor_level = next(info[1] for info in reversed(list(carving.BEAR_ARMORS.values())) if info[1] <= level) if bear else weapon_level
    life = next(info[3] for info in reversed(list(carving.BEAR_ARMORS.values())) if info[1] <= level) if bear else carving.RAID_ARMORS[min(3, (level - 1) // 8)][2]
    stats = carving.add({"life": life}, carvings(rng, carving.WEAPON_STATS, weapon_level, bool(stress)))
    carving.add(stats, carvings(rng, carving.ARMOR_STATS, armor_level, bool(stress)))
    active = [key for key, info in tower.SKILLS.items() if key != "strike" and info["power"] <= power]
    passive = [key for key, info in tower.PASSIVES.items() if info["level"] <= level]
    climb = {"skills": {"active": rng.sample(active, min(3, len(active))),
                        "passive": rng.sample(passive, min(tower.passive_slots(level), len(passive)))}}
    group = [make_pet(rng, 4 if stress else rng.randint(pet_low, pet_high), tier, stress) for _ in range(count)]
    return pvp.unit("곰" if bear else str(rng.random()), "곰" if bear else "크루", power, level, climb, stats=stats, pets=group)


def measure(fight, events, metrics):
    for event in events:
        if "dmg" in event:
            metrics["최대단발피해비율"] = max(metrics["최대단발피해비율"], event["dmg"] / event.get("target_max", fight["max"][1-event["by"]]))
        metrics["행동불가"] += event.get("skill", "").startswith("skip_")
        metrics["저주발동"] += event.get("skill") == "doom"


def pvp_trial(rng, tier, count, crew_count, equal=False, stress=None, bear_tier=None, crew_tier=None):
    bear = make_unit(rng, bear_tier or tier, True, count, stress)
    crew = [make_unit(rng, crew_tier or tier, False, stress=stress) for _ in range(crew_count+1)]
    if equal:
        bear["power"] = raid.team_power(crew[0]["power"], [one["power"] for one in crew[1:]])
    fixture_hash = hashlib.sha256(json.dumps([bear, crew], sort_keys=True).encode()).hexdigest()
    live = {}
    pvp.begin(live, bear, crew, 0)
    metrics = {"최대단발피해비율": 0, "행동불가": 0, "저주발동": 0, "표본해시": fixture_hash}
    actions = 0
    while live["phase"] == "fight":
        if live["fight"].get("individual"):
            assert pvp.actor(live)["hp"] > 0
        measure(live["fight"], pvp.play(live, "auto"), metrics)
        if live["fight"].get("individual"):
            assert all(0 <= one["hp"] <= one["max_hp"] for one in live["units"])
        actions += 1
        assert actions <= (len(live["units"])+1)*pvp.MAX_ROUNDS
    fight = live["fight"]
    metrics.update(승리=int(not live["won"]), 제한도달=int(fight["turn"] >= pvp.MAX_ROUNDS),
                   동시사망=int(max(fight["hp"]) <= 0), 라운드=min(pvp.MAX_ROUNDS, live["round"]+1) if fight.get("individual") else (actions+1)//2,
                   양측생존제한=int(min(fight["hp"]) > 0))
    return metrics


def pve_trial(rng, tier, count, boss, bear=True, ratio=1):
    unit = make_unit(rng, tier, bear, count)
    fixture_hash = hashlib.sha256(json.dumps(unit, sort_keys=True).encode()).hexdigest()
    target = unit["power"] * ratio
    step = 10 if boss else 1
    floor = step
    tower_role = {} if ORIGINAL else {"raider": not bear}
    while tower.guardian(floor, **tower_role)["power"] < target:
        floor += step
    options = [candidate for candidate in range(max(1, floor - step - 1), floor + step + 2)
               if (candidate % 10 == 0) == boss]
    floor = min(options, key=lambda candidate: abs(math.log(tower.guardian(candidate, **tower_role)["power"] / target)))
    fight = tower.start(unit["power"], unit["level"], {"skills": {"active": unit["actives"], "passive": unit["passives"]}},
                        floor, unit["pets"], unit["stats"], **tower_role)
    metrics = {"최대단발피해비율": 0, "행동불가": 0, "저주발동": 0, "표본해시": fixture_hash}
    while min(fight["hp"]) > 0 and fight["turn"] < 60:
        measure(fight, tower.turn(fight, "auto"), metrics)
    metrics.update(승리=int(fight["hp"][1] <= 0), 제한도달=int(fight["turn"] >= 60),
                   동시사망=int(max(fight["hp"]) <= 0), 라운드=fight["turn"], 양측생존제한=int(min(fight["hp"]) > 0))
    return metrics


def scenarios(suite):
    if suite == "quick":
        for tier in TIERS:
            yield f"PVP/{tier}/펫2/크루2", dict(mode="pvp", tier=tier, count=2, crew_count=2)
        return
    for tier in TIERS:
        for count in (0, 1, 2):
            for crew in (0, 1, 2):
                yield f"PVP/{tier}/펫{count}/크루{crew}", dict(mode="pvp", tier=tier, count=count, crew_count=crew)
        yield f"PVP/{tier}/동일합산전투력/펫0/크루0", dict(mode="pvp", tier=tier, count=0, crew_count=0, equal=True)
        for bear, count in ((True, 0), (True, 2), (False, 0)):
            for boss in (False, True):
                yield f"PVE/{tier}/{'곰' if bear else '습격자'}/펫{count}/{'보스' if boss else '일반'}", dict(mode="pve", tier=tier, count=count, boss=boss, bear=bear)
        for ratio in (2, 4):
            for boss in (False, True):
                yield f"PVE한계/{tier}/펫2/적전투력{ratio}배/{'보스' if boss else '일반'}", dict(mode="pve", tier=tier, count=2, boss=boss, ratio=ratio)
    for stress in ("방어", "관통", "회복", "대기", "저주"):
        yield f"극단/30레벨/{stress}/펫2/크루2", dict(mode="pvp", tier="상위", count=2, crew_count=2, stress=stress)
    for bear_tier, crew_tier in (("하위", "상위"), ("상위", "하위")):
        yield f"격차/곰{bear_tier}/크루{crew_tier}", dict(mode="pvp", tier=bear_tier, count=2, crew_count=2, bear_tier=bear_tier, crew_tier=crew_tier)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=20261207)
    parser.add_argument("--suite", choices=("full", "quick", "stress"), default="full")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--original", action="store_true", help="백업한 수정 전 전투 엔진으로 실행")
    args = parser.parse_args()
    if args.count < 1:
        parser.error("횟수는 1 이상이어야 합니다.")
    rows = []
    for name, config in scenarios(args.suite):
        if args.suite == "stress" and not config.get("stress"):
            continue
        seed = args.seed + int.from_bytes(hashlib.sha256(name.encode()).digest()[:8], "big")
        build_rng, combat_rng = random.Random(seed), random.Random(seed+1)
        trials = []
        # 표본 생성과 전투 난수를 분리해 전투 공식이 바뀌어도 동일한 표본을 비교한다.
        for _ in range(args.count):
            original_new = pets.new_pet
            def new_pet(grade):
                with patch.object(secrets, "randbelow", build_rng.randrange), patch.object(secrets, "choice", build_rng.choice), patch.object(secrets, "token_hex", lambda n: f"{build_rng.getrandbits(n*8):0{n*2}x}"):
                    return original_new(grade)
            with patch.object(secrets, "randbelow", combat_rng.randrange), patch.object(pets, "new_pet", new_pet):
                trial = (pvp_trial if config["mode"] == "pvp" else pve_trial)(build_rng, **{k:v for k,v in config.items() if k != "mode"})
                trials.append(trial)
        rounds = sorted(t["라운드"] for t in trials)
        wins = sum(t["승리"] for t in trials)
        proportion = wins / args.count
        denom = 1 + 1.96**2 / args.count
        center = (proportion + 1.96**2 / (2*args.count)) / denom
        half = 1.96*math.sqrt(proportion*(1-proportion)/args.count + 1.96**2/(4*args.count**2)) / denom
        row = dict(조건=name, 횟수=args.count, 승률=round(proportion*100, 2),
                   표본해시=hashlib.sha256(''.join(t['표본해시'] for t in trials).encode()).hexdigest(),
                   승률구간95=[round(max(0, center-half)*100, 2), round(min(1, center+half)*100, 2)],
                   평균라운드=round(statistics.mean(rounds), 2), 중앙라운드=statistics.median(rounds),
                   라운드95=rounds[math.ceil(len(rounds)*.95)-1],
                   제한도달률=round(sum(t["제한도달"] for t in trials)/args.count*100, 2),
                   동시사망률=round(sum(t["동시사망"] for t in trials)/args.count*100, 2),
                   최대단발피해비율=round(max(t["최대단발피해비율"] for t in trials), 3),
                   평균행동불가=round(statistics.mean(t["행동불가"] for t in trials), 2),
                   저주발동횟수=sum(t["저주발동"] for t in trials))
        rows.append(row)
        print(json.dumps(row, ensure_ascii=False), flush=True)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    payload = dict(기준="1~10 / 11~20 / 21~30레벨, 실제 유저 분포 아님, 자동 전투", seed=args.seed, 수정전엔진=args.original,
                   전투구조="기존 공유 체력·크루 교대" if args.original else "PVP 전투원별 개인 체력·라운드당 개별 행동",
                   표본정의={"구간": TIERS, "스탯": "레벨당 4포인트를 모두 힘에 배분", "장비": "하위 흔적0~14/포스0~5, 중위14~35/5~15, 상위35~70/15~30",
                          "펫장비": "하위 보너스0~10/레어잠재, 중위10~40/레어~유니크, 상위40~80/유니크~레전더리",
                          "추출": "각 범위 균등 추출, 세공 2칸, 사용 가능한 스킬·패시브 무작위 선택. 실제 뽑기 빈도와 다름",
                          "극단": "양측 모두30레벨/포스30/흔적70/최대세공. 북극곰은 최대장비 레전더리 펫2마리",
                          "크루": "표기 숫자는 대장을 제외한 추가 인원. 크루2이면 습격자 총3명이며 이것이 최대",
                          "개인전": "수정 후 PVP는 전투원마다 개인 HP·전투력·차례를 사용. 펫 기본 HP는 노말·레어 112, 에픽 이상 100이며 등급에 따라 본체 전투력 상속을 제한",
                          "대상": "수정 후 자동 전투는 불사·방벽·보호막·방어 효과를 고려해 예상 처치가 빠른 상대 선택",
                          "PVE": "본체 전투력에 가까운 층, 보스는 가까운10층 단위. 펫 전력을 적 전투력에 합산하지 않음"},
                   소스해시={name: hashlib.sha256(((Path(ORIGINAL.name)/name) if ORIGINAL and name in ("pvp.py", "pets.py", "tower.py", "raid.py", "token_game.py") else ROOT/name).read_bytes()).hexdigest() for name in ("pvp.py", "pets.py", "tower.py", "carving.py", "raid.py", "token_game.py", "tools/balance_sim.py")},
                   총전투수=len(rows)*args.count, 결과=rows)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"저장 완료: {args.output} / 총 {len(rows)*args.count:,}회", flush=True)


if __name__ == "__main__":
    main()
