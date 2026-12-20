# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import bisect
import math
import os
import threading
import time

import ahead
import store
import storewriter
from serverlog import log_error

ROOT = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(ROOT, "data", "upgradefinds.json")
LIST = "upgradelist.json"
STEP = 1.05
KEYS_MOST = 2000
GAINS_SHOWN = 3



_fair = {"of": None, "prices": {}}


def fair_price(folder, key):
    import auctiondays
    import auctionmarket
    import counting
    got = auctionmarket.load(folder) if folder else None
    if got is None:
        return None
    if _fair["of"] is not got:
        holds = counting.state_holds(folder)
        measured = ((auctiondays.load_model(folder) or {}).get("q") or {}).get("items") or {}
        _fair.update(of=got, prices={r["item"]: r["state"]["level"] for r in got.get("items") or ()
                                     if fair_level(r, holds, measured)})
    price = _fair["prices"].get(str(key))
    return round(price) if price else None


def fair_level(r, holds, measured):
    import counting
    st = r.get("state")
    return (isinstance(st, dict) and bool(st.get("level")) and st.get("sure") is True and r["item"] in measured
            and not counting.uncertain_state(st, holds)["uncertain"])


DEAR_STATE = "spiking"


def dear(price, fair):
    import auctiondays
    return bool(price and fair) and auctiondays.state_of(price / fair - 1) == DEAR_STATE


GOOD_STATES = ("falling", "crashing")


def good(price, fair):
    import auctiondays
    return bool(price and fair) and auctiondays.state_of(price / fair - 1) in GOOD_STATES


def price_level(price):
    return math.floor(math.log(max(price, 1)) / math.log(STEP))


def gains(st, worn, w):
    a, b = st or {}, worn or {}
    diffs = [(k, (a.get(k) or 0) - (b.get(k) or 0)) for k in dict.fromkeys([*a, *b])]
    up = sorted(((k, d) for k, d in diffs if (w.get(k) or 0) * d > 0.001), key=lambda kd: -(w.get(kd[0]) or 0) * kd[1])
    return [[k, round(d, 2)] for k, d in up[:GAINS_SHOWN]]


def crafts_of(record):
    record = record or {}
    profs = tuple(sorted((p.get("name"), p.get("rank") or 0) for p in record.get("professions") or () if p.get("name")))
    known = tuple(sorted((n, tuple(sorted(map(str, (b or {}).get("known") or ()))))
                         for n, b in (record.get("recipes") or {}).items()))
    return profs, known




def mark(answer, mine, gold, held=(), scan=None, fair=lambda key: None):
    from nextupgrades import gold_short
    seen, dismissed = mine.get("seen") or {}, mine.get("dismissed") or {}
    held = set(held)
    new, big = 0, []

    def row_of(r):
        nonlocal new
        way = r.get("way") or {}
        if way.get("price"):
            r = {**r, "way": {**way, "short": gold_short(way["price"], gold)}}
        price = (r.get("ah") or {}).get("value")
        if not price or r["item"] in held or not r.get("now"):
            return r
        key = str(r["item"])
        level = price_level(price)
        if key in dismissed and level >= dismissed[key]:
            return None
        fresh = key not in seen or level < seen[key]
        value = fair(key)
        large = fresh and r.get("kind") == "clear" and good(price, value) and not gold_short(price, gold)
        new += fresh
        if large:
            big.append({"item": r["item"], "name": r.get("name"), "q": r.get("q"), "icon": r.get("icon"), "price": price,
                        "fair": value, "tag": r.get("tag"), **{k: r[k] for k in ("slot", "over", "moves", "hand") if k in r}})
        return {**r, "find": {"key": key, "level": level, "price": price, "fair": value, "good": good(price, value),
                              "new": fresh, "big": large}}

    def slots_of(slots):
        out = []
        for s in slots or ():
            rows = [x for x in map(row_of, s["items"]) if x is not None]
            if rows:
                out.append({**s, "items": rows})
        return out
    got = {**answer, "slots": slots_of(answer.get("slots")), "apart": slots_of(answer.get("apart"))}
    waiting = big and scan is not None and mine.get("popped") != scan
    return got, {"new": new, "big": {"scan": scan, "items": big} if waiting else None}




def trimmed(d):
    return dict(list(d.items())[-KEYS_MOST:])


class Kept:

    def __init__(self, path=None):
        self.path = path or PATH
        self.lock = threading.Lock()
        got = store.load_json(self.path, {})
        self.data = {k: v for k, v in got.items() if isinstance(v, dict)} if isinstance(got, dict) else {}
        self.version = 0

    def of(self, key):
        with self.lock:
            got = self.data.get(key) or {}
            return {"seen": dict(got.get("seen") or {}), "dismissed": dict(got.get("dismissed") or {}),
                    "popped": got.get("popped")}

    def _change(self, key, change):
        with self.lock:
            got = self.data.setdefault(key, {"seen": {}, "dismissed": {}, "popped": None})
            change(got)
            got["seen"], got["dismissed"] = trimmed(got.get("seen") or {}), trimmed(got.get("dismissed") or {})
            self.version += 1
            storewriter.save_json_later(self.path, self.data)

    def seen(self, key, finds):
        if not key or not isinstance(finds, list) or not all(fits(f) for f in finds):
            return False

        def change(got):
            for k, level in finds:
                got["seen"].pop(k, None)
                got["seen"][k] = level
        self._change(key, change)
        return True

    def has(self, key):
        with self.lock:
            return key in self.data

    def seed(self, key, finds):
        if not key or self.has(key) or not all(fits(f) for f in finds):
            return False
        self._change(key, lambda got: got["seen"].update((k, level) for k, level in finds))
        return True

    def dismiss(self, key, find):
        if not key or not fits(find):
            return False

        def change(got):
            got["dismissed"].pop(find[0], None)
            got["dismissed"][find[0]] = find[1]
        self._change(key, change)
        return True

    def popped(self, key, scan):
        if not key or not isinstance(scan, int):
            return False
        self._change(key, lambda got: got.__setitem__("popped", scan))
        return True

    def move(self, old, new):
        with self.lock:
            if old not in self.data:
                return False
            self.data[new] = self.data.pop(old)
            storewriter.save_json_later(self.path, self.data)
            return True


