# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import bisect
import functools
from collections import Counter, namedtuple
import math
from statistics import NormalDist

import numpy as np
import native

import director_rules
from epic import GROUP_TYPES, fought
from layers import fights_from

KEY = "speed:"
KIND = "speed"
TALK = 10.0
OTHER = 30.0
RUN = 7.0
CLUSTER = 120.0
LEG_MOST = 4200.0
SCREEN_MARGIN = 1.25
NEAR_LINE = 0.25
TRIALS = 1
ZONE_ROUNDS = 4
GROUP_SIZE = 2
KILLS_EXACT = 100000


HANDED_ON = {"pickup": "p", "objective": "o"}


def key_of(to, back=(), share=None, near=(), spare=(), bars=None, part=None, end=None):
    ids = ".".join(str(int(i)) for i in sorted(set(back)))
    lift = f"@{int(end)}" if share is not None and end and end > to else ""
    part = {int(q): k for q, k in (part or {}).items()}
    mine = "=" + ".".join(f"{q}{HANDED_ON.get(part.get(q), '')}" for q in sorted({int(i) for i in share} | set(part))) \
        if share is not None else ""
    if share is not None and near:
        mine += "~" + ".".join(str(int(i)) for i in sorted(set(near)))
    if share is not None and spare:
        mine += "!" + ".".join(str(int(i)) for i in sorted(set(spare)))
    if share is not None and bars:
        mine += "^" + ",".join(f"{int(lv)}-{round(rate * 1000)}" for lv, rate in sorted(bars.items()) if rate)
    return f"{KEY}{int(to)}{lift}{mine}" + (f"+{ids}" if ids else "")


def parse(key):
    if not key or not key.startswith(KEY):
        return None, ()
    head, _, back = key[len(KEY):].partition("+")
    to = head.partition("=")[0].partition("@")[0]
    if not to.isdigit():
        return None, ()
    return int(to), tuple(int(i) for i in back.split(".") if i.isdigit())


def plan_end(key):
    to, _ = parse(key)
    end = key[len(KEY):].partition("+")[0].partition("=")[0].partition("@")[2] if to is not None else ""
    return int(end) if end.isdigit() else to


def _share_parts(key):
    if not parse(key)[0]:
        return None
    head = key[len(KEY):].partition("+")[0].partition("^")[0]
    if "=" not in head:
        return None
    mine, _, spare = head.partition("=")[2].partition("!")
    ids, _, near = mine.partition("~")
    return ids, near, spare


def bars_of(key):
    if not parse(key)[0] or _share_parts(key) is None:
        return {}
    out = {}
    for part in key[len(KEY):].partition("+")[0].partition("^")[2].split(","):
        lv, _, rate = part.partition("-")
        if lv.isdigit() and rate.isdigit():
            out[int(lv)] = int(rate) / 1000.0
    return out


def _marked(text):
    return [(int(i.rstrip("".join(HANDED_ON.values()))), i.lstrip("0123456789")) for i in text.split(".")
            if i.rstrip("".join(HANDED_ON.values())).isdigit()]


def share_of(key):
    parts = _share_parts(key)
    return None if parts is None else tuple(q for q, _ in _marked(parts[0]))


def part_of(key):
    parts = _share_parts(key)
    kinds = {v: k for k, v in HANDED_ON.items()}
    return {} if parts is None else {q: kinds[m] for q, m in _marked(parts[0]) if m in kinds}


def near_of(key):
    parts = _share_parts(key)
    return () if parts is None else tuple(int(i) for i in parts[1].split(".") if i.isdigit())


def spare_of(key):
    parts = _share_parts(key)
    return () if parts is None else tuple(int(i) for i in parts[2].split(".") if i.isdigit())


def is_speed(key):
    return parse(key)[0] is not None


def limited_key(key, level, xp):
    to, back = parse(key)
    if not to or not level or share_of(key) is not None:
        return key
    import gamedata
    end = gamedata.speed_limit(level, to, xp)
    return key_of(end, back) if end < to else key


def start_key(class_id, level, build=None, xp=0):
    import gamedata
    return key_of(gamedata.plan_end(class_id, level, build, xp))


def quest_set(book, zone_levels, level, to, log=(), colour=None, closed=None, reach=None):
    out = [int(i) for i in log if int(i) in book.quests and not (closed and closed(book.quests[int(i)]))]
    zone_of = {}
    for zid, z in book.zones.items():
        band = zone_levels.get(str(zid))
        if band and (band[1] < level or band[0] >= to):
            continue
        for qid in z.get("quests") or ():
            q = book.quests.get(qid)
            if not q or not q.get("level") or (q.get("req") or 1) >= to:
                continue
            if (reach and not reach(q, (level, to))) or (colour and colour(q, level) == "gray") or (closed and closed(q)):
                continue
            out.append(qid)
            zone_of.setdefault(qid, int(zid))
    return list(dict.fromkeys(out)), zone_of


def to_target(steps, grind=None):
    return (sum((s.get("sec") or 0) + (s.get("grindSec") or 0) for s in steps or ())
            + ((grind or {}).get("sec") or 0))


def xp_to(level, into, to, table, cap):
    return max(0.0, sum(table.get(lv) or 0 for lv in range(level, min(to, cap))) - into)


def after_each(level, into, gains, table, cap, grinds=None):
    out = []
    for k, g in enumerate(gains):
        lift = grinds[k] if grinds else None
        if lift and lift > level:
            level, into = min(lift, cap), 0
        into += g or 0
        while level < cap and table.get(level) is not None and into >= table[level]:
            into -= table[level]
            level += 1
        out.append((level, into))
    return out


CUT_ROUNDS = 6


def cut(steps, reckon, to, held=(), whole=None, long=None, spot=None):
    gone, held = {}, set(held)
    name = lambda s: s.get("questName") or s.get("name") or str(s.get("quest"))
    for k in range(CUT_ROUNDS):
        after = reckon(steps)
        end = next((i for i, (lv, _) in enumerate(after) if lv >= to), None)
        if end is None:
            return list(steps), gone
        kept = steps[:end + 1]
        handed = {s.get("quest") for s in kept if s.get("kind") == "turnin"} | held
        begun = {s.get("quest") for s in kept if s.get("quest") is not None and s.get("quest") not in handed
                 and s.get("kind") in ("pickup", "objective")}
        stay = begun & set(whole or ())
        unfinished = begun - stay
        if unfinished and k < CUT_ROUNDS - 1:
            trim, lift = [], 0
            for s in steps:
                if s.get("quest") in unfinished:
                    lift = max(lift, s.get("grind") or 0)
                    continue
                if lift > (s.get("grind") or 0):
                    s = {**s, "grind": lift}
                trim.append(s)
                lift = 0
            only_work = kept[-1].get("kind") == "objective" and not any(
                s.get("quest") and s["quest"] not in unfinished for s in kept)
            if not only_work and (long is None or not long(trim)):
                for s in steps:
                    if s.get("quest") in unfinished:
                        gone.setdefault(s["quest"], name(s))
                steps = trim
                continue
            if whole is not None:
                stay, unfinished = stay | unfinished, set()
        here = spot(kept[-1]) if spot and unfinished else None
        tail = {q: [s for s in steps[end + 1:] if s.get("quest") == q] for q in unfinished}
        talk = {q for q, ss in tail.items() if here is not None and ss and
                all(s.get("kind") == "turnin" and spot(s) == here for s in ss)}
        finished = handed | stay | talk
        for s in steps[end + 1:]:
            if s.get("quest") is not None and s.get("quest") not in finished:
                gone.setdefault(s["quest"], name(s))
        return list(kept) + [s for s in steps[end + 1:] if s.get("quest") in stay | talk | held], gone
    return list(steps), gone


