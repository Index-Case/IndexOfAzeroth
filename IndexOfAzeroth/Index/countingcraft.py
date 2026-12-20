# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import os
import time

import ahead
from auction import in_house
import auctionmarket as am
import crafting
import craftmoney
import store
import ticks


def priced(rows, item):
    row = rows.get(str(item))
    return row if row and row.get("price") else None


def figure(mid, bad):
    return {"mid": round(mid), "bad": round(bad)}


def missing_of(bought, held):
    out = []
    for m in bought["missing"]:
        why = "product" if m["side"] == "back" else "thin" if m["why"] == "thin" else "buy"
        out.append({"item": m["item"], "why": why, "listed": m.get("listed")})
    out += [{"item": m["item"], "why": "sell", "listed": None} for m in held["missing"] if m["side"] == "cost"]
    return out


def craft_row(market, rec, who):
    item, makes = rec["item"], rec["makes"]
    reagents = [(int(i), int(n)) for i, n in rec["reagents"]]
    bought = market.craft((item, makes), reagents, 1)
    held = market.craft((item, makes), reagents, 1, {i: n for i, n in reagents})
    s, sales = bought["sale"], (market.rows.get(str(item)) or {}).get("sales") or {}
    tools = [items[0] for _, items in rec["tools"]] + list(rec["totems"])
    out = {"spell": rec["spell"], "name": rec["name"], "line": rec["line"], "profession": rec["profession"],
           "item": item, "makes": makes, "who": who, "reagents": [], "tools": [{"item": t} for t in tools],
           "value": None, "cost": None, "margin": None, "reagentsValue": None, "versus": None,
           "spend": bought["spend"], "missing": missing_of(bought, held), "word": s["word"],
           "scanned": min([k["scanned"] for k in (bought, held) if k["scanned"]], default=None),
           "product": {**{k: s[k] for k in ("way", "price", "post", "sells", "days", "word", "seen", "hold", "vendor",
                                            "cheapest", "why", "since", "before")},
                       "day": sales.get("day"), "dayLow": sales.get("low"), "dayHigh": sales.get("high")}}
    for b, h in zip(bought["reagents"], held["reagents"]):
        buy, sold = b["buy"] or {}, market.sale(h["item"], h["need"])
        out["reagents"].append({"item": b["item"], "count": b["need"], "way": buy.get("way"), "unit": buy.get("price"),
                                "units": buy.get("units"), "spend": buy.get("cost"), "deep": buy.get("deep"),
                                "spare": b["spare"], "spareGold": b["spareGold"], "sell": sold["way"],
                                "sellGold": h["heldGold"], "sellPrice": sold["price"], "why": sold["why"],
                                "since": sold["since"], "before": sold["before"]})
    sells = s["gold"] is not None
    costed = not any(m["side"] == "cost" for m in bought["missing"])
    valued = not any(m["side"] == "cost" for m in held["missing"])
    if sells:
        out["value"] = figure(bought["back"], s["bad"])
    if costed:
        out["cost"] = figure(bought["cost"], bought["cost"])
    if valued:
        out["reagentsValue"] = figure(held["heldGold"], held["heldGold"])
    if sells and costed:
        out["margin"] = figure(bought["net"], bought["bad"])
    if sells and valued:
        out["versus"] = figure(held["net"], held["bad"])
    return out


def recipes_for(cd, rows, known, every):
    return [int(s) for s, r in cd.recipes.items()
            if r.get("makes") and (s in known or (every and priced(rows, r["makes"][0])))]


def worked_out(hub, market, m, pd, books):
    import workers
    known = {s for b in books for s in b["known"]}
    spells = recipes_for(pd.cd, market.rows, known, True)
    items = {int(i) for s in spells for i in [pd.cd.recipe(s)["makes"][0], *(g[0] for g in pd.cd.recipe(s).get("reagents") or ())]}
    rows = workers.apart(craft_rows, craftmoney.plain(market, items), spells, books, what="the Crafting answers")
    ids = sorted({r["item"] for r in rows if r["item"]} | {g["item"] for r in rows for g in r["reagents"] + r["tools"]})
    infos = hub.auction.infos(ids) if ids else {}

    def named(item):
        info = infos.get(str(item)) or {}
        return {"name": info.get("n") or pd.cd.item_name(item), "q": info.get("q"), "icon": info.get("icon")}
    for r in rows:
        info = named(r["item"])
        r.update(itemName=info["name"], q=info["q"], icon=info["icon"])
        for g in r["reagents"] + r["tools"]:
            info = named(g["item"])
            g.update(name=info["name"], icon=info["icon"])
    fees = market.fees
    return {"made": m.get("made"), "newest": m.get("newest"), "recipes": rows,
            "fees": {"cut": fees["cut"], "deposit": fees["deposit"], "read": fees["read"]}}


