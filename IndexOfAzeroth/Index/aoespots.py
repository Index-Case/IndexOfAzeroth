# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import math
import os

import datafiles
import geo
import layers

ROOT = os.path.dirname(os.path.abspath(__file__))
SPOTS = os.path.join(ROOT, "data", "aoe_spots.json")

PACK_YARDS = 40.0
MOVE_YARDS = 80.0
MIN_PACK = 5
SAME_SPOT = 3.0
MANA_PULL_TO = 26
MANA_PULL = (3, 3)
BIG_PULL = (4, 6)
CLEAN, FAILS, UNKNOWN = "clean", "fails", "unknown"

_kept = {"key": None, "spots": []}


def pull_size(level):
    return MANA_PULL if level <= MANA_PULL_TO else BIG_PULL


def suits(spot, level, side):
    lo, hi = spot["levels"]
    return lo <= level <= hi and spot["side"] in ("both", side)


def held(kept):
    return bool(kept.get("untested"))


def judged(abilities, creature, row):
    a = abilities.get(creature) or {}
    caster = a["caster"] if "caster" in a else row is not None and layers.is_caster(row)
    ranged = a.get("ranged")
    if caster or a.get("control") or ranged:
        return FAILS
    return UNKNOWN if caster is None or ranged is None else CLEAN


def stays_at_range(abilities, creature, row):
    if creature in abilities:
        verdict = judged(abilities, creature, row)
        return True if verdict == FAILS else False if verdict == CLEAN else None
    if row is None or len(row) <= layers.MOB_CASTER or row[layers.MOB_CASTER] is None:
        return None
    return layers.aoe_poor(row)


def abilities():
    return datafiles.load(SPOTS, {}).get("abilities") or {}


def pack_verdicts(abilities, mobs, near, at):
    found = {c for c, n, w in near if math.hypot(n - at[0], w - at[1]) <= PACK_YARDS}
    return {judged(abilities, c, mobs.get(c)) for c in found}


def pull_pack(abilities, mobs, near, at):
    verdicts = pack_verdicts(abilities, mobs, near, at)
    return FAILS if FAILS in verdicts else UNKNOWN if UNKNOWN in verdicts else CLEAN


def clean_pull(abilities, mobs, near, points, at):
    fits = [p for p in points if math.hypot(p[0] - at[0], p[1] - at[1]) <= MOVE_YARDS
            and pack_count(points, p) >= MIN_PACK and pull_pack(abilities, mobs, near, p) != FAILS]
    return min(fits, key=lambda p: math.hypot(p[0] - at[0], p[1] - at[1]), default=None)


def pack_count(points, at):
    near = [p for p in points if math.hypot(p[0] - at[0], p[1] - at[1]) <= PACK_YARDS]
    kept = []
    for p in near:
        if all(math.hypot(p[0] - q[0], p[1] - q[1]) > SAME_SPOT for q in kept):
            kept.append(p)
    return len(kept)


def zone_spawns(world, map_ids):
    zones = {}
    for i in map_ids:
        m = world.geo.maps.get(i) or {}
        if m.get("world"):
            zones.setdefault(str(m.get("area")), []).append(i)
    out = {i: [] for i in map_ids}
    for c, by in world.spawns.items():
        for a, pts in by.items():
            for i in zones.get(a, ()):
                box = world.geo.maps[i]["world"]
                out[i] += [(c, *geo.to_world(box, x / 100, y / 100)) for x, y in pts]
    return out


def worked_out(world, kept, abilities, near):
    m = world.geo.maps.get(kept["map"]) or {}
    box = m.get("world")
    mobs, points, unchecked = [], [], False
    for c in kept["mobs"]:
        if isinstance(c, dict):
            mobs.append({"id": None, "name": c["name"], "levels": list(c["levels"])})
            unchecked = True
            continue
        row = world.mobs.get(str(c))
        if row is None:
            continue
        mobs.append({"id": c, "name": row[0], "levels": [row[1], row[2]]})
        points += [(n, w) for k, n, w in near if k == str(c)]
    counted = bool(points) and not kept.get("sightings")
    at = []
    for x, y in kept["at"]:
        yards = geo.to_world(box, x / 100, y / 100) if box else None
        pack = pack_verdicts(abilities, world.mobs, near, yards) if yards else {UNKNOWN}
        if FAILS in pack and held(kept):
            yards = clean_pull(abilities, world.mobs, near, points, yards)
            if yards is None:
                continue
            fx, fy = geo.to_map(box, *yards)
            x, y, pack = round(fx * 100, 1), round(fy * 100, 1), pack_verdicts(abilities, world.mobs, near, yards)
        unchecked = unchecked or UNKNOWN in pack
        at.append({"x": x, "y": y, **({"count": pack_count(points, yards)} if counted else {})})
    if not at:
        return None
    out = {k: v for k, v in kept.items() if k not in ("at", "mobs")}
    return {**out, "zone": m.get("name"), "at": at, "mobs": mobs, "unchecked": unchecked,
            "first": next((c["id"] for c in mobs if c["id"]), None)}


def every_spot(world):
    data = datafiles.load(SPOTS, {})
    key = (id(data), id(world.mobs), id(world.spawns), id(world.geo.maps))
    if _kept["key"] != key:
        spots = data.get("spots") or ()
        near = zone_spawns(world, {s["map"] for s in spots})
        abilities = data.get("abilities") or {}
        done = (worked_out(world, s, abilities, near[s["map"]]) for s in spots)
        _kept["spots"] = [s for s in done if s is not None]
        _kept["key"] = key
    return _kept["spots"]


def respawn_of(world, creature):
    if creature is None:
        return None
    return world.measured_respawn(str(creature)) or world.respawn_npcs.get(str(creature)) or None


def for_character(world, level, side):
    shown = [{**{k: v for k, v in s.items() if k != "first"}, "respawn": respawn_of(world, s["first"])}
             for s in every_spot(world) if suits(s, level, side)]
    return {"pull": list(pull_size(level)), "spots": shown}
