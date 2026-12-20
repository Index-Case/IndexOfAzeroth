# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import math
import time

from facts import MAX_LEVEL, RUN_SPEED, xp_table
import gamedata
from itemsources import sure
import protocol
import market
import native
import upgrades
from mapzones import place_name, world_pos
from questplan import WALK_MARGIN
from upgradefinds import dear, good

LEVELS_AHEAD = 2
NOW = 0
JOURNAL_AHEAD = MAX_LEVEL
READY_SHARE = 0.1
AHEAD_MOST = 3
PER_SLOT = 10
SHORT_SHOWN = 3
OTHER_CONTINENT = 15.0
FAR_MINUTES = 10.0
UNPLACED_MINUTES = OTHER_CONTINENT
QUEST_MINUTES = 5.0
STANDING_MINUTES = 120.0
PURSE_MINUTES = 10.0
EARN_DAYS = 7
EARN_PLAYED = 1.0
NOT_EARNED = frozenset({"mail", "trade", "between", "refund"})
CRAFT_MINUTES = 15.0
CRAFT_AHEAD = 10
SKILL_POINT_MINUTES = 2.0
TAKE_UP_MINUTES = 10.0
GATHER_MINUTES = 10.0
LEVEL_MINUTES = 30.0
EASY_MINUTES = 20.0
BOSS_MINUTES = 8.0
RUN_TOP = 4
KIND_SHARE = {"clear": 1.0, "weak": 0.75, "debatable": 0.5}
VERDICTS = ("clear", "weak", "debatable")
SLOT_GROUP = {12: 11, 14: 13}
SLOT_ORDER = (1, 2, 3, 15, 5, 9, 10, 6, 7, 8, 11, 13, 16, 17, 18)
DUAL_WIELD = {1, 3, 4}
DUAL_WIELD_LEVEL = 10


def rank(worth, minutes):
    return worth / (1 + minutes / EASY_MINUTES)


def order(far, cost, beyond=False, short=0, verdict=0):
    return (short > 0, verdict, bool(beyond), bool(far), cost)


def gold_short(price, gold):
    return max(0, (price or 0) - (gold or 0))


def worth(cmp, wear=1.0):
    return (cmp.get("net") or 0) * KIND_SHARE.get(cmp.get("kind"), 0) * wear


def chance(of, up):
    if of is None:
        return None
    return of * (1.0 if up is None else up)


def tries(p):
    return 1 / p if p else 1.0


def yards_minutes(yards):
    return yards * WALK_MARGIN / RUN_SPEED / 60


def walk(here, there):
    if not here or not there:
        return None
    if here[0] != there[0]:
        return OTHER_CONTINENT
    return yards_minutes(math.hypot(there[1] - here[1], there[2] - here[2]))


def price_minutes(price, gold, earn=None):
    purse = max(gold or 0, 1)
    if not earn or price <= purse:
        return PURSE_MINUTES * (price / purse) ** 2
    within = min(price, gold or 0)
    return PURSE_MINUTES * (within / purse) ** 2 + (price - within) / earn * 60


def earning(book, now, farm_hour=lambda: None):
    from financials import played_in
    since = now - EARN_DAYS * 86400
    played = played_in((book or {}).get("spans") or (), since, now) / 3600
    earned = 0
    for x in (book or {}).get("changes") or ():
        if since <= x["t"] <= now and not x.get("unseen"):
            parts = x.get("parts") or {"": x.get("d") or 0}
            earned += sum(v for cause, v in parts.items() if v > 0 and cause not in NOT_EARNED)
    if played >= EARN_PLAYED and earned > 0:
        return earned / played
    return farm_hour() or None


def wearable(it, level, profs, ahead=LEVELS_AHEAD):
    if (it.get("rl") or 0) > level + ahead:
        return False
    if not it.get("needs"):
        return True
    name, need = it["needs"]
    have = ((profs or {}).get(name) or {}).get("rank") or 0
    return need <= have + (CRAFT_AHEAD if ahead > NOW else 0)


def upgrade(it, me, profs, ahead=LEVELS_AHEAD, ready=None):
    if not could_be(it, me, profs, ahead, ready):
        return None
    v = upgrades.verdict(it, {**me, "level": judged_at(it, me, ready, ahead)})
    return v if v["up"] and v["cmp"] else None


def judged_at(it, me, ready=None, ahead=LEVELS_AHEAD):
    return max(me["level"] + min(ahead, LEVELS_AHEAD) if ready is None else ready, it.get("rl") or 0)


