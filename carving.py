"""세공 and armour: fixed options carved into weapons, armour and pet gear.

A carving is not a potential and enhancement does not raise it: its best roll depends only on the item's level.
Weapons take 속공, 치명타 and 약점 공격; armour takes 막기, 반격 and 생명력. Every item has two carving slots:
the first is free (carving it again costs RECARVE), the second costs SECOND_SLOT every time.

In a fight: the faster side moves first (a tie is a coin flip). A blow is first checked against the target's 막기,
on its own: a blocked blow does half damage and cannot crit. Only an unblocked blow rolls 치명타 (x1.5). 약점 공격
rolls on its own, ignores 막기, adds x1.3 on top of a crit, and brings the attacker's skills a turn closer.
반격 strikes back for half damage. 생명력 adds to maximum health.
"""
import secrets

# id: name, unit, best roll on a level 1 item, best roll on a level 100 item
WEAPON_STATS = {"speed": ("속공", "", 10, 23), "crit": ("치명타", "%", 5, 23), "weak": ("약점 공격", "%", 5, 20)}
ARMOR_STATS = {"block": ("막기", "%", 5, 30), "counter": ("반격", "%", 5, 20), "life": ("생명력", "", 10, 60)}
STATS = {**WEAPON_STATS, **ARMOR_STATS}
SLOTS, SECOND_SLOT, RECARVE = 2, 1500, 100
TOP_LEVEL = 100
BLOCKED, CRIT, WEAK = .5, 1.5, 1.3  # damage on a blocked blow, a crit, a weak-point hit

# The watched player's armour: name, level needed, price, 생명력 it gives on its own.
BEAR_ARMORS = {
    "fur": ("두꺼운 털가죽", 1, 0, 0),
    "seal_coat": ("물범가죽 외투", 8, 3_000, 10),
    "ice_plate": ("얼음 판금", 16, 15_000, 20),
    "aurora_mail": ("오로라 비늘 갑옷", 25, 50_000, 30),
}
# Raiders buy armour a tier at a time, like their weapons: name, price, 생명력.
RAID_ARMORS = (("천 조끼", 0, 0), ("물개가죽 갑옷", 120, 10), ("고래뼈 흉갑", 450, 20), ("빙하 판금", 1500, 30))
RAID_LEVELS = (1, 10, 25, 40)  # item level of each raider weapon and armour tier
PET_LEVELS = (1, 20, 45, 70, 100)  # pet gear level by the pet's grade


def best(stat, level):
    low, high = STATS[stat][2:]
    return round(low + (high - low) * (min(max(level, 1), TOP_LEVEL) - 1) / (TOP_LEVEL - 1))


def carve(carves, slot, stat, level, allowed, spend):
    """Carve `stat` into slot 0 or 1 of a two-slot list. Returns the message."""
    if slot not in range(SLOTS):
        raise ValueError("세공 슬롯을 선택하세요.")
    if stat not in allowed:
        raise ValueError(f"이 장비에는 {', '.join(STATS[id][0] for id in allowed)}만 세공할 수 있습니다.")
    spend(SECOND_SLOT if slot else RECARVE if carves[0] else 0)
    top = best(stat, level)
    value = top // 2 + secrets.randbelow(top - top // 2 + 1)
    carves[slot] = [stat, max(1, value)]
    name, unit = STATS[stat][:2]
    return f"세공 {slot + 1}번 · {name} +{max(1, value)}{unit}"


def add(totals, carves):
    for line in carves or ():
        if line:
            totals[line[0]] = totals.get(line[0], 0) + line[1]
    return totals


def first(ours, theirs):
    """Whether `ours` moves first: the faster side does, a tie is a coin flip."""
    a, b = ours.get("speed", 0), theirs.get("speed", 0)
    return a > b or (a == b and secrets.randbelow(2) == 0)


def items(player, weapon_levels):
    """Every item this player can carve: key -> (name, level, weapon or armour)."""
    if "model" in player:
        tier, armor = player.get("raid_weapon", 0), player.get("raid_armor", 0)
        return {f"weapon{tier}": ("무기", RAID_LEVELS[tier], "weapon"), f"armor{armor}": (RAID_ARMORS[armor][0], RAID_LEVELS[armor], "armor")}
    found = {f"tooth:{kind}": ("무기", level, "weapon") for kind, level in weapon_levels.items()
             if kind == "wood" or kind in player["weapons"] and not player["weapons"][kind].get("destroyed")}
    for id in player.get("armors", ["fur"]):
        found[f"armor:{id}"] = (BEAR_ARMORS[id][0], BEAR_ARMORS[id][1], "armor")
    return found


def stats(player):
    """The fixed options a player fights with: the equipped weapon's and armour's carvings and the armour's 생명력."""
    carves = player.get("carves", {})
    if "model" in player:
        armor = player.get("raid_armor", 0)
        keys, life = (f"weapon{player.get('raid_weapon', 0)}", f"armor{armor}"), RAID_ARMORS[armor][2]
    else:
        armor = player.get("armor", "fur")
        keys, life = (f"tooth:{player.get('equipped') or 'wood'}", f"armor:{armor}"), BEAR_ARMORS[armor][3]
    totals = {"life": life} if life else {}
    for key in keys:
        add(totals, carves.get(key))
    return totals


def act(player, data, spend, weapon_levels, level):
    """carve, armor_buy and armor_equip, for the watched player and raiders alike."""
    action = data.get("action")
    raider = "model" in player
    if action == "carve":
        found = items(player, weapon_levels).get(data.get("item"))
        if not found:
            raise ValueError("세공할 장비를 선택하세요.")
        carves = player.setdefault("carves", {}).setdefault(data["item"], [None, None])
        return carve(carves, data.get("slot"), data.get("stat"), found[1], WEAPON_STATS if found[2] == "weapon" else ARMOR_STATS, spend)
    if action == "armor_buy" and raider:
        tier = player.get("raid_armor", 0) + 1
        if tier >= len(RAID_ARMORS):
            raise ValueError("이미 최고 등급입니다.")
        spend(RAID_ARMORS[tier][1])
        player["raid_armor"] = tier
        return f"{RAID_ARMORS[tier][0]} 구매 완료"
    id = data.get("armor")
    if raider or id not in BEAR_ARMORS:
        raise ValueError("방어구를 선택하세요.")
    owned = player.setdefault("armors", ["fur"])
    if action == "armor_buy":
        name, need, price, _ = BEAR_ARMORS[id]
        if id in owned:
            raise ValueError("이미 가진 방어구입니다.")
        if level < need:
            raise ValueError(f"Lv. {need}부터 살 수 있습니다.")
        spend(price)
        owned.append(id)
        player["armor"] = id
        return f"{name} 구매 완료"
    if action == "armor_equip":
        if id not in owned:
            raise ValueError("가진 방어구만 입을 수 있습니다.")
        player["armor"] = id
        return f"{BEAR_ARMORS[id][0]} 착용"
    raise ValueError("지원하지 않는 행동입니다.")


ACTIONS = ("carve", "armor_buy", "armor_equip")