def craft_rows(inputs, spells, books):
    import planning
    market, pd = craftmoney.rebuilt(inputs), planning.prof_data()
    src = crafting.Sources(None, pd, talk=0.0)
    rows = []
    for s in spells:
        line = pd.cd.recipe(s).get("prof")
        rec = src.info({"recipe": s, "line": line, "profession": pd.cd.names.get(int(line)) if line else None})
        rows.append(craft_row(market, rec, sorted(b["name"] for b in books if str(s) in b["known"])))
    return rows


def books_of(hub, house):
    return {k: b for k, b in hub.characters.recipe_books().items() if in_house(b["realm"], b["faction"], house)}


def house_recipes(books, items):
    import planning
    pd = planning.prof_data()
    src = crafting.Sources(None, pd, talk=0.0)
    who = {}
    for b in books.values():
        for s in b["known"]:
            who.setdefault(str(s), []).append(b["name"])
    out = []
    for s, names in sorted(who.items()):
        r = pd.cd.recipe(s)
        if not r.get("makes") or not any(int(i) in items for i, _ in r.get("reagents") or ()):
            continue
        line = r.get("prof")
        rec = src.info({"recipe": s, "line": line, "profession": pd.cd.names.get(int(line)) if line else None})
        out.append({"spell": rec["spell"], "name": rec["name"], "item": rec["item"], "makes": rec["makes"],
                    "reagents": [(i, n) for i, n in rec["reagents"]], "who": sorted(set(names))})
    return out


MARK = 2
EVERY = "all"


def kept_name(show):
    return f"craft|{show}"


class Ahead(ahead.Houses):
    what = "the Crafting answers worked out ahead"

    def __init__(self, hub, log=None, start=lambda name, work: work()):
        super().__init__(hub, log, start)
        self.who = None

    def name(self, house, show):
        return kept_name(show)

    def key_of(self, house, name):
        return (house, name[len(kept_name("")):]) if name.startswith(kept_name("")) else None

    def keys(self):
        shows = self.shows()
        return [(house, show) for house in self.houses() for show in shows]

    def work(self, house, show):
        import planning
        import profearn
        got = self.hub.auction.house_of(house)
        m = am.load(got["folder"]) if got["folder"] else None
        market = craftmoney.market_of(self.hub, got["house"], profearn.serving(self.hub, got["house"].partition("|")[2])) if m else None
        if market is None:
            return None, True
        books = [b for k, b in books_of(self.hub, got["house"]).items() if show == EVERY or k == show]
        pd = planning.prof_data()
        rests = (MARK, market.stamp, store.stamp(ticks.PROFESSIONS),
                 tuple(sorted((b["name"], tuple(sorted(b["known"]))) for b in books)))
        return self.kept(got["folder"], (house, show), rests, lambda: worked_out(self.hub, market, m, pd, books))

    def shows(self):
        import profearn
        self.who, _ = profearn.crafter(self.hub.characters.snapshot())
        return [EVERY] + ([self.who] if self.who else [])

    def signature(self, house, show):
        import playerstores
        ah = self.hub.auction
        with ah.lock:
            h = ah.houses.get(house)
        if h is None or not h.keep:
            return None
        with h.lock:
            newest = h.scans[-1]["id"] if h.scans else None
        try:
            market = os.path.getmtime(playerstores.standing(os.path.join(h.folder, am.MARKET)))
        except OSError:
            market = None
        books = sorted((b["name"], tuple(sorted(b["known"]))) for k, b in books_of(self.hub, house).items()
                       if show == EVERY or k == show)
        return market, newest, store.stamp(ticks.PROFESSIONS), tuple(books)


def answer(hub, house=None, every=False, which="all"):
    key = hub.auction.key_of(house)
    out = {"house": key, "now": time.time(), "summarising": False, "working": False, "made": None, "newest": None,
           "fees": None, "recipes": [], "every": bool(every)}
    ahead = getattr(hub, "crafting", None)
    if ahead is None or not key:
        return out
    show = EVERY if which == "all" else hub.characters.current or ahead.who or EVERY
    kept, working = ahead.read(key, show)
    out["working"] = working
    if kept:
        out.update({**kept, "recipes": kept["recipes"] if every else [r for r in kept["recipes"] if r["who"]]})
    return out