def could_be(it, me, profs, ahead=LEVELS_AHEAD, ready=None):
    if not it or not it.get("inv") or not wearable(it, me["level"], profs, ahead):
        return False
    u = upgrades.usability_for(it, me.get("cls"), judged_at(it, me, ready, ahead), me.get("nums"))
    return u["use"] == "yes" and not u.get("lower")


def usable_level(level, xp, need=None, cap=MAX_LEVEL):
    need = need or xp_table().get(level) or 0
    return level + 1 if xp is not None and need and level < cap and (need - xp) / need < READY_SHARE else level


def clear_margin(worth_of, best):
    return worth_of >= best + max(upgrades.CLEAR_MIN, best * upgrades.CLEAR_OF)


def good_price(got):
    return all(good(w["price"], w.get("typical")) for w in got if w["kind"] == "auction" and w.get("price"))




def slots_of(inv, cls, level):
    slots = upgrades.SLOTS_FOR.get(inv) or []
    return slots if inv != 13 or (cls in DUAL_WIELD and level >= DUAL_WIELD_LEVEL) else slots[:1]


def worn_from(it, cls):
    level = max(1, it.get("rl") or 1)
    u = upgrades.usability_for(it, cls, level)
    if u["use"] == "later":
        level = u["level"]
        u = upgrades.usability_for(it, cls, level)
    return level if u["use"] in ("yes", "train") and not u.get("lower") else None


class Ahead:

    def __init__(self, items, cls, w, tips, table, cap=MAX_LEVEL):
        self.cap, self.best = cap, {}
        for item in items:
            row = table.get(str(item))
            if not row or row[3]:
                continue
            it = tips.stats(item)
            if not it or not it.get("inv") or not it.get("st"):
                continue
            level = worn_from(it, cls)
            if level is None or level > cap:
                continue
            for slot in slots_of(it["inv"], cls, level):
                score = upgrades.gear_score(upgrades.in_slot(it["st"], slot), w)
                best = self.best.setdefault(SLOT_GROUP.get(slot, slot), [0.0] * (cap + 1))
                best[level] = max(best[level], score)

    def replaced(self, slot, score, start):
        best = self.best.get(SLOT_GROUP.get(slot, slot)) or ()
        bar = score + max(upgrades.CLEAR_MIN, score * upgrades.CLEAR_OF)
        return next((level for level in range(start + 1, min(self.cap, len(best) - 1) + 1) if best[level] >= bar), self.cap)


def wear_share(level, start, end, cap=MAX_LEVEL):
    if level >= cap or start >= cap:
        return 1.0
    xp = xp_table()
    ahead = sum(xp.get(n) or 0 for n in range(level, cap))
    worn = sum(xp.get(n) or 0 for n in range(start, min(end, cap)))
    return min(1.0, worn / ahead) if ahead else 1.0


_ahead = {}
AHEAD_KEPT = 4


def ahead_for(look, me, tips, table):
    data = (table, look.farm.world.item_drops(), look.rewards, tips)
    key = (me.get("cls"), tuple(sorted((me.get("w") or {}).items())), look.me.get("faction"), len(look.plan.done),
           *map(id, data))
    got = _ahead.get(key)
    if got is None:
        got = (data, Ahead(look.sure_items(), me.get("cls"), me.get("w") or {}, tips, table))
        while len(_ahead) >= AHEAD_KEPT:
            _ahead.pop(next(iter(_ahead)))
        _ahead[key] = got
    return got[1]




