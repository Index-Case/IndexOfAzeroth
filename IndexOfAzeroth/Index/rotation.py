# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
from itertools import groupby
from bisect import bisect_left, bisect_right
from types import SimpleNamespace

import dayrecord
import gamelogs
import native


def tree(row):
    points = row.get("talents") or []
    if not isinstance(points, list) or len(points) != 3 or not all(isinstance(n, int) for n in points):
        return 0
    best = max(points)
    return points.index(best) + 1 if best and points.count(best) == 1 else 0


def context(row):
    return (tree(row), row.get("targets"), bool(row.get("group")), bool(row.get("multi")),
            bool(row.get("boss")), bool(row.get("dg")), bool(row.get("elite")))


def packet(row, events, spells):
    t = row["t"]
    left = bisect_left(events, t - .006, key=lambda e: e["t"])
    right = bisect_right(events, t + row["len"] + .056, key=lambda e: e["t"])
    inside = [e for e in events[left:right] if e.get("k") == "c"]
    enemies = {e["dg"] for e in inside if e.get("dg") and gamelogs.mine(e.get("sf", 0))
               and e["e"] in gamelogs.DAMAGE and e.get("df", 0) & gamelogs.HOSTILE}
    kills = [e for e in inside if e["e"] == "UNIT_DIED" and e.get("dg") in enemies]
    solo = (not row.get("group") and not row.get("multi") and row.get("targets") == "mobs"
            and len(enemies) == len(kills) == row.get("kills") == 1 and not row.get("died"))
    length = max(0, kills[0]["t"] - t) if solo else row["len"]
    packet = []
    for e in inside:
        own = gamelogs.is_me(e.get("sf", 0))
        who, target, kind = e.get("sg"), e.get("dg"), e["e"]
        if own:
            action = {"SPELL_CAST_SUCCESS": "cast", "SPELL_INTERRUPT": "stop",
                      "SPELL_AURA_APPLIED": "apply"}.get(kind)
            if action == "apply" and target not in enemies:
                continue
        elif who in enemies:
            action = {"SPELL_CAST_START": "start", "SPELL_CAST_SUCCESS": "end"}.get(kind)
            target = who
        else:
            continue
        if not action or not e.get("spn"):
            continue
        packet.append(SimpleNamespace(at=max(0.0, round(e["t"] - t, 2)), kind=action, spell=e["spn"],
                                      unit=target or "", other=e.get("xsn") or ""))
    match_key = ""
    if solo and row.get("lvl") and row.get("weapons") and row.get("levels"):
        match_key = repr((row.get("name"), row["levels"], row["weapons"], row.get("talents")))
    return SimpleNamespace(match_key=match_key, length=length, solo_kill=solo, events=packet, learned=spells)



def situation(row):
    if row.get("targets") == "players":
        return "pvp"
    if row.get("multi"):
        return "area"
    if row.get("boss") or row.get("elite"):
        return "elite"
    return "dungeon" if row.get("dg") else "single"


def history(days, key):
    return days.answer(key, all_rows=True) if hasattr(days, "record") else days.answer(key)


def day_facts(days, key, cid, stamp, rows, catalogue):
    fingerprint = (key, cid, stamp, repr(days.record.stamp(key, stamp)),
                   tuple((r["t"], r["len"], tree(r), r.get("lvl"), r.get("kills"), r.get("targets"),
                          bool(r.get("multi")), bool(r.get("group")), bool(r.get("died"))) for r in rows))
    with days.lock:
        if fingerprint in days.rotation_cache:
            return days.rotation_cache[fingerprint]
    events = days.record.day(key, stamp)
    books = [e for e in events if e.get("k") == "s" and e.get("w") == "spells"]
    pulls = []
    skills = {}
    for row in rows:
        index = bisect_right(books, row["t"], key=lambda e: e["t"])
        level = row.get("lvl") or 0
        if (index, level) not in skills:
            ids = books[index-1].get("ids", ()) if index else ()
            skills[index, level] = sorted({catalogue[n][1] for n in ids if n in catalogue and catalogue[n][0] <= level})
        pulls.append((tree(row), packet(row, events, skills[index, level])))
    facts = native.wayloop.rotation_day(cid, pulls)
    with days.lock:
        for old in list(days.rotation_cache):
            if old[:3] == fingerprint[:3]:
                del days.rotation_cache[old]
        days.rotation_cache[fingerprint] = facts
        while len(days.rotation_cache) > 24:
            days.rotation_cache.pop(next(iter(days.rotation_cache)))
    return facts