Kills = namedtuple("Kills", "camp kills xp sec drop")


class Grind(namedtuple("Grind", "rate walk gap zone", defaults=(None,))):

    def cost(self, gap):
        return gap / max(self.rate, 1e-9) + self.walked(gap)

    def walked(self, gap):
        return self.walk if gap > 0 else 0.0

    def excess(self):
        return max(0.0, self.gap / max(self.rate, 1e-9) - director_rules.PLAN["grind_most"].value)

    def short(self, bound=None):
        bound = director_rules.PLAN["topup_most"].value if bound is None else bound
        return max(0.0, self.gap - bound * self.rate)


def sittings(seconds, bound=None):
    bound = director_rules.PLAN["topup_most"].value if bound is None else bound
    n = max(1, math.ceil(seconds / bound - 1e-9)) if seconds > 0 else 1
    return [seconds / n] * n


class Item:
    __slots__ = ("xp", "sec", "level", "parent", "zone", "kills", "paid", "areas", "work")

    def __init__(self, xp, sec, level, parent=None, zone=None, kills=(), paid=(), areas=None, work=()):
        self.xp, self.sec, self.level, self.parent, self.zone = float(xp), max(1.0, float(sec)), level, parent, zone
        self.kills, self.paid = tuple(kills), tuple(paid)
        self.areas = tuple(areas) if areas else (zone,)
        self.work = tuple(bool(w) for w in work)[:len(self.areas)] + (False,) * (len(self.areas) - len(tuple(work)))

    def __repr__(self):
        return (f"Item({self.xp:.0f} XP, {self.sec:.0f} s, level {self.level}, after {self.parent}, zone {self.zone}"
                f"{f', {len(self.kills)} kills to price' if self.kills else ''})")


def camp_mobs(lists):
    named = Counter(m for mobs in lists for m in set(mobs))
    return [min(mobs, key=lambda m: (-named[m], m)) if mobs else None for mobs in lists]


def camps(objectives, together=None):
    mob = camp_mobs([mobs for _, mobs in objectives])
    root = list(range(len(objectives)))

    def top(i):
        while root[i] != i:
            root[i] = root[root[i]]
            i = root[i]
        return i
    on = {}
    for j, m in enumerate(mob):
        if m is None:
            continue
        for i in on.get(m, ()):
            if together is None or together(i, j):
                root[top(i)] = top(j)
        on.setdefault(m, []).append(j)
    return [(m, top(k)) if m is not None else None for k, m in enumerate(mob)]


def split(needs, joiner=None):
    out, low = [0.0] * len(needs), 0.0
    for edge in sorted({n for _, n in needs if n > 0}):
        want = [k for k, (_, n) in enumerate(needs) if n >= edge]
        payers = {needs[k][0] for k in want}
        if joiner in payers and len(payers) > 1:
            payers.discard(joiner)
        part = (edge - low) / len(payers)
        for q in payers:
            mine = [k for k in want if needs[k][0] == q]
            for k in mine:
                out[k] += part / len(mine)
        low = edge
    return out


def priced(items, mates=None):
    members = {}
    for q, it in items.items():
        for k, c in enumerate(it.kills):
            members.setdefault(c.camp, []).append((q, k))
    paid = {}
    need = lambda x: (x[0], items[x[0]].kills[x[1]].kills)
    for objs in members.values():
        kept = [x for x in objs if mates is None or x[0] in mates]
        paid.update(zip(kept, split([need(x) for x in kept])))
        for q in dict.fromkeys(x[0] for x in objs if x not in kept):
            mine = [x for x in objs if x[0] == q]
            paid.update(zip(mine, split([need(x) for x in kept + mine], q)[len(kept):]))
    out = {}
    for q, it in items.items():
        if not it.kills:
            out[q] = it
            continue
        bill = tuple(c._replace(kills=paid[(q, k)]) for k, c in enumerate(it.kills))
        out[q] = Item(it.xp + sum(c.kills * c.xp for c in bill), it.sec + sum(c.kills * c.sec for c in bill), it.level,
                      it.parent, it.zone, paid=bill, areas=it.areas, work=it.work)
    return out


def ladder(level, into, to, table, cap, less=0.0):
    out = [[lv, max(0.0, (table.get(lv) or 0) - (into if lv == level else 0))] for lv in range(level, min(to, cap))]
    for row in reversed(out):
        took = min(row[1], less)
        row[1], less = row[1] - took, less - took
    return [tuple(r) for r in out]


def saved(xp, sec, bar):
    if bar <= 0:
        return math.inf if xp > 0 else -sec
    return round(xp / bar - sec, 6)


def at_hand(rate, floor):
    return rate >= director_rules.PLAN["at_hand"].value * floor


def left_at_hand(grinds, left, opened):
    out = []
    for q, (xp, sec, level, areas) in sorted(left.items(), key=lambda kv: str(kv[0])):
        for k, (zone, lo, hi, rate) in enumerate(grinds):
            if (int(lo) < int(hi) and level < int(hi) and areas and set(areas) <= {zone} and opened(q, k)
                    and at_hand(xp / max(sec, 1.0), rate)):
                out.append((q, k))
                break
    return out


def trip_pays(sec, grind):
    return sec <= grind


def failing_zone(poor, home):
    return {p[0] for p in poor} - {home}


def joined(here, more):
    return lambda level: set(here(level)) | set(more(level))


def new_visits(before, after):
    return {v.zone for v in after.visits} - {v.zone for v in before.visits}


def met(need, have, held):
    handed, choice, h = need
    if not all(have(p) for p in handed) or (choice and not any(have(p) for p in choice)):
        return False
    return h is None or held(h)


def choose(items, steps, rate_at, keep=(), clock=None, margin=1.0, here=None, needs=None, pay=None, drop=(), priority=None):
    by_camp = {}
    for q, it in items.items():
        for c in it.kills:
            by_camp.setdefault(c.camp, set()).add(q)
    shared = {q for qs in by_camp.values() if len(qs) > 1 for q in qs}
    mates = set(items)
    while True:
        weighed = priced(items, mates)
        taken, bars, out = pick(weighed, steps, rate_at, keep, clock, margin, here, needs, pay, drop, priority)
        left = (mates & shared) - taken
        if not left:
            return taken, bars, out, weighed
        mates -= left