def ways(src, plan, here, gold, level, ahead=LEVELS_AHEAD, earn=None):
    out = []

    def go(kind, minutes, away, zone=None, abroad=False, unplaced=False, **more):
        out.append({"kind": kind, "minutes": minutes + (UNPLACED_MINUTES if unplaced else away or 0), "away": away,
                    "abroad": abroad, "far": abroad or unplaced or (away or 0) > FAR_MINUTES, "zone": zone, "sure": False,
                    "beyond": False, "short": 0, **({"unplaced": True} if unplaced else {}), **more})

    def at(there, kind, minutes, zone=None, **more):
        away = walk(here, there)
        if there and kind in ("drop", "once", "quest", "gather"):
            more["at"] = dict(zip(("inst", "n", "w"), there))
        go(kind, minutes, away, zone=zone or (place_name(None, *there) if there else None),
           abroad=bool(here and there and here[0] != there[0]), unplaced=away is None, **more)

    runs = src.get("runs") or ()
    in_runs = {r["questId"] for r in runs if r.get("questId")}
    for q in src["quests"]:
        if q.get("id") in in_runs:
            continue
        first = plan.by_id.get(q["first"]) or {}
        st = (first.get("start") or [{}])[0]
        there = world_pos(st["map"], (st.get("x") or 0) / 100, (st.get("y") or 0) / 100) if st.get("map") else None
        at(there, "quest", QUEST_MINUTES * (q["before"] + 1), st.get("zone"), quest=q["name"], before=q["before"], sure=True)
    v = src["vendor"]
    if v:
        price, pvp = v.get("price"), bool(v.get("pvp"))
        go("vendor", (price_minutes(price, gold, earn) if price else 0) + (STANDING_MINUTES if pvp else 0),
           yards_minutes(v.get("yards") or 0), v.get("zone"), vendor=v["name"], price=price, sure=not pvp,
           short=gold_short(price, gold), **({"pvp": True} if pvp else {}))
    ah, house = src["auction"], src.get("auctioneer")
    if ah and ah.get("value") and house:
        go("auction", price_minutes(ah["value"], gold, earn), yards_minutes(house.get("yards") or 0), house.get("zone"),
           auctioneer=house["name"], price=ah["value"], typical=ah.get("fair"), short=gold_short(ah["value"], gold),
           dear=dear(ah["value"], ah.get("fair")), good=good(ah["value"], ah.get("fair")))
    for d in src["grind"]:
        p = (d.get("kill") or 0) + (d.get("skin") or 0)
        if p > 0:
            at(d.get("near"), "drop", tries(p) * (d.get("sec") or 0) / 60, mob=d["name"], kills=round(tries(p)),
               drop=p, sure=sure(p, None, False))
    for d in src.get("once") or ():
        p = chance((d.get("kill") or 0) + (d.get("skin") or 0), d.get("up"))
        if p:
            kills, wait = tries(p), (d.get("respawn") or 0) / 60
            at(d.get("near"), "once", (d.get("sec") or 0) / 60 + (kills - 1) * wait, mob=d["name"], kills=round(kills),
               respawn=max(1, round(wait)), rare=bool(d.get("rare")), up=d.get("up"),
               drop=(d.get("kill") or 0) + (d.get("skin") or 0),
               sure=sure((d.get("kill") or 0) + (d.get("skin") or 0), d.get("up"), d.get("rare")))
    for r in runs:
        if r["open"] > level + ahead:
            continue
        p = chance(r.get("chance"), r.get("up"))
        work = QUEST_MINUTES * (r["before"] + 1) if r.get("quest") else 0
        at(r.get("entrance"), "run", BOSS_MINUTES * max(1, r["bosses"]) * tries(p) + work
           + max(0, r["open"] - level) * LEVEL_MINUTES, r["dungeon"], key=r["key"], dungeon=r["dungeon"], raid=r["raid"],
           open=r["open"], runs=round(tries(p)), chance=p, rare=r["rare"], up=r.get("up"),
           drop=None if r.get("quest") else r.get("chance"),
           sure=sure(r.get("chance"), r.get("up"), r["rare"]), beyond=r["open"] > level + LEVELS_AHEAD,
           **{k: r[k] for k in ("boss", "trash", "quest", "before") if k in r})
    for c in src["crafts"]:
        need, have = c.get("skill") or 0, c.get("yours")
        short = need - (have or 0)
        if short > CRAFT_AHEAD:
            continue
        go("craft", CRAFT_MINUTES + max(0, short) * SKILL_POINT_MINUTES + (TAKE_UP_MINUTES if have is None else 0), None,
           profession=c["profession"], skill=c.get("skill"), takeUp=have is None, sure=True)
    for n in src["gather"]:
        go("gather", GATHER_MINUTES, None, node=n["name"], sure=True)
    return out


def row_order(r):
    return (order(r["way"]["far"], -r["rank"], r["beyond"], r["way"]["short"], VERDICTS.index(r["kind"])), r["minutes"],
            str(r["item"]))


def slot_rows(rows):
    rows = sorted(rows, key=row_order)
    return [r for r in rows if not r["way"]["short"]][:PER_SLOT] + [r for r in rows if r["way"]["short"]][:SHORT_SHOWN]


def where_to_run(slots):
    runs = {}
    for s in slots:
        best = {}
        for r in s["items"]:
            for key, v in r["sure"].items():
                best[key] = max(best.get(key, 0.0), v)
        for key, v in best.items():
            got = runs.setdefault(key, {"key": key, "slots": [], "value": 0.0})
            got["slots"].append(s["slot"])
            got["value"] = round(got["value"] + v, 6)
    return sorted(runs.values(), key=lambda r: (-r["value"], r["key"]))[:RUN_TOP]


