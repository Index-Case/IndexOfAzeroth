# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import contextlib
import contextvars
import copy
import difflib
import functools
import hashlib
import itertools
import json
import math
import os
import re
import statistics
import struct
import subprocess
import threading
import time
from concurrent.futures import CancelledError, ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout

import numpy as np

from layers import CAMP_CELL, CAMP_CLEAR, KILL_REACH, LEVEL_TIERS, MARGIN as MAP_MARGIN, RESPAWN_FALLBACK, XpAuras, camp_spacing, \
    cover_route, friendly, item_table, kill_xp, stop_heights
from facts import RUN_SPEED, faction_bit
from geo import height_of, line_reach
from objectives import ObjectiveIndex
from errands import ANY_NPC, HERE, LAND_REACH, TODO_LINES, Errands, addon_chores, bartering, camp_buy, landed_pick, planned_kinds, skip_holds, RESTOCK
import carried
import characters
import director_rules
import game
import sailings
import travelrisk
import legcost
import nav
import routes
from routes import name_hash
from epic import ELITE_RANKS, closed_by, discrete_spots, heat_patches, if_offered, quest_progress, walks_alone
import plansteps
import stepwords
import planunits
import planlead
import planrepair
from kept import UNKEPT, keep
from versioned import Versioned
import questplan
import questmarks
import planreport
import questitems
import camping
import coretrip
import classtrip
import hearth
import holdings
import profepics
import crafting
import members
import groupplan
import speedplan
import stretches
import grindbar
from words import say
import ticks
import storewriter
import mapzones
import moblevels
from mapzones import world_pos
from serverlog import log_error, log_note, start_thread
import storedonly
from gamedata import ITEM_TIPS, TRAINER_PRICES, client_table, item_name, key_levels, load_class_spells, recipe_prices, silenced_todos, stat_weights
from gamedata import spell_facts
from shared import plan_notes
from shared import epic_notes, page_step
from epicwatch import step_done
from shared import placed_step
from shared import saved_id
from shared import WAY_MOST
from shared import far_leg
from shared import indoors_kw, start_word
import upgrades
import talentplan
from characters import char_entry, same_char

ROOT = os.path.dirname(os.path.abspath(__file__))


_walks_ahead = contextvars.ContextVar("planning.walks_ahead", default=None)
_CARRIED_BY = carried

AHEAD = "ahead"


def ahead_pool(slot):
    return AHEAD if not slot else f"{AHEAD} {slot + 1}"

ASKED_QUIET = 5.0

_asked_lock = threading.Lock()

_asked = {"now": 0, "last": -math.inf, "what": "", "ended": 0}


class AheadOff(BaseException):
    pass


def path_find(hub):
    lane = _walks_ahead.get()
    find = hub.paths.find if lane is None else lane.find

    def banded_find(instance, start, goal, start_z=None, goal_z=None, indoors=None, ghost=False, avoid=None, level=None,
                    side=None):
        band = None if ghost else band_of(hub, instance, avoid, level)
        return find(instance, start, goal, start_z, goal_z, indoors, ghost, avoid, level=level, side=side,
                    **({"band": band} if band is not None else {}))
    return banded_find


def band_of(hub, inst, avoid, level):
    if not nav.BANDS or avoid is None or not level or avoid[0][0] not in ("round", "safe", "gather") \
            or avoid[0][1] != level:
        return None
    walk, key = nav.walk_level(level), avoid[0]
    if walk == level:
        return walk, avoid
    if key[0] == "gather":
        _, _, faction, layer, types, daredevil = key
        rows = hub.world.gather_rows(inst, walk, faction, layer, types, daredevil=daredevil)
    else:
        rows = hub.world.threats(inst, walk, key[2], want=key[3])
    return walk, ((key[0], walk) + tuple(key[2:]), rows) + tuple(avoid[2:])


_open = {}
_numbers = itertools.count(1)


@contextlib.contextmanager
def asked(what=""):
    if _walks_ahead.get() is not None:
        yield
        return
    number = next(_numbers)
    with _asked_lock:
        _asked["now"] += 1
        _open[number] = {"what": what, "since": time.time(), "thread": threading.current_thread().name}
    try:
        yield
    finally:
        with _asked_lock:
            _asked["now"] -= 1
            _asked["last"] = time.monotonic()
            _asked["what"] = what
            _asked["ended"] += 1
            _open.pop(number, None)


def last_ask():
    with _asked_lock:
        last, what, ended = _asked["last"], _asked["what"], _asked["ended"]
    return {"what": what, "ago": None if last == -math.inf else round(time.monotonic() - last, 2), "ended": ended}


def open_asks(now=None):
    now = time.time() if now is None else now
    with _asked_lock:
        got = sorted(_open.values(), key=lambda a: a["since"])
    return [{"what": a["what"], "thread": a["thread"], "age": round(now - a["since"], 1)} for a in got]


def ask_words(name, args):
    shown = []
    for a in args[1:4]:
        if isinstance(a, (str, int, float)) and not isinstance(a, bool):
            shown.append(str(a)[:40])
        elif isinstance(a, (tuple, list)) and len(a) <= 4 and all(isinstance(x, (int, float)) for x in a):
            shown.append("(" + ", ".join(f"{x:.0f}" if isinstance(x, float) else str(x) for x in a) + ")")
    return f"{name} {' '.join(shown)}".strip()


def waited_on(work):
    @functools.wraps(work)
    def waited(*args, **kwargs):
        with asked(ask_words(work.__name__, args)):
            return work(*args, **kwargs)
    return waited


def asked_now(hub=None):
    return bool(asking(hub))


def asking(hub=None):
    with _asked_lock:
        ask = _asked["now"] > 0 or time.monotonic() - _asked["last"] < ASKED_QUIET
    return [w for w, on in (("ask", ask), ("epic in work", bool(getattr(getattr(hub, "shared", None), "working", None)))) if on]


def planning_busy(hub):
    return bool(planning_why(hub))


def planning_why(hub):
    sync, auction = getattr(hub, "groupsync", None), getattr(hub, "auction", None)
    return asking(hub) + [w for w, on in (("joint plan", bool(sync is not None and sync.busy())),
                                          ("auction scan", bool(auction is not None and auction.running()))) if on]


def log_most(hub):
    return ((hub.status or {}).get("nums") or {}).get("questsMax")


def quest_state(hub):
    q = (hub.extra or {}).get("quests") or {}
    done = set(hub.characters.completed_ids()) if getattr(hub, "characters", None) else set()
    for index, bits in (q.get("done") or {}).items():
        dungeons = hub.dungeons.list
        if not 1 <= int(index) <= len(dungeons):
            continue
        d = dungeons[int(index) - 1]
        ids = [x["id"] for x in d.get("quests", [])] + list(d.get("chain", []))
        done.update(ids[i] for i in bits if i < len(ids))
    return done, log_held(hub)


def log_held(hub):
    failed = {e["id"] for e in log_entries(hub) if e.get("failed") and e.get("id") is not None}
    return {x["id"]: x["complete"] for x in ((hub.extra or {}).get("quests") or {}).get("log") or []
            if x["id"] not in failed}


class Playing(members.Member):

    def __init__(self, hub):
        self.hub = hub

    @property
    def record(self):
        return me_record(self.hub)

    @property
    def name(self):
        return getattr(self.hub.characters, "current", None)

    @property
    def realm(self):
        return self.record.get("realm")

    @property
    def level(self):
        return (getattr(self.hub, "state", None) or {}).get("level")

    @property
    def xp(self):
        return (getattr(self.hub, "state", None) or {}).get("xp")

    @property
    def rested(self):
        return (getattr(self.hub, "state", None) or {}).get("rested")

    @property
    def cap(self):
        return self.hub.characters.max_level()

    @property
    def side(self):
        return ((getattr(self.hub, "status", None) or {}).get("strs") or {}).get("faction")

    @property
    def class_id(self):
        return (getattr(self.hub, "status", None) or {}).get("classId")

    @property
    def race_name(self):
        return self.record.get("race")

    @property
    def skills(self):
        return skills_of(self.record)

    @property
    def spells(self):
        return spells_of(self.record)

    @property
    def known(self):
        chars = self.hub.characters
        return chars.known_spells() if hasattr(chars, "known_spells") else None

    @property
    def bags(self):
        return bag_items(self.record)

    @property
    def bags_now(self):
        chars = self.hub.characters
        return chars.bags_now() if hasattr(chars, "bags_now") else None

    @property
    def done(self):
        return quest_state(self.hub)[0]

    @property
    def completed(self):
        chars = self.hub.characters
        return chars.completed_ids() if hasattr(chars, "completed_ids") else None

    @property
    def log(self):
        return quest_state(self.hub)[1]

    @property
    def objectives(self):
        return log_objectives(self.hub)

    @property
    def quest_levels(self):
        return log_levels(self.hub)

    @property
    def log_most(self):
        return log_most(self.hub)

    @property
    def trivial(self):
        return ((getattr(self.hub, "status", None) or {}).get("nums") or {}).get("trivialRangeScaling")

    @property
    def auras(self):
        return (getattr(self.hub, "extra", None) or {}).get("auras")

    @property
    def taxi(self):
        chars = self.hub.characters
        return chars.known_taxi() if hasattr(chars, "known_taxi") else None

    @property
    def speed(self):
        return self.hub.characters.travel_speed()

    @property
    def bind(self):
        return ((getattr(self.hub, "status", None) or {}).get("strs") or {}).get("bind")

    @property
    def hearth(self):
        return ((getattr(self.hub, "status", None) or {}).get("nums") or {}).get("hearth")

    @property
    def skipped(self):
        return skipped_errands(self.hub)


def wanted(ids):
    return tuple(sorted({int(i) for i in ids or () if str(i).strip().isdigit()}))


_ways_cache = {}


def pvp_realm(hub):
    return bool(getattr(hub, "characters", None) and legcost.realm_pvp(characters.realm_type(me_record(hub).get("realm"))))


def opposing_traffic(hub, side, level):
    world = getattr(hub, "world", None)
    if (level and side in ("Alliance", "Horde") and getattr(hub, "zone_pvp", None)
            and hasattr(world, "mob_spots") and pvp_realm(hub)):
        return travelrisk.Traffic(hub, side, level)
    return None


def walk_rules(hub):
    return getattr(getattr(hub, "paths", None), "rules", None), nav.GUARDED.get(), nav.DARED.get()


WAYS_KEPT = 1024


def shared_way_finder(hub, mode):
    me = Playing(hub)
    level, faction = me.level or 1, me.side or ""

    def find_way(inst, a, b, want=(), easy=False, indoors=None):
        want = wanted(want)
        key = (getattr(hub, "data_version", 0), walk_rules(hub), inst, *(round(v) for v in a[:3]), len(a), *(round(v) for v in b[:3]), len(b),
               mode, level, faction, want, bool(easy), indoors)
        way = _ways_cache.get(key, UNKEPT)
        if way is not UNKEPT:
            return way
        with nav.easy_way() if easy else contextlib.nullcontext():
            way = work_way(inst, a, b, want, indoors)
        if way and (way.get("unbuilt") or way.get("degraded")):
            return way
        return keep(_ways_cache, key, way, WAYS_KEPT)

    way = mode if mode in ("safe", "fight") else "round"

    def work_way(inst, a, b, want, indoors):
        avoid = way_avoid(hub, inst, way, level, faction, want)
        height = lambda p: p[2] if len(p) > 2 else None
        with nav.wm.background():
            return round_or_through(hub, inst, tuple(a[:2]), tuple(b[:2]), height(a), height(b), indoors, False, avoid, level,
                                    way, side=faction or None)

    find_way.danger = lambda inst, points, want=(): way_danger(hub, inst, points, level, faction, wanted(want),
                                                                close=way == "safe")
    return find_way


def way_avoid(hub, inst, way, level, faction, want=()):
    if hub.paths.terrain.is_dungeon(inst):
        return None
    mobs = hub.world.threats(inst, level, faction, fight=way == "fight", want=want)
    return ((way, level, faction, want) + ((hub.world.level_cap(),) if way == "fight" else ()), mobs) \
        + (("roads",) if way == "safe" else ("seek",) if way == "fight" else ())


def walking_seconds(hub, mode):
    me = Playing(hub)
    level, faction = me.level or 1, me.side or ""
    way = mode if mode in ("safe", "fight") else "round"

    def seconds(inst, a, goals, want=()):
        avoid = way_avoid(hub, inst, way, level, faction, wanted(want))
        band = band_of(hub, inst, avoid, level)
        with nav.wm.background(), nav.banded() if band else contextlib.nullcontext():
            return hub.paths.walk_seconds(inst, tuple(a[:2]), [tuple(g[:3]) for g in goals], band[1] if band else avoid,
                                          level, start_z=a[2] if len(a) > 2 else None, side=faction or None)
    return seconds


def leg_end(p):
    return tuple(p[:3]) + ((p[3],) if len(p) > 3 and p[3] is not None else ())


def end_key(p):
    return p[0], round(p[1]), round(p[2]), round(p[3]) if len(p) > 3 and p[3] is not None else None


_legs_cache = {}
LEGS_KEPT = 65536


def plan_ways(hub, find_route=None, start=None, indoors=None):
    finder = [find_route] if find_route else []
    faction = Playing(hub).side or ""
    stamp = nav.store_stamp() if getattr(hub, "paths", None) is not None else None
    corners, known, searchers, failed = {}, {}, {}, set()

    def end(p):
        return end_key(p)[1:]

    def spot(p):
        return tuple(float(v) for v in leg_end(p)[1:])

    def searcher(inst, area):
        got = searchers.get(inst)
        if got is None or got[0] != area:
            with nav.wm.background():
                got = searchers[inst] = (area, hub.paths.leg_ways(inst, corners[inst], side=faction or None))
        return got[1]

    def ridden(a, b, held=None):
        if not far_leg(a, b):
            return False
        try:
            if not finder:
                finder.append(shared_route_finder(hub, "any"))
            return bool(finder[0].rides(a, b, **indoors_kw(start_word(a, start, indoors)),
                                        **({"held": held} if held is not None else {})))
        except Exception as e:
            if not isinstance(e, nav.NotBuilt):
                log_error("the plan's rides", e)
            return False

    def ways(legs, spots=(), held=None):
        out, asked, play = [None] * len(legs), {}, {}
        for p in list(spots) + [p for leg in legs for p in leg]:
            if p:
                play.setdefault(p[0], []).append(p)
        for inst, ps in play.items():
            lo, hi = corners.get(inst, ((-math.inf, -math.inf), (math.inf, math.inf)))
            corners[inst] = ((max([lo[0]] + [p[1] for p in ps]), max([lo[1]] + [p[2] for p in ps])),
                             (min([hi[0]] + [p[1] for p in ps]), min([hi[1]] + [p[2] for p in ps])))
            known.setdefault(inst, {}).update({end(p): spot(p) for p in ps})
        for k, (a, b) in enumerate(legs):
            if a and b and a[0] == b[0]:
                if ridden(a, b, held[k] if held else None):
                    out[k] = planunits.RIDE
                else:
                    asked.setdefault(a[0], []).append(k)
        for inst, ks in asked.items():
            if inst in failed or getattr(hub, "paths", None) is None:
                continue
            try:
                area = hub.paths.leg_region(inst, corners[inst])
                base = (getattr(hub, "data_version", 0), walk_rules(hub), stamp, inst, area, faction)
                todo = [k for k in ks if _legs_cache.get(base + end(legs[k][0]) + end(legs[k][1]), UNKEPT) is UNKEPT]
                if todo:
                    got, extra = searcher(inst, area)([(spot(legs[k][0]), spot(legs[k][1])) for k in todo],
                                                      list(known[inst].values()))
                    for (a, p), line in extra.items():
                        keep(_legs_cache, base + end((inst, *a)) + end((inst, *p)), line, LEGS_KEPT)
                    for k, line in zip(todo, got):
                        keep(_legs_cache, base + end(legs[k][0]) + end(legs[k][1]), line, LEGS_KEPT)
            except Exception as e:
                if not isinstance(e, nav.NotBuilt):
                    log_error("the plan's ways", e)
                failed.add(inst)
                continue
            for k in ks:
                out[k] = _legs_cache.get(base + end(legs[k][0]) + end(legs[k][1]))
        return out

    walked, unwalked = {}, set()

    def walk(a, q):
        key = (end_key(a), end_key(q))
        if key not in walked:
            got = None
            if a[0] == q[0] and a[0] not in failed | unwalked and getattr(hub, "paths", None) is not None:
                try:
                    with nav.wm.background():
                        got = hub.paths.walk_seconds(a[0], spot(a)[:2], [spot(q)], start_z=(spot(a) + (None,))[2],
                                                     side=faction or None)[0]
                except Exception as e:
                    if not isinstance(e, nav.NotBuilt):
                        log_error("the plan's walks", e)
                    unwalked.add(a[0])
            walked[key] = got["yards"] if got else None
        return walked[key]
    ways.walk = walk
    return ways


ROUTE_CODES = {"boat": "B", "zeppelin": "Z", "airship": "A", "tram": "T", "flight": "F"}

_routes_cache = {}

ROUTES_KEPT = 256

_rides_cache = {}

RIDES_KEPT = 4096


def reckoned_ride(plans, cuts):
    if cuts:
        return None
    rides = any(p["legs"] for p in plans)
    walk = any(not p["legs"] for p in plans)
    return None if rides and walk else rides


def taxi_key(taxi):
    taxi = taxi or {}
    return tuple(sorted(taxi.get("ids") or ())), tuple(sorted(taxi.get("hashes") or ()))


def ride_check(hub):
    me = Playing(hub)
    side, level = me.side or None, me.level
    store = nav.store_stamp() if getattr(hub, "paths", None) is not None else None
    means_at = held_means(hub, me)

    def key_of(a, b, speed, indoors, held):
        taxi, race, means, keyed = means_at(held)
        return (getattr(hub, "data_version", 0), walk_rules(hub), *end_key(a), *end_key(b), level, side,
                taxi_key(taxi), keyed, speed, hub.routes.fly, indoors, pvp_realm(hub))

    def kept_for(a, b, speed, indoors, held):
        key = key_of(a, b, speed, indoors, held)
        kept = _rides_cache.get(key, UNKEPT)
        return key, kept if kept is not UNKEPT and kept[0] in (None, store) else UNKEPT

    def rides(a, b, indoors=None, held=None):
        a, b = leg_end(a), leg_end(b)
        speed = me.speed
        key, kept = kept_for(a, b, speed, indoors, held)
        if kept is not UNKEPT:
            return kept[1]
        taxi, race, means, _ = means_at(held)
        cuts, sure, body = [], True, None
        with nav.wm.background():
            told = reckoned_ride(hub.routes.plans(a, b, "", side, taxi, None, speed, race=race, cuts=cuts, wait=True,
                                                  **means), cuts)
            if told is None:
                body = weigh_route(hub, a, b, "", side, taxi, None, patience=WEIGH_BACKGROUND, **indoors_kw(indoors),
                                   **({"held": held} if held is not None else {}))
                told, sure = bool(body["legs"]), bool(body.get("complete"))
        if sure or store is not None:
            keep(_rides_cache, key, (None if sure else store, told, body if told else None), RIDES_KEPT)
        return told

    def weighed(a, b, indoors=None, held=None):
        kept = kept_for(leg_end(a), leg_end(b), me.speed, indoors, held)[1]
        return None if kept is UNKEPT else kept[2]
    rides.weighed = weighed
    return rides


def held_means(hub, me):
    side, taxi = me.side or None, me.taxi
    race, means = me.means()
    out = {}

    def means_at(held):
        held = held or holdings.LIVE
        got = out.get(held)
        if got is None:
            t, m = holdings.means_of(taxi, means, held)
            got = out[held] = (t, race, m, means_key(hub, side, race, m))
        return got
    return means_at


def shared_route_finder(hub, mode):
    me = Playing(hub)
    side = me.side or None
    hearth = None
    walk = shared_way_finder(hub, mode)
    level = me.level
    means_at = held_means(hub, me)
    store = nav.store_stamp() if getattr(hub, "paths", None) is not None else None
    rides = ride_check(hub)

    def routed(a, b, want=(), indoors=None, held=None):
        if not rides(a, b, **indoors_kw(indoors), **({"held": held} if held is not None else {})):
            return None, ()
        want = wanted(want)
        a, b = leg_end(a), leg_end(b)
        taxi, race, means, keyed = means_at(held)
        key = (getattr(hub, "data_version", 0), walk_rules(hub), *end_key(a), *end_key(b), mode,
               taxi_key(taxi), hearth, level, want, keyed, side, me.speed, indoors, pvp_realm(hub))
        kept = _routes_cache.get(key, UNKEPT)
        if kept is not UNKEPT and kept[0] in (None, store):
            return kept[1], kept[2]
        plan = rides.weighed(a, b, **indoors_kw(indoors), **({"held": held} if held is not None else {}))
        if plan is None:
            with nav.wm.background():
                plan = weigh_route(hub, a, b, "", side, taxi, hearth, patience=WEIGH_BACKGROUND,
                                   ride=True, **indoors_kw(indoors), **({"held": held} if held is not None else {}))
        legs = plan.get("legs") or []
        pieces, at, ride, unbuilt = [], a, None, False
        for leg in legs:
            if leg["kind"] != "walk":
                said = leg["kind"] in ("door", "teleport")
                code = "D" if said else "H" if leg["kind"] == "hearth" else ROUTE_CODES.get(leg.get("vehicle"), "B")
                text = leg["name"] if said else re.sub(r"^Hearthstone to ", "", leg["name"]) \
                    if leg["kind"] == "hearth" else re.sub(r"^.*? to ", "", leg["name"])
                node = {"d": leg["node"]} if leg.get("node") else {}
                if not ride or (ride["r"] == "D" and code != "D"):
                    ride = {"r": code, "t": text, **({"n": leg["npc"]} if leg.get("npc") else {}),
                            **({"ni": leg["npcId"]} if leg.get("npcId") else {}), **node}
                elif code != "D":
                    ride["t"] = text
                    ride.pop("d", None)
                    ride.update(node)
                if leg.get("at"):
                    at = (leg["map"], *leg["at"])
                continue
            to = (leg["map"], *leg["to"])
            try:
                way = walk(leg["map"], tuple(at[1:]), tuple(to[1:]), want, **indoors_kw(indoors if at is a else None)) \
                    if at and at[0] == leg["map"] else None
            except nav.NotBuilt as e:
                nav.wm.note_unbuilt(e.what)
                way, unbuilt = None, True
            short = bool(way and way.get("partial")) and way.get("gap", math.inf) > nav.NEAR_GAP
            if ride and short:
                break
            pts = [p[:3] for p in way["points"]] if way and not short and way.get("points") else [to[1:3]]
            pieces.append({**(ride or {}), "i": leg["map"], "w": [[round(float(v), 1) for v in p[:3]] for p in pts]})
            ride, at = None, to
        if ride:
            pieces.append({**ride, "i": None, "w": []})
        if pieces and plan.get("minutes"):
            pieces[0]["m"] = round(float(plan["minutes"]), 1)
        if plan.get("complete") and not unbuilt:
            keep(_routes_cache, key, (None, pieces or None, legs), ROUTES_KEPT)
        elif store is not None:
            keep(_routes_cache, key, (store, pieces or None, legs), ROUTES_KEPT)
        return pieces or None, legs

    def find_route(a, b, want=(), indoors=None):
        return routed(a, b, want, indoors)[0]

    def expected(a, b, want=(), indoors=None, held=None):
        if held is None or held == holdings.LIVE:
            return None
        taxi, race, means, _ = means_at(held)
        with nav.wm.background():
            reckoned = hub.routes.plans(leg_end(a), leg_end(b), "", side, taxi, None,
                                        me.speed or questplan.RUN, race=race, wait=True, **means)
        if not any(holdings.needs_of(p["legs"], held) for p in reckoned):
            return None
        pieces, legs = routed(a, b, want, indoors, held)
        names = {n["id"]: n["name"] for n in hub.routes.data.get("flights", {}).get("nodes", ())}
        needs = holdings.needs_of(legs, held, names)
        return (pieces, needs) if needs else None
    find_route.rides = rides
    find_route.expected = expected
    find_route.holdings = plan_holdings(hub)
    return find_route


GROUND_RADIUS = 150

GROUND_STEP = 10

WADE = 1.5