def pick(items, steps, rate_at, keep=(), clock=None, margin=1.0, here=None, needs=None, pay=None, drop=(), priority=None):
    keep = set(keep) & set(items)
    kids = {}
    for q, it in items.items():
        if it.parent in items:
            kids.setdefault(it.parent, []).append(q)
    need = {q: (needs or {}).get(q) or (([it.parent] if it.parent in items else []), [], None) for q, it in items.items()}

    def ready(taken, q):
        have = lambda p: p in taken or p not in items
        return met(need[q], have, have)
    forced = {}

    def must(q):
        if q not in forced:
            forced[q] = False
            forced[q] = q in keep or any(must(c) for c in kids.get(q, ()))
        return forced[q]
    memo = {}

    def chain(q):
        if q in memo:
            return memo[q]
        memo[q] = (0.0, 1.0)
        it = items[q]
        xp, sec = it.xp, it.sec
        for c in kids.get(q, ()):
            x2, s2 = chain(c)
            if saved(x2, s2, rate_at(items[c].level)) >= 0:
                xp, sec = xp + x2, sec + s2
        memo[q] = (xp, sec)
        return memo[q]
    rate = {q: chain(q)[0] / chain(q)[1] for q in items}
    rank = rate if not priority else {q: r * (1 + priority.get(q, 0) * .25) for q, r in rate.items()}
    order = sorted(items, key=lambda q: (-rank[q], q))
    held = {a for q in items if must(q) for a in items[q].areas}

    def open_at(taken, out, q, lv):
        return q not in taken and not any(a in out for a in items[q].areas) and items[q].level <= lv and ready(taken, q)

    def greedy(out):
        taken = {q for q in items if must(q)}
        got, want, bars = sum(items[q].xp for q in taken), 0.0, {}
        for lv, need in steps:
            want += need * margin
            floor, bar = rate_at(lv), None
            while got < want:
                best = next((q for q in order if open_at(taken, out, q, lv) and saved(*chain(q), floor) >= 0), None)
                if best is None:
                    break
                taken.add(best)
                got, bar = got + items[best].xp, rate[best]
            bars[lv] = bar if bar is not None and got >= want else floor
        return taken, bars
    taken, bars = greedy(set())
    far = {}
    if clock is not None or drop:
        now = clock(taken) if clock is not None else 0.0
        poorest = (lambda z: (pay.get(z, 0.0), str(z))) if pay is not None else str
        for z in sorted({a for q in taken for a in items[q].areas} - held, key=poorest):
            qs = {q for q in taken if z in items[q].areas}
            if not qs or (clock is None and z not in drop):
                continue
            other, more = greedy(set(far) | {z})
            then = clock(other) if clock is not None else now
            if then < now or z in drop:
                far[z] = (now - then, qs)
                taken, bars, now = other, more, then
    tried = set()
    for lv, _ in steps if here is not None else ():
        zones = here(lv)
        for q in order:
            if q in tried or not open_at(taken, far, q, lv) or not set(items[q].areas) <= zones:
                continue
            tried.add(q)
            if at_hand(rate[q], rate_at(lv)):
                taken.add(q)
                bars[lv] = min(bars.get(lv, rate[q]), rate[q])
    out = {}
    for q, it in items.items():
        if q in taken or not ready(taken, q):
            continue
        xp, sec = chain(q)
        gone = next((z for z in it.areas if z in far and q in far[z][1]), None)
        if gone is not None:
            bar = bar_at(bars, rate_at, it.level)
            out[q] = ("far", it.xp, it.xp / max(bar, 1e-9) + far[gone][0], bar, it.level)
            continue
        lost = [(bars[lv], lv) for lv in bars if lv >= it.level] or [(rate_at(it.level), it.level)]
        bar, lv = min(lost)
        out[q] = ("full" if saved(xp, sec, bar) >= 0 else "chain" if xp > it.xp else "slow", xp, sec, bar, lv)
    return taken, bars, out


def climb(level, xp, table, cap=None):
    while (cap is None or level < cap) and table.get(level) and xp >= table[level]:
        xp -= table[level]
        level += 1
    return level, xp


class Visit(namedtuple("Visit", "k zone took top at level xp ends worked partway leg sec gain",
                       defaults=((), (), (), 0.0, 0.0, 0.0))):
    pass


class Topup(namedtuple("Topup", "to xp sec walk camp")):
    pass


class Walked(namedtuple("Walked", "visits clock left seen stood marks end next_level dull", defaults=(None, None, 0.0))):
    pass


def signature(walked, kept):
    return (tuple((v.zone, v.at, tuple(sorted(v.took)), (v.top.to, round(v.top.xp)) if v.top else ())
                  for v in walked.visits), tuple(sorted(kept)))


class Rounds:

    def __init__(self, most=None):
        self.most, self.seen, self.best, self.count = most or ZONE_ROUNDS, set(), None, 0
        self.keys, self.fell = [], False

    def waiting(self, by="next_level_even"):
        even = director_rules.PLAN[by].value
        fit = min((k[2] for k, _ in self.keys if k[0] == 0 and not k[1]), default=math.inf)
        unfit = min((k[2] for k, _ in self.keys if k[0] == 0 and k[1]), default=math.inf)
        return unfit + even < fit

    @staticmethod
    def better(a, b):
        over = lambda k: k[6] if len(k) > 6 else 0.0
        if (over(a) > 0) != (over(b) > 0):
            return over(a) <= 0
        if over(a) > 0 and abs(over(a) - over(b)) >= director_rules.PLAN["next_level_even"].value:
            return over(a) < over(b)
        if a[:2] != b[:2]:
            return a[:2] < b[:2]
        plain = lambda k: bool(k[5]) if len(k) > 5 else False
        if plain(a) != plain(b):
            return not plain(a) if abs(a[2] - b[2]) <= 60 else a[2] < b[2]
        if abs(a[2] - b[2]) >= director_rules.PLAN["next_level_even"].value:
            return a[2] < b[2]
        return a[3:5] < b[3:5]

    def add(self, clock, sign, result, fit=True, near=0.0, soon=0.0, quests=True, dull=0.0):
        self.count += 1
        key = (round(near), not fit, soon, clock, sign, not quests,
               max(0.0, (dull or 0.0) - director_rules.PLAN["grind_most"].value))
        entry = (clock, sign, result, fit, key)
        self.keys.append((key, entry))
        if self.best is None or self.better(key, self.best[4]):
            self.best = entry
        most = director_rules.PLAN["choice_rounds_most"].value
        again = sign not in self.seen and (self.count < self.most or (self.count < most and self.waiting()))
        self.seen.add(sign)
        return again

    def settle(self):
        if self.waiting("unfit_ahead") and self.best[4][0] == 0:
            passing = [(k, e) for k, e in self.keys if k[0] == 0 and k[6] <= self.best[4][6]]
            self.best = min(passing, key=lambda p: p[0][2:5])[1]
            self.fell = self.best[4][1]
        return self.best