def candidates(items, table, tips, me, profs, ahead, ready):
    for item in items:
        base, bonuses = protocol.split_key(item)
        row = table.get(str(base))
        if not row or row[3] or (row[gamedata.ITEM_REQUIRED] if len(row) > gamedata.ITEM_REQUIRED else 0) > me["level"] + ahead:
            continue
        if bonuses and not could_be(tips.stats(base), me, profs, ahead, ready):
            continue
        yield item, tips.stats(item)


def compared(items, me, profs, ahead, ready):
    if not native.available("gear_totals") or not me.get("weights") or not me.get("w"):
        for item, it in items:
            verdict = upgrade(it, me, profs, ahead, ready)
            if verdict:
                yield item, it, verdict
        return
    w = me["w"]
    priorities = upgrades.Priorities(w)
    chase = priorities.chase(w)
    pairs, changes = [], []
    for item, it in items:
        if not could_be(it, me, profs, ahead, ready):
            continue
        known, against, slot = upgrades.replaced(it["inv"], me["worn"], w, it.get("st"))
        a = upgrades.in_slot(it.get("st"), slot)
        if not known or a is None:
            continue
        b = (against or {}).get("st") or {}
        keys = list(dict.fromkeys([*a, *b]))
        pairs.append((item, it, slot, a, b, keys))
        changes.append([((a.get(k) or 0) - (b.get(k) or 0), w.get(k) or 0, k in priorities.own, k in chase) for k in keys])
    totals = native.call("gear_totals", changes, upgrades.STAT_MIN)
    for i, (item, it, slot, a, b, keys) in enumerate(pairs):
        if totals is None:
            verdict = upgrade(it, me, profs, ahead, ready)
        else:
            gain, loss, chased, owned, holder = totals[i]
            cmp = upgrades.grade(a, b, w, me["weights"], me["cls"], gain, loss, chased, owned,
                                 keys[holder] if holder is not None else None, priorities)
            verdict = None
            if cmp["kind"]:
                u = upgrades.usability_for(it, me["cls"], judged_at(it, me, ready, ahead), me["nums"])
                verdict = upgrades.rated(it, u, cmp, slot, me.get("gear"))
            if native.MODE == "check" and verdict != upgrade(it, me, profs, ahead, ready):
                raise AssertionError(f"Gear verdict differs for {item}")
        if verdict:
            yield item, it, verdict