def shared_ground_finder(hub):
    def find_ground(inst, north, west):
        terrain = hub.paths.terrain
        if terrain.is_dungeon(inst):
            return None
        r0, c0 = nav.cell_of(north + GROUND_RADIUS, west + GROUND_RADIUS)
        r1, c1 = nav.cell_of(north - GROUND_RADIUS, west - GROUND_RADIUS)
        with nav.wm.background():
            ground = terrain.region(inst, r0, c0, r1 + 1, c1 + 1)["ground"]
        n = int(2 * GROUND_RADIUS // GROUND_STEP) + 1
        heights = []
        for i in range(n):
            for j in range(n):
                r, c = nav.cell_of(north + GROUND_RADIUS - i * GROUND_STEP, west + GROUND_RADIUS - j * GROUND_STEP)
                v = float(ground[r - r0, c - c0]) if 0 <= r - r0 < ground.shape[0] and 0 <= c - c0 < ground.shape[1] else math.nan
                heights.append(int(round(v)) if math.isfinite(v) else False)
        if not any(h is not False for h in heights):
            return None
        return {"n": round(north + GROUND_RADIUS, 1), "w": round(west + GROUND_RADIUS, 1), "s": GROUND_STEP, "c": n, "h": heights}
    return find_ground


_errands = {"version": None, "errands": None}


def errands_of(hub):
    if _errands["errands"] is None or _errands["version"] != hub.data_version:
        flights = (hub.routes.data.get("flights") or {}).get("nodes", ())
        _errands.update(version=hub.data_version, errands=Errands(hub.world.services, hub.world.geo, hub.routes.data.get("inns", ()),
                                                                  flights, hub.world.trainer_levels, hub.world.trainer_costs,
                                                                  teaches=trainer_teaches(hub), game_prices=game_prices(hub),
                                                                  walkers=hub.world.walking(),
                                                                  sellers=lambda item: camping.load().sellers(item),
                                                                  camp=lambda: camping.restock(camping.load(), hub.world.services),
                                                                  item_name=item_name, walled=hub.world.walled,
                                                                  reach=chore_reach(hub)))
    return _errands["errands"]


REACH_KEPT = 60.0


def chore_reach(hub):
    kept = {}

    def reach(a, b):
        straight = plansteps.gap(a, b)
        if not a or not b or straight <= WAY_MOST:
            return straight
        now = time.monotonic()
        if not kept or now - kept["at"] > REACH_KEPT:
            kept.update(at=now, travel=route_travel(hub))
        try:
            seconds = kept["travel"](a, b)
        except Exception:
            seconds = None
        return straight if seconds is None else seconds * (Playing(hub).speed or questplan.RUN)
    return reach


SKIP_KINDS = {1: "train", 2: "bind", 3: "flightpath", 4: "sell", 5: "repair", 6: "restock",
              7: "camp"}

SKIP_THINGS = {1: "water", 2: "ammo", 3: "ankh", 4: "camp"}


def skipped_errands(hub):
    inns = {name_hash(i["names"][0]): i["names"][0] for i in hub.routes.data.get("inns", ())}
    out = {}
    for s in ((hub.extra or {}).get("epic") or {}).get("skipped") or ():
        kind, v = SKIP_KINDS.get(s["kind"]), s["value"]
        key = {"train": f"train:{v}", "flightpath": f"flightpath:{v}", "sell": "sell", "repair": "repair",
               "restock": f"restock:{SKIP_THINGS.get(v)}", "bind": f"bind:{inns.get(v)}" if v in inns else None}.get(kind)
        if key:
            out[key] = s["level"]
    return out


def skips_held(hub, key):
    level = Playing(hub).level or 1
    only = errand_kinds(key, (((getattr(hub, "shared", None) and hub.shared.data) or {}).get("epic") or {}).get("key"))
    nodes = {n["id"]: n.get("name") for n in hub.routes.data.get("flights", {}).get("nodes", ())}
    out = []
    for k, at in sorted(Playing(hub).skipped.items()):
        what, _, which = k.partition(":")
        if (only is not None and what not in only) or not skip_holds(k, at, level):
            continue
        named = {"train": lambda: {"level": int(which)} if which.isdigit() else None, "bind": lambda: {"inn": which},
                 "flightpath": lambda: {"place": nodes.get(int(which))} if which.isdigit() and nodes.get(int(which)) else None,
                 "restock": lambda: {"thing": which} if which in RESTOCK else None}.get(what, dict)()
        if named is not None:
            out.append({"what": what, **named})
    return out


def camp_skipped(hub):
    return next((s["value"] for s in ((hub.extra or {}).get("epic") or {}).get("skipped") or ()
                 if SKIP_KINDS.get(s["kind"]) == "camp"), None)


def camp_state(hub, facts=None, money=None):
    who = Playing(hub)
    facts = ticks.game_facts(hub) if facts is None else facts
    me = who.record
    profs = [p for p in me.get("professions") or () if p.get("name") in SKILL_LINES]
    colours = {int(spell): c for book in (me.get("recipes") or {}).values() for spell, c in (book.get("known") or {}).items()}

    def npc(i):
        m = hub.world.mobs.get(str(i))
        return (m[0], round((m[1] + m[2]) / 2)) if m else None
    return {"level": who.level or 1, "side": who.side or "",
            "skills": {SKILL_LINES[p["name"]]: p.get("rank") or 0 for p in profs},
            "caps": {SKILL_LINES[p["name"]]: p["max"] for p in profs if p.get("max")},
            "known": facts.get("recipes") or {}, "items": facts.get("items"), "auras": facts.get("auras") or {},
            "cooldowns": facts.get("cooldowns") or {}, "colours": colours, "skipped": camp_skipped(hub), "now": time.time(),
            "npc": npc, "camped": me.get("camped"), "money": money, "prices": seen_prices(hub),
            "refused": camping.refusals(me),
            "legacy": me.get("legacy"),
            "bartering": bartering(me)}


def grade_state(hub):
    me = Playing(hub)
    nums = (hub.status or {}).get("nums") or {}
    cs = getattr(hub, "class_spells", None) or {}
    return {"level": me.level or 1, "faction": me.side or "",
            "ammo_kind": nums.get("ammoKind") or None,
            "grades": {"ammo": nums.get("ammoGrade") or 0, "water": nums.get("waterGrade") or 0},
            "schedule": ((cs.get("classes") or {}).get(str(me.class_id)) or {}).get("levels"),
            "known_spells": me.known}


def errand_state(hub):
    st = hub.status or {}
    nums = st.get("nums") or {}
    who = Playing(hub)
    side, me = who.side or "", who.record
    junk = nums.get("bagJunk")
    if junk is None:
        bag_items = (me.get("bags") or {}).get("items")
        items = client_table("items.json", "items")[1] if bag_items is not None else {}
        junk = None if bag_items is None else sum(1 for i in bag_items if (items.get(str(i)) or [None, None])[1] == 0)
    return {**grade_state(hub), "class_id": who.class_id, "money": nums.get("money"),
            "bag_free": nums.get("bagFree"), "durability": nums.get("durability"), "junk": junk,
            "warnings": [w["key"] for w in st.get("warnings") or ()],
            "bind": who.bind or "", "trained": nums.get("trainedLevel") or None,
            "race": who.race,
            "known": hub.routes.known_flights(who.taxi, side), "skipped": who.skipped,
            "log": sorted(log_held(hub)),
            "silenced": sorted(silenced_todos() & set(TODO_LINES.values())),
            "junk_value": nums.get("bagJunkValue"),
            "addon_chores": addon_chores(nums.get("addonChores")),
            "camps": nums.get("camps"), "camp_wood": nums.get("campWood"), "camp_tool": nums.get("campTool"),
            "bartering": bartering(me)}


def camp_purchase(hub):
    services = getattr(getattr(hub, "world", None), "services", None) or ()
    return camp_buy({**errand_state(hub), "game": ticks.game_facts(hub)}, camping.restock(camping.load(), services))


def standable(hub, inst, pts, margin=KILL_REACH):
    import numpy as np
    t = getattr(getattr(hub, "paths", None), "terrain", None)
    if not pts or inst is None or t is None:
        return None
    try:
        if t.is_dungeon(inst):
            return None
        ns, ws = [p[0] for p in pts], [p[1] for p in pts]
        r0, c0 = nav.cell_of(max(ns) + margin, max(ws) + margin)
        r1, c1 = nav.cell_of(min(ns) - margin, min(ws) - margin)
        with nav.wm.background():
            g = t.region(inst, r0, c0, r1 + 1, c1 + 1)
    except (OSError, ValueError, KeyError, game.GameNotFound):
        return None
    ground, water = g["ground"], g["water"]
    with np.errstate(invalid="ignore"):
        ok = (~np.isnan(ground) & ~g["holes"] & ~g["hazard"] & (g["tilt"] <= nav.MAX_UP)
              & ~(np.isfinite(water) & (water - ground > WADE)))
    reached = None
    if getattr(t, "client_files", False):
        try:
            with nav.wm.background():
                reached = hub.paths.reached_ground(inst, pts)
        except (OSError, ValueError, KeyError, struct.error):
            reached = None

    def stand(p):
        r, c = nav.cell_of(p[0], p[1])
        if not (0 <= r - r0 < ok.shape[0] and 0 <= c - c0 < ok.shape[1] and ok[r - r0, c - c0]):
            return False
        if reached is None:
            return True
        rr0, rc0, walked = reached
        return 0 <= r - rr0 < walked.shape[0] and 0 <= c - rc0 < walked.shape[1] and bool(walked[r - rr0, c - rc0])
    return Footing(stand, ground, water, r0, c0)


class Footing:

    def __init__(self, stand, ground, water, r0, c0):
        self.stand, self.ground, self.water, self.r0, self.c0 = stand, ground, water, r0, c0

    def __call__(self, p):
        return self.stand(p)

    def cell(self, p):
        r, c = nav.cell_of(p[0], p[1])
        r, c = r - self.r0, c - self.c0
        if 0 <= r < self.ground.shape[0] and 0 <= c < self.ground.shape[1]:
            return float(self.ground[r, c]), float(self.water[r, c])
        return math.nan, math.nan

    def height(self, p):
        ground, water = self.cell(p)
        return water if math.isfinite(water) and not ground >= water else ground

    def under(self, p):
        z, ground = height_of(p), self.cell(p)[0]
        return z is not None and math.isfinite(ground) and z <= ground - nav.MOB_UNDER

    def stands_at(self, p):
        z = height_of(p)
        if z is None:
            return math.nan
        ground, water = self.cell(p)
        swims = math.isfinite(water) and water - z > WADE and not (math.isfinite(ground) and z <= ground - nav.MOB_UNDER)
        return water if swims else z


def stand_heights(hub, inst, stops, spawns):
    t = getattr(getattr(hub, "paths", None), "terrain", None)
    pts = [p[:2] for p in stops] + [p[:2] for p in spawns]
    if not pts or inst is None or t is None:
        return None
    cells = [nav.cell_of(p[0], p[1]) for p in pts]
    r0, c0 = min(r for r, _ in cells), min(c for _, c in cells)
    try:
        if t.is_dungeon(inst):
            return None
        with nav.wm.background():
            g = t.region(inst, r0, c0, max(r for r, _ in cells) + 1, max(c for _, c in cells) + 1)
    except (OSError, ValueError, KeyError, game.GameNotFound):
        return None
    ground = np.array([g["ground"][r - r0, c - c0] for r, c in cells], np.float64)
    water = np.array([g["water"][r - r0, c - c0] for r, c in cells], np.float64)
    with np.errstate(invalid="ignore"):
        at = np.where(np.isfinite(water) & ~(ground >= water), water, ground)[:len(stops)]
        z = np.array([p[2] if len(p) > 2 and p[2] is not None else np.nan for p in spawns], np.float64)
        wet, dry = water[len(stops):], ground[len(stops):]
        swims = np.isfinite(wet) & (wet - z > WADE) & ~(z <= dry - nav.MOB_UNDER)
    return [float(h) for h in at], [not s for s in swims.tolist()]


def game_prices(hub):
    return {c: {int(s): v for s, v in p.items()} for c, p in ((hub.trainer_prices or {}).get("classes") or {}).items()}


def trainer_teaches(hub):
    out = {int(n): set(ids) for n, ids in ((getattr(hub, "class_spells", None) or {}).get("trainers") or {}).items()}
    for n, ids in ((hub.trainer_prices or {}).get("trainers") or {}).items():
        if int(n) in out:
            out[int(n)] |= set(ids)
    return out


def note_trainer(hub, npc, spells):
    cid = Playing(hub).class_id
    if not cid or not spells:
        return
    tp, cid, build = hub.trainer_prices, str(cid), game.installed_version()
    tp.setdefault("classes", {}).setdefault(cid, {}).update({str(s): c for s, c, _ in spells})
    tp.setdefault("levels", {}).setdefault(cid, {}).update({str(s): lv for s, _, lv in spells})
    tp.setdefault("builds", {}).setdefault(cid, {}).update({str(s): build for s, _, _ in spells})
    if npc:
        had = tp.setdefault("trainers", {}).get(str(npc)) or []
        tp["trainers"][str(npc)] = sorted(set(had) | {s for s, _, _ in spells})
        tp.setdefault("seen", {})[str(npc)] = {"at": round(time.time()), "class": int(cid)}
    storewriter.save_json_later(TRAINER_PRICES, tp, indent=None)
    errands = _errands["errands"] if _errands["version"] == hub.data_version else None
    if errands:
        errands.game_prices.setdefault(cid, {}).update({s: c for s, c, _ in spells})
        if npc and npc in errands.teaches:
            errands.teaches[npc] |= {s for s, _, _ in spells}
    learn_trainer_spells(hub, cid, [s for s, _, _ in spells])
    if getattr(hub, "watch", None):
        hub.watch.poke()


def note_profession_trainer(hub, npc, profession, services, now=None):
    if not npc or not services:
        return
    now = round(now or time.time())
    hub.trainer_prices.setdefault("professions", {})[str(npc)] = {"profession": profession, "at": now,
                                                                   "char": hub.characters.current, "services": services}
    storewriter.save_json_later(TRAINER_PRICES, hub.trainer_prices, indent=None)
    hub.characters.profession_trainer(profession, npc, [s for s in services if "rank" in s], now)


def note_trainer_refused(hub, refused):
    cd = camping.load()
    trainers = cd.data.get("trainers") or {}
    named = [{**r, "prof": cd.names.get((trainers.get(str(r["npc"])) or {}).get("prof"))} for r in refused]
    named = [r for r in named if r["prof"]]
    if named:
        hub.characters.trainer_refused(named)


def profession_summary(hub):
    who = Playing(hub)
    me = who.record
    books, trainers = me.get("recipes") or {}, me.get("profTrainers") or {}
    known = who.known or set()
    pd = prof_data()
    skills = [(p["name"], p.get("rank"), p.get("max")) for p in me.get("professions") or ()]
    named = {name for name, _, _ in skills}
    skills += [(name, b.get("skill"), b.get("max")) for name, b in sorted(books.items()) if name not in named]
    out = []
    for name, rank, top in skills:
        book, seen = books.get(name), trainers.get(name)
        ranks = [s for s in (seen or {}).get("ranks") or () if not s.get("known") and s["spell"] not in known]
        nxt = min(ranks, key=lambda s: (s["skill"], s["level"], s["spell"])) if ranks else None
        line = pd.by_name.get(name)
        out.append({"name": name, "rank": rank, "max": top, "recipes": len(book["known"]) if book else None,
                    "at": book["at"] if book else None, "trainerAt": seen["at"] if seen else None,
                    "next": {k: nxt[k] for k in ("rank", "skill", "level", "cost")} if nxt else None,
                    "line": line, "cat": camping.category(name), "gear": line is not None and pd.gear(line)})
    return out


_spells_building = threading.Lock()


def spells_building():
    return _spells_building.locked()


def learn_trainer_spells(hub, cid, spells):
    levels = (((getattr(hub, "class_spells", None) or {}).get("classes") or {}).get(str(cid)) or {}).get("levels") or {}
    have = {s["id"] for v in levels.values() for s in v["spells"]}
    if all(s in have for s in spells) or not _spells_building.acquire(blocking=False):
        return

    def build():
        try:
            storewriter.flush_later()
            with open(os.path.join(ROOT, "data", "rebuild.log"), "a", encoding="utf-8") as log:
                log.write(f"\n==== {time.strftime('%Y-%m-%d %H:%M:%S')} the class spells again, for a trainer's new spells\n")
                log.flush()
                subprocess.run([game.console_python(), os.path.join(ROOT, "tools", "build_class_spells.py")], cwd=ROOT,
                               check=True, stdout=log, stderr=subprocess.STDOUT,
                               env={**os.environ, storedonly.STORED_ONLY: "1"},
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            hub.class_spells = load_class_spells()
            if getattr(hub, "watch", None):
                hub.watch.poke()
        except (OSError, subprocess.CalledProcessError):
            log_error("building the class spells again for the trainer's new spells (its words in data/rebuild.log)")
        finally:
            _spells_building.release()
    start_thread("class-spells", build)


GLOW_NEAR = 600.0

CAMP_NEAR = 120.0

PATROL_NEAR = 150.0

OBJECTIVES = Versioned(lambda: ObjectiveIndex(), lambda where: log_error(where), "objective index")


def glow_index(hub):
    return OBJECTIVES.get(getattr(hub, "data_version", None) or 0)


def spawn_finder(hub, side=None):
    index = glow_index(hub)
    return lambda kind, oid: index.world_spawns(kind, oid, side)


def zone_sides(hub):
    own = {int(mapzones.MAPS[m]["area"]): kind for m, kind in (getattr(hub, "zone_pvp", None) or {}).items()
           if kind in ("Alliance", "Horde") and m in mapzones.MAPS and mapzones.MAPS[m].get("area")}
    return own.get


SPAWN_POINTS_REACH = 2500.0


def table_spawns(hub, side=None):
    index = glow_index(hub)

    def find_spawns(e):
        ids = [("npc", str(m)) for m in e.get("mi") or ()]
        if not ids and e.get("it"):
            ids = [(kind, str(i)) for kind, i in index.item_sources(e["it"])]
        at, out = e.get("at") or (), {}
        if len(at) < 2:
            return []
        for kind, i in ids:
            for p in index.world_spawns(kind, i, side() if side else None):
                if p[0] == e.get("inst") and math.hypot(p[1] - at[0], p[2] - at[1]) <= SPAWN_POINTS_REACH:
                    out.setdefault((round(p[1]), round(p[2])), None)
        return [list(p) for p in out]
    return find_spawns


def found_inside(hub):
    index = glow_index(hub)
    area_of = {d["key"]: d.get("area") for d in hub.dungeons.list}
    ours = {str(a) for a in area_of.values() if a}

    def found_in(item, run):
        area = str(area_of.get(run[0]))
        spawns = [(a, p) for kind, oid in index.item_sources(item)
                  for a, pts in (((index.npcs if kind == "npc" else index.objects).get(str(oid)) or {}).get("s") or {}).items()
                  for p in pts]
        if any(a == area for a, _ in spawns):
            return True
        return bool(spawns) and all(p[0] < 0 or p[1] < 0 for _, p in spawns) and not any(a in ours for a, _ in spawns)
    return found_in


CAMP_DANGER_OWN = 1.0


def camp_danger(hub, faction):
    def danger_of(inst, level, own):
        rows = hub.world.threats(inst, level, faction, fight=True)
        if not len(rows) or not own:
            return rows[:0]
        pad = CAMP_CLEAR + 3 * CAMP_CELL
        ns, ws = [p[0] for p in own], [p[1] for p in own]
        rows = rows[(rows[:, 3] > 0) & (rows[:, 0] >= min(ns) - pad) & (rows[:, 0] <= max(ns) + pad)
                    & (rows[:, 1] >= min(ws) - pad) & (rows[:, 1] <= max(ws) + pad)]
        if len(rows):
            mine = np.array(own, float)
            theirs = np.zeros(len(rows), bool)
            for k in range(0, len(mine), 256):
                part = mine[k:k + 256]
                theirs |= ((np.abs(rows[:, None, 0] - part[None, :, 0]) < CAMP_DANGER_OWN)
                           & (np.abs(rows[:, None, 1] - part[None, :, 1]) < CAMP_DANGER_OWN)).any(axis=1)
            rows = rows[~theirs]
        return rows
    return danger_of


ESCORT_NEAR = 60.0


def escort_of(hub, steps, st):
    if st.get("objective") in ("kill", "loot") or st.get("quest") is None or st.get("get"):
        return None
    pick = next((s for s in steps if s.get("kind") == "pickup" and s.get("quest") == st["quest"] and s.get("at")), None)
    if pick:
        who, npc, at = pick.get("npc"), pick.get("npcId"), (pick["inst"], *pick["at"][:2])
    else:
        g = next(iter((questplan.book().quests.get(st["quest"]) or {}).get("start") or ()), None)
        who, npc = g and g.get("name"), g and g.get("npc")
        at = g and g.get("map") is not None and world_pos(g["map"], g["x"] / 100, g["y"] / 100)
    if not who or not at:
        return None
    near = lambda e: math.hypot(e["pts"][0][0] - at[1], e["pts"][0][1] - at[2])
    if npc:
        walks = [e for ws in hub.world.escorts.values() for e in ws if e["map"] == at[0] and e.get("entry") == npc]
    else:
        walks = [e for e in hub.world.escorts.get(who, ()) if e["map"] == at[0] and near(e) <= ESCORT_NEAR]
    walk = min(walks, key=near) if walks else None
    return walk and {**walk, "who": who}


def escort_seconds(hub, st, steps=()):
    walk = escort_of(hub, steps, st)
    if not walk:
        return None
    pts = walk["pts"]
    yards = sum(math.dist(a[:2], b[:2]) for a, b in zip(pts, pts[1:]))
    yours = plan_walk(hub)((walk["map"], *pts[0][:2]), (walk["map"], *pts[-1][:2]))
    return max(0.0, yards / director_rules.PLAN["escort_walk"].value - yours)


TALK_KINDS = ("pickup", "turnin", "errand")

WALK_ALONG = 1.25

WANDER_STAND = 15.0

WALK_SAME = 20.0

WALK_ALONG_LEAST = 30.0


def talk_npc(st):
    if st.get("kind") in TALK_KINDS:
        return st.get("npc") or None
    if st.get("kind") == "objective" and st.get("talk"):
        return (st.get("npc") if st.get("get") else st.get("target")) or None
    return None


def npc_ids(hub, name):
    ids = list(glow_index(hub).npc_names.get(name.lower(), ()))
    ids +=[str(sv["id"]) for sv in getattr(hub.world, "services", None) or () if sv.get("n") == name and sv.get("id")]
    return list(dict.fromkeys(str(i) for i in ids))


WALK_ACROSS = 40.0


def walk_across(pts):
    return max((math.dist(a, b) for k, a in enumerate(pts) for b in pts[k + 1:]), default=0.0)


def npc_walk(hub, name, inst, at):
    ids = npc_ids(hub, name)
    for walks in (getattr(hub.world, "patrols", None) or {}, getattr(hub.world, "giver_walks", None) or {}):
        best = None
        for i in ids:
            for r_inst, pts in walks.get(i, ()):
                if r_inst != inst or len(pts) < 2:
                    continue
                pts = [(float(n), float(w)) for n, w in pts]
                near = min(math.hypot(n - at[0], w - at[1]) for n, w in pts)
                if near <= PATROL_NEAR and (best is None or near < best[0]) and walk_across(pts) >= WALK_ACROSS:
                    best = (near, pts)
        if best:
            return [[round(n, 1), round(w, 1)] for n, w in best[1]]
    return None


def walk_stretch(walk, a, b):
    closed = math.dist(walk[0], walk[-1]) <= WALK_SAME
    if a <= b:
        return walk[a:b + 1]
    return walk[a:] + walk[1:b + 1] if closed else walk[b:a + 1][::-1]


def walk_on_way(seconds, inst, prev, walk, nxt):
    entry = min(range(len(walk)), key=lambda k: math.dist(walk[k], prev))
    if nxt is None:
        return False, [walk[entry]]
    out = min(range(len(walk)), key=lambda k: math.dist(walk[k], nxt))
    near, nearest = math.dist(walk[entry], prev) + WALK_SAME, entry
    yards, entry = min((sum(math.dist(p, q) for p, q in zip(s, s[1:])), k) for k in range(len(walk))
                       if math.dist(walk[k], prev) <= near for s in [walk_stretch(walk, k, out)])
    if yards < WALK_ALONG_LEAST:
        return False, [walk[nearest]]

    def cost(a, b):
        if seconds is not None:
            got = seconds(inst, tuple(a), [tuple(b)])
            if isinstance(got, (list, tuple)) and got and isinstance(got[0], dict) and got[0].get("seconds") is not None:
                return got[0]["seconds"]
        return math.dist(a, b) / RUN_SPEED
    there = cost(prev, walk[entry])
    on = there + yards / RUN_SPEED + cost(walk[out], nxt) <= WALK_ALONG * (there + cost(walk[entry], nxt))
    return (True, walk_stretch(walk, entry, out)) if on else (False, [walk[nearest]])


def talk_walks(hub, steps, start=None):
    patrols = getattr(hub.world, "patrols", None)
    if not patrols:
        return steps
    find = walking_seconds(hub, "any") if getattr(hub, "paths", None) is not None else None

    def seconds(inst, a, goals):
        try:
            return find(inst, a, goals)
        except storedonly.NotBuilt:
            return None
        except Exception:
            log_error("talk walks: walking seconds")
            return None
    seconds = seconds if find else None
    wander = getattr(hub.world, "wander", None) or {}
    prev = start[1:3] if start and len(start) > 2 else None
    prev_inst = start[0] if start else None
    for k, st in enumerate(steps):
        name = talk_npc(st)
        spot = st["giverAt"][1:3] if st.get("giverAt") and st["giverAt"][0] == st.get("inst") else (st.get("at") or [])[:2]
        walk = name and st.get("at") and npc_walk(hub, name, st["inst"], spot)
        if walk:
            nxt = next((s["at"][:2] for s in steps[k + 1:] if s.get("at") and s.get("inst") == st["inst"]), None)
            came = prev if prev is not None and prev_inst == st["inst"] else st["at"][:2]
            on, way = walk_on_way(seconds, st["inst"], came, walk, nxt)
            st["patrols"], st["walker"] = [walk], "on" if on else "off"
            st.pop("walkWay", None)
            if math.dist(way[0], st["at"][:2]) > WALK_SAME:
                st.setdefault("giverAt", [st["inst"], *st["at"][:2]])
                st["at"] = list(way[0])
            st["moves"] = move_words([name], on)
        elif walks_alone(st) and st.get("who") and st.get("at"):
            st["alone"] = True
            nxt = next((s["at"][:2] for s in steps[k + 1:] if s.get("at") and s.get("inst") == st["inst"]), None)
            came = prev if prev is not None and prev_inst == st["inst"] else st["at"][:2]
            if st.get("patrols"):
                walk = [[float(n), float(w)] for n, w in max(st["patrols"], key=len)]
                st["moves"] = move_words(st["who"], walk_on_way(seconds, st["inst"], came, walk, nxt)[0])
            elif any(wander.get(str(m), 0.0) > WANDER_STAND for m in st.get("mobs") or ()):
                st["moves"] = move_words(st["who"], None)
        if st.get("at"):
            prev, prev_inst = st["at"][:2], st.get("inst")
    return steps


def move_words(names, on):
    who = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
    s = "s" if len(names) == 1 else ""
    if on is None:
        return f"{who} roam{s} the marked area."
    if on:
        return f"{who} walk{s} along your route. You'll meet {who} on the way."
    return f"{who} walk{s} the marked route, shown in blue on the map."


def step_levels(hub, mobs, who):
    spans = {}
    for i in mobs:
        m = hub.world.mobs.get(str(i))
        if m:
            data = moblevels.span(m[1], m[2]) if len(m) > 2 else None
            spans.setdefault(m[0], []).append(moblevels.game(i, data or moblevels.of_data(i)))
    return [moblevels.merge(spans.get(name, ())) for name in who]


QUESTIE_TYPES = {"kill": "monster", "loot": "item", "use": "object"}


def objective_sources(index, st, whole=True):
    out = []
    if whole and st.get("quest") is not None:
        words = st.get("target") or st.get("text")
        out.append(index.quest_sources({"quest": st.get("quest"), "type": QUESTIE_TYPES.get(st.get("objective")), "text": words}))
        t = step_target(st) or {}
        out.append([("npc", str(i)) for i in t.get("mobs") or ()] + [("object", str(i)) for i in t.get("objects") or ()])
    out.append([("npc", i) for i in index.named_in(st.get("text") or st.get("target"), words=True)])
    return [s for s in out if s]


def step_target(st):
    words = st.get("target") or st.get("text")
    return next((t for t in (questplan.book().quests.get(st.get("quest")) or {}).get("targets") or () if t.get("name") == words), None)


def walk_escorts(hub, steps):
    for st in steps:
        walk = st.get("kind") == "objective" and escort_of(hub, steps, st)
        if walk:
            st["escort"], st["escortNpc"] = walk["pts"], walk["entry"]
            st["at"] = list(walk["pts"][-1])
            stepwords.said(st, stepwords.escort(walk["who"]))
    return steps


def step_places(hub, steps, start=None):
    return talk_walks(hub, walk_escorts(hub, steps), start)


def epic_targets(hub, steps, start=None):
    walk_escorts(hub, steps)

    def reach(p, route):
        return min((seg_yards(p, a, b) for a, b in zip(route, route[1:] or route)), default=math.inf)
    for k, st in enumerate(steps):
        if st.get("kind") == "objective" and not st.get("inPlace") and not st.get("owner") and (not st.get("spawns") or not st.get("mobs") and not st.get("objects")) and st.get("at"):
            m = mapzones.step_map(st)
            spawns, sources = [], []
            for sources in objective_sources(glow_index(hub), st, whole=not st.get("spawns")) if m else ():
                pts, _ = glow_index(hub).points(sources, m)
                spawns = [p for p in (world_pos(m, x, y) for x, y in pts) if p and p[0] == st["inst"]]
                if spawns:
                    break
            if not spawns and not st.get("spawns"):
                t = step_target(st) or {}
                spawns = [p for p in (world_pos(sm, x / 100, y / 100) for sm, x, y in t.get("spots") or ()) if p and p[0] == st["inst"]]
                sources = [("npc", str(i)) for i in t.get("mobs") or ()] + [("object", str(i)) for i in t.get("objects") or ()]
            near = [p for p in spawns if math.hypot(p[1] - st["at"][0], p[2] - st["at"][1]) <= GLOW_NEAR]
            if near or spawns:
                st["spawns"] = [[round(p[1], 1), round(p[2], 1)] for p in (near or spawns)]
                for key, kind in (("mobs", "npc"), ("objects", "object")):
                    if any(s[0] == kind for s in sources):
                        st[key] = [int(i) for s, i in sources if s == kind]
        if st.get("kind") == "errand" and st.get("what") == "farm" and st.get("spawns"):
            farm_camp(hub, steps, k, st)
            continue
        mobs = st.get("mobs") if st.get("kind") == "objective" else None
        if not mobs:
            continue
        st["who"] = list(dict.fromkeys(n for n in (npc_name(hub, i) for i in mobs) if n))
        st["levels"] = step_levels(hub, mobs, st["who"])
        at, route = st["at"][:2], st.get("loop") or []
        placed = []

        def spawned():
            if not placed:
                placed.append(camp_heights(hub, st["inst"], st.get("spawns") or (), mobs))
            return placed[0]
        camp = [p for p in (spawned() if route else [tuple(p) for p in st.get("spawns") or ()])
                if (reach(p, route) <= KILL_REACH if route else math.hypot(p[0] - at[0], p[1] - at[1]) <= CAMP_NEAR)]
        st["patrols"] = [[[round(float(n), 1), round(float(w), 1)] for n, w in pts]
                         for i in mobs for inst, pts in hub.world.patrols.get(str(i), ()) if inst == st["inst"]
                         and any(math.hypot(float(n) - c[0], float(w) - c[1]) <= PATROL_NEAR for n, w in pts for c in camp + [tuple(at)])]
        if len(camp) >= 2 and st.get("objective") in ("kill", "loot", "use") and not st.get("each") \
                and (st.get("area") or not route and not discrete_spots(camp)):
            st["area"] = True
            st.pop("loop", None)
        elif len(camp) >= 2 and st.get("objective") in ("kill", "loot", "use") and not st.get("each"):
            mid = (sum(p[0] for p in camp) / len(camp), sum(p[1] for p in camp) / len(camp))
            walked = [tuple(min(pts, key=lambda p: math.hypot(p[0] - mid[0], p[1] - mid[1]))) for pts in st["patrols"]]
            prev = next((s["at"][:2] for s in reversed(steps[:k]) if s.get("at") and s.get("inst") == st["inst"]), None)
            first = prev or (route[0] if route else None)
            at_height = {tuple(p[:2]): p for p in spawned()}
            st["loop"] = [list(p) for p in camp_way(hub, st["inst"], [at_height.get(tuple(p[:2]), p) for p in camp] + walked, first)]
        if st.get("loop"):
            stops = st["loop"]
            st["loop"] = stop_heights(stops, spawned(), stand=stand_heights(hub, st["inst"], stops, spawned()))
    return talk_walks(hub, steps, start)


def farm_camp(hub, steps, k, st):
    mobs = st.get("mobs") or ()
    if mobs:
        st["who"] = list(dict.fromkeys(n for n in (npc_name(hub, i) for i in mobs) if n))
        st["levels"] = step_levels(hub, mobs, st["who"])
    spawns = camp_heights(hub, st["inst"], st["spawns"], mobs)
    if len(spawns) < 2:
        return
    prev = next((s["at"][:2] for s in reversed(steps[:k]) if s.get("at") and s.get("inst") == st["inst"]), None)
    stops = [list(p) for p in camp_way(hub, st["inst"], spawns, prev)]
    st["loop"] = stop_heights(stops, spawns, stand=stand_heights(hub, st["inst"], stops, spawns))


def camp_way(hub, inst, spawns, start=None):
    pts, heights = [tuple(p[:2]) for p in spawns], [height_of(p) for p in spawns]
    return cover_route(pts, start=start, stand=standable(hub, inst, pts), heights=heights) \
        or cover_route(pts, start=start, heights=heights)


def npc_name(hub, npc):
    m = hub.world.mobs.get(str(npc))
    if m:
        return m[0]
    index = glow_index(hub)
    return ((getattr(index, "npcs", None) or {}).get(str(npc)) or {}).get("n")


def camp_heights(hub, inst, spawns, mobs):
    spots = [tuple(p[:2]) for p in spawns]
    best = [height_of(p) if height_of(p) is not None else math.nan for p in spawns]
    for mob in mobs if not all(math.isfinite(z) for z in best) else ():
        for k, z in enumerate(hub.world.spot_heights(str(mob), inst, spots)):
            if not math.isfinite(best[k]) and math.isfinite(z):
                best[k] = z
    return [(n, w, z) for (n, w), z in zip(spots, best)]


def epic_started(hub, key):
    sh = getattr(hub, "shared", None)
    epic = sh.epic_of(key, playing_char(hub) if sh.profs else None)[0] if sh else None
    return epic or {}


def quest_levels_of(key, ranges):
    out = []
    for r in ranges or ():
        if not isinstance(r, (list, tuple)) or len(r) != 2:
            raise TypeError(f"a level range: {r!r}")
        out.append((int(r[0]), None if r[1] is None else int(r[1])))
    return tuple(sorted(out, key=lambda r: r[0])) if key.startswith("zone:") else ()


def quest_colours_of(key, colours):
    out = set()
    for c in colours or ():
        if not isinstance(c, str):
            raise TypeError(f"a colour: {c!r}")
        if c not in LEVEL_TIERS:
            raise ValueError(f"a colour: {c!r}")
        out.add(c)
    return tuple(c for c in LEVEL_TIERS if c in out) if key.startswith("zone:") and len(out) < len(LEVEL_TIERS) else ()


def dungeons_out_of(key, keys):
    out = set()
    for k in keys or ():
        if not isinstance(k, str) or not k:
            raise TypeError(f"a dungeon's key: {k!r}")
        out.add(k)
    return tuple(sorted(out)) if ":" in key else ()


def in_levels(level, ranges):
    return any(lo <= level and (hi is None or level <= hi) for lo, hi in ranges)


def zone_quests(zone, ranges):
    quests = questplan.book().quests
    return [i for i in zone["quests"] if not ranges or in_levels((quests.get(i) or {}).get("level") or 1, ranges)]


def colours_empty(key, ranges):
    kind, _, rest = key.partition(":")
    zone = questplan.book().zones.get(int(rest)) if kind == "zone" and rest.isdigit() else None
    if not zone or not ranges or zone_quests(zone, ranges):
        return None
    return f"{zone['name']} has no quests in the quest colours you picked. Pick more colours to plan this zone"


def game_unknown(hub, key=None):
    me = Playing(hub)
    if getattr(hub.characters, "held", False) is True:
        return "waiting for WoW to confirm your character"
    if not (me.side and me.level) or not hub.characters.playing():
        return "the game hasn't said who's playing yet, and it needs the WoW window on screen with the strip on to say so"
    if (hub.extra or {}).get("quests") is None:
        return "the game hasn't sent your quest log yet"
    if key and (craft_item(key) is not None or (prof_line(key) is not None and level_of(hub, key))) \
            and me.bags_now is None:
        return "the game hasn't sent what's in your bags yet"
    return None


def planned_blind(hub, key=None):
    return game_unknown(hub, key) or mapzones.zones_unknown(hub)


def game_waits(hub, key=None):
    return planned_blind(hub, key) or objectives_unknown(hub)


def objectives_unknown(hub):
    ql = (hub.extra or {}).get("questlog") or {}
    if ql.get("char") == hub.characters.current:
        return None
    coming = getattr(hub, "questlog_coming", None)
    if coming:
        return f"the game is sending your quest log: {coming[0]} of {coming[1]} pages received"
    return "the game hasn't started sending your quest log yet, and it needs the WoW window on screen to send it"


def asked_epic(hub, key, anchor, parked=(), quest_levels=None, indoors=None, dungeons_out=None, quest_colours=None):
    return (None if parked else written_epic(hub, key, anchor, quest_levels, dungeons_out, quest_colours)) \
        or build_epic(hub, key, anchor, parked=parked, quest_levels=quest_levels, dungeons_out=dungeons_out,
                      quest_colours=quest_colours, **indoors_kw(indoors))


def written_epic(hub, key, anchor, quest_levels=None, dungeons_out=None, quest_colours=None):
    sh = getattr(hub, "shared", None)
    data = (sh.data or {}) if sh else {}
    epic = data.get("epic") or {}
    if epic.get("key") != key or epic.get("closed") or not same_char(epic.get("char"), playing_char(hub)):
        return None
    spot = lambda a: [a[0], *(round(float(v), 1) for v in a[1:3])] if a else None
    if spot(anchor) != spot(epic.get("anchor")):
        return None
    levels = lambda rs: [list(r) for r in rs or ()]
    if quest_levels is not None and levels(quest_levels) != levels(epic.get("questLevels")):
        return None
    if quest_colours is not None and list(quest_colours) != list(epic.get("questColours") or ()):
        return None
    if dungeons_out is not None and list(dungeons_out) != list(epic.get("dungeonsOut") or ()):
        return None
    me = Playing(hub)
    done, log = me.done, me.log
    names = {}
    for s in epic.get("steps") or ():
        for i in s.get("ids") or ():
            names.setdefault(i, s.get("name"))
    out = {"key": key, "name": epic.get("name"), "written": data.get("version"),
           "steps": [page_step(s) for s in epic.get("steps") or () if not step_done(s, done, log)],
           "quests": [{"id": i, "name": n, "state": quest_progress(i, done, log)} for i, n in names.items()],
           "later": [{**m, "missing": True} for m in epic.get("missing") or ()]
           + [{"id": q["id"], "name": q["name"], "skill": [q["line"], q["need"]], "skillName": q.get("skill"), "inLog": True}
              for q in epic.get("skillShort") or ()]
           + [{"name": e["quest"], "why": e["why"], **{k: e[k] for k in ("id", "back") if e.get(k)}}
              for e in epic.get("later") or () if e.get("wall") == "quest"],
           "next": epic.get("next"), "questLevels": epic.get("questLevels"), "questColours": epic.get("questColours"),
           "dungeonsOut": epic.get("dungeonsOut"), **epic_notes(epic)}
    made = craft_tree(hub, key, anchor, running=True) if craft_item(key) is not None or prof_line(key) is not None else None
    if made:
        out["craft"], out["materials"] = made, material_rows(made)
        if "route" in made:
            out["route"] = made["route"]
    return out


def build_epic(hub, key, anchor, parked=(), quest_levels=None, indoors=None, dungeons_out=None, quest_colours=None,
               built=None):
    if speedplan.parse(key)[0]:
        me = Playing(hub)
        key = speedplan.limited_key(key, me.level, me.xp)
    indoors = indoors if anchor else None
    shared = getattr(hub, "shared", None)
    page = hasattr(shared, "plan_report")
    try:
        ask = asked_sig(hub, key, anchor, parked, quest_levels, dungeons_out=dungeons_out, quest_colours=quest_colours,
                        **indoors_kw(indoors))
        sig = built_sig(hub, key, anchor, parked, quest_levels, dungeons_out=dungeons_out, quest_colours=quest_colours,
                        **indoors_kw(indoors))
    except Exception:
        log_error("an epic's signature")
        ask = sig = None
    hit = built_now(sig, ask, built)
    if hit is not None:
        return copy.deepcopy(hit)
    with _building_lock:
        mine = _building.get(ask) if page and ask else None
        first = page and ask is not None and mine is None
        if first:
            mine = _building[ask] = [threading.Event(), None]
    if mine is not None and not first:
        mine[0].wait()
        if mine[1] is not None:
            return copy.deepcopy(mine[1])
    try:
        if not page or getattr(shared, "working", None) == key or planreport.reporting_now():
            epic = worked_epic(hub, key, anchor, parked, sig, quest_levels, indoors, dungeons_out, quest_colours, ask)
        else:
            with planreport.reporting(lambda *said: shared.plan_report(key, *said)):
                try:
                    epic = worked_epic(hub, key, anchor, parked, sig, quest_levels, indoors, dungeons_out, quest_colours,
                                       ask)
                finally:
                    shared.plan_done(key)
        if first and epic is not None:
            mine[1] = copy.deepcopy(epic)
        return epic
    finally:
        if first:
            with _building_lock:
                _building.pop(ask, None)
            mine[0].set()


def worked_epic(hub, key, anchor, parked, sig, quest_levels=None, indoors=None, dungeons_out=None, quest_colours=None,
                ask=None):
    epic = first_stretch(hub, key, anchor, parked, quest_levels, indoors, dungeons_out, quest_colours)
    whole = epic is None
    if whole:
        epic = plan_epic(hub, key, anchor, parked, quest_levels=quest_levels, dungeons_out=dungeons_out,
                         quest_colours=quest_colours, **indoors_kw(indoors))
    if whole and epic is not None and not epic.get("waiting"):
        at = anchor or here_now(hub)
        opener = epic.pop("opener", None)
        epic = dress_epic(hub, key, epic, at, **indoors_kw(indoors))
        if opener and not opener_taken(hub, epic["steps"], opener, at):
            epic = dress_epic(hub, key, epic_trips(hub, key, opener["without"], anchor, parked), at, **indoors_kw(indoors))
    if sig and epic is not None and not epic.get("waiting"):
        epic["built"] = built_token(sig)
        keep(_built, sig, (time.time(), copy.deepcopy(epic), ask), BUILT_KEPT)
    return epic


BUILT_SECONDS = 60.0

BUILT_KEPT = 8

_built = {}

_building = {}
_building_lock = threading.Lock()


def built_now(sig, ask, built=None):
    hit = _built.get(sig) if sig else None
    if hit and time.time() - hit[0] <= BUILT_SECONDS:
        return hit[1]
    if built and ask:
        return next((epic for _, epic, asked in list(_built.values()) if asked == ask and epic.get("built") == built),
                    None)
    return None


def built_token(sig):
    return hashlib.sha1(sig.encode("utf-8")).hexdigest()[:16]


def asked_sig(hub, key, anchor, parked, quest_levels=None, indoors=None, dungeons_out=None, quest_colours=None):
    facts = [key, list(anchor) if anchor else None, indoors, sorted(parked or ()),
             None if quest_levels is None else [list(r) for r in quest_levels],
             None if quest_colours is None else list(quest_colours),
             None if dungeons_out is None else list(dungeons_out), craft_kept(hub, key).get("craft"),
             None if anchor else here_now(hub), Playing(hub).name, getattr(hub, "data_version", 0)]
    return json.dumps(facts, sort_keys=True, default=lambda o: sorted(map(repr, o)) if isinstance(o, (set, frozenset)) else repr(o))


def built_sig(hub, key, anchor, parked, quest_levels=None, indoors=None, dungeons_out=None, quest_colours=None):
    me = Playing(hub)
    done, log = me.done, me.log
    facts = [asked_sig(hub, key, anchor, parked, quest_levels, indoors, dungeons_out, quest_colours),
             epic_inputs(hub, done, log), who_now(hub), me.level, me.xp, me.rested, me.trivial, me.auras, me.cap,
             ticks.game_facts(hub)]
    return json.dumps(facts, sort_keys=True, default=lambda o: sorted(map(repr, o)) if isinstance(o, (set, frozenset)) else repr(o))


ALONG_LEAST = 4
ALONG_AREA_LEAST = 2

ALONG_WORSE = 200.0


def along_the_way(steps, start=None, levels=None):
    out, k = list(steps), 1
    spot = plansteps.spot
    runs = planunits.runs_at([spot(s) for s in out])
    apart = plansteps.split_work(out)
    while k < len(out):
        st = out[k]
        spawns = st.get("spawns") or []
        turn = next((j for j in range(k + 1, len(out)) if out[j].get("quest") == st.get("quest") and (
            out[j].get("kind") == "turnin" or st.get("get") and out[j].get("kind") == "objective" and not out[j].get("get"))), None)
        near = planunits.reach("visit", runs[min(k, len(runs) - 1)])
        if (st.get("kind") != "objective" or st.get("objective") not in ("kill", "loot") or st.get("along") or turn is None
                or turn - k < 2 or len(spawns) < ALONG_LEAST or not spot(st) or with_others(out, st)
                or plansteps.reach_of(st, spot(out[k - 1])) <= near or plansteps.reach_of(st, start) <= near):
            k += 1
            continue
        stops = [(i, spot(out[i])) for i in [k - 1] + list(range(k + 1, turn + 1)) if spot(out[i]) and spot(out[i])[0] == st["inst"]]
        met, last = set(), None
        for (_, a), (j, b) in zip(stops, stops[1:]):
            hit = {m for m, p in enumerate(spawns) if line_reach(tuple(p[:3]), a[1:], b[1:]) <= KILL_REACH}
            if hit:
                met, last = met | hit, j
        kills = questplan.objective_kills(st.get("objective"), st.get("count"), st.get("planKills"))
        if len(met) < max(ALONG_LEAST, kills):
            k += 1
            continue
        rest, at = out[:k] + out[k + 1:], spot(st)
        detour = lambda i: plansteps.added(rest, i, at, None)
        pos = min(range(min(last, turn - 1), turn), key=detour)
        if detour(pos) > detour(k) + ALONG_WORSE:
            k += 1
            continue
        trial = rest[:pos] + [st] + rest[pos:]
        if levels is not None and below(trial, levels) - below(out, levels) or plansteps.split_work(trial) - apart:
            k += 1
            continue
        st["along"] = True
        out = trial
        runs = planunits.runs_at([spot(s) for s in out])
    return promote_along(out, levels)


def with_others(steps, st):
    return any(s is not st and s.get("kind") == "objective" and s.get("quest") == st.get("quest") for s in steps)


def below(steps, levels):
    lv = levels(steps)
    return {id(s) for s, v in zip(steps, lv) if v is not None and v < plansteps.game_level(s)}


def crosses_area(steps, j, st):
    spot, here = plansteps.spot, plansteps.spot(steps[j])
    if not here or here[0] != st["inst"]:
        return False
    ways = [[tuple(p[:3])] for p in steps[j].get("spawns") or () if steps[j].get("kind") == "objective"]
    before = spot(steps[j - 1]) if j else None
    ways.append([before[1:], here[1:]] if before and before[0] == here[0] else [here[1:]])
    spawns = [tuple(p[:3]) for p in st["spawns"]]
    return len(plansteps.near_way(spawns, ways, KILL_REACH)) >= min(ALONG_AREA_LEAST, len(spawns))


def beside(steps, j, st, near):
    here = plansteps.spot(steps[j])
    if not here or here[0] != st["inst"]:
        return False
    camp = [(here[0], *p[:2]) for p in steps[j].get("spawns") or () if steps[j].get("kind") == "objective"]
    return min(plansteps.reach_of(st, p) for p in [here] + camp) <= near


def promote_along(steps, levels=None):
    out, spot = list(steps), plansteps.spot
    runs = planunits.runs_at([spot(s) for s in out])
    apart = plansteps.split_work(out)
    for st in list(out):
        k = out.index(st)
        if st.get("kind") != "objective" or st.get("objective") not in ("kill", "loot") or st.get("along") \
                or not st.get("spawns") or not spot(st) or with_others(out, st):
            continue
        rest, at = out[:k] + out[k + 1:], spot(st)
        lo = planrepair.leveled(rest, st, max([j + 1 for j in range(k) if out[j].get("quest") == st.get("quest")] + [1]), k,
                                levels(rest) if levels else None)
        own = plansteps.added(rest, k, at, None)
        cands = sorted({(cost, pos) for j in range(lo, k)
                        if crosses_area(out, j, st) or beside(out, j, st, planunits.reach("visit", runs[j]))
                        for pos in (j, j + 1)
                        for cost in [plansteps.added(rest, pos, at, None)] if cost < own - plansteps.TIE})
        was = below(out, levels) if levels and cands else set()
        for _, pos in cands:
            trial = rest[:pos] + [st] + rest[pos:]
            if (levels is None or not below(trial, levels) - was) and not plansteps.split_work(trial) - apart:
                out = trial
                runs = planunits.runs_at([spot(s) for s in out])
                break
    return out


def place_chain_trips(steps, zone, start=None, levels=None, cap=None, book_=None):
    if zone is None or not steps:
        return steps
    book_ = book_ or questplan.book()
    cap = cap if cap is not None else questplan.MAX_LEVEL
    reckon = levels or (lambda order: [planrepair.level_at(s, None, k) for k, s in enumerate(order)])
    inside, spot = (lambda s: not questplan.outside(zone, s)), plansteps.spot
    out = list(steps)
    for _ in range(planrepair.MOVES):
        lv, feel, apart = reckon(out), None, plansteps.split_work(out)
        moved = None
        quest = [s for s in out if s.get("kind") in questplan.FAR_KINDS]
        for t in questplan.trips_out(quest, inside, spot, lambda s: (s.get("quest"),), book_):
            trip = quest[t["first"]:t["last"] + 1]
            if not t["chain"] or any(s.get("cq") for s in trip):
                continue
            pos = {id(s): k for k, s in enumerate(out)}
            f, last = pos[id(trip[0])], pos[id(trip[-1])]
            for trial, moving, jumped in trip_places(out, f, last, start, inside):
                after = reckon(trial)
                if not order_kept(out, lv, trial, after, moving + jumped) \
                        or not xp_kept(out, lv, trial, after, moving, cap, book_) or plansteps.split_work(trial) - apart:
                    continue
                if feel is None:
                    need = planrepair.needs(out, reckon)
                    feel = (need, planrepair.feel_of(out, start, need)[0])
                if planrepair.feel_of(trial, start, feel[0])[0] <= feel[1] + plansteps.TIE:
                    moved = trial
                    break
            if moved is not None:
                break
        if moved is None:
            break
        out = moved
    return out


def trip_places(out, f, last, start, inside):
    trip, rest = out[f:last + 1], out[:f] + out[last + 1:]
    spots = [plansteps.spot(s) for s in rest]
    vs = planunits.visits(spots, planunits.runs_at(spots))
    left = next((v for v in vs if f - 1 in v), None) if f else None
    if left is not None and left[-1] >= f:
        yield rest[:left[-1] + 1] + trip + rest[left[-1] + 1:], trip, rest[f:left[-1] + 1]
    for place in planunits.visits([plansteps.spot(s) for s in trip]):
        moving = [trip[k] for k in place]
        at = [plansteps.spot(s) for s in moving if plansteps.spot(s)]
        if not at:
            continue
        ids, was = {id(s) for s in moving}, f + place[0]
        rest = [s for s in out if id(s) not in ids]
        spots = [plansteps.spot(s) for s in rest]
        runs = planunits.runs_at(spots)
        holds = [planrepair.bounds(rest, s) for s in moving]
        if not all(holds):
            continue
        lo, hi = max(b[0] for b in holds), min(b[1] for b in holds)
        for v in planunits.visits(spots, runs):
            near = planunits.reach("visit", runs[v[0]])
            if v[0] <= was or not all(any(planunits.apart(p, spots[m]) <= near for m in v) for p in at):
                continue
            a, b = v[0], v[-1] + 1
            while a > was + 1 and not inside(rest[a - 1]):
                a -= 1
            while b < len(rest) and not inside(rest[b]):
                b += 1
            got = plansteps.cheapest(rest, at[:1], max(a, lo, was + 1), min(b, hi), start)
            if got:
                yield rest[:got[1]] + moving + rest[got[1]:], moving, rest[was:got[1]]


def order_kept(out, lv, trial, after, moved):
    def held(order, levels):
        pos = {id(s): k for k, s in enumerate(order)}
        bounds = [(s, planrepair.bounds(order, s, levels)) for s in moved]
        return {id(s) for s, b in bounds if b and b[0] <= pos[id(s)] <= b[1]}
    return held(out, lv) <= held(trial, after)


def xp_kept(out, lv, trial, after, trip, cap, book_):
    pos, new = {id(s): k for k, s in enumerate(out)}, {id(s): k for k, s in enumerate(trial)}
    for s in trip:
        q = book_.quests.get(s.get("quest")) if s.get("kind") == "turnin" else None
        if q and lv[pos[id(s)]] is not None and after[new[id(s)]] is not None \
                and questplan.quest_xp(q, after[new[id(s)]], cap) < questplan.quest_xp(q, lv[pos[id(s)]], cap):
            return False
    return True


CUT = "_cut"


def recut_from(steps):
    for k, s in enumerate(steps):
        s[CUT] = k
    order = list(range(len(steps)))
    return {"from": order, "now": order, "cuts": [], "next": len(steps)}


def recut(record, name, steps):
    seen, was = set(), set(record["now"])
    for s in steps:
        if s.get(CUT) not in was or s[CUT] in seen:
            s[CUT] = record["next"]
            record["next"] += 1
        seen.add(s[CUT])
    after = [s[CUT] for s in steps]
    if [n for n in record["now"] if n in seen] != [n for n in after if n in was]:
        record["cuts"].append((name, record["now"], after))
    record["now"] = after
    return steps


def recut_end(steps):
    for s in steps:
        s.pop(CUT, None)
    return steps


def uncut(steps, before, after):
    on = {s[CUT] for s in steps}
    a = [n for n in before if n in on]
    by = {s[CUT]: s for s in steps}
    put = [n for n in moved_of(a, after) if by[n].get("kind") != "errand"]
    if not put:
        return None, []
    gone, back = set(put), set()
    out = [s for s in steps if s[CUT] not in gone]
    for n in put:
        k = a.index(n)
        prev = next((m for m in reversed(a[:k]) if m not in gone or m in back), None)
        pos = {s[CUT]: j for j, s in enumerate(out)}
        out.insert(pos[prev] + 1 if prev is not None else min(pos[m] for m in a if m in pos), by[n])
        back.add(n)
    return out, [by[n] for n in put]


def moved_of(before, after):
    have = set(after)
    a = [n for n in before if n in have]
    had = set(a)
    kept = set()
    for i, _, size in difflib.SequenceMatcher(None, a, [n for n in after if n in had], autojunk=False).get_matching_blocks():
        kept.update(a[i:i + size])
    return [n for n in a if n not in kept]


def new_legs(steps, before, after):
    made = set(zip(after, after[1:])) - set(zip(before, before[1:]))
    return {(id(a), id(b)) for a, b in zip(steps, steps[1:]) if (a[CUT], b[CUT]) in made}


def recut_check(record, steps, weigh, holds, givers=None):
    if not record or not record["cuts"]:
        return steps, []
    out, undone = list(steps), []
    feel, past = weigh(out)
    for name, before, after in reversed(record["cuts"]):
        trial, put = uncut(out, before, after)
        if trial is not None:
            f, p = weigh(trial)
            if f < feel - plansteps.TIE and p <= past and holds(out, trial):
                out, feel, past = trial, f, p
                undone.append((name, put))
                continue
        legs, taken = new_legs(out, before, after) if givers else None, []
        while legs and past:
            trial = givers(out, legs)
            was, now = [s[CUT] for s in out], [s[CUT] for s in trial]
            if now == was:
                break
            f, p = weigh(trial)
            if len(p) >= len(past) or not holds(out, trial):
                break
            taken += [n for n in moved_of(was, now) if n not in taken]
            legs = new_legs(trial, was, now)
            out, feel, past = trial, f, p
        if taken:
            by = {s[CUT]: s for s in out}
            undone.append((name, [by[n] for n in taken]))
    return out, undone


def order_holds(levels, cap, log_most=None, held=0):
    room = plansteps.log_room(log_most, held)

    def holds(order, trial):
        lv, after = levels(order), levels(trial)
        pos = {id(s): k for k, s in enumerate(order)}
        moved = [s for k, s in enumerate(trial) if pos.get(id(s)) != k]
        return order_kept(order, lv, trial, after, moved) and xp_kept(order, lv, trial, after, moved, cap, questplan.book()) \
            and not below(trial, levels) - below(order, levels) and not plansteps.split_work(trial) - plansteps.split_work(order) \
            and max(plansteps.log_load(trial, held)) <= max(room, max(plansteps.log_load(order, held)))
    return holds


def xp_needs(hub, steps, me=None):
    me = me or Playing(hub)
    table, cap = questplan.xp_table(), me.cap
    level, into, need, gains = me.level or 1, me.xp or 0, [], []
    for st in steps:
        need.append(table[level] - into if level < cap and table.get(level) is not None else math.inf)
        gain = st.get("xp") or 0
        gains.append(gain)
        into += gain
        while level < cap and table.get(level) is not None and into >= table[level]:
            into -= table[level]
            level += 1
    return need, gains


def final_weigh(hub, key, start, ways, levels, me=None):
    me = me or Playing(hub)
    made = {}
    lead = 1 if start else 0
    zone = questplan.epic_zone(key)

    def weigh(order):
        if not made:
            made["legs"] = leg_model(hub, me)
            made["gap"] = functools.partial(questplan.travel_gap, made["legs"], {})
            made["rule"] = plan_holdings(hub, key, me)
            made["homes"], made["busy"] = home_ways(hub, me), {}
            made["level"] = me.level or 1
        held = [None if h is holdings.LIVE else h for h in made["rule"].along(order)]
        line = questplan.leg_line([s for s in order if s.get("kind") in questplan.FAR_KINDS],
                                  lambda s: not questplan.outside(zone, s), plansteps.spot)
        got = planrepair.feel_of(order, start, planrepair.needs(order, levels), ways, gap=made["gap"], held=held,
                                 line=line, homes=homes_for(order) if made["homes"] else None, xp=xp_needs(hub, order, me),
                                 far=planrepair.needs(order, levels, prefer=False))
        return got[0], frozenset(order[m - lead][CUT] for _, m, *_ in got[4] if m >= lead)

    def homes_for(order):
        legs, kept = made["legs"], made["busy"]
        for s in order:
            if id(s) not in kept:
                kept[id(s)] = float(step_busy(hub, s, made["level"]))
        busy = [kept[id(s)] for s in order]
        rate = legs.speed / legs.scale

        def homes(spots, _, held):
            first, steps_at = (spots[0], spots[1:]) if lead else (None, spots)

            def felt(a, b, k):
                got = legs.weigh(a, b, held[k + lead] if held else None)
                return plansteps.leg(made["gap"], a, b, held[k + lead] if held else None) if got is None else got * rate

            def seconds(a, b, k):
                got = legs.seconds(a, b, held[k + lead] if held else None)
                return 0.0 if got is None else got
            saving, used = hearth.homeward(steps_at, first, felt, seconds, busy, made["homes"],
                                           legcost.ride(hearth.CAST, 1.0) * rate, hearth.LEAST * rate)
            return saving, {k + lead: h for k, h in used.items()}
        return homes
    return weigh


seg_yards = line_reach


def plan_epic(hub, key, anchor, parked=(), kept=None, quest_levels=None, indoors=None, dungeons_out=None,
              quest_colours=None, others=()):
    waiting = game_waits(hub, key)
    if waiting:
        return {"waiting": waiting}
    with asked(ask_words("plan_epic", (hub, key, anchor))):
        return planned_epic(hub, key, anchor, parked, kept, quest_levels, indoors, dungeons_out, quest_colours, others)


def planned_epic(hub, key, anchor, parked, kept, quest_levels, indoors, dungeons_out, quest_colours, others):
    epic = plan_quests(hub, key, anchor, parked, kept, quest_levels, dungeons_out=dungeons_out, quest_colours=quest_colours,
                       others=others, **indoors_kw(indoors))
    if epic and not epic.get("waiting"):
        me = Playing(hub)
        party = {m.name: m.level or 1 for m in (me, *others)} if others else None
        joined(epic["steps"], me.name, party)
        epic = epic_trips(hub, key, epic, anchor, parked, kept, others)
        joined(epic["steps"], me.name, party)
    return epic


def joined(steps, first, party):
    for step in steps if party else ():
        step.setdefault("members", [first])
        step["party"] = dict(party)
    return steps


def epic_trips(hub, key, epic, anchor, parked, kept=None, others=()):
    record = recut_from(epic["steps"])
    if key.startswith("zone:") or speedplan.is_speed(key):
        epic["steps"] = recut(record, "class trips", class_trips(hub, epic["steps"], anchor or here_now(hub), parked,
                                                                 epic.get("dungeonsOut") or (), key))
    at = tuple((anchor or here_now(hub) or ())[:3]) or None
    levels = lambda steps: group_levels(hub, steps, at, others=others)
    epic["steps"] = recut(record, "along the way", along_the_way(epic["steps"], at, levels))
    epic["steps"] = recut(record, "chain trips", place_chain_trips(epic["steps"], questplan.epic_zone(key), at, levels,
                                                                   Playing(hub).cap))
    if speedplan.is_speed(key):
        epic["steps"] = recut(record, "speed end", speed_end(hub, key, epic, at, kept))
    epic["_recut"] = record
    return epic


def speed_key(hub, build=None):
    me = Playing(hub)
    if not me.class_id or not me.level:
        return None
    return speedplan.start_key(me.class_id, me.level, build, me.xp)


def speed_offer(hub, at=None):
    me = Playing(hub)
    build, cls = hub.characters.talent_build(), me.class_id
    key = speed_key(hub, build) if at is None else speedplan.start_key(cls, at, build) if cls else None
    to, _ = speedplan.parse(key)
    if not to or to <= (at or me.level or 1):
        return None
    spells = getattr(hub, "class_spells", None) or load_class_spells()
    c = (spells.get("classes") or {}).get(str(cls)) or {}
    icons = {s["id"]: s.get("icon") for row in (c.get("levels") or {}).values() for s in row.get("spells") or ()}
    icons.update((t.get("id"), t.get("icon")) for tree in c.get("trees") or () for t in tree.get("talents") or ())
    icons.update((g.get("id"), g.get("icon")) for rows in ((spells.get("gated") or {}).get("classes") or {}).get(str(cls), {}).values()
                 for g in rows if g.get("id"))
    gains = next((k["gains"] for k in key_levels(cls, to - 1, build) if k["level"] == to), [])
    return {"key": key, "to": to, "gains": [{**g, "icon": icons.get(g["id"])} for g in gains]}


def speed_preview(quests, log):
    def giver(q, key):
        return next((giver_spot(g["map"], g["x"], g["y"]) for g in q.get(key) or ()
                     if all(g.get(k) is not None for k in ("map", "x", "y"))), None)

    groups = {}
    for qid, q in quests.items():
        nodes = groups[qid] = []
        if qid not in log:
            nodes.append({"kind": "pickup", "spot": giver(q, "start")})
        if not log.get(qid):
            for target in q.get("targets") or ():
                spot = next((s for s in target.get("spots") or () if len(s) >= 3 and None not in s[:3]), None)
                if spot:
                    nodes.append({"kind": "objective", "objective": target.get("kind"), "spot": giver_spot(*spot[:3])})
        nodes.append({"kind": "turnin", "spot": giver(q, "end")})
    return groups, ()


def speed_measure(hub, key, book, level, side, race, class_id, done, log, cap, kept=None):
    to, back = speedplan.parse(key)
    me = Playing(hub)
    skills, spells = me.skills, me.spells
    closed = lambda q: q["id"] in done or questplan.open_to(q, side, race, class_id, skills, in_log=False, cap=cap,
                                                           spells=spells)
    wanted, zone_of = speedplan.quest_set(book, hub.zone_levels or {}, level, to, log, questplan.colour, closed,
                                          questplan.in_band)
    share = speedplan.share_of(key)
    if share is None and planreport.reporting_now():
        candidates = {i: book.quests[i] for i in wanted}
        planreport.report("choose", picked=candidates, preview=speed_preview(candidates, log))
    near, rounds = (), 0
    if share is not None:
        wanted = [q for q in share if q in book.quests and not closed(book.quests[q])]
        near = tuple(q for q in speedplan.near_of(key) if q in book.quests and q not in share and not closed(book.quests[q]))
        wanted += list(near)
        rounds = 0 if kept is not None else director_rules.PLAN[
            "rest_rounds" if getattr(hub, "later", False) else "first_rounds"].value
    world = hub.world
    strength = solo_strength(hub) or {}
    rise = strength.get("rise", 1.0)
    kill = lambda lv, mob: world.kill_seconds(lv, world.typical_health(int(round(mob))), mob, rise=rise)
    wait_most = None if getattr(hub, "later", False) else director_rules.PLAN["wait_round_most"].value
    crowd, fights = speed_crowd(world, side, strength)
    chars = getattr(hub, "characters", None)
    meter = getattr(hub, "meterdays", None)
    pulls = meter.recent_pulls(getattr(chars, "current", None), level) if meter else {}
    if not isinstance(pulls, dict):
        pulls = {}
    build = chars.talent_build() if chars else None
    sp = speedplan.Speed(to, grind_rate(hub, side, set(zone_of.values())), kill, back, zone_of, 0.0,
                                   me.speed or questplan.RUN, elite_shares(hub, side),
                                   glow_index(hub).drop_rate, share, mob_levels(hub),
                                   plan_walk(hub),
                                   near, rounds, grind_camps(hub),
                                   wait_most, speedplan.spare_of(key), lambda st: escort_seconds(hub, st),
                                   ground_price(hub),
                                   bars=speedplan.bars_of(key),
                                   part=speedplan.part_of(key),
                                   stand=lambda spot: world.stand(spot[0], level, side)(spot),
                                   crowd=crowd, fights=fights, pulls=pulls, pull_level=level,
                                   capacity=strength.get("capacity"), above=strength.get("above"),
                                   strength=(lambda lv: strength_of(class_id, max(1, int(lv)), build)) if class_id else None,
                                   fight=speed_fight(hub, rise))
    sp.flights = len((me.taxi or {}).get("ids") or ()) >= 2
    if ((getattr(hub, "extra", None) or {}).get("equipped") or {}).get("items"):
        gear = []

        def upgrade(row, at):
            if not gear:
                gear.append(wearer(hub, in_game=True))
            base, worn = gear[0]
            options = [(i, ITEM_TIPS.stats(i)) for i in row["rewards"]["choice"]]
            return bool(upgrades.reward_picks(options, dict(base, level=at), worn)[1])
        sp.upgrade = upgrade
    _holds[key] = sp.takes_at
    chains = classtrip.offers(classtrip.chains(), class_id, side, race, done, set(log), level, max(0, to - 1 - level), cap,
                              None, quest_opens(hub, key))
    chained = {q for c in chains for q in c["q"]}
    sp.class_xp = sum(questplan.quest_xp(book.quests[q], max(level, c["lv"]), cap) for c in chains for q in c["q"]
                      if q in book.quests)
    if share is None:
        wanted = [q for q in wanted if q not in chained or q in log] + [q for q in back if q not in wanted]
    return wanted, sp


_holds = {}


CONTROLS = ("stun", "polymorph", "fear", "disorient", "charm", "root")


def solo_strength(hub):
    me = Playing(hub)
    if not me.class_id or not me.level:
        return None
    chars = getattr(hub, "characters", None)
    return strength_of(me.class_id, me.level, chars.talent_build() if chars else None)


def strength_of(cls, level, build=None):
    import gamedata
    key = (cls, level, build)
    if key not in _strengths:
        facts, has = spell_facts(), set()
        for g in gamedata.class_gains(cls, build):
            if g["level"] > level:
                continue
            traits, f = set(g["traits"]), facts.get(g["id"]) or {}
            has |= traits & {"pet", "area"}
            has |= {"heal"} if traits & {"heal", "absorb"} else set()
            has |= {"escape"} if traits & {"escape", "immune"} else set()
            has |= {"control"} if f.get("cc") in CONTROLS else set()
            has |= {"armor"} if f.get("skill") == "armor" else set()
        w = {k: v.value for k, v in director_rules.CAPACITY.items()}
        solo = director_rules.SOLO
        pet = "pet" in has
        _strengths[key] = {"capacity": w["base"] + sum(w[k] for k in has), "has": sorted(has),
                           "above": solo["pet_above" if pet else "above"].value,
                           "rise": solo["pet_rise"].value if pet else 1.0,
                           "many": (w["area_joiner"] if "area" in has else 1.0) * (w["pet_joiner"] if pet else 1.0)}
    return _strengths[key]


_strengths = {}


def speed_crowd(world, side, strength=None):
    import aoespots
    kept, crowds, fights = aoespots.abilities(), {}, {}
    ranged = lambda c: aoespots.stays_at_range(kept, c, world.mobs.get(c))
    many = (strength or {}).get("many", 1.0)

    def crowd(level):
        if level not in crowds:
            crowds[level] = world.crowd(level, side, ranged, many)
        return crowds[level]

    def fought(level):
        if level not in fights:
            fights[level] = world.fights(level, side, ranged)
        return fights[level]
    return crowd, fought


def speed_fight(hub, rise=1.0):
    world = hub.world

    def fight(level, got, spawns=None):
        mobs = [m for m in (world.mobs.get(str(i)) for i in got[2] or ()) if m]
        health = [(m[4] + m[5]) / 2 for m in mobs if m[4] > 0]
        pts = tuple((round(float(s[1]), 1), round(float(s[2]), 1)) for s in spawns or ())
        spacing = _camp_spacing(pts) if len(pts) > 1 else None
        sec = world.kill_seconds(level, sum(health) / len(health) if health else world.typical_health(int(round(got[1]))),
                                 got[1], spacing, rise)
        if len(pts) > 1 and got[0]:
            back = camp_back(hub, [str(i) for i in got[2]])
            sec = max(sec, max(0.0, got[0] - len(pts)) * back / len(pts) / got[0])
        return sec
    return fight


def grind_rate(hub, side, maps):
    maps = {int(m) for m in maps}
    insts = {int(mapzones.MAPS[str(m)]["instance"]) for m in maps
             if (mapzones.MAPS.get(str(m)) or {}).get("instance") is not None}
    world, cap, kept = hub.world, Playing(hub).cap, {}

    def rate(level):
        if level not in kept:
            best = max((xp for i in insts for m, xp in grindbar.zone_xp(hub, i, level, side).items() if m in maps),
                       default=0)
            kept[level] = best / 3600.0 if best > 0 else \
                kill_xp(level, level, cap) * world.xp.share(level, level) / world.kill_seconds(level, world.typical_health(level))
        return kept[level]
    return rate


def speed_end(hub, key, epic, at, kept=None):
    to, _ = speedplan.parse(key)
    me = Playing(hub)
    level_now, xp_now = me.level or 1, me.xp or 0
    cap, table = me.cap, questplan.xp_table()

    def reckon(steps):
        costed = step_costs(hub, [dict(st) for st in steps], at)
        return speedplan.after_each(level_now, xp_now, [st.get("xp") for st in costed], table, cap,
                                    [st.get("grind") for st in costed])
    def long(steps):
        level, into = (reckon(steps) or [(level_now, xp_now)])[-1]
        g = speed_grind(hub, steps, at, level, into, to) if level < to else {"perHour": 1.0, "walk": 0.0, "xp": 0}
        return g is None or speedplan.Grind(g["perHour"] / 3600.0, g["walk"], g["xp"]).short() > 0
    share = speedplan.share_of(key)
    if kept is not None and share is not None:
        steps, gone = list(epic["steps"]), {}
    else:
        between = share is not None and speedplan.plan_end(key) > to
        steps, gone = speedplan.cut(epic["steps"], reckon, to, speedplan.part_of(key), set(share) if between else None,
                                    long, hearth.spot)
    why = say("both.speed.end", {"to": to})
    epic["later"] = list(epic.get("later") or ()) + [{"id": q, "name": name, "why": why} for q, name in gone.items()]
    level, into = (reckon(steps) or [(level_now, xp_now)])[-1]
    grind = speed_grind(hub, steps, at, level, into, to) if level < to else None
    marks = {st["grind"] for st in steps if st.get("grind")}
    after, priced = reckon(steps), {}
    for k, st in enumerate(steps):
        lift = st.get("grind")
        lv, into_ = after[k - 1] if k else (level_now, xp_now)
        if not lift or lift in priced or lift <= lv:
            continue
        gap = speedplan.xp_to(lv, into_, lift, table, cap)
        last = next((hearth.spot(s) for s in reversed(steps[:k]) if hearth.spot(s)), None) or at
        camp = grind_camp(hub, last, questplan.grind_maps([s.get("map") for s in reversed(steps[:k + 1])], at), lv, gap)
        if camp:
            parts = speedplan.sittings(camp["ground"])
            priced[lift] = {"xp": round(gap), "sec": round(camp["ground"] + camp["walk"]), "walk": round(camp["walk"]),
                            **({"sittings": [round(s) for s in parts]} if len(parts) > 1 else {})}
            steps[k] = {**st, "grindSec": priced[lift]["sec"]}
    epic["grinds"] = [g if g.get("end") else {**g, **priced.get(g.get("to"), {})} for g in epic.get("grinds") or ()
                      if g.get("end") or g.get("to") in marks]
    epic["levelTo"] = grind["to"] if grind else level
    if grind:
        parts = speedplan.sittings(grind["sec"] - grind["walk"])
        grind = {**grind, **({"sittings": [round(s) for s in parts]} if len(parts) > 1 else {})}
        epic["grinds"] = list(epic.get("grinds") or ()) + [{"end": True, **grind}]
    epic["speed"] = {**(epic.get("speed") or {}), "to": to, "grind": grind, "ended": len(gone), "cut": sorted(gone)}
    return steps


def speed_grind(hub, steps, at, level, into, to):
    cap, table = Playing(hub).cap, questplan.xp_table()
    gap = speedplan.xp_to(level, into, to, table, cap)
    last = next((hearth.spot(st) for st in reversed(steps) if hearth.spot(st)), None) or at
    maps, camp_of = questplan.grind_maps([st.get("map") for st in reversed(steps)], at), grind_camps(hub)
    camp, ground, walk, seen, lv, have, left = None, 0.0, 0.0, set(), level, into, gap
    while left > 1e-9:
        room = (table.get(lv) or 0) - have
        part = left if room <= 0 or lv >= cap else min(left, room)
        got = camp_of(last, maps, lv, part)
        if got is None:
            return None
        mark = (got.get("name"), got.get("map"))
        ground, walk = ground + got["ground"], walk + (0.0 if mark in seen else got["walk"])
        seen.add(mark)
        camp, left, lv, have = camp or got, left - part, lv + 1, 0.0
    if camp is None:
        return None
    return {"to": to, "xp": round(gap), "sec": round(ground + walk), "walk": round(walk),
            "zone": (mapzones.MAPS.get(str(camp.get("map"))) or {}).get("name"),
            **{k: camp.get(k) for k in ("name", "mobs", "ids", "inst", "at", "map", "levels")},
            "perHour": gap / ground * 3600.0 if ground > 0 else camp.get("perHour")}


def grind_camp(hub, last, maps, level, gap):
    return grind_camps(hub)(last, maps, level, gap)


def grind_camps(hub):
    side, walk_of, camps, walks = Playing(hub).side or "", plan_walk(hub), {}, {}
    towns, crowd = {}, speed_crowd(hub.world, side, solo_strength(hub))[0]

    def crowded(got, level):
        xp, per, spots = got.get("xp"), got.get("perHour"), got.get("spots")
        if not xp or not per or not spots or got.get("inst") is None:
            return got
        extra = crowd(level)([str(i) for i in got.get("ids") or ()], 1, [(got["inst"], s[0], s[1]) for s in spots])
        if extra <= 0:
            return got
        return {**got, "perHour": 3600.0 * xp / (3600.0 * xp / per + extra), "crowd": round(extra, 1)}

    def around(m):
        if m not in towns:
            towns[m] = mapzones.city_zone(m)
        return (m, towns[m])

    zoned = lambda m: (mapzones.MAPS.get(str(m)) or {}).get("type") == 3
    nearest = {}

    def rank(last, maps, level, gap):
        best = None
        for m in maps:
            if (m, level) not in camps:
                got = hub.world.grind_loop([m], level, side, near=(last[1], last[2]), near_inst=last[0])
                camps[(m, level)] = crowded(got, level) if got and got.get("perHour") else None
            got = camps[(m, level)]
            if got is None:
                continue
            spot = (got["inst"], *got["at"][:2])
            if (tuple(last), spot) not in walks:
                walks[(tuple(last), spot)] = (walk_of(last, spot), walk_of(spot, last))
            there, back = walks[(tuple(last), spot)]
            ground = max(gap, 0.0) / (got["perHour"] / 3600.0)
            if best is None or ground + there + back < best[0]:
                best = (ground + there + back, got, ground, there)
        return best

    def camp(last, maps, level, gap):
        if not last:
            return None
        maps = [m for m in dict.fromkeys(z for m in maps if m is not None for z in around(m)) if m is not None and zoned(m)]
        best = rank(last, maps, level, gap)
        if best is None:
            if tuple(last) not in nearest:
                far = [(mapzones.zone_yards(int(m), *last[:3]), int(m)) for m in mapzones.MAPS if zoned(m)]
                nearest[tuple(last)] = [m for d, m in sorted(far) if math.isfinite(d)]
            for m in nearest[tuple(last)]:
                best = rank(last, [m], level, gap) if m not in maps else None
                if best is not None:
                    break
        return None if best is None else {**best[1], "ground": best[2], "walk": best[3]}
    return camp


def class_me(hub, me=None):
    me = me or Playing(hub)
    return {"level": me.level or 1, "xp": me.xp or 0, "classId": me.class_id, "side": me.side or "",
            "race": me.race, "done": me.done, "log": set(me.log)}


_quest_reader = None


def closed_places(hub, side):
    return {k: (hub.dungeons.by_key.get(k) or {}).get("name") or k
            for k, s in hub.dungeons.open_now(side or None).items() if not s.get("open")}


def quest_reader(hub):
    me = Playing(hub)
    level, side, cls = me.level or 1, me.side or "", me.class_id
    done, log = me.done, me.log
    skills, spells, cap = me.skills, me.spells, me.cap
    closed = closed_places(hub, side)
    b = questplan.book()
    key = (id(b), level, side, me.race_name, cls, frozenset(done), frozenset(log), tuple(sorted(skills.items())),
           None if spells is None else frozenset(spells), cap, tuple(sorted(closed)))
    global _quest_reader
    got = _quest_reader
    if got is None or got[0] != key:
        got = _quest_reader = (key, questplan.QuestPlan(
            "item:0", "", [], b, lambda m, x, y: world_pos(m, x / 100, y / 100), level, 0, side,
            me.race, cls, skills, done, log, None, cap=cap, spells=spells, closed=closed))
    return got[1]


def class_chains(hub):
    me = class_me(hub)
    if not me["classId"]:
        return []
    cap = Playing(hub).cap
    return classtrip.offers(classtrip.chains(), me["classId"], me["side"], me["race"], me["done"], me["log"], cap, 0, cap,
                            class_near(hub, here_now(hub)), quest_opens(hub))


def mob_levels(hub):
    def mob_level(npc):
        m = hub.world.mobs.get(str(npc))
        return (m[1] + m[2]) / 2 if m else None
    return mob_level


def mob_ranks(hub):
    def mob_rank(npc):
        m = hub.world.mobs.get(str(npc))
        return m[3] if m else None
    return mob_rank


GUARD_REACH = 60.0


def walled_spots(hub, side):
    paths = getattr(hub, "paths", None)
    caps = getattr(paths, "capitals", None)
    enemy = caps.enemy(side) if isinstance(caps, nav.Capitals) else frozenset()
    if not enemy:
        return None
    kept = {}

    def walled(spots):
        for p in spots:
            key = tuple(round(float(v), 1) for v in p)
            if key not in kept:
                try:
                    z = np.array([p[3] if len(p) > 3 else np.nan], np.float64)
                    got = paths.cities_at(p[0], np.array([p[1]], np.float64), np.array([p[2]], np.float64), z)
                    kept[key] = got is not None and int(got[0]) in enemy
                except (OSError, ValueError, KeyError):
                    kept[key] = False
        return [kept[tuple(round(float(v), 1) for v in p)] for p in spots]
    return walled


def guards_near(hub):
    rows = None

    def near(spots):
        nonlocal rows
        if rows is None:
            mobs, at = hub.world.mobs, hub.world.mob_spots()
            rows = np.array([(s[2], s[0], s[1], m[6]) for k, m in mobs.items() if m[3] in ELITE_RANKS
                             for s, _ in at.get(k) or ()], float).reshape(-1, 4)
        found = set()
        for map_id, x, y in spots:
            w = world_pos(map_id, x / 100, y / 100)
            if not w or not len(rows):
                continue
            inst, north, west = w[0], w[1], w[2]
            hit = (rows[:, 0] == inst) & (np.hypot(rows[:, 1] - north, rows[:, 2] - west) <= GUARD_REACH)
            found |= {int(v) for v in rows[hit, 3]}
        return found
    return near


def elite_shares(hub, side):
    world, bit = hub.world, faction_bit(side)
    mobs, rows, weight = world.mobs, None, {}

    def elite(mob):
        return (mobs.get(mob) or (None,) * 4)[3] in ELITE_RANKS

    def shares(q):
        nonlocal rows
        if rows is None:
            off, at = world.off_events(), world.mob_spots()
            for k, ss in at.items():
                weight[k] = sum(share for _, share in ss)
            every = np.array([(s[2], s[0], s[1], float(elite(k)), share) for k, ss in at.items()
                              if k in mobs and not friendly(mobs[k], bit) and world.fightable(k, off)
                              and world.attacks(k, bit) for s, share in ss], float).reshape(-1, 5)
            rows = {i: every[every[:, 0] == i, 1:] for i in np.unique(every[:, 0])}
        named, spots = 0.0, []
        for t in q.get("targets") or ():
            foes = [str(m) for m in t.get("mobs") or () if str(m) in mobs and not friendly(mobs[str(m)], bit)]
            of = sum(weight.get(m) or 1.0 for m in foes)
            if of:
                named = max(named, sum(weight.get(m) or 1.0 for m in foes if elite(m)) / of)
            spots += [w for s in t.get("spots") or () if len(s) >= 3 for w in [world_pos(s[0], s[1] / 100, s[2] / 100)] if w]
        elites = total = 0.0
        for inst in {w[0] for w in spots}:
            pts = np.array([w[1:3] for w in spots if w[0] == inst], float)
            r = rows.get(inst)
            if r is None:
                continue
            lo, hi = pts.min(axis=0) - GUARD_REACH, pts.max(axis=0) + GUARD_REACH
            r = r[(r[:, 0] >= lo[0]) & (r[:, 0] <= hi[0]) & (r[:, 1] >= lo[1]) & (r[:, 1] <= hi[1])]
            if not len(r):
                continue
            near = np.zeros(len(r), bool)
            for north, west in pts:
                near |= np.hypot(r[:, 0] - north, r[:, 1] - west) <= GUARD_REACH
            elites, total = elites + (r[near, 2] * r[near, 3]).sum(), total + r[near, 3].sum()
        return named, float(elites / total) if total else 0.0
    return shares


def quest_opens(hub, key=None):
    book = questplan.book()
    hold = _holds.get(key) if key and speedplan.is_speed(key) else None

    def opens(qid):
        q = book.quests.get(qid)
        if not q:
            return None
        return max(questplan.quest_waits(q) or 0, hold(q) if hold else 0) or None
    return opens


def class_near(hub, at):
    return classtrip.nearness(plan_walk(hub), giver_spot, at)


def giver_spot(m, x, y):
    return world_pos(m, x / 100, y / 100)


def class_trips(hub, steps, at, parked=(), dungeons_out=(), key=None):
    all_chains = classtrip.chains()
    if not all_chains or not steps:
        return steps
    me, cap = class_me(hub), Playing(hub).cap
    if not classtrip.open_chains(all_chains, me["classId"], me["side"], me["race"], me["done"], cap, log=me["log"]):
        return steps
    at = tuple(at[:3]) if at else None
    step_costs(hub, steps, at)

    def chain_plan(chain, quests, spot, level):
        with planreport.quiet():
            sub = quest_epic(hub, f"{classtrip.KEY}{chain['id']}", spot, parked, at_level=level, quests=quests,
                             dungeons_out=dungeons_out)
        sub_steps = (sub or {}).get("steps") or []
        if sub_steps:
            step_costs(hub, sub_steps, spot)
        return sub_steps
    return classtrip.plan(steps, at, me, all_chains, questplan.xp_table(), chain_plan, plan_walk(hub), giver_spot,
                          cap, quest_opens(hub, key))


def who_now(hub, me=None):
    me = me or Playing(hub)
    return {"level": me.level, "classId": me.class_id, "race": me.race_name, "side": me.side, "skills": me.skills}


def skills_of(me):
    return {SKILL_LINES[p["name"]]: p.get("rank") or 0 for p in me.get("professions") or () if p.get("name") in SKILL_LINES}


def spells_of(me):
    book, recipes = me.get("spells"), me.get("recipes") or {}
    if book is None and not recipes:
        return None
    return {int(s) for s in book or ()} | {int(s) for b in recipes.values() for s in b.get("known") or ()}


def given_offers(hub, done, me=None):
    answers = getattr(hub, "offers", None)
    if not answers:
        return set()
    book_ = questplan.book().quests
    seen = {q for q in answers.offered_ever() if (book_.get(q) or {}).get("unconfirmed") and not book_[q].get("unknown")}
    return {q for q in answers.known(who_now(hub, me), done) if unknown_giver(q) is not None} | seen


def unknown_giver(qid):
    q = questplan.book().quests.get(int(qid)) if qid is not None else None
    if not q or not if_offered(q):
        return None
    return next((g.get("name") for g in q.get("start") or () if g.get("name") and not g.get("item")), "")


def log_objectives(hub):
    return {e["id"]: [(o.get("text") or "", o.get("finished"), o.get("type")) for o in e.get("objectives") or ()]
            for e in log_entries(hub) if "id" in e}


def log_levels(hub):
    return {e["id"]: e["level"] for e in log_entries(hub) if "id" in e and e.get("level")}


def log_entries(hub):
    ql = (hub.extra or {}).get("questlog") or {}
    if ql.get("char") not in (None, getattr(getattr(hub, "characters", None), "current", None)):
        return []
    return ql.get("entries") or []


def plan_quests(hub, key, anchor, parked=(), kept=None, quest_levels=None, indoors=None, dungeons_out=None,
                quest_colours=None, others=()):
    started = epic_started(hub, key) if quest_levels is None or dungeons_out is None or quest_colours is None else {}
    quest_levels = quest_levels_of(key, started.get("questLevels") if quest_levels is None else quest_levels)
    quest_colours = quest_colours_of(key, started.get("questColours") if quest_colours is None else quest_colours)
    dungeons_out = dungeons_out_of(key, started.get("dungeonsOut") if dungeons_out is None else dungeons_out)
    waiting = game_waits(hub, key) or colours_empty(key, quest_levels)
    if waiting:
        return {"waiting": waiting}
    return quest_epic(hub, key, anchor, parked, given_offers(hub, Playing(hub).done), kept=kept,
                      quest_levels=quest_levels, openers=kept is None, dungeons_out=dungeons_out,
                      quest_colours=quest_colours, others=others, **indoors_kw(indoors))


def bag_items(me):
    items = (me.get("bags") or {}).get("items") or {}
    return {int(i[0]) for i in items} if isinstance(items, list) else {int(i) for i in items}


STEP_TALK = 10.0

STEP_OTHER = 30.0

STEP_RUN = 1800.0

STEP_FAR = 600.0


def objective_fights(hub, step):
    mobs = [m for m in (hub.world.mobs.get(str(m)) for m in step.get("mobs") or () if str(m).isdigit()) if m]
    fights = mobs and step.get("objective") not in ("talk", "interact", "event", "use")
    kills = questplan.objective_kills(step.get("objective"), step.get("count"), step.get("planKills")) if fights else 0
    return mobs, kills


def step_coin(hub, steps):
    for step in steps:
        if step.get("kind") == "objective":
            mobs, kills = objective_fights(hub, step)
            coin = sum(float(m[7] or 0) for m in mobs) / len(mobs) if mobs else 0.0
            if kills and coin > 0:
                step["gain"] = int(round(kills * coin))
    return steps


def step_costs(hub, steps, at, camps=False, level=None, me=None):
    me = me or Playing(hub)
    level, into, rested = level or me.level or 1, 0 if level else me.xp or 0, me.rested or 0
    cap = me.cap
    book = questplan.book()
    xp = questplan.xp_table()
    inside = {d.get("instance") for d in hub.dungeons.list}
    auras, clock = XpAuras(me.auras), 0.0
    prev = at
    walk_of = plan_walk(hub, me=me)
    held = plan_holdings(hub, me=me).along(steps)
    for k, step in enumerate(steps):
        party = [lv for name, lv in (step.get("party") or {}).items() if name != me.name]
        gain, busy = 0.0, step_busy(hub, step, level, party)
        if step["kind"] == "turnin" and step.get("quest") in book.quests and me.name in (step.get("members") or [me.name]):
            gain = questplan.quest_xp(book.quests[step["quest"]], level, cap) * auras.factor("quest", clock)
        elif step["kind"] == "objective":
            mobs, kills = objective_fights(hub, step)
            levels = [(m[1] + m[2]) / 2 for m in mobs]
            if levels:
                mob = sum(levels) / len(levels)
                gain = kills * kill_xp(level, mob, cap) * hub.world.xp.share(level, mob, step.get("inst") in inside) \
                    * auras.factor("kill", clock) * questplan.kill_share(level, party)
                more = min(gain, rested)
                gain, rested = gain + more, rested - more
            if camps and kills and gain > 0:
                step["kh"], step["kn"] = camp_reckoning(hub, step, busy / kills)
        spot = (step["inst"], *step["at"][:2]) if step.get("at") and step.get("inst") is not None else None
        walk = 0.0
        if spot and prev:
            state = None if held[k] is holdings.LIVE else held[k]
            walk = walk_of.travel(prev, spot, state)
            hearthed = step.get("hearth") or {}
            if hearthed.get("p") and hearthed.get("spot"):
                walk = min(walk, hearth.CAST + walk_of.travel(tuple(hearthed["spot"]), spot, state))
        step["xp"], step["sec"] = int(round(gain)), int(round(walk + busy))
        clock += step["sec"]
        into += gain
        while level < cap and xp.get(level) is not None and into >= xp[level]:
            into -= xp[level]
            level += 1
        prev = spot or prev
    return steps


def step_busy(hub, step, level, party=()):
    if step.get("planBusy") is not None and not party:
        return step["planBusy"]
    if step.get("kind") == "objective":
        mobs, kills = objective_fights(hub, step)
        if not kills:
            escort = escort_seconds(hub, step)
            return STEP_OTHER if escort is None else escort
        health = [(m[4] + m[5]) / 2 for m in mobs if m[4] > 0]
        levels = [(m[1] + m[2]) / 2 for m in mobs if m[1]]
        camp = objective_camp(hub, step)

        def kill_s(lv):
            return hub.world.kill_seconds(lv, sum(health) / len(health) if health else hub.world.typical_health(lv),
                                          sum(levels) / len(levels) if levels else None, camp and camp[1])
        busy = kills * kill_s(level) if not party else kills / sum(1.0 / kill_s(lv) for lv in (level, *party))
        return max(busy, max(0, kills - camp[0]) * camp[2] / camp[0]) if camp else busy
    return STEP_RUN if step.get("kind") == "dungeon" else STEP_TALK


def objective_camp(hub, step):
    mobs = [str(m) for m in step.get("mobs") or () if str(m).isdigit()]
    spawns = tuple((round(float(p[0]), 1), round(float(p[1]), 1)) for p in step.get("spawns") or ())
    if not mobs or not spawns:
        return None
    return len(spawns), _camp_spacing(spawns), camp_back(hub, mobs)


@functools.lru_cache(maxsize=2048)
def _camp_spacing(spawns):
    return statistics.median(camp_spacing(spawns))


def camp_back(hub, mobs):
    world = hub.world
    backs = [world.measured_respawn(m) or world.respawn_npcs.get(m) or RESPAWN_FALLBACK for m in mobs]
    return sum(backs) / len(backs)


def run_seconds(hub, me=None):
    return lambda steps, at, level=None: [s["sec"] for s in step_costs(hub, [dict(s) for s in steps], at, level=level,
                                                                       me=me)]


def camp_reckoning(hub, step, kill_s):
    rate = 3600.0 / kill_s if kill_s > 0 else 0.0
    spawns = [(float(p[0]), float(p[1])) for p in step.get("spawns") or ()]
    patches = heat_patches(spawns) if spawns else []
    mobs = [str(m) for m in step.get("mobs") or () if str(m).isdigit()]
    n = len(patches[0][1]) if patches else None
    if n and mobs:
        rate = min(rate, 3600.0 * n / camp_back(hub, mobs))
    return max(1, int(round(rate))), n


def reckon_levels(hub, steps, at=None, costed=False, me=None):
    me = me or Playing(hub)
    level, into = me.level or 1, me.xp or 0
    cap, xp = me.cap, questplan.xp_table()
    copies = steps if costed else step_costs(hub, [dict(st) for st in steps], at, me=me)
    out = []
    for st in copies:
        if st.get("grind") and st["grind"] > level:
            level, into = min(st["grind"], cap), 0
        out.append(level)
        into += st.get("xp") or 0
        while level < cap and xp.get(level) is not None and into >= xp[level]:
            into -= xp[level]
            level += 1
    return out


def group_levels(hub, steps, at=None, costed=False, others=()):
    out = reckon_levels(hub, steps, at, costed)
    for m in others:
        out = [min(a, b) for a, b in zip(out, reckon_levels(hub, steps, at, me=m))]
    return out


def grind_first(steps):
    for k, st in enumerate(steps):
        j = k
        while st.get("grind") and j > 0 and steps[j - 1].get("kind") == "errand":
            j -= 1
        train = next((i for i in range(j, k) if steps[i].get("what") == "train"
                      and ((steps[i].get("need") or {}).get("level") or 0) >= st["grind"]), None)
        if train is not None:
            steps[train]["grind"] = st.pop("grind")
    return steps


def errand_kinds(key, main):
    if prof_epic(key) and main and main != key:
        return set()
    return {"train"} if key.startswith(("log:", classtrip.KEY, f"{CRAFT_EPIC}:")) else None


def chore_kinds(hub, key):
    main = (((getattr(hub, "shared", None) and hub.shared.data) or {}).get("epic") or {}).get("key")
    return planned_kinds(errand_kinds(key, main), addon_chores(((hub.status or {}).get("nums") or {}).get("addonChores")))


def plan_holdings(hub, key=None, me=None):
    me = me or Playing(hub)
    def ways():
        data = getattr(getattr(hub, "routes", None), "data", None) or {}
        return [w for ws in [data.get(kind, ()) for kind in ("rides", "doors", "movers", "teleports")]
                + [(data.get("flights") or {}).get("nodes", ())] for w in ws if w.get("needs")]

    def rewards(qid):
        return ((questplan.book().quests.get(qid) or {}).get("rewards") or {}).get("items") or ()
    if key is None:
        return holdings.Holdings(None, ways, rewards)
    only = chore_kinds(hub, key)
    if only is not None and "flightpath" not in only:
        return holdings.Holdings(None, ways, rewards)

    def learnable():
        side, level, skipped = me.side or "", me.level or 1, me.skipped or {}
        known = hub.routes.known_flights(me.taxi, side)
        gone = lambda k: k in skipped and skip_holds(k, skipped[k], level)
        return [(node["id"], at) for node, at, _ in errands_of(hub).flight_paths(known, side, gone)]
    return holdings.Holdings(learnable, ways, rewards)


DROP_LOSS = {"free": 0, "kills": 1, "progress": 1, "done": 2}


def log_drops(hub, steps, log, spare):
    steps = [s for s in steps if plansteps.dropped(s) is None]
    held, left = len(log), [q for q in spare or () if q in log]
    me = Playing(hub)
    due = plansteps.drops_due(steps, held, plansteps.log_room(me.log_most, held), len(left)) if left else []
    if not due:
        return steps
    book, walk, said = questplan.book(), plan_walk(hub), me.objectives

    def back(q, here):
        gs = [(g, world_pos(g["map"], g["x"] / 100, g["y"] / 100)) for g in book.quests[q].get("start") or ()
              if g.get("map") is not None and not (g.get("item") or g.get("inside") or g.get("dead"))]
        got = [(walk(here, p) if here and p else math.inf, g.get("name") or "") for g, p in gs]
        return min(got, default=(math.inf, ""))
    out = list(steps)
    for n, i in enumerate(due):
        i += n
        pick = out[i]
        here = plansteps.spot(pick)
        q = min(left, key=lambda q: (DROP_LOSS[drop_loss(said.get(q), log[q])[0]], back(q, here)[0], q))
        left.remove(q)
        name, giver = book.quests[q].get("name") or f"quest {q}", back(q, here)[1]
        lost, kept = drop_loss(said.get(q), log[q])
        lines = [say(f"both.speed.drop.{lost}", {"quest": name, "giver": giver})]
        if kept:
            lines.append(say("both.speed.drop.items", {"quest": name, "giver": giver}))
        text = say("both.speed.drop", {"quest": name, "new": pick.get("questName") or "the quest"})
        out.insert(i, {"kind": "errand", "what": plansteps.DROP, "key": f"{plansteps.DROP}:{q}", "quest": None,
                       "questName": text, "text": text, "why": " ".join(lines), "need": {plansteps.DROP: q},
                       "inst": pick.get("inst"), "at": list(pick.get("at") or ()) or None,
                       **({"map": pick["map"]} if pick.get("map") else {}), "_busy": 0})
    return out


def drop_loss(said, complete=False):
    def begun(words, finished):
        have = re.search(r"(\d+)\s*/\s*\d+", words or "")
        return bool(finished or have and int(have.group(1)) > 0)
    got = [(kind, begun(words, finished)) for words, finished, kind, *_ in said or ()]
    kills = any(b for k, b in got if k == "monster")
    other = any(b for k, b in got if k not in ("monster", "item"))
    kept = any(b for k, b in got if k == "item")
    return ("kills" if kills else "progress" if other else "done" if complete and not kept else "free"), kept


def flights_walked(hub, steps, at=None):
    unseen = getattr(hub.characters, "flights_unseen", None)
    maps = {s.get("inst") for s in steps} | ({at[0]} if at else set())
    walked = unseen(maps - {None}) if unseen else []
    if not walked:
        return None
    names = [n for n in (mapzones.instance_name(m) for m in walked) if n]
    return {"maps": walked, "where": " and ".join(names)}


@waited_on
def dress_epic(hub, key, epic, at, chores=True, landed=False, leave=None, indoors=None, binds=None, shared=False,
               others=()):
    d = None if ":" in key else hub.dungeons.by_key.get(key)
    only = chore_kinds(hub, key)
    step_coin(hub, epic["steps"])
    ways = plan_ways(hub, start=at, indoors=indoors) if chores else None
    shown = set()

    def chores_shown():
        if not chores or not planreport.reporting_now():
            return
        new = []
        for s in epic["steps"]:
            seen = repr(placed_step(s)) if s["kind"] == "errand" else None
            if seen and seen not in shown:
                shown.add(seen)
                new.append(s)
        planreport.report(placed=new, ordered=epic["steps"])
    zone = questplan.epic_zone(key)
    epic["reach"] = questplan.leg_line([s for s in epic["steps"] if s.get("kind") in questplan.FAR_KINDS],
                                       lambda s: not questplan.outside(zone, s), plansteps.spot)
    record = epic.pop("_recut", None)
    if chores and (record is None or record["now"] != [s.get(CUT) for s in epic["steps"]]):
        record = recut_from(epic["steps"])
    levels = lambda steps: group_levels(hub, steps, at, costed=True, others=others)
    me = {**errand_state(hub), "game": ticks.game_facts(hub), "line": epic["reach"]} if chores else None
    who = Playing(hub)
    done, log = who.done, who.log
    if chores:
        planreport.report("chores")
        step_places(hub, epic["steps"], at)
        epic["steps"] = log_drops(hub, epic["steps"], log, epic.get("drops"))
        camp_chores(hub, key, epic, at, me)
        notes = prof_chores(hub, key, epic, at, me)
        fish_chores(hub, key, epic, at, me)
        craft_chores(hub, key, epic, at, me)
        epic["steps"], more = errands_of(hub).plan(epic["steps"], None, me, at, only=only)
        epic["errandNotes"] = notes + more
        recut(record, "chores", epic["steps"])
        chores_shown()
        step_costs(hub, epic["steps"], at)
        epic["steps"], trips = core_trips(hub, epic["steps"], at, me)
        epic["errandNotes"] += trips
        recut(record, "core trips", epic["steps"])
        chores_shown()
        step_costs(hub, epic["steps"], at)
        epic["steps"] = plan_hearths(hub, epic["steps"], at, bind_steps=only is None or "bind" in only, keep=binds)
        recut(record, "binds", epic["steps"])
        chores_shown()
        if not shared:
            planreport.report("nearby")
            epic["steps"] = planrepair.while_there(epic["steps"], tuple(at[:3]) if at else None, levels,
                                                   log_most=who.log_most, ways=ways, held=len(log))
            recut(record, "while there", epic["steps"])
            chores_shown()
    if chores:
        step_places(hub, epic["steps"], at)
    if chores and not shared:
        planreport.report("settle")
        epic["steps"], _ = planlead.settle(epic["steps"], tuple(at[:3]) if at else None, log, done, levels,
                                           log_most=who.log_most, money=errand_state(hub).get("money"), ways=ways)
        recut(record, "settle", epic["steps"])
        start = tuple(at[:3]) if at else None
        epic["steps"], _ = recut_check(record, epic["steps"], final_weigh(hub, key, start, ways, levels),
                                       order_holds(levels, who.cap, who.log_most, len(log)),
                                       lambda order, legs: planrepair.open_givers(order, start, levels, legs=legs, ways=ways))
    if chores:
        epic["steps"] = errands_of(hub).join_training(epic["steps"], me)
        epic["steps"] = log_drops(hub, epic["steps"], log, epic.get("drops"))
        chores_shown()
    step_costs(hub, epic["steps"], at)
    epic["steps"] = plan_hearths(hub, epic["steps"], at, bind_steps=False, leave=leave, keep=binds)
    errand_also(hub, epic["steps"])
    if landed:
        repick_errands(hub, epic["steps"], at, leave)
    grind_first(epic["steps"])
    questplan.visit_reasons(epic["steps"], zone, hearth.towns(hub.routes.data.get("inns", ())))
    questplan.early_reasons(epic["steps"])
    step_costs(hub, epic["steps"], at, camps=True)
    for step, level in zip(epic["steps"], reckon_levels(hub, epic["steps"], at, costed=True)):
        step["lv"] = level
    for step in epic["steps"]:
        z = mapzones.step_map(step)
        if z:
            step["map"] = z
            step["zone"] = mapzones.step_zone(step)
        run = d or hub.dungeons.by_key.get(step.get("dungeon") or "")
        if step["kind"] == "dungeon" and run:
            step["bosses"] = boss_track(run, step.get("quests") or [], hub.dungeons)
            step["qmobs"] = quest_mobs(hub, run, step.get("quests") or [])
            given = given_inside(run, step.get("quests") or [])
            if given:
                step["within"] = given
            carry = carried_in(hub, step.get("quests") or [])
            if carry:
                step["carry"] = carry
    epic_targets(hub, epic["steps"], at)
    each_respawns(hub, epic["steps"])
    epic["skips"] = skips_held(hub, key) or None
    epic["walks"] = flights_walked(hub, epic["steps"], at)
    chores_shown()
    if planreport.reporting_now():
        planreport.report(finds=planreport.step_finds(epic["steps"], who.log, (hub.state or {}).get("zone"), epic),
                          ordered=epic["steps"])
    recut_end(epic["steps"])
    return epic


def each_respawns(hub, steps):
    world = getattr(hub, "world", None)
    seen = getattr(world, "measured_respawn", None) or (lambda npc: None)
    npcs, objects = getattr(world, "respawn_npcs", None) or {}, getattr(world, "respawn_objects", None) or {}
    for st in steps:
        if not st.get("each"):
            continue
        times = [seen(i) or npcs.get(str(i)) for i in st.get("mobs") or ()] + [objects.get(str(i)) for i in st.get("objects") or ()]
        st["respawn"] = int(max([t for t in times if t] or [RESPAWN_FALLBACK]))


HEARTHSTONE_SPELL = 8690
_hearth_cooldown = {"seconds": None}


def hearth_cooldown():
    if _hearth_cooldown["seconds"] is None:
        seconds = hearth.COOLDOWN
        try:
            import client
            row = next((r for r in client.rows("SpellCooldowns", stored=True) if r.get("SpellID") == str(HEARTHSTONE_SPELL)), None)
            ms = max(int(row.get("CategoryRecoveryTime") or 0), int(row.get("RecoveryTime") or 0)) if row else 0
            seconds = ms / 1000 if ms > 0 else seconds
        except Exception:
            pass
        _hearth_cooldown["seconds"] = seconds
    return _hearth_cooldown["seconds"]


def home_ways(hub, me=None):
    me = me or Playing(hub)
    bind = me.bind
    inn = bind and getattr(hub, "routes", None) is not None and hub.routes.inn(bind)
    if not inn:
        return []
    spot = (inn["map"], float(inn["at"][0]), float(inn["at"][1]))
    left = me.hearth
    out = [(spot, float(left), hearth_cooldown())] if left is not None else []
    known = me.known
    facts = spell_facts() if known else {}
    for sid in sorted(int(s) for s in known or ()):
        f = facts.get(sid) or {}
        if f.get("home") and sid != HEARTHSTONE_SPELL and f.get("cd"):
            out.append((spot, float(f["cd"]), float(f["cd"])))
    return out


def bind_inns(hub):
    faction = Playing(hub).side or ""
    keepers = {}
    for name, place, _ in errands_of(hub).places({"inn"}, faction):
        keepers.setdefault(name, place)
    inns = [i for i in hub.routes.data.get("inns", ()) if i.get("binds") and i.get("npc") in keepers]
    return inns, {i["names"][0]: (i["npc"], keepers[i["npc"]]) for i in inns}


def route_travel(hub, speed=None):
    memo = {}
    me = Playing(hub)
    side = me.side or None

    def travel(a, b, held=None):
        key = (a[0], round(a[1]), round(a[2]), b[0], round(b[1]), round(b[2]), held)
        if key not in memo:
            pace = speed or me.speed or questplan.RUN
            race, means = me.means()
            taxi, means = holdings.means_of(me.taxi, means, held)
            plans = hub.routes.plans(tuple(a[:3]), tuple(b[:3]), "", side, taxi, None, pace, most=1,
                                     race=race, wait=True, **means)
            memo[key] = plans[0]["yards"] / pace if plans else None
        return memo[key]
    return travel


def plan_walk(hub, rule=None, me=None):
    legs = leg_model(hub, me)

    def priced(price):
        def at(a, b, held=None):
            if not a or not b:
                return 0.0
            got = price(a, b, held)
            return STEP_FAR if got is None else got
        return at
    walk = priced(legs.seconds)
    walk.travel, walk.felt, walk.weigh = walk, priced(legs.felt), priced(legs.weigh)
    walk.held = rule.along if rule else None
    return walk


def plan_hearths(hub, steps, at, bind_steps=True, leave=None, keep=None):
    me = Playing(hub)
    inns, keepers = bind_inns(hub)
    gone = {k[len("bind:"):] for k in me.skipped if k.startswith("bind:")}
    walk = plan_walk(hub, plan_holdings(hub))
    return hearth.plan(steps, tuple(at[:3]) if at else None, walk, inns, me.bind or "",
                       me.hearth, hearth_cooldown(), keepers if bind_steps else None, gone, leave, keep)


def spec_name(hub, cid):
    tree = upgrades.spec_tree((hub.status or {}).get("nums") or {})
    specs = ((stat_weights().get("classes") or {}).get(str(cid)) or {}).get("specs") or ()
    name = next((s.get("name") for s in specs if s.get("tree") == tree), None) if tree else None
    return re.sub(r"\s*\(.*\)$", "", name) if name else None


def core_trips(hub, steps, at, me):
    if "train" not in (me.get("addon_chores") or ()) or me.get("known_spells") is None or not me.get("schedule"):
        return steps, []
    who = Playing(hub)
    level, cid, faction = who.level or 1, who.class_id, who.side or ""
    cap = who.cap
    errands = errands_of(hub)
    spec = spec_name(hub, cid)
    named = {k for v in me["schedule"].values() for x in v.get("spells") or () for k in (x.get("specs") or {})}
    spec = spec if not spec or spec in named else next((k for k in sorted(named) if k.startswith(spec) or spec.startswith(k)), spec)
    mine = {"level": level, "xp": who.xp or 0, "known": set(me["known_spells"]), "race": me.get("race"),
            "spec": spec, "skipped": me.get("skipped") or {}, "money": me.get("money")}
    return coretrip.plan(steps, tuple(at[:3]) if at else None, plan_walk(hub, plan_holdings(hub)), mine, me["schedule"],
                         questplan.xp_table(), errands.places({"class"}, faction, detail=cid, ids=True), errands.teaches, cap)


def camp_chores(hub, key, epic, at, errand):
    cd = camping.load()
    me = camp_state(hub, errand.get("game"), errand.get("money"))
    if key == camping.KEY:
        chores = camping.Chores(cd, me, errands_of(hub), at)
        steps, later = chores.plan(epic["steps"], epic.get("camp"), epic.get("later") or ())
        wall = chores.wall_step(steps)
        epic["steps"], epic["campLater"] = steps + ([wall] if wall else []), later
    elif key.startswith(("zone:", "log:", classtrip.KEY)):
        epic["steps"] = camping.make_camp(epic["steps"], cd, me, errands_of(hub))


_prof_data = {"camp": None, "data": None}


def prof_data():
    cd = camping.load()
    if _prof_data["camp"] is not cd:
        _prof_data.update(camp=cd, data=profepics.ProfData(cd))
    return _prof_data["data"]


def zone_mapper(hub):
    area_map = getattr(getattr(getattr(hub, "world", None), "geo", None), "area_map", None) or {}
    return lambda area: area_map.get(str(area))


def prof_state(hub, facts=None, record=None, money=None):
    if record is not None:
        return profepics.state_of(record, record.get("level"), record.get("faction"),
                                  profepics.game_ranks(record, getattr(hub, "trainer_prices", None)), None, zone_mapper(hub),
                                  prices=seen_prices(hub))
    who = Playing(hub)
    facts = ticks.game_facts(hub) if facts is None else facts
    me = who.record
    return profepics.state_of(me, who.level or 1, who.side or "",
                              profepics.game_ranks(me, getattr(hub, "trainer_prices", None)), facts.get("items"),
                              zone_mapper(hub), here_now(hub), money, seen_prices(hub))


def seen_prices(hub):
    return recipe_prices(getattr(hub, "trainer_prices", None), camping.load().priced)


def prof_line(key):
    got = profepics.epic_of(key)
    return got[0] if got and (got[2] is None or got[2] in crafting.MODES) else None


def level_of(hub, key):
    line = prof_line(key)
    pd = prof_data()
    if line is None or pd.cd.names.get(line, "") in profepics.OFFERS:
        return None
    _, to, way = profepics.epic_of(key)
    if to is None:
        to = profepics.status(pd, line, prof_state(hub))["target"]
    return line, to, way or crafting.BOTH


def prof_epics_in(hub, key):
    line = prof_line(key)
    if line is not None:
        return line, []
    epics = profepics.on(me_record(hub))
    if not (epics and (key.startswith(("zone:", "log:", classtrip.KEY)) or key == camping.KEY)):
        return None, []
    beside, names = side_lines(hub), prof_data().cd.names
    return None, sorted(n for n in epics if not any(names.get(line) == n for line in beside))


def prof_chores(hub, key, epic, at, errand):
    line, riding = prof_epics_in(hub, key)
    if line is None and not riding or line is not None and level_of(hub, key):
        return []
    pd, me, notes = prof_data(), prof_state(hub, errand.get("game"), money=errand.get("money")), []
    if line is not None:
        epic["steps"], epic["profChores"] = profepics.own_plan(epic["steps"], pd, me, errands_of(hub), at,
                                                               profepics.status(pd, line, me))
        return []
    statuses = [profepics.status(pd, pd.by_name[n], me) for n in riding if n in pd.by_name]
    epic["steps"], epic["profChores"] = profepics.ride_along(epic["steps"], pd, me, errands_of(hub), at, statuses, notes)
    return notes


def fish_chores(hub, key, epic, at, errand):
    line, riding = prof_epics_in(hub, key)
    pd, me = prof_data(), prof_state(hub, errand.get("game"), money=errand.get("money"))
    fish = pd.by_name.get(profepics.FISHING)
    fishing = profepics.status(pd, fish, me) if fish is not None and (line == fish or profepics.FISHING in riding) else None
    epic["steps"] = profepics.fish_gear(epic["steps"], pd, me, errands_of(hub), at, fishing, own=line == fish)


def prof_inputs(hub):
    me = me_record(hub)
    if not profepics.on(me):
        return None
    return [sorted(profepics.on(me)), [(p.get("name"), p.get("max")) for p in me.get("professions") or ()],
            sorted((n, len(b.get("known") or {})) for n, b in (me.get("recipes") or {}).items()),
            sorted(side_lines(hub))]


def prof_panel(hub):
    pd = prof_data()
    snap = hub.characters.snapshot()
    current = snap["current"] if hub.characters.playing() else None
    out = {"list": [], "epics": [], "alts": {}, "playing": current}
    if current:
        out.update(profepics.panel(pd, prof_state(hub), me_record(hub)))
        epic = (((getattr(hub, "shared", None) and hub.shared.data) or {}).get("epic")) or {}
        steps = epic.get("steps") or () if epic.get("char") is None or same_char(epic["char"], playing_char(hub)) else ()
        keys = [s.get("key") or "" for s in steps if s.get("k") == "S"]
        for e in out["epics"]:
            e["planned"] = any(k.startswith(f"{profepics.PREFIX}{e['line']}:") for k in keys)
    for key, record in (snap.get("chars") or {}).items():
        epics = profepics.on(record)
        if key == current or not epics:
            continue
        me = prof_state(hub, record=record)
        out["alts"][key] = [{**profepics.status(pd, pd.by_name[n], me), "hidden": bool(e.get("hidden"))}
                            for n, e in sorted(epics.items()) if n in pd.by_name]
    return out


def repick_errands(hub, steps, at, leave=None):
    errands, me = errands_of(hub), errand_state(hub)
    here = tuple(at[:3]) if at else None
    for k, st in enumerate(steps):
        if st.get("kind") != "errand" or not here:
            break
        mine = plansteps.spot(st)
        if not (leave and leave(st)) and not (mine and plansteps.gap(here, mine) <= HERE):
            e = landed_pick(st.get("also"), here)
            if e and e["npc"] != st.get("npc"):
                moved = errands.moved_to(st, (e["npc"], (e["inst"], *e["at"][:2], e["at"][2] if len(e["at"]) > 2 else None,
                                                         e.get("map")), {}), me)
                steps[k] = {**moved, **({"cost": e["cost"]} if e.get("cost") else {}),
                            **({"text": e["text"], "questName": e["text"]} if e.get("text") else {})}
    return steps


_walk_cache = {}

WALK_KEPT = 1024


def nearest_by_walk(hub, frm, places, seconds=None):
    on = [p for p in places if p[1][0] == frm[0]]
    if not on:
        return None
    key = (getattr(hub, "data_version", 0), walk_rules(hub), frm[0], round(frm[1]), round(frm[2]),
           tuple((p[0], round(p[1][1]), round(p[1][2])) for p in on))
    kept = _walk_cache.get(key, UNKEPT)
    if kept is not UNKEPT:
        return kept
    crow = lambda p: math.hypot(p[1][1] - frm[1], p[1][2] - frm[2])
    try:
        got = (seconds or walking_seconds(hub, "any"))(frm[0], frm[1:3], [p[1][1:4] if p[1][3] is not None else p[1][1:3]
                                                                         for p in on])
    except Exception:
        got = None
    if not isinstance(got, (list, tuple)) or len(got) != len(on):
        return min(on, key=crow)
    secs = [g.get("seconds") if isinstance(g, dict) else None for g in got]
    walk = lambda i: (secs[i] is None, secs[i] or 0.0, crow(on[i]))
    return keep(_walk_cache, key, on[min(range(len(on)), key=walk)], WALK_KEPT)


def errand_also(hub, steps):
    todo = [st for st in steps if st.get("kind") == "errand" and st.get("what") in ANY_NPC]
    for st in todo:
        st.pop("also", None)
    if not todo or not getattr(hub, "routes", None):
        return steps
    errands, me, who = errands_of(hub), errand_state(hub), Playing(hub)
    side = who.side or None
    race, means = who.means()
    binds = [who.bind] + [(st.get("need") or {}).get("bind") for st in steps if st.get("what") == "bind"]
    nodes = [(st.get("need") or {}).get("node") for st in steps if st.get("what") == "flightpath"]
    lands = hub.routes.landings(side, who.taxi, [b for b in binds if b],
                                [n for n in nodes if n is not None], race, **means)
    seconds = walking_seconds(hub, "any")
    for st in todo:
        places, also = errands.serving_step(st, me) or (), []
        for land in lands:
            near = [p for p in places if p[1][0] == land[0] and math.hypot(p[1][1] - land[1], p[1][2] - land[2]) <= LAND_REACH]
            best = near and nearest_by_walk(hub, land, near, seconds)
            if not best:
                continue
            m = errands.moved_to(st, best, me)
            zone = (mapzones.MAPS.get(str(m["map"])) or {}).get("name") if m.get("map") else None
            also.append({"l": [land[0], round(land[1], 1), round(land[2], 1)], "npc": m["npc"], "inst": m["inst"],
                         "at": m["at"], **{k: v for k, v in (("map", m.get("map")), ("zone", zone), ("cost", m.get("cost")),
                                                             ("text", m.get("text"))) if v}})
        if also:
            st["also"] = also
    return steps


SKILL_LINES = {"Alchemy": 171, "Blacksmithing": 164, "Enchanting": 333, "Engineering": 202, "Herbalism": 182,
               "Leatherworking": 165, "Mining": 186, "Skinning": 393, "Tailoring": 197, "Cooking": 185, "First Aid": 129,
               "Fishing": 356}


def me_record(hub):
    playing = getattr(hub.characters, "playing", None)
    return (playing() if playing else None) or {}


def class_pick(hub, chain, anchor=None):
    me = class_me(hub)
    return classtrip.pick(chain, classtrip.openings(chain, me["classId"], me["side"], me["race"], me["done"],
                                                    Playing(hub).cap, me["log"]), me["log"],
                          class_near(hub, tuple(anchor[:3]) if anchor else here_now(hub)), me["done"])


def epic_label(hub, key):
    kind, _, rest = key.partition(":")
    if not rest:
        d = hub.dungeons.by_key.get(key)
        return d and d["name"]
    if kind == "zone":
        z = questplan.book().zones.get(int(rest)) if rest.isdigit() else None
        return z and z["name"]
    if key == camping.KEY:
        return camping.NAME
    if kind == "class":
        chain = classtrip.by_id(int(rest)) if rest.isdigit() else None
        got = chain and class_pick(hub, chain)
        return chain and classtrip.title(chain, got[0] if got else classtrip.opening_of(chain, class_me(hub)["done"]))
    if prof_line(key) is not None:
        name = prof_data().cd.names.get(prof_line(key))
        return name and f"{name} epic"
    if kind == ITEM_EPIC:
        return item_name(int(rest)) if rest.isdigit() else None
    if kind == CRAFT_EPIC:
        return item_name(craft_item(key)) if craft_item(key) is not None else None
    if kind == speedplan.KIND:
        to, _ = speedplan.parse(key)
        return to and say("both.speed.name", {"to": to})
    return "Your quests" if kind == "log" else None


ITEM_EPIC = "item"

CRAFT_EPIC = "craft"


def craft_of(key):
    kind, _, rest = key.partition(":")
    item, _, way = rest.partition(":")
    if kind != CRAFT_EPIC or not item.isdigit() or way and way not in crafting.MODES:
        return None
    return int(item), way or None


def craft_item(key):
    got = craft_of(key)
    return got and got[0]


def craft_kept(hub, key):
    return epic_started(hub, key)


def craft_tree(hub, key, anchor, picks=None, running=False):
    import itemsources
    item, level = craft_item(key), level_of(hub, key)
    if item is None and level is None:
        return None
    carry = Playing(hub).bags_now
    if carry is None:
        return None
    table = craft_kept(hub, key)
    kept = table.get("craft") or {}
    picks = kept.get("picks") if picks is None else picks
    seen = hub.characters.game_said()[2] or {}
    bank = seen.get("items")
    start = table.get("anchor") or anchor
    here = tuple(start[:3]) if start else here_now(hub)
    pd, me = prof_data(), prof_state(hub)
    src = crafting.Sources(itemsources.lookup(hub), pd, known=spells_of(me_record(hub)) or (), here=here,
                           quest_seconds=lambda i, q: quest_seconds(hub, i, here), talk=STEP_TALK, me=me)
    if level:
        line, to, way = level
        up = crafting.levelling(pd, src, me, line, to, way, picks)
        goals, ups = crafting.skill_ups(pd, src, me, up["goals"], carry, picks, way, bank)
        made = crafting.materials(goals, carry, src, picks, way, bank)
        tree_finds(hub, made, pd)
        return {**made, "walls": up["walls"], "route": ups + up["route"], "line": line, "to": to, "way": way,
                "bankAt": seen.get("at")}
    have = carry.get(item, 0)
    total = kept["total"] if kept.get("total") and (running or kept["total"] > have) else have + 1
    way = craft_of(key)[1] or crafting.BOTH
    up = crafting.craft_goals(pd, src, me, item, total, carry, picks, way)
    goals, ups = crafting.skill_ups(pd, src, me, up["goals"], carry, picks, way, bank)
    made = crafting.materials(goals, carry, src, picks, way, bank)
    tree_finds(hub, made, pd)
    return {**made, "walls": up["walls"], "route": ups + up["route"], "item": item, "total": total, "way": way,
            "bankAt": seen.get("at")}


def tree_finds(hub, made, pd):
    if not planreport.reporting_now():
        return
    bank = hub.characters.game_said()[2]
    planreport.report(finds=planreport.material_finds(made["rows"], pd.cd.item, (bank or {}).get("items")))


def quested_for(made):
    return sorted({r["ways"]["quest"]["id"] for r in made["rows"] if r["short"] and r["pick"] == "quest"})


def quest_seconds(hub, item, at):
    with planreport.quiet():
        sub = quest_epic(hub, f"{ITEM_EPIC}:{item}", at)
    steps = (sub or {}).get("steps") or []
    return float(sum(s["sec"] for s in step_costs(hub, steps, at))) if steps else None


def craft_picks(made):
    return {str(r["item"]): r["pick"] for r in made["rows"] if r["short"] and r["pick"] and r["kind"] != "goal"}


def carried_now(hub, epic):
    chars = getattr(hub, "characters", None)
    bags = chars.bags_now() if epic and hasattr(chars, "bags_now") else None
    if bags is None:
        return epic
    if epic.get("materials"):
        rows = []
        bank = (chars.game_said()[2] or {}).get("items") or {} if hasattr(chars, "game_said") else {}
        for r in epic["materials"]:
            banked = min(r.get("banked") or 0, bank.get(r["item"], 0))
            need, have = r.get("total", r["need"]), bags.get(r["item"], 0) + banked
            if have >= need:
                continue
            cost = int(round(r["cost"] * (need - have) / r["short"])) if r["short"] else r["cost"]
            rows.append({**{k: v for k, v in r.items() if k != "banked"}, "need": need, "have": have, "short": need - have,
                         "cost": cost, **({"banked": banked} if banked else {})})
        epic["materials"] = rows
    name = prof_data().cd.item_name
    steps = epic.get("steps") or ()
    table = [{**s, "k": plansteps.EPIC_CODE.get(s.get("kind"), s.get("k"))} for s in steps]
    facts = {**ticks.game_facts(hub), "items": bags} if hasattr(chars, "playing") else {"items": bags}
    for s, t in zip(steps, table):
        still = planlead.still_needed(t, table, (), facts)
        rows = step_progress(s, bags, name, still)
        if rows:
            s["objs"] = rows
        if s.get("what") != "supplies":
            continue
        need, key = s.get("need") or {}, str(s.get("key") or "")
        sell = camping.SELL_KEY in key
        want = lambda i, n: still[int(i)] if still is not None and int(i) in still else int(n)
        left = ([(name(int(e[0])), bags.get(int(e[0]), 0) - int(e[1])) for e in need.get("most") or ()
                 if bags.get(int(e[0]), 0) > int(e[1])] if sell else
                [(name(int(i)), want(i, n) - bags.get(int(i), 0)) for i, n in need.get("items") or () if want(i, n) > bags.get(int(i), 0)])
        if left:
            auction = ":auction" in key
            s["text"] = camping.buy_line(left, auction, key.endswith(camping.BANK_KEY), sell, s.get("seen"))
            if "questName" in s:
                s["questName"] = s["text"]
    return epic


def step_progress(s, bags, name, still=None):
    if s.get("what") not in ("supplies", "farm", "craft"):
        return []
    need = s.get("need") or {}
    sell = s.get("what") == "supplies" and camping.SELL_KEY in str(s.get("key") or "")
    rows = need.get("most") if sell else [s["made"]] if s.get("what") == "craft" and s.get("made") else need.get("items")
    out = []
    for e in rows or ():
        item, mark, have = int(e[0]), int(e[1]) if len(e) > 1 else 0 if sell else 1, bags.get(int(e[0]), 0)
        if still is not None and not sell and len(e) <= 2 and item in still:
            mark = still[item]
        done, total = min(have, mark), mark
        if len(e) > 2:
            n = int(e[2])
            done, total = n - max(0, min(n, have - mark if sell else mark - have)), n
        out.append({"text": s.get("target") if s.get("what") == "farm" and s.get("target") else name(item),
                    "done": done, "need": total, "finished": done >= total})
    return out


def material_rows(made):
    import market
    table = item_table()
    out, rows, merged = [], made["rows"], {}
    total, banked = {}, {}
    for r in rows:
        if r["kind"] != "goal" and not r.get("level"):
            total[r["item"]] = total.get(r["item"], 0) + r["need"]
            banked[r["item"]] = banked.get(r["item"], 0) + (r.get("banked") or 0)
    for r in rows:
        if r["kind"] == "goal" or not r["short"]:
            continue
        crafts, p = [], r["parent"]
        while p is not None and rows[p]["kind"] != "goal":
            crafts.append(rows[p]["item"])
            p = rows[p]["parent"]
        same = (r["item"], r["kind"], tuple(crafts))
        if same in merged:
            got = out[merged[same]]
            for k in ("need", "have", "short", "cost"):
                got[k] += r[k]
            continue
        merged[same] = len(out)
        ways, row = r.get("ways") or {}, table.get(str(r["item"])) or ()
        icon = row[2] if len(row) > 2 and row[2] else None
        spot = ways.get(r["pick"]) if r["pick"] in ("grind", "gather") else None
        vendor, quest = (ways.get("vendor") or {}).get("name"), (ways.get("quest") or {}).get("name")
        out.append({"item": r["item"], "name": r["name"], "q": row[1] if len(row) > 1 else 1,
                    "icon": icon or "inv_misc_questionmark", "iconStored": bool(icon) and market.icon_stored(icon),
                    "kind": r["kind"], "depth": r["depth"], "need": r["need"], "have": r["have"], "short": r["short"],
                    "total": total.get(r["item"], r["need"]),
                    **({"banked": banked[r["item"]]} if banked.get(r["item"]) else {}),
                    "pick": r["pick"], "cost": r["cost"], "vendor": vendor, "quest": quest,
                    "zone": (mapzones.MAPS.get(str(spot.get("map"))) or {}).get("name") if spot else None,
                    "keys": {"grind": "grind" if ways.get("grind") else "gather" if ways.get("gather") else None, "quest": quest,
                             "craft": True if ways.get("craft") else None, "buy": vendor,
                             "auction": True if ways.get("auction") else None}})
    return out


def craft_chores(hub, key, epic, at, errand):
    made, item = epic.get("craft"), craft_item(key)
    if not made or item is None and prof_line(key) is None:
        return
    pd, me = prof_data(), prof_state(hub, errand.get("game"), money=errand.get("money"))
    chores = profepics.Chores(pd, me, errands_of(hub), at, own=True)
    own = key if item is not None else profepics.epic_key(made["line"])
    epic["steps"] = crafting.chores(epic["steps"], made, chores, pd, me, own)


def item_quest(hub, rest):
    import itemsources
    got = itemsources.lookup(hub).quests(int(rest)) if rest.isdigit() else []
    return got[0]["id"] if got else None


def flight_model(hub, me=None):
    me = me or Playing(hub)
    side = me.side or ""
    routes_ = getattr(hub, "routes", None)
    data = getattr(routes_, "data", None) or {}
    flights = data.get("flights") or {}
    taxi = me.taxi
    race, means = me.means()
    nodes = [n for n in flights.get("nodes", ()) if n.get("side") in (None, side)]
    speed = me.speed or questplan.RUN
    exposed = exposure(hub, me)
    known = (lambda have: routes_.known_flights(have, side)) if hasattr(routes_, "known_flights") else (lambda have: set())
    ways = lambda name, *a, **k: getattr(routes_, name)(*a, **k) if hasattr(routes_, name) else ()
    models = {}

    def model(held):
        got = models.get(held, UNKEPT)
        if got is UNKEPT:
            have, more = holdings.means_of(taxi, means, held)
            got = models[held] = questplan.flight_travel(nodes, flights.get("hops", ()), known(have), speed,
                                                         getattr(routes_, "fly", questplan.FLY),
                                                         ways("open_doors", side or None, race, **more),
                                                         ways("crossings", side or None, race, speed, **more), exposed)
        return got
    scale = questplan.WALK_MARGIN if sum(1 for n in nodes if n["id"] in known(taxi)) < 2 else 1.0

    def travel(a, b, held=None):
        yards = model(held or holdings.LIVE)(a, b)
        return None if yards is None else yards / scale

    def clock(a, b, held=None):
        yards = model(held or holdings.LIVE).clock(a, b)
        return None if yards is None else yards / scale

    def seconds(a, b, held=None):
        yards = model(held or holdings.LIVE).clock(a, b)
        return None if yards is None else yards / speed

    def felt(a, b, held=None):
        yards = model(held or holdings.LIVE)(a, b)
        return None if yards is None else yards / speed

    def weigh(a, b, held=None):
        yards = model(held or holdings.LIVE).weigh(a, b)
        return None if yards is None else yards / speed

    def walks(a, b, held=None):
        return model(held or holdings.LIVE).walks(a, b)
    travel.clock, travel.seconds, travel.felt, travel.weigh, travel.walks = clock, seconds, felt, weigh, walks
    travel.speed, travel.scale = speed, scale
    return travel


PRICES_KEPT = 8


def leg_model(hub, me=None):
    me = me or Playing(hub)
    side = me.side or None
    race, means = me.means()
    routes_ = getattr(hub, "routes", None)
    key = (getattr(hub, "data_version", 0), id(routes_), id(getattr(hub, "zone_levels", None)), side, race,
           me.speed, getattr(routes_, "fly", None), taxi_key(me.taxi),
           means_key(hub, side, race, means) if hasattr(routes_, "opened") else None, means.get("level"), me.realm)
    got = _prices_kept.get(key, UNKEPT)
    if got is UNKEPT:
        got = flight_model(hub, me)
        keep(_prices_kept, key, got, PRICES_KEPT)
    return got


_prices_kept = {}


def exposure(hub, me=None):
    me = me or Playing(hub)
    level, side = me.level or 1, me.side or ""
    pvp = legcost.realm_pvp(characters.realm_type(me.realm))
    kinds, levels = getattr(hub, "zone_pvp", None) or {}, getattr(hub, "zone_levels", None) or {}
    look = director_rules.RUN["typical"].value
    zones = {}

    def zone_at(inst, north, west):
        key = (inst, round(north / look * 4), round(west / look * 4))
        if key not in zones:
            zones[key] = mapzones.zone_holding(inst, north, west)
        return zones[key]

    def exposed(a, b):
        d = math.hypot(a[1] - b[1], a[2] - b[2])
        n = max(1, int(d // look))
        got = [zone_exposed(zone_at(a[0], a[1] + (b[1] - a[1]) * (k + 0.5) / n, a[2] + (b[2] - a[2]) * (k + 0.5) / n),
                            kinds, levels, level, side, pvp) for k in range(n)]
        return legcost.exposed_share(sum(p for p, _ in got) / n, sum(m for _, m in got) / n)
    return exposed


HOUSE_YARDS = 150


def auction_house(hub, side):
    places = [p for p in errands_of(hub).auctioneers(side) if p[3]]

    def auction(q):
        end = next((e for e in q.get("end") or () if e.get("map") is not None), None)
        at = end and world_pos(end["map"], end["x"] / 100, end["y"] / 100)
        if not places:
            return []
        near = places[0] if not at else min(places, key=lambda p: (p[1][0] != at[0],
                                                                    math.hypot(p[1][1] - at[1], p[1][2] - at[2])))
        return [p[3] for p in places if p[1][0] == near[1][0]
                and math.hypot(p[1][1] - near[1][1], p[1][2] - near[1][2]) <= HOUSE_YARDS]
    return auction


def ground_price(hub, me=None):
    me = me or Playing(hub)
    world, legs = getattr(hub, "world", None), leg_model(hub, me)
    if world is None or not hasattr(world, "ground") or not hasattr(legs, "walks"):
        return None
    import gamedata
    side, speed = me.side or "", me.speed or questplan.RUN
    stealth = min((t["level"] for t in gamedata.class_traits(me.class_id).get("stealth") or ()), default=None) \
        if me.class_id else None
    slow = director_rules.GROUND["stealth_slow"].value
    kept = {}

    def ground(a, b, level, own=()):
        if not a or not b:
            return 0.0
        lv, own = int(level), frozenset(own or ())
        key = (a, b, lv, own)
        got = kept.get(key)
        if got is None:
            sneak = None if stealth is None or lv < stealth else next(s for at, s in reversed(slow) if lv >= at)
            got = 0.0
            for p, q in legs.walks(a, b) or ():
                if p[0] == q[0]:
                    walked = math.hypot(p[1] - q[1], p[2] - q[2]) * questplan.WALK_MARGIN / speed
                    got += world.ground(p[0], lv, side, sneak)(p[1:3], q[1:3], walked, own)
            kept[key] = got
        return got
    return ground


def zone_exposed(mid, kinds, levels, level, side, pvp):
    if mid is None:
        return 0.0, 0.0
    kind = kinds.get(str(mid))
    players = 1.0 if pvp and (kind == "contested" or kind in ("Alliance", "Horde") and kind != side) else 0.0
    lv = levels.get(str(mid))
    mobs = 0.0
    if lv and len(lv) >= 2 and lv[1] >= lv[0]:
        mobs = min(1.0, max(0.0, (lv[1] - level + 1) / (lv[1] - lv[0] + 1)))
    return players, mobs


def quest_epic(hub, key, anchor, parked=(), offered=(), at_level=None, quests=None, kept=None, quest_levels=(),
               indoors=None, openers=False, nested=False, dungeons_out=(), quest_colours=(), choose=False, others=(), guided=True):
    b = questplan.book()
    kind, _, rest = key.partition(":")
    d = None if ":" in key else hub.dungeons.by_key.get(key)
    chain, made = None, None
    if d:
        wanted, name, follow, band = [], None, False, None
    elif kind == "zone":
        z = b.zones.get(int(rest)) if rest.isdigit() else None
        if not z:
            return None
        wanted, name, follow, band = zone_quests(z, quest_levels), f"{z['name']} quest epic", False, hub.zone_levels.get(rest)
        if quest_levels and not wanted:
            return None
    elif kind == "log":
        wanted = [int(x) for x in rest.split(".") if x.isdigit()]
        if not wanted:
            return None
        name, follow, band = "Quest log epic", False, None
    elif kind == "class":
        chain = classtrip.by_id(int(rest)) if rest.isdigit() else None
        if not chain:
            return None
        if quests is None:
            got = class_pick(hub, chain, anchor)
            opening, quests = got if got else (None, [])
        else:
            opening = classtrip.opening_of(chain, quests)
        wanted, name, follow, band = list(quests), f"{classtrip.title(chain, opening)} class quest epic", False, None
        if not wanted:
            return None
    elif key == camping.KEY:
        wanted, name, follow, band = [], camping.NAME, False, None
    elif kind == ITEM_EPIC:
        qid, label = item_quest(hub, rest), epic_label(hub, key)
        if qid is None or not label:
            return None
        wanted, name, follow, band = [qid], f"{label} quest epic", False, None
    elif kind == CRAFT_EPIC:
        made, label = craft_tree(hub, key, anchor, running=kept is not None), epic_label(hub, key)
        if not made or not label or made["rows"][made["goals"][-1]]["pick"] != "craft":
            return None
        wanted = quested_for(made)
        name, follow, band = crafting.epic_name(label), False, None
    elif prof_line(key) is not None:
        name = epic_label(hub, key)
        if not name:
            return None
        made = craft_tree(hub, key, anchor, running=kept is not None)
        wanted, follow, band = quested_for(made) if made else [], False, None
    elif kind == speedplan.KIND:
        to, _ = speedplan.parse(key)
        if not to or to <= (Playing(hub).level or 1):
            return None
        wanted, name, follow, band = [], say("both.speed.name", {"to": to}), False, None
    else:
        return None
    planreport.report("log", planreport.log_finds(log_entries(hub)))
    me = Playing(hub)
    level, xp, rested, trivial, class_id = me.level, me.xp, me.rested, me.trivial, me.class_id
    done, log = me.done, me.log
    if kind == speedplan.KIND and log and planreport.reporting_now() and speedplan.share_of(key) is None:
        held = {int(i): b.quests[int(i)] for i in log if int(i) in b.quests}
        planreport.report(picked=held, preview=speed_preview(held, log))
    skills, spells = me.skills, me.spells
    objectives = me.objectives
    bags = me.bags
    portals = {}
    for p in hub.routes.portals(near=True):
        portals.setdefault(p["dungeon"], p)

    def dungeon_of(q):
        d = hub.dungeons.run_of(q)
        if not d:
            return None
        portal = portals.get(d["name"])
        return d["key"], d["name"], ((portal["inst"], *portal["walk"]) if portal else None)

    cap = me.cap

    def measured(level, mob):
        return kill_xp(level, mob, cap) * hub.world.xp.share(level, mob)

    def to_world(map_id, x, y):
        return world_pos(map_id, x / 100, y / 100)
    side = me.side or ""
    race = me.race
    area = None
    if kind == "camp":
        area = camping.area(b.for_side(side, class_id), side, race, class_id, done, log,
                            anchor or here_now(hub), to_world)
        wanted = area["quests"] if area else []
    parts = {}
    if d:
        portal = portals.get(d["name"])
        parts = questplan.dungeon_parts(d, b, (portal["inst"], *portal["walk"]) if portal else None, to_world, dungeon_of)
        wanted, name, band, dungeon_of = (parts.pop(k) for k in ("wanted", "name", "band", "dungeon_of"))
    level_now, xp_now = level or 1, xp or 0
    if at_level and at_level > level_now:
        level_now, xp_now = at_level, 0
    speed = None
    if kind == speedplan.KIND:
        wanted, speed = speed_measure(hub, key, b, level_now, side, race, class_id, done, log, cap, kept)

    priced = []
    for o in others:
        if not o.covers(me) and not any(o.covers(p) for p in priced):
            priced.append(o)

    def planner(wanted, whole=True, m=None):
        who = m or me
        lv, xp_ = (level_now, xp_now) if m is None else (m.level or 1, m.xp or 0)
        bags_ = bags if m is None else m.bags
        party = [o.level or 1 for o in (others if m is None else ())]
        rest = {} if not whole else dict(
            faces=hub.dungeons, kill_xp=measured, mob_level=mob_levels(hub), mob_rank=mob_ranks(hub),
            guards_near=guards_near(hub),
            travel=leg_model(hub, who) if m is None or m in priced else None,
            ways=plan_ways(hub, start=anchor, indoors=indoors), seconds=run_seconds(hub, who),
            homes=home_ways(hub, who), step_busy=lambda step: step_busy(hub, step, lv, party),
            spawns_of=spawn_finder(hub, side), danger_of=camp_danger(hub, side),
            zone_side=zone_sides(hub), rested=(rested if m is None else m.rested) or 0,
            inside={d.get("instance") for d in hub.dungeons.list},
            towns=hearth.towns(hub.routes.data.get("inns", ())),
            heights_of=lambda inst, spots, mobs: camp_heights(hub, inst, spots, mobs),
            log_most=who.log_most, kept=kept or (),
            holdings=plan_holdings(hub, key, who))
        group = {} if not others else {"member": who.name,
                                       "members": [planner(wanted, whole, o) for o in others] if m is None else ()}
        return questplan.QuestPlan(key, name, wanted, b, to_world, lv, xp_,
                                   side, race if m is None else m.race, class_id if m is None else m.class_id,
                                   skills if m is None else m.skills or {}, done if m is None else m.done or set(),
                                   log if m is None else m.log or {}, anchor, parked if m is None else (),
                                   follow=follow, bags=bags_, dungeon_of=dungeon_of, band=band,
                                   walled=walled_spots(hub, (who.side if m is not None else None) or side),
                                   objectives=objectives if m is None else m.objectives,
                                   levels=who.quest_levels,
                                   pois=hub.questpois.world(lambda m, x, y: world_pos(m, x / 100, y / 100)),
                                   counts=hub.questpois.counts(),
                                   cap=cap if m is None else m.cap or cap,
                                   offered=offered if m is None else given_offers(hub, m.done or set(), m),
                                   with_gets=questitems.adder(glow_index(hub), bags_, side, hub.world.mobs,
                                                              auction=auction_house(hub, side) if speed else None),
                                   start_from=questitems.Items(glow_index(hub), side, hub.world.mobs, b.quests).start_way,
                                   found_in=found_inside(hub), spells=spells if m is None else m.spells,
                                   closed=closed_places(hub, side),
                                   dungeons_out=dungeons_out,
                                   colours=quest_colours or None,
                                   trivial=(trivial if level_now == level else None) if m is None else m.trivial,
                                   speed=speed if m is None else None, **group, **rest, **parts)
    if nested:
        return planner(wanted, whole=False).runs_asked()
    if choose:
        if speed:
            speed.guided = guided
        return planner(wanted).speed_choice() if speed else None

    def planned(wanted):
        qp = planner(wanted)
        return qp, qp.build()
    plan = opener_plan(me, wanted, *planned(wanted), planned, side, race, b) if openers else planned(wanted)[1]

    def finished(plan):
        if plan and kind == ITEM_EPIC:
            for step in plan["steps"]:
                if step.get("kind") == "turnin" and step.get("quest") == wanted[0]:
                    step["want"] = int(rest)
        if plan and made:
            wants = {r["ways"]["quest"]["id"]: r["item"] for r in made["rows"] if r["short"] and r["pick"] == "quest"}
            for step in plan["steps"]:
                if step.get("kind") == "turnin" and step.get("quest") in wants:
                    step["want"] = wants[step["quest"]]
            plan["craft"], plan["materials"] = made, material_rows(made)
            if "route" in made:
                plan["route"] = made["route"]
        if plan and kind == "class":
            for step in plan["steps"]:
                if step.get("quest") is not None:
                    step["cq"] = chain["id"]
        if plan and kind == "log":
            plan["next"] = questplan.next_in_chains(b, wanted, done, log, {st_["quest"] for st_ in plan["steps"] if st_.get("quest")},
                                                    side, race, class_id, skills, cap, spells) or None
        if plan and kind == "camp":
            plan["camp"] = area and {"zone": area["zone"], "camper": area["camper"], "at": list(area["at"]),
                                  "enders": area["enders"]}
        if plan and kind == "zone" and quest_levels:
            plan["questLevels"] = [list(r) for r in quest_levels]
        if plan and kind == "zone" and quest_colours:
            plan["questColours"] = list(quest_colours)
        if plan and dungeons_out:
            plan["dungeonsOut"] = list(dungeons_out)
        return plan
    plan = finished(plan)
    if plan and plan.get("opener"):
        plan["opener"]["without"] = finished(plan["opener"]["without"])
    return plan


def opener_plan(me, wanted, qp, plan, planned, side, race, book):
    rule = getattr(qp, "holdings", None)
    if not rule or not plan or not plan.get("steps") or qp.chosen():
        return plan
    _, means = me.means()
    index = {}

    def givers(item):
        if not index:
            for q in book.quests.values():
                for i in (q.get("rewards") or {}).get("items") or ():
                    index.setdefault(i, []).append(q["id"])
        return index.get(item, ())
    taken = {i for s in plan["steps"] for i in plansteps.step_ids(s)}
    ways = [w for w in rule.openers(side, race, means, givers) if not w[1] & taken]
    if not ways:
        return plan
    steps = plan["steps"]
    spots, held = [plansteps.spot(s) for s in steps], rule.along(steps)
    legs = [(held[k], a, b) for k, (a, b) in enumerate(zip([qp.anchor] + spots, spots)) if a and b and a[0] == b[0]]
    best, base = (qp.felt, plan, None, None, None), plan
    tried = set()
    for way, quests, gain in ways:
        if quests in tried:
            continue
        tried.add(quests)
        more = lambda h: holdings.Held(h.flights | gain.flights, h.quests | gain.quests, h.items | gain.items)
        if not any(qp.gap(a, b, more(h)) < qp.gap(a, b, h) - plansteps.TIE for h, a, b in legs):
            continue
        trial, got = planned(list(wanted) + sorted(quests - set(wanted)))
        if got and quests <= {i for s in got["steps"] for i in plansteps.step_ids(s)} and trial.felt < best[0] - plansteps.TIE:
            best = (trial.felt, got, way, quests, gain)
    felt, plan, way, quests, gain = best
    if way is not None:
        added = {i for s in plan["steps"] for i in plansteps.step_ids(s)} - taken
        first = next((s for s in plan["steps"] if set(plansteps.step_ids(s)) & added), None)
        if first is not None:
            stepwords.give(first, "shortcut", place=way.get("to") or way.get("into") or way.get("dungeon") or way.get("name"))
        plan["opener"] = {"quests": sorted(quests), "items": sorted(gain.items), "without": base}
    return plan


def opener_taken(hub, steps, opener, at):
    find = shared_route_finder(hub, "any")
    held = find.holdings.along(steps)
    quests, items = set(opener["quests"]), set(opener["items"])
    prev = (at[0], *at[1:3]) if at else None
    for n, st in enumerate(steps):
        code = plansteps.EPIC_CODE.get(st.get("kind"))
        if not code or (not plansteps.step_ids(st) and code != "S") or not st.get("at"):
            continue
        spot = (st["inst"], *st["at"][:3])
        escort = code == "O" and st.get("escort") and prev and prev[0] == spot[0]
        h = held[n]
        if prev and not escort and (h.quests & quests or h.items & items) and far_leg(prev, spot):
            got = find.expected(prev, spot, held=h)
            needs = got[1] if got else {}
            if set(needs.get("q") or ()) & quests or set(needs.get("i") or ()) & items:
                return True
        prev = spot
    return False


def camp_opens():
    return camping.opens(questplan.book())


def quest_zones(hub):
    b = questplan.book()
    me = Playing(hub)
    level, side, cls, race = me.level or 1, me.side or "", me.class_id, me.race
    done, log = me.done, me.log
    cap, spells = me.cap, me.spells
    out = []
    for mid, z in sorted(b.zones.items()):
        band = hub.zone_levels.get(str(mid))
        mine = [i for i in z["quests"] if not questplan.open_to(b.quests[i], side, race, cls, in_log=i in log, cap=cap,
                                                                spells=None if i in done else spells)
                and (i in log or questplan.in_band(b.quests[i], band, level))]
        if mine:
            left = [b.quests[i] for i in mine if i not in done]
            xp = {}
            for q in left:
                if "xp" in q and q.get("level"):
                    xp[q["level"]] = xp.get(q["level"], 0) + questplan.quest_xp(q, level, cap)
            out.append({"id": mid, "name": z["name"], "quests": len(mine), "done": len(mine) - len(left),
                        "missing": sum(1 for q in left if if_offered(q)),
                        "xp": sorted([lv, n] for lv, n in xp.items() if n),
                        "xpGaps": sum(1 for q in left if "xp" not in q or not q.get("level"))})
    return out


def log_xp(entries, level, cap):
    if not level:
        return {}
    book = questplan.book()
    out = {}
    for e in entries or ():
        q = book.quests.get(e.get("id")) or {}
        if "xp" in q:
            out[e["id"]] = questplan.quest_xp(q, level, cap)
    return out


def quests_done(hub):
    done = hub.characters.game_said()[0]
    if done is None:
        return None
    b = questplan.book()
    return [{"id": i, "name": q.get("name"), "level": q.get("level"), "map": q.get("map")}
            for i, q in ((i, b.quests.get(i) or {}) for i in sorted(done))]


def quest_marks(hub, map_id):
    import native
    if game_unknown(hub):
        return []
    me = Playing(hub)
    side = me.side or ""
    done, log = me.done, me.log
    b = questplan.book().for_side(side, me.class_id)
    geo = hub.world.geo

    def project(src, x, y):
        at = geo.project_from(src, [(x, y)], map_id, MAP_MARGIN)
        return at[0] if at else None

    def selected(ids):
        kinds = questmarks.quest_kinds(b, {"side": side, "race": me.race, "classId": me.class_id},
                                       done, log, me.level or 1, me.cap, me.spells, ids)
        return questmarks.marks(b, kinds, project)

    ids = questmarks.visible_quests(b, geo, map_id, MAP_MARGIN)
    result = selected(ids)
    if ids is not None and native.MODE == "check" and result != selected(None):
        raise AssertionError(f"Quest marks differ for map {map_id}")
    return result


QMOBS_MOST = 12


def given_inside(d, quest_ids):
    inside = {q["id"] for q in d.get("quests", []) if q.get("start") and all(g.get("inside") for g in q["start"])}
    return [i for i in quest_ids if i in inside]


def carried_in(hub, quest_ids):
    me = Playing(hub)
    side = me.side or ""
    book_ = questplan.book().for_side(side, me.class_id)
    world = questitems.Items(glow_index(hub), side, hub.world.mobs, book_.quests)
    towns = hearth.towns(hub.routes.data.get("inns", ()))

    def place(spot):
        at = world_pos(spot[0], spot[1] / 100, spot[2] / 100) if spot else None
        return at and stepwords.place({"inst": at[0], "at": list(at[1:]), "map": spot[0]}, towns)
    out = []
    for qid in quest_ids:
        q = book_.quests.get(qid)
        picked = q and any(g.get("map") is not None for g in q.get("start") or ())
        for c in questitems.carried(world, q, picked) if q else ():
            t, giver = c["got"], next((g for g in q.get("start") or () if g.get("map") is not None), None)
            where, who = (place((t.get("spots") or [None])[0]), t.get("who")) if t else \
                (place([giver["map"], giver["x"], giver["y"]]), giver.get("name")) if giver and c["why"] == "from the giver" \
                else (None, None)
            out.append({"q": qid, "n": c["name"], **({"i": c["item"]} if c["item"] else {}), **({"w": where} if where else {}),
                        **({"b": who} if who else {})})
    return out


def quest_mobs(hub, d, quest_ids):
    out = []
    for q in d.get("quests", []):
        if q["id"] not in quest_ids:
            continue
        for t in q.get("targets", []):
            kind = plansteps.objective_icon({"objective": t.get("kind"), "mobs": t.get("mobs"), "objects": t.get("objects")})
            if kind not in plansteps.MOB_GIVES:
                continue
            names = []
            for m in t.get("mobs") or []:
                rec = hub.world.mobs.get(str(m))
                if rec and rec[0] not in names:
                    names.append(rec[0])
            if names:
                got = {"g": int(t["get"]), "n": t.get("count", 1)} if t.get("get") else {}
                out.append({"q": q["id"], "t": t["name"], "ic": kind, **got, "m": names[:QMOBS_MOST]})
    return out


BOSS_TARGET_MOBS = 3


BOSS_TITLES = {"Lord", "Lady", "Archmage", "Captain", "Baron", "Baroness", "Commander", "Mr.", "Twilight", "Wolf", "Master",
               "High", "Grand", "Inquisitor", "Houndmaster", "Arcanist", "Bloodmage", "Overlord", "General", "Prince",
               "Princess", "King", "Queen", "Magister", "Chief", "Warlord", "Emperor", "Doctor", "Priestess", "Hydromancer",
               "Ambassador", "Instructor", "Lorekeeper", "Scarlet", "Chieftain", "Elder"}


def named_in(text, name):
    words = name.split()
    k = 0
    while k < len(words) - 1 and words[k] in BOSS_TITLES:
        k += 1
    return any(len(n) >= 4 and re.search(rf"\b{re.escape(n)}\b", text or "") for n in {name, " ".join(words[k:])})


def boss_track(d, quest_ids, faces=None):
    inside = [q for q in d.get("quests", []) if q["id"] in quest_ids]
    out = []
    for b in d.get("bosses", []):
        serves = list(dict.fromkeys(
            q["name"] for q in inside
            if b.get("npc") in {m for t in q.get("targets", []) if len(t.get("mobs") or []) <= BOSS_TARGET_MOBS for m in (t.get("mobs") or [])}
            or named_in(q.get("objective"), b["name"])))
        if serves or not b.get("rare"):
            face = b.get("display") or (faces.face(npc=b["npc"]) if faces and b.get("npc") else None)
            out.append({"n": b["name"], **({"q": serves} if serves else {}), **({"f": face} if face else {})})
    return out


def here_now(hub):
    s = hub.state or {}
    pos = s.get("pos")
    return world_pos(s["map"], pos["x"], pos["y"]) if pos and s.get("map") else None


UNDER_ROCK = frozenset({1455, 1458})


def ground_side(state):
    s = state or {}
    if s.get("map") in UNDER_ROCK:
        return "under"
    flag = (s.get("minimap") or {}).get("indoors")
    return None if flag is None else "in" if flag else "deck" if s.get("deck") is not None else "over"


def over_ground(side):
    return "over" if side == "deck" else side


def stand_height(state):
    return (state or {}).get("deck") if ground_side(state) == "deck" else None


def indoors_of(state):
    side = over_ground(ground_side(state))
    return None if side is None else side != "over"


def prof_epic(key):
    return prof_line(key) is not None or craft_item(key) is not None


def side_of(key, epic):
    line = prof_line(key)
    made = epic.get("craft") or {}
    if line is None and made.get("rows") and made.get("goals"):
        line = (made["rows"][made["goals"][-1]].get("recipe") or {}).get("line")
    if line is None:
        return None
    cd = prof_data().cd
    rec = cd.profs.get(str(line)) or next((p for p in cd.profs.values() if int(line) in (p.get("lines") or ())), {})
    return {"line": int(line), "prof": rec.get("n") or cd.names.get(int(line)), "ic": rec.get("icon")}


class NoRoom(Exception):
    pass


def side_lines(hub):
    sh, me = getattr(hub, "shared", None), playing_char(hub)
    return {s.get("line") for s in (sh.profs if sh else ()) if not s.get("closed") and same_char(s.get("char"), me)}


def joint_epic(hub, got, anchor=None, indoors=None):
    waiting = game_waits(hub, got["key"])
    if waiting:
        return {"waiting": waiting}
    return dress_epic(hub, got["key"], groupplan.epic_of(got), anchor or here_now(hub), shared=True,
                      **indoors_kw(indoors))


def take_joint(hub, got, mode="any"):
    got = groupplan.read(got)
    if Playing(hub).name not in {m["key"] for m in got["members"]}:
        raise ValueError("a joint plan's body for none of this Index's characters")
    epic = (hub.shared.data or {}).get("epic") or {}
    if (epic.get("group") or {}).get("id") == got["id"] and same_char(epic.get("char"), playing_char(hub)):
        kept = hub.shared.keep_joint(got)
        if kept and getattr(hub, "watch", None):
            hub.watch.poke()
        return kept
    return bool(start_fresh(hub, got["key"], None, mode, joint=got))


def start_fresh(hub, key, anchor, mode, parked=(), asked=None, side=False, quest_levels=(), indoors=None, dungeons_out=(),
                quest_colours=(), built=None, joint=None):
    if side and not prof_epic(key):
        return None
    sync = getattr(hub, "groupsync", None)
    if sync is not None and not side and not joint and sync.replan(key, playing_char(hub)):
        return True
    indoors = indoors if anchor else None
    owner = playing_char(hub)
    epic = joint_epic(hub, joint, anchor, indoors) if joint else \
        build_epic(hub, key, anchor, parked=parked, quest_levels=quest_levels, dungeons_out=dungeons_out,
                   quest_colours=quest_colours, built=built, **indoors_kw(indoors))
    if owner != playing_char(hub) or getattr(getattr(hub, "characters", None), "held", False) is True:
        return False
    if epic is None or epic.get("waiting"):
        return epic and False
    if speedplan.parse(key)[0] and epic.get("key"):
        key = epic["key"]
    cut = epic.pop("stretch", None) or {}
    reaches, ahead, ends = cut.get("reaches"), cut.get("ahead"), cut.get("ends")
    place = side_of(key, epic) if side else None
    if side and place is None:
        return None
    if place:
        room, running = hub.shared.side_room(playing_char(hub), key)
        if not room:
            raise NoRoom(*running)
    meta = {"name": epic_label(hub, key), "char": owner,
            "side": place,
            "questLevels": epic.get("questLevels"),
            "questColours": epic.get("questColours"),
            "dungeonsOut": epic.get("dungeonsOut"),
            "anchor": list(anchor) if anchor else None, "anchorIndoors": indoors, "mode": mode,
            "fresh": True, "start": True,
            "parked": sorted(parked) or None,
            "maybe": epic.get("maybe"),
            "next": epic.get("next"),
            "reach": epic.get("reach"),
            "asked": asked,
            "materials": epic.get("materials"), "route": epic.get("route"),
            "craft": {**({"total": epic["craft"]["total"]} if epic["craft"].get("total") else {}),
                      "picks": craft_picks(epic["craft"])} if epic.get("craft") else None,
            "aside": aside_of(hub, key),
            "reaches": reaches, "ahead": ahead, "shares": cut.get("shares"), "stretchEnds": ends,
            "group": groupplan.record(joint) if joint else None,
            **plan_notes(epic)}
    if joint:
        hub.shared.keep_joint(joint)
    before = int(hub.shared.top or 0)
    started = hub.shared.start_epic(key, epic["steps"], shared_way_finder(hub, mode), meta, shared_route_finder(hub, mode))
    if started and sync is not None and not place and not joint and groupplan.asks(key):
        sync.offer(key, meta["name"], meta["char"])
    if started and reaches:
        hub.shared.stretch_said(key, meta["char"], reaches["to"], reaches["end"], ahead["shares"][ahead["part"] - 1]["to"])
        start_thread("plan stretches", go_on, (hub, key, mode, hub.shared.asks, before))
    return started


STRETCH_WAIT = 1.0


def speed_rank(epic):
    steps = epic.get("steps") or []
    grinds = epic.get("grinds") or []
    seconds = sum(max(0, (g.get("sec") or 0) - (g.get("walk") or 0)) for g in grinds)
    closing = next((g for g in grinds if g.get("end")), None)
    return (not steps and not grinds, max(0, seconds - director_rules.PLAN["grind_most"].value),
            speedplan.to_target(steps, closing))


def grind_alternatives(cut, state, epic):
    first = cut["shares"][0]
    choice = cut.get("choice") or ()
    if len(choice) < 7 or not choice[6]:
        return
    used = set(first["q"])
    held = set(state.get("log") or ())
    zones = {s.get("map") for s in epic.get("steps") or () if s.get("map")}
    zones.update(a[0] for a in first.get("areas") or ())
    excluded = set(state.get("parked") or ()) | used
    rows = {q: it for q, it in choice[6].items() if q not in excluded
            and it.level <= state["level"] and it.xp > 0}

    def cost(q):
        item = rows[q]
        return (len(set(item.areas) - zones), q not in held, item.sec / item.xp, q)

    added = set()
    for q in sorted(rows, key=cost):
        if q in added:
            continue
        chain = set()
        parent = q
        while parent and parent not in used and parent not in added:
            if parent not in rows or parent in chain:
                break
            chain.add(parent)
            parent = None if parent in held else rows[parent].parent
        else:
            added.update(chain)
            yield dict(first, q=sorted(used | added), near=sorted(set(first.get("near") or ()) - added),
                       spare=sorted(set(first.get("spare") or ()) - added))


def first_stretch(hub, key, anchor, parked=(), quest_levels=None, indoors=None, dungeons_out=None, quest_colours=None):
    if speedplan.share_of(key) is not None:
        return None
    state = {**stretches.state_now(hub, anchor or here_now(hub)), "parked": sorted(parked or ())}
    cut = stretch_shares(hub, key, state, parked) if stretches.stretch_key(key, state["level"]) else None
    if not cut:
        return None
    def ordered(target, share):
        return build_epic(hub, stretches.share_key(target, share, state["level"]), anchor, parked=parked,
                          quest_levels=quest_levels, dungeons_out=dungeons_out, quest_colours=quest_colours,
                          **indoors_kw(indoors))

    epic = ordered(key, cut["shares"][0])
    if epic is None or epic.get("waiting"):
        return epic
    if (cut.get("ways") or {}).get("compare"):
        baseline = stretch_shares(hub, key, state, parked, guided=False)
        if baseline and baseline["shares"][0]["to"] == cut["shares"][0]["to"]:
            other = ordered(key, baseline["shares"][0])
            if other and not other.get("waiting") and speed_rank(other) < speed_rank(epic):
                cut, epic = baseline, other
    first, rest = cut["shares"][0], cut["shares"][1:]
    end_level = stretches.end_of(key)
    if first["to"] == state["level"] + 1 and end_level > first["to"] and (not epic.get("steps") or speed_rank(epic)[1]):
        target = stretches.stretch_key(key, state["level"])
        short = stretch_shares(hub, target, state, parked)
        if short and short["shares"][0]["q"]:
            trial = ordered(target, short["shares"][0])
            if trial and not trial.get("waiting") and trial.get("steps") and speed_rank(trial) < speed_rank(epic):
                epic = trial
                used = {s["quest"] for s in trial["steps"] if s.get("quest") and s.get("kind") == "turnin"}
                later = [dict(s, q=sorted(set(s["q"]) - used), near=sorted(set(s.get("near", ())) - used),
                              spare=sorted(set(s.get("spare", ())) - used)) for s in rest]
                if not later:
                    later = [{"to": end_level, "q": [], "replan": True}]
                later[0]["q"] = sorted((set(later[0]["q"]) | set(first["q"])) - used)
                cut = {**short, "shares": [dict(short["shares"][0], q=sorted(used)), *later],
                       "later": cut["later"]}
    if cut["shares"][0]["to"] == state["level"] + 1 and speed_rank(epic)[1]:
        for attempt, proposal in enumerate(grind_alternatives(cut, state, epic)):
            if attempt >= speedplan.ZONE_ROUNDS:
                break
            trial = ordered(key, proposal)
            if trial and trial.get("steps") and not trial.get("waiting") and speed_rank(trial) < speed_rank(epic):
                epic = trial
                cut = dict(cut, shares=[proposal, *cut["shares"][1:]])
                if not speed_rank(epic)[1]:
                    break
    own = {s.get("quest") for s in epic.get("steps") or ()} | {x.get("id") for x in epic.get("later") or ()}
    epic, ahead, reaches, end = as_stretch(hub, key, {**epic, "later": [x for x in cut["later"] if x["id"] not in own] +
                                                      list(epic.get("later") or ())}, state, cut["shares"], 1)
    start = speed_start(cut["choice"][5], state["anchor"])
    if start and epic.get("speed"):
        epic["speed"] = {**epic["speed"], "start": start}
    if cut.get("ways") and epic.get("speed"):
        ways = dict(cut["ways"])
        ways.pop("compare", None)
        if epic.get("levelTo") == state["level"] + 1 and any(s.get("quest") for s in epic["steps"]):
            ways = dict(ways, kept="quests", quests=round(speed_rank(epic)[2]),
                        ids=sorted({s["quest"] for s in epic["steps"] if s.get("quest")}))
        epic["speed"] = {**epic["speed"], "ways": ways}
    return {**epic, "stretch": {"reaches": reaches, "ahead": ahead, "shares": (ahead or {}).get("shares") or cut["shares"],
                                "ends": {"1": end}}}


def speed_start(walked, anchor):
    if not (walked and walked.visits and anchor):
        return None
    first = walked.visits[0]
    if str(first.zone) == str(mapzones.zone_holding(*anchor)):
        return None
    return {"map": first.zone, "sec": round(first.leg)}


def stretch_shares(hub, key, state, parked=(), guided=True):
    got = quest_epic(hub, key, state["anchor"], parked, given_offers(hub, Playing(hub).done), choose=True, guided=guided)
    if not got:
        return None
    chosen, centres, skipped, near, bars, walked, left, *more = got
    ways = more[0] if more else None
    book = questplan.book()
    spare = [q for q in state["log"] if q in book.quests and questplan.kept_in_log(book.quests[q]) is None]
    cut = stretches.shares(walked, chosen, centres, state, questplan.xp_table(), Playing(hub).cap, stretches.end_of(key),
                           near, spare)
    bands = hub.zone_levels or {}
    for s in cut:
        s["areas"] = [[z, at, *(bands.get(str(z)) or (None, None))[:2]] for z, at in s.get("areas") or ()]
        s["bars"] = bars
    return {"shares": cut,
            "later": [{"id": q, "name": (book.quests.get(q) or {}).get("name") or f"quest {q}", "why": why}
                      for q, why in sorted(skipped.items())], "choice": got,
            "left": {q: [round(it.xp), round(it.sec), it.level, list(it.areas)] for q, it in left.items()},
            "ways": ways}


def as_stretch(hub, key, epic, state, shares, part):
    end = stretches.end_of(key)
    steps = [{**s, "sl": part} for s in epic.get("steps") or ()]
    g = state.get("grind")
    if g and steps:
        steps[0] = {**steps[0], "grind": max(steps[0].get("grind") or 0, g["to"]),
                    "sec": (steps[0].get("sec") or 0) + g["sec"], **({"grindCamp": g["camp"]} if g.get("camp") else {})}
    epic = {**epic, "key": key, "steps": steps}
    if epic.get("speed"):
        epic["speed"] = {**epic["speed"], "to": end}
    after = stretches.state_after(state, epic, questplan.xp_table(), Playing(hub).cap, hearth_cooldown())
    more = part < len(shares) and (end is None or after["level"] < end)
    cut = (epic.get("speed") or {}).get("cut") or ()
    if more and cut:
        shares = list(shares)
        shares[part] = {**shares[part], "q": sorted(set(shares[part]["q"]) | set(cut))}
        epic["later"] = [x for x in epic.get("later") or () if x.get("id") not in cut] or None
    return (epic, {**after, "shares": shares, "part": part + 1, "grind": stretches.closing(epic),
                   "parked": sorted(state.get("parked") or ())} if more else None,
            {"to": after["level"], "end": end} if more else None, stretches.end_kept(after, shares))


def go_on(hub, key, mode, ask, before):
    sh = hub.shared
    while sh.working == key and sh.asks == ask:
        time.sleep(STRETCH_WAIT)
    epic = (sh.data or {}).get("epic") or {}
    if sh.asks != ask or epic.get("key") != key or int(epic.get("written") or 0) <= before:
        sh.stretch_said(key, epic.get("char") if epic.get("key") == key else playing_char(hub))
        return
    stretched(hub, epic, mode)


def stretched(hub, epic, mode):
    sh, key, char = hub.shared, epic["key"], epic.get("char")
    reaches, ahead = epic.get("reaches"), stretches.state_of(epic.get("ahead"))
    by = next(_rest_numbers)
    start = [epic.get("ahead")]
    if not resting(key, char, None, start[0], by):
        return
    try:
        with planreport.giving_way(lambda: sh.ends_in(key, char, start[0])):
            while reaches and ahead and same_char(char, playing_char(hub)):
                share = ahead["shares"][ahead["part"] - 1]
                if share.get("replan"):
                    fresh = stretch_shares(stretches.Ahead(hub, ahead), key, ahead, set(ahead.get("parked") or ()))
                    if not fresh or not fresh["shares"][0]["q"]:
                        return
                    ahead = {**ahead, "shares": ahead["shares"][:ahead["part"] - 1] + fresh["shares"]}
                    share = fresh["shares"][0]
                sh.stretch_said(key, char, reaches["to"], reaches["end"], share["to"], by=by)
                got = build_epic(stretches.Ahead(hub, ahead), stretches.share_key(key, share, ahead["level"]),
                                 ahead["anchor"], parked=set(ahead.get("parked") or ()))
                if got and got.get("waiting"):
                    if not sh.ends_in(key, char, start[0]):
                        return
                    time.sleep(STRETCH_WAIT)
                    continue
                if not got or not got.get("steps"):
                    return
                got, nxt, reaches, end = as_stretch(hub, key, got, ahead, ahead["shares"], ahead["part"])
                notes = plan_notes(got)
                if not sh.extend_epic(key, char, start[0], got["steps"], shared_way_finder(hub, mode),
                                      shared_route_finder(hub, mode), reaches, nxt, notes.get("later"),
                                      {str(ahead["part"]): end}, notes.get("speed")):
                    log_note(f"a long plan {key}: stretch {ahead['part']} planned, no plan ends where it began")
                    return
                log_note(f"a long plan {key}: stretch {ahead['part']} put after the plan, {len(got['steps'])} steps to "
                         f"level {(reaches or {}).get('to') or stretches.end_of(key)}")
                if not resting(key, char, start[0], nxt, by):
                    return
                start[0], ahead = nxt, nxt
    except planreport.Unwanted:
        log_note(f"a long plan {key}: the rest called off, no plan ends where it began")
        return
    finally:
        resting(key, char, start[0], None, by)
        sh.stretch_said(key, char, by=by)


_rest_numbers = itertools.count(1)

_rests = {}
_rests_lock = threading.Lock()


def resting(key, char, was, end, by):
    name = lambda state: json.dumps([key, char, json.loads(json.dumps(state, default=str))], sort_keys=True)
    with _rests_lock:
        if end is not None and _rests.get(name(end), by) != by:
            return False
        if was is not None and _rests.get(name(was)) == by:
            del _rests[name(was)]
        if end is not None:
            _rests[name(end)] = by
        return True


def stretch_end(hub, plan, here):
    return stretches.state_after(stretches.state_now(hub, here), plan, questplan.xp_table(),
                                 Playing(hub).cap, hearth_cooldown())


def resume_stretches(hub):
    sh = getattr(hub, "shared", None)
    if not sh:
        return
    main = (sh.data or {}).get("epic") or {}
    me = playing_char(hub)
    mine = [b for b in sorted(sh.saved.values(), key=lambda b: -(b.get("written") or 0))
            if b.get("reaches") and same_char(b.get("char"), me)
            and not (b.get("key") == main.get("key") and same_char(b.get("char"), main.get("char")))]
    for epic in [main] + [sh.saved_plan(b["id"]) or {} for b in mine]:
        if epic.get("reaches") and epic.get("ahead") and same_char(epic.get("char"), me):
            stretched(hub, epic, epic.get("mode") or "any")


def aside_of(hub, key):
    if not prof_epic(key):
        return None
    held = (((getattr(hub, "shared", None) and hub.shared.data) or {}).get("epic") or {}).get("key")
    if not held or prof_epic(held):
        return "keep"
    return {"parked": sorted(int(q) for q in ((hub.extra or {}).get("epic") or {}).get("parked") or ())}


def saved_plans(hub, profs):
    sh, me = getattr(hub, "shared", None), playing_char(hub)
    if not sh:
        return []
    said = dict(sh.stretching)
    rows = [{**b, "mine": same_char(b.get("char"), me), "running": sh.saved_running(b), "planning": said.get(b["id"])}
            for b in list(sh.saved.values()) if prof_epic(b["key"]) == bool(profs)]
    return sorted(rows, key=lambda b: -(b.get("written") or 0))


def open_saved(hub, key):
    sh, me = hub.shared, playing_char(hub)
    got = sh.open_saved(key, me, aside_of(hub, key))
    if got:
        epic = (sh.data or {}).get("epic") or {}
        if epic.get("key") == key and epic.get("ahead") and not sh.stretching.get(saved_id(me, key)):
            start_thread("plan stretches", stretched, (hub, epic, epic.get("mode") or "any"))
        return {"opened": True}
    room, running = sh.side_room(me, key)
    return {"opened": False, **({} if got is None or room else {"full": running})}


def replan_asked(hub, asked):
    sh = hub.shared
    if not sh:
        return None
    epic = (sh.data or {}).get("epic") or {}
    mode, here = epic.get("mode") or "any", here_now(hub)
    word = indoors_kw(indoors_of(hub.state))
    if asked.get("mode") == "class" and asked.get("quests"):
        chain = classtrip.by_id(int(asked["quests"][0]))
        return start_fresh(hub, f"{classtrip.KEY}{chain['id']}", here, mode, asked="game", **word) if chain else None
    if asked.get("mode") == "zone" and asked.get("quests"):
        key = "log:" + ".".join(str(q) for q in sorted(set(asked["quests"])))
        return start_fresh(hub, key, here, mode, asked="game", **word)
    if asked.get("mode") == "speed":
        offer = speed_offer(hub)
        return start_fresh(hub, offer["key"], here, mode, asked="game", **word) if offer else None
    to, back = speedplan.parse(epic.get("key"))
    if asked.get("mode") == "back" and to and asked.get("quests"):
        parked = {int(q) for q in ((hub.extra or {}).get("epic") or {}).get("parked") or ()}
        return start_fresh(hub, speedplan.key_of(to, (*back, *asked["quests"])), here, mode, parked, asked="game", **word)
    if asked.get("mode") in ("here", "fresh") and epic.get("key"):
        parked = {int(q) for q in ((hub.extra or {}).get("epic") or {}).get("parked") or ()} if asked["mode"] == "here" else set()
        return start_fresh(hub, epic["key"], here, mode, parked, asked="game", quest_levels=epic.get("questLevels") or (),
                           quest_colours=epic.get("questColours") or (), dungeons_out=epic.get("dungeonsOut") or (), **word)
    return None


def epic_stop_or_start(hub, report):
    sh = hub.shared
    if not sh:
        return
    epic = sh.written(report.get("version"))
    if (sh.data or {}).get("epic") and epic and (report.get("stopped") or report.get("running")):
        sh.game_guide(epic["key"], bool(report.get("running")), version=report.get("version"))


def side_stop_or_start(hub, sides):
    sh = hub.shared
    if not sh:
        return
    me = playing_char(hub)
    for side in sides:
        epic = sh.written(side["version"])
        if epic and same_char(epic.get("char"), me) and (side["running"] or side["closed"]):
            sh.game_guide(epic["key"], side["running"], char=me, version=side["version"])


def your_spec(hub, weights=None, chosen=True, pick=False):
    weights = weights if weights is not None else stat_weights()
    kept_pick, orders = hub.statorder.of(hub.characters.current) if chosen and getattr(hub, "statorder", None) \
        and getattr(hub, "characters", None) else (None, {})
    me = Playing(hub)
    nums, cls = (hub.status or {}).get("nums") or {}, me.class_id
    role = next((m.get("role") for m in ((hub.extra or {}).get("group") or {}).get("members") or () if m.get("me")), None)
    saved, chars = getattr(hub, "talentranks", None), getattr(hub, "characters", None)
    trees = (((getattr(hub, "class_spells", None) or {}).get("classes") or {}).get(str(cls)) or {}).get("trees") or ()
    ranks = talentplan.held_ranks(saved.ranks(chars.current) if saved and chars else None,
                                  [nums.get(f"tree{t}Points") for t in (1, 2, 3)], talentplan.node_trees(trees))
    solo = chosen and (me.level or 1) < 60 and getattr(chars, "leveling_build", lambda: False)()
    phase_spec = None
    if solo:
        paths = talentplan.builds().get("classes", {}).get(str(cls))
        points = [nums.get(f"tree{t}Points") or 0 for t in (1, 2, 3)]
        build = talentplan.your_build(paths, points, cls, chars.talent_build())
        phase_spec = talentplan.active_phase(build or {}, me.level, True)[0].get("spec")
    auto = upgrades.spec_info(weights, cls, nums, role, ranks, level=me.level, orders=orders,
                              pick=phase_spec, solo=solo)
    manual = kept_pick if pick is False else pick
    result = upgrades.spec_info(weights, cls, nums, role, ranks, level=me.level, orders=orders,
                                pick=manual, solo=solo) if manual else auto
    return {**result, "cls": cls, "auto": auto["name"], "manual": bool(manual), "picked": bool(manual or phase_spec)}


def attack_kind(hub):
    me = Playing(hub)
    nums = (hub.status or {}).get("nums") or {}
    key = (me.class_id, tuple(nums.get(f"tree{t}Points") for t in (1, 2, 3)), me.level)
    if key not in _attack_kinds:
        w = your_spec(hub, chosen=False).get("w") or {}
        spell = max(w.get("sp") or 0, w.get("int") or 0)
        weapon = max(w.get("ap") or 0, w.get("rap") or 0, w.get("str") or 0, w.get("agi") or 0)
        _attack_kinds[key] = "spell" if spell > weapon else "weapon"
    return _attack_kinds[key]


_attack_kinds = {}


def wearer(hub, tips=None, in_game=False):
    tips = tips or ITEM_TIPS
    me, weights = Playing(hub), stat_weights()
    nums, cls = (hub.status or {}).get("nums") or {}, me.class_id
    worn_now = (hub.extra or {}).get("equipped") or {}
    equipped = worn_now.get("items")
    keyed = worn_now.get("keys") or equipped
    facts = {i: tips.stats(i) for i in keyed or () if i}
    w = your_spec(hub, weights, pick=None if in_game else False)["w"]
    worn_ids = {k: (equipped[k - 1] if k <= len(equipped) else 0) or 0 for k in range(1, 19)} if equipped is not None else {}
    worn_keys = {k: (keyed[k - 1] if k <= len(keyed) else 0) or 0 for k in range(1, 19)} if equipped is not None else {}
    worn = {k: (facts.get(i) or upgrades.UNKNOWN) if i else None for k, i in worn_keys.items()} if equipped is not None else None
    gear = list(((hub.extra or {}).get("run") or {}).get("gear") or ())
    return {"cls": cls, "level": me.level or 1, "xp": me.xp, "xpMax": (hub.state or {}).get("xpMax"), "nums": nums, "w": w,
            "weights": weights, "worn": worn, "gear": gear}, worn_ids


def reward_finder(hub, tips=None):
    tips = tips or ITEM_TIPS

    def choices_of(qid):
        q = questplan.book().quests.get(qid) or next((x for d in hub.dungeons.list for x in d.get("quests", ()) if x.get("id") == qid), {})
        return list((q.get("rewards") or {}).get("choice") or ())

    def rewards(steps, apart=False):
        wanted = {q: choices_of(q) for q in {s.get("quest") for s in steps if s.get("kind") == "turnin"} - {None}}
        base, worn_ids = wearer(hub, tips, in_game=True)
        worn, gear = base["worn"], base["gear"]
        facts = {i: tips.stats(i) for i in {i for got in wanted.values() if len(got) > 1 for i in got}}
        out = []
        for s in steps:
            choice = wanted.get(s.get("quest")) if s.get("kind") == "turnin" else None
            if not choice or len(choice) < 2:
                out.append(None)
                continue
            me = {**base, "level": s.get("lv") or base["level"]}
            picked, wear = upgrades.reward_picks([(i, facts.get(i)) for i in choice], me, worn_ids, want=s.get("want"))
            out.append(picked)
            if wear and wear[2] and worn is not None and not apart:
                iid, it, slot = wear
                worn[slot], worn_ids[slot] = it, iid
                if it.get("inv") == 17:
                    worn[17], worn_ids[17] = None, 0
                if len(gear) >= slot:
                    gear[slot - 1] = it.get("il") or 0
        return out
    return rewards


ENDERS_MOST = 4


def passing_finder(hub):
    def passing(steps, start):
        book = questplan.book().quests
        log = log_objectives(hub)
        return passing_kills(steps, start, log, book)
    return passing


def passing_kills(steps, start, log, book):
    import shared
    from plansteps import near_way

    planned = {(qid, s.get("target")) for s in steps if s.get("k") == "O" for qid in s.get("ids", ())}
    by_map = {}
    for qid, rows in log.items():
        for target in book.get(qid, {}).get("targets") or ():
            name = target.get("name")
            if target.get("kind") != "kill" or not name or (qid, name) in planned:
                continue
            if not any(not done and name in text for text, done, _ in rows):
                continue
            for m, x, y in target.get("spots") or ():
                p = world_pos(m, x / 100, y / 100)
                if p:
                    by_map.setdefault(p[0], {}).setdefault((qid, name), []).append([round(p[1]), round(p[2])])
    reach = director_rules.ALONG["reach"].value
    for s, walks in zip(steps, shared.step_legs(steps, start)):
        s.pop("passing", None)
        if not walks or not shared.written_walk(s):
            continue
        for (qid, name), points in by_map.get(s["inst"], {}).items():
            hits = near_way(points, walks, reach)
            if hits:
                s.setdefault("passing", []).append({"q": qid, "target": name, "sp": [points[i] for i in sorted(hits)]})


def ends_finder(hub, book=None):
    def quest_of(qid):
        b = book if book is not None else questplan.book().quests
        return b.get(qid) or next((x for d in hub.dungeons.list for x in d.get("quests", ()) if x.get("id") == qid), {})

    def ends(steps):
        log = Playing(hub).log
        held = {q for s in steps if s.get("kind") == "turnin" for q in plansteps.step_ids(s)}
        out = []
        for qid in sorted(set(log) - held):
            n = 0
            for g in quest_of(qid).get("end") or ():
                at = g.get("map") is not None and world_pos(g["map"], g["x"] / 100, g["y"] / 100)
                if not at or n >= ENDERS_MOST:
                    continue
                spot = [round(float(at[1]), 1), round(float(at[2]), 1)] + ([round(float(g["z"]), 1)] if g.get("z") is not None else [])
                out.append({"q": qid, "i": at[0], "at": spot, **({"npc": g["name"]} if g.get("name") else {})})
                n += 1
        return out
    return ends


def reward_quests(hub):
    b = questplan.book()
    me = Playing(hub)
    done, log = me.done, me.log
    out = set(log)
    here, level = (hub.state or {}).get("map"), me.level or 1
    if not here:
        return sorted(out)
    side, cls = me.side or "", me.class_id
    race, spells = me.race, me.spells
    cap = me.cap
    for qid, q in b.quests.items():
        if (len((q.get("rewards") or {}).get("choice") or ()) < 2 or qid in done or qid in log
                or (q.get("req") or 1) > level or not any(g.get("map") == here for g in q.get("start") or ())):
            continue
        if any(p not in done for p in q.get("preAll") or ()) or (q.get("preAny") and not any(p in done for p in q["preAny"])) \
                or closed_by(q, done, log) is not None:
            continue
        if not questplan.open_to(q, side, race, cls, in_log=False, cap=cap, spells=spells):
            out.add(qid)
    return sorted(out)


def quest_picks(hub, ids, tips=None):
    ids = list(ids)
    got = reward_finder(hub, tips)([{"kind": "turnin", "quest": i} for i in ids], apart=True)
    return {i: rw for i, rw in zip(ids, got) if rw and rw.get("known")}


class QuestPicks:
    def __init__(self, hub, tips=None):
        self.hub, self.tips = hub, tips

    def wanted(self):
        me = playing_char(self.hub)
        if not me:
            return None
        who = Playing(self.hub)
        profs = tuple(sorted((p.get("name"), p.get("rank")) for p in (who.record.get("professions") or ())))
        return (json.dumps(me, sort_keys=True), who.level, who.class_id,
                tuple(reward_quests(self.hub)), worn_text(self.hub) is not None, profs)

    def table(self, wanted):
        return {"char": json.loads(wanted[0]), "quests": quest_picks(self.hub, wanted[3], self.tips),
                "recipes": recipe_marks(self.hub, self.tips)}


def recipe_marks(hub, tips=None):
    import recipeups
    me, _ = wearer(hub, tips, in_game=True)
    if me["worn"] is None:
        return {}
    profs = profepics.state_of(me_record(hub), None, None)["profs"]
    return recipeups.marks(prof_data(), me, profs, tips or ITEM_TIPS)


def worn_text(hub):
    worn = (hub.extra or {}).get("equipped") or {}
    if worn.get("items") is None:
        return None
    return json.dumps([worn.get("items"), worn.get("keys")])


def epic_context(hub):
    s, st = hub.state or {}, hub.status or {}
    me = Playing(hub)
    done, log = me.done, me.log
    flags, nums = s.get("flags") or {}, st.get("nums") or {}
    fill = getattr(hub, "navfill", None)
    facts = ticks.game_facts(hub)
    sync = getattr(hub, "groupsync", None)
    return {"me": playing_char(hub), "here": here_now(hub),
            "member": me.name,
            "known": sync.known() if sync else {},
            "indoors": indoors_of(s),
            "side": over_ground(ground_side(s)),
            "lead": {"version": nums.get("sharedVersion"), "step": nums.get("epicStep"), "way": nums.get("epicWay")},
            "inside": bool(flags.get("instance")),
            "flying": bool(flags.get("taxi")), "dead": bool(flags.get("dead") or flags.get("ghost")),
            "live": hub.extra.get("epic"), "loaded": nums.get("sharedVersion"), "done": done, "log": log,
            "sides": (hub.extra.get("sides") or {}).get("sides") or [],
            "clocks": [e["id"] for e in log_entries(hub) if e.get("id") is not None and e.get("ends")],
            "started": planrepair.started(me.objectives, log),
            "inputs": epic_inputs(hub, done, log), "inputs_of": lambda steps: epic_inputs(hub, done, log, steps),
            "facts": facts,
            "errand": {**errand_state(hub), "game": facts},
            "who": who_now(hub),
            "worn": worn_text(hub),
            "built": fill.state().get("counts") if fill else None,
            "flights": flights_seen(hub)}


def flights_seen(hub):
    known = getattr(hub.characters, "known_taxi", None)
    return list((known() or {}).get("seen") or ()) if known else []


def epic_inputs(hub, done, log, steps=None):
    if steps is None:
        steps = ((getattr(getattr(hub, "shared", None), "data", None) or {}).get("epic") or {}).get("steps")
    chores = {k: v for k, v in errand_state(hub).items() if k != "schedule"}
    who = Playing(hub)
    me = who.record
    items = (me.get("bags") or {}).get("items") or {}
    ql = (hub.extra or {}).get("questlog") or {}
    facts = [getattr(hub, "data_version", 0), chores, sorted(done), sorted(log.items()), ql.get("char"), ql.get("entries"),
             sorted(str(i[0] if isinstance(i, (list, tuple)) else i) for i in items),
             [(p.get("name"), p.get("rank")) for p in me.get("professions") or ()], who.race_name,
             who.speed, len(getattr(hub, "zone_levels", None) or {}), game_unknown(hub), objectives_unknown(hub),
             getattr(getattr(hub, "offers", None), "version", 0),
             prof_inputs(hub),
             ticks.inputs(hub, named=ticks.named_items(steps)),
             flights_seen(hub),
             camp_skipped(hub) is not None]
    return json.dumps(facts, sort_keys=True, default=lambda o: sorted(map(repr, o)) if isinstance(o, (set, frozenset)) else repr(o))


def playing_char(hub):
    me = me_record(hub)
    return char_entry(me) if me else None


def playing_now(hub):
    me = None if hub.strip_lost(hub.link) else hub.characters.confirmed()
    return char_entry(me) if me else None


WEIGH_MOST = 4

WEIGH_SECONDS = 8.0

WEIGH_BACKGROUND = math.inf

LATE = "late"

OVER_WORTH = 20.0

FOREIGN_WORTH = 2.0

SHORT_WAY = 300.0

DETOUR_MOST = 0.3

DANGER_STEP = 3.0


DANGER_EDGE = 80.0

DANGER_LEVELS = 12.0


def through_is_better(straight, round_len, through_len):
    return straight < SHORT_WAY and round_len > through_len * (1 + DETOUR_MOST)


@waited_on
def round_or_through(hub, inst, start, goal, start_z, goal_z, indoors, ghost, avoid, level, mode, side=None):
    def way_from(z):
        body = path_find(hub)(inst,start, goal, z, goal_z, indoors, ghost, avoid, level=level, side=side)
        if mode == "safe":
            return safest_or_plain(hub, inst, start, goal, z, goal_z, indoors, ghost, avoid, level, body, side)
        straight = math.hypot(goal[0] - start[0], goal[1] - start[1])
        if (mode not in ("round", "gather") or not body or body.get("partial") or avoid is None
                or not through_is_better(straight, body.get("length") or 0, straight)):
            return body
        through = path_find(hub)(inst,start, goal, z, goal_z, indoors, ghost, None, level=level, side=side)
        if through and not through.get("partial") and through_is_better(straight, body["length"], through["length"]):
            return {**through, "through": True}
        return body
    body = way_from(start_z)
    if start_z is not None and (not body or body.get("partial")):
        loose = way_from(None)
        if loose and not loose.get("partial"):
            return loose
    return body


SAFEST_DETOUR_MOST = 0.25


def safest_or_plain(hub, inst, start, goal, start_z, goal_z, indoors, ghost, avoid, level, body, side=None):
    if not body or not body.get("points") or avoid is None or not len(avoid[1]):
        return body
    straight = math.hypot(goal[0] - start[0], goal[1] - start[1])
    red = red_yards(body["points"], avoid[1], start)
    if not body.get("partial") and (red > 0 or (body.get("length") or 0) > straight * (1 + SAFEST_DETOUR_MOST)):
        with nav.no_margin():
            direct = path_find(hub)(inst,start, goal, start_z, goal_z, indoors, ghost, avoid, level=level, side=side)
        if direct and direct.get("points") and not direct.get("partial"):
            direct_red = red_yards(direct["points"], avoid[1], start)
            if body["length"] > direct["length"] * (1 + SAFEST_DETOUR_MOST) or red > direct_red:
                body, red = direct, direct_red
    if red <= 0:
        return body
    plain = path_find(hub)(inst,start, goal, start_z, goal_z, indoors, ghost, (("round",) + tuple(avoid[0][1:]), avoid[1]),
                           level=level, side=side)
    if plain and plain.get("points") and (not plain.get("partial") or body.get("partial")) \
            and red_yards(plain["points"], avoid[1], start) < red:
        return plain
    return body


def red_yards(points, threats, start=None):
    return sum(math.dist(a[:2], b[:2]) for run in danger_stretches(points, threats, start=start) for a, b in zip(run, run[1:]))


UNDER_GROUND = 3.0


def covered_points(hub, inst, points):
    return covered_split(hub, inst, points)[0]


def indoor_points(hub, inst, points):
    return covered_split(hub, inst, points, rooms=True)[1]


def ground_marks(hub, inst, points):
    t = getattr(getattr(hub, "paths", None), "terrain", None)
    pts = [p for p in points or () if len(p) > 2 and p[2] is not None]
    if not pts or t is None:
        return None
    try:
        if t.is_dungeon(inst):
            return None
        r0, c0 = nav.cell_of(max(p[0] for p in pts) + 2, max(p[1] for p in pts) + 2)
        r1, c1 = nav.cell_of(min(p[0] for p in pts) - 2, min(p[1] for p in pts) - 2)
        with nav.wm.background():
            region = t.region(inst, r0, c0, r1 + 1, c1 + 1)
        ground = region["ground"]
    except (OSError, ValueError, KeyError, game.GameNotFound):
        return None
    areas, out = region.get("area"), []
    for p in points:
        if len(p) < 3 or p[2] is None:
            out.append((None, 0))
            continue
        r, c = nav.cell_of(p[0], p[1])
        inside_region = 0 <= r - r0 < ground.shape[0] and 0 <= c - c0 < ground.shape[1]
        area = int(areas[r - r0, c - c0]) if inside_region and areas is not None else 0
        g = ground[r - r0, c - c0] if inside_region else np.nan
        out.append((None if np.isnan(g) else bool(p[2] < float(g) - UNDER_GROUND), area))
    return out


def ground_sides(hub, inst, points):
    marks = ground_marks(hub, inst, points)
    return None if marks is None else "".join("-" if u is None else "u" if u else "o" for u, _ in marks)


def covered_split(hub, inst, points, rooms=False):
    marks = ground_marks(hub, inst, points)
    if marks is None:
        return [], []
    city = getattr(hub, "city_areas", None)
    out, indoor = [], []
    for k, p in enumerate(points):
        under, area = marks[k]
        if len(p) < 3 or p[2] is None or (city is not None and area < len(city) and city[area]):
            continue
        under = bool(under)
        try:
            inside = (rooms or not under) and hub.indoors.indoor_at(inst, p[0], p[1], p[2])
        except (OSError, ValueError, KeyError, AttributeError, game.GameNotFound):
            inside = False
        if under or inside:
            out.append(k)
        if inside and rooms:
            indoor.append(k)
    return out, indoor


def way_danger(hub, inst, points, level, faction, want=(), close=False, start=None):
    terrain = getattr(getattr(hub, "paths", None), "terrain", None)
    if terrain is not None and terrain.is_dungeon(inst):
        return {"danger": [], "dangerNotes": [], **({"close": False} if close else {})}
    threats = hub.world.threats(inst, level or 1, faction or "", want=want)
    danger = danger_stretches(points, threats, start=start)
    notes = getattr(hub, "dangerous", None)
    out = {"danger": danger,
           "dangerNotes": notes.span_notes(inst, danger, faction or None) if notes else [[] for _ in danger]}
    if close:
        out["close"] = passes_close(points, threats, start)
    return out


def danger_looks(points, threats, step=DANGER_STEP, wider=0.0, start=None):
    if start is not None and points:
        points = [list(start[:2])] + list(points)
    if not points or threats is None or not len(threats):
        return None
    t = np.asarray(threats, dtype=float)
    t = t[t[:, 3] > 0]
    pts = np.asarray([(p[0], p[1], p[2] if len(p) > 2 and p[2] is not None else np.nan) for p in points], dtype=float)
    looks = [pts[0]]
    for a, b in zip(pts, pts[1:]):
        n = max(1, int(np.hypot(*(b[:2] - a[:2])) // step))
        looks += [a + (b - a) * k / n for k in range(1, n + 1)]
    s = np.asarray(looks)
    lo, hi = s[:, :2].min(0) - DANGER_EDGE - wider, s[:, :2].max(0) + DANGER_EDGE + wider
    t = t[(t[:, 0] >= lo[0]) & (t[:, 0] <= hi[0]) & (t[:, 1] >= lo[1]) & (t[:, 1] <= hi[1])]
    if not len(t):
        return None
    if wider:
        t = t.copy()
        t[:, 2] += wider
    return s, t


def passes_close(points, threats, start=None):
    near = danger_looks(points, threats, wider=nav.SAFEST_MARGIN, start=start)
    return bool(near) and bool(nav.reach_hits(*near, DANGER_LEVELS)[0].any())


def danger_stretches(points, threats, step=DANGER_STEP, start=None):
    near = danger_looks(points, threats, step, start=start)
    if not near:
        return []
    s, t = near
    hit = nav.reach_hits(s, t, DANGER_LEVELS)[0]
    out, run = [], []
    for p, h in zip(s, hit):
        if h:
            run.append([round(float(p[0]), 1), round(float(p[1]), 1)])
        elif run:
            if len(run) > 1:
                out.append(run)
            run = []
    if len(run) > 1:
        out.append(run)
    return out


def walk_yards(hub, inst, a, b, level=None, faction="", ghost=False, indoors=None):
    avoid = way_avoid(hub, inst, "round", level, faction) if level else None
    r = path_find(hub)(inst,tuple(a[:2]), tuple(b[:2]), start_z=a[2] if len(a) > 2 else None,
                       goal_z=b[2] if len(b) > 2 else None, indoors=indoors, ghost=ghost, avoid=avoid, level=level,
                       side=faction or None)
    if not r:
        return None
    planreport.report(walked=((inst, a, b), r.get("points") or ()))
    yards = r["length"] + ((r.get("gap") or 0.0) if r["partial"] else 0.0)
    foreign = 0
    if faction and r.get("zoneYards"):
        side = zone_sides(hub)
        foreign = sum(y for z, y in r["zoneYards"] if side(z) not in (None, faction))
    counted = yards + ((r.get("over") or 0) + (r.get("enemy") or 0)) * (OVER_WORTH - 1) + foreign * (FOREIGN_WORTH - 1)
    return travelrisk.Walk(yards, counted, bool(r["partial"]), r.get("points"))


def route_words(plan):
    rides = [leg["name"] for leg in plan["legs"] if leg["kind"] != "walk"]
    return ", then ".join(rides) if rides else "Walking all the way"


FLIGHT_MASTER_NEAR = 60.0


def flight_masters(hub, side):
    world = getattr(hub, "world", None)
    if world is None or not hasattr(world, "services"):
        return []
    return errands_of(hub).places({"flight"}, side or "", ids=True)


def name_flight_masters(hub, legs, start, side):
    out, masters = [], None
    for k, leg in enumerate(legs):
        leg = dict(leg)
        if leg.get("vehicle") == "flight":
            if masters is None:
                masters = flight_masters(hub, side)
            prev = legs[k - 1] if k else None
            inst, spot = (prev.get("map"), prev.get("to") or prev.get("at")) if prev else (start[0], start[1:3])
            near = [(math.hypot(p[1] - spot[0], p[2] - spot[1]), n, rest[1] if len(rest) > 1 else None)
                    for n, p, *rest in masters if spot and p[0] == inst]
            yards, who, npc_id = min(near, key=lambda m: m[0], default=(None, None, None))
            if who and yards <= FLIGHT_MASTER_NEAR:
                leg.update({"npc": who, **({"npcId": npc_id} if npc_id else {})})
        out.append(leg)
    return out


WEIGH_WORKERS = 6

WEIGH_WORKERS_BEHIND = 2

_weigh_lock = threading.RLock()

_weigh_pools = {}

_weighing = {}

_ahead = {}

AHEAD_KEPT = 4 * nav.PATHS_KEPT

_unreached = {}

UNREACHED_EVERY = 60.0


def unreached(error):
    kind, now = type(error).__name__, time.time()
    with _weigh_lock:
        if now - _unreached.get(kind, -math.inf) < UNREACHED_EVERY:
            return
        _unreached[kind] = now
    log_note(f"a route's walk not worked out, its ground out of reach: {kind}: {error}")


def weigh_pool(behind):
    with _weigh_lock:
        if behind not in _weigh_pools:
            _weigh_pools[behind] = ThreadPoolExecutor(
                WEIGH_WORKERS if not behind else WEIGH_WORKERS_BEHIND,
                thread_name_prefix=f"walks {behind}" if isinstance(behind, str) else "weighing behind" if behind
                else "weighing")
        return _weigh_pools[behind]


def ask_ahead(hub, lane, key, anchor, mode="any", parked=(), quest_levels=None, indoors=None, dungeons_out=None,
              quest_colours=None):
    token = _walks_ahead.set(lane)
    try:
        with planreport.quiet():
            epic = worked_epic(hub, key, anchor, parked, None, quest_levels, indoors if anchor else None, dungeons_out,
                               quest_colours)
            if epic is None or epic.get("waiting"):
                return False
            meta = {"anchor": list(anchor) if anchor else None, "anchorIndoors": indoors if anchor else None}
            hub.shared.ways_of(epic["steps"], shared_way_finder(hub, mode), shared_route_finder(hub, mode), meta,
                               progress=lane.going)
            return not lane.off
    finally:
        _walks_ahead.reset(token)


def _weighed(key, done):
    with _weigh_lock:
        if (_weighing.get(key) or [None])[0] is done:
            del _weighing[key]


def weigh_walks(hub, walks, level, side, patience, ghost=False, ahead=()):
    lane = _walks_ahead.get()
    behind = (getattr(lane, "pool", None) or AHEAD) if lane is not None else nav.wm.in_background()
    pool, deadline, mine = weigh_pool(behind), time.time() + patience, []
    switches = tuple(sorted(carried.values().items()))
    with _weigh_lock:
        for n, w in enumerate((*walks, *ahead)):
            key = (id(hub), w, level, side, ghost, switches)
            entry = _weighing.get(key)
            if n < len(walks):
                _ahead.pop(key[:5], None)
            elif entry is None:
                _ahead[key[:5]] = True
                while len(_ahead) > AHEAD_KEPT:
                    del _ahead[next(iter(_ahead))]
            if entry is None:
                work = pool.submit(walk_yards, hub, *w[:3], level=level, faction=side, ghost=ghost,
                                   indoors=w[3] if len(w) > 3 else None)
                entry = _weighing[key] = [work, 0]
                work.add_done_callback(lambda done, key=key: _weighed(key, done))
            entry[1] += 1
            mine.append((w, key, entry))
    out = {}
    for w, key, (work, _) in mine[:len(walks)]:
        try:
            out[w] = work.result(timeout=None if math.isinf(patience) else max(0.0, deadline - time.time()))
        except (FutureTimeout, CancelledError):
            out[w] = LATE
        except nav.NotBuilt as e:
            nav.wm.note_unbuilt(e.what)
            out[w] = LATE
        except (OSError, game.GameNotFound) as e:
            unreached(e)
            out[w] = LATE
        except Exception:
            log_error(f"weighing a route's walk on map {w[0]} from {w[1]} to {w[2]}")
            out[w] = LATE
    with _weigh_lock:
        for w, key, entry in mine:
            entry[1] -= 1
            if entry[1] <= 0 and entry[0].cancel():
                _weighing.pop(key, None)
                _ahead.pop(key[:5], None)
    return out


def walks_to_hand(hub, walks, level, side, ghost=False, begun=False):
    out = {}
    with nav.to_hand():
        for w in walks:
            if not begun and (id(hub), w, level, side, ghost) in _ahead:
                continue
            try:
                out[w] = walk_yards(hub, *w[:3], level=level, faction=side, ghost=ghost,
                                    indoors=w[3] if len(w) > 3 else None)
            except Exception:
                continue
    return out


def means_key(hub, side, race, means):
    return race, len(means["spells"] or ()), hub.routes.opened(side, race, **means)


def walk_floor(w):
    a, b = tuple(w[1][:2]), tuple(w[2][:2])
    stride = nav.search_box(a, b, nav.MAX_SIDE)[1]
    return max(0.0, math.dist(a, b) - nav.SNAP_CELLS * nav.CELL * stride - nav.TALK_REACH)


@waited_on
def weigh_route(hub, start, goal, name, side, taxi, hearth, patience=None, ghost=False, ride=False, indoors=None,
                held=None):
    me = Playing(hub)
    speed, level = me.speed, None if ghost else me.level
    race, means = me.means()
    taxi, means = holdings.means_of(taxi, means, held)
    cuts = []
    patience = WEIGH_SECONDS if patience is None else patience
    settled = math.isinf(patience)
    allowed = frozenset()

    known, asked = {}, []

    def drawn():
        found = hub.routes.ways(start, goal, name, side, taxi, hearth, speed, ghost=ghost, race=race, allow=allowed,
                                cuts=cuts, wait=settled, floor=walk_floor, weighed=known, **means)
        return (p for p in found if p["legs"]) if ride else iter(found)
    now = time.time()
    clocks = sailings.clocks(me_record(hub).get("realm")) if not settled and not ghost and hasattr(hub, "characters") else {}
    if clocks:
        means = {**means, "clocks": clocks}
    source, ahead, seen = drawn(), [], set()
    here = tuple(start[1:])

    def take():
        if ahead:
            return ahead.pop(0)
        for p in source:
            way = routes.way_of(start, p["legs"])
            if way not in seen:
                seen.add(way)
                return p
        return None

    def as_weighed(w):
        return (*w[:3], indoors) if indoors is not None and w[1] == here else w[:3]
    traffic = opposing_traffic(hub, side, level)
    real, deadline = {}, time.time() + patience

    def left():
        return max(0.0, deadline - time.time())

    def ask_cuts():
        nonlocal allowed, source
        new = [w for w in dict.fromkeys(map(as_weighed, cuts)) if w not in real][:WEIGH_MOST * 2 - len(asked)]
        if not new:
            return
        asked.extend(new)
        real.update(weigh_walks(hub, new, level, side or "", left(), ghost))
        found = frozenset(w[:3] for w in new if real[w] not in (None, LATE) and not real[w][2])
        if found:
            allowed |= found
            source = drawn()
    first = take()
    ask_cuts()
    first = first or take()
    if first is None:
        return {"legs": [], "speed": speed, "weighed": False, "complete": True}
    second = take()
    ahead[:0] = [first] + ([second] if second else [])

    def weigh(some, ahead=()):
        walks = list({as_weighed(w) for p in some for w in p["walks"]} - set(real))
        if walks:
            real.update(weigh_walks(hub, walks, level, side or "", left(), ghost, ahead=ahead))
        for p in some:
            for w in p["walks"]:
                got = real.get(as_weighed(w))
                if got == LATE:
                    p["late"], known[w[:3]] = True, math.inf
                elif got is None:
                    p["cut"], known[w[:3]] = True, math.inf
                else:
                    yards, counted, cut = got
                    if traffic and not cut:
                        counted += (OVER_WORTH - 1) * traffic.weigh(p, as_weighed(w), got)
                    p["cost"] += counted - w[3]
                    p["yards"] += yards - w[3]
                    p["over"] = p.get("over", False) or counted > yards
                    p["cut"] = p.get("cut", False) or cut
                    known[w[:3]] = math.inf if cut else counted
            if clocks and not p.get("late") and not p.get("cut"):
                sailings.adjust(p, speed, clocks, now, [real[as_weighed(w)][0] for w in p["walks"]])

    def rank(p):
        return bool(p.get("cut") or p.get("late")), p.get("exposedYards", 0), p["cost"]
    weighed = second is not None or bool(level) or bool(clocks)
    if not weighed:
        plans = ahead[:1]
        planreport.report(tried=plans)
    else:
        done, bound = [], math.inf
        round_of = WEIGH_WORKERS_BEHIND if nav.wm.in_background() else WEIGH_WORKERS

        def settle(some, ahead=()):
            nonlocal bound
            planreport.report(tried=some)
            weigh(some, ahead)
            done.extend(some)
            bound = min((p["cost"] for p in done if not p.get("cut") and not p.get("late")), default=math.inf)
        crowd = {}

        def alone(w, points):
            block = lambda inst, spot: (inst, *(v // 3 for v in nav.cell_of(*spot[:2])))
            if not crowd:
                for p in points:
                    at = block(p[1][0], p[1][1:])
                    crowd[at] = crowd.get(at, 0) + 1
            return crowd.get(block(w[0], w[1])) == 1

        def ahead_of(asked):
            later = hub.routes.ways(start, goal, name, side, taxi, hearth, speed, ghost=ghost, race=race, allow=allowed,
                                    wait=settled, floor=walk_floor, weighed=dict(known), **means)
            out = []
            for p in later:
                if p["floor"] >= bound or len(out) >= round_of:
                    break
                if ride and not p["legs"] or routes.way_of(start, p["legs"]) in seen:
                    continue
                out += [w for w in dict.fromkeys(map(as_weighed, p["walks"]))
                        if w not in real and w not in asked and w not in out and alone(w, later.points)]
            held = walks_to_hand(hub, out, level, side or "", ghost, begun=True)
            return [w for w in out if w not in held][:round_of]
        while True:
            batch, new, before = [], set(), len(done)
            while (p := take()) is not None:
                if p["floor"] >= bound:
                    ahead.insert(0, p)
                    break
                fresh = [w for w in dict.fromkeys(map(as_weighed, p["walks"])) if w not in real]
                if settled:
                    real.update(walks_to_hand(hub, fresh, level, side or "", ghost))
                    if all(w in real for w in fresh):
                        settle([p])
                        continue
                batch.append(p)
                new.update(fresh)
                if len(new) >= round_of:
                    break
            if batch:
                settle(batch, ahead_of(new) if settled and new - set(real) else ())
            if len(done) == before:
                break
            ask_cuts()
        plans = sorted(done, key=rank)
    minutes = lambda p: round(p["yards"] / speed / 60, 1)
    best = plans[0]
    planreport.report(won=best)
    body = {"legs": name_flight_masters(hub, best["legs"], start, side), "yards": round(best["yards"]),
            "speed": speed, "weighed": weighed,
            "complete": not any(p.get("late") for p in plans)}
    if best.get("pvpLevel"):
        body["pvpLevel"] = best["pvpLevel"]
    if weighed and not best.get("late") and not best.get("cut"):
        body["minutes"] = minutes(best)
    other = next((p for p in plans[1:] if not p.get("late") and not p.get("cut")), None) if weighed else None
    if other:
        body["against"] = {"what": route_words(other), "minutes": minutes(other),
                           "hearth": bool(other["legs"]) and other["legs"][0]["kind"] == "hearth"}
    return body


def measured_respawn(hub):
    def respawn(npc):
        shortest, longest, watched = hub.respawns.time_seen(npc)
        return (longest if watched else shortest) or None
    return respawn


def warm_paths(hub):
    import workers
    done = set()
    released_after = None
    while True:
        time.sleep(5)
        s = hub.state or {}
        try:
            if workers.ram_pressure():
                if getattr(hub, "ahead", None):
                    hub.ahead.stop()
                ended = last_ask()["ended"]
                if released_after != ended and not asked_now(hub):
                    hub.paths.release_map_cache()
                    done.clear()
                    released_after = ended
                continue
            released_after = None
            pos = s.get("pos")
            here = pos and world_pos(s.get("map"), pos["x"], pos["y"])
            if not here or (s.get("flags") or {}).get("taxi"):
                continue
            r, c = nav.cell_of(here[1], here[2])
            key = (here[0], r // 128, c // 128)
            near = (here[0], "near", round(here[1] / nav.PROP_GRID), round(here[2] / nav.PROP_GRID))
            if key not in done:
                hub.paths.warm(*here)
                done.update((key, near))
            elif near not in done:
                hub.paths.warm_near(*here)
                done.add(near)
        except Exception:
            log_error("path warm-up")
