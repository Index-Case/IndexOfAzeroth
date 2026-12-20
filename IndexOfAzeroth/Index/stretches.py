# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import math

import hearth
import plansteps
import speedplan


def stretch_key(key, level):
    to, back = speedplan.parse(key)
    if to is None or to <= level or speedplan.share_of(key) is not None:
        return None
    return speedplan.key_of(level + 1, back)


climb = speedplan.climb


def shares(walked, chosen, centres, state, table, cap=None, end=None, near=None, spare=()):
    import director_rules
    level, xp, out, now = state["level"], state["xp"], [], []
    need = table.get(level) or 0
    close = need - xp <= float(director_rules.PLAN["stretch_close"].value) * need
    first = max(level + (2 if need and close else 1), int(director_rules.PLAN["stretch_least"].value))
    visits = walked.visits
    took = {q for v in visits for q in v.ends}
    nowhere = sorted(q for q in chosen if q not in took)
    areas, begun, worked, partway = [], set(), set(), set()

    def cut(to):
        part = {q: "objective" if q in worked else "pickup" for q in begun - set(now) - partway
                if q in took and (q in worked or q not in state["log"])}
        out.append({"to": to, "q": sorted(now), "areas": areas, **({"part": sorted(part.items())} if part else {})})
    for k, v in enumerate(visits):
        if not out and areas and v.top and v.top.to >= first and (end is None or first < end):
            cut(first)
            now, areas = [], []
        now += [q for q in v.ends if q in chosen]
        begun |= {q for q in v.took if q in chosen}
        worked = (worked | set(v.worked)) - set(v.ends)
        partway = (partway | set(v.partway)) - worked - set(v.ends)
        areas.append([v.zone, v.at])
        level = v.level
        if not out and level >= first and (end is None or level < end) and (k + 1 < len(visits) or nowhere):
            cut(level)
            now, areas = [], []
    short = not out and level < first and (end is None or first < end)
    if short:
        cut(first)
        now, areas = [], []
    out.append({"to": end or level, "q": sorted(now + nowhere), "areas": areas})
    spare = sorted(q for q in spare if q in state["log"] and q not in chosen)
    out = roomed(out, chosen, centres, state["log"], state["room"], spare)
    if not (short and len(out) == 1 and not out[0]["q"]):
        out[-1]["to"] = end or out[-1]["to"]
    return [dict(s, spare=spare) if spare else s for s in near_given(out, chosen, near or {})]


def near_given(cut, chosen, near):
    zones = [{chosen[q].zone for q in [*s["q"], *part_of(s)] if q in chosen} for s in cut]
    given = [[] for _ in cut]
    for q, it in sorted(near.items()):
        mine = [i for i, z in enumerate(zones) if it.zone in z]
        if mine:
            given[next((i for i in mine if cut[i]["to"] > it.level), mine[-1])].append(q)
    return [dict(s, near=sorted(g)) for s, g in zip(cut, given)]


def roomed(cut, chosen, centres, log, room, spare=()):
    import director_rules
    least = int(director_rules.PLAN["stretch_room"].value)
    far = lambda a, b: math.hypot(a[1] - b[1], a[2] - b[2]) if a and b and a[0] == b[0] else math.inf
    held, out = {q for q in log if q in chosen}, [dict(s, q=list(s["q"])) for s in cut]
    kept = len(log) - len(held) - len(set(spare) & set(log) - held)
    for i, share in enumerate(out):
        mine, part = set(share["q"]), part_of(share)
        want = min(len(mine - held) + len(set(part) - held), least)
        first = centres.get(chosen[share["q"][0]].zone) if share["q"] else None
        later = sorted((q for s in out[i + 1:] for q in s["q"] if q in held),
                       key=lambda q: (far(first, centres.get(chosen[q].zone)), q))
        while room - kept - len(held) + len(held & mine) < want and later:
            q = later.pop(0)
            for s in out[i + 1:]:
                if q in s["q"]:
                    s["q"].remove(q)
            mine.add(q)
            part.pop(q, None)
        share["q"] = sorted(mine)
        if "part" in share:
            share["part"] = sorted(part.items())
        held = (held - mine) | set(part)
    return [s for k, s in enumerate(out) if s["q"] or s.get("part") or (k == 0 and len(out) > 1)] or out[-1:]


