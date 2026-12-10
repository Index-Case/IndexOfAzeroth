# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import auctiondays as ad
import gamedata
import pagesettings

SESSION = "cc.sessionHours"
SESSION_HOURS = 1.0


def session_hours(path=None):
    got = pagesettings.load(path).get(SESSION)
    return float(got) if isinstance(got, (int, float)) and not isinstance(got, bool) and got > 0 else SESSION_HOURS


def sold_share(per_day, hours, units):
    if not per_day or units <= 0:
        return 0.0
    return min(1.0, per_day * hours / 24 / units)


def market_worth(row, cheapest=None):
    p = (row or {}).get("price")
    if not p:
        return None
    st = row.get("state") or {}
    cheapest = row.get("cheapest") if cheapest is None else cheapest
    why = "reset" if row.get("reset") else "spike" if st.get("state") == "spiking" and not st.get("held") else None
    base = p["price"]
    if why:
        held_at = st.get("before") if st.get("state") == "spiking" and st.get("before") is not None else st.get("level")
        base = min(base, held_at) if held_at is not None else base
    sell = base if cheapest is None else min(base, cheapest)
    buy = cheapest if why and cheapest is not None else p["price"]
    return {"sell": sell, "buy": buy, "scale": sell / p["price"] if p["price"] > 0 else 1.0, "why": why,
            "since": st.get("since") if why else None, "before": base if why else None}


def worth_unit(price, fees, share, vendor, listings):
    if price is None:
        return vendor
    lost = listings * fees["deposit"]["share"] * (vendor or 0)
    sold = price * (1 - fees["cut"]) * share + ((vendor or 0) - lost) * (1 - share)
    return max(sold, vendor or 0)


class Market:

    def __init__(self, listing, rows, fees, vendor_pays=gamedata.item_sell_price, vendor_asks=lambda item: None):
        self.listing, self.vendor_pays, self.vendor_asks = listing or {}, vendor_pays, vendor_asks
        self._rows, self._fees = rows, fees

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

    def buy(self, item, units):
        units = max(1, int(units))
        ask = self.vendor_asks(item)
        got = self.listing.get(str(item))
        bought = ad.depth(got[1], units) if got else None
        if bought and (ask is None or bought["average"] < ask):
            return {"price": bought["average"], "units": bought["units"], "deep": bought["units"] >= units,
                    "way": "auction", "scanned": got[0]}
        if ask is None:
            return None
        return {"price": ask, "units": units, "deep": True, "way": "vendor", "scanned": None}

    def worth(self, item, units, hold=None):
        vendor = self.vendor_pays(item)
        hours, listings = hold or self.hold()
        got = self.listing.get(str(item))
        cheapest = ad.depth(got[1], 1) if got else None
        price = cheapest["average"] if cheapest else None
        rule = market_worth(self.rows.get(str(item)), price) if price is not None else None
        if rule:
            price = rule["sell"]
        ask = self.vendor_asks(item)
        if price is not None and ask is not None:
            price = min(price, ask)
        fees = self.fees
        day = ((self.rows.get(str(item)) or {}).get("sales") or {}).get("day")
        share = sold_share(day, hours * listings, units) if price is not None else 0.0
        unit = worth_unit(price, fees, share, vendor, listings)
        way = None if unit is None else "auction" if price is not None and (vendor is None or unit > vendor) else "vendor"
        return {"unit": unit, "way": way, "price": price, "share": round(share, 3), "vendor": vendor, "cut": fees["cut"],
                "cutFrom": fees["from"]["cut"], "hours": hours * listings, "scanned": got[0] if got else None,
                "last": None if got else self.last(item), "why": rule["why"] if rule else None,
                "since": rule["since"] if rule else None}

    def craft(self, makes, reagents, crafts, held=None, hours=SESSION_HOURS, hold=None):
        held = held or {}
        item, each = makes
        made = each * crafts
        missing, scans, cost, rows = [], [], 0.0, []
        for got, per in reagents:
            need = per * crafts
            mine = min(need, held.get(got, 0))
            row = {"item": got, "need": need, "held": mine, "heldUnit": None, "buy": None}
            if mine:
                w = self.worth(got, mine, hold)
                row["heldUnit"] = w["unit"]
                if w["unit"] is None:
                    missing.append({"item": got, "side": "cost", "last": w["last"]})
                else:
                    cost += w["unit"] * mine
            if need > mine:
                b = row["buy"] = self.buy(got, need - mine)
                if b is None:
                    missing.append({"item": got, "side": "cost", "last": self.last(got)})
                else:
                    cost += b["price"] * (need - mine)
                    if b["scanned"]:
                        scans.append(b["scanned"])
            rows.append(row)
        w = self.worth(item, made, hold)
        back = 0.0
        if w["unit"] is None:
            missing.append({"item": item, "side": "back", "last": w["last"]})
        else:
            back = w["unit"] * made
            if w["scanned"]:
                scans.append(w["scanned"])
        net = back - cost
        return {"made": made, "back": round(back), "cost": round(cost), "net": round(net),
                "perHour": round(net / hours) if hours > 0 else None, "worth": w, "reagents": rows, "missing": missing,
                "scanned": min(scans) if scans else None}


def market_of(hub, house=None):
    import auctionmarket as am
    import counting
    import errands
    import planning
    got = hub.auction.listing_of(house)
    if not got.get("house"):
        return None
    folder, pd = got.get("folder"), planning.prof_data()
    me = {"bartering": errands.bartering(planning.me_record(hub))}
    return Market(got["listing"], lambda: {r["item"]: r for r in ((am.load(folder) if folder else None) or {}).get("items") or ()},
                  lambda: counting.house_fees(hub, got["house"]), vendor_asks=lambda item: errands.vendor_price(pd.unit_price(item), me))
