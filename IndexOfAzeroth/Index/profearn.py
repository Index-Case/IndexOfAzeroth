# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import time

import craftmoney
import recipeups

STEP_PLACES = ("mail", "bank", "warband")
DRAW_ORDER = ("bags", "mail", "bank", "warband")
TABLE_MOST = 60
UNKNOWN_SKILL = 10 ** 6
ASSUMED_CAST = 3.0


def crafting(pd, name):
    line = pd.by_name.get(name)
    return line if line is not None and pd.makes(line) else None


def places_of(held, me):
    out = {}
    for who, where, key, n, bound in held:
        if where == "auctions" or n <= 0:
            continue
        mine = who == me or where == "warband"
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


def supply(market, item, per, held):
    got = market.buy(item, 10 ** 6)
    if got and got["way"] == "vendor":
        return None
    return (held + (got["units"] if got else 0)) // per


def reckon(pd, market, spell, places, hours, facts=None):
    r = pd.cd.recipe(spell)
    made = r.get("makes")
    if not made:
        return None
    facts = facts or {}
    item, each = int(made[0]), max(1, int(made[1]) if len(made) > 1 else 1)
    reagents = [(int(i), int(n)) for i, n in r.get("reagents") or ()]
    day = ((market.rows.get(str(item)) or {}).get("sales") or {}).get("day")
    hold_hours, listings = market.hold()
    buys = day * hold_hours * listings / 24 if day else None
    cast = facts.get("cast") or ASSUMED_CAST
    held = {i: sum(n for _, _, n in places.get(i, ())) for i, _ in reagents}
    caps = [(max(1, int(hours * 3600 // cast)), "time")]
    caps += [(max(1, c), "reagents") for c in (supply(market, i, per, held[i]) for i, per in reagents) if c is not None]
    if buys:
        caps.append((max(1, int(buys // each)), "market"))
    crafts, cap = (1, "cooldown") if facts.get("cd") else min(caps, key=lambda c: c[0])
    out = market.craft((item, each), reagents, crafts, held, hours)
    steps, alts = [], set()
    for row in out["reagents"]:
        row["from"] = drawn(places.get(row["item"], ()), row["held"])
        for d in row["from"]:
            if d["who"] is not None:
                alts.add(d["who"])
            elif d["where"] in STEP_PLACES and {"kind": d["where"]} not in steps:
                steps.append({"kind": d["where"]})
        if row["need"] > row["held"]:
            steps.append({"kind": "buy", "item": row["item"], "way": (row["buy"] or {}).get("way")})
    steps += [{"kind": "alt", "who": who} for who in sorted(alts)]
    out.update(spell=int(spell), name=r.get("n") or f"recipe {spell}", line=r.get("prof"), item=item, makes=each,
               crafts=crafts, capBy=cap, market=round(buys, 1) if buys else None, cast=cast, assumed=not facts.get("cast"),
               cooldown=facts.get("cd") or None, steps=steps)
    return out


def priced(row):
    return not row["missing"] and row["net"] > 0


def easiest_key(row):
    return (len(row["steps"]), -row["perHour"], row["spell"])


def best_key(row):
    return (-row["perHour"], len(row["steps"]), row["spell"])


def reach_cap(pd, line, level, rank_max):
    caps = [r["cap"] for r in pd.ranks(line) if (r.get("level") or 0) <= level]
    return max([rank_max or 0] + caps)


def learnable(pd, spell, level, serves):
    way = recipeups.learn_way(pd.cd, spell, set(), False)
    if not way:
        return None
    if way["how"] == "trainer":
        npcs = [n for n, rows in pd.cd.teachers.get(spell, {}).items() if any(row[1] <= level for row in rows)]
        return {"how": "trainer", "npcs": sorted(npcs), "pattern": None} if npcs and serves(npcs) else None
    npcs = sorted(pd.cd.sellers(way["pattern"]))
    return {"how": "vendor", "npcs": npcs, "pattern": way["pattern"]} if serves(npcs) else None


def learn_cost(pd, market, spell, way, seen):
    if way["how"] == "trainer":
        return pd.cd.cost(spell, seen)
    return market.vendor_asks(way["pattern"])


def rank(pd, me, held, market, hours, serves, seen=None, prof=None, facts=None):
    profs, lines = [], {}
    for p in me.get("profs") or ():
        if p["name"] not in pd.by_name:
            continue
        line = crafting(pd, p["name"])
        book = (me.get("books") or {}).get(p["name"]) or {}
        profs.append({"name": p["name"], "line": line, "rank": p.get("rank") or 0, "max": p.get("max") or 0,
                      "kind": "craft" if line is not None else "gather", "read": bool(book.get("known"))})
        if line is not None and (prof is None or prof == p["name"]):
            lines[p["name"]] = (line, book, profs[-1])
    places = places_of(held, me.get("name"))
    facts = facts or (lambda spell: {})
    rows = []
    for name, (line, book, _) in sorted(lines.items()):
        for spell in sorted(int(s) for s in book.get("known") or ()):
            row = reckon(pd, market, spell, places, hours, facts(spell))
            if row:
                rows.append({**row, "profession": name})
    earning = [r for r in rows if priced(r) and not r["cooldown"]]
    ready = sorted((r for r in rows if r["cooldown"] and not r["missing"]), key=lambda r: (-r["net"], r["spell"]))
    best = max((r["perHour"] for r in earning), default=0)
    learn, earner = [], []
    for name, (line, book, p) in sorted(lines.items()):
        known = {int(s) for s in book.get("known") or ()}
        top = reach_cap(pd, line, me.get("level") or 1, p["max"])
        for spell in sorted({int(s) for s in pd.cd.profs.get(str(line), {}).get("recipes") or ()} - known):
            skill = pd.learnt_at(spell)
            skill = UNKNOWN_SKILL if skill is None else skill
            if skill > top or facts(spell).get("cd"):
                continue
            way = learnable(pd, spell, me.get("level") or 1, serves)
            row = way and reckon(pd, market, spell, places, hours, facts(spell))
            if not row or not priced(row):
                continue
            cost = learn_cost(pd, market, spell, way, seen)
            gain = row["perHour"] - best
            row.update(profession=name, learn=way, cost=cost, skill=skill, short=max(0, skill - p["rank"]),
                       payback=round(cost / gain, 2) if cost is not None and gain > 0 else None)
            earner.append(row)
            if skill <= p["rank"] and row["payback"] is not None:
                learn.append(row)
    tables = {"easiest": sorted(earning, key=easiest_key)[:TABLE_MOST], "best": sorted(earning, key=best_key)[:TABLE_MOST],
              "learn": sorted(learn, key=lambda r: (r["payback"], -r["perHour"], r["spell"]))[:TABLE_MOST],
              "earner": sorted(earner, key=best_key)[:TABLE_MOST]}
    unpriced = [{"spell": r["spell"], "name": r["name"], "items": [m["item"] for m in r["missing"]]}
                for r in rows if r["missing"]]
    return {"hours": hours, "profs": profs, "prof": prof, "rows": rows, "best": best, "ready": ready,
            "unpriced": unpriced, "leads": {k: (v[0] if v else None) for k, v in tables.items()}, "tables": tables}


def recipe_facts(spell):
    import gamedata
    return gamedata.spell_facts().get(int(spell)) or {}


def serving(hub, faction):
    import facts
    import layers
    bit = facts.faction_bit(faction)
    by = {sv.get("id"): sv for sv in getattr(hub.world, "services", None) or ()}
    return lambda npcs: any(n in by and not layers.attacks(by[n], bit) for n in npcs)


def answer(hub, house=None, prof=None):
    import auction
    import goods
    import planning
    me = hub.characters.last() or {}
    out = {"house": None, "now": time.time(), "playing": me.get("name"), "made": None}
    market = craftmoney.market_of(hub, house)
    if not me or market is None:
        return out
    pd = planning.prof_data()
    home = auction.house_key(me.get("realm"), me.get("faction"))
    snap = hub.characters.snapshot()
    held = goods.house_holdings(snap, home)
    books = {n: {"known": set(b.get("known") or ())} for n, b in (me.get("recipes") or {}).items()}
    got = rank(pd, {"name": me.get("name"), "level": me.get("level") or 1, "profs": me.get("professions") or [],
                    "books": books}, held, market, craftmoney.session_hours(), serving(hub, me.get("faction") or ""),
               planning.seen_prices(hub), prof, recipe_facts)
    shown = {k: v for k, v in got.items() if k != "rows"}
    rows = [r for t in got["tables"].values() for r in t] + got["ready"]
    ids = {r["item"] for r in rows} | {g["item"] for r in rows for g in r["reagents"]}
    ids |= {i for u in got["unpriced"] for i in u["items"]}
    ids |= {r["learn"]["pattern"] for r in got["tables"]["earner"] if r["learn"]["pattern"]}
    infos = hub.auction.infos(sorted(str(i) for i in ids)) if ids else {}
    items = {str(i): {"n": (infos.get(str(i)) or {}).get("n") or pd.cd.item_name(i), "q": (infos.get(str(i)) or {}).get("q"),
                      "icon": (infos.get(str(i)) or {}).get("icon")} for i in ids}
    listing = hub.auction.listing_of(house)
    out.update(shown, house=listing["house"], made=bool(listing["listing"]), items=items, hold=list(market.hold()),
               seen=goods.place_times(snap, home).get(me.get("name")) or {})
    return out