def part_of(share):
    return {int(q): k for q, k in (share or {}).get("part") or ()}


def closing(epic):
    g = next((g for g in (epic or {}).get("grinds") or () if g.get("end")), None)
    if not g or not g.get("to") or not g.get("sec"):
        return None
    camp = {k: g.get(k) for k in ("name", "zone", "mobs", "perHour")} if g.get("name") else None
    return {"to": g["to"], "sec": g["sec"], "camp": camp}


def end_kept(state, shares):
    mine = {q for s in shares or () for q in s["q"]}
    return {k: v for k, v in state.items() if k not in ("shares", "part")} | {"done": sorted(set(state["done"]) & mine)}


def cut_of(epic, done, log, step_done):
    shares, steps = epic.get("shares") or [], epic.get("steps") or []
    if not shares or not any(s.get("sl") for s in steps):
        return None
    sl = next((s["sl"] for s in steps if s.get("sl") and not step_done(s, done, log)), steps[-1].get("sl") or 1)
    mine = [s for s in steps if (s.get("sl") or sl) <= sl]
    named = {q for s in mine for q in s.get("ids") or ()}
    end = state_of((epic.get("stretchEnds") or {}).get(str(sl)))
    gone = {plansteps.dropped(s) for s in mine} - {None}
    extra = sorted(set(log) - named - set(end["log"]) - gone) if end else []
    part = {q: k for q, k in part_of(shares[sl - 1]).items() if q in named}
    held = {"to": shares[sl - 1]["to"], "q": sorted((named | set(extra)) - set(part)),
            "spare": shares[sl - 1].get("spare") or (), "part": sorted(part.items())}
    return {"key": share_key(epic["key"], held), "sl": sl, "steps": mine, "extra": extra, "part": sorted(part),
            "after": [s for s in steps if (s.get("sl") or 0) > sl], "binds": [b for b in map(bind_of, mine) if b]}


def share_key(key, share, level=None):
    end, back = speedplan.parse(key)
    to = max(share["to"], (level or 0) + 1)
    return speedplan.key_of(min(to, end) if end else to, back, share["q"], share.get("near") or (),
                            share.get("spare") or (), share.get("bars"), part_of(share), end)


def end_of(key):
    to, _ = speedplan.parse(key)
    return to


def state_of(kept):
    if not kept:
        return None
    return {**kept, "log": {int(q): bool(v) for q, v in (kept.get("log") or {}).items()},
            "anchor": tuple(kept["anchor"]) if kept.get("anchor") else None}


def end_changes(new, old, quests, later=(), step_done=None):
    if not new or not old:
        return ["no end to go on from" if not old else "no end projected"]
    log, was, done, theirs = dict(new["log"]), dict(old["log"]), set(new["done"]), set(quests)
    gaps = {"not handed in": (set(old["done"]) & theirs) - done, "no longer held": (set(was) & theirs) - set(log) - done,
            "not complete": {q for q, c in was.items() if c and q in theirs and q in log and not log[q]},
            "flight paths unknown": set(old.get("taxi") or ()) - set(new.get("taxi") or ())}
    out = [f"level {new['level']} short of {old['level']}"] if new["level"] < old["level"] else []
    out += [f"{what} {' '.join(str(q) for q in sorted(qs))}" for what, qs in gaps.items() if qs]
    load = lambda end: max(plansteps.log_load([s for s in later if not step_done(s, set(end["done"]), end["log"])],
                                              len(end["log"])))
    if later and load(new) > max(old.get("room") or 0, load(old)):
        out.append(f"your log full on a later stretch with {' '.join(str(q) for q in sorted(set(log) - set(was)))} "
                   f"held besides")
    if (new.get("bind") or "") != (old.get("bind") or ""):
        out.append(f"bound at {new.get('bind') or 'none'} for {old.get('bind') or 'none'}")
    return out


def state_now(hub, anchor):
    import planning
    s, st = hub.state or {}, hub.status or {}
    done, log = planning.quest_state(hub)
    chars = hub.characters
    taxi = (chars.known_taxi() if hasattr(chars, "known_taxi") else None) or {}
    return {"level": s.get("level") or 1, "xp": s.get("xp") or 0, "rested": s.get("rested") or 0, "done": sorted(done),
            "log": dict(log), "room": plansteps.log_room(planning.log_most(hub), len(log)),
            "taxi": sorted(taxi.get("ids") or ()), "bind": (st.get("strs") or {}).get("bind") or "",
            "trained": (st.get("nums") or {}).get("trainedLevel") or s.get("level") or 1,
            "hearth": (st.get("nums") or {}).get("hearth"), "anchor": tuple(anchor[:3]) if anchor else None}


