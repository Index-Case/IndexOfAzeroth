# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import functools
import itertools
import math
import os
import re
import time

import numpy as np

import director_rules
import hearth
import holdings
import legcost
import native
import planreport
import planunits
import store
from epic import Epic, asks_offer, can_take, closed_by, fight_level, if_offered, for_side, leads_up, level_guessed, taken_instead, \
    unavailable, first as first_needs, group_work, objective_places, own_run as own_run_why, placed, spell_unmet, \
    quest_sentence, needs
from epicwatch import names
from layers import level_tier, trivial_range
import mapzones
import plansteps
import questitems
import speedweights
import speedplan
import stepwords
from facts import MAX_LEVEL, RUN_SPEED as RUN, xp_table
from spelltext import duration
from words import say

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROOT, "data", "quests.json")
EPIC_ABOVE = 2
LOOT_KILLS = 1.5
POLISH_PASSES = 20
POLISH_LEAST = 10.0
PASS_MOVES = 40
UNIT_MOST = 7
INSERT_NEAR = 6
BAND_ABOVE = 5
QUESTS_SCALE = True
OBJECTIVE_FAR = 300.0
TURNIN_FAR = 100.0
ELSEWHERE = 250.0
EARLY_STEPS = 5
LOG_MOST = plansteps.LOG_MOST
ON_THE_WAY = 60.0
FAR_KINDS = ("pickup", "objective", "turnin")
LINE_SHARE = 0.9
RAID_TYPE = 62
SKIP_TYPES = {41: "the quest is a PvP quest", RAID_TYPE: "the quest is for a raid"}
NO_HAND_IN = "no source says where the quest is handed in"
NOT_YOURS = re.compile(r"^the quest is for (the other faction|another class|another race)$")
KINDS = {"pickup": 0, "objective": 1, "dungeon": 1, "turnin": 2}
WALK_MARGIN = 1.3
FLY = 28.0
FLIGHT_COST = 15.0


def flight_travel(nodes, hops, known, speed=RUN, flying=FLY, doors=(), crossings=(), exposed=None):
    mine = [n for n in nodes if n["id"] in known]
    trusted = legcost.trusted()
    index = {n["id"]: k for k, n in enumerate(mine)}
    far = np.full((len(mine), len(mine)), np.inf)
    np.fill_diagonal(far, 0.0)
    for a, b, yards, *_ in hops:
        if a in index and b in index:
            far[index[a], index[b]] = min(far[index[a], index[b]], yards)
    for k in range(len(mine)):
        far = np.minimum(far, far[:, k:k + 1] + far[k:k + 1, :])
    nearest = {}

    def near(p):
        key = (p[0], round(p[1] / 10), round(p[2] / 10))
        if key not in nearest:
            on = [(math.hypot(n["at"][0] - p[1], n["at"][1] - p[2]), k) for k, n in enumerate(mine) if n["map"] == p[0]]
            nearest[key] = min(on) if on else None
        return nearest[key]

    def plus(*ways):
        return tuple(sum(w[k] for w in ways) for k in range(3)) + (tuple(s for w in ways if len(w) > 3 for s in w[3]),)

    def walked(a, b, straight=None):
        straight = math.hypot(a[1] - b[1], a[2] - b[2]) if straight is None else straight
        clock = straight * WALK_MARGIN
        x = exposed(a, b) if exposed and straight > trusted and a[0] == b[0] else 0.0
        return legcost.walk(clock, x, straight), clock, clock, ((a, b),)

    def fly(a, b):
        fa, fb = near(a), near(b)
        if not fa or not fb or fa[1] == fb[1] or not np.isfinite(far[fa[1], fb[1]]):
            return None
        ma, mb = mine[fa[1]], mine[fb[1]]
        flight = (far[fa[1], fb[1]] / flying + FLIGHT_COST) * speed
        ride = legcost.ride(flight, speed)
        return plus(walked(a, (ma["map"], *ma["at"][:2]), fa[0]), (ride, ride, flight),
                    walked((mb["map"], *mb["at"][:2]), b, fb[0]))

    def by_air(a, b):
        walk, flown = walked(a, b), fly(a, b)
        return walk if flown is None or walk[0] <= flown[0] else flown

    def on_map(a, b):
        best = by_air(a, b)
        for d, e, yards in doors:
            if d[0] == a[0]:
                via = plus(by_air(a, d), (yards, yards, yards), by_air(e, b))
                if via[0] < best[0]:
                    best = via
        return best
    chain = []

    def chains():
        if not chain:
            n = len(crossings)
            m = [np.full((n, n), np.inf) for _ in range(3)]
            for i, (_, down, _, _) in enumerate(crossings):
                for j, (up, _, clock, felt) in enumerate(crossings):
                    if i == j:
                        for x in m:
                            x[i, j] = 0.0
                    elif up and up[0] == down[0]:
                        got = plus(on_map(down, up), (felt, felt, clock))
                        for x, v in zip(m, got):
                            x[i, j] = v
            for k in range(n):
                via = [x[:, k:k + 1] + x[k:k + 1, :] for x in m]
                better = via[0] < m[0]
                m = [np.where(better, v, x) for v, x in zip(via, m)]
            chain.append(m)
        return chain[0]

    def across(a, b):
        out = [k for k, x in enumerate(crossings) if x[0] is None or x[0][0] == a[0]]
        into = [k for k, x in enumerate(crossings) if x[1][0] == b[0]]
        if not out or not into:
            return None
        to = [plus(on_map(a, crossings[k][0]) if crossings[k][0] else (0.0, 0.0, 0.0),
                   (crossings[k][3], crossings[k][3], crossings[k][2])) for k in out]
        on = [on_map(crossings[k][1], b) for k in into]
        m = chains()
        weighed = np.array([t[0] for t in to])[:, None] + m[0][np.ix_(out, into)] + np.array([x[0] for x in on])[None, :]
        i, j = np.unravel_index(int(np.argmin(weighed)), weighed.shape)
        if not math.isfinite(weighed[i, j]):
            return None
        return tuple(float(to[i][k] + m[k][out[i], into[j]] + on[j][k]) for k in range(3)) + (to[i][3] + on[j][3],)
    kept = {}

    def priced(a, b):
        key = (a, b)
        if key not in kept:
            if a[0] != b[0]:
                kept[key] = across(a, b)
            else:
                best = on_map(a, b)
                ride = across(a, b) if crossings and math.hypot(a[1] - b[1], a[2] - b[2]) >= trusted else None
                kept[key] = ride if ride and ride[0] < best[0] else best
        return kept[key]

    def travel(a, b):
        got = priced(a, b)
        return got[1] if got else None
    travel.clock = lambda a, b: (priced(a, b) or (None, None, None))[2]
    travel.weigh = lambda a, b: (priced(a, b) or (None, None, None))[0]
    travel.walks = lambda a, b: (priced(a, b) or (None, None, None, ()))[3]
    return travel


def travel_gap(travel, walks, a, b, held=None):
    if travel and a and b:
        key = (a, b, held)
        got = walks.get(key)
        if got is None:
            got = travel(a, b) if held is None else travel(a, b, held)
            got = walks[key] = got if got is not None else Epic.gap(a, b)
        return got
    return Epic.gap(a, b)


_books = {}


def start_place(book, anchor, side, to_world):
    if not anchor:
        return None, "field"
    zone = mapzones.zone_holding(*anchor[:3])
    if str(zone) in mapzones.AREAS:
        return zone, "city"
    rows = (getattr(book, "zones", {}).get(zone) or {}).get("quests") or ()
    givers, offered = set(), set()
    for qid in rows:
        row = book.quests.get(qid) or {}
        if row.get("side") not in (side, "Both"):
            continue
        for p in row.get("start") or ():
            if p.get("map") != zone or not p.get("npc") or p.get("x") is None or p.get("y") is None:
                continue
            if plansteps.gap(anchor, to_world(zone, p["x"], p["y"])) <= speedplan.CLUSTER:
                givers.add(p["npc"])
                offered.add(qid)
    if len(givers) < 2:
        return zone, "field"
    return zone, "major" if len(offered) >= 10 else "minor"


def nearby_work(place, ready, pickups, started, untouched):
    if place == "city":
        return set()
    work = ready | started
    if place == "field":
        return work
    if not work and not pickups and len(untouched) <= 2:
        return set()
    if work or len(pickups | untouched) >= (3 if place == "major" else 2):
        return work | pickups | untouched
    return set()


class QuestBook:
    def __init__(self, data, everyone=None):
        self.quests = {int(k): v for k, v in (data.get("quests") or {}).items()}
        self.zones = {int(k): v for k, v in (data.get("zones") or {}).items()}
        self.skills = {int(k): v for k, v in (data.get("skills") or {}).items()}
        self.everyone = everyone or self
        self.sides = {}
        self.after = {}
        for q in self.quests.values():
            for p in set(q.get("preAll", []) + q.get("preAny", [])):
                self.after.setdefault(p, []).append(q["id"])
        for q in self.quests.values():
            n = q.get("next")
            if n and n in self.quests and n not in self.after.get(q["id"], ()):
                self.after.setdefault(q["id"], []).append(n)

    def followups(self, qid):
        return self.after.get(qid, [])

    def line(self, qids):
        out, todo = set(), [q for q in qids if q is not None]
        while todo:
            q = todo.pop()
            if q in out:
                continue
            out.add(q)
            todo += self.followups(q)
            crumb = (self.quests.get(q) or {}).get("breadcrumbFor")
            if crumb:
                todo.append(crumb)
        return out

    def leads_to(self, q, zone):
        if any(e.get("map") == zone for e in q.get("end") or ()):
            return True
        nxt = self.quests.get(q.get("next")) if q.get("next") else None
        return bool(nxt) and starts_in(nxt, zone)

    def for_side(self, side, class_id=None):
        top = self.everyone
        key = (side, class_id)
        if key not in top.sides:
            quests = {i: for_side(q, side, class_id) for i, q in top.quests.items()}
            same = all(quests[i] is q for i, q in top.quests.items())
            top.sides[key] = top if same else QuestBook({"quests": quests, "zones": top.zones, "skills": top.skills}, top)
        return top.sides[key]


def book(path=DATA):
    mtime = store.paced(path, lambda: store.stamp(path))
    if mtime is None:
        return QuestBook({})
    have = _books.get(path)
    if not have or have[0] != mtime:
        _books[path] = (mtime, QuestBook(store.load_json(path, {})))
    return _books[path][1]


def breadcrumb_to(q):
    if q.get("targets"):
        return None
    return q.get("breadcrumbFor") or q.get("next")


def starts_in(q, zone):
    return any(g.get("map") == zone for g in q.get("start") or ())


def offered_at(q):
    return q.get("req") or 1


def opens_at(q):
    return max(q.get("req") or 1, (q.get("level") or 1) - EPIC_ABOVE)


def prefers(n):
    return plansteps.order_level(n.get("step") or {}, n.get("min") or 0)


def game_level(n):
    return plansteps.game_level(n.get("step") or {})


def run_level(run, qid=None, level=None):
    works = run.setdefault("works", {})
    if qid is not None and level is None:
        works.pop(qid, None)
    elif qid is not None:
        works[qid] = max(level, works.get(qid, 0))
    top = max(works.values(), default=0)
    if top > 1:
        run["min"] = top
    else:
        run.pop("min", None)
    return run


def prefers_for(nodes):
    return max([prefers(n) for n in nodes] + [1])


def quest_waits(q):
    return offered_at(q)


def quest_xp(q, level, cap=MAX_LEVEL):
    full = q.get("xp") or 0
    if level >= cap or not full:
        return 0
    d = level - (q.get("level") or level)
    return full if d <= 5 else math.ceil(full * {6: 0.8, 7: 0.6, 8: 0.4, 9: 0.2}.get(d, 0.1))


PARTY_RATES = {1: 1.0, 2: 1.0, 3: 1.166, 4: 1.3, 5: 1.4}


def party_rate(count):
    return PARTY_RATES.get(count, max(1.0 - count * 0.05, 0.01))


def kill_share(level, party=()):
    if not party:
        return 1.0
    levels = [level or 1] + [p or 1 for p in party]
    return party_rate(len(levels)) * (level or 1) / sum(levels)


def objective_kills(kind, count, reckoned=None):
    if reckoned:
        return reckoned
    return (count or 1) * (1 if kind == "kill" else LOOT_KILLS)


def colour(q, level, said=None):
    return level_tier((q.get("level") or level) - level, trivial_range(level, said), QUESTS_SCALE)


def epic_zone(key):
    return int(key[5:]) if key.startswith("zone:") and key[5:].isdigit() else None


def zone_holds(zone, m):
    return int(m) == zone or mapzones.city_zone(m) == zone


def outside(zone, step):
    return zone is not None and step.get("map") is not None and not zone_holds(zone, step["map"])


def leg_line(items, inside, spot):
    placed = [(inside(x), spot(x)) for x in items if spot(x)]
    legs = sorted(d for (ia, a), (ib, b) in zip(placed, placed[1:]) if ia and ib
                  for d in [planunits.apart(a, b)] if d < math.inf)
    return legs[min(len(legs) - 1, int(LINE_SHARE * len(legs)))] if legs else None


def carries_on(book_, took, later):
    follows = book_.line({q for q in took if q is not None})
    return bool(follows) and any(follows & set(q) for q in later)


def trips_out(items, inside, spot, quests, book_, line=None):
    line = line if line is not None else leg_line(items, inside, spot)
    out, k, n = [], 0, len(items)
    while k < n:
        if inside(items[k]):
            k += 1
            continue
        j = k
        while j + 1 < n and not inside(items[j + 1]):
            j += 1
        chain = carries_on(book_, [q for x in items[k:j + 1] for q in quests(x)],
                           [quests(x) for x in items[j + 1:] if inside(x)])
        left = next((spot(items[i]) for i in range(k - 1, -1, -1) if inside(items[i]) and spot(items[i])), None)
        far = [planunits.apart(left, spot(x)) for x in items[k:j + 1] if spot(x)]
        yards = max(far) if far else math.inf
        out.append({"first": k, "last": j, "chain": chain, "yards": yards,
                    "nip": not chain and line is not None and yards <= line})
        k = j + 1
    return out


def early_at(steps, k):
    s, n = steps[k], 0
    if plansteps.starts_work(s):
        return False
    for o in steps[k + 1:]:
        if o.get("kind") == "errand":
            continue
        n += 1
        if o.get("quest") == s.get("quest") and o.get("kind") != "pickup":
            a, b = spot_of(s), spot_of(o)
            return n >= EARLY_STEPS and (not (a and b) or a[0] != b[0] or math.hypot(a[1] - b[1], a[2] - b[2]) > ELSEWHERE)
    return False


def early_reasons(steps):
    for k, s in enumerate(steps):
        if s.get("kind") == "pickup" and early_at(steps, k):
            stepwords.give(s, "early", npc=s.get("npc"))
        elif s.get("kind") == "pickup":
            stepwords.drop(s, ("early",))
    return steps


def visit_reasons(steps, zone, towns=None, early=None, book_=None):
    if zone is None:
        return steps
    early = early if early is not None else {
        id(s): ("pass" if s["reason"][0] == "farpass" else "trip" if s["reason"][0] == "trip" else s["reason"][1].get("quest"))
        for s in steps if (s.get("reason") or [None])[0] in ("far", "farpass", "trip")}
    quest = [s for s in steps if s.get("kind") in FAR_KINDS]
    for s in quest:
        stepwords.drop(s, ("far", "farpass", "trip"))
    away = lambda s: outside(zone, s)
    quiet = {id(s) for t in trips_out(quest, lambda s: not away(s), spot_of, lambda s: (s.get("quest"),), book_ or book())
             if t["chain"] or t["nip"] for s in quest[t["first"]:t["last"] + 1]}
    k = 0
    while k < len(quest):
        if not away(quest[k]):
            k += 1
            continue
        place, j = None, k
        while j < len(quest) and away(quest[j]) and quest[j]["map"] == quest[k]["map"]:
            place, j = place or stepwords.place(quest[j], towns), j + 1
        visit, j = quest[k:j], j - 1
        whys = [early[id(s)] for s in visit if early.get(id(s))]
        why = next((w for w in whys if w in {s.get("questName") for s in visit}), whys[0] if whys else None)
        if why == "pass":
            stepwords.give(quest[k], "farpass", place=place)
        elif why == "trip" or not why and id(quest[k]) not in quiet:
            stepwords.give(quest[k], "trip", place=place, n=len(visit))
        elif why:
            stepwords.give(quest[k], "far", quest=why, place=place)
        k = j + 1
    return steps


@functools.lru_cache(maxsize=UNIT_MOST)
def _objective_tours(size):
    orders = tuple(itertools.permutations(range(size)))
    edges = {}
    paths = bytes(edges.setdefault(pair, len(edges)) for order in orders for pair in itertools.pairwise(order))
    return orders, tuple(edges), paths


def _shortest_tour(unit, gap):
    orders, edges, paths = _objective_tours(len(unit))
    costs = [gap(unit[a]["spot"], unit[b]["spot"]) for a, b in edges]
    if not all(type(c) is float or (type(c) is int and abs(c) * (len(unit) - 1) <= 2 ** 53) for c in costs):
        return None
    best = native.call("shortest_tour", costs, paths, len(unit) - 1)
    return [unit[i] for i in orders[best]] if best is not None else None