class Areas:

    def __init__(self, items, centres, start, leg, level, xp, table, cap=None, ground=None, rate=None, price=None,
                 need=None, needs=None, log=(), kept=None, camp=None, tour=None):
        self.items, self.centres, self.start, self.level, self.xp = items, centres, start, level, xp
        self.table, self.cap, self.legs, self.leg, self.ground, self.rate = table, cap, {}, leg, ground, rate
        self.price, self.need, self.log, self.prices, self.bills = price, need, set(log), {}, {}
        self.camp, self.camps = camp, {}
        near = [(math.hypot(c[1] - start[1], c[2] - start[2]), str(k), k) for k, c in centres.items()
                if start and c[0] == start[0]]
        self.home = min(near)[2] if near else None
        self.needs = {q: (needs or {}).get(q) or (([it.parent] if it.parent in items else []), [], None)
                      for q, it in items.items()}
        self.paths, self.zones, self.touch, self.works = {}, {}, {}, {}
        for q in sorted(items):
            runs = []
            for a, w in zip(items[q].areas, items[q].work):
                if a not in centres:
                    continue
                if runs and runs[-1][0] == a:
                    runs[-1][1] = runs[-1][1] or w
                else:
                    runs.append([a, w])
            path = tuple(a for a, _ in runs)
            if path:
                self.paths[q], self.works[q] = path, tuple(w for _, w in runs)
                self.zones.setdefault(path[0], []).append(q)
                for a in path:
                    self.touch.setdefault(a, set()).add(q)
        self.nowhere = [q for q in sorted(items) if q not in self.paths]
        self.by_level = sorted(items, key=lambda q: (items[q].level, q))
        self.levels = [items[q].level for q in self.by_level]
        self.kept = set(items) if kept is None else set(kept) & set(items)
        self.tour = self.build() if tour is None else list(tour)

    def leg_at(self, a, b, level):
        pa, pb = (self.start if a is None else self.centres[a]), self.centres[b]
        if not pa or a == b:
            return 0.0
        if (a, b) not in self.legs:
            self.legs[(a, b)] = self.leg(pa, pb)
        if self.ground is None:
            return self.legs[(a, b)]
        key = (a, b, int(level))
        if key not in self.legs:
            self.legs[key] = self.ground(pa, pb, int(level))
        return self.legs[(a, b)] + self.legs[key]

    def camp_at(self, prev, z, level, gap, before=False):
        if self.camp is None:
            return (self.rate(level) if self.rate else 0.0), 0.0, None
        if before and z is not None:
            left = (self.start, self.home) if prev is None else (self.centres.get(prev), prev)
            best = None
            for at, maps in [(self.centres.get(z), [z])] + ([(left[0], [left[1]])] if left[0] and left[1] is not None else []):
                got = self.camp(at, maps, int(level), gap) if at else None
                if got and got.get("perHour"):
                    cost = gap / (got["perHour"] / 3600.0) + 2.0 * (got.get("walk") or 0.0)
                    best = (cost, got) if best is None or cost < best[0] else best
            if best is None:
                return 0.0, 0.0, None
            return best[1]["perHour"] / 3600.0, 2.0 * (best[1].get("walk") or 0.0), best[1]
        at = self.centres.get(z)
        if prev is None and self.start:
            prev = self.home
            if z is None:
                z, at, prev = prev, self.start, None
        maps = [z] + ([prev] if prev is not None and prev != z else []) if z is not None else []
        got = self.camp(at, maps, int(level), gap) if at else None
        if got and got.get("perHour"):
            return got["perHour"] / 3600.0, 2.0 * (got.get("walk") or 0.0), got
        return 0.0, 0.0, None

    def topup(self, prev, z, qs, level, xp, done, want, bill, asked, took, begun=()):
        cut = bisect.bisect_right(self.levels, level)
        stuck = not took and not self.opened(level, done, begun)
        if not (asked or stuck):
            return None
        open_ = lambda q: q in want and q not in done and q not in begun and self.ready(q, done, ())
        to = next((self.levels[i] for i in range(cut, len(self.by_level)) if open_(self.by_level[i])), None)
        if to is None or (self.cap and to > self.cap):
            return None
        if len(self.take(qs, to, done, bill)) <= len(took):
            return None
        gap = xp_to(level, xp, to, self.table, self.cap or math.inf)
        sec, walk, camp = self.grind(prev, z, level, xp, gap, True)
        if not math.isfinite(sec):
            return None
        if sec > director_rules.PLAN["topup_most"].value and self.at_hand(prev, z, level, done, want, begun):
            return None
        return Topup(to, gap, sec, walk, camp)

    def at_hand(self, prev, z, level, done, want, begun=()):
        here = {prev if prev is not None else self.home, z}
        cut = bisect.bisect_right(self.levels, level)
        for q in self.by_level[:cut]:
            if q not in want or q in done or q not in self.paths:
                continue
            if q in begun:
                if self.paths[q][begun[q]] in here:
                    return True
            elif self.paths[q][0] in here and self.ready(q, done, ()):
                return True
        return False

    def grind(self, prev, z, level, xp, gap, before=False):
        sec, walk, first, seen, lv, into, left = 0.0, 0.0, None, set(), int(level), xp, gap
        while left > 1e-9:
            room = (self.table.get(lv) or 0) - into
            part = left if room <= 0 or (self.cap and lv >= self.cap) else min(left, room)
            rate, w, camp = self.camp_at(prev, z, lv, part, before)
            if rate <= 0:
                return math.inf, walk, first
            sec, left, lv, into = sec + part / rate, left - part, lv + 1, 0.0
            mark = ((camp or {}).get("name"), (camp or {}).get("map"))
            walk += 0.0 if mark in seen else w
            seen.add(mark)
            first = first or camp
        return sec, walk, first

    def opened(self, level, done, begun=()):
        cut = bisect.bisect_right(self.levels, level)
        return any(q not in done and (q in begun or self.ready(q, done, ())) for q in self.by_level[:cut])

    def bill(self, want):
        key = frozenset(want)
        if key not in self.bills:
            self.bills[key] = {q: tuple(c.kills for c in it.paid) for q, it in priced(self.items, key).items()}
        return self.bills[key]

    def worth(self, q, level, kills=()):
        key = (q, level, kills)
        if key not in self.prices:
            it = self.items[q]
            self.prices[key] = self.price(q, level, kills) if self.price else (
                it.xp + sum(n * c.xp for n, c in zip(kills, it.kills)), it.sec + sum(n * c.sec for n, c in zip(kills, it.kills)))
        return self.prices[key]

    def left_at_hand(self, walked, left):
        done = {q for v in walked.visits for q in v.ends}
        got = left_at_hand(self.grinds(walked), {q: (it.xp, it.sec, it.level, it.areas) for q, it in left.items()},
                           lambda q, k: q in self.items and self.ready(q, done, ()))
        return [q for q, _ in got]

    def poor_trips(self, walked):
        vs, bill, out = walked.visits, self.bill(self.kept), []
        for k in range(len(vs)):
            v = vs[k]
            if k == 0 and v.zone == self.home:
                continue
            xp = v.gain + sum(self.worth(q, v.at, bill.get(q, ()))[0] for q in v.took if q not in v.ends)
            sec = v.leg + v.sec + (vs[k + 1].leg if k + 1 < len(vs) else 0.0)
            if k == 0:
                ground, walk, _ = self.grind(None, None, self.level, self.xp, xp)
            else:
                before = vs[k - 1]
                ground, walk, _ = self.grind(vs[k - 2].zone if k > 1 else None, before.zone, before.level, before.xp,
                                             xp)
            if not trip_pays(sec, ground + walk):
                out.append((v.zone, xp, v.at))
        return out

    def before_next(self, poor):
        return [p for p in poor if p[2] <= self.level]

    def ready(self, q, done, here):
        if q in self.log:
            return True
        return met(self.needs[q], lambda p: p in done or p in here or p not in self.items,
                   lambda h: h not in self.items or h in here or (h in self.log and h not in done))

    def take(self, qs, level, done, bill):
        out, here, handed = [], set(), set()
        rate = lambda q: self.worth(q, level, bill.get(q, ()))
        while True:
            wave = [q for q in qs if q not in here and self.items[q].level <= level and self.ready(q, done, handed)]
            if not wave:
                return out
            wave.sort(key=lambda q: (-rate(q)[0] / max(rate(q)[1], 1e-9), q))
            out += wave
            here.update(wave)
            handed.update(q for q in wave if len(self.paths.get(q, ())) <= 1)

    def replay(self, tour=None, taken=None, start=None, marks=False):
        tour = self.tour if tour is None else tour
        want = self.kept if taken is None else set(taken)
        left = {z: [q for q in qs if q in want] for z, qs in self.zones.items()}
        late = [q for q in self.nowhere if q in want]
        level, xp, got, clock, prev, done, visits, seen = self.level, self.xp, 0.0, 0.0, None, set(), [], {}
        reached, bill, stood, first, step = self.need is not None and self.need <= 0, self.bill(want), [], 0, {}
        dull = 0.0
        upto = None
        if start is not None:
            first, (level, xp, got, clock, prev, held, kept_left, reached, steps, upto, dull), visits, stood = start
            done, left, visits, stood, step = set(held), dict(kept_left), list(visits), list(stood), dict(steps)
        saved = [] if marks else None
        mark = lambda: ((level, xp, got, clock, prev, frozenset(done), dict(left), reached, dict(step), upto, dull),
                        len(visits))

        def rose():
            nonlocal upto
            if upto is None and level > self.level:
                upto = clock

        def begun(took, at):
            nonlocal clock
            work = 0.0
            for q in took:
                work += 0.0 if reached else self.worth(q, at, bill.get(q, ()))[1]
            clock += work
            return work

        def handed(took, at):
            nonlocal level, xp, got, reached
            gain = 0.0
            for q in took:
                x = self.worth(q, at, bill.get(q, ()))[0]
                level, xp = climb(level, xp + x, self.table, self.cap)
                got, gain = got + x, gain + x
                reached = reached or (self.need is not None and got >= self.need)
                rose()
            done.update(took)
            return gain
        for k in range(first, len(tour)):
            z, top = tour[k]
            if marks:
                saved.append(mark())
            stood.append(level)
            for q in self.zones.get(z, ()) if start is None else ():
                if q not in want and q not in seen and self.items[q].level <= level:
                    seen[q] = level
            qs = left.get(z) or []
            going = [q for q in qs if q in step]
            fresh = [q for q in qs if q not in step]
            took = self.take(fresh, level, done, bill) if fresh else []
            up = None
            if fresh and (top or not took) and not reached:
                up = self.topup(prev, z, fresh, level, xp, done, want, bill, top, took, step)
            if not took and not going and up is None:
                continue
            leg = 0.0 if reached else self.leg_at(prev, z, level)
            clock += leg
            if up:
                if upto is None and up.to > self.level:
                    share = up.sec * min(1.0, (self.table.get(level, 0) - xp) / max(up.xp, 1e-9))
                    upto, dull = clock + up.walk + share, dull + share
                clock, got, level, xp = clock + up.sec + up.walk, got + up.xp, up.to, 0.0
                reached = self.need is not None and got >= self.need
                took = self.take(fresh, level, done, bill)
            at, ends, worked, partway = level, [], [], []
            work = begun(took, at)
            for q in going + took:
                step[q] = step.get(q, 0) + 1
                if step[q] < len(self.paths[q]):
                    left[self.paths[q][step[q]]] = left.get(self.paths[q][step[q]], []) + [q]
                    if any(self.works[q][:step[q]]):
                        (partway if any(self.works[q][step[q]:]) else worked).append(q)
                else:
                    ends.append(q)
                    del step[q]
            gain = handed(ends, at)
            left[z] = [q for q in qs if q not in done and q not in step]
            visits.append(Visit(k, z, tuple(going + took), up, at, level, xp, tuple(ends), tuple(worked),
                                tuple(partway), leg, work, gain))
            prev = z
        if marks:
            saved.append(mark())
        rest = self.take(late, level, done, bill)
        begun(rest, level)
        handed(rest, level)
        end = level
        if self.need is not None and not reached:
            gap = self.need - got
            ends = (visits[-2].zone if len(visits) > 1 else None, visits[-1].zone) if visits else (None, None)
            sec, walk, _ = self.grind(*ends, level, xp, gap)
            if upto is None and level == self.level:
                share = sec * min(1.0, (self.table.get(level, 0) - xp) / max(gap, 1e-9))
                upto, dull = clock + walk + share, dull + share
            clock += sec + walk
            end = climb(level, xp + gap, self.table, self.cap)[0]
        return Walked(visits, clock, [q for qs in left.values() for q in qs] + [q for q in late if q not in done], seen,
                      stood, saved, end, clock if upto is None else upto, dull)

    @staticmethod
    def standing(walked):
        last = len(walked.visits) - 1
        return [(walked.stood[v.k] if v.k < len(walked.stood) else v.at,
                 max(v.level, walked.end or 0) if k == last else v.level, v) for k, v in enumerate(walked.visits)]

    @staticmethod
    def stands(walked, level):
        vs = Areas.standing(walked)
        if not vs:
            return None
        k = next((k for k, (lo, hi, _) in enumerate(vs) if lo <= level <= hi), 0 if level < vs[0][0] else len(vs) - 1)
        return (vs[k - 1][2].zone if k else None), vs[k][2].zone

    def local(self, walked):
        def rate(level):
            key = self.stands(walked, level) or (None, None)
            if (key, level) not in self.camps:
                self.camps[(key, level)] = self.camp_at(*key, level, self.table.get(level) or 1.0)[0]
            return self.camps[(key, level)]
        return rate

    def here(self, walked):
        out = {}
        for zone, lo, hi, _ in self.grinds(walked):
            for lv in range(int(lo), int(hi)):
                out.setdefault(lv, set()).add(zone)
        return lambda level: out.get(level, set())

    def grinds(self, walked):
        out = []
        rate = lambda camp: (camp.get("perHour") or 0.0) / 3600.0

        def zone(camp, level):
            if camp.get("map") is not None:
                return camp.get("map")
            return (self.stands(walked, level) or (None, self.home))[1]
        for v in walked.visits:
            if v.top and v.top.camp:
                lo = walked.stood[v.k] if v.k < len(walked.stood) else v.at
                out.append((zone(v.top.camp, lo), lo, v.top.to, rate(v.top.camp)))
        if walked.end:
            vs = walked.visits
            lo = vs[-1].level if vs else self.level
            camp = self.camp_at(vs[-2].zone if len(vs) > 1 else None, vs[-1].zone if vs else None, lo,
                                self.table.get(lo) or 1.0)[2]
            if camp:
                out.append((zone(camp, lo), lo, walked.end, rate(camp)))
        return out

    def detours(self, walked):
        vs, out = walked.visits, []
        for k, v in enumerate(vs):
            after = vs[k + 1] if k + 1 < len(vs) else None
            if after is None:
                out.append(v.leg)
                continue
            direct = self.leg_at(vs[k - 1].zone if k else None, after.zone, v.at) if after.leg else 0.0
            out.append(max(0.0, v.leg + after.leg - direct))
        return out

    def pays(self, walked):
        xp, sec = {}, {}
        for v, trip in zip(walked.visits, self.detours(walked)):
            xp[v.zone] = xp.get(v.zone, 0.0) + v.gain
            sec[v.zone] = sec.get(v.zone, 0.0) + v.sec + trip
        return {z: xp[z] / sec[z] if sec[z] > 0 else math.inf for z in xp}

    def trips(self, walked):
        bill, out = self.bill(self.kept), {}
        for v, trip in zip(walked.visits, self.detours(walked)):
            if trip <= 0 or not v.took:
                continue
            secs = {q: self.worth(q, v.at, bill.get(q, ()))[1] for q in v.took}
            total = sum(secs.values())
            for q, s in secs.items():
                out[q] = out.get(q, 0.0) + trip * (s / total if total > 0 else 1.0 / len(secs))
        return out

    def working(self, z):
        mine = self.touch.get(z, ())
        return self.kept if any(q in self.kept for q in mine) else self.kept | set(mine)

    def fixed_visits(self, tour, z):
        zones = [a for a, _ in tour] + [z]
        if len(set(zones)) != len(zones) or any(q in self.kept for q in self.nowhere):
            return None
        want = self.working(z)
        bill = self.bill(want)
        visits, legs, prev = [], [], None
        for area in zones:
            qs = self.touch[area] & want
            if not qs or any(len(self.paths[q]) != 1 for q in qs):
                return None
            if any((given or choices or held is not None) for given, choices, held in (self.needs[q] for q in qs)):
                return None
            took = self.take(qs, self.level, set(), bill)
            if len(took) != len(qs):
                return None
            work, gains = 0.0, []
            for q in took:
                gain, seconds = self.worth(q, self.level, bill.get(q, ()))
                gains.append(gain)
                work += seconds
            visits.append((work, gains))
            legs.append((self.leg_at(prev, area, self.level), self.leg_at(prev, z, self.level),
                         self.leg_at(z, area, self.level)))
            prev = area
        limit = self.table.get(self.level) if self.cap is None or self.level < self.cap else None
        clocks = native.call("visit_clocks", visits, legs, self.xp, limit or None, self.need)
        if clocks is None:
            return None
        best = None
        for i, (clock, got, into) in enumerate(clocks):
            if self.need is not None and got < self.need:
                ends = (zones[-2], z) if i == len(tour) else (z if i == len(tour) - 1 else zones[-3], zones[-2])
                sec, walk, _ = self.grind(*ends, self.level, into, self.need - got)
                clock += sec + walk
            if best is None or clock < best[0]:
                best = clock, i
        i = best[1]
        return tour[:i] + [(z, False)] + tour[i:]

    def placed(self, tour, z, again=False, tops=(False, True)):
        fast = None
        if len(tour) >= 2 and not again and False in tops and native.available("visit_clocks"):
            fast = self.fixed_visits(tour, z)
            if fast is not None and native.MODE != "check":
                return fast
        want, best = self.working(z), None
        mine = set(self.touch[z])
        base = self.replay(tour, want, marks=True)
        before = set(base.left) & mine
        sought = before if again else mine & want
        high = max([self.items[q].level for q in sought], default=0)
        low = min([self.items[q].level for q in sought], default=math.inf)
        for i in range(len(tour) + 1):
            state, seen = base.marks[i]
            stand = state[0]
            for top in tops:
                if (top and high <= stand) or (not top and low > stand and i < len(tour)):
                    continue
                trial = tour[:i] + [(z, top)] + tour[i:]
                walked = self.replay(trial, want, (i, state, base.visits[:seen], base.stood[:i]))
                if (again and not (set(walked.left) & mine) < before) or \
                        (not again and not any(v.k == i for v in walked.visits)):
                    continue
                if best is None or (walked.clock, top) < best[0]:
                    best = ((walked.clock, top), trial, {v.k for v in walked.visits if v.zone == z})
        if fast is not None and (best is None or fast != best[1]):
            raise AssertionError("Leveling visit choice differs from replay")
        if best is None:
            return tour if again else tour + [(z, False)]
        return [e for k, e in enumerate(best[1]) if e[0] != z or k in best[2]] if again else best[1]

    def build(self):
        order = sorted(self.touch, key=lambda z: (min(self.items[q].level for q in self.touch[z]), str(z)))
        tour = []
        for z in order:
            tour = self.placed(tour, z)
        tour = self.grown(tour, order)
        for z in order:
            if any(e == (z, True) for e in tour):
                trial = self.grown(self.placed([e for e in tour if e[0] != z], z, tops=(False,)), order, (False,))
                if self.replay(trial).clock <= self.replay(tour).clock:
                    tour = trial
        changed = True
        while changed:
            changed, walked = False, {}
            for k, (z, top) in enumerate(tour):
                twice = sum(e[0] == z for e in tour) > 1
                if not (twice or top):
                    continue
                want = self.working(z)
                key = frozenset(want)
                if key not in walked:
                    walked[key] = self.replay(tour, want, marks=True)
                base = walked[key]
                state, seen = base.marks[k]
                trials = ([tour[:k] + tour[k + 1:]] if twice else []) + \
                    ([tour[:k] + [(z, False)] + tour[k + 1:]] if top else [])
                trial = next((t for t in trials if self.replay(t, want, (k, state, base.visits[:seen], base.stood[:k])
                                                               ).clock <= base.clock), None)
                if trial is not None:
                    tour, changed = trial, True
                    break
        return self.tidied(tour)

    def grown(self, tour, order, tops=(False, True)):
        for _ in range(len(self.items)):
            grown, walked = False, {}
            for z in order:
                want = self.working(z)
                key = frozenset(want)
                if key not in walked:
                    walked[key] = self.replay(tour, want)
                if set(walked[key].left) & self.touch[z]:
                    more = self.placed(tour, z, True, tops)
                    if more is not tour:
                        tour, grown, walked = more, True, {}
            if not grown:
                break
        return tour

    def tidied(self, tour):
        keep, walked = set(), {}
        for z in dict.fromkeys(e[0] for e in tour):
            want = self.working(z)
            key = frozenset(want)
            if key not in walked:
                walked[key] = self.replay(tour, want)
            ks = {v.k for v in walked[key].visits if v.zone == z}
            keep |= ks or {next(k for k, e in enumerate(tour) if e[0] == z)}
        return [e for k, e in enumerate(tour) if k in keep]

    def visits(self):
        return self.replay().visits

    def clock(self, taken=None):
        return self.replay(None, taken).clock


