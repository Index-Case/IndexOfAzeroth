# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import math
import threading
import time

import ahead
import auctionpicks
import craftmoney
import recipeups

STEP_PLACES = ("mail", "bank", "warband")
DRAW_ORDER = ("bags", "mail", "bank", "warband")
TABLE_MOST = 60
UNKNOWN_SKILL = 10 ** 6
COUNTS = (1, 2, 5)
SURE_SELLS = 0.8

EFFORTS = {
    "low": {"easiest": {"crafts": 5, "minutes": 2, "gather": 10, "trip": 180},
            "best": {"crafts": 5, "minutes": 2, "gather": 10, "trip": 180}, "stops": 1, "alts": False, "gold": 0.05},
    "medium": {"easiest": {"crafts": 5, "minutes": 2, "gather": 15, "trip": 300},
               "best": {"crafts": 20, "minutes": 10, "gather": 30, "trip": 600}, "stops": None, "alts": True,
               "gold": 1 - auctionpicks.RESERVE},
    "high": {"easiest": {"crafts": 20, "minutes": 10, "gather": 30, "trip": 600},
             "best": {"crafts": None, "minutes": None, "gather": None, "trip": None}, "stops": None, "alts": True, "gold": 1.0},
}
GO_SECONDS = 60
EFFORT = "medium"
STEP_MINUTES = 2
POST_MINUTES = 1
FLOOR = 50
SPOT_CHOICES = 3


def crafting(pd, name):
    line = pd.by_name.get(name)
    return line if line is not None and pd.makes(line) else None


def places_of(held, me):
    out = {}
    for who, where, key, n, bound, whose in held:
        if where == "auctions" or n <= 0:
            continue
        mine = whose == me or where == "warband"
        if not mine and bound:
            continue
        out.setdefault(int(key) if str(key).isdigit() else key, []).append((None if mine else who, where, n))
    for item, got in out.items():
        got.sort(key=lambda p: (p[0] is not None, p[0] or "", DRAW_ORDER.index(p[1]) if p[1] in DRAW_ORDER else 9))
    return out


def drawn(places, need):
    out = []
    for who, where, n in places:
        if need <= 0:
            break
        take = min(n, need)
        out.append({"who": who, "where": where, "units": take})
        need -= take
    return out


def counts_upto(cap):
    out, ten = set(), 1
    while ten <= cap:
        out |= {c * ten for c in COUNTS if c * ten <= cap}
        ten *= 10
    return sorted(out | {cap})