class QuestPlan(Epic):
    far_held = False
    holdings = None
    held_in = frozenset()
    member, members = None, ()

    def __init__(self, key, name, wanted, book_, to_world, level, xp, side, race, class_id, skills, done, log, anchor,
                 parked=(), faces=None, follow=False, kill_xp=None, mob_level=None, bags=(), dungeon_of=None,
                 band=None, travel=None, objectives=None, pois=None, spawns_of=None, danger_of=None,
                 counts=None, rested=0, inside=(), cap=MAX_LEVEL, offered=(), with_gets=None, extra=(), stops=(),
                 raids=False, found_in=None, runs=(), spells=None, log_most=None, closed=None, kept=(),
                 heights_of=None, ways=None, levels=None, seconds=None, mob_rank=None, guards_near=None, zone_side=None,
                 towns=None, holdings=None, dungeons_out=(), colours=None, trivial=None, start_from=None, speed=None,
                 homes=None, step_busy=None, member=None, members=(), walled=None):
        book_ = book_.for_side(side, class_id)
        super().__init__({"key": key, "name": name, "quests": list(extra)}, book_.quests, to_world, level, side, class_id,
                         done, log, anchor, None, parked, faces, spawns_of=spawns_of, danger_of=danger_of,
                         mob_level=mob_level, counts=counts, offered=offered, with_gets=with_gets, objectives=objectives,
                         book=book_.quests if extra else None, heights_of=heights_of, levels=levels, zone_side=zone_side,
                         walled=walled)
        self.book, self.follow, self.stops = book_, follow, list(stops)
        self.member, self.members, self.who = member, list(members), {}
        self.band_of = "zone" if key.startswith("zone:") else "dungeon"
        self.zone = epic_zone(key)
        self.wanted = list(wanted) + self.lead_ins(wanted)
        self.xp_now, self.race, self.skills = xp or 0, race or 0, skills or {}
        self.spells = None if spells is None else set(spells)
        self.xp_to_next = xp_table()
        self.kill_xp, self.mob_level, self.bags = kill_xp, mob_level, set(bags)
        self.mob_rank, self.guards_near = mob_rank, guards_near
        self.towns = towns
        self.rested, self.inside, self.cap = rested or 0, set(inside), cap
        self.dungeon_of, self.band, self.travel, self.ways, self.seconds = dungeon_of, band, travel, ways, seconds
        self.band_level = level if self.zone is not None else None
        self.raids, self.found_in = raids, found_in
        self.start_from, self.start_ways = start_from, {}
        self.log_most = log_most or LOG_MOST
        self.dropping = frozenset()
        self.closed = dict(closed or {})
        self.dungeons_out = set(dungeons_out)
        self.colours, self.trivial = (set(colours) if colours else None), trivial
        self.ties = {}
        self.outgrown = {}
        self.outgrew = False
        self.shut_epic = next((k for k in runs if k in self.closed), None)
        self.runs = set(runs) - set(self.closed)
        self.game_objectives = objectives or {}
        self.pois = pois or {}
        self.links = []
        self.held_back = {}
        self.late = set()
        self.chained = set()
        self.spares = []
        self.passed = set()
        self.kept = set(kept)
        self.pruned = {}
        self.misfits = {}
        self.soft = False
        self.nodes = {}
        self.passes = planunits.Passes()
        self.walks = {}
        self.holdings = holdings
        self.homes = list(homes or ())
        self.step_busy = step_busy
        self.busy = {}
        self.looked, self.gives = {}, set()
        self.deferred = []
        self.zones_of = {}
        self.ways_of = {}
        self.speed = speed
        if speed:
            speed.spots = self.stand_spots
        self.skipped = {}
        self.verdicts = {}
        self.screened = self.judged = False
        self.rounds = 0
        self.round_took = 0.0
        self.dropped = set()
        self.put_at = {}
        self.mates = {}
        self.walked = {}
        if self.speed:
            self.wanted = [i for i in self.wanted if i in self.by_id and self.speed_eligible(self.by_id[i])]

    def gap(self, a, b, held=None):
        own = travel_gap(self.travel, self.walks, a, b, held) if self.travel else Epic.gap(a, b)
        if not self.members:
            return own
        return max([own] + [m.gap(a, b, held) for m in self.members if m.travel])

    def held_of(self, route):
        if not self.holdings:
            return None
        only = [k for k, n in enumerate(route) if id(n) in self.gives or id(n) not in self.looked]
        if not only:
            return None
        got = self.holdings.along([n.get("step") or n for n in route], [n.get("spot") for n in route], only)
        if got[-1] is holdings.LIVE:
            return None
        return [None if h is holdings.LIVE else h for h in got]

    def then_of(self, node, spot=None):
        if not self.holdings or node is None or id(node) in self.looked and id(node) not in self.gives:
            return None
        many = node.get("givers") and spot is None
        spots = [s for s, _ in node["givers"]] if many else [spot if spot is not None else node.get("spot")]
        steps = [st for _, st in node["givers"]] if many else [node.get("step") or node]

        def then(held, k):
            got = self.holdings.after(held or holdings.LIVE, steps[k], spots[k])
            return None if got is holdings.LIVE else got
        return then

    def look(self, nodes):
        if not self.holdings:
            return
        nodes = list(nodes)
        places = [n.get("givers") and [(st, sp) for sp, st in n["givers"]] or [(n.get("step") or n, n.get("spot"))]
                  for n in nodes]
        gives = self.holdings.giving(places)
        for k, n in enumerate(nodes):
            self.looked[id(n)] = n
            (self.gives.add if k in gives else self.gives.discard)(id(n))

    def after_node(self, held, node):
        then = self.then_of(node, node.get("spot"))
        return then(held, 0) if then else held


    def allowed(self, q, needed=False, have=()):
        return self.access_block(q, needed, have) or self.shut(q) or self.parked_out(q) or \
            self.solo_out(q) or (self.outgrown.get(q["id"]) or (None,))[0] or self.skipped.get(q["id"])

    def access_block(self, q, needed=False, have=()):
        return open_to(q, self.side, self.race, self.class_id, self.skills, in_log=q["id"] in self.log, cap=self.cap,
                       raids=self.raids, needed=needed, spells=self.spells) or \
            unavailable(q, self.done, self.log, self.level, self.by_id, have)

    def speed_eligible(self, q, needed=False):
        if self.access_block(q, needed):
            return False
        chain, _ = self._before(q, frozenset(), frozenset(), self.access_block)
        return chain is not None

    def parked_out(self, q):
        if not self.speed or q["id"] not in self.parked or q["id"] in self.speed.back:
            return None
        return self.speed.line("parked", {})

    def solo_out(self, q):
        if not self.speed or q["id"] in self.speed.back or self.hand_in_left(q):
            return None
        return self.speed.alone(q, self.level) or self.speed.too_rare(q)

    def spare(self, q):
        f = self.by_id.get(breadcrumb_to(q))
        if not f or q["id"] in self.log:
            return False
        if q["id"] in (f.get("preAll") or ()) or q["id"] == f.get("startsWith"):
            return False
        anys = f.get("preAny") or ()
        return q["id"] not in anys or any(p != q["id"] and (p in self.done or p in self.log) for p in anys)

    def startable(self, q):
        if q["id"] in self.log:
            return None
        if not self.handed_in_at(q):
            return NO_HAND_IN
        starts = q.get("start") or []
        if any(g.get("map") is not None for g in starts):
            return None
        if self.start_item(q) or self.joins(q):
            return None
        got, why = self.start_got(q)
        if got:
            return None
        items = [g for g in starts if g.get("item")]
        if items:
            return why or f"the quest starts from {items[0]['name']}, which you don't have"
        return "the giver of the quest isn't on any map"

    def start_got(self, q):
        if not self.start_from:
            return None, None
        if q["id"] not in self.start_ways:
            self.start_ways[q["id"]] = self.start_from(q)
        return self.start_ways[q["id"]]

    def handed_in_at(self, q):
        return self.ends_outside(q) or bool(self.dungeon_of and self.dungeon_of(q))

    def ends_outside(self, q):
        return any(e.get("map") is not None for e in q.get("end") or ()) or bool((self.pois.get(q["id"]) or {}).get("end"))

    def hand_in_left(self, q):
        return bool(self.log.get(q["id"])) and self.ends_outside(q)

    def shut(self, q):
        if self.hand_in_left(q):
            return None
        run = self.dungeon_of(q) if self.dungeon_of else None
        if run and run[0] in self.closed:
            return f"the quest is done inside {run[1]}, which isn't open yet"
        if run and run[0] in self.dungeons_out:
            return f"the quest is done inside {run[1]}, which you left out of this epic"
        if run and self.speed:
            return self.speed.line("dungeon", {"dungeon": run[1]})
        if self.shut_epic:
            return f"the quest is for {self.closed[self.shut_epic]}, which isn't open yet"
        return None

    def met_inside(self, q):
        starts = q.get("start") or []
        if q["id"] in self.log or not starts or not self.dungeon_of or any(g.get("map") is not None for g in starts):
            return None
        items = [g for g in starts if g.get("item")]
        if any(g["item"] in self.bags for g in items):
            return None
        run = self.dungeon_of(q)
        if run and (len(items) < len(starts) or self.found_in and any(self.found_in(g["item"], run) for g in items)):
            return run
        return None

    def joins(self, q):
        return bool(self.met_inside(q))

    def run_first(self, q):
        run = self.dungeon_of(q) if self.dungeon_of else None
        return run if run and run[0] not in self.runs and q["id"] in self.leads else None

    def nested_of(self, q):
        return self.run_first(q) if self.runs else None

    def runs_asked(self):
        plan, _ = self.closure()
        out = {}
        for q in plan.values():
            run = self.run_first(q)
            if run and run[0] not in out:
                out[run[0]] = {"key": run[0], "name": run[1], "quest": self.leads[q["id"]], "opener": q["name"]}
        return {"nested" if self.runs else "include": list(out.values())}

    def start_item(self, q):
        items = [g for g in q.get("start") or () if g.get("item")]
        mine = next((g for g in items if g["item"] in self.bags), None)
        if mine or not items or not self.found_in or not self.joins(q):
            return mine
        run = self.dungeon_of(q)
        return next((g for g in items if self.found_in(g["item"], run)), None)

    def closure(self):
        plan, later = self.taken()
        if self.members:
            plan, later = self.joined(plan, later)
        planreport.report(picked=plan, crumbs=self.passed)
        return plan, later

    def group(self):
        return [self] + self.members

    def joined(self, plan, later):
        self.who = {i: {self.member} for i in plan}
        for m in self.members:
            got, _ = m.taken()
            for i, q in got.items():
                plan.setdefault(i, q)
                self.who.setdefault(i, set()).add(m.member)
            for i, name in m.leads.items():
                self.leads.setdefault(i, name)
        return plan, [(q, why) for q, why in later if q["id"] not in plan]

    def who_of(self, n):
        if n.get("who"):
            return n["who"]
        quests = [*(n.get("works") or ()), *(n.get("quests") or ())]
        return set().union(*(self.who.get(q) or () for q in quests)) or {m.member for m in self.group()}

    def members_of(self, q):
        if not self.members:
            return [self]
        names = self.who.get(q["id"]) or {self.member}
        return [m for m in self.group() if m.member in names]

    def speed_versions(self, todo):
        groups = {}
        for i, qid in enumerate(todo):
            q = self.by_id.get(qid)
            if q and q.get("exclusive"):
                key = q["name"], frozenset([qid, *q["exclusive"]])
                groups.setdefault(key, []).append(i)
        leads = {self.by_id.get(qid, {}).get("breadcrumbFor") for qid in self.log}

        def rank(qid):
            places = (self.place([g])[0] for g in self.by_id[qid].get("start") or () if g.get("map") is not None)
            distance = min((plansteps.gap(self.anchor, p) for p in places if p), default=math.inf)
            return qid not in self.log, qid not in leads, distance

        for slots in groups.values():
            if len(slots) > 1:
                ordered = sorted((todo[i] for i in slots), key=rank)
                for i, qid in zip(slots, ordered):
                    todo[i] = qid

    def taken(self):
        plan, later, seen, wanted = {}, [], set(), set(self.wanted)
        self.leads = {}
        ties = {}
        self.spares = spares = []
        todo = list(self.wanted)
        if self.speed and self.anchor:
            self.speed_versions(todo)
        while todo:
            qid = todo.pop(0)
            if qid in seen:
                continue
            seen.add(qid)
            q = self.by_id.get(qid)
            if not q:
                continue
            if self.follow:
                todo += self.book.followups(qid)
            if qid in self.done:
                continue
            if qid not in self.log and taken_instead(q, self.done, self.log, plan) is not None:
                continue
            why = self.allowed(q) or self.startable(q)
            if not why and qid not in self.log and not in_band(q, self.band, self.band_level):
                why = f"the quest opens at level {opens_at(q)}, " + (
                    f"well above the {self.band_of}'s levels of {self.band[0]}-{self.band[1]}" if self.band
                    else f"well above your level of {self.band_level}")
            if not why and self.spare(q) and qid not in self.passed:
                spares.append(qid)
                continue
            chain, why2 = (None, None) if why else self.before(q, have=frozenset(plan))
            if chain:
                stuck = next((cq for cq in chain if self.startable(cq)), None)
                if stuck:
                    chain, why2 = None, first_needs(stuck["name"], self.startable(stuck))
            if why or chain is None:
                if not self.follow or qid in self.wanted:
                    later.append((q, why or why2))
                continue
            ahead = None
            for cq in reversed(chain + [q]):
                if cq["id"] in wanted:
                    ahead = cq
                elif ahead:
                    self.leads.setdefault(cq["id"], ahead["name"])
                    mine = ties.setdefault(ahead["id"], [])
                    if cq["id"] not in mine:
                        mine.insert(0, cq["id"])
            for cq in chain + [q]:
                plan.setdefault(cq["id"], cq)
        self.ties = {} if self.colours is None else \
            {i: before for i, before in ties.items() if not all(self.ticked(self.by_id[b], self.level) for b in before)}
        later = [(q, why) for q, why in later if q["id"] not in plan]
        listed, self.chained, known = {q["id"] for q, _ in later}, set(), {}
        gone = {b for _, before in self.outgrown.values() for b in before}
        for q, why in list(later):
            if NOT_YOURS.match(why):
                continue
            for cq in self.lead_up(q, known=known):
                if self.speed and not self.speed_eligible(cq, True):
                    continue
                if cq["id"] in plan or cq["id"] in listed or cq["id"] in self.done or cq["id"] in self.log or \
                        cq["id"] in gone or taken_instead(cq, self.done, self.log, plan) is not None:
                    continue
                listed.add(cq["id"])
                self.chained.add(cq["id"])
                later.append((cq, self.allowed(cq, True) or self.startable(cq) or leads_up(q["name"], why)))
        return plan, later

    def lead_ins(self, own):
        if self.zone is None:
            return []
        quests, own = self.book.quests, set(own)
        return self.thread_in([i for i in self.log if i in quests and i not in own
                               and self.book.leads_to(quests[i], self.zone)], own)

    def thread_in(self, ids, own=frozenset()):
        out, todo, quests = [], list(ids), self.book.quests
        while todo:
            qid = todo.pop(0)
            if qid in out:
                continue
            out.append(qid)
            todo += [f for f in self.book.followups(qid) if f in quests and f not in own and starts_in(quests[f], self.zone)]
        return out

    def chosen(self):
        return bool(self.speed) and self.speed.share is not None

    def crumbs_passed(self, route, plan):
        if not self.anchor or not route or self.chosen():
            return []
        have, own = frozenset(plan), set(self.wanted) | set(plan)
        spots = [n.get("spot") for n in route]
        runs = planunits.runs_at(spots)
        cands = set(self.spares)
        if self.zone is not None:
            cands |= {q["id"] for q in self.by_id.values() if q["id"] not in own and not q.get("targets")
                      and not starts_in(q, self.zone) and self.book.leads_to(q, self.zone)}
        crumbs, held = [], set()
        for i in sorted(cands):
            q = self.by_id.get(i)
            if not q or i in plan or i in self.done or i in self.log or \
                    taken_instead(q, self.done, self.log, plan) is not None or self.allowed(q, have=have) or \
                    self.startable(q) or not in_band(q, self.band, self.band_level):
                continue
            chain, _ = self.before(q, have=have)
            if chain is None or any(c["id"] not in plan for c in chain):
                continue
            if i in self.kept:
                held.add(i)
                continue
            givers = [p for p in (self.to_world(g["map"], g["x"], g["y"]) for g in q.get("start") or ()
                                  if g.get("map") is not None) if p]
            ends = [(g["map"], self.to_world(g["map"], g["x"], g["y"])) for g in q.get("end") or () if g.get("map") is not None]
            at = next((k for k, p in enumerate(spots) for _, e in ends
                       if planunits.apart(p, e) <= planunits.reach("giver", runs[k])), None)
            if at is None:
                at = next((k for k, n in enumerate(route) for m, _ in ends
                           if (n.get("step") or {}).get("map") == m and n.get("spot")), None)
            if givers and at is not None:
                crumbs.append((i, givers, at))
        if not crumbs:
            return self.thread_in(sorted(held), own)
        n, levels = len(route), self.levels(route)
        h = self.held_of(route)
        past = planunits.walked_past(spots + [g[0] for _, g, _ in crumbs], [-1] * (n + len(crumbs)),
                                     [None] * n + [g for _, g, _ in crumbs], runs + [runs[-1]] * len(crumbs),
                                     self.anchor, self.gap, every=True, ways=self.ways,
                                     held=h and h[:n] + [h[n]] * (len(crumbs) + 1))
        taken = {crumbs[m - n][0] for k, m, _, _, s in past
                 if s <= crumbs[m - n][2] and levels[k] >= offered_at(self.by_id[crumbs[m - n][0]])}
        taken |= {i for i, givers, at in crumbs if levels[at] >= offered_at(self.by_id[i]) and spots[at]
                  and any(planunits.apart(g, spots[at]) <= planunits.reach("giver", runs[at]) for g in givers)}
        return self.thread_in(sorted(taken | held), own)

    def lead_up(self, q, seen=frozenset(), known=None):
        known = {} if known is None else known
        if q["id"] in seen or q["id"] in self.log:
            return []
        if q["id"] in known:
            return known[q["id"]]
        seen, out = seen | {q["id"]}, []
        handed, choice, held = needs(q)
        for p in handed + ([held] if held and held not in self.log else []):
            if p not in self.done and p in self.by_id:
                out += self.lead_up(self.by_id[p], seen, known) + [self.by_id[p]]
        anys = [p for p in choice if p in self.by_id]
        if anys and not any(p in self.done for p in choice):
            out += min((self.lead_up(self.by_id[p], seen, known) + [self.by_id[p]] for p in anys),
                       key=lambda c: (bool(self.allowed(c[-1], True)), len(c)))
        known[q["id"]] = list({x["id"]: x for x in out}.values())
        return known[q["id"]]


    @staticmethod
    def pre_of(q):
        handed, choice, _ = needs(q)
        return handed + choice

    def pairs(self, plan):
        out = []
        for q in plan.values():
            i = q["id"]
            p = q.get("parent")
            if p and (p in plan or p in self.log):
                if p not in self.log:
                    out.append(((p, "P"), (i, "P")))
                if p in plan:
                    out.append(((i, "T"), (p, "T")))
            if q.get("until") in plan:
                out.append(((i, "P"), (q["until"], "T")))
            if q.get("disabledBy") in plan:
                out.append(((q["disabledBy"], "T"), (i, "P")))
            if q.get("breadcrumbFor") in plan:
                out.append(((i, "T"), (q["breadcrumbFor"], "P")))
        return out

    def short_handed(self, q):
        return group_work(q, self.mob_rank, self.guards_near) and (
            not self.members or len(self.group()) < (q.get("group") or 2))

    def late_quests(self, plan):
        late = {i for i, q in plan.items() if self.short_handed(q)}
        after = {i: set(self.pre_of(q)) for i, q in plan.items()}
        for a, b in self.links:
            after[b[0]].add(a[0])
        more = True
        while more:
            more = {i for i, before in after.items() if i not in late and before & late}
            late |= more
        return late


    def in_zone(self, step):
        m = (step or {}).get("map")
        if self.zone is None or m is None:
            return True
        if m not in self.zones_of:
            self.zones_of[m] = zone_holds(self.zone, m)
        return self.zones_of[m]

    def zone_of(self, n):
        return None if self.in_zone(n.get("step")) else n["step"]["map"]

    def waiting(self, plan, nodes):
        every = [n for q in plan for n in nodes.get(q, ())]
        out, own = {id(n): [] for n in every}, {}
        for q in plan:
            ns = nodes.get(q, ())
            for a in ns:
                out[id(a)] += [b for b in ns if KINDS.get(a["kind"], 3) < KINDS.get(b["kind"], 3)]
                for g in a.get("gets", ()):
                    if id(g) in out:
                        out[id(g)].append(a)
            own[(q, "P")] = next((n for n in ns if n["kind"] == "pickup"), None)
            own[(q, "T")] = next((n for n in ns if n["kind"] == "turnin"), None)
        opens = [(p, q) for q, quest in plan.items() for p in self.pre_of(quest)] \
            + [(p, f) for p in plan for f in self.book.followups(p)]
        for a, b in [((p, "T"), (q, "P")) for p, q in opens] + list(self.links):
            if own.get(a) and own.get(b):
                out[id(own[a])].append(own[b])
        return out

    def mark_far(self, plan, nodes):
        if self.zone is None:
            return
        after = self.waiting(plan, nodes)
        runs = {q for q in plan if any(n["kind"] == "dungeon" for n in nodes.get(q, ()))}
        goes = lambda n: n["kind"] in FAR_KINDS and not n.get("inside") and n.get("quest") not in runs
        home = [m for q in plan for m in nodes.get(q, ()) if self.in_zone(m.get("step"))]
        known = {}

        def stuck(n):
            k = id(n)
            if k not in known:
                known[k] = False
                known[k] = not goes(n) or any(stuck(m) for m in after[k])
            return known[k]

        def waited_on(n):
            seen, todo = set(), list(after[id(n)])
            while todo:
                m = todo.pop()
                if id(m) not in seen:
                    seen.add(id(m))
                    if self.in_zone(m.get("step")):
                        return True
                    todo += after.get(id(m), ())
            return False
        later = lambda n: [(m["quest"],) for m in home
                           if m["quest"] != n["quest"] or KINDS.get(m["kind"], 3) > KINDS.get(n["kind"], 3)]
        for q in plan:
            for n in nodes.get(q, ()):
                if not self.in_zone(n.get("step")) and not stuck(n) and not waited_on(n) \
                        and not carries_on(self.book, (n["quest"],), later(n)):
                    n["far"] = True
        for q in plan:
            work = [n for n in nodes.get(q, ()) if n["kind"] == "objective"]
            if not all(n.get("far") for n in work):
                for n in work:
                    n.pop("far", None)

    def far_fallback(self, pending, plan, nodes):
        if self.zone is None:
            return False
        ids = {q["id"] for q in pending if not any(n["kind"] == "dungeon" for n in nodes.get(q["id"], ()))}
        todo = [n for q in pending if q["id"] in ids and (self.misfits.get(q["id"]) or ("",))[0] == "order"
                for n in nodes.get(q["id"], ()) if not self.in_zone(n.get("step"))]
        if not todo:
            return False
        after, marked = self.waiting(plan, nodes), False
        while todo:
            n = todo.pop()
            if n.get("quest") in ids and n["kind"] in FAR_KINDS and not n.get("inside") and not n.get("far"):
                n["far"], n["early"], marked = True, "trip", True
                todo += after.get(id(n), ())
                if n["kind"] == "objective":
                    todo += [m for m in nodes.get(n["quest"], ()) if m["kind"] == "objective"]
        return marked

    @staticmethod
    def rank(n):
        return -1 if n.get("hand") else 2 if n.get("away") else 1 if n.get("late") else 0

    def held(self, rest, n, lo, hi, hold_late=False, passing=False):
        r = 0 if passing else self.rank(n)
        if r or (rest and rest[0].get("hand")):
            lo = max([lo] + [i + 1 for i, m in enumerate(rest) if self.rank(m) < r])
        if r < 2 and self.far_held:
            hi = min(hi, self.far_tail(rest))
        if r < 1 and hold_late:
            late = next((i for i, m in enumerate(rest) if self.rank(m) >= 1), None)
            if late is not None and all(self.rank(m) >= 1 for m in rest[late:]):
                hi = min(hi, late)
        return lo, hi

    def far_tail(self, rest):
        k = len(rest)
        while k and rest[k - 1].get("away"):
            k -= 1
        return k if not any(m.get("away") for m in rest[:k]) else len(rest)

    def still_xp(self, rest, n):
        q, levels = self.by_id[n["quest"]], self.levels(rest)
        return next((p - 1 for p in range(len(levels)) if self.greyed(q, levels[p])), len(rest))

    def greyed(self, q, level):
        return quest_xp(q, level, self.cap) < quest_xp(q, self.level_now(), self.cap)

    def put_off(self, route, q, n):
        need = prefers(n)
        if self.reach(route, need, len(route)) <= len(route) or self.soft and n.get("min"):
            self.deferred.append(n)
            return True
        self.unfit(route, q["id"])
        self.deferred = [m for m in self.deferred if m.get("quest") != q["id"]]
        return self.misfit(q, ("late", need))

    def place_far(self, route):
        todo, self.deferred, out = self.deferred, [], []
        placed = [n for n in route if n.get("far") and not self.put(n)]
        if placed and not self.feasible(route):
            route[:] = [n for n in route if not (n.get("far") and not self.put(n))]
            for n in placed:
                n.pop("away", None)
                n.pop("early", None)
            todo = placed + todo
        line = self.line_of(route)
        top = self.levels(route)[-1]
        for n in todo:
            self.hold_to(n, top)
        for trip in self.trips(todo):
            trip = [m for u in self.units(trip) for m in self.shortest_way(u)[0]]
            if self.far_nip(route, trip, line):
                continue
            zones = {self.zone_of(n) for n in trip} - {None}
            there = [n for n in route if not n.get("away") and self.zone_of(n) in zones]
            if len(zones) == 1 and there and self.far_before(route, trip, join=True):
                said = next((n["early"] for n in there if n.get("early")), None)
                for n in trip:
                    if said:
                        n["early"] = said
                continue
            if self.far_close(route, trip, line):
                for n in trip:
                    n["early"] = "pass"
                continue
            if self.far_at_end(route, trip):
                continue
            end = self.levels(route)[self.far_tail(route) if self.far_held else len(route)]
            gone = [n["quest"] for n in trip if n["kind"] == "turnin" and self.greyed(self.by_id[n["quest"]], end)]
            came = []
            if not self.far_before(route, trip):
                out += self.far_anywhere(route, trip)
            elif gone:
                came = self.far_mates(route, trip)
            for n in trip + came if gone else ():
                n["early"] = self.by_id[n["quest"] if n["quest"] in gone else gone[0]]["name"]
        return out

    def line_of(self, route):
        return leg_line([n for n in route if n["kind"] in FAR_KINDS], lambda n: self.in_zone(n.get("step")),
                        lambda n: n.get("spot"))

    def trips(self, steps):
        hop = director_rules.RUN["hop"].value
        root = list(range(len(steps)))

        def top(i):
            while root[i] != i:
                root[i] = root[root[i]]
                i = root[i]
            return i
        for i, a in enumerate(steps):
            for j in range(i):
                b = steps[j]
                if a.get("quest") is not None and a.get("quest") == b.get("quest") \
                        or planunits.apart(a.get("spot"), b.get("spot")) <= hop:
                    root[top(i)] = top(j)
        out, at = [], {}
        for i, s in enumerate(steps):
            r = top(i)
            if r not in at:
                at[r] = len(out)
                out.append([])
            out[at[r]].append(s)
        return out

    def place_one(self, route, unit, ok=None):
        w = self.unit_window(route, unit)
        if not w:
            return None
        ok = ok or (lambda i: True)
        if unit[0]["kind"] == "pickup":
            i = self.best_giver(route, unit[0], w[0], w[1], ok)
            return None if i is None else (i, unit)
        return self.unit_place(route, unit, w[0], w[1], ok)

    def far_at_end(self, route, trip):
        trial, givers = list(route), [(n, n["spot"], n["step"]) for n in trip if n["kind"] == "pickup"]
        for n in trip:
            n["away"] = True
        self.far_held, kept = True, set(self.faults(route))
        for u in self.units(trip):
            got = self.place_one(trial, u)
            if got is None:
                break
            trial[got[0]:got[0]] = got[1]
        else:
            if set(self.faults(trial)) <= kept and self.in_order(trial):
                route[:] = trial
                return True
        for n in trip:
            n.pop("away", None)
        for n, spot, step in givers:
            n["spot"], n["step"] = spot, step
        return False

    def far_before(self, route, trip, join=False):
        end = len(route)
        while end and (route[end - 1].get("late") or route[end - 1].get("away")):
            end -= 1
        inside, kept = self.timed_inside(route), set(self.faults(route))
        zones = {self.zone_of(n) for n in trip} - {None}
        joins = lambda p: any(0 <= q < len(route) and self.zone_of(route[q]) in zones for q in (p - 1, p))
        for p in [p for p in range(end, -1, -1) if joins(p)] + ([] if join else [
                p for p in range(end, -1, -1) if not joins(p) and not self.amid_far(route, p)]):
            trial = route[:p] + trip + route[p:]
            if p not in inside and set(self.faults(trial)) <= kept and self.in_order(trial):
                route[:] = trial
                return True
        return False

    def far_nip(self, route, trip, line):
        if line is None:
            return False
        trial, kept = list(route), set(self.faults(route))
        givers = [(n, n["spot"], n["step"]) for n in trip if n["kind"] == "pickup"]

        def left(n):
            k = next(i for i, m in enumerate(trial) if m is n)
            return next((m["spot"] for m in reversed(trial[:k]) if m.get("spot") and self.in_zone(m.get("step"))), None)
        for u in self.units(trip):
            got = self.place_one(trial, u)
            if got is None:
                break
            trial[got[0]:got[0]] = got[1]
        else:
            if all(planunits.apart(left(n), n.get("spot")) <= line for n in trip) and set(self.faults(trial)) <= kept \
                    and self.in_order(trial):
                route[:] = trial
                for n in trip:
                    n.pop("early", None)
                return True
        for n, spot, step in givers:
            n["spot"], n["step"] = spot, step
        return False

    def far_close(self, route, trip, line):
        spots = [n["spot"] for n in trip if n.get("spot")]
        if line is None or not spots:
            return False
        end = len(route)
        while end and (route[end - 1].get("late") or route[end - 1].get("away")):
            end -= 1
        inside, kept = self.timed_inside(route), set(self.faults(route))
        home = lambda p: 0 <= p < end and route[p].get("spot") and self.in_zone(route[p].get("step"))
        for p in range(end, 0, -1):
            if not home(p - 1) or p in inside or self.amid_far(route, p):
                continue
            b = route[p]["spot"] if home(p) else None
            if max(planunits.off_leg(s, route[p - 1]["spot"], b) for s in spots) > line:
                continue
            trial = route[:p] + trip + route[p:]
            if set(self.faults(trial)) <= kept and self.in_order(trial):
                route[:] = trial
                return True
        return False

    def far_mates(self, route, trip):
        zones = {self.zone_of(n) for n in trip} - {None}
        held = [n for n in route if n.get("away") and not self.put(n)]
        mine = lambda q: [n for n in route if n.get("quest") == q and self.zone_of(n) is not None]
        quests = {n["quest"] for n in held if self.zone_of(n) in zones}
        quests = {q for q in quests if all(self.zone_of(n) in zones for n in mine(q))}
        moving = [n for n in held if n["quest"] in quests]
        if not moving:
            return []
        kept, givers = set(self.faults(route)), [(n, n["spot"], n["step"]) for n in moving if n["kind"] == "pickup"]
        trial = [n for n in route if not any(n is m for m in moving)]
        for n in moving:
            n.pop("away")
        for u in self.units(moving):
            got = self.place_one(trial, u)
            if got is None:
                break
            trial[got[0]:got[0]] = got[1]
        else:
            if set(self.faults(trial)) <= kept and self.in_order(trial):
                route[:] = trial
                return moving
        for n in moving:
            n["away"] = True
        for n, spot, step in givers:
            n["spot"], n["step"] = spot, step
        return []

    def amid_far(self, route, p):
        return 0 < p < len(route) and not self.in_zone(route[p - 1].get("step")) and not self.in_zone(route[p].get("step"))

    def far_anywhere(self, route, trip):
        out = []
        for u in self.units(trip):
            n = u[0]
            if any(q["id"] == n.get("quest") for q in out):
                continue
            kept = set(self.faults(route))
            got = self.place_one(route, u, lambda k: set(self.faults(route[:k] + u + route[k:])) <= kept)
            if got is None:
                self.unfit(route, n["quest"])
                self.misfit(self.by_id[n["quest"]], ("order",))
                out.append(self.by_id[n["quest"]])
                continue
            route[got[0]:got[0]] = got[1]
        return out

    @staticmethod
    def unfit(route, qid):
        for m in route:
            if m.get("quest") == qid and m["kind"] != "dungeon":
                m.pop("before_far", None)
        route[:] = [m for m in route if m.get("quest") != qid or m["kind"] == "dungeon"]
        for m in route:
            if m["kind"] == "dungeon" and qid in (m.get("quests") or ()):
                m["quests"].remove(qid)
            if m["kind"] == "dungeon" and qid in (m.get("works") or {}):
                run_level(m, qid, None)

    def bounds(self, route, key):
        if not self.links:
            return 0, len(route)
        if len(route) >= 16 and native.available("placement_limits"):
            limits = native.call("placement_limits", route, key, self.links)
            if limits is not None:
                return limits
        at = {}
        for k, n in enumerate(route):
            kind = {"pickup": "P", "turnin": "T"}.get(n["kind"])
            if kind and n.get("quest") is not None:
                at[(n["quest"], kind)] = k
        lo, hi = 0, len(route)
        ends = {key, (key[0], "T")}
        for a, b in self.links:
            if b == key and a in at:
                lo = max(lo, at[a] + 1)
            if a in ends and b in at:
                hi = min(hi, at[b])
        return lo, hi


    def for_members(self, node, ms):
        if self.members:
            node["who"] = {m.member for m in ms}
        return node

    def quest_nodes(self, q):
        mine = self.members_of(q)
        pickers = [m for m in mine if q["id"] not in m.log]
        working = [m for m in mine if not m.log.get(q["id"])]
        nodes, near = [], None
        if pickers:
            at, who, item, source = self.pickup_source(q, pickers)
            text = source or stepwords.pickup(q["name"], who, self.thing(q.get("start")), item=item and item["name"])
            nodes.append(self.for_members({"kind": "pickup", "step": self.mapped(self.step(
                "pickup", q, text, at, npc=who, min=offered_at(q), face=self.face(self.giver(q.get("start"))),
                **self.giver_ids(q.get("start"))), q.get("start"))}, pickers))
            givers = self.pickup_givers(q)
            if len(givers) > 1:
                nodes[-1]["givers"] = givers
            if source is not None and at and self.speed and self.speed.stand:
                hold = speedplan.hold_from(self.speed.stand(at), self.speed.above_at)
                if hold > 1:
                    nodes[-1]["step"]["hold"] = hold
            near = at
        at_end, who_end = self.place(q.get("end"))
        marks = self.pois.get(q["id"]) or {}
        giver_at = None
        if marks.get("end") and (not at_end or math.hypot(at_end[1] - marks["end"][1], at_end[2] - marks["end"][2]) > TURNIN_FAR
                                 or at_end[0] != marks["end"][0]):
            giver_at, at_end = at_end and [round(v, 1) for v in at_end[:3]], marks["end"]
        near = near or at_end
        inside = self.dungeon_of(q) if self.dungeon_of else None
        target_of = {}

        def doing(t, outside=True):
            return [m for m in working if (m.wants_gets(q) if t.get("get") else outside and not m.left_out(q["id"], t))]

        def work(t, ms):
            s = self.objective_at(q, t, near, self.level_now(), loop=False)
            if not s:
                return None
            work_left = t
            if self.speed and len(ms) == 1:
                work_left = ms[0].outstanding(q["id"], t)
                if work_left is not t:
                    s["remaining"] = work_left["count"]
            kills = self.kills_of(work_left, s, len(ms))
            if kills and len(ms) > 1 and t["kind"] == "loot":
                s["planKills"] = kills[0]
            nodes.append(self.for_members({"kind": "objective", "step": s, "kills": kills, "min": self.suits(q, t)}, ms))
            return nodes[-1]
        if working and not inside:
            for t in q.get("targets", []):
                ms = doing(t)
                if ms and work(t, ms):
                    target_of[id(nodes[-1])] = t
        holders = [m for m in working if q["id"] in m.log]
        if holders and not inside and not any(n["kind"] == "objective" and not n["step"].get("get") for n in nodes):
            h = holders[0]
            mark = (h.pois.get(q["id"]) or {}).get("obj")
            words = [re.sub(r"^\s*\d+\s*/\s*\d+\s*|:\s*\d+\s*/\s*\d+\s*$", "", w or "").strip()
                     for w, finished, *_ in h.game_objectives.get(q["id"], ()) if not finished and "(optional)" not in (w or "").casefold()]
            if mark and words:
                on = ((h.pois.get(q["id"]) or {}).get("maps") or {}).get("obj")
                s = self.step("objective", q, stepwords.game_objective(q, words, quest_sentence), mark, target=words[0],
                              count=1, game=True, map=on)
                nodes.append(self.for_members({"kind": "objective", "step": s, "kills": None, "min": self.suits(q)},
                                              working))
        if inside and working:
            before = not any(m.met_inside(q) for m in mine)
            for t in q.get("targets", []):
                ms = doing(t, before and questitems.got_outside(t))
                if ms:
                    work(t, ms)
            nodes.append(self.for_members(run_level({"kind": "dungeon", "dungeon": inside, "works": {q["id"]: opens_at(q)}}),
                                          mine))
        nodes.append(self.for_members({"kind": "turnin", "step": self.mapped(self.step(
            "turnin", q, stepwords.turnin(q["name"], who_end, self.thing(q.get("end"))), at_end, npc=who_end,
            face=self.face(self.giver(q.get("end"))), giverAt=giver_at, **self.giver_ids(q.get("end"))), q.get("end"))},
            mine))
        if opens_at(q) > 1 and working and not any(n["kind"] in ("objective", "dungeon") for n in nodes):
            nodes[-1]["min"] = opens_at(q)
        gets = [n for n in nodes if n["kind"] == "objective" and n["step"].get("get")]
        summons = {id(n): set(target_of[id(n)]["summons"]) for n in nodes if (target_of.get(id(n)) or {}).get("summons")}
        summoned = lambda n: [u for u in nodes if summons.get(id(u), set()) & set((target_of.get(id(n)) or {}).get("mobs") or ())
                              and u is not n]
        before_run = [n for n in nodes if n["kind"] == "objective"]
        work = [n for n in nodes if n["kind"] == "objective"]
        top = max([n.get("min") or 0 for n in work], default=0)
        for n in work:
            if top:
                n["min"] = top
        for n in work:
            self.hold_work(n)
        for n in nodes:
            n["quest"] = q["id"]
            n["spot"] = spot_of(n.get("step")) if n["kind"] != "dungeon" else inside[2]
            if inside and n["spot"] is None and n["kind"] in ("pickup", "turnin"):
                n["inside"], n["spot"] = True, tuple(inside[2][:3]) if inside[2] else None
            first = (before_run if n["kind"] == "dungeon" else
                     gets if n["kind"] == "objective" and not n["step"].get("get") else []) + \
                (summoned(n) if n["kind"] == "objective" else [])
            if first:
                n["gets"] = first
        kinds = self.speed.kinds(q["id"]) if self.speed else None
        return nodes if kinds is None else [n for n in nodes if n["kind"] in kinds]

    def pickup_source(self, q, pickers):
        at, who = self.place(q.get("start"))
        item = next((g for g in (m.start_item(q) for m in pickers) if g), None) if at is None else None
        got = None if at is not None or item else self.start_got(q)[0]
        if got:
            at, text = self.start_place(q, got)
            return at, None, None, text
        return at, who, item, None

    def start_place(self, q, got):
        name = next(g["name"] for g in q.get("start") or () if g.get("item"))
        if "quest" in got:
            before = self.by_id.get(got["quest"]) or self.book.quests.get(got["quest"]) or {}
            return self.place(before.get("end"))[0], stepwords.pickup(q["name"], item=name)
        s = self.objective_at(q, got, None, loop=False)
        if not s or not s.get("at"):
            return None, stepwords.pickup(q["name"], item=name)
        return (s["inst"], *s["at"]), stepwords.pickup(q["name"], item=name, got=s["text"])

    def pickup_givers(self, q):
        out, seen = [], set()
        for g in q.get("start") or ():
            if g.get("map") is None or g.get("item"):
                continue
            at, who = self.place([g])
            if at is None or (at[:3], who) in seen:
                continue
            seen.add((at[:3], who))
            step = self.mapped(self.step("pickup", q, stepwords.pickup(q["name"], who, self.thing([g])), at, npc=who,
                                         min=offered_at(q), face=self.face(g), **self.giver_ids([g])), [g])
            out.append((spot_of(step), step))
        return out

    def marked(self, q):
        mark = (self.pois.get(q["id"]) or {}).get("obj")
        if not mark:
            return None, False
        targets = [t for t in q.get("targets", []) if not placed(t, q) and not self.left_out(q["id"], t)]

        def closest(t):
            return min((math.hypot(p[1] - mark[1], p[2] - mark[2]) for p in (self.to_world(*s) for s in t.get("spots") or ())
                        if p and p[0] == mark[0]), default=math.inf)
        return mark, any(not t.get("get") for t in targets) and all(closest(t) > OBJECTIVE_FAR for t in targets)

    def objective_at(self, q, t, near, level=None, loop=True):
        mark, wrong = (None, False) if t.get("get") or placed(t, q) or t.get("owned") else self.marked(q)
        areas = self.game_areas(q, t) if mark else []
        s = None if wrong else self.objective(q, t, mark or near, level, loop, areas, (self.pois.get(q["id"]) or {}).get("marks"))
        if s is None and (wrong or areas):
            at = next((a["at"] for a in areas if a.get("main")), mark)
            s = self.step("objective", q, stepwords.objective(q, t, quest_sentence), at, target=t["name"], count=t.get("count", 1),
                          objective=t["kind"], part=t.get("part"), game=True,
                          map=((self.pois.get(q["id"]) or {}).get("maps") or {}).get("obj"),
                          places=objective_places([], at[0], [], areas))
        return s

    def suits(self, q, t=None):
        level = max(opens_at(q), (fight_level(t, self.mob_level) or 0) if t else 0)
        return level if level > 1 else 0

    def hold_work(self, n):
        hold = self.work_hold(self.by_id[n["step"]["quest"]], n["step"]) if n["kind"] == "objective" else 0
        n["step"].pop("hold", None)
        if hold > 1:
            n["step"]["hold"] = hold

    def stand_spots(self, q):
        return [n.get("stand") or n["spot"] for n in self.speed_nodes(q) if not n.get("kills") and n.get("spot")]

    def work_hold(self, q, step=None):
        if not self.speed or self.hand_in_left(q):
            return 0
        return self.speed.takes_at(q, speedplan.stands_at(step))

    def game_areas(self, q, t):
        areas = (self.pois.get(q["id"]) or {}).get("areas") or []
        if not areas:
            return []
        targets = [u for u in q.get("targets", ()) if not u.get("get")]
        if len(targets) <= 1:
            return list(areas)
        others = [u for u in targets if u is not t]
        mine = set()
        for k, (words, *_) in enumerate(self.game_objectives.get(q["id"]) or (), 1):
            said = norm_words(words)
            fit = said_fit(said, t)
            if fit and not any(said_fit(said, u) > fit for u in others):
                mine.add(k)
        return [a for a in areas if a["obj"] == 0 or a["obj"] in mine]

    def left_out(self, qid, t):
        game = self.game_objectives.get(qid)
        if not game:
            return False
        q = self.book.quests.get(qid) or {}
        others = [u for u in q.get("targets", ()) if u != t and not u.get("get")]
        for words, finished, *_ in game:
            said = norm_words(words)
            fit = said_fit(said, t)
            if fit and not any(said_fit(said, u) > fit for u in others):
                return bool(finished) or "(optional)" in (words or "").casefold()
        return False

    def outstanding(self, qid, target):
        if qid not in self.log or target.get("get"):
            return target
        others = (self.book.quests.get(qid) or {}).get("targets") or ()
        for words, finished, *_ in self.game_objectives.get(qid, ()):
            match = re.search(r"(\d+)\s*/\s*(\d+)", words or "")
            if finished or not match:
                continue
            done, need = map(int, match.groups())
            if not 0 < done < need:
                continue
            said = norm_words(words)
            fit = said_fit(said, target)
            if fit and not any(said_fit(said, t) > fit for t in others if not t.get("get")):
                return dict(target, count=need - done)
        return target

    def begun(self, n):
        step, qid = n.get("step") or {}, n.get("quest")
        game = self.game_objectives.get(qid)
        if not game or not step.get("target"):
            return False
        me = {"text": step.get("text"), "name": step["target"]}
        q = self.book.quests.get(qid) or {}
        others = [u for u in q.get("targets", ()) if not u.get("get") and u.get("name") != step["target"]]
        for words, finished, *_ in game:
            said = norm_words(words)
            fit = said_fit(said, me)
            if fit and not any(said_fit(said, u) > fit for u in others):
                have = re.search(r"(\d+)\s*/\s*\d+", words or "")
                return not finished and have is not None and int(have.group(1)) > 0
        return False

    def kills_of(self, t, s=None, each=1):
        mobs = (s or {}).get("mobs") or t.get("mobs")
        if t["kind"] not in ("kill", "loot") or not mobs or not self.mob_level or (s or {}).get("inst") in self.inside:
            return None
        levels = [lv for lv in (self.mob_level(m) for m in mobs) if lv]
        if not levels:
            return None
        need = self.drop_need(t, s)
        kills = objective_kills(t["kind"], t.get("count"), need and need[3]) * (each if t["kind"] == "loot" else 1)
        return kills, sum(levels) / len(levels), tuple(mobs), need

    def drop_need(self, t, s=None):
        return self.speed.drop_need(t, (s or {}).get("mobs") or t.get("mobs")) if self.speed else None

    def camps_along(self, route, extra=()):
        objs = [k for k, n in enumerate(route) if n["kind"] == "objective" and n.get("kills")]
        held = {}
        for k, n in enumerate(route):
            if n["kind"] == "pickup":
                held.setdefault(n.get("quest"), k)

        def together(i, j):
            if i >= len(objs) or j >= len(objs):
                return True
            q, at = route[objs[j]]["quest"], objs[i]
            return q in self.log or q == route[at]["quest"] or held.get(q, at) < at
        keys = speedplan.camps([(route[k]["quest"], route[k]["kills"][2]) for k in objs] +
                               [(q, got[2]) for q, got in extra], together)
        out = [None] * len(route)
        for k, c in zip(objs, keys):
            out[k] = c
        return out + keys[len(objs):]

    def kills_along(self, route):
        got = [n.get("kills") for n in route]
        if not self.speed:
            return got
        members = {}
        for k, c in enumerate(self.camps_along(route)):
            if c is not None:
                members.setdefault(c, []).append(k)
        for ks in members.values():
            if len(ks) > 1:
                for k, share in zip(ks, speedplan.split([(route[k]["quest"], got[k][0]) for k in ks])):
                    got[k] = (share, *got[k][1:])
        return got


    def levels(self, route):
        return self.xp_walk(route)[0]

    def xp_walk(self, route):
        if not self.members:
            return self.walk_of(route)
        group = self.group()
        walks = [m.walk_of(route, kill_share(m.level, [p.level for p in group if p is not m])) for m in group]
        low = [min(range(len(walks)), key=lambda w: walks[w][0][k]) for k in range(len(route) + 1)]
        return ([walks[w][0][k] for k, w in enumerate(low)], [walks[w][1][k] for k, w in enumerate(low)],
                [walks[w][2][k] for k, w in enumerate(low[:-1])])

    def walk_of(self, route, party=1.0):
        level, xp, rested, out, need, gains = self.level, self.xp_now, self.rested, [], [], []
        kills = self.kills_along(route)
        for k, n in enumerate(route):
            out.append(level)
            need.append((self.xp_to_next.get(level) - xp) if level < self.cap and self.xp_to_next.get(level) is not None
                        else math.inf)
            if n["kind"] == "grind":
                to = min(n["to"], self.cap)
                ground = 0
                if to > level:
                    ground = sum(self.xp_to_next.get(lv) or 0 for lv in range(level, to)) - xp
                    level, xp, rested = to, 0, rested - min(rested, max(0, ground) / 2)
                gains.append(max(0, ground))
                continue
            gain = 0
            if n["kind"] == "turnin":
                if self.member in (n.get("who") or {self.member}):
                    gain = quest_xp(self.by_id[n["quest"]], level, self.cap)
            elif kills[k] and self.kill_xp:
                count, mob = kills[k][:2]
                gain = count * self.kill_xp(level, mob) * party
                more = min(gain, rested)
                gain, rested = gain + more, rested - more
            gains.append(gain)
            xp += gain
            while level < self.cap and self.xp_to_next.get(level) is not None and xp >= self.xp_to_next[level]:
                xp -= self.xp_to_next[level]
                level += 1
        out.append(level)
        need.append((self.xp_to_next.get(level) - xp) if level < self.cap and self.xp_to_next.get(level) is not None
                    else math.inf)
        return out, need, gains

    def reach(self, route, need, lo):
        if not need or need <= self.level_now():
            return lo
        levels = self.levels(route)
        return next((i for i in range(lo, len(route) + 1) if levels[i] >= need), len(route) + 1)

    def lowest(self):
        return min(self.group(), key=lambda m: m.level or 1) if self.members else self

    def level_now(self):
        return self.lowest().level

    def suited(self, route, n, lo, hi):
        need = prefers(n) if n.get("min") else 0
        if not need or need <= self.level_now():
            return lo
        levels = self.levels(route)
        hi = min(hi, len(route))
        at = next((i for i in range(lo, hi + 1) if levels[i] >= need), None)
        if at is not None or not self.soft or lo > hi:
            return hi + 1 if at is None else at
        at = next(i for i in range(lo, hi + 1) if levels[i] >= levels[hi])
        if game_level(n) > levels[at]:
            return hi + 1
        self.hold_to(n, levels[at])
        return at

    def ticked(self, q, level):
        low = self.lowest()
        return self.colours is None or colour(q, level, low.trivial if level == low.level else None) in self.colours

    def open_at(self, q, level):
        return level <= (q.get("maxLevel") or self.cap) and (q["id"] not in self.held_in or self.ticked(q, level))

    @staticmethod
    def hold_to(n, level):
        if n.get("works"):
            for q in n["works"]:
                n["works"][q] = min(n["works"][q], level)
            run_level(n)
        elif n.get("min"):
            n["min"] = min(n["min"], level)


    def skill_short(self, q):
        need = q.get("skillTo")
        return (need[0], need[1]) if need and all(m.skills.get(need[0], 0) < need[1] for m in self.members_of(q)) else None

    def skill_said(self, q):
        short = self.skill_short(q)
        return short and say("both.step-why.skill", {"skill": self.book.skills.get(short[0]), "rank": short[1]})


    def cost(self, route, i, spot, node=None, unit=None):
        placed = [m for m in unit or () if m.get("spot")]
        if len(placed) > 1:
            inner = sum(self.gap(a["spot"], b["spot"]) for a, b in zip(placed, placed[1:]))
            return plansteps.added(route, i, placed[0]["spot"], self.anchor, node_spot, self.gap, self.held_of(route),
                                   self.unit_then([unit]), out=placed[-1]["spot"]) + inner
        if spot is None:
            return 0.0
        return plansteps.added(route, i, spot, self.anchor, node_spot, self.gap, self.held_of(route),
                               self.then_of(node, spot))

    def unit_then(self, ways):
        if not self.holdings:
            return None

        def then(h, k):
            for m in ways[k]:
                h = self.after_node(h, m)
            return h
        return then

    def timed(self, qid):
        return bool((self.by_id.get(qid) or {}).get("limit"))

    def starts_work(self, qid):
        return bool((self.by_id.get(qid) or {}).get("acceptStarts"))

    def together(self, qid):
        if not self.starts_work(qid):
            return ()
        if self.timed(qid):
            return ("pickup", "objective", "turnin")
        kinds = {n["kind"] for n in self.nodes.get(qid) or ()}
        if "pickup" not in kinds or "dungeon" in kinds:
            return ()
        return ("pickup", "objective") if "objective" in kinds else ("pickup", "turnin")

    def bound(self, n):
        return n.get("quest") is not None and n["kind"] in self.together(n["quest"])

    def timed_inside(self, route, node=None):
        out, first, last = set(), {}, {}
        met = not (node is not None and (node.get("inside") or node.get("kind") == "dungeon"))
        for k, m in enumerate(route):
            q = m.get("quest")
            if q is not None and m["kind"] in ("pickup", "objective", "turnin") and self.bound(m):
                first.setdefault(q, k)
                last[q] = k
            if met and k + 1 < len(route) and m.get("inside") and m["kind"] in ("pickup", "turnin"):
                out.add(k + 1)
        for q, k in last.items():
            out.update(range(first[q] + 1, k + 1))
        return out

    def best_place(self, route, spot, lo, hi, ok=None, node=None, placing=None):
        allowed = self.allowed_at(route, node, ok, node if node is not None else placing)
        if spot is None:
            return next((i for i in range(lo, hi + 1) if allowed(i)), None)
        best = plansteps.cheapest(route, [spot], lo, hi, self.anchor, node_spot, self.gap, allowed, self.held_of(route),
                                  self.then_of(placing if placing is not None else node, spot))
        return best[1] if best else None

    def allowed_at(self, route, node, ok=None, step=None):
        inside = self.timed_inside(route, node)
        step = node if step is None else step
        together = plansteps.work_places(route, step) if step is not None else (lambda i: True)
        return lambda i, _=0: not ((ok and not ok(i)) or i in inside) and together(i)


    @staticmethod
    def unit(route, n):
        if n.get("kind") != "objective" or n.get("quest") is None:
            return [n]
        return [m for m in route if m.get("kind") == "objective" and m.get("quest") == n["quest"]]

    @staticmethod
    def units(nodes):
        out, at = [], {}
        for n in nodes:
            q = n.get("quest") if n.get("kind") == "objective" else None
            if q is not None and q in at:
                out[at[q]].append(n)
                continue
            if q is not None:
                at[q] = len(out)
            out.append([n])
        return out

    def shortest_way(self, unit):
        if len(unit) < 2:
            return [list(unit)]
        key = tuple((id(m), m.get("spot")) for m in unit)
        if key in self.ways_of:
            return self.ways_of[key]
        needs = {id(m): {id(g) for g in m.get("gets", ()) if any(g is u for u in unit)} for m in unit}

        def fits(order):
            seen = set()
            for m in order:
                if not needs[id(m)] <= seen:
                    return False
                seen.add(id(m))
            return True

        def walk(order):
            pts = [m["spot"] for m in order if m.get("spot")]
            return sum(self.gap(a, b) for a, b in zip(pts, pts[1:]))
        if len(unit) <= UNIT_MOST:
            best = None
            if len(unit) >= 4 and not any(needs.values()) and all(m.get("spot") for m in unit) \
                    and native.available("shortest_tour"):
                best = _shortest_tour(unit, self.gap)
            if best is None or native.MODE == "check":
                ref = min((list(p) for p in itertools.permutations(unit) if fits(p)), key=walk)
                if best is not None and any(a is not b for a, b in zip(best, ref, strict=True)):
                    raise AssertionError("Objective tours differ")
                best = ref
        else:
            best, left = [unit[0]], list(unit[1:])
            while left:
                free = [m for m in left if needs[id(m)] <= {id(b) for b in best}] or left
                at = next((m["spot"] for m in reversed(best) if m.get("spot")), None)
                best.append(min(free, key=lambda m: self.gap(at, m["spot"]) if at and m.get("spot") else 0.0))
                left.remove(best[-1])
        back = best[::-1]
        self.ways_of[key] = [best] + ([back] if fits(back) else [])
        return self.ways_of[key]

    def unit_window(self, route, unit, hold_late=False, passing=False, prefer=True):
        lo, hi = 0, len(route)
        for m in unit:
            w = self.window_of(route, m, hold_late, passing, prefer)
            if not w:
                return None
            lo, hi = max(lo, w[0]), min(hi, w[1])
        return (lo, hi) if lo <= hi else None

    def unit_place(self, route, unit, lo, hi, ok=None):
        if len(unit) == 1:
            i = self.best_place(route, unit[0].get("spot"), lo, hi, ok, node=unit[0])
            return None if i is None else (i, list(unit))
        ways = self.shortest_way(unit)
        allowed = self.allowed_at(route, unit[0], ok)
        placed = [[m for m in w if m.get("spot")] for w in ways]
        if not placed[0]:
            i = next((i for i in range(lo, hi + 1) if allowed(i)), None)
            return None if i is None else (i, ways[0])
        inner = [sum(self.gap(a["spot"], b["spot"]) for a, b in zip(w, w[1:])) for w in placed]
        best = plansteps.cheapest(route, [w[0]["spot"] for w in placed], lo, hi, self.anchor, node_spot, self.gap, allowed,
                                  self.held_of(route), self.unit_then(ways), outs=[w[-1]["spot"] for w in placed],
                                  inner=inner)
        return None if best is None else (best[1], ways[best[2]])

    def best_giver(self, route, pick, lo, hi, ok):
        if not pick.get("givers"):
            return self.best_place(route, pick["spot"], lo, hi, ok, pick)
        inside = self.timed_inside(route, pick)
        allowed = lambda i, _=0: ok(i) and i not in inside
        best = plansteps.cheapest(route, [s for s, _ in pick["givers"]], lo, hi, self.anchor, node_spot, self.gap, allowed,
                                  self.held_of(route), self.then_of(pick))
        if not best:
            return None
        pick["spot"], pick["step"] = pick["givers"][best[2]]
        return best[1]

    def fit_quest(self, route, q, nodes, lo):
        short = self.skill_short(q)
        if short:
            return self.misfit(q, ("skill", *short))
        unit = self.together(q["id"])
        if unit and not any(n["kind"] == "dungeon" for n in nodes):
            last = self.fit_timed(route, q, nodes, lo)
            return last is not None and ("turnin" in unit or self.fit_turnin(route, q, nodes, last))
        run = self.shared_run(route, nodes)
        levels = self.levels(route)
        at = lo
        pick = next((n for n in nodes if n["kind"] == "pickup"), None)
        if pick is not None and pick.get("far"):
            if not self.put_off(route, q, pick):
                return False
            pick = None
        end = lambda: self.order_end(route)
        stop = lambda frm: self.grind_after(route, frm)
        top = q.get("maxLevel") or self.cap
        if pick:
            need = game_level(pick)
            plo, phi = self.bounds(route, (q["id"], "P"))
            if run:
                held = self.handed_in(route, run)
                if max(lo, plo) > held:
                    first = max(lo, plo)
                    own = self.needs_run_first(q, route, run)
                    moved = None if own else self.hold_later(route, run, first)
                    if moved is not None:
                        lo = plo = first - moved
                    elif not own and self.pull_earlier(route, q, run):
                        lo = max([i + 1 for i, m in enumerate(route) if m["kind"] == "turnin" and m["quest"] in self.pre_of(q)],
                                 default=0)
                        plo = self.bounds(route, (q["id"], "P"))[0]
                    else:
                        return self.own_run(route, q, run, first)
                    phi = self.bounds(route, (q["id"], "P"))[1]
                    held, levels = self.handed_in(route, run), self.levels(route)
                phi = min(phi, held)
            phi = min(phi, end())
            roomy, leveled = self.room_from(route), lambda i: need <= levels[i] and self.open_at(q, levels[i])
            i = self.best_giver(route, pick, max(lo, plo), phi, lambda i: leveled(i) and roomy[i])
            if i is None and run:
                i = self.grind_to(route, q, pick, max(lo, plo), phi)
            if i is None:
                full = self.best_giver(route, pick, max(lo, plo), phi, leveled) is not None
                return self.misfit(q, ("log",) if full else self.level_stop(levels, max(lo, plo), phi, need, top))
            route.insert(i, pick)
            at = i + 1
        last = at
        tlo, thi = self.bounds(route, (q["id"], "T"))
        after_gets = lambda n, frm: max([frm] + [k + 1 for k, m in enumerate(route) if any(m is g for g in n.get("gets", ()))])
        for_run = [g for n in nodes if n["kind"] == "dungeon" for g in n.get("gets", ())] if run else []
        work = [n for n in nodes if n["kind"] == "objective"]
        for n in work:
            if n.get("far") and not self.put_off(route, q, n):
                return False
        work = [n for n in work if not n.get("far")]
        if work:
            held = self.handed_in(route, run) if any(n is g for n in work for g in for_run) else len(route)
            ready = self.suited(route, work[0], at, min(end(), thi, held))
            for n in work[1:]:
                self.hold_to(n, work[0].get("min") or 0)
            got = self.unit_place(route, work, ready, min(stop(ready), thi, held))
            if got is None:
                self.unfit(route, q["id"])
                return self.misfit(q, ("order",))
            i, work = got
            route[i:i] = work
            last = last + len(work) if i < last else i + len(work)
            thi += len(work) if i <= thi else 0
        for n in nodes:
            if n["kind"] == "dungeon":
                if run:
                    i = next(k for k, m in enumerate(route) if m is run)
                    later = self.suited(route, n, i, self.handed_in(route, run)) > i
                    if pick and i < at and not pick.get("inside") or i < after_gets(n, 0) or later:
                        was = i
                        del route[i]
                        at, last = at - (i < at), last - (i < last)
                        low, held = after_gets(n, at), self.handed_in(route, run)
                        low = max(low, self.suited(route, n, 0, held))
                        run_level(run, q["id"], prefers(n))
                        i = self.best_place(route, run["spot"], low, min(stop(low), held), node=run)
                        if i is None:
                            route.insert(was, run)
                            self.unfit(route, q["id"])
                            return self.misfit(q, ("order",))
                        route.insert(i, run)
                    run_level(run, q["id"], prefers(n))
                    run["quests"].append(q["id"])
                    run["gets"] = run.get("gets", []) + n.get("gets", [])
                    last = max(last, i + 1)
                else:
                    low = max(after_gets(n, at), self.suited(route, n, at, end()))
                    i = self.best_place(route, n["spot"], low, stop(low), node=n)
                    if i is None:
                        self.unfit(route, q["id"])
                        return self.misfit(q, ("order",))
                    route.insert(i, n)
                    n.setdefault("quests", []).append(q["id"])
                    last = max(last, i + 1)
        return self.fit_turnin(route, q, nodes, last)

    def order_end(self, route):
        return self.far_tail(route) if self.far_held else len(route)

    def grind_after(self, route, frm):
        end = self.order_end(route)
        return next((k for k in range(frm, end) if route[k]["kind"] == "grind"), end)

    def fit_turnin(self, route, q, nodes, last):
        turn = next((n for n in nodes if n["kind"] == "turnin"), None)
        if turn is None:
            return True
        if turn.get("far"):
            return self.put_off(route, q, turn)
        tlo, thi = self.bounds(route, (q["id"], "T"))
        ready = self.suited(route, turn, last, min(self.order_end(route), thi))
        i = self.best_place(route, turn["spot"], max(ready, tlo), min(self.grind_after(route, ready), thi), node=turn)
        if i is None:
            self.unfit(route, q["id"])
            return self.misfit(q, ("order",))
        route.insert(i, turn)
        return True

    def misfit(self, q, why):
        self.misfits[q["id"]] = why
        return False

    @staticmethod
    def level_stop(levels, lo, hi, need, top):
        there = levels[lo:hi + 1]
        return ("past", top) if there and min(there) > top else ("late", need)

    @staticmethod
    def shared_run(route, nodes):
        n = next((n for n in nodes if n["kind"] == "dungeon"), None)
        return n and next((m for m in route if m["kind"] == "dungeon" and m["dungeon"][0] == n["dungeon"][0]), None)

    @staticmethod
    def handed_in(route, run):
        return next((k for k, m in enumerate(route) if m["kind"] == "turnin" and m["quest"] in run["quests"]
                     and not m.get("inside")), len(route))

    def own_run(self, route, q, run, first):
        chain = self.chain_of(q)
        turned = [m for m in route[:first] if m["kind"] == "turnin" and m["quest"] in run["quests"] and not m.get("inside")]
        late = [m for m in route[self.handed_in(route, run):first] if m["kind"] == "turnin" and m["quest"] in chain
                and m["quest"] in self.late]
        said = lambda ms: names([self.by_id[m["quest"]]["name"] for m in ms])
        mine = [m for m in turned if m["quest"] in chain]
        if mine or not late:
            self.held_back[q["id"]] = own_run_why(said(mine or turned))
        else:
            self.held_back[q["id"]] = (f"you need {said(late)} first, which this plan leaves till last with the group "
                                       "quests, so the quest needs a dungeon run of its own")
        return False

    def chain_of(self, q):
        todo, seen = list(self.pre_of(q)) + [a[0] for a, b in self.links if b == (q["id"], "P")], set()
        while todo:
            p = todo.pop()
            if p in seen:
                continue
            seen.add(p)
            todo += (self.pre_of(self.by_id[p]) if p in self.by_id else []) + [a[0] for a, b in self.links if b == (p, "P")]
        return seen

    def needs_run_first(self, q, route, run):
        outside = {m["quest"] for m in route if m["kind"] == "turnin" and m["quest"] in run["quests"] and not m.get("inside")}
        return bool(outside & self.chain_of(q))

    def hold_later(self, route, run, first):
        moving = [m for m in route[:first] if m["kind"] == "turnin" and m["quest"] in run["quests"] and not m.get("inside")]
        after = route[first - 1]
        trial = [m for m in route if not any(m is x for x in moving)]
        for m in moving:
            lo = next(k for k, x in enumerate(trial) if x is after) + 1
            follow = set(self.book.followups(m["quest"]))
            hi = min([k for k, x in enumerate(trial) if x["kind"] == "pickup" and x["quest"] in follow]
                     + [k for k in range(lo, len(trial)) if trial[k]["kind"] == "grind"], default=len(trial))
            rlo, rhi = self.bounds(trial, (m["quest"], "T"))
            i = self.best_place(trial, m["spot"], max(lo, rlo), min(hi, rhi), node=m)
            if i is None:
                return None
            trial.insert(i, m)
        if not self.feasible(trial):
            return None
        route[:] = trial
        return len(moving)

    def pull_earlier(self, route, q, run):
        held = self.handed_in(route, run)
        before_pickup = lambda x: self.pre_of(self.by_id[x]) + [a[0] for a, b in self.links if b == (x, "P")]
        turned = lambda r, x: next((k for k, m in enumerate(r) if m["kind"] == "turnin" and m["quest"] == x), None)
        moving, todo = set(), before_pickup(q["id"]) if q["id"] in self.by_id else []
        while todo:
            p = todo.pop()
            t = turned(route, p)
            if p in moving or t is None or t < held:
                continue
            if p in run["quests"] or p in self.late or self.together(p) or \
                    any(m["kind"] == "dungeon" and p in (m.get("quests") or ()) for m in route):
                return False
            moving.add(p)
            if any(m["kind"] == "pickup" and m["quest"] == p for m in route[held:]):
                todo += before_pickup(p)
        if not moving:
            return False
        pulled = [m for m in route[held:] if m.get("quest") in moving]
        trial = route[:held] + [m for m in route[held:] if m.get("quest") not in moving]
        for m in pulled:
            own = [k for k, x in enumerate(trial) if x.get("quest") == m["quest"]]
            if m["kind"] == "pickup":
                lo = max([k + 1 for k, x in enumerate(trial) if x["kind"] == "turnin"
                          and x["quest"] in self.pre_of(self.by_id[m["quest"]])], default=0)
            else:
                lo = max([k + 1 for k in own] + [k + 1 for k, x in enumerate(trial) if any(x is g for g in m.get("gets", ()))],
                         default=0)
            rlo, rhi = self.bounds(trial, (m["quest"], {"pickup": "P", "turnin": "T"}.get(m["kind"], "T")))
            lo = max(lo, rlo if m["kind"] != "objective" else lo)
            hi = min(rhi, self.handed_in(trial, run),
                     next((k for k in range(lo, len(trial)) if trial[k]["kind"] == "grind"), len(trial)))
            i = self.best_place(trial, m["spot"], lo, hi, node=m)
            if i is None:
                return False
            trial.insert(i, m)
        first = max([k + 1 for k, x in enumerate(trial) if x["kind"] == "turnin" and x["quest"] in self.pre_of(q)]
                    + [self.bounds(trial, (q["id"], "P"))[0]])
        if first > self.handed_in(trial, run) or not self.feasible(trial):
            return False
        route[:] = trial
        return True

    def grind_to(self, route, q, node, lo, hi, to=None):
        to = to or (game_level(node) if node else offered_at(q))
        if to > self.cap:
            return None
        grind = {"kind": "grind", "to": to, "spot": None, "quest": None}
        i = self.best_place(route, node["spot"], lo, hi, lambda i: self.feasible(route[:i] + [grind, node] + route[i:]),
                            placing=node)
        if i is None:
            return None
        route.insert(i, grind)
        return i + 1

    def fit_timed(self, route, q, nodes, lo):
        pick = next((n for n in nodes if n["kind"] == "pickup"), None)
        rest = [n for n in nodes if n["kind"] == "objective"]
        run, near = [], pick["spot"] if pick else self.anchor
        while rest:
            free = [m for m in rest if not any(g is r for g in m.get("gets", ()) for r in rest)]
            n = min(free, key=lambda m: self.gap(near, m["spot"]) if m["spot"] else 0.0)
            rest.remove(n)
            run.append(n)
            near = n["spot"] or near
        if "turnin" in self.together(q["id"]):
            run.append(next(n for n in nodes if n["kind"] == "turnin"))
        levels, top = self.levels(route), q.get("maxLevel") or self.cap
        need = max(game_level(pick) if pick else 0, min(prefers_for(run), levels[-1]) if self.soft else prefers_for(run))
        for n in run:
            self.hold_to(n, need)
        work = next((n for n in run if n["kind"] == "objective"), None)
        together = plansteps.work_places(route, work) if work else (lambda i: True)
        if not pick:
            i = next((i for i in range(self.reach(route, need, 0), len(route) + 1) if together(i)), len(route) + 1)
            if i > len(route):
                self.misfit(q, ("late", need))
                return None
            route[i:i] = run
            return i + len(run)
        load, room = self.log_load(route), self.log_room()
        inside = self.timed_inside(route, pick)
        prev, nxt = self.sides(route)
        steps, places = [pick] + run, []
        held = self.held_of(route)
        for i in range(lo, len(route) + 1):
            if not (need <= levels[i] and self.open_at(q, levels[i])) or i in inside or load[i] >= room or not together(i):
                continue
            walk, at = 0.0, prev[i]
            h0 = h = plansteps.held_at(held, i)
            for n in steps:
                if n["spot"]:
                    walk, at = walk + plansteps.leg(self.gap, at, n["spot"], h), n["spot"]
                h = self.after_node(h, n)
            places.append((walk + (plansteps.leg(self.gap, at, nxt[i], h) - plansteps.leg(self.gap, prev[i], nxt[i], h0)
                                   if nxt[i] else 0.0), i))
        tail = self.order_end(route) if any(n.get("far") for n in steps) else None
        if tail is not None:
            gives = [p for p in places if not self.greyed(q, levels[p[1]]) and not self.amid_far(route, p[1])]
            places = sorted(p for p in gives if p[1] >= tail) or sorted((p for p in gives if p[1] < tail), key=lambda p: -p[1])
        over, clock = [], q["limit"] if self.timed(q["id"]) else None
        for _, i in places if tail is not None else sorted(places):
            took = self.clock_s(steps, levels[i]) if clock else None
            if took is None or took <= clock:
                route[i:i] = steps
                for n in steps if tail is not None else ():
                    if i >= tail:
                        n["away"] = self.far_held = True
                    elif self.greyed(q, levels[tail]):
                        n["early"] = q["name"]
                return i + len(steps)
            over.append(took)
        self.misfit(q, ("clock", clock, min(over)) if over else self.level_stop(levels, lo, len(route), need, top))
        return None

    def sides(self, route):
        prev, nxt = [self.anchor], [None] * (len(route) + 1)
        for m in route:
            prev.append(m.get("spot") or prev[-1])
        for k in range(len(route) - 1, -1, -1):
            nxt[k] = route[k].get("spot") or nxt[k + 1]
        return prev, nxt

    def clock_s(self, window, level=None):
        if self.seconds:
            return sum(self.seconds([m["step"] for m in window if m.get("step")], window[0]["spot"], level)[1:])
        at, walked = window[0]["spot"], 0.0
        for m in window[1:]:
            if m.get("spot"):
                walked, at = walked + self.gap(at, m["spot"]), m["spot"]
        return walked / RUN

    def window(self, route, k, hold_late=False):
        return self.window_of(route[:k] + route[k + 1:], route[k], hold_late)

    def put(self, n):
        if n["kind"] == "stop":
            return False
        return n["kind"] not in ("pickup", "objective", "turnin") or self.bound(n) or bool(n.get("inside")) \
            or bool(n.get("hand"))

    def window_of(self, rest, n, hold_late=False, passing=False, prefer=True):
        if n["kind"] == "stop":
            return 0, len(rest)
        if self.put(n):
            return None
        q = self.by_id[n["quest"]]
        own = [i for i, m in enumerate(rest) if m.get("quest") == n["quest"] or n["quest"] in (m.get("quests") or ())]
        pre = set(self.pre_of(q))
        lo, hi = 0, len(rest)
        if n["kind"] == "pickup":
            lo = max([i + 1 for i, m in enumerate(rest) if m["kind"] == "turnin" and m["quest"] in pre], default=0)
            hi = min([i for i in own], default=len(rest))
        elif n["kind"] == "objective":
            lo = max([i + 1 for i in own if rest[i]["kind"] == "pickup" or any(rest[i] is g for g in n.get("gets", ()))],
                     default=0)
            hi = min([i for i in own if rest[i]["kind"] == "turnin" or any(n is g for g in rest[i].get("gets", ()))],
                     default=len(rest))
        else:
            lo = max([i + 1 for i in own], default=0)
            after = set(self.book.followups(n["quest"]))
            hi = min([i for i, m in enumerate(rest) if m["kind"] == "pickup" and m["quest"] in after], default=len(rest))
        if n["kind"] != "pickup":
            lo = self.reach(rest, prefers(n), lo) if prefer else lo
            if not n.get("far"):
                hi = min(hi, next((i for i in range(lo, len(rest)) if rest[i]["kind"] == "grind"), len(rest)))
        rlo, rhi = self.bounds(rest, (n["quest"], {"pickup": "P", "turnin": "T"}.get(n["kind"], "T")))
        lo, hi = max(lo, rlo if n["kind"] != "objective" else lo), min(hi, rhi)
        lo, hi = self.held(rest, n, lo, hi, hold_late, passing)
        if n.get("far") and n["kind"] == "turnin":
            last = self.still_xp(rest, n)
            hi = min(hi, last) if last >= lo else hi
        return (lo, hi) if lo <= hi else None

    def feasible(self, route, over=()):
        return next(self.faults(route, over), None) is None

    def faults(self, route, over=()):
        levels = self.levels(route)
        for i, n in enumerate(route):
            if not (game_level(n) <= levels[i] and (n["kind"] != "pickup" or self.open_at(self.by_id[n["quest"]], levels[i]))
                    and not (n.get("far") and n["kind"] == "turnin" and self.greyed(self.by_id[n["quest"]], levels[i]))):
                yield id(n)
            elif prefers(n) > levels[i] and not n.get("before_far") and not any(n is m for m in over):
                yield id(n)
        if max(self.log_load(route)) > self.log_room():
            yield "log"
        at = {(n["quest"], {"pickup": "P", "turnin": "T"}[n["kind"]]): k for k, n in enumerate(route)
              if n["kind"] in ("pickup", "turnin")}
        for a, b in self.links:
            if a in at and b in at and not at[a] < at[b]:
                yield (a, b)
        for q in sorted(plansteps.split_work(route)):
            yield ("split", q)

    def polish(self, route, feel=False):
        runs = planunits.runs_at([n.get("spot") for n in route])
        current = self.feel(route)[0] if feel else None
        tried = set()
        for _ in range(POLISH_PASSES):
            better = False
            for k in range(len(route)):
                if route[k]["spot"] is None:
                    continue
                planreport.weighing(route, k)
                trial = self.moved(route, k, runs, feel) or self.led(route, k, tried, feel) \
                    or (self.homed(route, k, current) if feel else None)
                if trial is None:
                    continue
                if feel:
                    f = self.feel(trial)[0]
                    if f > current + plansteps.TIE:
                        continue
                    current = f
                route[:] = trial
                better = True
            if not better:
                break

    def homed(self, route, k, current):
        n = route[k]
        if not self.ways_home() or self.put(n) or len(self.unit(route, n)) > 1:
            return None
        before = next((m["spot"] for m in reversed(route[:k]) if m.get("spot")), self.anchor)
        if not before or before[0] == n["spot"][0]:
            return None
        w = self.window(route, k, hold_late=True)
        if not w:
            return None
        rest = route[:k] + route[k + 1:]
        i = k
        while i < len(rest) and i < w[1] and (rest[i].get("spot") is None or rest[i]["spot"][0] == before[0]):
            i += 1
        if i == k or not any(m.get("spot") for m in rest[k:i]):
            return None
        trial = rest[:i] + [n] + rest[i:]
        if not self.feasible(trial) or self.feel(trial)[0] >= current - plansteps.TIE:
            return None
        return trial

    def moved(self, route, k, runs, feel=False):
        n = route[k]
        unit = self.unit(route, n)
        if len(unit) > 1:
            if n is not unit[0]:
                return None
            rest = [m for m in route if not any(m is u for u in unit)]
            w = self.unit_window(rest, unit, hold_late=feel)
            got = self.unit_place(rest, unit, w[0], w[1]) if w else None
            if got is None:
                return None
            trial = rest[:got[0]] + got[1] + rest[got[0]:]
            if all(a is b for a, b in zip(trial, route)):
                return None
            least = POLISH_LEAST
            if got[0] > k:
                near = planunits.reach("visit", runs[min(k, len(runs) - 1)] if runs else None)
                if planunits.apart(plansteps.around(rest, k, self.anchor, node_spot)[0], n["spot"]) <= near:
                    least = max(least, near)
            walk = lambda r: planunits.walk_of([m.get("spot") for m in r], self.gap, self.anchor, self.held_of(r))
            if walk(trial) > walk(route) - least:
                return None
            return trial if self.feasible(trial) else None
        w = self.window(route, k, hold_late=feel)
        if not w:
            return None
        rest = route[:k] + route[k + 1:]
        here = self.cost(rest, k, n["spot"], n)
        i = self.best_place(rest, n["spot"], w[0], w[1], placing=n)
        if i is None or i == k:
            return None
        least = POLISH_LEAST
        if i > k:
            near = planunits.reach("visit", runs[min(k, len(runs) - 1)] if runs else None)
            prev = plansteps.around(rest, k, self.anchor, node_spot)[0]
            if planunits.apart(prev, n["spot"]) <= near:
                least = max(least, near)
        if self.cost(rest, i, n["spot"], n) > here - least:
            return None
        trial = rest[:i] + [n] + rest[i:]
        return trial if self.feasible(trial) else None

    def led(self, route, k, tried, feel=False):
        n = route[k]
        if n.get("kind") != "objective" or n.get("late") or n.get("inside") or self.bound(n):
            return None
        unit = self.unit(route, n)
        if n is not unit[0]:
            return None
        rest = [m for m in route if not any(m is u for u in unit)]
        w = self.unit_window(rest, unit, hold_late=feel)
        lo = self.reach(rest, prefers(n), next((i for i, m in enumerate(rest) if not m.get("hand")), len(rest)))
        if not w or lo >= w[0]:
            return None
        here = self.cost(rest, k, n["spot"], n, unit)
        if len(unit) > 1:
            got = self.unit_place(rest, unit, lo, w[0] - 1)
            best = got and (self.cost(rest, got[0], None, unit=got[1]), got[0])
        else:
            best = plansteps.cheapest(rest, [n["spot"]], lo, w[0] - 1, self.anchor, node_spot, self.gap,
                                      held=self.held_of(rest), then=self.then_of(n, n["spot"]))
        if not best or best[0] > here - POLISH_LEAST:
            return None
        p = best[1]
        if (id(n), p and id(rest[p - 1])) in tried:
            return None
        tried.add((id(n), p and id(rest[p - 1])))
        moving, todo = set(), [x for m in unit for x in self.needed(rest, m, p)]
        while todo:
            m = todo.pop()
            if id(m) in moving:
                continue
            if m["kind"] not in ("pickup", "objective", "turnin") or m.get("late") or m.get("inside") or m.get("maybe") \
                    or self.bound(m):
                return None
            moving.add(id(m))
            todo += self.needed(rest, m, p)
        left = next((m for m in reversed(rest[:p]) if id(m) not in moving), None)
        trial = [m for m in rest if id(m) not in moving]
        for m in [m for m in rest if id(m) in moving]:
            span = self.window_of(trial, m, hold_late=feel)
            if not span:
                return None
            hi = min(span[1], next((j for j, y in enumerate(trial) if y is left), 0))
            i = self.best_place(trial, m["spot"], self.reach(trial, prefers(m), span[0]), hi, node=m)
            if i is None:
                return None
            trial.insert(i, m)
        span = self.unit_window(trial, unit, hold_late=feel)
        got = self.unit_place(trial, unit, self.reach(trial, prefers(n), span[0]), span[1]) if span else None
        if got is None:
            return None
        trial[got[0]:got[0]] = got[1]
        if not self.feasible(trial) or not self.in_order(trial):
            return None
        walk = lambda r: planunits.walk_of([m.get("spot") for m in r], self.gap, self.anchor, self.held_of(r))
        return trial if walk(trial) < walk(route) - POLISH_LEAST else None

    def needed(self, rest, n, p):
        q, kind = n["quest"], n["kind"]
        out = []
        if kind == "pickup":
            by = self.by_id.get(q) or {}
            turned = {m["quest"]: j for j, m in enumerate(rest) if m["kind"] == "turnin" and m.get("quest") is not None}
            for p_ in by.get("preAll", []) + ([by["startsWith"]] if by.get("startsWith") else []):
                if turned.get(p_, -1) >= p:
                    out.append(rest[turned[p_]])
            anys = sorted(turned[a] for a in by.get("preAny", []) if a in turned)
            if anys and anys[0] >= p:
                out.append(rest[anys[0]])
        elif kind == "objective":
            out += [m for m in rest[p:] if m.get("quest") == q and m["kind"] == "pickup" or any(m is g for g in n.get("gets", ()))]
        else:
            out += [m for m in rest[p:] if m.get("quest") == q or q in (m.get("quests") or ())]
        if kind in ("pickup", "turnin"):
            at = {(m["quest"], {"pickup": "P", "turnin": "T"}[m["kind"]]): j for j, m in enumerate(rest)
                  if m["kind"] in ("pickup", "turnin") and m.get("quest") is not None}
            out += [rest[at[a]] for a, b in self.links if b == (q, kind[0].upper()) and at.get(a, -1) >= p]
        return out

    def gather(self, route, feel=False):
        runs = planunits.runs_at([n.get("spot") for n in route])
        got = self.feel(route) if feel else None
        current, past = (got[0], {id(route[m]) for _, m, *_ in got[4]}) if feel else (None, set())
        walk = lambda r: planunits.walk_of([m.get("spot") for m in r], self.gap, self.anchor, self.held_of(r))
        walked, waits = walk(route), self.waits_on(route)
        ready, free = self.ready_of(route, waits), self.ready_of(route, prefer=False)

        def left_by(far, j):
            n = route[j]
            return far is not None and free[j] <= end and n["kind"] != "dungeon" and n.get("spot") is not None \
                and min(planunits.apart(p, n["spot"]) for p in far[0]) <= far[1]
        k = -1 if self.anchor else 0
        while k < len(route):
            if (self.anchor if k < 0 else route[k].get("spot")) is None:
                k += 1
                continue
            planreport.weighing(route, k)
            slack = planunits.reach("slack", runs[min(max(k, 0), len(runs) - 1)] if runs else None)
            end, close = self.visit_of(route, k, runs)
            back, j = self.left_place(route, k, runs), end + 2
            far = self.far_from(route, end)
            while j < len(route):
                n = route[j]
                beside = close(n) or (ready[j] == k and planunits.behind(back, lambda q: node_reach(n, q)))
                forced = left_by(far, j)
                if not forced and not beside:
                    j += 1
                    continue
                unit = self.unit(route, n)
                if any(m is u for m in route[:end + 1] for u in unit):
                    unit = [n]
                forced = forced and all(left_by(far, next(x for x, m in enumerate(route) if m is u)) for u in unit)
                if not forced and not beside:
                    j += 1
                    continue
                first = end + 1 if forced else k + 1
                if len(unit) > 1:
                    rest = [m for m in route if not any(m is u for u in unit)]
                    w = self.unit_window(rest, unit, hold_late=feel, prefer=not forced)
                    lo, hi = (max(w[0], first), min(w[1], end + 1)) if w else (1, 0)
                    got = self.unit_place(rest, unit, lo, hi) if lo <= hi else None
                    moving = got[1] if got else unit
                    trial = rest[:got[0]] + moving + rest[got[0]:] if got else None
                else:
                    chunk = self.with_place(route, [j], n["spot"], k + 1, waits)
                    moving = [route[x] for x in chunk]
                    rest = route[:j] + route[chunk[-1] + 1:]
                    w = self.window_of(rest, n, hold_late=feel, prefer=not forced)
                    lo, hi = (max(w[0], first), min(w[1], end + 1)) if w else (1, 0)
                    i = self.best_place(rest, n["spot"], lo, hi, placing=n) if lo <= hi else None
                    trial = rest[:i] + moving + rest[i:] if i is not None else None
                cheap = trial is not None and walk(trial) <= walked + slack
                if trial is None or not (cheap or feel or forced) \
                        or not self.feasible(trial, moving if forced else ()) \
                        or (len(moving) > 1 and not self.in_order(trial)):
                    j += 1
                    continue
                undo = None
                if feel:
                    got, bar = self.feel(trial), current + (slack if cheap else -plansteps.TIE)
                    new = sum(c for _, m, c, *_ in got[4] if id(trial[m]) not in past)
                    if not forced and got[0] > bar >= got[0] - new:
                        trial, got, undo = self.with_passes(trial)
                    if not forced and got[0] > bar:
                        if undo:
                            undo()
                        j += 1
                        continue
                    current, past = got[0], {id(trial[m]) for _, m, *_ in got[4]}
                was, by = (route[k] if k >= 0 else None), {id(m): r for m, r in zip(route, runs)}
                route[:] = trial
                runs[:] = [by[id(m)] for m in route]
                if forced:
                    levels = self.levels(route)
                    for x, m in enumerate(route):
                        if any(m is y for y in moving) and prefers(m) > levels[x]:
                            m["before_far"] = True
                walked, waits = walk(route), self.waits_on(route)
                ready, free = self.ready_of(route, waits), self.ready_of(route, prefer=False)
                if undo is None:
                    end += len(moving)
                    j = end + 2 if len(unit) > 1 or forced else j + len(moving)
                    far = self.far_from(route, end)
                    continue
                k = next(x for x, m in enumerate(route) if m is was) if was is not None else -1
                last = max(x for x, m in enumerate(route) if any(m is y for y in moving))
                end = max(self.visit_of(route, k, runs)[0], last)
                back, j = self.left_place(route, k, runs), end + 2
                far = self.far_from(route, end)
            k += 1

    def far_from(self, route, end):
        spots = [n.get("spot") for n in route]
        on = next((i for i in range(end + 1, len(route)) if spots[i]), None)
        last = next((i for i in range(end, -1, -1) if spots[i]), None)
        here = spots[last] if last is not None else self.anchor
        line = self.line_of(route)
        if on is None or planunits.far_reach(here, spots[on], line) is None:
            return None
        runs = planunits.runs_at(spots)
        close = planunits.far_reach(here, spots[on], line, planunits.far_runs(spots, [n["kind"] for n in route])[
            last if last is not None else on])
        if last is None:
            return [self.anchor], close
        visit = next(v for v in planunits.visits(spots, runs) if last in v)
        return [spots[i] for i in visit if spots[i] and i <= last], close

    def left_place(self, route, k, runs):
        if k < 0:
            return []
        vs = planunits.visits([n.get("spot") for n in route], runs)
        v = next((v for v, xs in enumerate(vs) if k in xs), 0)
        return [route[x].get("spot") for x in vs[v - 1]] if v else []

    def with_passes(self, trial):
        chosen = [(m, m["spot"], m["step"]) for m in trial if m.get("givers")]
        trial = list(trial)
        self.pass_givers(trial)

        def undo():
            for m, spot, step in chosen:
                m["spot"], m["step"] = spot, step
        return trial, self.feel(trial), undo

    def visit_of(self, route, k, runs):
        here = self.anchor if k < 0 else route[k].get("spot")
        near = planunits.reach("visit", runs[min(max(k, 0), len(runs) - 1)] if runs else None)
        close = lambda m: here is not None and m.get("spot") is not None and node_reach(m, here) <= near
        end = k
        while end + 1 < len(route) and (route[end + 1].get("spot") is None or close(route[end + 1])):
            end += 1
        return end, close


    def unit_rules(self, route):
        rounds = (lambda: self.pass_givers(route), lambda: self.gather(route, feel=True),
                  lambda: self.polish(route, feel=True), lambda: self.gather(route, feel=True),
                  lambda: self.pass_givers(route))
        for n, run in enumerate(rounds, 1):
            planreport.report("polish", rounds=(n, len(rounds)))
            run()
            planreport.report(ordered=route)

    def log_room(self):
        return plansteps.log_room(self.log_most, len(self.log))

    def room_from(self, route):
        load, room = self.log_load(route), self.log_room()
        out, top = [False] * len(load), 0
        for k in range(len(load) - 1, -1, -1):
            top = max(top, load[k])
            out[k] = top < room
        return out

    def log_load(self, route):
        if not self.members:
            return plansteps.log_load(route, len(self.log) - len(self.dropping))
        room, loads = self.log_room(), []
        for m in self.group():
            theirs = [n if m.member in (n.get("who") or {m.member}) else {} for n in route]
            loads.append([v + room - m.log_room() for v in plansteps.log_load(theirs, len(m.log) - len(m.dropping))])
        return [max(vs) for vs in zip(*loads)]

    def log_spare(self, plan):
        if not self.speed:
            return frozenset()
        mine = self.speed.spare if self.speed.share is not None else set(self.log) - set(plan)
        book = self.book.quests
        return frozenset(q for q in mine if q in self.log and q in book and kept_in_log(book[q]) is None)

    def pass_givers(self, route, floor=0):
        for _ in range(PASS_MOVES):
            feel = self.feel(route)
            for i, m, _, at, s in feel[4]:
                if m < floor:
                    continue
                planreport.weighing(route, m)
                if not self.into_pass(route, i, m, at, s, floor):
                    continue
                break
            else:
                return

    def into_pass(self, route, i, m, at, s, floor):
        n, chunk = route[m], self.opened(route, i, m, at, s)
        moving = [route[j] for j in chunk]
        rest = [x for j, x in enumerate(route) if j not in chunk]
        w = self.window_of(rest, n, hold_late=True, passing=True)
        if not w:
            return False
        lo, hi = max(w[0], floor, s), min(w[1], i)
        if lo > hi:
            return False
        was_at = (n["spot"], n["step"])
        n["spot"], n["step"] = next(((sp, st) for sp, st in n.get("givers") or () if sp == at), was_at)

        def ok(k):
            trial = rest[:k] + moving + rest[k:]
            return self.feasible(trial) and (len(moving) == 1 or self.in_order(trial))
        k = self.best_place(rest, at, lo, hi, ok, n)
        if k is None:
            n["spot"], n["step"] = was_at
            return False
        route[:] = rest[:k] + moving + rest[k:]
        for x in moving:
            if x.pop("away", None) and x.get("far"):
                x.setdefault("early", "pass")
        return True

    def opened(self, route, i, m, at, s):
        waits, givers = self.waits_on(route), self.givers(route)
        ready = self.ready_of(route, waits)
        hop = director_rules.RUN["hop"].value
        chunk = [j for j in range(i, m) if givers[j] and ready[j] < s and planunits.apart(route[j].get("spot"), at) <= hop]
        chunk.append(m)
        return self.with_place(route, chunk, at, s, waits)

    def with_place(self, route, chunk, at, s, waits):
        hop = director_rules.RUN["hop"].value
        for j in range(chunk[-1] + 1, len(route)):
            m = route[j]
            if planunits.apart(m.get("spot"), at) > hop or not all(w < s or w in chunk for w in waits[j]) or self.put(m) \
                    or m.get("late"):
                break
            chunk.append(j)
        return chunk

    def givers(self, route):
        out = []
        for n in route:
            if n["kind"] not in ("pickup", "turnin") or n.get("maybe") or not n.get("spot") \
                    or (n.get("step") or {}).get("group") or self.bound(n):
                out.append(None)
            else:
                out.append([n["spot"]] + [sp for sp, _ in n.get("givers") or () if sp != n["spot"]])
        return out

    def ready_of(self, route, waits_on=None, prefer=True, levels=None):
        return [max(w, default=-1) for w in (waits_on if waits_on is not None else self.waits_on(route, prefer, levels))]

    def waits_on(self, route, prefer=True, levels=None):
        levels = levels if levels is not None else self.levels(route)
        picked, turned, work, pos = {}, {}, {}, {}
        for k, n in enumerate(route):
            pos[id(n)] = k
            for q in ([n["quest"]] if n.get("quest") is not None else []) + list(n.get("quests") or ()):
                if n["kind"] == "pickup":
                    picked[q] = k
                elif n["kind"] == "turnin":
                    turned[q] = k
                elif n["kind"] in ("objective", "dungeon"):
                    work.setdefault(q, []).append(k)
        at = {**{(q, "P"): k for q, k in picked.items()}, **{(q, "T"): k for q, k in turned.items()}}
        before = {}
        for a, b in self.links:
            before.setdefault(b, []).append(a)
        out = []
        for k, n in enumerate(route):
            kind, q = n["kind"], n.get("quest")
            if kind == "stop":
                out.append([])
                continue
            if kind not in ("pickup", "objective", "turnin") or self.bound(n):
                out.append([k - 1] if k else [])
                continue
            if kind == "pickup":
                on = [turned.get(p, -1) for p in self.pre_of(self.by_id[q])]
            elif kind == "objective":
                on = [picked.get(q, -1)] + [pos.get(id(g), -1) for g in n.get("gets", ())]
            else:
                on = [picked.get(q, -1)] + [i for i in work.get(q, ()) if i < k]
            wait = prefers(n) if prefer else game_level(n)
            if wait:
                on.append(plansteps.reached(levels, wait))
            if kind != "objective":
                on += [at.get(a, -1) for a in before.get((q, kind[0].upper()), ())]
            out.append(sorted({min(i, k - 1) for i in on if i >= 0}))
        return out

    def feel(self, route):
        spots = [n.get("spot") for n in route]
        levels, need, gains = self.xp_walk(route)
        return planunits.feel(spots, self.ready_of(route, levels=levels), [n["kind"] for n in route], self.gap,
                              self.anchor, planunits.runs_at(spots), self.givers(route), ways=self.ways, kept=self.passes,
                              held=self.held_of(route), line=self.line_of(route), homes=self.homes_of(route),
                              xp=(need, gains), far_ready=self.ready_of(route, prefer=False, levels=levels))

    def homes_of(self, route):
        travel, ways = self.travel, self.ways_home()
        if not ways or not travel or not hasattr(travel, "seconds"):
            return None
        busy = []
        for n in route:
            if id(n) not in self.busy:
                step = n.get("step") or n
                self.busy[id(n)] = float(self.step_busy(step)) if self.step_busy and step.get("kind") else 0.0
            busy.append(self.busy[id(n)])
        rate = travel.speed / travel.scale
        weigh = getattr(travel, "weigh", None)

        def homes(spots, start, held):
            def felt(a, b, k):
                got = weigh(a, b, held[k] if held else None) if weigh else None
                return plansteps.leg(self.gap, a, b, held[k] if held else None) if got is None else got * rate

            def seconds(a, b, k):
                got = travel.seconds(a, b, held[k] if held else None)
                return 0.0 if got is None else got
            return hearth.homeward(spots, start, felt, seconds, busy, ways, legcost.ride(hearth.CAST, 1.0) * rate,
                                   hearth.LEAST * rate)
        return homes

    def ways_home(self):
        if not self.members:
            return self.homes
        first = [m.homes[0] if m.homes else None for m in self.group()]
        if any(h is None or tuple(h[0]) != tuple(first[0][0]) for h in first):
            return []
        return [(first[0][0], max(h[1] for h in first), first[0][2])]

    def prune(self, route, plan, waiting):
        if self.follow or not waiting:
            return {}
        placed = {n["quest"] for n in route if n.get("quest") is not None}
        leads = {}
        for w, q in plan.items():
            for p in self.chain_of(q) & placed:
                leads.setdefault(p, set()).add(w)
        wanted, gone = set(self.wanted), {}
        more = True
        while more:
            more = False
            for p, ws in leads.items():
                left = [w for w in ws if w not in placed]
                if p not in gone and p not in wanted and p not in self.log and left and \
                        all(w not in placed or w in gone for w in ws):
                    gone[p] = min(left)
                    more = True
        if not gone:
            return {}
        trial = list(route)
        for p in gone:
            self.unfit(trial, p)
        trial = [n for n in trial if n["kind"] != "dungeon" or n.get("quests")]
        while trial and trial[-1]["kind"] == "grind":
            trial.pop()
        if not self.feasible(trial):
            return {}
        route[:] = trial
        return gone

    def at_runs(self, route):
        for run in [n for n in route if n["kind"] == "dungeon"]:
            key = run["dungeon"][0]
            met = [n for n in route if n.get("inside") and (self.dungeon_of(self.by_id[n["quest"]]) or (None,))[0] == key]
            if not met:
                continue
            rest = [n for n in route if not any(n is m for m in met)]
            k = next(i for i, n in enumerate(rest) if n is run)
            trial = rest[:k] + met + rest[k:]
            if self.feasible(trial) and self.in_order(trial):
                route[:] = trial

    def in_order(self, route):
        at = {}
        for k, n in enumerate(route):
            if n.get("quest") is not None and n["kind"] in ("pickup", "objective", "turnin"):
                at.setdefault((n["quest"], n["kind"]), []).append(k)
        for k, n in enumerate(route):
            if n.get("quest") is None or n["kind"] not in ("pickup", "objective", "turnin"):
                continue
            q = self.by_id.get(n["quest"]) or {}
            if n["kind"] == "pickup":
                before = [(p, "turnin") for p in q.get("preAll", []) + ([q["startsWith"]] if q.get("startsWith") else [])]
                anys = [i for p in q.get("preAny", []) for i in at.get((p, "turnin"), ())]
                if anys and min(anys) >= k:
                    return False
            else:
                before = [(n["quest"], "pickup")] + ([(n["quest"], "objective")] if n["kind"] == "turnin" else [])
            if any(i >= k for b in before for i in at.get(b, ())):
                return False
        return True

    def order(self, plan):
        planreport.report("order")
        route, placed, waiting = [], set(), []
        self.dropping = self.log_spare(plan)
        self.links, self.held_back = self.pairs(plan), {}
        self.late = self.late_quests(plan)
        everything = sorted(plan.values(), key=lambda q: (q["id"] in self.late, opens_at(q), q.get("level") or 0, q["id"]))
        nodes = self.nodes = {q["id"]: self.quest_nodes(q) for q in everything}
        self.look(n for ns in nodes.values() for n in ns)
        for q in everything:
            if q["id"] in self.late:
                for n in nodes[q["id"]]:
                    n["late"] = True
        self.deferred, self.far_held, self.held_in = [], False, frozenset()
        self.mark_far(plan, nodes)
        after = self.after_timed(plan)
        quests = [q for q in everything if q["id"] not in after]
        waiting = self.place_all(route, [q for q in quests if q["id"] not in self.late], placed, plan, nodes)
        self.place_all(route, [q for q in quests if self.short_handed(q)], placed, plan, nodes)
        waiting += self.place_all(route, [q for q in quests if q["id"] in self.late and q["id"] not in placed], placed, plan, nodes)
        dropped = self.place_far(route)
        placed -= {q["id"] for q in dropped}
        waiting += dropped
        if self.outgrown_in(route):
            return route, waiting
        self.pruned = self.prune(route, {k: q for k, q in plan.items() if k not in after}, waiting)
        for s in self.stops:
            n = {"kind": "stop", "step": {"quest": None, **s}, "quest": None, "spot": spot_of(s)}
            i = self.best_place(route, n["spot"], 0, len(route), placing=n)
            route.insert(len(route) if i is None else i, n)
        planreport.report(ordered=route)
        self.polish(route)
        self.gather(route)
        planreport.report(ordered=route)
        self.at_runs(route)
        self.camps_again(route)
        self.look(route)
        self.in_hand(route)
        self.unit_rules(route)
        if after:
            late = self.place_all(route, [q for q in everything if q["id"] in after], placed, plan, nodes)
            dropped = self.place_far(route)
            placed -= {q["id"] for q in dropped}
            late += dropped
            self.pruned.update(self.prune(route, plan, late))
            waiting += late
            self.unit_rules(route)
        first = self.in_hand(route)
        for n in route:
            n.pop("hand", None)
        if first:
            self.pass_givers(route, floor=len(first))
        planreport.report(ordered=route)
        self.outgrown_in(route)
        return route, waiting

    def in_hand(self, route):
        running = [n for n in route if n.get("quest") in self.log and self.timed(n["quest"])]
        a = self.anchor
        runs = planunits.runs_at([n.get("spot") for n in route])
        run = planunits.runs_at([a] + [n.get("spot") for n in route])[0]
        here = self.visit_of(route, -1, runs)[0] if a else -1
        doing = [n for k, n in enumerate(route) if (k <= here or len(self.unit(route, n)) > 1) and n["kind"] == "objective"
                 and n.get("quest") in self.log
                 and not self.log[n["quest"]] and n.get("spot") and plansteps.here(n["step"], a, run)
                 and self.begun(n) and not any(n is r for r in running)]
        doing = [n for n in doing if all(any(g is d for d in doing) for g in n.get("gets", ()))]
        hand = {n["quest"] for n in doing}
        rest = [n for n in route if n["kind"] == "objective" and n.get("quest") in hand and not any(n is d for d in doing)]
        rest = [n for n in rest if all(any(g is d for d in doing + rest) for g in n.get("gets", ()))]
        doing += rest
        doing = [n for q in dict.fromkeys(n["quest"] for n in doing) for n in doing if n["quest"] == q]
        first = {id(n) for n in running + doing}
        for n in running + doing:
            self.hold_to(n, self.level_now())
            n["hand"] = True
        route[:] = running + doing + [n for n in route if id(n) not in first]
        return running + doing

    def ordered(self, plan, later):
        if self.speed and not self.screened:
            self.screened = True
            if self.speed.share is None and self.speed_screen(plan) or self.speed.share is not None and self.speed_near():
                plan, later = self.closure()
        route, waiting = self.order(plan)
        while True:
            judged = True if self.outgrew else self.speed_judged(plan, route)
            if not judged:
                break
            if isinstance(judged, tuple):
                plan, later, route, waiting = judged
                continue
            plan, later = self.closure()
            planreport.ordering("reorder")
            route, waiting = self.order(plan)
        if self.speed:
            plan, later = self.closure()
        return plan, later, route, waiting


    def speed_near(self):
        sp = self.speed
        for q in sp.near:
            if q in self.by_id:
                self.verdicts[q] = (("tried", 0.0, 1.0, 0.0, self.level), speedplan.Item(0.0, 1.0, self.level), True)
        self.speed_reasons()
        return bool(sp.near)

    def speed_level(self, q):
        return self.speed.work_at(q, self.level, self.work_hold(q))

    def speed_ground(self, nodes, walks, level):
        ground = self.speed.ground
        if ground is None or not walks:
            return 0.0
        own = {m for n in nodes if n["kind"] == "objective" and n.get("kills") for m in n["kills"][2] or ()}
        return sum(2 * share * ground(a, b, level, own) for a, b, share in walks)

    def local_start(self, seen, weighed, opening, underway):
        if not self.anchor or not getattr(self.speed, "guided", True):
            return set()
        zone, place = start_place(self.book, self.anchor, self.side, self.to_world)
        if place == "city":
            return set()
        ready, pickups, started, untouched = set(), set(), set(), set()
        for q, it in speedplan.priced(weighed).items():
            if it.level > self.level or q not in seen:
                continue
            nodes = seen[q][1]
            close = plansteps.gap(self.anchor, nodes[0].get("spot")) <= speedplan.CLUSTER
            if self.log.get(q) and close:
                ready.add(q)
            elif q in underway:
                started.add(q)
            elif place != "field" and zone in it.areas and speedplan.at_hand(it.xp / it.sec, self.speed.floor(self.level)):
                if q in self.log:
                    if any(n.get("partial") for n in nodes):
                        started.add(q)
                    elif not self.log[q]:
                        untouched.add(q)
                elif close and speedplan.met(opening[q], self.done.__contains__, self.log.__contains__):
                    pickups.add(q)
        return nearby_work(place, ready, pickups, started, untouched)

    def speed_screen(self, plan):
        planreport.report("choose")
        sp, spots, owners, zone_spots, seen, paths = self.speed, [], [], {}, {}, {}
        showing = planreport.reporting_now()
        for kq, (qid, q) in enumerate(plan.items(), 1):
            nodes = self.speed_nodes(q)
            if showing and (kq == 1 or kq % 8 == 0 or kq == len(plan)):
                planreport.report(at=({**nodes[0], "quest": qid}, kq, len(plan)))
            path = [n.get("map") or sp.zone_of.get(qid) for n in nodes]
            areas, work = [], []
            for k, (n, a) in enumerate(zip(nodes, path)):
                if a is None:
                    continue
                if not k or a != path[k - 1]:
                    areas.append(a)
                    work.append(False)
                work[-1] = work[-1] or n["kind"] == "objective"
            areas = areas or [sp.zone_of.get(qid)]
            for n, a in zip(nodes, path):
                if n.get("spot"):
                    spots.append(n["spot"])
                    owners.append(qid)
                    zone_spots.setdefault(a, []).append(n["spot"])
            seen[qid] = (q, nodes, areas[0], next((p for p in self.pre_of(q) if p in plan), None))
            paths[qid] = (areas, work)
        if showing:
            planreport.report(preview=({i: row[1] for i, row in seen.items()}, ()))
        centres = {}
        for z, ss in zone_spots.items():
            inst = max({s[0] for s in ss}, key=lambda i: sum(s[0] == i for s in ss))
            mine = [s for s in ss if s[0] == inst]
            centres[z] = (inst, sum(s[1] for s in mine) / len(mine), sum(s[2] for s in mine) / len(mine))

        opens = {qid: self.speed_level(q) for qid, (q, _, _, _) in seen.items()}
        last = sp.last()

        fights = [(qid, n["kills"], n.get("place")) for qid, (_, nodes, _, _) in seen.items() for n in nodes
                  if n["kind"] == "objective" and n.get("kills")]
        camp_of, got_of, place_of = {}, {}, {}
        for (qid, got, place), camp in zip(fights, speedplan.camps([(qid, got[2]) for qid, got, _ in fights])):
            camp_of.setdefault(qid, []).append(camp)
            got_of.setdefault(qid, []).append(got)
            place_of.setdefault(qid, []).append(place)

        ready = [nodes[-1]["spot"] for q, nodes, _, _ in seen.values() if self.log.get(q["id"])]
        underway = {qid for qid, (_, nodes, _, _) in seen.items()
                    if any(n.get("underway") for n in nodes) and getattr(sp, "guided", True)}
        shared = {qid for qid in underway if all(n.get("underway") for n in seen[qid][1][:-1])
                  and any(plansteps.gap(p, seen[qid][1][-1]["spot"]) <= speedplan.CLUSTER for p in ready)}

        def pricing(kept):
            walks = speedplan.place_walks(spots, owners, kept)
            for qid in shared:
                walks.pop(qid, None)
            trips = speedplan.place_trips(spots, owners, walks)

            def price(qid, lv, bill=None):
                q, nodes, _, _ = seen[qid]
                xp, sec = quest_xp(q, lv, self.cap), sp.busy(nodes, lv) + trips.get(qid, 0.0) / sp.run \
                    + self.speed_ground(nodes, walks.get(qid, ()), lv)
                for got, place, n in zip(got_of.get(qid, ()), place_of.get(qid, ()), bill or ()):
                    k = sp.kills(None, got, lv, self.kill_xp, place)
                    xp, sec = xp + n * k.xp, sec + n * k.sec
                return xp, sec
            return price

        def weigh(price, at, trips):
            out = {}
            for qid, (_, _, zone, parent) in seen.items():
                xp, sec = price(qid, at.get(qid, opens[qid]))
                out[qid] = speedplan.Item(xp, sec + trips.get(qid, 0.0), opens[qid], parent, zone,
                                          [sp.kills(c, got, at.get(qid, opens[qid]), self.kill_xp, place)
                                           for c, got, place in zip(camp_of.get(qid, ()), got_of.get(qid, ()),
                                                                    place_of.get(qid, ()))],
                                          areas=paths[qid][0], work=paths[qid][1])
            return out
        steps = sp.steps(self.level, self.xp_now, self.xp_to_next, self.cap)
        need, keep = sp.need(self.level, self.xp_now, self.xp_to_next, self.cap), sp.back
        needed = {qid: needs(q) for qid, (q, _, _, _) in seen.items()}
        opening = {qid: ([], [], None) if qid in self.log else n for qid, n in needed.items()}

        def tour_of(weighed, kept, price, tour=None):
            leg = self.speed_leg
            if showing and tour is None:
                groups = {i: seen[i][1] for i in kept if i in seen and i in weighed}
                planreport.report("tours", rounds=(next(tours), 0), preview=(groups, ()))
                last = -math.inf

                def leg(a, b):
                    nonlocal last
                    now = time.monotonic()
                    if now - last >= 0.25:
                        last = now
                        planreport.report(preview=(None, [a[:3], b[:3]]))
                    return self.speed_leg(a, b)

            return speedplan.Areas(weighed, centres, self.anchor, leg, self.level, self.xp_now,
                                   self.xp_to_next, self.cap, sp.ground, sp.rate_at, price, need, needed, self.log,
                                   kept, sp.closing, tour=tour)
        rounds, at = speedplan.Rounds(), {}
        weighed = weigh(pricing(None), at, {})
        sp.local = tour_of(weighed, set(), None, tour=[]).local(speedplan.Walked((), 0.0, (), {}, (), None))
        local_work = self.local_start(seen, weighed, opening, underway)
        keep = keep | local_work
        tours = itertools.count(1)

        def walk_of(tour):
            if showing:
                path = [self.anchor] + [centres.get(z) for z, _ in tour.tour]
                planreport.report(preview=(None, [p[:3] if p else None for p in path]))
            return tour.replay()
        kept, bars, out, priced = speedplan.choose(weighed, steps, sp.floor, keep, None, speedplan.SCREEN_MARGIN,
                                                   needs=opening)
        price = pricing(kept | keep)
        areas = tour_of(weighed, kept | keep, price)
        walked = walk_of(areas)
        initial = weighed
        weights = speedweights.priorities(self, initial, areas=areas) if getattr(sp, "guided", True) else {}
        here, before, filled, more, done = areas.here(walked), walked, None, None, None

        def left_out(got):
            return {q: got[3][q] for q in got[2] if q in got[3]}
        for _ in range(speedplan.ZONE_ROUNDS):
            got = speedplan.choose(weighed, steps, sp.floor, keep, None, speedplan.SCREEN_MARGIN, here, opening)
            trial = tour_of(weighed, got[0] | keep, pricing(got[0] | keep))
            walk = walk_of(trial)
            if speedplan.new_visits(before, walk):
                break
            filled, more, done, before = got, trial, walk, walk
            if not more.left_at_hand(done, left_out(filled)):
                break
            here = speedplan.joined(here, more.here(done))
        def failing(a, w):
            return sum(p[1] for p in a.before_next(a.poor_trips(w)))
        drop = set()
        for _ in range(speedplan.ZONE_ROUNDS if filled is not None else 0):
            near = more.before_next(more.poor_trips(done))
            zone = speedplan.failing_zone(near, more.home)
            if not zone:
                break
            drop |= zone
            got = speedplan.choose(weighed, steps, sp.floor, keep, None, speedplan.SCREEN_MARGIN, here, opening,
                                   None, drop)
            trial = tour_of(weighed, got[0] | keep, pricing(got[0] | keep))
            walk = walk_of(trial)
            if speedplan.new_visits(done, walk) or failing(trial, walk) >= sum(p[1] for p in near):
                break
            filled, more, done = got, trial, walk
        fills = filled is not None and filled[0] != kept
        rounds = speedplan.Rounds(speedplan.ZONE_ROUNDS + 1 + fills)
        if fills:
            rounds.add(done.clock, speedplan.signature(done, filled[0]), (*filled[1:], done, more.local(done)),
                       not more.left_at_hand(done, left_out(filled)), failing(more, done), done.next_level,
                       bool(done.visits), done.dull)
        home = areas.home
        stay = speedplan.choose(weighed, steps, sp.floor, keep, None, speedplan.SCREEN_MARGIN, lambda lv: {home},
                                opening, None, set(centres) - {home})
        put = tour_of(weighed, stay[0] | keep, pricing(stay[0] | keep))
        stood = walk_of(put)
        rounds.add(stood.clock, speedplan.signature(stood, stay[0]), (*stay[1:], stood, put.local(stood)),
                   not put.left_at_hand(stood, left_out(stay)), failing(put, stood), stood.next_level,
                   bool(stood.visits), stood.dull)
        while True:
            local = areas.local(walked)
            if not rounds.add(walked.clock, speedplan.signature(walked, kept), (bars, out, priced, walked, local),
                              not areas.left_at_hand(walked, left_out((kept, bars, out, priced))),
                              failing(areas, walked), walked.next_level, bool(walked.visits), walked.dull):
                break
            drop = speedplan.failing_zone(areas.before_next(areas.poor_trips(walked)), areas.home)
            at = {}
            for v in walked.visits:
                for q in v.took:
                    at.setdefault(q, min(v.at, last))
            at.update({q: min(max(lv, opens[q]), last) for q, lv in walked.seen.items()})
            weighed = weigh(price, at, areas.trips(walked))
            kept, bars, out, priced = speedplan.choose(weighed, steps, local, keep, areas.clock,
                                                       speedplan.SCREEN_MARGIN, areas.here(walked), opening,
                                                       areas.pays(walked), drop)
            price = pricing(kept | keep)
            areas = tour_of(weighed, kept | keep, price)
            walked = walk_of(areas)
        original = rounds.settle() if weights else None
        if weights:
            region = speedweights.region(areas, weights, self.level, sp.floor(self.level))
            omit = set(centres) - region if region and len(steps) == 1 else set()
            extra = speedplan.choose(initial, steps, sp.floor, keep, None, speedplan.SCREEN_MARGIN,
                                     here=lambda lv: region if lv == self.level else set(), needs=opening,
                                     drop=omit, priority=weights)
            selected = extra[0] | keep
            if not any(set(k[4][1]) == selected for k, _ in rounds.keys):
                trial = tour_of(initial, selected, pricing(selected))
                candidate = walk_of(trial)
                poor = failing(trial, candidate)
                if speedweights.worth_trying(rounds.best, candidate, poor):
                    rounds.add(candidate.clock, speedplan.signature(candidate, selected),
                               (*extra[1:], candidate, trial.local(candidate)),
                               not trial.left_at_hand(candidate, left_out(extra)), poor,
                               candidate.next_level, bool(candidate.visits), candidate.dull)
        winner = speedweights.prefer(rounds, weights)
        bars, out, priced, walked, sp.local = winner[2]
        passing = [(k[2], e[2][3]) for k, e in rounds.keys if k[0] == 0 and k[2]]
        grind = min((s for s, w in passing if not w.visits), default=None)
        quest = min(((s, w) for s, w in passing if w.visits), key=lambda p: p[0], default=None)
        sp.ways = {"compare": bool(local_work or (original and original[1] != winner[1]
                                              and original[4][0] <= winner[4][0])),
                   "grind": grind and round(grind), "quests": quest and round(quest[0]),
                   "ids": sorted({q for v in quest[1].visits for q in v.took}) if quest else [],
                   "kept": "quests" if walked.visits else "grind",
                   "dull": bool(grind and grind > director_rules.PLAN["grind_most"].value)}
        sp.bars = bars
        for q, why in out.items():
            self.verdicts[q] = (why, priced[q], False)
        self.speed_reasons()
        self.weighed, self.centres, self.speed_walk = priced, centres, walked
        return bool(out)

    def speed_choice(self):
        planreport.report("choose")
        plan, later = self.closure()
        self.screened = True
        if self.speed_screen(plan):
            plan, later = self.closure()
        sp = self.speed
        out = [q for q, v in self.verdicts.items() if v[0][0] in ("slow", "chain", "full") and q in self.weighed]
        near = speedplan.near_line(self.weighed, sp.bars, sp.floor,out)
        return {q: self.weighed[q] for q in plan if q in self.weighed}, dict(self.centres), \
            {q["id"]: why for q, why in later}, {q: self.weighed[q] for q in near}, dict(sp.bars), self.speed_walk, \
            {q: it for q, it in self.weighed.items() if q not in plan}, getattr(sp, "ways", None)

    def speed_nodes(self, q):
        out, near = [], None
        if q["id"] not in self.log:
            at, _, _, source = self.pickup_source(q, [self])
            near = at
            zone = mapzones.zone_holding(*at[:3]) if source is not None and at else (self.giver(q.get("start")) or {}).get("map")
            out.append({"kind": "pickup", "spot": tuple(at[:3]) if at else None, "stand": at, "map": zone})
        if not self.log.get(q["id"]):
            near = near or self.place(q.get("end"))[0]
            for t in q.get("targets") or ():
                if self.left_out(q["id"], t):
                    continue
                full = t
                t = self.outstanding(q["id"], t)
                spots = [s for s in t.get("spots") or () if len(s) >= 3]
                pts = [p for p in (self.to_world(*s[:3]) for s in spots) if p]
                inst = max({p[0] for p in pts}, key=lambda i: sum(p[0] == i for p in pts)) if pts else None
                mine = [p for p in pts if p[0] == inst]
                spot = (inst, sum(p[1] for p in mine) / len(mine), sum(p[2] for p in mine) / len(mine)) if mine else None
                maps = [s[0] for s in spots]
                kills = self.kills_of(t)
                named = t.get("place")
                camp = self.objective_at(q, t, near, self.level_now(), loop=False) if kills or full is not t or named else None
                if named and (located := speedplan.stands_at(camp)):
                    spot = located
                    mine = speedplan.place_of(camp) or (located,)
                    maps = [camp.get("map") or named[0]]
                kills = self.kills_of(t, camp) if camp else kills
                underway = full is not t and bool(camp) and plansteps.here(camp, self.anchor)
                if full is not t and camp:
                    spot = self.anchor if underway else speedplan.stands_at(camp) or spot
                out.append({"kind": "objective", "spot": spot, "kills": kills, "quest": q["id"],
                            "partial": full is not t,
                            "underway": underway,
                            "objective": t.get("kind"), "get": t.get("get"), "count": t.get("count"),
                            "place": speedplan.place_of(camp), "spots": tuple(mine) if not kills else None,
                            "map": max(set(maps), key=maps.count) if maps else None})
        at = self.place(q.get("end"))[0]
        out.append({"kind": "turnin", "spot": tuple(at[:3]) if at else None, "stand": at,
                    "map": (self.giver(q.get("end")) or {}).get("map")})
        return out

    def speed_items(self, route, adds=()):
        sp, levels = self.speed, self.levels(route)
        mine = {}
        for k, n in enumerate(route):
            if n.get("quest") is not None and n["kind"] in ("pickup", "objective", "turnin"):
                mine.setdefault(n["quest"], []).append(k)
        spotted = [(n["spot"], n.get("quest")) for n in route if n.get("spot")]
        self.walked = {q: self.speed_walk_out(spotted, {q}) for q in mine}
        extra = {q: self.speed_nodes(self.by_id[q]) for q in adds}
        fights = [(q, n["kills"]) for q, ns in extra.items() for n in ns if n["kind"] == "objective" and n.get("kills")]
        camps = self.camps_along(route, fights)
        out = {}
        for q, ks in mine.items():
            qd = self.by_id[q]
            lv = min(levels[ks[-1]], sp.last())
            xp = sum(quest_xp(qd, levels[k], self.cap) for k in ks if route[k]["kind"] == "turnin")
            busy = sum(sp.busy([route[k]], levels[k]) for k in ks)
            kills = [sp.kills(camps[k], route[k]["kills"], levels[k], self.kill_xp, speedplan.place_of(route[k].get("step")))
                     for k in ks if camps[k] is not None]
            parent = next((p for p in self.pre_of(qd) if p in mine), None)
            out[q] = speedplan.Item(xp, busy + self.walked[q], lv, parent, None, kills,
                                    areas=speed_zones(route[k] for k in ks))
        joined = iter(camps[len(route):])
        pos = {id(n): k for k, n in enumerate(route) if n.get("spot")}
        for q, ns in extra.items():
            qd = self.by_id[q]
            put = list(route)
            walk, at = self.speed_put(put, q)
            lv = levels[min(at, len(route))]
            kills = [sp.kills(next(joined), n["kills"], lv, self.kill_xp, n.get("place")) for n in ns
                     if n["kind"] == "objective" and n.get("kills")]
            legs, prev, inside = set(), -1, False
            for n in put:
                if id(n) in pos:
                    if inside:
                        legs.add((prev, pos[id(n)]))
                    prev, inside = pos[id(n)], False
                elif n.get("quest") == q and n.get("spot"):
                    inside = True
            if inside:
                legs.add((prev, None))
            self.put_at[q] = (frozenset(legs), frozenset(c.camp for c in kills))
            parent = next((p for p in self.pre_of(qd) if p in mine or p in extra), None)
            out[q] = speedplan.Item(quest_xp(qd, lv, self.cap), sp.busy(ns, lv) + walk, min(lv, sp.last()), parent, None,
                                    kills, areas=speed_zones(ns))
        return out

    def speed_put(self, route, q):
        walk, at, put = 0.0, 0, 0
        for n in self.speed_nodes(self.by_id[q]):
            if n.get("spot"):
                cost, at = self.speed_insert(route, n["spot"], at)
                walk += cost
            route.insert(at, {**n, "quest": q})
            at, put = at + 1, put + 1
        return walk, at - put

    def speed_walk_out(self, spotted, quests):
        gap, walk, k = self.speed_leg, 0.0, 0
        while k < len(spotted):
            if spotted[k][1] not in quests:
                k += 1
                continue
            j = k
            while j + 1 < len(spotted) and spotted[j + 1][1] in quests:
                j += 1
            prev = spotted[k - 1][0] if k else self.anchor
            nxt = spotted[j + 1][0] if j + 1 < len(spotted) else None
            run = sum(gap(spotted[t][0], spotted[t + 1][0]) for t in range(k, j))
            run += (gap(prev, spotted[k][0]) if prev else 0.0) + (gap(spotted[j][0], nxt) if nxt else 0.0)
            walk += max(0.0, run - (gap(prev, nxt) if prev and nxt else 0.0))
            k = j + 1
        return walk

    def speed_insert(self, route, spot, lo=0):
        pts = [(k, n["spot"]) for k, n in enumerate(route) if n.get("spot")]
        seq = ([(-1, self.anchor)] if self.anchor else []) + pts
        if not seq:
            return 0.0, len(route)
        line = lambda p: Epic.gap(p, spot) if p[0] == spot[0] else math.inf
        after = lambda a: seq[a + 1][0] if a + 1 < len(seq) else len(route)
        gaps = [a for i in sorted(range(len(seq)), key=lambda i: line(seq[i][1]))[:INSERT_NEAR] for a in (i - 1, i)]
        best = (math.inf, len(route))
        for a in gaps + [next(a for a in range(len(seq)) if after(a) >= lo)]:
            if a < 0 or after(a) < lo:
                continue
            prev, nxt = seq[a][1], seq[a + 1][1] if a + 1 < len(seq) else None
            cost = self.speed_leg(prev, spot) + (self.speed_leg(spot, nxt) - self.speed_leg(prev, nxt) if nxt else 0.0)
            if cost < best[0]:
                best = (max(0.0, cost), max(seq[a][0] + 1, lo))
        return best

    def speed_tally(self, route):
        sp, levels, kills = self.speed, self.levels(route), self.kills_along(route)
        xp = sec = 0.0
        for k, n in enumerate(route):
            if n["kind"] == "turnin" and n.get("quest") is not None:
                xp += quest_xp(self.by_id[n["quest"]], levels[k], self.cap)
            elif n["kind"] == "objective" and kills[k]:
                bill = sp.kills(None, kills[k], levels[k], self.kill_xp, speedplan.place_of(n.get("step")))
                xp, sec = xp + bill.kills * bill.xp, sec + bill.kills * bill.sec
            sec += sp.busy([n], levels[k])
        walk = planunits.walk_of([n.get("spot") for n in route], self.speed_leg, self.anchor)
        return xp, sec + walk

    def speed_bar(self, route, xp=None):
        sp = self.speed
        xp = self.speed_tally(route)[0] if xp is None else xp
        gap = sp.need(self.level, self.xp_now, self.xp_to_next, self.cap) - xp
        level = min(self.levels(route)[-1], sp.to - 1)
        last = next((n["spot"] for n in reversed(route) if n.get("spot")), None) or self.anchor
        maps = grind_maps([(n.get("step") or {}).get("map") for n in reversed(route)], self.anchor)
        if sp.closing is None:
            return speedplan.Grind(sp.rate_at(level), 0.0, gap)
        camp = sp.closing(last, maps, level, gap) if last else None
        if camp and camp.get("perHour"):
            return speedplan.Grind(camp["perHour"] / 3600.0, camp["walk"], gap, camp.get("map"))
        return speedplan.Grind(0.0, 0.0, gap)

    def speed_time(self, route):
        xp, sec = self.speed_tally(route)
        grind = self.speed_bar(route, xp)
        return sec + grind.cost(grind.gap), grind

    def speed_leg(self, a, b):
        sp = self.speed
        return sp.leg(a, b) if sp.leg else min(self.gap(a, b), speedplan.LEG_MOST) / sp.run

    def speed_judged(self, plan, route):
        if self.speed and self.speed.share is not None:
            return self.speed_round(plan, route)
        if not self.speed or self.judged:
            return False
        self.judged = True
        planreport.report("choose")
        sp = self.speed
        items = self.speed_items(route)
        steps = sp.steps(self.level, self.xp_now, self.xp_to_next, self.cap)
        kept, bars, out, weighed = speedplan.choose(items, steps, sp.floor,sp.back)
        sp.bars = bars
        sp.worth = {q: (it.xp, it.sec, it.level) for q, it in weighed.items()}
        near = [q for q in speedplan.near_line(weighed, bars, sp.floor,weighed) if q not in sp.back]
        base, tried = None, False
        for q in near[:speedplan.TRIALS]:
            base = base or self.speed_tally(route)
            gone = {q} | {i for i, d in plan.items() if q in self.chain_of(d)}
            planreport.ordering("trial")
            trial, _ = self.order({i: d for i, d in plan.items() if i not in gone})
            tried, sp.trials = True, sp.trials + 1
            x2, t2 = self.speed_tally(trial)
            dx, dt = base[0] - x2, base[1] - t2
            lv = weighed[q].level
            bar = speedplan.bar_at(bars, sp.floor,lv)
            if dt <= 0 or speedplan.saved(dx, dt, bar) >= 0:
                out.pop(q, None)
            else:
                out[q] = ("slow", dx, dt, bar, lv)
                weighed[q] = speedplan.priced(items, kept - gone)[q]
        for q, why in out.items():
            self.verdicts[q] = (why, weighed[q], True)
        self.speed_reasons()
        return bool(out) or tried

    def speed_round(self, plan, route):
        sp = self.speed
        if self.rounds >= sp.rounds or (self.rounds and sp.wait_most is not None and self.round_took > sp.wait_most):
            return False
        self.rounds += 1
        planreport.report("choose")
        t0, sp.grind = self.speed_time(route)
        here = {n["quest"] for n in route if n.get("quest") is not None}
        adds = [q for q in dict.fromkeys(list(sp.near) + sorted(self.dropped)) if q not in here and q in self.by_id]
        moves, weighed, out = self.speed_moves(route, adds)
        drops, put, legs, used, camps, out_all = {}, set(), set(), set(), set(), set()
        for value, kind, qs, touched, gone, held, said in moves:
            if touched & legs or gone & used or held & camps:
                continue
            legs, used, camps = legs | touched, used | gone, camps | held
            if kind == "add":
                put |= qs
                continue
            drops.update(said)
            out_all |= gone
            if len(qs) > 1:
                for q in qs:
                    self.mates[q] = len(qs) - 1
        if self.speed_empties(here, out_all, put):
            drops = {}
        for q in adds:
            if q in put:
                continue
            it = weighed[q]
            if it.parent in adds and it.parent not in put:
                self.verdicts.pop(q, None)
                continue
            why = out[q][0] if q in out else ("even", it.xp, it.sec, sp.floor(it.level), it.level)
            if not math.isfinite(it.sec):
                why = ("tried",) + why[1:]
            self.verdicts[q] = (why, it, True)
        if not drops and not put:
            self.speed_reasons()
            return False
        was = dict(self.verdicts)
        for q, (why, it) in drops.items():
            self.verdicts[q] = (why, it, True)
        for q in put:
            self.verdicts.pop(q, None)
        self.speed_reasons()
        new, later = self.closure()
        planreport.ordering("trial")
        began = time.monotonic()
        tried, waiting = self.order(new)
        self.round_took, sp.trials = time.monotonic() - began, sp.trials + 1
        t1, grind = self.speed_time(tried)
        if (grind.excess(), t1) < (sp.grind.excess(), t0):
            sp.grind = grind
            self.dropped = (self.dropped | set(drops)) - put
            self.speed_reasons()
            return new, later, tried, waiting
        self.verdicts = was
        for q in put:
            it = weighed[q]
            self.verdicts[q] = (("tried", it.xp, it.sec, sp.floor(it.level), it.level), it, True)
        self.rounds = sp.rounds
        self.speed_reasons()
        return True

    @staticmethod
    def speed_empties(here, drops, put):
        return bool(here) and not put and not (set(here) - set(drops))

    def speed_moves(self, route, adds):
        sp = self.speed
        items = self.speed_items(route, adds)
        top = max([self.level] + [it.level for it in items.values()])
        zones = {sp.grind.zone} - {None} if sp.grind else set()
        stays = sp.stays() | {n["quest"] for n in route if n.get("quest") and n.get("kind") == "objective"
                              and n["step"].get("remaining") and plansteps.here(n["step"], self.anchor)}
        kept, _, out, weighed = speedplan.choose(items, [(lv, math.inf) for lv in range(self.level, top + 1)], sp.floor,
                                                 stays, here=lambda level: zones)
        out = {q: (why, weighed[q]) for q, why in out.items()}
        here = {n["quest"] for n in route if n.get("quest") is not None}
        spotted = [k for k, n in enumerate(route) if n.get("spot")]
        camp = self.camps_along(route)

        def drop(value, qs, said):
            gone = set(qs) | {i for i in here for q in qs if q in self.chain_of(self.by_id[i])}
            ends = [(spotted[j - 1] if j else -1, k, spotted[j + 1] if j + 1 < len(spotted) else None)
                    for j, k in enumerate(spotted) if route[k].get("quest") in gone]
            legs = frozenset(leg for a, k, b in ends for leg in ((a, k), (k, b)))
            held = frozenset(camp[k] for k, n in enumerate(route) if n.get("quest") in gone and camp[k] is not None)
            return value, "drop", frozenset(qs), legs, frozenset(gone), held, said
        moves = [drop(-sp.saved(why[1], why[2], why[4], True), [q], {q: (why, it)})
                 for q, (why, it) in out.items() if q in here]
        for qs, (xp, sec, lv) in self.speed_sets(route, weighed, set(out) | stays).items():
            if all(set(weighed[q].areas) <= zones for q in qs) and speedplan.at_hand(xp / max(sec, 1e-9), sp.floor(lv)):
                continue
            why = ("set", xp, sec, sp.floor(lv), lv)
            moves.append(drop(-sp.saved(xp, sec, lv, True), qs,
                              {q: (why, speedplan.Item(xp, sec, lv, paid=weighed[q].paid)) for q in qs}))
        for q in adds:
            if weighed[q].parent not in adds and math.isfinite(weighed[q].sec):
                legs, held = self.put_at.get(q, (frozenset(), frozenset()))
                moves.append((sp.saved(weighed[q].xp, weighed[q].sec, weighed[q].level), "add", frozenset([q]), legs,
                              frozenset([q]), held, {}))
        gain = director_rules.PLAN["search_gain"].value
        over = sp.grind and sp.grind.excess() > 0
        moves = sorted((m for m in moves if m[0] > gain or (over and m[1] == "add" and weighed[min(m[2])].xp > 0)),
                       key=lambda m: (-m[0], m[1] != "drop", min(m[2])))
        return moves, weighed, out

    def speed_sets(self, route, weighed, out):
        spotted = [(n["spot"], n.get("quest")) for n in route if n.get("spot")]
        quest = [q for _, q in spotted]
        groups = {}
        for k, p in enumerate(speedplan.clusters([s for s, _ in spotted])):
            if quest[k] is not None:
                groups.setdefault(("place", p), set()).add(quest[k])
        for k, c in enumerate(self.camps_along(route)):
            if c is not None and route[k].get("quest") is not None:
                groups.setdefault(("camp", c), set()).add(route[k]["quest"])
        sets = {}
        for qs in groups.values():
            qs = frozenset(q for q in qs if q in weighed and q not in out)
            if len(qs) < 2 or qs in sets:
                continue
            walk = self.speed_walk_out(spotted, qs)
            sets[qs] = (sum(weighed[q].xp for q in qs), walk + sum(weighed[q].sec - self.walked.get(q, 0.0) for q in qs),
                        max(weighed[q].level for q in qs))
        return sets

    def speed_reasons(self):
        self.skipped = {q: self.speed_said(q, *v) for q, v in self.verdicts.items()}

    def speed_said(self, q, why, item, scaled):
        kind, xp, sec, _, level = why
        sp = self.speed
        if kind in ("even", "tried"):
            return sp.line(kind, {"to": sp.to})
        slower = speedplan.span_said(sec if kind == "full" else -sp.saved(xp, sec, level))
        zone = (self.book.zones.get(item.zone) or {}).get("name")
        if kind == "far" and zone:
            return sp.line("far", {"zone": zone, "slower": slower})
        bar = speedplan.per_hour(sp.bar_shown(level))
        rate = speedplan.per_hour(xp / sec if sec > 0 else 0.0)
        if kind == "set":
            return sp.line("set", {"others": self.mates.get(q, 1), "rate": rate, "bar": bar, "level": level,
                                   "slower": slower})
        if kind == "full":
            return sp.line("full", {"rate": rate, "to": sp.to, "slower": slower}) if scaled else \
                sp.line("full.less", {"to": sp.to, "slower": slower})
        if kind == "chain":
            return sp.line("chain", {"rate": rate, "bar": bar, "level": level, "slower": slower}) if scaled else \
                sp.line("chain.less", {"bar": bar, "level": level, "slower": slower})
        drops = max((c for c in item.paid if c.drop and round(c.kills) >= 1), key=lambda c: c.kills, default=None)
        if drops:
            count, name, chance, _ = drops.drop
            values = {"count": count, "item": name, "chance": speedplan.chance_said(chance),
                      "kills": f"{drops.kills:,.0f}", "rate": rate, "bar": bar, "slower": slower}
            return sp.line("drops" if scaled else "drops.less", values)
        return sp.line("slow", {"rate": rate, "bar": bar, "level": level, "slower": slower}) if scaled else \
            sp.line("slow.less", {"bar": bar, "level": level, "slower": slower})

    def outgrown_in(self, route):
        judged, levels = {}, None
        for k, n in enumerate(route):
            if n["kind"] == "pickup" and n.get("quest") in self.ties:
                levels = levels or self.levels(route)
                judged[n["quest"]] = (self.ticked(self.by_id[n["quest"]], levels[k]), levels[k])
        self.held_in = frozenset(i for i, (yes, _) in judged.items() if yes)
        kept = {b for i in self.held_in for b in self.ties[i]}
        new = {}
        for i, (yes, level) in judged.items():
            out = [b for b in self.ties[i] if b not in kept]
            if not yes and not all(self.ticked(self.by_id[b], self.level) for b in out):
                new[i] = (level, out)
        for i, (level, out) in new.items():
            self.outgrown[i] = (say("both.later.outgrown", {"opener": self.by_id[out[0]]["name"], "level": level}), out)
        self.outgrew = bool(new)
        return self.outgrew

    def after_timed(self, plan):
        out = {i for i in plan if self.together(i) and i not in self.log}
        tied = {}
        for a, b in self.links:
            if a[0] != b[0]:
                tied.setdefault(b[0], set()).add(a[0])
        more = bool(out)
        while more:
            more = False
            for i, q in plan.items():
                if i not in out and (set(self.pre_of(q)) | tied.get(i, set())) & out:
                    out.add(i)
                    more = True
        return out

    def camps_again(self, route):
        near, reckoned = self.anchor, self.levels(route)
        for k, n in enumerate(route):
            if n["kind"] == "objective" and not n["step"].get("game"):
                q = self.by_id[n["quest"]]
                t = self.target_of(q, n["step"])
                s = t and self.objective_at(q, t, near, reckoned[k])
                if s:
                    if n["step"].get("remaining"):
                        s["remaining"] = n["step"]["remaining"]
                    n["step"], n["spot"] = s, spot_of(s)
            near = n.get("spot") or near
        self.shortest_ways(route)

    def shortest_ways(self, route):
        walk = lambda r: planunits.walk_of([m.get("spot") for m in r], self.gap, self.anchor, self.held_of(r))
        for unit in self.units([n for n in route if n["kind"] == "objective"]):
            if len(unit) < 2:
                continue
            slots = [k for k, n in enumerate(route) if any(n is u for u in unit)]
            best = None
            for way in self.shortest_way(unit):
                trial = list(route)
                for k, m in zip(slots, way):
                    trial[k] = m
                if self.feasible(trial):
                    got = walk(trial)
                    if best is None or got < best[0] - plansteps.TIE:
                        best = (got, trial)
            if best:
                route[:] = best[1]
        return route

    @staticmethod
    def target_of(q, step):
        if step.get("part") is not None:
            return next((t for t in q.get("targets", []) if t.get("part") == step["part"]), None)
        same = [t for t in q.get("targets", []) if step.get("target") in (t["name"], t.get("title"))
                and step.get("get") == t.get("get")]
        return next((t for t in same if stepwords.objective(q, t, quest_sentence) == step.get("text")), same[0] if same else None)

    def place_all(self, route, pending, placed, plan, nodes):
        tied = {}
        for a, b in self.links:
            if a[0] != b[0]:
                tied.setdefault(b[0], set()).add(a[0])
        for x, before in list(tied.items()):
            for y in list(before):
                if x in tied.get(y, ()):
                    before.discard(y)
                    tied[y].discard(x)
        while pending:
            progress = False
            for q in list(pending):
                pre = [p for p in self.pre_of(q) + list(tied.get(q["id"], ())) if p in plan and p not in placed]
                if pre or q["id"] in self.held_back:
                    continue
                if self.fit_quest(route, q, nodes[q["id"]], self.first_place(route, q, nodes)):
                    placed.add(q["id"])
                    pending.remove(q)
                    progress = True
                    mine = nodes[q["id"]]
                    planreport.report(placed=mine, at=mine and (mine[-1], sum(len(nodes[i]) for i in placed),
                                                                sum(map(len, nodes.values()))) or None)
            if not progress and self.far_fallback(pending, plan, nodes):
                continue
            if not progress and self.fit_last(route, pending, placed, plan, nodes):
                continue
            if not progress:
                ready = [q for q in pending if not [p for p in self.pre_of(q) if p in plan and p not in placed]
                         and q["id"] not in self.held_back and not self.skill_short(q)]
                at = self.far_tail(route) if self.far_held else len(route)
                level = self.levels(route)[at]
                need = min((n for n in (max([game_level(m) for m in nodes[q["id"]]] + [1]) for q in ready) if n > level),
                           default=None)
                if need is None or need > self.cap:
                    return pending
                route.insert(at, {"kind": "grind", "to": need, "spot": None, "quest": None})
        return []

    def first_place(self, route, q, nodes):
        lo = max([i + 1 for i, m in enumerate(route) if m["kind"] == "turnin" and m["quest"] in set(self.pre_of(q))],
                 default=0)
        if q["id"] in self.late and not self.shared_run(route, nodes[q["id"]]):
            lo = max(lo, max([i + 1 for i, m in enumerate(route) if self.rank(m) < 1], default=0))
        return lo

    def fit_last(self, route, pending, placed, plan, nodes):
        self.soft = True
        try:
            for q in list(pending):
                if [p for p in self.pre_of(q) if p in plan and p not in placed] or q["id"] in self.held_back:
                    continue
                if self.fit_quest(route, q, nodes[q["id"]], self.first_place(route, q, nodes)):
                    placed.add(q["id"])
                    pending.remove(q)
                    self.misfits.pop(q["id"], None)
                    return True
            return False
        finally:
            self.soft = False

    def waiting_why(self, waiting, plan, top, ahead=None):
        ids, tied = {q["id"] for q in waiting}, {}
        for a, b in self.links:
            if a[0] != b[0]:
                tied.setdefault(b[0], set()).add(a[0])
        sure = director_rules.said("reckoned", ahead)

        def own(q):
            lv = max([game_level(m) for m in self.nodes.get(q["id"], ())] + [offered_at(q)])
            return self.held_back.get(q["id"]) or self.skill_said(q) or (
                f"the quest opens at level {lv}, above the game's level cap of {self.cap}" if lv > self.cap
                else f"the quest opens at level {lv}" + (f", and this plan takes you to level {top}" if sure else "")
                if lv > top else None)

        def root(q, seen):
            for p in self.pre_of(q) + sorted(tied.get(q["id"], ())):
                if p in ids and p in plan and p not in seen:
                    r = root(self.by_id[p], seen | {p})
                    if r or own(self.by_id[p]):
                        return r or self.by_id[p]
            return None
        def stopped(q):
            why = self.misfits.get(q["id"]) or ("order",)
            if why[0] == "past":
                return f"the quest closes at level {why[1]}, and the plan passes that level before you can pick it up"
            if why[0] == "late":
                return f"the quest opens at level {why[1]}, and the plan reaches that level only after quests that must come later"
            if why[0] == "fight":
                return f"the {why[1]} suit level {why[2]}, and the plan reaches that level only after the quest is due back"
            if why[0] == "log" and self.speed:
                return self.speed.line("log-full",{"room": self.log_room()})
            if why[0] == "log":
                return f"your quest log is full wherever the plan could pick the quest up ({self.log_room()} quests)"
            if why[0] == "clock":
                return f"the quest gives you {duration(why[1] * 1000)} to finish it, and the plan reckons it takes " \
                       f"{duration(why[2] * 1000)}"
            if tied.get(q["id"]) or any(q["id"] in before for before in tied.values()):
                return "the quest has no place in the order that the quests tied to it need"
            return "the quests that must come before and after it leave it no place in the order"
        out = []
        for q in waiting:
            r = None if self.held_back.get(q["id"]) else root(q, {q["id"]})
            out.append((q, first_needs(r["name"], own(r)) if r else own(q) or stopped(q)))
        return out

    def reasons(self, steps, early=None):
        pickups = {s["quest"]: s for s in steps if s.get("kind") == "pickup"}
        far = lambda a, b: not (a and b) or a[0] != b[0] or math.hypot(a[1] - b[1], a[2] - b[2]) > ELSEWHERE
        towns = self.towns
        visit_reasons(steps, self.zone, towns, early or {}, self.book)
        for k, s in enumerate(steps):
            q = self.by_id.get(s.get("quest"))
            if not q or s.get("kind") not in ("pickup", "turnin", "objective"):
                continue
            here = spot_of(s)
            run = self.dungeon_of(q) if self.dungeon_of else None
            if s["kind"] in ("pickup", "turnin"):
                for bid, pick in pickups.items():
                    b = self.by_id.get(bid)
                    if b and bid != q["id"] and q["id"] in self.pre_of(b) and pick.get("npc") != s.get("npc") \
                            and far(here, spot_of(pick)):
                        stepwords.give(s, "opens", quest=b["name"], npc=pick.get("npc"), place=stepwords.place(pick, towns))
                        break
                g = self.giver(q.get("start" if s["kind"] == "pickup" else "end")) or {}
                if run and g.get("inside"):
                    stepwords.give(s, "within", dungeon=run[1], **({"npc": g.get("name")} if g.get("npc") else {}))
            if s["kind"] == "pickup":
                end = self.giver(q.get("end")) or {}
                turn = next((t for t in steps if t.get("kind") == "turnin" and t.get("quest") == q["id"]), None)
                if not run and not q.get("targets") and end.get("name") and end["name"] in (q.get("objective") or "") and turn:
                    stepwords.give(s, "message", npc=end["name"], place=stepwords.place(turn, towns))
                ts = q.get("targets") or ()
                carried = run and any(q["id"] in (t.get("quests") or ()) for t in steps if t.get("kind") == "dungeon") \
                    and not any(t.get("kind") == "objective" and t.get("quest") == q["id"] for t in steps) \
                    and not (ts and all(t.get("spots") for t in ts))
                if carried:
                    stepwords.give(s, "inside", dungeon=run[1])
                if early_at(steps, k):
                    stepwords.give(s, "early", npc=s.get("npc"))
            if q["id"] in self.late and self.short_handed(q):
                stepwords.give(s, "group")

    def asks_for(self, q):
        return if_offered(q) and (not level_guessed(q) or in_band(q, self.band, self.band_level))

    def maybe_on_the_way(self, route, missing):
        placed = set()
        for q in sorted(missing, key=lambda q: q["id"]):
            maybe = if_offered(q)
            if maybe and not self.asks_for(q):
                continue
            if not (maybe or self.skill_short(q)) or q["id"] in self.log or q["id"] in self.done or \
                    open_to(q, self.side, self.race, self.class_id, self.skills, in_log=False, cap=self.cap, spells=self.spells):
                continue
            turned = {m["quest"]: k for k, m in enumerate(route) if m["kind"] == "turnin"}
            chain = [] if maybe else self.before(q, have=frozenset(turned))[0]
            if chain is None or any(c["id"] not in turned for c in chain):
                continue
            at, who = self.place(q.get("start"))
            if at is None:
                continue
            text = stepwords.pickup(q["name"], who, self.thing(q.get("start")), maybe=maybe)
            step = self.mapped(self.step("pickup", q, text, at, npc=who, min=offered_at(q), **({"maybe": True} if maybe else {}),
                                         face=self.face(self.giver(q.get("start"))), **self.giver_ids(q.get("start"))),
                               q.get("start"))
            if maybe:
                stepwords.give(step, "offer", npc=who, quest=q["name"])
            marked = next((m["step"] for m in route if (m.get("step") or {}).get("giverAt")
                           and plansteps.own_with(m["step"], step)), None)
            if marked:
                step.update(giverAt=[step["inst"], *step["at"][:2]], inst=marked["inst"], at=list(marked["at"]))
            n = {"kind": "pickup", "step": step, "quest": q["id"], "spot": spot_of(step), **({"maybe": True} if maybe else {})}
            levels, roomy = self.levels(route), self.room_from(route)
            fits = lambda i: offered_at(q) <= levels[i] and self.open_at(q, levels[i]) and roomy[i]
            lo = max([k + 1 for k, m in enumerate(route) if plansteps.own_with(m.get("step") or {}, step)]
                     + [turned[c["id"]] + 1 for c in chain], default=0)
            i = self.best_place(route, n["spot"], lo, len(route), fits, placing=n)
            if i is None or self.cost(route, i, n["spot"], n) > ON_THE_WAY:
                continue
            route.insert(i, n)
            placed.add(q["id"])
        return placed

    def build(self):
        planreport.report("offers")
        plan, later = self.closure()
        planreport.report(finds=planreport.offer_finds(plan.values(), self.log))
        plan, later, route, waiting = self.ordered(plan, later)
        crumbs = self.crumbs_passed(route, plan)
        if crumbs:
            self.passed |= set(crumbs)
            self.wanted += crumbs
            planreport.ordering("reorder")
            plan, later, route, waiting = self.ordered(*self.closure())
        top = self.levels(route)[-1] if route else self.level_now()
        waited = self.waiting_why(waiting, plan, top, ahead=sum(n["kind"] != "grind" for n in route))
        later += waited
        why_of = {q["id"]: why for q, why in waited}
        for p, w in sorted(self.pruned.items()):
            later.append((self.by_id[p], leads_up(self.by_id[w]["name"], why_of.get(w, ""))))
            self.chained.add(p)
        missing = [q for q, why in later if asks_offer(why) and q["id"] not in self.chained]
        short = {q["id"]: self.skill_short(q) for q, _ in waited if self.skill_short(q)}
        on_way = self.maybe_on_the_way(route, list({q["id"]: q for q in missing + [self.by_id[i] for i in short]}.values()))
        steps, near, grinds = [], self.anchor, []
        reckoned = self.levels(route)
        kills = self.kills_along(route) if self.speed else None
        for k, n in enumerate(route):
            if n["kind"] == "grind":
                grinds.append({"before": len(steps), "to": n["to"]})
                continue
            if n["kind"] == "objective" and n["step"].get("inPlace") and not n["step"].get("game"):
                q = self.by_id[n["quest"]]
                t = self.target_of(q, n["step"])
                s = t and self.objective_at(q, t, near, reckoned[k])
                if s and s.get("inPlace") and steps and steps[-1].get("map") and steps[-1].get("inst") == s["inst"]:
                    s["map"] = steps[-1]["map"]
                if s:
                    n["step"] = s
            if n["kind"] == "dungeon":
                key, name, door = n["dungeon"]
                ids = n.get("quests", [])
                names = [self.by_id[i].get("name") or f"quest {i}" for i in ids]
                n["step"] = {"kind": "dungeon", "quest": None, "questName": name, "text": stepwords.run(name),
                             **({"forQuest": stepwords.names(names)} if names else {}),
                             "inst": door[0] if door else None, "at": [round(v, 1) for v in door[1:]] if door else None,
                             "quests": ids, "dungeon": key,
                             **({"tuned": max(self.by_id[i].get("level") or 0 for i in ids)} if ids else {})}
                if ids and all(self.nested_of(self.by_id[i]) for i in ids):
                    own = next((m["dungeon"][1] for m in route if m["kind"] == "dungeon" and m["dungeon"][0] in self.runs), None)
                    n["step"]["nested"] = {"quest": stepwords.names(list(dict.fromkeys(self.leads[i] for i in ids))),
                                           "opener": stepwords.names(names), **({"before": own} if own else {})}
            n["step"]["lv"] = reckoned[k]
            if kills and n["kind"] == "objective" and kills[k]:
                n["step"]["planKills"] = kills[k][0]
            if kills is not None and n["kind"] in ("pickup", "turnin", "objective"):
                n["step"]["planBusy"] = round(self.speed.at_spot(n, reckoned[k], kills[k]), 1)
            n["step"].pop("suits", None)
            if n["kind"] == "objective" and n.get("min"):
                n["step"]["suits"] = n["min"]
            if n["kind"] == "objective":
                self.hold_work(n)
            n["step"].pop("leadsTo", None)
            if n["step"].get("quest") in self.leads:
                n["step"]["leadsTo"] = self.leads[n["step"]["quest"]]
            if self.members:
                n["step"]["members"] = sorted(self.who_of(n))
            steps.append(n["step"])
            if n["step"].get("at"):
                near = (n["step"]["inst"], *n["step"]["at"][:2])
        parked = [s for s in steps if s["quest"] in self.parked and s["kind"] != "dungeon"]
        aside = {id(s) for s in parked} | {id(s) for s in steps if s.get("maybe") and any(plansteps.own_with(p, s) for p in parked)}
        for g in grinds:
            s = next((s for s in steps[g["before"]:] if id(s) not in aside), None)
            if s:
                s["grind"] = max(s.get("grind") or 0, g["to"])
        steps = [s for s in steps if id(s) not in aside] + [s for s in steps if id(s) in aside]
        for s in steps[len(steps) - len(aside):]:
            s["aside"] = True
        self.reasons(steps, {id(n["step"]): n["early"] for n in route if n.get("early")})
        self.felt = self.feel(route)[0] if route else 0.0
        planreport.report(finds=planreport.step_finds(steps, self.log))
        wanted = [self.by_id[i] for i in dict.fromkeys(self.wanted) if i in self.by_id]
        speed = None
        if self.speed:
            sp = self.speed
            for s in steps:
                got = sp.worth.get(s.get("quest"))
                if got:
                    s["xps"] = round(got[0] / got[1], 2)
            speed = {"to": sp.to, "bar": sp.bar_shown(self.level),
                     "bars": {str(lv): sp.bar_shown(lv) for lv in sorted(sp.bars)},
                     "need": round(sp.need(self.level, self.xp_now, self.xp_to_next, self.cap)), "trials": sp.trials,
                     "skipped": len(self.skipped)}
        return {"key": self.d["key"], "name": self.d["name"], "steps": steps, "levelTo": top, "grinds": grinds,
                **({"speed": speed} if speed else {}),
                **({"drops": sorted(self.dropping)} if self.dropping else {}),
                "quests": [{"id": q["id"], "name": q["name"], "state": self.state(q["id"])}
                           for q in sorted(plan.values(), key=lambda q: (opens_at(q), q["id"]))],
                "later": [{"id": q["id"], "name": q["name"], "why": why,
                           **({"missing": True} if asks_offer(why) and q["id"] not in self.chained else {}),
                           **({"onWay": True} if q["id"] in on_way else {}),
                           **({"skill": list(short[q["id"]]), "skillName": self.book.skills.get(short[q["id"]][0]),
                               **({"inLog": True} if q["id"] in self.log else {})} if q["id"] in short else {})}
                          for q, why in later],
                "maybe": [q["id"] for q in missing if self.asks_for(q) and q["id"] not in self.log and q["id"] not in self.done
                          and not open_to(q, self.side, self.race, self.class_id, self.skills, in_log=False, cap=self.cap,
                                          spells=self.spells)],
                "asked": len(wanted)}


