"""대장 포함 습격자 최대 3명 대 북극곰·펫: 모든 전투원이 개인 체력과 차례를 갖는다."""
from copy import deepcopy
import secrets

import pets
import raid
import tower

PREP_SECONDS = 180
TURN_SECONDS = 15
AUTO_SECONDS = 2.5
SHOW_SECONDS = 60
MAX_ROUNDS = 60
LOCKS, LOCK_SECONDS = 5, 3600
WEAKEN, WEAK_SECONDS = 15, 3600
GUARD_SECONDS = 1800
DEFENCE = 15
REWARDS = {True: (200, 150), False: (0, 0)}
CREW_REWARD_RATES = {1: 200, 2: 150, 3: 100}
REWARD_DAILY = 3
REPEAT_REWARD_RATES = (100, 50)
DEFENCE_DAILY = 3
DEFENCE_SEASON_CAP = 90
DEFENCE_LIFETIME_CAP = 180


def unit(id, name, power, level, climb, **look):
    actives, passives = tower.loadout(climb or {}, power, level)
    return dict(id=id, name=name, power=power, level=level, actives=actives, passives=passives, cd={}, **look)


def prepare(one, side):
    one.update(side=side, kind="player", buffs={}, status={}, guard=False, undying=False, oath=False)
    one["stats"] = dict(one.get("stats", {}))
    one["max_hp"] = round(100 * (1.2 if "tough" in one["passives"] else 1)) + one["stats"].get("life", 0)
    one["hp"] = one["max_hp"]
    return one


def pet_unit(bear, pet, slot):
    grade = pet["grade"]
    power = bear["power"]
    if grade >= 2:
        inherit, grade_share = (.72, .55) if grade == 4 else (.62, .45)
        power = min(power, round(power * inherit + pets.POWER[grade] * grade_share))
    one = dict(id=f"pet:{bear['id']}:{slot}", name=pets.pet_name(pet), side=0, kind="pet", slot=slot,
               power=max(1, power), level=bear["level"],
               actives=list(pet["skills"]), passives=[], cd={}, stats={}, buffs={}, status={}, guard=False,
               undying=False, oath=False, pet=deepcopy(pet))
    # Pets without active or passive abilities need enough health to take a turn.
    base_hp = 112 if grade < 2 else 100
    state = dict(hp=[base_hp, 100], max=[base_hp, 100], stats=[{}, {}], pvp=True)
    pets.setup(state, [one["pet"]])
    one.update(hp=state["hp"][0], max_hp=state["max"][0], stats=state["stats"][0], mods=state["mods"])
    one["stats"]["speed"] = one["stats"].get("speed", 0) + 5
    one["pet"] = state["pet"]
    one["cd"] = one["pet"]["cd"]
    return one


def begin(live, bear, crew, now):
    if not 1 <= len(crew) <= raid.RAID_MAX:
        raise ValueError(f"습격자는 대장을 포함해 1~{raid.RAID_MAX}명이어야 합니다.")
    bear, crew = deepcopy(bear), deepcopy(crew)
    crew_power = raid.team_power(crew[0]["power"], [member["power"] for member in crew[1:]])
    for member in crew:
        member["power"] = crew_power
    group = bear.get("pets") or ([bear["pet"]] if bear.get("pet") else [])
    units = [prepare(bear, 0), *(pet_unit(bear, pet, slot) for slot, pet in enumerate(group[:pets.MAX_OUT])),
             *(prepare(member, 1) for member in crew)]
    if len({one["id"] for one in units}) != len(units):
        raise ValueError("같은 전투원이 중복 참가할 수 없습니다.")
    live.update(phase="fight", units=units, crew_power=crew_power, last=now, seq=0, log=[], round=0,
                fight=dict(pvp=True, individual=True, turn=0))
    schedule(live)
    summary(live)


def schedule(live):
    live["order"] = [one["id"] for one in sorted((one for one in live["units"] if one["hp"] > 0),
        key=lambda one: (one["stats"].get("speed", 0), secrets.randbelow(1_000_000)), reverse=True)]
    live["cursor"] = 0
    live["side"] = actor(live)["side"]


def actor(live):
    return next(one for one in live["units"] if one["id"] == live["order"][live["cursor"]])


