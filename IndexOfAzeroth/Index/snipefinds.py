# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import os
import threading

import upgradefinds
from serverlog import log_error

PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "snipefinds.json")
LOOK = 30.0
UNDER = 0.5
GAIN = 2000
WHICH = ("here", True, 1.0)


def outlier(pick):
    import auctionpicks
    sell, up_to = pick.get("sellAt"), pick.get("upTo")
    return (pick.get("plan") == "house" and pick.get("word") in ("medium", "high") and bool(sell) and up_to is not None
            and up_to <= UNDER * sell and (pick.get("bad") or 0) >= GAIN
            and ((pick.get("evidence") or {}).get("at") or 0) >= auctionpicks.SALES_FIRM)


def mark(answer, mine, wears):
    seen, scan = mine.get("seen") or {}, (answer or {}).get("newestId")
    found, out = [], None
    for p in ((answer or {}).get("buy") or {}).get("picks") or ():
        if not outlier(p) or not wears(str(p["item"])):
            continue
        key, level = str(p["item"]), upgradefinds.price_level(p["upTo"])
        found.append([key, level])
        if key in seen and level >= seen[key]:
            continue
        if out is None or p["bad"] > out["bad"]:
            out = {"item": p["item"], "name": p.get("name"), "q": p.get("q"), "icon": p.get("icon"), "price": p["upTo"],
                   "sells": p["sellAt"], "units": p.get("units"), "bad": p["bad"], "scan": scan,
                   "at": answer.get("newest"), "key": key, "level": level}
    if scan is None or mine.get("popped") == scan:
        out = None
    return out, found


class Snipes:

    def __init__(self, hub, kept=None, log=log_error):
        self.hub, self.log = hub, log
        self.kept = kept if kept is not None else upgradefinds.Kept(PATH)
        self.woken = threading.Event()
        self.asked = None
        self.brief = None

    def idle(self):
        import planning
        import walksahead
        if planning.asked_now(self.hub):
            return "someone asked for a plan or a way"
        return walksahead.Ahead.memory()

    def answer(self):
        import auctionmarket
        import auctionpicks
        import counting
        got = self.hub.auction.house_of(None)
        folder = got.get("folder")
        market = auctionmarket.load(folder) if folder else None
        if not market or market.get("mark") != auctionmarket.MARK:
            return None
        name = counting.picks_name(self.hub, *WHICH)
        if (market.get("rests"), name) != self.asked and not self.idle():
            self.asked = (market.get("rests"), name)
            counting.picks(self.hub, None, *WHICH)
        answer = auctionpicks.answer_kept(folder, name)
        return answer if answer and answer.get("newestId") == market.get("newestId") else None

    def look(self):
        key = self.hub.characters.current
        answer = self.answer() if key else None
        find = None
        if answer is not None:
            wears = self.wears()
            if not self.kept.has(key):
                self.kept.seed(key, mark(answer, self.kept.of(key), wears)[1])
            find, _ = mark(answer, self.kept.of(key), wears)
        return self.tell(find)

    def wears(self):
        import gamedata
        import nextupgrades
        import planning
        me, _ = planning.wearer(self.hub)
        profs = (planning.prof_state(self.hub) or {}).get("profs")

        def wears(key):
            it = gamedata.ITEM_TIPS.stats(key)
            return not (it and it.get("inv")) or nextupgrades.could_be(it, me, profs, nextupgrades.NOW)
        return wears

    def tell(self, find=None):
        brief = {"version": self.kept.version, "find": find}
        if brief != self.brief:
            self.brief = brief
            self.hub.publish(snipeFinds=brief)
        return brief

    def told(self, key, find, scan):
        ok = self.kept.seen(key, [find]) and self.kept.popped(key, scan)
        if ok:
            self.wake()
        return ok

    def watch(self):
        while True:
            self.woken.wait(LOOK)
            self.woken.clear()
            try:
                self.look()
            except Exception:
                self.log("the snipe finds")

    def wake(self):
        self.woken.set()