def kept_in_log(q):
    starts = q.get("start") or ()
    if any(g.get("map") is not None and not (g.get("item") or g.get("inside") or g.get("dead")) for g in starts):
        return None
    if any(g.get("item") for g in starts):
        return "item"
    return "inside" if any(g.get("inside") for g in starts) else "nowhere"


def nothing_inside(q, spots=()):
    starts, ends = q.get("start") or [], q.get("end") or []
    if spots or not starts or not ends:
        return False
    if any(g.get("item") or g.get("inside") or g.get("map") is None for g in starts + ends):
        return False
    own = [t for t in q.get("targets") or () if not t.get("get")]
    if own or q.get("unplaced"):
        return not q.get("unplaced") and all(questitems.got_outside(t) for t in own)
    if not (q.get("next") or q.get("breadcrumbFor")):
        return False
    return not {g.get("name") for g in starts} & {g.get("name") for g in ends}


def dungeon_parts(dungeon, book_, door, to_world, dungeon_of=None):
    door = door or next((p for p in (to_world(e["map"], e["x"], e["y"]) for e in dungeon.get("entrances") or ()) if p), None)
    own = [q["id"] for q in dungeon.get("quests", ())]
    run = (dungeon["key"], dungeon["name"], door)
    spots = {q["id"]: q.get("spots") or () for q in dungeon.get("quests", ())}

    def inside(q):
        if q["id"] in spots:
            return None if nothing_inside(q, spots[q["id"]]) else run
        return dungeon_of(q) if dungeon_of else None
    levels = dungeon.get("levels") or ()
    extra = [q for q in dungeon.get("quests", ()) if q["id"] not in book_.quests]
    return {"wanted": own, "name": f"{dungeon['name']} quest epic", "band": [levels[0], levels[-1]] if levels else None,
            "dungeon_of": inside, "extra": extra, "raids": True, "runs": [dungeon["key"]]}


