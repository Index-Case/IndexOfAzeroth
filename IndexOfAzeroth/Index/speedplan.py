# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import functools
from collections import Counter, namedtuple
import math
from statistics import NormalDist

import numpy as np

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


def key_of(to, back=(), share=None, near=(), spare=()):
    ids = ".".join(str(int(i)) for i in sorted(set(back)))
    mine = "=" + ".".join(str(int(i)) for i in sorted(set(share))) if share is not None else ""
    if share is not None and near:
        mine += "~" + ".".join(str(int(i)) for i in sorted(set(near)))
    if share is not None and spare:
        mine += "!" + ".".join(str(int(i)) for i in sorted(set(spare)))
    return f"{KEY}{int(to)}{mine}" + (f"+{ids}" if ids else "")


def parse(key):
    if not key or not key.startswith(KEY):
        return None, ()
    head, _, back = key[len(KEY):].partition("+")
    to = head.partition("=")[0]
    if not to.isdigit():
        return None, ()
    return int(to), tuple(int(i) for i in back.split(".") if i.isdigit())


def _share_parts(key):
    if not parse(key)[0]:
        return None
    head = key[len(KEY):].partition("+")[0]
    if "=" not in head:
        return None
    mine, _, spare = head.partition("=")[2].partition("!")
    ids, _, near = mine.partition("~")
    return ids, near, spare


def share_of(key):
    parts = _share_parts(key)
    return None if parts is None else tuple(int(i) for i in parts[0].split(".") if i.isdigit())


def near_of(key):
    parts = _share_parts(key)
    return () if parts is None else tuple(int(i) for i in parts[1].split(".") if i.isdigit())


def spare_of(key):
    parts = _share_parts(key)
    return () if parts is None else tuple(int(i) for i in parts[2].split(".") if i.isdigit())


def is_speed(key):
    return parse(key)[0] is not None


def start_key(class_id, level, build=None):
    import gamedata
    return key_of(gamedata.plan_end(class_id, level, build))


def quest_set(book, zone_levels, level, to, log=(), colour=None, closed=None, reach=None):
    out, zone_of = [int(i) for i in log if int(i) in book.quests], {}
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
    return sum((s.get("sec") or 0) for s in steps or ()) + ((grind or {}).get("sec") or 0)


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


def cut(steps, reckon, to):
    gone = {}
    name = lambda s: s.get("questName") or s.get("name") or str(s.get("quest"))
    for k in range(CUT_ROUNDS):
        after = reckon(steps)
        end = next((i for i, (lv, _) in enumerate(after) if lv >= to), None)
        if end is None:
            return list(steps), gone
        kept = steps[:end + 1]
        handed = {s.get("quest") for s in kept if s.get("kind") == "turnin"}
        unfinished = {s.get("quest") for s in kept if s.get("quest") is not None and s.get("quest") not in handed
                      and s.get("kind") in ("pickup", "objective")}
        if not unfinished or k == CUT_ROUNDS - 1:
            for s in steps[end + 1:]:
                if s.get("quest") is not None and s.get("quest") not in handed:
                    gone.setdefault(s["quest"], name(s))
            return list(kept), gone
        for s in steps:
            if s.get("quest") in unfinished:
                gone.setdefault(s["quest"], name(s))
        steps = [s for s in steps if s.get("quest") not in unfinished]
    return list(steps), gone


Kills = namedtuple("Kills", "camp kills xp sec drop")


class Grind(namedtuple("Grind", "rate walk gap")):

    def cost(self, gap):
        return gap / max(self.rate, 1e-9) + (self.walk if gap > 0 else 0.0)


class Item:
    __slots__ = ("xp", "sec", "level", "parent", "zone", "kills", "paid")

    def __init__(self, xp, sec, level, parent=None, zone=None, kills=(), paid=()):
        self.xp, self.sec, self.level, self.parent, self.zone = float(xp), max(1.0, float(sec)), level, parent, zone
        self.kills, self.paid = tuple(kills), tuple(paid)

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
                      it.parent, it.zone, paid=bill)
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


def choose(items, steps, rate_at, keep=(), zones=None, margin=1.0):
    by_camp = {}
    for q, it in items.items():
        for c in it.kills:
            by_camp.setdefault(c.camp, set()).add(q)
    shared = {q for qs in by_camp.values() if len(qs) > 1 for q in qs}
    mates = set(items)
    while True:
        weighed = priced(items, mates)
        taken, bars, out = pick(weighed, steps, rate_at, keep, zones, margin)
        left = (mates & shared) - taken
        if not left:
            return taken, bars, out, weighed
        mates -= left


def pick(items, steps, rate_at, keep=(), zones=None, margin=1.0):
    keep = set(keep) & set(items)
    kids = {}
    for q, it in items.items():
        if it.parent in items:
            kids.setdefault(it.parent, []).append(q)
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
    trips = zones or {}
    banned = {z for z, t in trips.items() if not math.isfinite(t[0])}
    banned -= {items[q].zone for q in items if must(q)}
    taken = {q for q in items if must(q)}
    got, want, bars = sum(items[q].xp for q in taken), 0.0, {}
    open_at = lambda q, lv: (q not in taken and items[q].zone not in banned and items[q].level <= lv
                             and (items[q].parent not in items or items[q].parent in taken))
    for lv, need in steps:
        want += need * margin
        floor, bar = rate_at(lv), None
        while got < want:
            best = max((q for q in items if open_at(q, lv) and saved(*chain(q), floor) >= 0), key=lambda q: (rate[q], -q),
                       default=None)
            if best is None:
                break
            taken.add(best)
            got, bar = got + items[best].xp, rate[best]
        bars[lv] = bar if bar is not None and got >= want else floor
    out = {}
    for q, it in items.items():
        if q in taken or (it.parent in items and it.parent not in taken):
            continue
        xp, sec = chain(q)
        if it.zone in banned:
            out[q] = ("far", xp, sec, rate_at(it.level), it.level)
            continue
        lost = [(bars[lv], lv) for lv in bars if lv >= it.level] or [(rate_at(it.level), it.level)]
        bar, lv = min(lost)
        out[q] = ("full" if saved(xp, sec, bar) >= 0 else "chain" if xp > it.xp else "slow", xp, sec, bar, lv)
    by_zone = {}
    for q in taken:
        by_zone.setdefault(items[q].zone, []).append(q)
    for z, qs in by_zone.items():
        trip = trips.get(z)
        if not trip or z in banned or any(must(q) for q in qs):
            continue
        bar = rate_at(trip[1])
        if saved(sum(items[q].xp for q in qs), sum(items[q].sec for q in qs) + trip[0], bar) < 0:
            for q in qs:
                taken.discard(q)
                it = items[q]
                out[q] = ("far", it.xp, it.sec + trip[0] / len(qs), bar, it.level)
    return taken, bars, out


