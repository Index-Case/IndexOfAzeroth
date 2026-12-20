# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
from collections import Counter, defaultdict
from functools import lru_cache
import json
from pathlib import Path


def features(q):
    targets = q.get("targets") or []
    zone = q.get("map")
    yield "kind:" + (targets[0]["kind"] if targets else "delivery")
    if (q.get("rewards") or {}).get("choice"):
        yield "reward"
    if q.get("preAny") or q.get("preAll"):
        yield "chain"
    if q.get("classes"):
        yield "class"
    if any(t.get("kind") == "loot" for t in targets):
        yield "prepare"
    if any((t.get("count") or 0) >= 8 for t in targets):
        yield "grind"
    if any(p.get("map") and p["map"] != zone for p in (q.get("end") or ())):
        yield "travel"


@lru_cache(maxsize=1)
def model():
    file = Path(__file__).with_name("dev") / "guideweights" / "speedweights.json"
    if not file.exists():
        return {}
    return json.loads(file.read_bytes())


def applicable(plan, level, tables):
    mode = "group" if plan.members else "solo"
    kinds = ("all", f"c{plan.class_id}", f"r{plan.race}", f"c{plan.class_id}:r{plan.race}")
    prefix = f"{mode}:{plan.side}:"
    traits = Counter()
    zones = Counter()
    for k in kinds:
        traits.update(tables.get(prefix + f"{(level - 1) // 5}:{k}", {}))
        zones.update(tables.get("zones", {}).get(prefix + f"{level}:{k}", {}))
    return traits, zones


def category(row):
    return next(features(row)).split(":")[1]


def order_hint(plan, row, traits, by_type):
    kind = category(row)
    early = traits["early:" + kind] if row["id"] not in plan.log else 0
    follow = max((traits[f"order:{kind}:{other}"] for other in by_type if other != kind), default=0)
    return early + follow


def priorities(plan, items, tables=None, areas=None):
    tables = model() if tables is None else tables
    if not tables or not plan.side:
        return {}
    sums, context, levels = {}, {}, {}
    types = defaultdict(set)
    for q, it in items.items():
        types[it.zone].add(category(plan.book.quests[q]))
    batches = defaultdict(set)
    work = defaultdict(float)
    ready = {}
    for q, it in items.items():
        level = max(plan.level, it.level)
        if level not in levels:
            levels[level] = applicable(plan, level, tables)
        weights, zones = levels[level]
        if not weights and not zones:
            continue
        row = plan.book.quests[q]
        context[q] = weights
        keys = list(features(row))
        delta = (row.get("level") or level) - level
        keys.append("level:" + ("below" if delta < -2 else "above" if delta > 2 else "near"))
        if it.parent in items:
            keys.append("sequence")
        if "prepare" in keys:
            keys.append("stock")
        if "grind" in keys and "prepare" in keys:
            keys.append("supplies")
        if len(set(it.areas)) > 1:
            keys.append("connection")
        if q in plan.log:
            keys.append("started")
        if "reward" in keys and getattr(plan.speed, "upgrade", None) and plan.speed.upgrade(row, level):
            keys.append("gear")
        zone = it.zone
        for z in it.areas:
            batches[z].add(q)
        if level <= plan.level + 2:
            work[zone] += max(0, it.xp / max(.001, plan.speed.floor(level)) - it.sec)
        active = [weights[k] - weights["avoid:" + k] for k in keys
                  if weights[k] or weights["avoid:" + k]]
        base = sum(active) / len(active) if active else 0
        work_maps = [z for z, has_work in zip(it.areas, it.work) if has_work] or [it.zone]
        evidence = max((zones[str(z)] for z in work_maps), default=0)
        sums[q] = base + min(8, evidence) + order_hint(plan, row, weights, types[zone]) / 4
    scores = {}
    for q, score in sums.items():
        it, weights = items[q], context[q]
        zone = it.zone
        peers = batches[zone]
        if len(peers) > 1:
            score += weights["batch"] * min(1, (len(peers) - 1) / 4) / 3
        if areas and zone in areas.centres and it.level <= plan.level + 2:
            if zone not in ready:
                cost = areas.leg_at(None, zone, plan.level)
                payoff = work[zone] / max(1, work[zone] + cost)
                ready[zone] = payoff
            local = zone == areas.home
            signal = weights["stay" if local else "switch"]
            if not local and getattr(plan.speed, "flights", False):
                signal += weights["flight"] / 2
            score += signal * (ready[zone] - .5)
            if zone in it.areas[1:]:
                score += weights["return"] / 4
                if plan.homes:
                    score += (weights["hearth"] + weights["bind"]) / 8
        scores[q] = score
    for q in sorted(scores):
        parent = items[q].parent
        if parent in sums and parent != q:
            scores[parent] = max(scores[parent], sums[parent] + max(0, sums[q]) * context[q]["sequence"] / 32)
    return {q: max(-1, min(1, s / 32)) for q, s in scores.items() if s}


def region(areas, weights, level, floor):
    value = defaultdict(float)
    support = defaultdict(float)
    for q, it in areas.items.items():
        if q in weights and it.level <= level and it.zone in areas.centres:
            slack = it.xp / max(.001, floor) - it.sec
            value[it.zone] += max(0, slack)
            support[it.zone] += max(0, slack) * weights[q]
    if len(value) < 2:
        return set()
    costs = {z: areas.leg_at(None, z, level) for z in value}
    anchor = max(value, key=lambda z: (value[z] - costs[z], support[z], -costs[z], str(z)))
    group = {anchor}
    if areas.home is not None:
        group.add(areas.home)
    for z in value:
        if z in group:
            continue
        extra = costs[z] + areas.leg_at(z, anchor, level) - costs[anchor]
        if value[z] > max(0, extra):
            group.add(z)
    return group


def worth_trying(best, candidate, poor):
    if not round(poor) or not best:
        return True
    key = best[4]
    return (key[2] is None or candidate.next_level is None or candidate.next_level <= key[2]
            or candidate.clock < key[3] or (key[6] > 0 and candidate.dull < best[2][3].dull))


def prefer(rounds, weights):
    best = rounds.settle()
    if not weights or not best[1][0] or best[4][2] is None:
        return best
    key = best[4]

    def support(entry):
        visits = entry[1][0]
        ids = {q for _, _, took, _ in visits for q in took}
        return sum(weights.get(q, 0) for q in ids) / max(1, len(ids))

    def close(k):
        return (k[2] is not None and k[:2] == key[:2] and k[5:] == key[5:] and k[6] == 0 and
                abs(k[2] - key[2]) <= min(30, key[2] * .01) and
                abs(k[3] - key[3]) <= min(30, key[3] * .01))
    return max([best] + [e for k, e in rounds.keys if close(k)], key=support)