def bar_at(bars, rate_at, level):
    return bars.get(level) or rate_at(level)


def near_line(items, bars, rate_at, which):
    near = []
    for q in which:
        it = items[q]
        bar = bar_at(bars, rate_at, it.level)
        if bar > 0 and abs(it.xp / it.sec / bar - 1) <= NEAR_LINE:
            near.append((abs(it.xp / it.sec / bar - 1), q))
    return [q for _, q in sorted(near)]


def clusters(spots, reach=CLUSTER):
    n = len(spots)
    parent = list(range(n))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    by_inst = {}
    for k, s in enumerate(spots):
        by_inst.setdefault(s[0], []).append(k)
    for ks in by_inst.values():
        pts = np.array([[spots[k][1], spots[k][2]] for k in ks], float)
        for a in range(len(ks)):
            d = np.hypot(pts[a + 1:, 0] - pts[a, 0], pts[a + 1:, 1] - pts[a, 1])
            for b in np.nonzero(d <= reach)[0]:
                ra, rb = root(ks[a]), root(ks[a + 1 + int(b)])
                if ra != rb:
                    parent[ra] = rb
    return [root(k) for k in range(n)]


def place_walks(spots, owners, kept=None):
    if not spots:
        return {}
    place = clusters(spots)
    out, members = {}, {}
    for k, p in enumerate(place):
        members.setdefault(p, []).append(k)
    arr = np.array([[s[1], s[2]] for s in spots], float)
    inst = np.array([s[0] for s in spots])
    pl = np.array(place)
    held = np.ones(len(spots), bool) if kept is None else np.array([o in kept for o in owners], bool)
    for p, ks in members.items():
        others = np.nonzero((inst == spots[ks[0]][0]) & (pl != p) & held)[0]
        if not len(others):
            continue
        near = [(float(np.min(d)), k, int(others[np.argmin(d)]))
                for k in ks for d in [np.hypot(arr[others, 0] - arr[k, 0], arr[others, 1] - arr[k, 1])]]
        _, k, j = min(near)
        sharing = sorted({owners[i] for i in ks})
        for q in sharing:
            out.setdefault(q, []).append((spots[j], spots[k], 1.0 / len(sharing)))
    return out


