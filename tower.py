"""빙하 탑: floors of guardian fish that only combat power gets past."""
import datetime
import secrets
import time
from copy import deepcopy

import carving
import pets
from fishing import FISH

TICKETS, TICKET_SECONDS = 5, 3600  # every fight takes a ticket; one comes back an hour, so even the strongest climbs slowly
BOSS_EVERY, BOSS_MILEAGE, SEASON_MILEAGE = 10, 15, 2  # SEASON_MILEAGE per floor reached when a season ends
FIRST_SEASON_END = datetime.date(2027, 1, 1)  # then a season per calendar month
ACTIONS = ("tower_fight", "tower_turn", "tower_flee", "tower_skills", "tower_claim")
LADDER = sorted(FISH.values(), key=lambda fish: (fish["value"], fish["id"]))  # weaker guardians first


def guardian(floor, *, raider=False):
    fish = LADDER[min(len(LADDER) - 1, (floor - 1) * len(LADDER) // 60)]
    power = round(1.13 ** min(floor, 30) * 1.075 ** max(0, floor - 30))
    if raider and floor <= 20:
        power = max(power, 1 + (floor + 1) // 2 + max(0, floor - 10) // 5)
    return dict(floor=floor, power=power, fish=fish["id"], name=fish["name"], boss=floor % BOSS_EVERY == 0)


def boss_tokens(floor):
    """Daily tokens for a boss: 10F 10, 20F 30, 30F 50, then 20 more every ten floors."""
    return 2 * floor - 10 if floor % BOSS_EVERY == 0 else 0


def rewards(floor):
    # Tokens grow with square roots so a strong climber does not run away with the economy; XP grows a little faster every floor.
    boss = floor % BOSS_EVERY == 0
    mileage = BOSS_MILEAGE + max(0, floor - 30) if boss else 0
    return dict(coins=round(20 * floor ** .5), xp=round(4 * floor ** 1.1), mileage=mileage, tokens=boss_tokens(floor))


def daily(floor):
    return round(6 * floor ** .5)


def season(day):
    """Season number and the date it ends, for a Korean day number."""
    date = datetime.date(1970, 1, 1) + datetime.timedelta(days=day)
    if date < FIRST_SEASON_END:
        return 1, FIRST_SEASON_END
    months = (date.year - FIRST_SEASON_END.year) * 12 + date.month - 1
    end = datetime.date(FIRST_SEASON_END.year + (months + 1) // 12, (months + 1) % 12 + 1, 1)
    return 2 + months, end


# Actives unlock with combat power, passives with level. "strike" is always there and takes no slot.
SKILLS = {
    "strike": dict(name="얼음 발톱", power=0, cd=0, kind="attack", mult=1, text="기본 공격"),
    "frost_slash": dict(name="서리 베기", power=1, cd=2, kind="attack", mult=1.6, text="1.6배 피해"),
    "ice_wall": dict(name="빙벽", power=10, cd=3, kind="guard", text="이번 턴 받는 피해 70% 감소"),
    "aurora_heal": dict(name="오로라 치유", power=30, cd=4, kind="heal", text="최대 체력 25% 회복"),
    "frost_armor": dict(name="서리 갑옷", power=60, cd=5, kind="armor", text="3턴 동안 받는 피해 35% 감소"),
    "war_cry": dict(name="투지의 포효", power=100, cd=5, kind="rage", text="3턴 동안 주는 피해 40% 증가"),
    "purify": dict(name="정화의 눈보라", power=160, cd=4, kind="dispel", mult=1.2, text="적의 이로운 효과를 모두 지우고 1.2배 피해"),
    "blood_ice": dict(name="흡혈 얼음송곳", power=250, cd=3, kind="drain", mult=1.25, text="1.25배 피해, 준 피해의 40% 회복"),
    "glacier_fall": dict(name="빙하 붕괴", power=400, cd=6, kind="attack", mult=2.6, text="2.6배 피해"),
}
PASSIVES = {
    "tough": dict(name="강인함", level=1, text="최대 체력 +20%"),
    "sharp": dict(name="예리함", level=5, text="주는 피해 +10%"),
    "crit": dict(name="치명타", level=10, text="12% 확률로 1.5배 피해"),
    "dodge": dict(name="눈보라 걸음", level=15, text="10% 확률로 공격 회피"),
    "regen": dict(name="재생", level=20, text="내 턴마다 최대 체력 4% 회복"),
    "thorns": dict(name="가시 얼음", level=25, text="받은 피해의 20% 반사"),
    "undying": dict(name="불굴", level=30, text="전투마다 한 번, 50% 확률로 쓰러질 피해를 체력 1로 버팀"),
    "rhythm": dict(name="냉기 축적", level=35, text="3턴째마다 주는 피해 +25%"),
    "executioner": dict(name="처형자", level=40, text="체력 25% 이하인 적에게 피해 +15%"),
}
# Guardians learn more tricks as the tower rises: floor each one appears from, cooldown, name, what it does.
FOE_SKILLS = {
    "scales": (3, 4, "단단한 비늘", "3턴 동안 받는 피해 35% 감소"),
    "charge": (8, 4, "꼬리 강타 준비", "다음 턴에 2.2배 강타. 빙벽으로 막거나 정화로 끊을 수 있음"),
    "frenzy": (12, 5, "광폭화", "3턴 동안 주는 피해 40% 증가"),
    "tide": (18, 5, "재생의 물결", "체력 20% 회복"),
    "chill": (25, 4, "서리 숨결", "약한 공격과 함께 2턴 동안 내 피해 30% 감소"),
    "backwash": (32, 4, "역류", "내 이로운 효과를 모두 지움"),
    "bleed": (40, 4, "가시 지느러미", "공격과 함께 3턴 동안 매 턴 최대 체력 5% 피해"),
    "ice_pierce": (15, 4, "송곳니 돌진", "막기와 방어를 무시하는 공격"),
}
DEBUFFS = ("chill", "bleed")
ACTIVE_SLOTS, BUFF_TURNS = 3, 3

# Name, signature move, moves at 25F and 40F, HP multiplier, combat stats.
GUARDIAN_PROFILES = (
    ("철갑 파수꾼", "scales", "tide", "backwash", 1.12, {"block": 12}),
    ("빙각 돌격수", "charge", "frenzy", "ice_pierce", .90, {"speed": 5}),
    ("서리 사냥꾼", "chill", "ice_pierce", "bleed", .94, {"speed": 8, "crit": 5}),
    ("심해 주술사", "backwash", "bleed", "tide", .94, {"counter": 8}),
)


def encounters(floor, *, raider=False):
    final = guardian(floor, raider=raider)
    if floor < 15:
        return [final | {"kit": foe_kit(floor, final["boss"])}]
    size = 3 if final["boss"] else 2
    start = (floor - 15) % len(GUARDIAN_PROFILES)
    waves = []
    for index in range(size):
        name, signature, advanced, elite, health, stats = GUARDIAN_PROFILES[(start + index) % len(GUARDIAN_PROFILES)]
        boss = final["boss"] and index == size - 1
        fish_index = (floor - 1) * len(LADDER) // 60
        fish = LADDER[min(len(LADDER) - 1, fish_index + (index + 1) * 3)]
        kit = [signature]
        if signature == "backwash":
            kit.append("chill")
        if floor >= 25:
            kit.append(advanced)
        if floor >= 40:
            kit.append(elite)
        if boss:
            kit.extend(skill for skill in ("frenzy", "tide") if skill not in kit)
        waves.append(dict(final, boss=boss, name=f"{name} · {final['name']}" if boss else name,
                          fish=final["fish"] if boss else fish["id"],
                          power=max(1, round(final["power"] * (1 if index == size - 1 else .70 + index * .12))),
                          kit=kit, health_factor=health * (.86 if index == size - 1 else .61),
                          profile_stats=stats, signature=signature))
    return waves


def passive_slots(level):
    return 1 + (level >= 20) + (level >= 35)


def loadout(tower, power, level):
    """The saved skills that are still unlocked, or the first unlocked ones."""
    saved = tower.get("skills", {})
    actives = [id for id in SKILLS if id != "strike" and SKILLS[id]["power"] <= power]
    passives = [id for id in PASSIVES if PASSIVES[id]["level"] <= level]
    pick = lambda chosen, open, slots: [id for id in chosen if id in open][:slots] if chosen is not None else open[:slots]
    return pick(saved.get("active"), actives, ACTIVE_SLOTS), pick(saved.get("passive"), passives, passive_slots(level))


def roll(chance):
    return secrets.randbelow(100) < chance


def passives(fight, side):
    """Side 0 is us; a guardian has none, a PVP opponent brings its own."""
    return fight["passives"] if side == 0 else fight.get("foe_passives", ())


def guardian_stats(floor, boss):
    """Guardians get quicker and steadier as the tower rises; bosses strike back."""
    return dict(speed=floor // 3, block=min(25, floor // 3), counter=10 if boss else 0)


def hit(fight, by, mult, events, skill, pierce=False, crit=0, pet=False, riposte=False):
    """One blow from side `by` (0 = us) with every buff, passive, carving, pet option and condition. Adds its event."""
    foe = 1 - by
    mine, theirs = passives(fight, by), passives(fight, foe)
    carved, guard = fight.get("stats", [{}, {}])[by], fight.get("stats", [{}, {}])[foe]
    event = dict(by=by, skill=skill, **({"pet": True, "slot": fight.get("pet_slot", 0)} if pet else {}))
    if ("dodge" in theirs and roll(10)) or (pets.dodge_chance(fight, foe) > 0 and roll(pets.dodge_chance(fight, foe))):
        events.append({**event, "dodge": True, "hp": list(fight["hp"])})
        return 0
    attack, defence = (fight["ours"], fight["power"]) if by == 0 else (fight["power"], fight["ours"])
    damage = 18 * (max(1, attack) / max(1, defence)) ** .5 * (95 + secrets.randbelow(11)) / 100 * mult
    damage *= 1.4 if fight["buffs"][by].get("rage") else 1
    damage *= .7 if fight["buffs"][by].get("chill") else 1
    own = [] if pet else mine  # the bear's passives are its own, not the pet's
    damage *= 1.1 if "sharp" in own else 1
    damage *= 1.25 if "rhythm" in own and fight["turn"] % 3 == 2 else 1
    damage *= 1.15 if "executioner" in own and fight["hp"][foe] <= fight["max"][foe] * .25 else 1
    damage, chance, strength = pets.outgoing(fight, by, damage, (12 if "crit" in own else 0) + crit + carved.get("crit", 0), carving.CRIT)
    # 막기 is its own roll: a blocked blow cannot crit however high the crit chance. Piercing blows and marks get past it.
    block = 0 if pierce else min(100, guard.get("block", 0)) - 20 * bool(fight.get("status", [{}, {}])[foe].get("mark"))
    if block > 0 and roll(block):
        damage, event["blocked"] = damage * carving.BLOCKED, True
    elif chance > 0 and roll(min(100, chance)):
        damage, event["crit"] = damage * strength, True
    if carved.get("weak", 0) > 0 and roll(min(100, carved["weak"])):
        damage, event["weak"] = damage * carving.WEAK, True
        if not pet and not riposte and (by == 0 or fight.get("pvp")):  # the attacker's skills come a turn closer
            fight["cd"] = {id: left - 1 for id, left in fight["cd"].items() if left > 1}
    damage = pets.guard_hit(fight, by, max(1, round(pets.incoming(fight, by, damage, pierce))), pierce, event)
    fight["hp"][foe] -= damage
    event["dmg"] = damage
    if "thorns" in theirs and damage:
        event["reflect"] = max(1, damage // 5)
        fight["hp"][by] -= event["reflect"]
    survive(fight, event, foe)
    pets.after_hit(fight, by, damage, event)
    events.append({**event, "hp": list(fight["hp"])})
    if foe == 0 and damage and not pet:
        pets.counter(fight, events, hit)
    if damage and not riposte and min(fight["hp"]) > 0 and guard.get("counter", 0) > 0 and roll(min(100, guard["counter"])):
        hit(fight, foe, .5, events, "riposte", riposte=True)
    return damage


def survive(fight, event, side=0):
    """불굴: once a fight, a coin flip keeps a side standing at 1."""
    used = "undying" if side == 0 else "foe_undying"
    if fight["hp"][side] <= 0 and "undying" in passives(fight, side) and not fight.get(used):
        fight[used] = True
        if roll(50):
            fight["hp"][side], event["undying"] = 1, True


def heal(fight, side, amount, events, skill, by=None):
    gained = pets.recovery(fight, side, amount)
    fight["hp"][side] += gained
    events.append(dict(by=side if by is None else by, skill=skill, heal=gained, hp=list(fight["hp"])))


def choose(fight, side=0):
    """The skill auto battle picks: survive first, then strip the foe, then buff, then the hardest hit."""
    ready = [id for id in fight["actives"] if not fight["cd"].get(id)]
    hp, most, mine, theirs = fight["hp"][side], fight["max"][side], fight["buffs"][side], fight["buffs"][1 - side]
    charging = side == 0 and fight.get("charging")
    hurting = any(mine.get(debuff) for debuff in DEBUFFS)
    wants = [("ice_wall", charging), ("purify", charging or hurting), ("aurora_heal", hp < most * .45 and pets.recovery(fight, side, most * .25) > 0),
             ("ice_wall", theirs.get("rage", 0) > 0 or hp < most * .3), ("purify", any(theirs.values())), ("war_cry", not mine.get("rage")), ("frost_armor", not mine.get("armor")),
             ("glacier_fall", True), ("blood_ice", True), ("frost_slash", True)]
    return next((id for id, good in wants if good and id in ready), "strike")


def use(fight, side, skill, events):
    """One player-side move by `side` with the skills in fight["actives"] and cooldowns in fight["cd"]."""
    if skill == "auto":
        skill = choose(fight, side)
    if skill not in ("strike", *fight["actives"]) or fight["cd"].get(skill):
        raise ValueError("지금 쓸 수 없는 스킬입니다.")
    foe = 1 - side
    fight["cd"] = {id: left - 1 for id, left in fight["cd"].items() if left > 1}
    regen = 4 * ("regen" in passives(fight, side)) + (fight.get("mods", {}).get("regen", 0) if side == 0 else 0)
    if regen and fight["hp"][side] < fight["max"][side]:
        heal(fight, side, fight["max"][side] * regen / 100, events, "regen")
    info = SKILLS[skill]
    kind = info["kind"]
    if kind == "attack":
        hit(fight, side, info["mult"], events, skill)
    elif kind == "drain":
        heal(fight, side, hit(fight, side, info["mult"], events, skill) * .4, events, skill)
    elif kind == "heal":
        heal(fight, side, fight["max"][side] * .25, events, skill)
    elif kind == "guard":
        fight["guard"][side] = True
        events.append(dict(by=side, skill=skill, buff="guard", hp=list(fight["hp"])))
    elif kind in ("armor", "rage"):
        fight["buffs"][side][kind] = BUFF_TURNS
        events.append(dict(by=side, skill=skill, buff=kind, hp=list(fight["hp"])))
    elif kind == "dispel":
        gone = [buff for buff, left in fight["buffs"][foe].items() if left] + ["charge"] * bool(side == 0 and fight.get("charging"))
        cleansed = [debuff for debuff in DEBUFFS if fight["buffs"][side].pop(debuff, None)]
        fight["buffs"][foe] = {}
        if side == 0:
            fight["charging"] = False
        events.append(dict(by=side, skill=skill, dispelled=gone, cleansed=cleansed, hp=list(fight["hp"])))
        hit(fight, side, info["mult"], events, skill)
    if info["cd"]:
        fight["cd"][skill] = info["cd"]


def turn(fight, skill):
    """Our move, then the guardian's. Returns the events in order."""
    events = []
    fight["wave_turn"] = fight.get("wave_turn", 0) + 1

    # A guard lasts until the other side has moved, whichever side goes first.
    def ours():
        if min(fight["hp"]) > 0:
            use(fight, 0, skill, events)
            pets.turn(fight, events, hit)
        fight["guard"][1] = False

    def theirs():
        if min(fight["hp"]) > 0 and not pets.skip(fight, 1, events):
            foe_turn(fight, events)
        fight["guard"][0] = False

    for move in (theirs, ours) if fight.get("foe_first") else (ours, theirs):  # the faster side moves first
        move()
    if fight["buffs"][0].get("bleed") and min(fight["hp"]) > 0:
        tick = max(1, round(fight["max"][0] * .05))
        fight["hp"][0] -= tick
        event = dict(by=1, skill="bleed_tick", dmg=tick)
        survive(fight, event)
        pets.hold(fight, 0, event)
        events.append({**event, "hp": list(fight["hp"])})
    pets.tick(fight, events)
    for side in (0, 1):
        fight["buffs"][side] = {buff: left - 1 for buff, left in fight["buffs"][side].items() if left > 1}
    fight["turn"] += 1
    if fight["hp"][0] > 0 >= fight["hp"][1] and fight.get("wave", 1) < len(fight.get("waves", ())):
        enter_wave(fight, fight["wave"] + 1)
        recovered = pets.recovery(fight, 0, fight["max"][0] * .15)
        fight["hp"][0] += recovered
        events.append(dict(by=0, skill="wave_start", wave=fight["wave"], heal=recovered, hp=list(fight["hp"])))
    return events


def foe_kit(floor, boss):
    """Bosses know the next trick up a few floors early."""
    return [id for id, (since, *_) in FOE_SKILLS.items() if id != "ice_pierce" and floor + 6 * boss >= since]


def foe_choice(fight):
    """What the guardian does: answer our buffs, save itself, press when we are low, else bite."""
    kit, cd, ours, its = fight["kit"], fight["fcd"], fight["buffs"][0], fight["buffs"][1]
    hp, most, our_hp = fight["hp"][1], fight["max"][1], fight["hp"][0] / fight["max"][0]
    ready = lambda id: id in kit and not cd.get(id)
    signature = fight.get("signature")
    if signature and fight.get("wave_turn", 0) == 1:
        if signature != "backwash" or any(ours.get(buff) for buff in ("rage", "armor")):
            return signature
        return "chill"
    wants = [("tide", hp < most * .35), ("backwash", ours.get("rage") or ours.get("armor")),
             ("scales", ours.get("rage") and not its.get("armor")), ("frenzy", our_hp < .5 and not its.get("rage")),
             ("charge", not fight["guard"][0] and roll(55)), ("chill", not ours.get("chill") and roll(60)),
             ("bleed", not ours.get("bleed") and roll(60)), ("ice_pierce", ready("ice_pierce") and (fight["guard"][0] or ours.get("armor") or roll(35))),
             ("scales", not its.get("armor") and hp < most * .7 and roll(40))]
    return next((id for id, good in wants if good and ready(id)), "bite")


def foe_turn(fight, events):
    fight["fcd"] = {id: left - 1 for id, left in fight["fcd"].items() if left > 1}
    base = 1.4 if fight["boss"] else min(1.85, 1.3 + .055 * fight["floor"])  # the first floors go easy on newcomers
    if fight.get("charging"):
        fight["charging"] = False
        return hit(fight, 1, base * 2.2, events, "tail_slam")
    skill = "bite" if pets.silenced(fight, 1) else foe_choice(fight)
    if skill != "bite":
        fight["fcd"][skill] = FOE_SKILLS[skill][1]
    if skill == "tide":
        heal(fight, 1, fight["max"][1] * .2, events, skill)
    elif skill in ("scales", "frenzy"):
        kind = "armor" if skill == "scales" else "rage"
        fight["buffs"][1][kind] = BUFF_TURNS
        events.append(dict(by=1, skill=skill, buff=kind, hp=list(fight["hp"])))
    elif skill == "charge":
        fight["charging"] = True
        events.append(dict(by=1, skill=skill, buff="charge", hp=list(fight["hp"])))
    elif skill == "backwash":
        gone = [buff for buff in ("rage", "armor") if fight["buffs"][0].pop(buff, None)]
        events.append(dict(by=1, skill=skill, dispelled=gone, hp=list(fight["hp"])))
    elif skill in DEBUFFS:
        hit(fight, 1, base * (.6 if skill == "chill" else .8), events, skill)
        fight["buffs"][0][skill] = 2 + (skill == "bleed")
    elif skill == "ice_pierce":
        hit(fight, 1, base * .8, events, skill, pierce=True)
    else:
        hit(fight, 1, base, events, "bite")


def enter_wave(fight, wave):
    foe = fight["waves"][wave - 1]
    floor = foe["floor"]
    theirs = round(min(120, 90 + 3 * floor) * (1.4 if foe["boss"] else 1))  # early floors go easy on newcomers
    if fight["raider"] and 1 < floor <= 20:
        theirs += min(8, 2 * (floor - 1))
        if foe["boss"]:
            theirs += 8 + 2 * floor // 5
    fight.update(foe, wave=wave, wave_turn=0, signature=foe.get("signature"), fcd={}, charging=False)
    fight["max"][1] = fight["hp"][1] = round(theirs * foe.get("health_factor", 1))
    enemy_stats = guardian_stats(floor, foe["boss"])
    for key, value in foe.get("profile_stats", {}).items():
        enemy_stats[key] = enemy_stats.get(key, 0) + value
    fight["stats"][1] = enemy_stats
    fight["buffs"][1] = {}
    fight["guard"] = [False, False]
    fight["status"][1] = {}
    fight["foe_first"] = not carving.first(fight["stats"][0], fight["stats"][1])


def start(power, level, tower, floor, pet=None, stats=None, *, raider=False):
    actives, passives = loadout(tower, power, level)
    stats = dict(stats or {})
    ours = round(100 * (1.2 if "tough" in passives else 1)) + stats.get("life", 0)
    waves = encounters(floor, raider=raider)
    fight = dict(ours=power, actives=actives, passives=passives, hp=[ours, 1], max=[ours, 1], cd={},
                 buffs=[{}, {}], guard=[False, False], turn=0, undying=False, stats=[stats, {}],
                 raider=raider, waves=waves, wave_count=len(waves))
    pets.setup(fight, pet)
    enter_wave(fight, 1)
    return fight


def simulate(power, theirs, level=1, tower=None, floor=20, pet=None):
    """A whole auto battle against a guardian of power `theirs`; for tests and balance."""
    fight = {**start(power, level, tower or {}, floor, pet), "power": theirs}
    while min(fight["hp"]) > 0 and fight["turn"] < 60:
        turn(fight, "auto")
    return fight["hp"][1] <= 0


def tickets(tower, now):
    """Tickets held now, and when the next one started coming back (now when full)."""
    have, since = tower.get("tickets", TICKETS), tower.get("ticket_at", now)
    if have >= TICKETS:
        return TICKETS, now
    gained = max(0, int((now - since) // TICKET_SECONDS))  # a clock set back never takes tickets away
    have = min(TICKETS, have + gained)
    return have, now if have >= TICKETS else since + gained * TICKET_SECONDS


def progress(player, day):
    tower = player.setdefault("tower", {"floor": 0})
    number = season(day)[0]
    if tower.setdefault("season", number) != number:
        mileage = SEASON_MILEAGE * tower["floor"]
        player["mileage"] = player.get("mileage", 0) + mileage
        tower.update(season=number, floor=0, battle=None, fight=None, last=dict(season=tower["season"], floor=tower["floor"], mileage=mileage))
    return tower


def catalog(power, level):
    return dict(skill_list=[dict(id=id, unlocked=info["power"] <= power, **{k: v for k, v in info.items() if k != "mult"}) for id, info in SKILLS.items()],
                passive_list=[dict(id=id, unlocked=info["level"] <= level, **info) for id, info in PASSIVES.items()],
                foe_skills={id: name for id, (_, _, name, _) in FOE_SKILLS.items()},
                foe_notes=[dict(id=id, name=name, text=text, floor=since) for id, (since, _, name, text) in FOE_SKILLS.items()], active_slots=ACTIVE_SLOTS, passive_slots=passive_slots(level))


def view(player, power, level, day):
    tower = progress(deepcopy(player), day)  # a copy: the season payout is saved on the next action
    floor, (number, end) = tower["floor"], season(day)
    actives, passives = loadout(tower, power, level)
    have, since = tickets(tower, time.time())
    raider = "model" in player
    return dict(floor=floor, next=guardian(floor + 1, raider=raider), waves=encounters(floor + 1, raider=raider),
                reward=rewards(floor + 1), power=power, level=level, tickets=have, max_tickets=TICKETS,
                next_ticket=None if have >= TICKETS else since + TICKET_SECONDS, daily=daily(floor), claimable=floor > 0 and tower.get("claimed") != day,
                battle=tower.get("battle"), season=number, season_end=end.isoformat(), last=tower.get("last"),
                fight=tower.get("fight"), events=tower.get("events"), actives=actives, passives=passives,
                breakthrough=player.get("tower_marks", 0), **catalog(power, level))


def act(player, data, power, level, day, stats=None):
    tower = progress(player, day)
    floor, action = tower["floor"], data.get("action")
    fight = tower.get("fight")
    if action == "tower_claim":
        if not floor or tower.get("claimed") == day:
            raise ValueError("오늘 받을 탑 보상이 없습니다.")
        tower["claimed"] = day
        player["coins"] += daily(floor)
        return f"빙하 탑 일일 보상 · 토큰 +{daily(floor)}"
    if action == "tower_skills":
        active, passive = data.get("active"), data.get("passive")
        actives = [id for id, info in SKILLS.items() if id != "strike" and info["power"] <= power]
        passives = [id for id in PASSIVES if PASSIVES[id]["level"] <= level]
        if (not isinstance(active, list) or not isinstance(passive, list)
                or not all(isinstance(id, str) for id in [*active, *passive])
                or len(set(active)) < len(active) or len(set(passive)) < len(passive)
                or len(active) > ACTIVE_SLOTS or len(passive) > passive_slots(level)
                or any(id not in actives for id in active) or any(id not in passives for id in passive)):
            raise ValueError("해금한 스킬을 슬롯 수만큼 고르세요.")
        tower["skills"] = dict(active=active, passive=passive)
        return "스킬을 저장했습니다."
    if action == "tower_fight":
        if fight:
            raise ValueError("이미 전투 중입니다.")
        now = time.time()
        have, since = tickets(tower, now)
        if have < 1:
            raise ValueError(f"도전권이 없습니다. {int((since + TICKET_SECONDS - now) // 60) + 1}분 뒤에 1개 회복됩니다.")
        tower.update(tickets=have - 1, ticket_at=since)
        raider = "model" in player
        tower["fight"] = start(power, level, tower, floor + 1, None if raider else pets.companions(player), stats, raider=raider)
        tower["events"] = None
        return f"{floor + 1}층 수호자가 나타났습니다"
    if not fight:
        raise ValueError("전투 중이 아닙니다.")
    if action == "tower_flee":
        fight["hp"][0] = 0
        events = [dict(by=0, skill="flee", hp=list(fight["hp"]))]
    else:
        events = turn(fight, data.get("skill"))
    tower["events"] = dict(id=secrets.token_hex(4), list=events)
    if min(fight["hp"]) > 0:
        return ""
    won = fight["hp"][1] <= 0 and fight["hp"][0] > 0
    prize = rewards(fight["floor"]) if won else None
    if won:
        tower["floor"] = fight["floor"]
        player["coins"] += prize["coins"]
        player["xp"] = round(player["xp"] + prize["xp"], 2)
        player["mileage"] = player.get("mileage", 0) + prize["mileage"]
        # The watched player gets boss tokens on top of today's chat budget; raiders, who have none, as tokens.
        if "model" in player:
            player["coins"] += prize["tokens"]
        else:
            player["token_grant"] = player.get("token_grant", 0) + prize["tokens"]
        if fight["boss"] and fight["floor"] > player.get("tower_mark_floor", 0):
            player["tower_mark_floor"] = fight["floor"]
            player["tower_marks"] = player.get("tower_marks", 0) + 1
    tower["battle"] = dict(id=secrets.token_hex(4), won=won, prize=prize, floor=fight["floor"], name=fight["name"], boss=fight["boss"], fish=fight["fish"], power=fight["power"])
    tower["fight"] = None
    boss = f" · 보스 보상 +{prize['tokens']}" if won and prize["tokens"] else ""
    return f"{fight['floor']}층 돌파 · 토큰 +{prize['coins']}{boss}" if won else f"실패 · {fight['floor']}층 수호자에게 패배"