def home_first(items, centres, start, steps, rate_at, keep=()):
    if not start:
        return set()
    home = {q: it for q, it in items.items() if (centres.get(it.zone) or (start[0],))[0] == start[0]}
    kept, _, _, weighed = choose(home, steps, rate_at, keep)
    if sum(weighed[q].xp for q in kept) < sum(need for _, need in steps):
        return set()
    held = {items[q].zone for q in keep if q in items}
    return {z for z, c in centres.items() if c[0] != start[0] and z not in held}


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


def place_trips(spots, owners):
    if not spots:
        return {}
    place = clusters(spots)
    out, members = {}, {}
    for k, p in enumerate(place):
        members.setdefault(p, []).append(k)
    arr = np.array([[s[1], s[2]] for s in spots], float)
    inst = np.array([s[0] for s in spots])
    pl = np.array(place)
    for p, ks in members.items():
        others = (inst == spots[ks[0]][0]) & (pl != p)
        if others.any():
            near = min(float(np.min(np.hypot(arr[others, 0] - arr[k, 0], arr[others, 1] - arr[k, 1]))) for k in ks)
            trip = min(2 * near, LEG_MOST)
        else:
            trip = 0.0
        sharing = sorted({owners[k] for k in ks})
        for q in sharing:
            out[q] = out.get(q, 0.0) + trip / len(sharing)
    return out


def zone_trips(centres, start, travel):
    left, out = dict(centres), {}
    done = [start] if start else []
    if not done and left:
        z0 = next(iter(left))
        done.append(left.pop(z0))
        out[z0] = 0.0
    best = {z: (min(travel(d, c) for d in done), c) for z, c in left.items()}
    while best:
        z = min(best, key=lambda k: best[k][0])
        d, c = best.pop(z)
        out[z] = 2 * d
        for k in list(best):
            best[k] = (min(best[k][0], travel(c, best[k][1])), best[k][1])
    return out


class Speed:

    def __init__(self, to, rate_at, kill_seconds, back=(), zone_of=None, class_xp=0.0, run=RUN, elites=None,
                 drop_rate=None, share=None, mob_level=None, leg=None, near=(), rounds=0, closing=None, wait_most=None,
                 spare=(), escort=None):
        self.to, self.rate_at, self.kill_seconds, self.mob_level = int(to), rate_at, kill_seconds, mob_level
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

    def last(self):
        return self.to - 1 if self.share is None else math.inf

    def floor(self, level):
        return self.grind.rate if self.grind else self.rate_at(level)

    def saved(self, xp, sec, level, held=False):
        g = self.grind
        if g is None:
            return saved(xp, sec, bar_at(self.bars, self.rate_at, level))
        without, within = (g.gap + xp, g.gap) if held else (g.gap, g.gap - xp)
        return round(g.cost(without) - g.cost(within) - sec, 6)

    def bar_shown(self, level):
        return round(bar_at(self.bars, self.floor, level), 2)

    def line(self, key, values):
        import words
        if key not in self.lines:
            said = words.table()
            self.lines[key] = said[f"both.speed.{key}"]
        return words.fill(self.lines[key], values)

    def alone(self, q):
        qid = q.get("id")
        if qid in self.solo:
            return self.solo[qid]
        why = None
        if q.get("type") in GROUP_TYPES or (q.get("group") or 0) >= GROUP_SIZE:
            why = self.line("group", {})
        elif self.elites and max(self.elites(q)) >= director_rules.SOLO["elite_share"].value:
            why = self.line("elite", {})
        elif self.takes_at(q) >= self.to:
            why = self.line("high", {"mob": math.ceil(self.work_level(q)), "level": self.takes_at(q)})
        self.solo[qid] = why
        return why

    def work_level(self, q):
        if not self.mob_level:
            return None
        levels = []
        for t in q.get("targets") or ():
            if fought(t):
                known = [lv for lv in (self.mob_level(m) for m in t["mobs"]) if lv]
                levels.append(max(known) if known else q.get("level") or 0)
        return max(levels) if levels else None

    def takes_at(self, q):
        level = self.work_level(q)
        return fights_from(level, director_rules.SOLO["above"].value) if level is not None else 0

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
        return sum(TALK if n["kind"] in ("pickup", "turnin")
                   else self.other(n) if n["kind"] == "objective" and not n.get("kills") else 0.0 for n in nodes)

    def other(self, node):
        walk = self.escort(node.get("step") or node) if self.escort else None
        return OTHER if walk is None else walk

    def kills(self, camp, got, level, kill_xp):
        return Kills(camp, got[0], kill_xp(level, got[1]) if kill_xp else 0.0, self.kill_seconds(level, got[1]), got[3])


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