def dungeon_epic(dungeon, chain, to_world, level, side, class_id, done, log, anchor, door=None, xp=0, race=0, skills=None,
                 dungeon_of=None, **more):
    if not isinstance(chain, QuestBook):
        chain = QuestBook({"quests": {**chain, **{q["id"]: q for q in dungeon.get("quests", ())}}})
    parts = dungeon_parts(dungeon, chain, door, to_world, dungeon_of)
    wanted, name = parts.pop("wanted"), parts.pop("name")
    return QuestPlan(dungeon["key"], name, wanted, chain, to_world, level, xp, side, race, class_id, skills, done, log, anchor,
                     **parts, **more)


def next_in_chains(book_, wanted, done, log, planned, side, race, class_id, skills=None, cap=MAX_LEVEL, spells=None):
    book_ = book_.for_side(side, class_id)
    out, seen = [], set(wanted) | set(planned)
    for qid in wanted:
        for f in book_.followups(qid):
            q = book_.quests.get(f)
            if q and f not in seen and f not in done and f not in log and not open_to(q, side, race, class_id, skills, in_log=False, cap=cap,
                                                                                   spells=spells):
                seen.add(f)
                out.append({"id": f, "name": q["name"]})
    return out


def open_to(q, side, race, class_id, skills=None, *, in_log, cap=MAX_LEVEL, raids=False, needed=False, spells=None):
    if in_log:
        return None
    q = for_side(q, side, class_id)
    why = can_take(q, side, class_id)
    if why:
        return why
    if (q.get("req") or 0) > cap:
        return f"the quest opens at level {q['req']}, above the game's level cap of {cap}"
    if q.get("races") and race and not q["races"] & race:
        return "the quest is for another race"
    skill = q.get("skill")
    if skill and skills is not None and skills.get(skill[0], 0) < (skill[1] if len(skill) > 1 else 1):
        return "the quest needs a profession you don't have"
    why = spell_unmet(q, spells)
    if why:
        return why
    if q.get("repeat") and not needed:
        return "the quest is repeatable"
    if q.get("type") in SKIP_TYPES and not (raids and q["type"] == RAID_TYPE):
        return SKIP_TYPES[q["type"]]
    if q.get("rep"):
        return "the quest needs a reputation with a faction"
    return None