def purse(answer, gold):
    if answer is None:
        return None
    return bisect.bisect_right(((answer.get("purse") or {}).get("prices")) or (), gold or 0)


def fits(find):
    return (isinstance(find, list) and len(find) == 2 and isinstance(find[0], str) and 0 < len(find[0]) <= 40
            and isinstance(find[1], int))




class Finds(ahead.Watch):
    what = "the upgrade finds"

    def __init__(self, hub, kept=None, run=None, log=log_error):
        super().__init__(hub, log)
        self.kept = kept if kept is not None else getattr(hub, "upgradefinds", None) or Kept()
        self.run = run or (lambda h: __import__("nextupgrades").answer(h))
        self.made = None
        self.version = 0
        self.brief = None
        self.path = os.path.join(os.path.dirname(self.kept.path), LIST)
        self.read_kept()

    def read_kept(self):
        got = store.load_json(self.path, {})
        if not isinstance(got, dict) or not isinstance(got.get("who"), str) or not isinstance(got.get("list"), dict):
            return
        with self.lock:
            self.answers[()] = (got["who"], got["list"])
            self.made = got.get("made") if isinstance(got.get("made"), dict) else None

    def held(self):
        with self.lock:
            return self.answers.get((), (None, None))

    def mine(self):
        who, answer = self.held()
        return answer if who == self.hub.characters.current else None

    def holds(self):
        return bool((self.mine() or {}).get("known"))

    def house(self):
        ah = getattr(self.hub, "auction", None)
        if ah is None:
            return None, None, None, 0
        key = ah.default_house()
        with ah.lock:
            h = ah.houses.get(key) if key else None
            version = ah.version
        if h is None:
            return key, None, None, version
        with h.lock:
            newest = h.scans[-1]["id"] if h.scans else None
        return key, h.folder if h.keep else None, newest, version

    def signature(self):
        import auctionmarket
        import gamedata
        import nextupgrades
        import planning
        import playerstores
        hub = self.hub
        key, folder, _, version = self.house()
        try:
            market = os.path.getmtime(playerstores.standing(os.path.join(folder, auctionmarket.MARKET))) if folder else None
        except OSError:
            market = None
        worn = (hub.extra or {}).get("equipped") or {}
        state = hub.state or {}
        level = state.get("level") or 1
        spec = planning.your_spec(hub)
        return (hub.characters.current, key, version, market, tuple(worn.get("keys") or worn.get("items") or ()), level,
                nextupgrades.usable_level(level, state.get("xp"), state.get("xpMax")), spec.get("name"),
                tuple(spec.get("row") or ()), id(gamedata.stat_weights()), getattr(hub, "data_version", 0),
                crafts_of(planning.Playing(hub).record))

    def purse_moved(self):
        _, answer = self.held()
        if answer is None:
            return False
        import nextupgrades
        return purse(answer, nextupgrades.gold_of(self.hub)) != purse(answer, (answer.get("purse") or {}).get("gold"))

    def moved(self, key, sig):
        return super().moved(key, sig) or self.purse_moved()

    def work(self):
        began, who = time.monotonic(), self.hub.characters.current
        answer = self.run(self.hub)
        if not (isinstance(answer, dict) and answer.get("known")):
            return (None if self.holds() else (who, answer)), False
        with self.lock:
            self.made = {"at": round(time.time()), "s": round(time.monotonic() - began, 1)}
            self.version += 1
        if isinstance(who, str) and isinstance(answer, dict):
            made = self.made
            storewriter.save_json_later(self.path, lambda: {"who": who, "list": answer, "made": made}, indent=None)
        return (who, answer), True

    def look(self):
        ran = super().look()
        if ran:
            self.seed()
        self.tell()
        return ran

    def seed(self):
        key = self.hub.characters.current
        got, _ = self.marked()
        if not key or got is None or not got.get("known") or self.kept.has(key):
            return False
        rows = [r for s in got["slots"] + got["apart"] for r in s["items"]]
        return self.kept.seed(key, [[r["find"]["key"], r["find"]["level"]] for r in rows
                                    if r.get("find") and not r["find"]["big"]])

    def marked(self):
        hub = self.hub
        answer = self.mine()
        if answer is None:
            return None, None
        _, folder, scan, _ = self.house()
        said = hub.characters.game_said() if hasattr(hub.characters, "game_said") else (None, None, None)
        held = set(said[1] or ()) | set(((said[2] or {}).get("items")) or ())
        import nextupgrades
        return mark(answer, self.kept.of(hub.characters.current), nextupgrades.gold_of(hub), held, scan,
                    lambda key: fair_price(folder, key))

    def read(self):
        got, _ = self.marked()
        if got is None:
            self.wake()
            return {"ready": False, "known": True, "slots": [], "apart": []}
        return {**got, "ready": True, "version": self.version, "made": self.made}

    def tell(self):
        _, brief = self.marked()
        brief = {"version": self.version, "kept": self.kept.version, **(brief or {"new": 0, "big": None})}
        if brief != self.brief:
            self.brief = brief
            self.hub.publish(upgradeFinds=brief)
        return brief
