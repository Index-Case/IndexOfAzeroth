# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import collections
import gzip
import hashlib
import itertools
import json
import math
import os
import time

import auctiondays as ad
import jsontext
import mainstores
import native
import store
import workers
from dayrecord import day_of

GAP_FULL = 12 * ad.HOUR
DAY_HOURS = 24
VOLUME_DAYS = 30
VOLUME_TAU = ad.AGE_TAU
PRIOR_SALES = 2
SPREAD_LEAST = 100
LEVEL_EDGE = 1e-4
RATE_EDGES = (1.0, 10.0)
MARK = 15
PRIOR_LEAST = 0.1
LOW_Q, HIGH_Q = 0.05, 0.95
HEAT_LEAST = 3
WEEK_SPAN = 3.5 * ad.DAY
STACK_SCANS = 3
SIBLINGS_LEAST = ad.ASKS_LEAST
SUFFIX_ITEMS_LEAST = 20
SIBLING_EXPLAINS = 1.15
SIBLING_SPREAD = 0.48
SIBLING_MANY = math.exp(ad.BAIT_Z * SIBLING_SPREAD)
MARKET = "market.json"



def gamma_p(a, x):
    if x <= 0:
        return 0.0
    scale = math.exp(-x + a * math.log(x) - math.lgamma(a))
    if x < a + 1:
        ap, d = a, 1.0 / a
        total = d
        for _ in range(1000):
            ap += 1
            d *= x / ap
            total += d
            if abs(d) < abs(total) * 1e-12:
                break
        return min(1.0, total * scale)
    b, c, d = x + 1 - a, 1e300, 1 / (x + 1 - a)
    h = d
    for i in range(1, 1000):
        an = -i * (i - a)
        b += 2
        d = an * d + b
        d = 1 / (d if abs(d) > 1e-300 else 1e-300)
        c = b + an / c
        c = c if abs(c) > 1e-300 else 1e-300
        h *= d * c
        if abs(d * c - 1) < 1e-12:
            break
    return max(0.0, 1 - scale * h)


def gamma_quantile(a, rate, p):
    lo, hi = 0.0, max(1.0, 2 * a / rate)
    while gamma_p(a, rate * hi) < p:
        hi *= 2
    for _ in range(64):
        mid = (lo + hi) / 2
        if gamma_p(a, rate * mid) < p:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2



def seeing(p, edge):
    return bool(p) and edge is not None and 0 < p[ad.S_HOURS] <= edge


def _moments(items, previous):
    moments = {kind: [top, bottom, count] for kind, top, bottom, count in previous}
    spans = []
    for kind, size, pairs in items:
        sold = hours = 0.0
        for h, s, _ in pairs:
            sold += s
            hours += h
        spans.append(hours)
        n = len(pairs)
        if n < 2:
            continue
        for h, s, w in pairs:
            e, m = s / size, sold / hours * h / size
            for cell in (kind, "all"):
                got = moments.setdefault(cell, [0.0, 0.0, 0])
                got[0] += w * ((e - m) ** 2 * n / (n - 1) - e)
                got[1] += w * m * m
                got[2] += 1
    return [(kind, *v) for kind, v in moments.items()], spans


def fit_sales(parts, edge, scored=None, now=None, place=ad.S_SOLD, classes=None):
    aged = lambda t: 1.0 if now is None else math.exp(-max(0.0, now - t) / VOLUME_TAU)

    def observations():
        for key, rows in parts.items():
            obs = [(p[ad.S_HOURS], max(0.0, p[place]), aged(row[0])) for row in rows
                   if len(p := row[1]) > place and seeing(p, edge)]
            if obs:
                yield ad.kind_of(key, classes), units_of([row[1] for row in rows]), obs

    summaries, hours, count = [], [], 0
    for batch in itertools.batched(observations(), 512):
        count += sum(len(obs) for _, _, obs in batch)
        compiled = native.call("sale_moments", batch, summaries)
        if compiled is None or native.MODE == "check":
            ref = _moments(batch, summaries)
            if compiled is not None and compiled != ref:
                raise AssertionError("Sales moments differ")
            compiled = ref
        summaries, spans = compiled
        hours.extend(spans)
    moments = {kind: (top, bottom, n) for kind, top, bottom, n in summaries}
    shape = lambda c: round(c[1] / c[0], 4) if c[0] > 0 and c[1] > 0 and c[2] >= SPREAD_LEAST else None
    pits = collections.defaultdict(list)
    for t, rate, kind, pit in scored or ():
        pits[f"{int(rate)}.{kind}"].append((t, pit))
    cells = {c: levels_of([p for _, p in v], ad.aged([t for t, _ in v], now), len({t for t, _ in v}))
             for c, v in sorted(pits.items())}
    return {"edge": None if edge is None else round(edge, 4),
            "hours": round(sum(hours) / count, 3) if count else None,
            "k": {c: shape(v) for c, v in moments.items() if c != "all" and shape(v)},
            "kAll": shape(moments["all"]) if "all" in moments else None, "levels": {c: v for c, v in cells.items() if v},
            "pairs": count, "items": len(hours)}