def open_now(q, side, race, class_id, done, log, cap=MAX_LEVEL, spells=None):
    if q["id"] in done or q["id"] in log:
        return False
    if open_to(q, side, race, class_id, None, in_log=False, cap=cap, spells=spells) or closed_by(q, done, log) is not None:
        return False
    return not (q.get("preAll") and not set(q["preAll"]) <= done or q.get("preAny") and not set(q["preAny"]) & done)


def in_band(q, band, level=None):
    top = band[1] if band else level
    return top is None or opens_at(q) <= top + BAND_ABOVE


norm_words = plansteps.norm_words
spot_of = plansteps.spot


def said_fit(said, t):
    want = [norm_words(w) for w in (t.get("text"), t.get("name")) if w]
    return max([len(w) for w in want if w and w in said] + [len(said) for w in want if w and said in w] + [0])


def grind_maps(maps, at):
    return list(maps) + ([mapzones.zone_holding(*at[:3])] if at and len(at) >= 3 else [])


def speed_zones(nodes):
    return tuple(dict.fromkeys((n.get("step") or {}).get("map") or n.get("map") for n in nodes))


def node_spot(n):
    return n["spot"]


def node_reach(n, p):
    return plansteps.reach_of(n["step"], p) if (n.get("step") or {}).get("at") else planunits.apart(n.get("spot"), p)