def targets(live, acting=None):
    acting = acting or actor(live)
    return [one for one in live["units"] if one["hp"] > 0 and one["side"] != acting["side"]]


def pick_target(live, acting=None):
    """체력 1의 불사·방벽에 공격을 낭비하지 않고 예상 처치가 빠른 적을 고른다."""
    acting = acting or actor(live)
    def cost(one):
        ratio = (max(1, acting["power"]) / max(1, one["power"])) ** .5
        reduction = (.3 if one["guard"] else 1) * (.65 if one["buffs"].get("armor") else 1)
        reduction *= 1 - one.get("mods", {}).get("def", 0) / 100
        effective = (one["hp"] + one["status"].get("shield", {}).get("hp", 0)) / max(.05, reduction)
        return (bool(one["status"].get("undead")), effective / (18 * ratio) + one["status"].get("ward", 0), one["id"])
    return min(targets(live, acting), key=cost)


def summary(live):
    # 합계는 기존 관전 애니메이션 호환용 통계다. 피해·회복에는 개인 체력만 사용한다.
    live["fight"].update(hp=[sum(max(0, one["hp"]) for one in live["units"] if one["side"] == side) for side in (0, 1)],
        max=[sum(one["max_hp"] for one in live["units"] if one["side"] == side) for side in (0, 1)],
        ours=sum(one["power"] for one in live["units"] if one["side"] == 0),
        power=live.get("crew_power", sum(one["power"] for one in live["units"] if one["side"] == 1)),
        buffs=[{}, {}], guard=[False, False], status=[{}, {}], turn=live["round"])


def context(live, acting, target):
    zero, one = (acting, target) if acting["side"] == 0 else (target, acting)
    pet = zero.get("pet") if zero["kind"] == "pet" else None
    return dict(ours=zero["power"], power=one["power"], hp=[zero["hp"], one["hp"]], max=[zero["max_hp"], one["max_hp"]],
        stats=[zero["stats"], one["stats"]], buffs=[zero["buffs"], one["buffs"]], guard=[zero["guard"], one["guard"]],
        status=[zero["status"], one["status"]], passives=zero["passives"], foe_passives=one["passives"],
        undying=zero["undying"], foe_undying=one["undying"], oath=zero["oath"], ward_ready=zero.get("ward_ready", 0),
        pets=[pet] if pet else [], pet=pet, pet_slot=zero.get("slot", 0), mods=zero.get("mods", {}),
        turn=live["round"], cd=acting["cd"], actives=acting["actives"], pvp=True, pvp_individual=True), (zero, one)


def save_context(state, pair, acting):
    for side, one in enumerate(pair):
        one.update(hp=max(0, state["hp"][side]), buffs=state["buffs"][side], status=state["status"][side], guard=state["guard"][side],
                   undying=state["undying" if side == 0 else "foe_undying"])
    pair[0].update(oath=state["oath"], ward_ready=state.get("ward_ready", 0))
    if acting["kind"] == "pet":
        acting["cd"] = acting["pet"]["cd"]
    else:
        acting["cd"] = state["cd"]


def age(one):
    status = one["status"]
    for kind in ("stun", "silence", "mark", "link", "control_guard"):
        if status.get(kind):
            status[kind] -= 1
            if not status[kind]:
                del status[kind]
    if status.get("shield"):
        status["shield"]["turns"] -= 1
        if status["shield"]["turns"] <= 0:
            del status["shield"]
    one["buffs"] = {key: left - 1 for key, left in one["buffs"].items() if left > 1}