def sitting_of(size, hours, cast, cooldown):
    if cooldown:
        return 1, "cooldown"
    minutes = size["minutes"] if size["minutes"] is not None else hours * 60
    by_time = max(1, int(minutes * 60 // cast))
    if size["crafts"] is not None and size["crafts"] <= by_time:
        return size["crafts"], "crafts"
    return by_time, "time"


def supply(market, item, per, held):
    if market.vendor_asks(item) is not None:
        return None
    return (held + market.listed(item)) // per


def steps_of(rows, places):
    steps, alts = [], set()
    for row in rows:
        row["from"] = drawn(places.get(row["item"], ()), row["held"])
        for d in row["from"]:
            if d["who"] is not None:
                alts.add(d["who"])
            elif d["where"] in STEP_PLACES and {"kind": d["where"]} not in steps:
                steps.append({"kind": d["where"]})
        if row["need"] > row["held"]:
            steps.append({"kind": "buy", "item": row["item"], "way": (row["buy"] or {}).get("way")})
    return steps + [{"kind": "alt", "who": who} for who in sorted(alts)]


def reckon(pd, market, spell, places, size, hours, gold, facts=None):
    r = pd.cd.recipe(spell)
    made = r.get("makes")
    if not made:
        return None
    facts = facts or {}
    item, each = int(made[0]), max(1, int(made[1]) if len(made) > 1 else 1)
    reagents = [(int(i), int(n)) for i, n in r.get("reagents") or ()]
    cast, cooldown = facts.get("cast"), facts.get("cd") or None
    out = {"kind": "craft", "key": f"craft-{int(spell)}", "spell": int(spell), "name": r.get("n") or f"recipe {spell}",
           "line": r.get("prof"), "item": item, "makes": each,
           "cast": cast, "cooldown": cooldown, "crafts": 0, "sitting": 0, "capBy": None, "steps": [], "reagents": [],
           "missing": [], "left": None, "needs": None, "net": 0, "bad": 0, "back": 0, "cost": 0, "spend": 0, "heldGold": 0,
           "made": 0, "sale": None, "work": 0.0, "travel": 0, "jobMinutes": None, "perMinute": None}
    if not cast:
        return {**out, "left": "cast"}
    held = {i: sum(n for _, _, n in places.get(i, ())) for i, _ in reagents}
    sitting, by = sitting_of(size, hours, cast, cooldown)
    supplies = [c for c in (supply(market, i, per, held[i]) for i, per in reagents) if c is not None]
    cap = max(1, min([sitting] + supplies))
    tried, over, late = [], None, False
    for n in counts_upto(cap):
        k = market.craft((item, each), reagents, n, held)
        k["crafts"] = n
        if not k["missing"] and gold is not None and k["spend"] > gold:
            over = k
            break
        if tried and not k["missing"] and job_minutes(
                {"work": n * cast / 60, "travel": 0, "steps": steps_of(k["reagents"], places)}) > hours * 60:
            late = True
            break
        tried.append(k)
        if k["missing"]:
            break
    whole = [k for k in tried if not k["missing"]]
    if not whole:
        k = tried[0] if tried else over
        out.update({f: k[f] for f in ("crafts", "made", "back", "cost", "spend", "heldGold", "net", "bad", "sale", "reagents", "missing")})
        out.update(sitting=sitting, steps=steps_of(out["reagents"], places), left="missing" if tried else "gold",
                   needs=None if tried else k["spend"])
        return out
    k = max(whole, key=lambda k: (k["net"], -k["crafts"]))
    at = whole.index(k)
    if at + 1 < len(whole):
        more = whole[at + 1]
        less_back = k["back"] / k["crafts"] - more["back"] / more["crafts"]
        more_cost = more["cost"] / more["crafts"] - k["cost"] / k["crafts"]
        by = "market" if less_back >= more_cost else "dearer"
    elif over:
        by = "gold"
    elif late:
        by = "session"
    elif k["crafts"] < sitting:
        by = "reagents"
    out.update({f: k[f] for f in ("crafts", "made", "back", "cost", "spend", "heldGold", "net", "bad", "sale", "reagents", "missing")})
    out.update(sitting=sitting, capBy=by, steps=steps_of(out["reagents"], places), work=k["crafts"] * cast / 60)
    return paced(out)


def job_minutes(row):
    stops = sum(1 for s in row["steps"] if s["kind"] != "go")
    return row["work"] + (row["travel"] or 0) / 60 + stops * STEP_MINUTES + POST_MINUTES


def paced(row):
    minutes = job_minutes(row)
    row.update(jobMinutes=round(minutes, 1), perMinute=round(row["net"] / minutes))
    return row


def earns(row):
    return row["left"] is None and not auctionpicks.expects_loss(row["net"]) and (row["perMinute"] or 0) >= FLOOR


def sure(row):
    sale = row["sale"] or {}
    return earns(row) and row["bad"] > 0 and (sale.get("way") == "vendor" or (sale.get("sells") or 0) >= SURE_SELLS)


def allowed(row, effort):
    steps = row["steps"]
    return ((effort["stops"] is None or len(steps) <= effort["stops"])
            and (effort["alts"] or all(s["kind"] != "alt" for s in steps)))


def why_none(rows, effort, card):
    out = dict.fromkeys(("known", "gathers", "cast", "price", "thin", "gold", "loss", "floor", "steps", "unsure", "far",
                         "nospot", "trips"), 0)
    for r in rows:
        if r.get("kind") == "chain":
            continue
        out["gathers" if r.get("kind") == "gather" else "known"] += 1
        if r["left"] in ("far", "nospot", "trips"):
            out[r["left"]] += 1
        elif r["left"] == "cast":
            out["cast"] += 1
        elif r["left"] == "gold":
            out["gold"] += 1
        elif r["left"] == "missing":
            out["thin" if all(m["why"] == "thin" for m in r["missing"]) else "price"] += 1
        elif auctionpicks.expects_loss(r["net"]):
            out["loss"] += 1
        elif not earns(r):
            out["floor"] += 1
        elif not allowed(r, effort):
            out["steps"] += 1
        elif card == "easiest" and not sure(r):
            out["unsure"] += 1
    return out


def pace_key(row):
    return (-row["perMinute"], -row["net"], len(row["steps"]), row["key"])


def learn_key(row):
    return (row["batches"], -row["perMinute"], -row["net"], row["key"])


def gather_row(prof, item, skill, minutes):
    return {"kind": "gather", "key": f"gather-{int(item)}", "spell": 0, "name": None, "profession": prof,
            "item": int(item), "skill": skill, "minutes": minutes, "made": 0, "takes": 0, "crafts": 0, "net": 0, "bad": 0,
            "back": 0, "cost": 0, "spend": 0, "heldGold": 0, "sale": None, "hour": None, "spot": None, "yields": [],
            "steps": [], "reagents": [], "missing": [], "cooldown": None, "capBy": None, "left": None, "needs": None,
            "work": 0.0, "travel": 0, "jobMinutes": None, "perMinute": None}


def reckon_gather(market, prof, spot, item, skill, size, hours):
    minutes = size["gather"] if size["gather"] is not None else hours * 60
    travel = 2 * (spot["trip"] or 0)
    room = hours * 60 - travel / 60 - POST_MINUTES
    out = gather_row(prof, item, skill, min(minutes, room))
    out["key"] = f"gather-{spot['inst']}-{spot['at'][0]}-{spot['at'][1]}"
    if room <= 0:
        return {**out, "left": "far"}
    stay = out["minutes"]
    yields = []
    for got, per_hour in sorted(spot["gives"].items()):
        units = int(per_hour * stay / 60)
        if units < 1:
            continue
        s = market.sale(got, units)
        yields.append({"item": int(got), "perHour": round(per_hour, 1), "made": units,
                       "takes": (s["post"] if s["way"] == "house" else units) if s["gold"] is not None else 0,
                       "gold": None if s["gold"] is None else round(s["gold"]),
                       "bad": None if s["gold"] is None else round(s["bad"]), "sale": s})
    steps = [{"kind": "go", "map": spot["map"]}] if spot["trip"] is None or spot["trip"] > GO_SECONDS else []
    out.update(spot=spot, steps=steps, travel=travel, work=stay)
    priced = sorted((y for y in yields if y["gold"] is not None), key=lambda y: (-y["gold"], y["item"]))
    out["yields"] = priced + [y for y in yields if y["gold"] is None]
    if not yields:
        return {**out, "left": "nospot"}
    if not priced:
        return {**out, "left": "missing", "item": yields[0]["item"], "made": yields[0]["made"],
                "missing": [{"item": y["item"], "side": "back", "why": "price", "last": y["sale"]["last"]} for y in yields]}
    lead, house = priced[0], [y["sale"] for y in priced if y["sale"]["way"] == "house"]
    net, bad = sum(y["gold"] for y in priced), sum(y["bad"] for y in priced)
    hour = [market.sale(y["item"], max(1, int(round(y["perHour"]))))["gold"] for y in priced]
    sale = {**lead["sale"], "sells": min((s["sells"] for s in house), default=lead["sale"]["sells"]),
            "days": max((s["days"] for s in house if s["days"] is not None), default=lead["sale"]["days"])}
    out.update(item=lead["item"], made=lead["made"], takes=lead["takes"], net=net, back=net, bad=bad, sale=sale,
               hour={"gold": round(sum(g for g in hour if g is not None))},
               capBy="session" if room < minutes else "market" if any(y["takes"] < y["made"] for y in priced) else "time")
    return paced(out)


def gathers(gathered, market, prof, things, rank_now, size, hours):
    import farmspots
    minutes = size["gather"] if size["gather"] is not None else hours * 60
    rows, sittings = [], []
    for item, skill in things:
        at = max(rank_now, skill)
        if gathered.waiting(prof, item, at):
            rows.append({**gather_row(prof, item, skill, minutes), "left": "trips"})
            continue
        spots = gathered.spots(prof, item, at, minutes * 60, size["trip"])
        got = [reckon_gather(market, prof, spot, item, skill, size, hours) for spot in spots]
        if any(r["left"] is None for r in got):
            sittings += [r for r in got if r["left"] is None]
        elif any(r["left"] == "missing" for r in got):
            rows.append(next(r for r in got if r["left"] == "missing"))
        elif any(r["left"] == "far" for r in got) or (not spots and size["trip"] is not None
                                                      and gathered.spots(prof, item, at, minutes * 60, None)):
            rows.append({**gather_row(prof, item, skill, minutes), "left": "far"})
        else:
            rows.append({**gather_row(prof, item, skill, minutes), "left": "nospot"})
    kept = []
    for r in sorted(sittings, key=pace_key):
        if farmspots.apart([k["spot"] for k in kept], r["spot"]["inst"], *r["spot"]["at"]):
            kept.append(r)
    return rows + kept


def chains(pd, market, sitting, crafts, places, size, hours, spend, facts):
    have = {y["item"]: y["made"] for y in sitting["yields"]}
    room = hours * 60 - sitting["jobMinutes"]
    if room <= 0:
        return None
    mine = {**places, **{i: [(None, "gathered", n)] + list(places.get(i, ())) for i, n in have.items()}}
    bench = {**size, "minutes": min(size["minutes"] if size["minutes"] is not None else hours * 60, room)}
    best = None
    for name, spell in crafts:
        r = pd.cd.recipe(spell)
        if not any(int(i) in have for i, _ in r.get("reagents") or ()):
            continue
        k = reckon(pd, market, spell, mine, bench, hours, spend, facts(spell))
        if not k or k["left"] is not None or k["cooldown"] or k["net"] <= 0 or k["crafts"] * (k["cast"] or 0) / 60 > room:
            continue
        row = paced({**k, "kind": "chain", "key": f"chain-{spell}-{sitting['key']}", "profession": name, "gather": sitting,
                     "spot": sitting["spot"], "minutes": sitting["minutes"], "net": sitting["net"] + k["net"],
                     "bad": sitting["bad"] + k["bad"], "back": sitting["back"] + k["back"],
                     "steps": sitting["steps"] + k["steps"], "work": sitting["work"] + k["work"], "travel": sitting["travel"]})
        if best is None or pace_key(row) < pace_key(best):
            best = row
    return best


def next_rank(pd, line, level, rank_max):
    up = [r for r in pd.ranks(line) if r["cap"] > (rank_max or 0)]
    nxt = min(up, key=lambda r: r["cap"], default=None)
    return nxt if nxt and (nxt.get("level") or 0) <= level else None


def reach_cap(pd, line, level, rank_max):
    nxt = next_rank(pd, line, level, rank_max)
    return nxt["cap"] if nxt else (rank_max or 0)


def learnable(pd, spell, level, serves):
    way = recipeups.learn_way(pd.cd, spell, set(), False)
    if not way:
        return {"how": "other", "npcs": [], "pattern": None}
    if way["how"] == "trainer":
        npcs = [n for n, rows in pd.cd.teachers.get(spell, {}).items() if any(row[1] <= level for row in rows)]
        return {"how": "trainer", "npcs": sorted(npcs), "pattern": None} if npcs and serves(npcs) else None
    npcs = sorted(pd.cd.sellers(way["pattern"]))
    return {"how": "vendor", "npcs": npcs, "pattern": way["pattern"]} if serves(npcs) else None


def learn_cost(pd, market, spell, way, seen):
    if way["how"] == "trainer":
        return pd.cd.cost(spell, seen)
    return market.vendor_asks(way["pattern"]) if way["how"] == "vendor" else None


def one_each(rows, key):
    out, seen = [], set()
    for r in sorted(rows, key=key):
        if r["key"] not in seen:
            seen.add(r["key"])
            out.append(r)
    return out


def rank(pd, me, held, market, effort=EFFORT, hours=craftmoney.SESSION_HOURS, serves=lambda npcs: True, seen=None,
         prof=None, facts=None, gathered=None):
    gold, level = me.get("gold"), me.get("level") or 1
    picked = lambda name: prof is None or prof == name
    profs, lines, gathering = [], {}, {}
    for p in me.get("profs") or ():
        if p["name"] not in pd.by_name:
            continue
        line = crafting(pd, p["name"])
        book = (me.get("books") or {}).get(p["name"]) or {}
        things = gathered.items(p["name"]) if line is None and gathered is not None else []
        profs.append({"name": p["name"], "line": line, "rank": p.get("rank") or 0, "max": p.get("max") or 0,
                      "kind": "craft" if line is not None else "gather", "read": bool(book.get("known")),
                      "why": things if isinstance(things, str) else None})
        if line is not None:
            lines[p["name"]] = (line, book, profs[-1])
        elif not isinstance(things, str):
            gathering[p["name"]] = (things, profs[-1])
    places = places_of(held, me.get("key"))
    told, known_facts = facts or (lambda spell: {}), {}

    def facts(spell):
        if spell not in known_facts:
            known_facts[spell] = told(spell)
        return known_facts[spell]
    crafts = [(name, int(s)) for name, (_, book, _) in sorted(lines.items()) for s in sorted(int(s) for s in book.get("known") or ())]
    kept = {}

    def batches(size, spend):
        ask = (repr(sorted(size.items())), spend)
        if ask in kept:
            return kept[ask]
        out = []
        for name, spell in crafts:
            row = picked(name) and reckon(pd, market, spell, places, size, hours, spend, facts(spell))
            if row:
                out.append({**row, "profession": name})
        for name, (things, p) in sorted(gathering.items()):
            now = [(item, skill) for item, skill in things if skill <= p["rank"]]
            sittings = gathers(gathered, market, name, now, p["rank"], size, hours)
            out += [r for r in sittings if picked(name)]
            for r in sittings if prof is None else ():
                chain = r["left"] is None and chains(pd, market, r, crafts, places, size, hours, spend, facts)
                if chain:
                    out.append(chain)
        kept[ask] = out
        return out

    def own(name):
        if name in kept:
            return kept[name]
        eff = EFFORTS[name]
        spend = 0 if gold is None else int(gold * eff["gold"])
        rows = batches(eff["best"], spend)
        small = rows if eff["easiest"] == eff["best"] else batches(eff["easiest"], spend)
        earning = [r for r in rows if earns(r) and allowed(r, eff) and not r["cooldown"]]
        best = max((r["net"] for r in earning), default=0)
        learn, earner = [], []
        for pname, (line, book, p) in sorted(lines.items()):
            if not picked(pname):
                continue
            known = {int(s) for s in book.get("known") or ()}
            top, train = reach_cap(pd, line, level, p["max"]), next_rank(pd, line, level, p["max"])
            for spell in sorted({int(s) for s in pd.cd.profs.get(str(line), {}).get("recipes") or ()} - known):
                skill = pd.learnt_at(spell)
                skill = UNKNOWN_SKILL if skill is None else skill
                if skill > top or facts(spell).get("cd"):
                    continue
                way = learnable(pd, spell, level, serves)
                if not way or way["how"] == "other":
                    continue
                price = learn_cost(pd, market, spell, way, seen)
                row = reckon(pd, market, spell, places, eff["best"], hours, spend - (price or 0), facts(spell))
                if not row or not earns(row) or not allowed(row, eff):
                    continue
                gain = row["net"] - best
                row.update(profession=pname, learn=way, learnCost=price, skill=skill, short=max(0, skill - p["rank"]),
                           train=train if skill > p["max"] else None,
                           batches=math.ceil(price / gain) if price is not None and gain > 0 else None)
                earner.append(row)
                if skill <= p["rank"] and row["batches"] is not None:
                    learn.append(row)
        for gname, (things, p) in sorted(gathering.items()):
            if not picked(gname):
                continue
            top, train = reach_cap(pd, pd.by_name[gname], level, p["max"]), next_rank(pd, pd.by_name[gname], level, p["max"])
            ahead = [(item, skill) for item, skill in things if p["rank"] < skill <= top]
            for row in gathers(gathered, market, gname, ahead, p["rank"], eff["best"], hours) if ahead else ():
                if earns(row) and allowed(row, eff):
                    row.update(learn=None, learnCost=None, short=row["skill"] - p["rank"], batches=None,
                               train=train if row["skill"] > p["max"] else None)
                    earner.append(row)
        kept[name] = {
            "eff": eff, "spend": spend, "rows": rows, "small": small, "best": best,
            "easiest": [r for r in small if sure(r) and allowed(r, eff) and not r["cooldown"]], "best_rows": earning,
            "learn": learn, "earner": earner,
            "ready": sorted((r for r in rows if r["cooldown"] and earns(r) and allowed(r, eff)), key=lambda r: (-r["net"], r["spell"]))}
        return kept[name]

    lower = list(EFFORTS)[:list(EFFORTS).index(effort) + 1]
    mine, eff = own(effort), EFFORTS[effort]
    pool = lambda card: [r for e in lower for r in own(e)[card]]
    tables = {"easiest": one_each(pool("easiest"), pace_key)[:TABLE_MOST],
              "best": one_each(pool("best_rows"), pace_key)[:TABLE_MOST],
              "learn": one_each(pool("learn"), learn_key)[:TABLE_MOST],
              "earner": one_each(pool("earner"), pace_key)[:TABLE_MOST]}
    rows = mine["rows"]
    plain = [r for r in rows if not r["cooldown"]]
    unpriced = [{"spell": r["spell"], "name": r["name"], "items": [m["item"] for m in r["missing"] if m["why"] == "price"]}
                for r in rows if r["kind"] == "craft" and any(m["why"] == "price" for m in r["missing"])]
    sizes = {c: {"crafts": eff[c]["crafts"], "minutes": eff[c]["minutes"] if eff[c]["minutes"] is not None else hours * 60,
                 "gather": eff[c]["gather"] if eff[c]["gather"] is not None else hours * 60, "trip": eff[c]["trip"]}
             for c in ("easiest", "best")}
    return {"effort": effort, "sizes": sizes, "stops": eff["stops"], "alts": eff["alts"], "share": eff["gold"], "gold": gold,
            "budget": None if gold is None else mine["spend"], "hours": hours, "floor": FLOOR, "stepMinutes": STEP_MINUTES,
            "here": bool(gathered is not None and gathered.here), "profs": profs, "prof": prof, "rows": rows,
            "best": mine["best"], "ready": mine["ready"],
            "nocast": [{"spell": r["spell"], "name": r["name"]} for r in rows if r["left"] == "cast"],
            "unpriced": unpriced, "leads": {k: (v[0] if v else None) for k, v in tables.items()}, "tables": tables,
            "none": {"easiest": why_none([r for r in mine["small"] if not r["cooldown"]], eff, "easiest"),
                     "best": why_none(plain, eff, "best")}}


GATHER_KEPT = 512
HERE_YARDS = 100.0
TRIP_CAMPS = 5
TRIPS_A_LOOK = 20
TRIPS_KEPT = 20000


def place_of(hub, snap, key, me):
    import mapzones
    import planning
    if snap.get("current") == key:
        here = planning.here_now(hub)
        if here:
            return here
    spot = me.get("seenAt") or {}
    if spot.get("map") and spot.get("x") is not None:
        got = mapzones.world_pos(spot["map"], spot["x"], spot["y"])
        if got:
            return got
    for name in (me.get("subzone"), me.get("zone")):
        zone = mapzones.zone_map_named(name)
        got = zone and mapzones.world_pos(zone, 0.5, 0.5)
        if got:
            return got
    return None


class Trips:

    def __init__(self):
        self.lock, self.kept, self.version = threading.Lock(), {}, 0

    @staticmethod
    def place(here):
        return (here[0], round(here[1] / HERE_YARDS), round(here[2] / HERE_YARDS))

    @staticmethod
    def camp(inst, north, west):
        return (inst, round(north), round(west))

    def get(self, here, camp):
        key = (self.place(here), camp)
        with self.lock:
            return key in self.kept, self.kept.get(key)

    def put(self, here, camp, seconds):
        with self.lock:
            if len(self.kept) >= TRIPS_KEPT:
                self.kept.clear()
            self.kept[(self.place(here), camp)] = seconds
            self.version += 1


TRIPS = Trips()


def gathered_of(hub, snap, key, me):
    import farmspots
    import itemsources
    faction = me.get("faction") or ""
    return Gathered(farmspots.farm_for(hub.world), me.get("level") or 1, faction, place_of(hub, snap, key, me),
                    itemsources.places(hub, faction), TRIPS)


def gather_asks(gathered, profs, pd, level):
    out = []
    for p in profs:
        if p["name"] not in pd.by_name or crafting(pd, p["name"]) is not None:
            continue
        things = gathered.items(p["name"])
        if isinstance(things, str):
            continue
        top = reach_cap(pd, pd.by_name[p["name"]], level, p.get("max") or 0)
        rank_now = p.get("rank") or 0
        out += [(p["name"], item, skill, rank_now if skill <= rank_now else skill) for item, skill in things if skill <= top]
    return out


def trips_ahead(hub, go, travel=None):
    import planning
    snap = hub.characters.snapshot()
    key, me = crafter(snap)
    if not me:
        return False
    gathered = gathered_of(hub, snap, key, me)
    if not gathered.here:
        return False
    pd = planning.prof_data()
    wanted = gathered.unasked(gather_asks(gathered, me.get("professions") or [], pd, me.get("level") or 1))
    travel = travel or planning.route_travel(hub)
    asked = 0
    for camp in wanted[:TRIPS_A_LOOK]:
        if not go():
            break
        try:
            seconds = travel(gathered.here, camp)
        except Exception:
            seconds = None
        TRIPS.put(gathered.here, camp, seconds)
        asked += 1
    return asked > 0


class Gathered:

    _kept, _lock = {}, threading.Lock()

    def __init__(self, farm, level, faction, here=None, places=None, trips=None):
        self.farm, self.level, self.faction, self.here, self.places = farm, level, faction, here, places
        self.trips = trips if trips is not None else Trips()

    def layer(self, prof):
        import itemsources
        layer = next((k for k, v in itemsources.GATHER_LAYERS.items() if v == prof), None)
        if layer:
            return layer, None
        if prof == itemsources.SKINNING:
            return None, None
        return None, "rates" if self.farm.world.waters and any(prof.lower() == k for k in self.farm.world.nodes) else "none"

    def items(self, prof):
        import itemsources
        import layers
        layer, why = self.layer(prof)
        if why:
            return why
        if layer:
            out = {}
            for item, gives in self.farm.gathered.items():
                for lay, node in self.farm.nodes_of(item):
                    if lay == layer and gives.get(node["n"], 0.0) >= itemsources.COUNT_ON:
                        out[item] = min(out.get(item, 10 ** 6), node.get("skill") or 1)
            return sorted(out.items())
        kinds, by_mob = self.farm.world.leathers()
        out = {}
        for mob, got in by_mob.items():
            m = self.farm.world.mobs.get(str(mob))
            if not m:
                continue
            for item, chance in got.items():
                if item in kinds and chance >= itemsources.COUNT_ON:
                    out[item] = min(out.get(item, 10 ** 6), max(1, layers.skinning_needed(m[2])))
        return sorted(out.items())

    def camps(self, prof, item, skill):
        layer, _ = self.layer(prof)
        key = (id(self.farm.world), self.farm.world.nodes_version, prof, int(item), self.level, self.faction, skill)
        with self._lock:
            got = self._kept.get(key)
        if got is not None:
            return got
        if layer:
            got = self.farm.camps(item, self.level, self.faction, {layer: skill}, kill=False, layers=(layer,),
                                  places=self.places)
        else:
            got = [c for c in self.farm.camps(item, self.level, self.faction, {"skinning": skill}, kill=True, layers=(),
                                              places=self.places) if c[4] == "skin"]
        with self._lock:
            if len(self._kept) >= GATHER_KEPT:
                self._kept.clear()
            self._kept[key] = got
        return got

    def zone(self, map_id):
        return (self.farm.world.geo.maps.get(map_id) or {}).get("name")

    def gives(self, camp, skill):
        return self.farm.camp_gives(camp[4], camp[5], skill)

    def plain(self, profs, asks):
        camps = {(prof, int(item), at): self.camps(prof, item, at) for prof, item, _, at in asks}
        place = self.here and Trips.place(self.here)
        with self.trips.lock:
            trips = {k: v for k, v in self.trips.kept.items() if k[0] == place}
        return {"level": self.level, "faction": self.faction, "here": self.here, "trips": trips,
                "items": {p: self.items(p) for p in profs}, "camps": camps,
                "gives": {(Trips.camp(*c[1:4]), c[4], at): self.gives(c, at) for (_, _, at), got in camps.items() for c in got},
                "zones": {p[9]: self.zone(p[9]) for got in camps.values() for c in got for p in c[5]}}

    def rests(self):
        return (self.farm.world.nodes_version, self.level, self.faction, self.here and Trips.place(self.here),
                self.trips.version)

    def asked(self, prof, item, skill):
        import farmspots
        camps = self.camps(prof, item, skill)
        near = [c for _, _, c in farmspots.ranked([c for c in camps if c[1] == self.here[0]], self.here)][:TRIP_CAMPS]
        far = sorted((c for c in camps if c[1] != self.here[0]), key=lambda c: -c[0])[:TRIP_CAMPS]
        return [Trips.camp(c[1], c[2], c[3]) for c in near + far]

    def unasked(self, asks):
        out, seen = [], set()
        for prof, item, _, at in asks:
            for camp in self.asked(prof, item, at):
                if camp not in seen and not self.trips.get(self.here, camp)[0]:
                    seen.add(camp)
                    out.append(camp)
        return out

    def waiting(self, prof, item, skill):
        return bool(self.here) and any(not self.trips.get(self.here, c)[0] for c in self.asked(prof, item, skill))

    def spots(self, prof, item, skill, stay, trip_most):
        import farmspots
        camps = self.camps(prof, item, skill)
        if self.here:
            camps = [c for c, (has, trip) in ((c, self.trips.get(self.here, Trips.camp(*c[1:4]))) for c in camps)
                     if has and trip is not None]
            travel = lambda a, b: self.trips.get(a, Trips.camp(*b))[1]
            got = farmspots.ranked(camps, self.here, None, travel, stay, trip_most)
        else:
            got = farmspots.ranked(camps, None, None, None, stay)
        out = []
        for score, trip, camp in got:
            per_hour, inst, cn, cw, kind, block = camp
            if len(out) >= SPOT_CHOICES:
                break
            if score <= 0 or not farmspots.apart(out, inst, cn, cw):
                continue
            spot = farmspots.Farm.spot(kind, block, inst, cn, cw, per_hour, score, trip)
            spot.update(zone=self.zone(spot["map"]), gives=self.gives(camp, skill))
            if not self.here:
                spot["trip"] = None
            out.append(spot)
        return out


class PlainGathered(Gathered):

    def __init__(self, got):
        trips = Trips()
        trips.kept = dict(got["trips"])
        super().__init__(None, got["level"], got["faction"], got["here"], None, trips)
        self.got = got

    def items(self, prof):
        return self.got["items"].get(prof, "none")

    def camps(self, prof, item, skill):
        return self.got["camps"].get((prof, int(item), skill), [])

    def gives(self, camp, skill):
        return self.got["gives"][(Trips.camp(*camp[1:4]), camp[4], skill)]

    def zone(self, map_id):
        return self.got["zones"].get(map_id)


def recipe_facts(spell):
    import gamedata
    return gamedata.spell_facts().get(int(spell)) or {}


class Serves:

    def __init__(self, ids):
        self.ids = frozenset(ids)

    def __call__(self, npcs):
        return any(n in self.ids for n in npcs)


def serving(hub, faction):
    import facts
    import layers
    bit = facts.faction_bit(faction)
    return Serves(sv.get("id") for sv in getattr(hub.world, "services", None) or () if not layers.attacks(sv, bit))


def crafter(snap):
    chars = snap.get("chars") or {}
    if snap.get("current") in chars:
        return snap["current"], chars[snap["current"]]
    key = max(chars, key=lambda k: chars[k].get("lastSeen") or 0, default=None)
    return key, chars.get(key) or {}




MARK = 1
KEPT = "profs"


def kept_name(who):
    return f"{KEPT}|{who}"


def answer_key(prof, effort):
    return f"{prof or ''}|{effort}"


def asked(hub, house, key):
    import auction
    import goods
    import planning
    import store
    import ticks
    snap = hub.characters.snapshot()
    me = (snap.get("chars") or {}).get(key) or {}
    if not me:
        return None, None
    serves = serving(hub, me.get("faction") or "")
    market = craftmoney.market_of(hub, house, serves)
    folder = market.made_from["folder"] if market is not None else None
    if not folder:
        return None, None
    home = auction.house_key(me.get("realm"), me.get("faction"))
    held = goods.house_holdings(snap, home)
    books = {n: {"known": set(b.get("known") or ())} for n, b in (me.get("recipes") or {}).items()}
    who = {"key": key, "level": me.get("level") or 1, "gold": me.get("money"), "profs": me.get("professions") or [],
           "books": books}
    hours, seen = craftmoney.session_hours(), planning.seen_prices(hub)
    gathered = gathered_of(hub, snap, key, me)
    rests = repr((MARK, market.stamp, sorted(held), who["key"], who["level"], who["gold"], who["profs"],
                  sorted((n, sorted(b["known"])) for n, b in books.items()), hours, sorted((seen or {}).items()),
                  gathered.rests(), store.stamp(ticks.PROFESSIONS)))
    return {"folder": folder, "snap": snap, "me": me, "home": home, "market": market, "held": held, "who": who,
            "hours": hours, "seen": seen, "gathered": gathered, "serves": serves}, rests


def ranks(inputs):
    import planning
    market, gathered = craftmoney.rebuilt(inputs["market"]), PlainGathered(inputs["gathered"])
    pd, facts = planning.prof_data(), {}

    def fact(spell):
        if spell not in facts:
            facts[spell] = recipe_facts(spell)
        return facts[spell]
    out = {}
    for prof in [None, *inputs["profs"]]:
        for effort in EFFORTS:
            got = rank(pd, inputs["who"], inputs["held"], market, effort, inputs["hours"], inputs["serves"],
                       inputs["seen"], prof, fact, gathered)
            out[answer_key(prof, effort)] = {k: v for k, v in got.items() if k != "rows"}
    return out


def plain_of(ins, pd):
    who, gathered = ins["who"], ins["gathered"]
    names = [p["name"] for p in who["profs"] if p["name"] in pd.by_name]
    spots = gathered.plain(names, gather_asks(gathered, who["profs"], pd, who["level"]))
    spells = {int(s) for n in names if crafting(pd, n) is not None
              for s in [*(pd.cd.profs.get(str(pd.by_name[n]), {}).get("recipes") or ()),
                        *((who["books"].get(n) or {}).get("known") or ())]}
    items = {int(i) for s in spells for i in [*(pd.cd.recipe(s).get("makes") or ())[:1],
                                              *(g[0] for g in pd.cd.recipe(s).get("reagents") or ())]}
    items |= {int(i) for gives in spots["gives"].values() for i in gives}
    return {"market": craftmoney.plain(ins["market"], items), "who": who, "held": ins["held"], "hours": ins["hours"],
            "seen": ins["seen"], "serves": ins["serves"], "profs": names, "gathered": spots}


def worked_out(hub, house, ins):
    import goods
    import planning
    import workers
    me, market, pd = ins["me"], ins["market"], planning.prof_data()
    answers = workers.apart(ranks, plain_of(ins, pd), what="the Professions answers")
    ids = set()
    for got in answers.values():
        rows = [r for t in got["tables"].values() for r in t] + got["ready"]
        ids |= {r["item"] for r in rows} | {g["item"] for r in rows for g in r["reagents"]}
        ids |= {y["item"] for r in rows for y in (r.get("gather") or r).get("yields") or ()}
        ids |= {i for u in got["unpriced"] for i in u["items"]}
        ids |= {r["learn"]["pattern"] for r in got["tables"]["earner"] if r["learn"] and r["learn"]["pattern"]}
    infos = hub.auction.infos(sorted(str(i) for i in ids)) if ids else {}
    items = {str(i): {"n": (infos.get(str(i)) or {}).get("n") or pd.cd.item_name(i), "q": (infos.get(str(i)) or {}).get("q"),
                      "icon": (infos.get(str(i)) or {}).get("icon")} for i in ids}
    listing = hub.auction.listing_of(house)
    return {"answers": answers, "items": items, "house": listing["house"], "made": bool(listing["listing"]),
            "playing": me.get("name"), "hold": list(market.hold()), "cut": market.fees["cut"],
            "seen": goods.place_times(ins["snap"], ins["home"]).get(me.get("name")) or {}}


class Ahead(ahead.Houses):
    what = "the Professions answers worked out ahead"

    def name(self, house, who):
        return kept_name(who)

    def key_of(self, house, name):
        return (house, name[len(kept_name("")):]) if name.startswith(kept_name("")) else None

    def keys(self):
        who, _ = crafter(self.hub.characters.snapshot())
        return [(house, who) for house in self.houses()] if who else []

    def signature(self, house, who):
        return asked(self.hub, house, who)[1]

    def now(self, house, who):
        with self.lock:
            return self.looked.get((house, who))

    def work(self, house, who):
        ins, rests = asked(self.hub, house, who)
        if ins is None:
            return None, True
        return self.kept(ins["folder"], (house, who), rests, lambda: worked_out(self.hub, house, ins))


def answer(hub, house=None, prof=None, effort=None):
    key = hub.auction.key_of(house)
    who, me = crafter(hub.characters.snapshot())
    effort = effort if effort in EFFORTS else EFFORT
    out = {"house": key, "now": time.time(), "playing": me.get("name"), "made": None, "effort": effort,
           "efforts": list(EFFORTS), "working": False}
    watch = getattr(hub, "professions", None)
    if watch is None or not key or not me:
        return out
    kept, out["working"] = watch.read(key, who)
    answers = (kept or {}).get("answers") or {}
    got = answers.get(answer_key(prof, effort)) or answers.get(answer_key(None, effort))
    if got:
        out.update({k: v for k, v in kept.items() if k != "answers"}, **got)
    return out