def place_trips(spots, owners, walks=None):
    walks = place_walks(spots, owners) if walks is None else walks
    return {q: sum(min(2 * math.hypot(a[1] - b[1], a[2] - b[2]), LEG_MOST) * share for a, b, share in ws)
            for q, ws in walks.items()}


def count_of(node):
    step = node.get("step") or node
    count = step.get("remaining") or step.get("count") or node.get("count")
    return max(1, int(count)) if isinstance(count, (int, float)) else 1


def place_of(step):
    if not step or step.get("inst") is None or not step.get("spawns"):
        return None
    return tuple((step["inst"], float(p[0]), float(p[1])) for p in step["spawns"])


def stands_at(step):
    if not step or step.get("inst") is None or not step.get("at") or len(step["at"]) < 2:
        return None
    return (step["inst"], float(step["at"][0]), float(step["at"][1]))


def hold_from(mob_level, above_at):
    level = fights_from(mob_level, director_rules.SOLO["pet_above"].value)
    while level < fights_from(mob_level, 0) and mob_level - level > above_at(level):
        level += 1
    return level


class Speed:

    def __init__(self, to, rate_at, kill_seconds, back=(), zone_of=None, class_xp=0.0, run=RUN, elites=None,
                 drop_rate=None, share=None, mob_level=None, leg=None, near=(), rounds=0, closing=None, wait_most=None,
                 spare=(), escort=None, ground=None, bars=None, part=None, stand=None, crowd=None, fights=None,
                 fight=None, capacity=None, above=None, strength=None, pulls=None, pull_level=None):
        self.to, self.rate_at, self.kill_seconds, self.mob_level = int(to), rate_at, kill_seconds, mob_level
        self.capacity = capacity
        self.above = director_rules.SOLO["above"].value if above is None else above
        self.strength, self.held = strength, {}
        self.crowding = {}
        self.fight, self.fights = fight, fights
        self.local = None
        self.crowd, self.crowds = crowd, {}
        self.pulls, self.pull_level = pulls or {}, pull_level
        self.stand, self.spots, self.stood = stand, None, {}
        self.part = dict(part or {})
        self.ground = ground
        self.run_bars = dict(bars or {})
        self.closing = closing
        self.escort = escort
        self.grind = None
        self.wait_most = wait_most
        self.leg = leg
        self.share = None if share is None else set(share)
        self.near, self.rounds = tuple(near or ()), int(rounds or 0)
        self.spare = set(spare or ())
        self.back, self.zone_of, self.class_xp, self.run = set(back), dict(zone_of or {}), float(class_xp or 0), run or RUN
        self.elites, self.drop_rate = elites, drop_rate
        self.solo = {}
        self.bars = {}
        self.worth = {}
        self.trials = 0
        self.lines = {}

    def kinds(self, q):
        kind = self.part.get(q)
        return None if kind is None else ("pickup",) if kind == "pickup" else ("pickup", "objective")

    def stays(self):
        return self.back | set(self.part)

    def last(self):
        return self.to - 1 if self.share is None else math.inf

    def floor(self, level):
        if self.grind:
            return self.grind.rate
        if self.run_bars.get(level):
            return self.run_bars[level]
        return self.local(level) if self.local else self.rate_at(level)

    def saved(self, xp, sec, level, held=False):
        g = self.grind
        if g is None:
            return saved(xp, sec, bar_at(self.bars, self.rate_at, level))
        without, within = (g.gap + xp, g.gap) if held else (g.gap, g.gap - xp)
        usual = saved(xp, sec - (g.walked(without) - g.walked(within)), self.floor(level))
        if held and without / max(g.rate, 1e-9) > director_rules.PLAN["grind_most"].value:
            return max(0.0, usual)
        return usual

    def bar_shown(self, level):
        return round(bar_at(self.bars, self.floor, level), 2)

    def line(self, key, values):
        import words
        if key not in self.lines:
            said = words.table()
            self.lines[key] = said[f"both.speed.{key}"]
        return words.fill(self.lines[key], values)

    def alone(self, q, level=1):
        qid = q.get("id")
        if (qid, level) in self.solo:
            return self.solo[(qid, level)]
        why = None
        if q.get("type") in GROUP_TYPES or (q.get("group") or 0) >= GROUP_SIZE:
            why = self.line("group", {})
        elif self.elites and max(self.elites(q)) >= director_rules.SOLO["elite_share"].value:
            why = self.line("elite", {})
        elif self.takes_at(q) >= self.to:
            why = self.line("high", {"mob": math.ceil(self.work_level(q)), "level": self.takes_at(q)})
        elif (self.capacity_at(self.work_at(q, level)) is not None
              and self.at_once(q, level) > self.capacity_at(self.work_at(q, level))):
            levels = [lv for lv in (self.target_level(q, t) for t in q.get("targets") or () if fought(t)) if lv]
            why = self.line("crowd", {"count": f"{self.at_once(q, level):.1f}", "mob": math.ceil(max(levels, default=0)),
                                      "capacity": f"{self.capacity_at(self.work_at(q, level)):g}"})
        self.solo[(qid, level)] = why
        return why

    def work_at(self, q, level, hold=None):
        from questplan import opens_at
        hold = self.takes_at(q) if hold is None else hold
        return max(level, min(max(opens_at(q), hold), self.to - 1))

    def target_level(self, q, t):
        known = [lv for lv in (self.mob_level(m) for m in t.get("mobs") or ()) if lv] if self.mob_level else []
        return max(known) if known else q.get("level") or 0

    def pull_count(self, mobs, count, level):
        mapped = self.crowd(level)(mobs, count, None, True)
        if not mapped or level != self.pull_level or len(mobs) != 1:
            return mapped
        samples = self.pulls.get(mobs[0], ())
        if len(samples) < 3:
            return mapped
        total = sum(max(size, mapped + 1) if lost else size for size, lost in samples)
        estimate = (4 * mapped + total) / (4 + len(samples))
        if samples.count((1, False)) < 2:
            return max(mapped, estimate)
        return max(2 if mapped >= 3 else 1, estimate)

    def at_once(self, q, level=1):
        at = max(1, int(self.work_at(q, level)))
        key = (q.get("id"), at)
        if key not in self.crowding:
            most = 0.0
            for t in q.get("targets") or ():
                if self.crowd and fought(t) and t.get("mobs"):
                    most = max(most, self.pull_count([str(m) for m in t["mobs"]], t.get("count") or 1, at))
            self.crowding[key] = most
        return self.crowding[key]

    def work_level(self, q, there=None):
        if not self.mob_level:
            return None
        levels = []
        for t in q.get("targets") or ():
            if fought(t):
                known = [lv for lv in (self.mob_level(m) for m in t["mobs"]) if lv]
                levels.append(max(known) if known else q.get("level") or 0)
        if self.stand and self.spots:
            if q.get("id") not in self.stood:
                self.stood[q.get("id")] = max([self.stand(s) for s in self.spots(q)], default=0.0)
            levels += [self.stood[q.get("id")]] if self.stood[q.get("id")] else []
        if self.stand and there is not None:
            if there not in self.stood:
                self.stood[there] = self.stand(there)
            levels += [self.stood[there]] if self.stood[there] else []
        return max(levels) if levels else None

    def takes_at(self, q, there=None):
        level = self.work_level(q, there)
        if level is None:
            return 0
        if level not in self.held:
            self.held[level] = hold_from(level, self.above_at)
        return self.held[level]

    def above_at(self, level):
        s = self.strength(level) if self.strength else None
        return s["above"] if s else self.above

    def capacity_at(self, level):
        s = self.strength(level) if self.strength else None
        return s["capacity"] if s else self.capacity

    def too_rare(self, q):
        from itemsources import COUNT_ON
        needs = [n for n in (self.drop_need(t, t.get("mobs")) for t in q.get("targets") or ()) if n and n[2] < COUNT_ON]
        if not needs:
            return None
        count, item, chance, kills = max(needs, key=lambda n: n[3])
        return self.line("rare", {"count": count, "item": item, "chance": chance_said(chance),
                                       "kills": f"{kills:,.0f}"})

    def drop_need(self, t, mobs):
        if t.get("kind") != "loot" or not self.drop_rate or not mobs:
            return None
        import gamedata
        item = gamedata.quest_item_id(t.get("name"))
        rates = [r for r in (self.drop_rate(item, m) for m in mobs) if r] if item else []
        if not rates:
            return None
        count, chance = max(1, int(t.get("count") or 1)), sum(rates) / len(rates)
        return count, t.get("name"), chance, drop_kills(count, chance, director_rules.PLAN["drop_luck"].value)

    def steps(self, level, into, table, cap):
        return ladder(level, into, self.to, table, cap, self.class_xp)

    def need(self, level, into, table, cap):
        return sum(n for _, n in self.steps(level, into, table, cap))

    def busy(self, nodes, level):
        return sum((TALK if n["kind"] in ("pickup", "turnin")
                    else self.other(n) if n["kind"] == "objective" and not n.get("kills") else 0.0) + self.fought(n, level)
                   for n in nodes)

    def other(self, node):
        walk = self.escort(node.get("step") or node) if self.escort else None
        return OTHER * count_of(node) if walk is None else walk

    def fought(self, node, level):
        kind = node.get("kind")
        if not self.fights or kind not in ("pickup", "turnin", "objective") or (kind == "objective" and node.get("kills")):
            return 0.0
        there = stands_at(node.get("step"))
        spots = node.get("spots") or place_of(node.get("step")) or ((node["spot"],) if node.get("spot") else ())
        if not spots and there is None:
            return 0.0
        count = count_of(node) if kind == "objective" else 1
        key = ("fights", tuple(tuple(s[:3]) for s in spots), count, int(level), there)
        if key not in self.crowds:
            self.crowds[key] = self.fights(int(level))([tuple(s[:3]) for s in spots], count, there)
        return self.crowds[key]

    def at_spot(self, node, level, got=None):
        sec = self.busy([node], level)
        if got:
            sec += got[0] * self.kills(None, got, level, None, place_of(node.get("step"))).sec
        return sec

    def kills(self, camp, got, level, kill_xp, spawns=None):
        sec = (self.fight(level, got, spawns) if self.fight else self.kill_seconds(level, got[1])) + \
            self.crowded(got, level, spawns)
        return Kills(camp, got[0], kill_xp(level, got[1]) if kill_xp else 0.0, sec, got[3])

    def crowded(self, got, level, spawns=None):
        if not self.crowd or not got[2]:
            return 0.0
        spawns = tuple(tuple(s[:3]) for s in spawns) if spawns else None
        key = (tuple(got[2]), math.ceil(got[0] or 1), int(level), spawns)
        if key not in self.crowds:
            self.crowds[key] = self.crowd(int(level))(got[2], got[0], spawns)
        rule = director_rules.CROWD
        past = (level - got[1] - rule["levels"].value) / rule["taper"].value
        share = 1.0 if past <= 0 else 0.0 if past >= 1 else 0.5 * (1 + math.cos(math.pi * past))
        return self.crowds[key] * share


@functools.lru_cache(maxsize=4096)
def drop_kills(count, chance, luck):
    if chance >= 1:
        return float(count)
    first = chance ** count
    if first > 0 and count / chance <= KILLS_EXACT:
        k, pmf, cdf = count, first, 0.0
        while True:
            cdf += pmf
            if cdf >= luck:
                return float(k)
            pmf *= k / (k + 1 - count) * (1 - chance)
            k += 1
    mean, spread = count / chance, math.sqrt(count * (1 - chance)) / chance
    return float(math.ceil(mean + NormalDist().inv_cdf(luck) * spread))


def chance_said(chance):
    pct = chance * 100
    if pct >= 10:
        return f"{pct:.0f}%"
    if pct >= 1:
        return f"{pct:.1f}%".replace(".0%", "%")
    return f"{float(f'{pct:.2g}'):g}%"


def span_said(seconds):
    s = max(60.0, seconds)
    if s < 5400:
        return f"{round(s / 60):.0f} min"
    if s < 129600:
        return f"{round(s / 3600):.0f} h"
    return f"{round(s / 86400):.0f} days"


def per_hour(rate):
    hourly = max(0.0, rate) * 3600
    return f"{round(hourly, -2 if hourly >= 1000 else -1):,.0f}"