def overview(days, key, cid, classes, current, book):
    if not native.available("rotation_summary"):
        return {"char": key, "unavailable": True}
    answer = history(days, key)
    rows = answer["fights"]
    level = current.get("lvl") or (rows[-1].get("lvl") if rows else None) or 0
    spec = tree(current if current.get("talents") is not None else (rows[-1] if rows else {}))
    data = classes.get(str(cid), {})
    catalogue = {s["id"]: (int(lvl), s["name"]) for lvl, group in data.get("levels", {}).items()
                 if lvl.isdigit() for s in group.get("spells", ()) if s.get("id") and s.get("name")}
    for branch in data.get("trees", ()):
        for skill in branch.get("talents", ()):
            if skill.get("name") and skill.get("id"):
                catalogue.setdefault(skill["id"], (10, skill["name"]))
    learned = set(book or ())
    spell_ids = {name: n for n, (lvl, name) in sorted(catalogue.items(), key=lambda item: item[1][0])
                 if n in learned and lvl <= level}
    known = set(spell_ids)
    records, fights = [], []
    for stamp, part in groupby(rows, key=lambda r: dayrecord.day_of(r["t"])):
        batch = list(part)
        facts = day_facts(days, key, cid, stamp, batch, catalogue)
        for row, fact in zip(batch, facts, strict=True):
            branch, lvl, mode = tree(row), row.get("lvl") or 0, situation(row)
            records.append((branch, lvl, mode, bool(row.get("group")), row["len"], fact))
            if spec == branch and lvl == level:
                known.update(fact[1])
            fights.append([row["t"], row.get("name"), row["len"], mode, lvl, bool(fact[1])])
    name, guide, logged, metrics, skills = native.wayloop.rotation_summary(cid, spec, sorted(known), records)
    from gamedata import spell_icons
    names = {action[2] for _, steps in guide for action in steps}
    names.update(s[0] for s in skills)
    icons = {s: icon for s, icon in spell_icons(names).items() if icon and icon.lower() != "temp"}
    return dict(char=key, spec=name, level=level, guide=guide, spellIds=spell_ids, spellIcons=icons,
                logged=logged, metrics=metrics, skills=skills,
                fights=fights, building=answer["building"], classId=cid)


def review(days, key, cid, classes, anchor=None):
    if not native.available("rotation_review"):
        return {"char": key, "unavailable": True}
    answer = history(days, key)
    rows = answer["fights"]
    empty = {"char": key, "fights": [], "building": answer["building"]}
    if not rows:
        return empty
    focus = rows[-1] if anchor is None else next((r for r in rows if r["t"] == anchor), None)
    if not focus:
        return empty
    selected, dates = [], set()
    for r in reversed(rows):
        if r["t"] > focus["t"] or context(r) != context(focus) or r.get("lvl") != focus.get("lvl"):
            continue
        dates.add(dayrecord.day_of(r["t"]))
        if len(dates) > 3 or len(selected) == 30:
            break
        selected.append(r)
    levels = classes.get(str(cid), {}).get("levels", {})
    catalog = {s["id"]: s["name"] for level, group in levels.items()
               if level.isdigit() and int(level) <= (focus.get("lvl") or 0)
               for s in group.get("spells", ()) if s.get("id") and s.get("name")}
    pulls, day, events, books = [], None, [], []
    for r in reversed(selected):
        stamp = dayrecord.day_of(r["t"])
        if day != stamp:
            day = stamp
            events = days.day_events(key, day)
            books = [e for e in events if e.get("k") == "s" and e.get("w") == "spells"]
        i = bisect_right(books, r["t"], key=lambda e: e["t"])
        learned = sorted({catalog[n] for n in books[i - 1].get("ids", ()) if n in catalog}) if i else []
        pulls.append(packet(r, events, learned))
    results, habits, pairs = native.wayloop.rotation_review(cid, tree(focus), pulls)
    fights = []
    for r, pull, (spec, moments, core, tools) in zip(reversed(selected), pulls, results, strict=True):
        fights.append({"t": r["t"], "name": r.get("name"), "len": round(pull.length, 2), "killed": pull.solo_kill,
                       "core": core, "tools": tools, "events": moments, "spec": spec})
    return {**empty, "fights": fights, "habits": habits, "pairs": pairs, "level": focus.get("lvl"), "target": focus.get("targets"),
            "group": bool(focus.get("group")), "multi": bool(focus.get("multi"))}