def bind_of(step):
    bind = (step.get("need") or {}).get("bind")
    return (bind[0] if isinstance(bind, list) else bind) or None


def state_after(state, epic, table, cap=None, cooldown=hearth.COOLDOWN):
    level, xp = state["level"], state["xp"]
    steps = (epic or {}).get("steps") or []
    for s in steps:
        if s.get("grind") and s["grind"] > level:
            level, xp = s["grind"] if cap is None else min(s["grind"], cap), 0
        level, xp = climb(level, xp + (s.get("xp") or 0), table, cap)
    camp = None
    for g in (epic or {}).get("grinds") or ():
        if g.get("end") and g.get("to") and g["to"] > level:
            level, xp = g["to"], 0
            camp = (g["inst"], g["at"][0], g["at"][1]) if g.get("at") and g.get("inst") is not None else None
    done, log, taxi = set(state["done"]), dict(state["log"]), set(state["taxi"])
    bind, trained, anchor, worked = state["bind"], state["trained"], state["anchor"], set()
    clock, used = 0.0, None
    for s in steps:
        q, kind, need = s.get("quest"), s.get("kind"), s.get("need") or {}
        if (s.get("hearth") or {}).get("p"):
            used = clock
        clock += s.get("sec") or 0
        if q is not None and kind == "pickup":
            log[q] = False
        elif q is not None and kind == "objective":
            worked.add(q)
        elif q is not None and kind == "turnin":
            done.add(q)
            log.pop(q, None)
        if need.get("drop") is not None:
            log.pop(need["drop"], None)
        if need.get("node") is not None:
            taxi.add(need["node"])
        bind = bind_of(s) or bind
        if s.get("what") == "train" and need.get("level"):
            trained = max(trained, need["level"])
        if s.get("at") and s.get("inst") is not None:
            anchor = (s["inst"], s["at"][0], s["at"][1])
    for q in worked & set(log):
        log[q] = True
    anchor = camp or anchor
    left = state.get("hearth")
    if left is not None:
        left = max(0.0, cooldown - (clock - used)) if used is not None else max(0.0, left - clock)
    killed = any(s.get("kind") == "objective" for s in steps)
    return {"level": level, "xp": xp, "rested": 0 if killed else state.get("rested") or 0, "done": sorted(done),
            "log": log, "room": state["room"], "taxi": sorted(taxi), "bind": bind, "trained": trained, "hearth": left,
            "anchor": anchor}


class _Quiet:

    def __init__(self, shared):
        self._shared = shared

    def __getattr__(self, name):
        if name in ("plan_report", "plan_done"):
            raise AttributeError(name)
        return getattr(self._shared, name)


class _Characters:

    def __init__(self, chars, state):
        self._chars, self._state = chars, state

    def completed_ids(self):
        return list(self._state["done"])

    def known_taxi(self):
        got = dict((self._chars.known_taxi() if hasattr(self._chars, "known_taxi") else None) or {})
        got["ids"] = sorted(set(got.get("ids") or ()) | set(self._state["taxi"]))
        return got

    def __getattr__(self, name):
        return getattr(self._chars, name)


class Ahead:
    later = True

    def __init__(self, hub, state):
        self._hub = hub
        self.state = {**(hub.state or {}), "level": state["level"], "xp": state["xp"], "rested": state["rested"]}
        status = dict(hub.status or {})
        status["strs"] = {**(status.get("strs") or {}), "bind": state["bind"]}
        status["nums"] = {**(status.get("nums") or {}), "trainedLevel": state["trained"], "hearth": state["hearth"],
                          "questsMax": state["room"]}
        self.status = status
        self.extra = {**(hub.extra or {}), "quests": {"log": [{"id": q, "complete": v} for q, v in state["log"].items()],
                                                      "done": {}}}
        self.characters = _Characters(hub.characters, state)
        self.shared = _Quiet(hub.shared) if getattr(hub, "shared", None) is not None else None

    def __getattr__(self, name):
        return getattr(self._hub, name)
