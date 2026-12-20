# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import os
import threading
import time

import store

FILE = os.path.join(os.path.dirname(__file__), "data", "sailings.json")
_lock = threading.Lock()
_observations = 0


def _periods(ride):
    if ride.get("stops"):
        return [round(s["next"] * 60, 4) for s in ride["stops"]]
    return [leg.get("period", round(ride["minutes"] * 60, 4)) for leg in ride["crossings"]]


def corrected(clock, periods):
    if len(periods) == 2:
        legacy = round(round(sum(periods) / 120, 1) * 60) * 2
        if clock["cycle"] == legacy and legacy != round(sum(periods), 4):
            return {**clock, "cycle": round(sum(periods), 4)}
    return clock


class Exchange:

    def __init__(self, realm, rides, path=None):
        self.realm, self.path = realm, path or FILE
        self.periods = {r["name"]: _periods(r) for r in rides if r.get("crossings")}
        self.version = -1
        self.sent = {}

    def valid(self, row):
        periods = self.periods.get(row["line"])
        return (periods and 0 <= row["stop"] < len(periods) and row["time"] <= time.time() + 5
                and (row["cycle"] == 0 or abs(row["cycle"] - sum(periods)) <= 5))

    def news(self):
        if not self.realm or self.version == _observations:
            return None
        first = self.version < 0
        with _lock:
            table = store.load_json(self.path, {}).get(self.realm, {})
            self.version = _observations
        rows = [dict(clock, line=name) for name, clock in table.items() if self.sent.get(name) != clock]
        self.sent = table
        rows = [corrected(row, self.periods[row["line"]]) for row in rows if self.valid(row)]
        return {"t": "sailings", "lines": rows} if first or rows else None

    def receive(self, rows):
        if not self.realm:
            return False
        with _lock:
            saved = store.load_json(self.path, {})
            table = saved.setdefault(self.realm, {})
            changed = False
            for row in rows:
                name = row["line"]
                if not self.valid(row) or table.get(name, {}).get("time", 0) > row["time"]:
                    continue
                clock = {k: row[k] for k in ("time", "stop", "cycle")}
                clock = corrected(clock, self.periods[name])
                self.sent[name] = clock
                if table.get(name) != clock:
                    table[name] = clock
                    changed = True
            if changed:
                store.save_json(self.path, saved)
            return changed


def clocks(realm, rides=()):
    if not realm:
        return {}
    with _lock:
        saved = store.load_json(FILE, {})
        table = saved.get(realm, {})
        updates = {}
        for ride in rides:
            name = ride["name"]
            if name in table:
                fixed = corrected(table[name], _periods(ride))
                if fixed != table[name]:
                    updates[name] = fixed
        if updates:
            table.update(updates)
            store.save_json(FILE, saved)
        return {k: v for k, v in table.items() if v["cycle"]}


def observe(realm, ride, stop, departed, missed=False):
    global _observations
    count = len(ride.get("crossings", ()))
    if not realm or not 0 <= stop < count or not time.time() - 180 <= departed <= time.time() + 2:
        return None
    periods = _periods(ride)
    nominal = round(sum(periods), 4)
    with _lock:
        saved = store.load_json(FILE, {})
        table = saved.setdefault(realm, {})
        name = ride["name"]
        old = table.get(name)
        if old:
            old = corrected(old, periods)
        if old and old["time"] >= departed:
            return old if old["cycle"] else None
        if missed:
            table[name] = {"time": departed, "stop": stop, "cycle": 0}
        else:
            cycle = nominal
            if old and old["cycle"] and 0 <= old["stop"] < count:
                age = departed - old["time"]
                phase = (sum(periods[:stop]) - sum(periods[:old["stop"]])) / nominal
                laps = round(age / old["cycle"] - phase) + phase
                if laps > 0 and abs(age - laps * old["cycle"]) <= 25:
                    cycle = old["cycle"]
                    if 2 <= laps <= 60 and abs(age / laps - nominal) < 5:
                        cycle = round(age / laps, 2)
            table[name] = {"time": departed, "stop": stop, "cycle": cycle}
        store.save_json(FILE, saved)
        _observations += 1
        return None if missed else table[name]


def adjust(plan, speed, clocks, now, walks):
    elapsed = 0
    lengths = iter(walks)
    for leg in plan["legs"]:
        if leg["kind"] == "walk":
            elapsed += next(lengths) / speed
            continue
        clock = clocks.get(leg.get("line"))
        if clock and "ports" in leg and clock["time"] <= now:
            periods = leg["ports"]
            cycle = corrected(clock, periods)["cycle"]
            if clock["stop"] >= len(periods) or abs(cycle - sum(periods)) > 5:
                elapsed += leg["minutes"] * 60 + sum(periods) / 2
                continue
            delta = sum(periods[:leg["port"]]) - sum(periods[:clock["stop"]])
            departure = clock["time"] + delta * cycle / sum(periods)
            wait = (departure - now - elapsed - 5) % cycle + 5
            leg["wait"] = round(wait)
            leg["minutes"] = leg["sail"] / 60
            change = (wait - sum(periods) / 2 - leg["dwell"]) * speed
            plan["cost"] += change
            plan["yards"] += change
            elapsed += wait
        elif "ports" in leg:
            elapsed += sum(leg["ports"]) / 2
        elapsed += leg.get("minutes", 0) * 60