def play(live, skill, target_id=None):
    if live["phase"] != "fight":
        raise ValueError("진행 중인 전투가 없습니다.")
    acting = actor(live)
    choices = targets(live, acting)
    target = next((one for one in choices if one["id"] == target_id), None) if target_id is not None else pick_target(live, acting)
    if target is None:
        raise ValueError("살아 있는 상대 전투원을 선택하세요.")
    if acting["kind"] != "pet" and skill != "auto" and (skill not in ("strike", *acting["actives"]) or acting["cd"].get(skill)):
        raise ValueError("지금 쓸 수 없는 스킬입니다.")
    acting["guard"] = False
    state, pair = context(live, acting, target)
    side, events = acting["side"], []
    burn = state["status"][side].get("burn")
    if burn:
        state["hp"][side] -= burn["dmg"]
        burn["turns"] -= 1
        if burn["turns"] <= 0:
            del state["status"][side]["burn"]
        event = dict(by=1-side, skill="burn_tick", dmg=burn["dmg"], source_id=burn.get("source_id",pair[1-side]["id"]))
        tower.survive(state, event, side)
        pets.hold(state, side, event)
        events.append({**event, "hp": list(state["hp"])})
    if state["hp"][side] > 0:
        if pets.skip(state, side, events):
            acting["cd"] = {key: left - 1 for key, left in acting["cd"].items() if left > 1}
            state["cd"] = acting["cd"]
            if acting["kind"] == "pet":
                acting["pet"]["cd"] = acting["cd"]
        elif acting["kind"] == "pet":
            if acting.get("mods", {}).get("regen"):
                tower.heal(state, 0, acting["max_hp"] * acting["mods"]["regen"] / 100, events, "regen")
            if pets.silenced(state, 0):
                acting["pet"]["cd"] = {key: left - 1 for key, left in acting["pet"]["cd"].items() if left > 1}
                pets.pet_hit(state, 1, events, "pet_strike", tower.hit)
            else:
                pets.move(state, events, tower.hit)
        else:
            tower.use(state, side, "strike" if pets.silenced(state, side) else skill, events)
    for index in (0, 1):
        previous = state["hp"][index]
        event = dict(by=1-index, skill="undying")
        tower.survive(state, event, index)
        pets.hold(state, index, event)
        if state["hp"][index] > previous:
            events.append({**event, "hp": list(state["hp"])})
    if any(event.get("skill")=="inflict_burn" for event in events):
        state["status"][1]["burn"]["source_id"] = acting["id"]
    save_context(state, pair, acting)
    # 불사는 해당 전투원 자신의 차례를 기준으로 소모한다. 동료의 차례로 단축되지 않는다.
    undead = acting["status"].get("undead")
    if undead:
        acting["status"]["undead"] -= 1
        if not acting["status"]["undead"]:
            del acting["status"]["undead"]
            acting["hp"] = 0
            events.append(dict(by=1-side, skill="undead_end", hp=[one["hp"] for one in pair]))
    age(acting)
    for event in events:
        by = event["by"]
        event.update(source_id=event.get("source_id",pair[by]["id"]), target_id=pair[1-by]["id"], target_max=pair[1-by]["max_hp"],
                     personal_hp={one["id"]: max(0, value) for one, value in zip(pair, event["hp"])})
        event["hp"] = [sum(max(0, event["personal_hp"].get(one["id"], one["hp"])) for one in live["units"] if one["side"] == team) for team in (0, 1)]
    live["seq"] += 1
    live["log"] = [*live["log"], dict(seq=live["seq"], side=side, who=acting["id"], target=target["id"], events=events)][-30:]
    summary(live)
    alive = [any(one["hp"] > 0 for one in live["units"] if one["side"] == team) for team in (0, 1)]
    if not all(alive):
        live.update(phase="done", won=not alive[0] and alive[1])
        return events
    live["cursor"] += 1
    while live["cursor"] < len(live["order"]) and actor(live)["hp"] <= 0:
        live["cursor"] += 1
    if live["cursor"] >= len(live["order"]):
        live["round"] += 1
        if live["round"] >= MAX_ROUNDS:
            live["cursor"] = len(live["order"]) - 1
            live.update(phase="done", won=False)
        else:
            schedule(live)
    if live["phase"] == "fight":
        live["side"] = actor(live)["side"]
    summary(live)
    return events


def due(live, present):
    acting = actor(live)
    return live["last"] + (TURN_SECONDS if acting["kind"] == "player" and present(acting["id"]) else AUTO_SECONDS)


def advance(live, now, present):
    while live["phase"] == "fight" and now >= due(live, present):
        live["last"] = due(live, present)
        play(live, "auto")
        if live["phase"] == "fight" and actor(live)["kind"] == "player" and present(actor(live)["id"]):
            live["last"] = max(live["last"], now)


def choose(live, user, skill, now, target=None):
    if live["phase"] != "fight" or actor(live)["kind"] != "player" or actor(live)["id"] != user:
        raise ValueError("지금은 내 차례가 아닙니다.")
    play(live, skill, target)
    live["last"] = now