def pass_over(look, me, gold, tips, listed=(), table=None, kind=None, earn=None):
    if me.get("worn") is None:
        return {"known": False, "slots": [], **({"runs": []} if kind else {"apart": []})}
    level, profs = me["level"], (look.me.get("state") or {}).get("profs")
    ahead = JOURNAL_AHEAD if kind else AHEAD_MOST
    ready = None if kind else usable_level(level, me.get("xp"), me.get("xpMax"))
    table = gamedata.client_table("items.json", "items")[1] if table is None else table
    life = ahead_for(look, me, tips, table)
    picks, prices = {}, set()
    drops = []
    items = look.run_items(kind == "raid") if kind else look.items(listed)
    eligible = candidates(items, table, tips, me, profs, ahead, ready)
    for item, it, v in compared(eligible, me, profs, ahead, ready):
        got = [w for w in ways(look.sources(item, runs_only=bool(kind)), look.plan, look.me.get("here"), gold, level, ahead, earn)
               if not kind or w["kind"] == "run" and w["raid"] == (kind == "raid")]
        if not got:
            continue
        later = max(0, (it.get("rl") or 0) - level)
        if kind == "dungeon" and not later and could_be(it, me, profs, NOW):
            drops.extend((x["key"], item) for x in got if x["open"] <= level)
        start = level + later
        until = life.replaced(v["slot"], upgrades.gear_score(upgrades.in_slot(it.get("st"), v["slot"]), me.get("w") or {}), start)
        share = wear_share(level, start, until, life.cap)
        w = worth(v["cmp"], share)
        prices.update(x["price"] for x in got if x.get("price"))
        best = min(got, key=lambda x: order(x["far"], x["minutes"], x["beyond"], x["short"]))
        minutes = best["minutes"] + later * LEVEL_MINUTES
        beyond = later > LEVELS_AHEAD or best["beyond"]
        sure_runs = {}
        for x in got:
            if x["kind"] == "run" and x["sure"] and not x["beyond"] and later <= LEVELS_AHEAD:
                sure_runs[x["key"]] = max(sure_runs.get(x["key"], 0.0), round(rank(w, x["minutes"] + later * LEVEL_MINUTES), 6))
        picks.setdefault(SLOT_GROUP.get(v["slot"], v["slot"]), []).append(
            {"item": item, "slot": v["slot"], "tag": v["tag"], "kind": v["cmp"]["kind"], "worth": round(w, 4), "minutes": round(minutes, 1),
             "rank": round(rank(w, minutes), 6), "way": best, "from": it["rl"] if later else None, "beyond": beyond,
             "until": until if until < life.cap else None, "wear": round(share, 3), "also": len(got) - 1,
             "sure": sure_runs, "up": later, "apart": ready is not None and level + later > ready, "good": good_price(got),
             "now": could_be(it, me, profs, NOW)})
    slots, apart = [], []
    for slot in SLOT_ORDER:
        rows = picks.get(slot, ())
        best = max((r["worth"] for r in rows if not r["apart"]), default=0.0)
        far = slot_rows(r for r in rows if r["apart"] and r["good"] and clear_margin(r["worth"], best))
        rows = slot_rows(r for r in rows if not r["apart"])
        if rows:
            slots.append({"slot": slot, "items": rows})
        if far:
            apart.append({"slot": slot, "items": far})
    if kind:
        slots.sort(key=lambda s: row_order(s["items"][0]))
    shown = [r["item"] for s in slots + apart for r in s["items"]]
    infos, ah = gamedata.item_infos(shown), ({} if kind else look.auction(shown))
    for s in slots + apart:
        for r in s["items"]:
            info = infos.get(str(r["item"])) or {}
            r.update(name=info.get("n"), q=info.get("q"), icon=info.get("icon"), ah=ah.get(str(r["item"])),
                     iconStored=market.icon_stored(info["icon"]) if info.get("icon") else False,
                     keys=None if kind else look.keys(r["item"], ah.get(str(r["item"])) or {}))
    return {"known": True, "slots": slots, **({"_drops": drops} if kind == "dungeon" else {}),
            **({"runs": where_to_run(slots)} if kind
                                               else {"apart": apart, "purse": {"gold": gold, "prices": sorted(prices)}})}


def gold_of(hub):
    return ((hub.status or {}).get("nums") or {}).get("money") or 0


def answer(hub, kind=None):
    import itemsources
    import planning
    from upgradefinds import gains
    look = itemsources.lookup(hub)
    me, ids = planning.wearer(hub)
    gold = gold_of(hub)
    tips = gamedata.ITEM_TIPS
    earn = None
    if not kind:
        key, here = hub.characters.current, look.me.get("here")
        book = hub.financials.source.book(key) if key and getattr(hub, "financials", None) else None
        earn = earning(book, time.time(),
                       lambda: look.farm.gold_hour(look.me["level"], look.me["faction"], here) if here else None)
    got = pass_over(look, me, gold, tips, () if kind else hub.auction.listed_keys(), kind=kind, earn=earn)
    if kind == "dungeon":
        import dungeon_picks
        got["overview"] = dungeon_picks.overview(hub, look.plan, got.pop("_drops", []))
    if kind:
        return got
    rows = [r for s in got["slots"] + got["apart"] for r in s["items"]]
    infos = gamedata.item_infos([i for i in ids.values() if i])

    def named(slot):
        info = infos.get(str(ids.get(slot) or 0)) or {}
        return {"item": ids[slot], "name": info.get("n"), "q": info.get("q")} if ids.get(slot) else None
    for r in rows:
        st, inv = (tips.stats(r["item"]) or {}).get("st"), (tips.stats(r["item"]) or {}).get("inv")
        _, had, _ = upgrades.replaced(inv, me["worn"], me["w"], st)
        moves = isinstance(had, dict) and had.get("moves")
        r["over"] = named(17 if moves else r["slot"])
        if moves:
            r["moves"] = named(16)
        if inv in upgrades.ONE_HANDERS:
            r["hand"] = {"also": upgrades.also_in(inv, me["worn"], me["w"], me.get("weights"), me.get("cls"), st)}
        new = upgrades.in_slot(st, r["slot"])
        old = had.get("st") if isinstance(had, dict) else None
        r["gains"] = gains(new, old, me["w"])
        r["losses"] = [[stat, -amount] for stat, amount in gains(old, new, me["w"])]
    return got