def rate_class(day):
    return sum(day >= e for e in RATE_EDGES)


def levels_of(pits, weights=None, decisions=None):
    if len(pits) < ad.CAL_LEAST or (decisions is not None and decisions < ad.DECISIONS_LEAST):
        return None
    edge = lambda v: round(min(max(v, LEVEL_EDGE), 1 - LEVEL_EDGE), 5)
    return [edge(ad.lower_of(pits, LOW_Q, weights)), edge(ad.quantile_of(pits, HIGH_Q, weights))]


def spread_shape(fit, kind=None):
    return ((fit or {}).get("k") or {}).get(kind) or (fit or {}).get("kAll")


def units_of(sales):
    gone = sum(p[ad.S_GONE] for p in sales if p)
    units = sum(p[ad.S_UNITS] for p in sales if p)
    return max(1.0, units / gone) if gone else 1.0



def evidence(parts, now, fit, place=ad.S_SOLD):
    parts = [x for x in parts if len(x[1]) > place]
    u = units_of([p for _, p, _ in parts])
    edge = (fit or {}).get("edge")
    out = {"events": 0.0, "hours": 0.0, "units": u, "pairs": 0, "reset": 0.0, "at": collections.defaultdict(float),
           "on": collections.defaultdict(lambda: collections.defaultdict(float))}
    places = ad.S_PRICES if place == ad.S_SOLD else ad.S_LISTED if place == ad.S_UNDER else None
    for t, p, reset in parts:
        if not seeing(p, edge):
            continue
        w = math.exp(-max(0.0, now - t) / VOLUME_TAU)
        apart = p[ad.S_FRONT] if reset and place == ad.S_SOLD else 0.0
        out["events"] += w * max(0.0, p[place] - apart) / u
        out["hours"] += w * p[ad.S_HOURS]
        out["reset"] += apart
        out["pairs"] += 1
        if places is not None and len(p) > places:
            for r, units in p[places] or ():
                out["at"][r] += w * units / u
                if place == ad.S_SOLD:
                    out["on"][r][t] += units / u
    return out


SPREAD_EVENTS = 0.5


