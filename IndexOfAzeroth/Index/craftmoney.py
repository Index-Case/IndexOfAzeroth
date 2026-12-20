# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import time

import auctiondays as ad
import gamedata
import pagesettings

SESSION = "cc.sessionHours"
SESSION_HOURS = 1.0


def session_hours(path=None):
    got = pagesettings.load(path).get(SESSION)
    return float(got) if isinstance(got, (int, float)) and not isinstance(got, bool) and got > 0 else SESSION_HOURS


RAISED = {"spiking": "spike", "rising": "raised"}


def market_worth(row, cheapest=None):
    p = (row or {}).get("price")
    if not p:
        return None
    st = row.get("state") or {}
    cheapest = row.get("cheapest") if cheapest is None else cheapest
    why = "reset" if row.get("reset") else RAISED.get(st.get("state")) if not st.get("held") else None
    base = p["price"]
    if why:
        held_at = st.get("before") if st.get("state") in RAISED and st.get("before") is not None else st.get("level")
        base = min(base, held_at) if held_at is not None else base
    sell = base if cheapest is None else min(base, cheapest)
    buy = cheapest if why and cheapest is not None else p["price"]
    return {"sell": sell, "buy": buy, "scale": sell / p["price"] if p["price"] > 0 else 1.0, "why": why,
            "since": st.get("since") if why else None, "before": base if why else None}


def counted_at(row, cheapest):
    rule = market_worth(row, cheapest)
    if not rule or not rule["why"]:
        return {"most": None, "why": None, "since": None, "before": None}
    return {"most": rule["sell"], "why": rule["why"], "since": rule["since"], "before": rule["before"]}


class Market:

    def __init__(self, listing, rows, fees, vendor_pays=gamedata.item_sell_price, vendor_asks=lambda item: None,
                 sell=lambda key, row, asks, units, most: None):
        self.listing, self.vendor_pays, self.vendor_asks, self.sell = listing or {}, vendor_pays, vendor_asks, sell
        self._rows, self._fees = rows, fees
        self._sales = {}
        self.stamp = None
        self.made_from = {"folder": None, "scans": []}

    @property
    def rows(self):
        if callable(self._rows):
            self._rows = self._rows()
        return self._rows or {}

    @property
    def fees(self):
        if callable(self._fees):
            self._fees = self._fees()
        return self._fees

    def hold(self):
        import auctionpicks
        return auctionpicks.hold_of(self.fees)

    def last(self, item):
        got = (self.rows.get(str(item)) or {}).get("lastListed")
        return {"at": got[0], "price": round(got[1])} if got else None

    def listed(self, item):
        got = self.listing.get(str(item))
        bought = ad.depth(got[1], 10 ** 9) if got else None
        return int(bought["units"]) if bought else 0

    def buy(self, item, units):
        units = max(1, int(units))
        ask = self.vendor_asks(item)
        got = self.listing.get(str(item))
        bought = ad.depth(got[1], units) if got else None
        if bought and (ask is None or bought["average"] < ask):
            return {"price": bought["average"], "units": bought["units"], "cost": bought["cost"],
                    "deep": bought["units"] >= units, "way": "auction", "scanned": got[0]}
        if ask is None:
            return None
        return {"price": ask, "units": units, "cost": ask * units, "deep": True, "way": "vendor", "scanned": None}

    def sale(self, item, units):
        key, units = str(item), max(1, int(units))
        if (key, units) in self._sales:
            return self._sales[key, units]
        vendor = self.vendor_pays(item)
        got, row = self.listing.get(key), self.rows.get(key)
        cheapest = ad.depth(got[1], 1) if got else None
        bound = counted_at(row, cheapest["average"] if cheapest else None)
        pick = self.sell(key, {**row, "vendorPays": vendor}, got[1], units, bound["most"]) if row and got else None
        out = {"gold": None, "bad": None, "way": None, "price": None, "post": 0, "sells": None, "days": None, "word": None,
               "steps": None, "lowered": [], "backed": False,
               "seen": None, "hold": list(self.hold()), "vendor": vendor, "scanned": got[0] if got else None,
               "last": None if got else self.last(item), "cheapest": cheapest["average"] if cheapest else None,
               "why": None, "since": None, "before": None}
        if pick and pick["way"] == "house":
            out.update(gold=pick["gold"], bad=round(pick["p10"] + units * (vendor or 0)), way="house", price=pick["listAt"],
                       post=pick["post"], sells=pick["sells"], days=pick["days"], word=pick["word"],
                       steps=pick["steps"], lowered=pick["lowered"], backed=pick["backed"],
                       seen=(pick.get("evidence") or {}).get("at"), why=bound["why"], since=bound["since"],
                       before=bound["before"])
        elif vendor:
            out.update(gold=units * vendor, bad=units * vendor, way="vendor")
        self._sales[key, units] = out
        return out

    def craft(self, makes, reagents, crafts, held=None):
        held = held or {}
        item, each = makes
        made = each * crafts
        missing, scans, spend, held_gold, spare_gold, rows = [], [], 0.0, 0.0, 0.0, []
        for got, per in reagents:
            need = per * crafts
            mine = min(need, held.get(got, 0))
            row = {"item": got, "need": need, "held": mine, "heldGold": None, "buy": None, "spare": 0, "spareGold": 0}
            if mine:
                s = self.sale(got, mine)
                row["heldGold"] = s["gold"]
                if s["gold"] is None:
                    missing.append({"item": got, "side": "cost", "why": "price", "last": s["last"]})
                else:
                    held_gold += s["gold"]
            if need > mine:
                b = row["buy"] = self.buy(got, need - mine)
                if b is None:
                    missing.append({"item": got, "side": "cost", "why": "price", "last": self.last(got)})
                elif not b["deep"]:
                    missing.append({"item": got, "side": "cost", "why": "thin", "listed": int(b["units"]), "last": None})
                else:
                    spend += b["cost"]
                    row["spare"] = int(b["units"] - (need - mine))
                    if row["spare"] > 0:
                        row["spareGold"] = self.sale(got, row["spare"])["gold"] or 0
                        spare_gold += row["spareGold"]
                    if b["scanned"]:
                        scans.append(b["scanned"])
            rows.append(row)
        cost = spend + held_gold - spare_gold
        s = self.sale(item, made)
        back = bad = 0.0
        if s["gold"] is None:
            missing.append({"item": item, "side": "back", "why": "price", "last": s["last"]})
        else:
            back, bad = s["gold"], s["bad"]
            if s["scanned"]:
                scans.append(s["scanned"])
        return {"made": made, "sale": s, "back": round(back), "cost": round(cost), "spend": round(spend),
                "heldGold": round(held_gold), "net": round(back - cost), "bad": round(bad - cost), "reagents": rows,
                "missing": missing, "scanned": min(scans) if scans else None}


def market_of(hub, house=None, serves=lambda npcs: True):
    import auctionmarket as am
    import counting
    got = hub.auction.listing_of(house)
    if not got.get("house"):
        return None
    folder = got.get("folder")
    kept = {}

    def market():
        if "market" not in kept:
            kept["market"] = (am.load(folder) if folder else None) or {}
        return kept["market"]

    def fees():
        if "fees" not in kept:
            kept["fees"] = counting.house_fees(hub, got["house"])
        return kept["fees"]
    asks, me = vendor_asks(hub, serves)
    scans = list(got.get("scans") or ())
    out = Market(got["listing"], lambda: {r["item"]: r for r in market().get("items") or ()}, fees, vendor_asks=asks,
                 sell=seller(market, folder, scans, fees))
    out.stamp = repr((got["house"], market().get("rests"), [m.get("id") for m in scans][-1:], fees(), me))
    out.made_from = {"folder": folder, "scans": scans}
    return out


def vendor_asks(hub, serves=lambda npcs: True):
    import errands
    import planning
    me = {"bartering": errands.bartering(planning.me_record(hub))}
    return Asks(me, serves), me


class Asks:

    def __init__(self, me, serves):
        self.me, self.serves, self.asked = me, serves, {}

    def __call__(self, item):
        if item not in self.asked:
            import errands
            import planning
            pd = planning.prof_data()
            sellers = pd.cd.always_sold(item)
            self.asked[item] = (errands.vendor_price(pd.unit_price(item), self.me)
                                if sellers and self.serves(sorted(sellers)) else None)
        return self.asked[item]


def seller(market, folder, scans, fees, now=None, ctx=None):
    import auctionpicks
    import backtest
    kept = {"ctx": ctx} if ctx else {}

    def sell(key, row, asks, units, most):
        if not folder:
            return None
        if "ctx" not in kept:
            tested = (backtest.load(folder) or {}).get("picks") if folder else None
            kept["ctx"] = auctionpicks.context(market(), ad.load_model(folder), scans, fees(), now or time.time(), tested)
        return auctionpicks.evaluated(key, lambda: auctionpicks.sell_item(key, row, asks, units, kept["ctx"], most=most))
    return sell


def plain(market, items=None):
    rows = market.rows
    keys = set(market.listing) | set(rows) if items is None else {str(i) for i in items}
    return {"listing": {k: market.listing[k] for k in keys if k in market.listing},
            "rows": {k: rows[k] for k in keys if k in rows}, "fees": market.fees,
            "asks": market.vendor_asks, "pays": market.vendor_pays, "stamp": market.stamp, "now": time.time(),
            **market.made_from}


def rebuilt(inputs):
    import auctionmarket as am
    folder, kept = inputs["folder"], {}

    def market():
        if "market" not in kept:
            kept["market"] = (am.load(folder) if folder else None) or {}
        return kept["market"]
    out = Market(inputs["listing"], inputs["rows"], inputs["fees"], vendor_pays=inputs["pays"], vendor_asks=inputs["asks"],
                 sell=seller(market, folder, inputs["scans"], lambda: inputs["fees"], inputs["now"]))
    out.stamp, out.made_from = inputs["stamp"], {"folder": folder, "scans": inputs["scans"]}
    return out