def above_of(at, on=None):
    from upgradefinds import price_level
    run, out, times, levels = 0.0, [], collections.defaultdict(float), collections.defaultdict(float)
    for r in sorted(at, reverse=True):
        run += at[r]
        for t, events in ((on or {}).get(r) or {}).items():
            times[t] += events
            levels[price_level(r)] += events
        held = [t for t, v in times.items() if v >= SPREAD_EVENTS]
        days = 1 + int((max(held) - min(held)) // ad.DAY) if held else 0
        out.append([r, round(run, 4), days, sum(1 for v in levels.values() if v >= SPREAD_EVENTS)])
    return out[::-1], round(sum(at.values()), 4)


def below_of(at):
    run, out = 0.0, []
    for r in sorted(at):
        if r > 1:
            run += at[r]
            out.append([r, round(run, 4)])
    return out


def posterior(ev, prior, fit):
    rate = max(prior, PRIOR_LEAST) / DAY_HOURS / ev["units"]
    b0 = min((fit or {}).get("hours") or 1.0, PRIOR_SALES / rate)
    return rate * b0 + ev["events"], b0 + ev["hours"]


def nb_quantiles(mean, var, shares):
    if mean <= 0:
        return [0 for _ in shares]
    if var <= mean * (1 + 1e-9):
        logp, step = -mean, lambda n: math.log(mean) - math.log(n + 1)
    else:
        r = mean * mean / (var - mean)
        keep = r / (r + mean)
        logp, step = r * math.log(keep), lambda n: math.log(n + r) - math.log(n + 1) + math.log(1 - keep)
    got, total, n, want = {}, 0.0, 0, sorted(shares)
    while want and n <= 10 ** 7:
        total += math.exp(logp)
        while want and total >= want[0] - 1e-12:
            got[want.pop(0)] = n
        logp += step(n)
        n += 1
    return [got.get(s, n) for s in shares]


def pair_moments(fig, hours, fit):
    a, b, k = fig["a"], fig["b"], spread_shape(fit, fig.get("kind"))
    mean = hours * a / b
    return mean, mean + hours * hours * (a / (b * b) + (a * (a + 1) / (b * b * k) if k else 0.0))


def range_levels(fit, day, kind=None):
    got = ((fit or {}).get("levels") or {}).get(f"{rate_class(day)}.{kind}")
    return (got, True) if got else ([LOW_Q, HIGH_Q], False)


def pair_range(fig, hours, fit, shares=None):
    mean, var = pair_moments(fig, hours, fit)
    return [n * fig["units"] for n in nb_quantiles(mean, var, shares or range_levels(fit, fig["day"], fig.get("kind"))[0])]


def pit_of(fig, hours, fit, sold):
    mean, var = pair_moments(fig, hours, fit)
    below, upto = nb_cdf(mean, var, round(sold / fig["units"]))
    return (below + upto) / 2


def nb_cdf(mean, var, x):
    if mean <= 0:
        return (0.0, 1.0) if x <= 0 else (1.0, 1.0)
    if var <= mean * (1 + 1e-9):
        logp, step = -mean, lambda n: math.log(mean) - math.log(n + 1)
    else:
        r = mean * mean / (var - mean)
        keep = r / (r + mean)
        logp, step = r * math.log(keep), lambda n: math.log(n + r) - math.log(n + 1) + math.log(1 - keep)
    total = 0.0
    for n in range(max(0, x)):
        total += math.exp(logp)
        logp += step(n)
    return min(1.0, total), min(1.0, total + math.exp(logp))


def sales_figure(ev, prior, house_pairs, fit=None, kind=None, place=ad.S_SOLD):
    if not ev["pairs"] and not house_pairs:
        return None
    got = _daily(ev, prior, fit, kind)
    return _figure(ev, got, fit, place, pair_range(got, DAY_HOURS, fit))


def _daily(ev, prior, fit, kind):
    a, b = posterior(ev, prior, fit)
    return {"day": round(DAY_HOURS * ev["units"] * a / b, 3), "a": round(a, 5), "b": round(b, 5),
            "units": round(ev["units"], 3), "kind": kind}


def _figure(ev, got, fit, place, bounds):
    from counting import steps_of
    low, high = bounds
    has = bool(ev["pairs"])
    measured = has and range_levels(fit, got["day"], got["kind"])[1]
    steps = steps_of(max(got["day"], 1e-9), low, high, ev["pairs"], measured) if has else 0
    if place == ad.S_UNDER:
        where = {"below": below_of(ev.get("at") or {})}
    else:
        above, priced = above_of(ev.get("at") or {}, ev.get("on"))
        where = {"above": above, "priced": priced}
    return {**got, "low": round(low, 3), "high": round(high, 3), "steps": steps, "measured": bool(measured),
            "from": "own" if has else "prior", "pairs": ev["pairs"], "reset": round(ev["reset"], 2), **where}


def _daily_figures(evs, priors, pairs, fit, classes, place):
    for batch in itertools.batched(evs.items(), 512):
        if not pairs:
            yield from (None for _ in batch)
            continue
        daily = [_daily(ev, priors.get(subclass_of(classes, key), PRIOR_LEAST), fit, ad.kind_of(key, classes))
                 for key, ev in batch]
        counts = None
        if native.available("sale_ranges"):
            forecasts = [(*pair_moments(fig, DAY_HOURS, fit), *range_levels(fit, fig["day"], fig["kind"])[0])
                         for fig in daily]
            counts = native.call("sale_ranges", forecasts)
        for (_, ev), fig, interval in zip(batch, daily, counts or [None] * len(batch), strict=True):
            bounds = [n * fig["units"] for n in interval] if interval is not None else None
            if bounds is None or native.MODE == "check":
                ref = pair_range(fig, DAY_HOURS, fit)
                if bounds is not None and bounds != ref:
                    raise AssertionError("Sales ranges differ")
                bounds = ref
            yield _figure(ev, fig, fit, place, bounds)


def priors_of(evs, classes):
    by_sub = collections.defaultdict(list)
    for k, ev in evs.items():
        if ev["hours"]:
            by_sub[subclass_of(classes, k)].append(DAY_HOURS * ev["units"] * ev["events"] / ev["hours"])
    return {sub: round(max(PRIOR_LEAST, ad.median(v)), 4) for sub, v in by_sub.items()}



def spec_weights(level, weights=None):
    import upgrades
    if weights is None:
        import gamedata
        weights = gamedata.stat_weights() or {}
    return [w for c in (weights.get("classes") or {}).values() for s in c.get("specs") or ()
            for w in [upgrades.spec_set(s, level).get("w")] if w]


def doubted(items, stats=None, weights=None):
    import upgrades
    if stats is None:
        import gamedata
        stats = gamedata.ITEM_TIPS.stats
    by_base = collections.defaultdict(list)
    for r in items:
        base, _, tail = r["item"].partition(":")
        if tail and tail != ad.POOLED and r.get("price"):
            by_base[base].append(r)
    over = {}
    for base, rows in by_base.items():
        if len(rows) > SIBLINGS_LEAST:
            for r in rows:
                others = [x for x in rows if x is not r]
                middle = ad.median([x["price"]["price"] for x in others])
                if middle:
                    over[r["item"]] = (r["price"]["price"] / middle, middle, others, base)
    by_suffix = collections.defaultdict(list)
    for key, got in over.items():
        by_suffix[key.partition(":")[2]].append(got[0])
    usual = {s: max(1.0, ad.median(v)) if len(v) >= SUFFIX_ITEMS_LEAST else 1.0 for s, v in by_suffix.items()}
    sets, kept, out = {}, {}, {}

    def added(key, base):
        if key not in kept:
            st, under = stats(key), stats(int(base))
            has = (under or {}).get("st") or {}
            kept[key] = None if not st or not under else \
                {k: v - (has.get(k) or 0) for k, v in (st.get("st") or {}).items() if v != (has.get(k) or 0)}
        return kept[key]

    def explains(mine, theirs, w):
        worth = upgrades.gear_score(mine, w)
        return worth > 0 and worth >= SIBLING_EXPLAINS * max(upgrades.gear_score(t, w) for t in theirs)
    for key, (ratio, middle, others, base) in over.items():
        paid = usual[key.partition(":")[2]]
        if ratio < SIBLING_MANY * paid:
            continue
        mine, theirs = added(key, base), [added(x["item"], base) for x in others]
        if mine is None or any(t is None for t in theirs):
            continue
        level = (stats(key) or {}).get("rl") or 0
        at = level >= upgrades.SET_60
        if at not in sets:
            sets[at] = spec_weights(level, weights)
        if not any(explains(mine, theirs, w) for w in sets[at]):
            out[key] = {"asked": round(ratio * middle, 2), "siblings": round(middle, 2), "n": len(others),
                        "usual": round(paid, 2)}
    return out


def subclass_of(classes, key):
    got = classes[0].get(key.split(":")[0])
    return f"{got[0]}.{got[1]}" if got else ""


def house_rules(heads, longest):
    lines = [s for h in heads for s in h["scans"]]
    over = [s["over"] for s in lines if "over" in s]
    bids = [s["bids"] for s in lines if "bids" in s]
    return {"style": "commodity" if any(over) else "stack" if len(over) >= STACK_SCANS else None,
            "bids": True if any(bids) else False if len(bids) >= STACK_SCANS else None,
            "longest": longest}


GUIDE_CUT = {"faction": 0.05, "neutral": 0.15}
GUIDE_DEPOSIT = {"faction": 0.60, "neutral": 3.00}
GUIDE_LEAST = 1
GUIDE_HOURS = 24
GAME_LONGEST = 3


def fees_of(side, read=None):
    kind = "neutral" if side == "Neutral" else "faction"
    read = read or {}
    cut = (read.get("cut") or {}).get("share")
    rate = ((read.get("deposit") or {}).get(GAME_LONGEST) or {}).get("rate")
    least = read.get("least") if rate is not None else None
    length = (read.get("durations") or {}).get(GAME_LONGEST) if rate is not None else None
    came = {"cut": "guide" if cut is None else "game", "deposit": "guide" if rate is None else "game"}
    return {"cut": GUIDE_CUT[kind] if cut is None else cut,
            "deposit": {"share": GUIDE_DEPOSIT[kind] if rate is None else rate,
                        "least": GUIDE_LEAST if least is None else least},
            "hours": length / ad.HOUR if length else GUIDE_HOURS,
            "kind": kind, "from": came, "read": came["cut"] == came["deposit"] == "game"}


def _market_evidence(parts, edge, now, classes, place, scored=None):
    fit = fit_sales(parts, edge, scored, now, place, classes)
    evs = {k: evidence(v, now, fit, place) for k, v in parts.items()}
    priors = priors_of(evs, classes)
    pairs = max((ev["pairs"] for ev in evs.values()), default=0)
    return fit, evs, priors, pairs


def undercuts_of(parts, edge, now, classes):
    fit, evs, priors, pairs = _market_evidence(parts, edge, now, classes, ad.S_UNDER)

    def figure(key):
        ev = evs.get(key) or evidence([], now, fit, ad.S_UNDER)
        return sales_figure(ev, priors.get(subclass_of(classes, key), PRIOR_LEAST), pairs, fit, ad.kind_of(key, classes),
                            ad.S_UNDER)
    return fit, figure



KAPPA_GRID = [0.0] + [math.log(2) / 10 ** (e / 10) for e in range(0, 31)]


def state_samples(levels):
    from counting import Level, state_at
    times = [t for t, _, _ in levels]
    states = []
    level = Level()
    for t, price, reset in levels:
        level.add(t, price, reset)
        got = state_at(*level.at(t), price)
        if got["state"]:
            states.append((t, got["state"], math.log1p(got["change"])))
    moves = []
    at = {t: j for j, t in enumerate(times)}
    for t, state, dev in states:
        j = at[t]
        if j + 1 < len(levels):
            later, price = levels[j + 1][0], levels[j + 1][1]
            moves.append((later, state, dev, (later - t) / ad.HOUR, math.log(price / levels[j][1])))
    return moves


def state_moves(moves, least):
    import numpy as np
    out = {}
    names = [name for _, name in ad.STATES]
    grid = np.array(KAPPA_GRID)[:, None]
    for name in names:
        ms = np.array([(dev, hours, move) for _, st, dev, hours, move in moves if st == name]).reshape(-1, 3)
        kappa = 0.0
        if len(ms) >= least:
            gone = ms[:, 0] * (1 - np.exp(-grid * ms[:, 1]))
            kappa = float(KAPPA_GRID[int(np.argmin(np.abs(ms[:, 2] + gone).sum(axis=1)))])
        out[name] = {"kappa": round(kappa, 6), "n": len(ms)}
    return out


def clock_of(files):
    if not files:
        return None
    head = ad.read_head(files[max(files)])
    return head["scans"][-1]["t"] if head and head.get("scans") else None


def inputs_of(house, files):
    import backtest
    clock = clock_of(files)
    if clock is None:
        return None
    first = day_of(clock - VOLUME_DAYS * ad.DAY)
    days = sorted(d for d in files if d >= first)
    days = sorted(d for d in files if d < first)[-1:] + days
    folder, pool = house.folder, house.pool
    parts = [MARK, ad.MODEL_MARK, [(d, store.digest(files[d])) for d in days],
             store.digest(mainstores.standing(os.path.join(folder, ad.MODEL))),
             store.digest(mainstores.standing(os.path.join(folder, backtest.BACKTEST))),
             sorted(ad.item_breaks(ad.known_builds()).items()), sorted(pool[0]), pool[1]]
    return hashlib.blake2b(repr(parts).encode("utf-8"), digest_size=16).hexdigest()



DAY_ROWS = "marketdays"
DAY_ROWS_MARK = 3
DAY_ROWS_PARTS = ("mark", "day", "pool")
K_T, K_PRICE, K_NOISE = ad.R_SCAN, ad.R_PRICE, ad.R_NOISE
K_GONE, K_UNITS, K_LOW, K_SALES = range(3, 7)


def _print(value):
    return hashlib.blake2b(repr(value).encode("utf-8"), digest_size=16).hexdigest()


def _bytes_print(path):
    try:
        with open(path, "rb") as f:
            return hashlib.blake2b(f.read(), digest_size=16).hexdigest()
    except OSError:
        return None


class DayRows:

    def __init__(self, house):
        self.house, self.folder = house, os.path.join(house.folder, DAY_ROWS)
        pool = house.pool or ({}, None)
        self.fixed = {"mark": DAY_ROWS_MARK, "pool": _print([sorted(pool[0].items()), pool[1]])}
        self.redone = collections.Counter()
        self.read = 0

    def path(self, day):
        return os.path.join(self.folder, f"{day}.json.gz")

    def day(self, day, path):
        rests = {**self.fixed, "day": _bytes_print(path)}
        kept = self._load(day)
        if kept and all(kept.get("rests", {}).get(p) == rests[p] for p in DAY_ROWS_PARTS):
            self.read += 1
            return kept["head"], kept["items"]
        if kept:
            self.redone[next(p for p in DAY_ROWS_PARTS if kept.get("rests", {}).get(p) != rests[p])] += 1
        else:
            self.redone["unreadable" if os.path.exists(self.path(day)) else "none kept"] += 1
        head, items = self._work(path)
        if head and self.house.keep:
            os.makedirs(self.folder, exist_ok=True)
            store.write_bytes(self.path(day), gzip.compress(jsontext.dumps(
                {"rests": rests, "head": head, "items": items}).encode("utf-8"), 6))
        return head, items

    def _load(self, day):
        try:
            with gzip.open(self.path(day), "rt", encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError, EOFError):
            return None

    def _work(self, path):
        head, lines = ad.read_day(path, self.house.pool)
        if not head:
            return None, []
        times = [s["t"] for s in head["scans"]]
        items = []
        for k, v in lines.items():
            rows = v.get("o") or []
            if rows:
                items.append([k, [[times[r[ad.R_SCAN]], r[ad.R_PRICE], r[ad.R_NOISE], ad.front_gone(r), r[ad.R_UNITS],
                                   r[ad.R_LOW], ad.sales_of(r) or None] for r in rows], rows[-1]])
        return head, items

    def done(self, use):
        keep = {f"{d}.json.gz" for d in use}
        try:
            for name in os.listdir(self.folder):
                if name.endswith(".json.gz") and name not in keep:
                    os.remove(os.path.join(self.folder, name))
        except OSError:
            pass
        if self.redone:
            from serverlog import log_note
            why = ", ".join(f"{n} by {p}" for p, n in self.redone.most_common())
            log_note(f"the auction house {self.house.key}: the Market's rows of {sum(self.redone.values())} days worked "
                     f"out from the day files ({why}), {self.read} read as kept")


@workers.uncollected()
def market(house, model, files, breaks, provisional=False):
    from counting import state_answer, state_run, steps_of
    import gamedata
    now = clock_of(files) or time.time()
    since = now - VOLUME_DAYS * ad.DAY
    first = day_of(since)
    use = sorted(d for d in files if d >= first)
    earlier = sorted(d for d in files if d < first)
    states = {}
    if earlier:
        _, lines = ad.read_day(files[earlier[-1]], house.pool)
        states = {k: tuple(v["k"]) for k, v in lines.items() if v.get("k")}
    acc = collections.defaultdict(lambda: {"levels": [], "units": 0, "priced": 0, "last": None, "listed": None, "parts": [],
                                           "noise": None})
    heads, scans, longest, bands = [], [], None, ad.BAND_LEAST
    kept = DayRows(house)
    for day in use:
        head, items = kept.day(day, files[day])
        if not head:
            continue
        heads.append(head)
        scans.extend((s["t"], s["id"]) for s in head["scans"] if s["t"] >= since)
        longest = head.get("longest") or longest
        bands = next((s["bands"] for s in reversed(head["scans"]) if s.get("bands")), bands)
        for k, rows, last_r in items:
            q, floor = ad.noise_of(model, k)
            got, end = ad.run_filter(ad.points([(r[K_T], r) for r in rows], floor), q, breaks.get(k.split(":")[0], ()),
                                     states.get(k))
            if end:
                states[k] = tuple(end)
            a = acc[k]
            for r, s in zip(rows, got):
                t = r[K_T]
                if t < since:
                    continue
                reset = r[K_GONE] and ad.jumped(s["z"])
                if s["level"] is not None:
                    a["levels"].append((t, math.exp(s["level"]), reset))
                a["priced"] += r[K_PRICE] is not None
                a["units"] += r[K_UNITS]
                if r[K_LOW] is not None:
                    a["listed"] = (t, r[K_LOW])
                if r[K_PRICE]:
                    a["noise"] = max(r[K_NOISE] or 0.0, floor)
                if r[K_SALES]:
                    a["parts"].append((t, r[K_SALES], reset))
            if rows and rows[-1][K_T] >= since:
                a["last"] = (rows[-1][K_T], last_r)
        del items
    kept.done(use)
    scans.sort()
    newest = scans[-1][0] if scans else None
    classes = gamedata.item_classes()
    import backtest
    tested = backtest.load(house.folder) or {}
    scored = backtest.scored(house.folder).get("sales") if tested.get("marks") == backtest.marks() else None
    edge = ad.seeing_edge(bands)
    parts = {k: a["parts"] for k, a in acc.items()}
    fit, evs, priors, pairs = _market_evidence(parts, edge, now, classes, ad.S_SOLD, scored)
    under, listings, listing_priors, listing_pairs = _market_evidence(parts, edge, now, classes, ad.S_UNDER)
    moves = []
    for a in acc.values():
        moves += state_samples(a["levels"])
    moved = state_moves(moves, backtest.N_LEAST)
    del moves
    sales = _daily_figures(evs, priors, pairs, fit, classes, ad.S_SOLD)
    undercuts = _daily_figures(listings, listing_priors, listing_pairs, under, classes, ad.S_UNDER)
    items = []
    for (k, a), sold, listed in zip(acc.items(), sales, undercuts, strict=True):
        ident = k.split(":")[0]
        sub = subclass_of(classes, k)
        row = {"item": k, "sub": sub, "scans": a["priced"], "listed": 0, "auctions": 0, "cheapest": None, "wall": 0,
               "average": round(a["units"] / len(scans), 2) if scans else 0, "price": None, "state": None,
               "seen": a["last"][0] if a["last"] else None, "lastListed": list(a["listed"]) if a["listed"] else None,
               "bait": False, "reset": False, "vendor": False}
        if a["last"] and a["last"][0] == newest:
            r = a["last"][1]
            row.update(listed=r[ad.R_UNITS], auctions=r[ad.R_AUCTIONS], cheapest=r[ad.R_LOW], wall=r[ad.R_WALL] if len(r) > ad.R_WALL else 0,
                       bait=bool(r[ad.R_BAIT]), reset=bool(a["parts"] and a["parts"][-1][0] == newest and a["parts"][-1][2]))
        if a["priced"] and k in states:
            q, floor = ad.noise_of(model, k)
            mu, p = ad.at_time(states[k], newest or now, q, breaks.get(ident, ()))
            price, lo, hi, measured = ad.price_range(model, mu, p, a["noise"] or floor,
                                                     max(0.0, (newest or now) - states[k][0]) / ad.HOUR, ad.kind_of(k, classes))
            row["price"] = {"price": round(price, 2), "low": round(lo, 2), "high": round(hi, 2),
                            "steps": steps_of(price, lo, hi, a["priced"], measured), "measured": measured}
            seen = [{"t": t, "level": lv, "reset": rs} for t, lv, rs in a["levels"]]
            row["state"] = state_answer(seen, price, newest or now, lo, hi)
            if row["state"]["state"]:
                row["state"].update(state_run(seen, row["state"], newest or now))
        row["sales"] = sold
        row["under"] = listed
        vendor = gamedata.item_sell_price(int(ident)) if ident.isdigit() else None
        row["vendor"] = bool(vendor and row["cheapest"] is not None and row["cheapest"] < vendor)
        row["vendorPays"] = vendor
        items.append(row)
    doubts = doubted(items)
    for row in items:
        if row["item"] in doubts:
            row.update(price=None, state=None, doubt=doubts[row["item"]])
    out = {"made": now, "rests": inputs_of(house, files), "mark": MARK, "newest": newest, "newestId": scans[-1][1] if scans else None, "scans": len(scans),
           "pairs": pairs, "edge": round(edge, 4), "days": VOLUME_DAYS,
           "rules": house_rules(heads, longest), "priors": priors, "sales": fit, "under": under, "moved": moved,
           "items": items, **({"provisional": True} if provisional else {})}
    if house.keep:
        os.makedirs(house.folder, exist_ok=True)
        store.save_json(os.path.join(house.folder, MARKET), out, indent=None)
    return out


def load(folder):
    return store.kept_json(mainstores.standing(os.path.join(folder, MARKET)), None)


def due(house, files=None):
    whole = ad.read_metas(house)
    if not whole:
        return False
    got = load(house.folder)
    if not got or got.get("provisional") or got.get("newestId") != whole[-1]["id"] or got.get("mark") != MARK or \
            ad.load_model(house.folder).get("mark") != ad.MODEL_MARK:
        return True
    return got.get("rests") != inputs_of(house, ad.day_files(house.folder) if files is None else files)



def hour_of_week(t):
    lt = time.localtime(t)
    return lt.tm_wday * 24 + lt.tm_hour


def spread(a, b):
    out, t = collections.Counter(), a
    while t < b:
        nxt = min(b, (math.floor(t / ad.HOUR) + 1) * ad.HOUR)
        out[hour_of_week(t)] += nxt - t
        t = nxt
    return out


def heat(scans, pairs, edge):
    sold = [[0.0, 0.0, 0] for _ in range(168)]
    for t, p in pairs:
        if not seeing(p, edge):
            continue
        cover = spread(t - p[ad.S_HOURS] * ad.HOUR, t)
        total = sum(cover.values())
        for h, secs in cover.items():
            share = secs / total
            sold[h][0] += p[ad.S_SOLD] * share
            sold[h][1] += secs / ad.HOUR
            sold[h][2] += 1
    priced = [(s["t"], s["price"]) for s in scans if s["price"]]
    price = [[0.0, 0] for _ in range(168)]
    for t, v in priced:
        week = [x for u, x in priced if abs(u - t) <= WEEK_SPAN]
        mid = ad.median(week)
        if mid:
            c = price[hour_of_week(t)]
            c[0] += v / mid
            c[1] += 1
    cells = lambda rows: [[rows[d * 24 + h] for h in range(24)] for d in range(7)]
    return {"sold": cells([[round(c[0] / c[1], 3) if c[2] >= HEAT_LEAST and c[1] else None, c[2]] for c in sold]),
            "price": cells([[round(c[0] / c[1], 4) if c[1] >= HEAT_LEAST else None, c[1]] for c in price])}


def by_day(parts, prior, fit, kind=None):
    days = collections.defaultdict(list)
    for part in parts:
        if seeing(part[1], (fit or {}).get("edge")):
            days[day_of(part[0])].append(part)
    out = []
    for day in sorted(days):
        noon = time.mktime(time.strptime(day, "%Y-%m-%d")) + 12 * ad.HOUR
        got = sales_figure(evidence(days[day], noon, fit), prior, 1, fit, kind)
        out.append({"day": day, "t": noon, "sold": got["day"], "low": got["low"], "high": got["high"],
                    "pairs": len(days[day])})
    return out


def item_sales(rows, states, prior, house_pairs, now, scans, fit=None, kind=None):
    parts = []
    for r, s in zip(rows, states):
        p = ad.sales_of(r["reading"])
        if p:
            parts.append((r["t"], p, ad.is_reset(r["reading"], s["z"])))
    ev = evidence(parts, now, fit)
    pairs = [(t, p) for t, p, _ in parts]
    table = [{"t": t, "hours": p[ad.S_HOURS], "gone": p[ad.S_GONE], "units": p[ad.S_UNITS], "sold": p[ad.S_SOLD],
              "expired": p[ad.S_EXPIRED], "cancelled": p[ad.S_CANCELLED], "reset": reset,
              "share": round(p[ad.S_SOLD] / p[ad.S_UNITS], 3) if p[ad.S_UNITS] else None} for t, p, reset in parts]
    return {"figure": sales_figure(ev, prior, house_pairs, fit, kind), "pairs": table, "days": by_day(parts, prior, fit, kind),
            "heat": heat(scans, pairs, (fit or {}).get("edge")), "newest": parts[-1][0] if parts else None, "prior": prior}
