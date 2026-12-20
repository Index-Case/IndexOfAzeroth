# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import contextlib
import math
import numbers
import os
import re
import threading
import time

import hashlib
import json
from characters import char_key, same_char
import datafiles
import groupplan
import words
import planreport
from gamedata import WARNING_TODO, quest_item_id
import nav
import store
import storedonly
from pending import addon_folder, lua_string, write_in_place
from plansteps import EPIC_CODE, near_way, objective_icon, spot as step_spot, step_ids
from stepplaces import step_places
from serverlog import start_thread
import director_rules
from epic import other_places, step_area, walks_alone

FILE = "Shared.lua"
HEADER = "-- Written by the Index of Azeroth server: what the page and the addon both know. Read at login and /reload.\n"
WAY_MOST = 1200.0
WAY_LEAST = 8.0
NO_ROUTE = ("cut", "map", "failed", "unbuilt")
COVS = (("way", "cov"), ("alt", "acov"), ("ez", "ecov"), ("dw", "dcov"))
SIDES = (("way", "sd"), ("alt", "asd"), ("ez", "esd"), ("dw", "dsd"))
CARD = (("name", "questName"), ("npc", "npc"), ("zone", "zone"), ("min", "min"), ("target", "target"), ("count", "count"),
        ("tl", "tuned"),
        ("things", "things"),
        ("req", "req"),
        ("face", "face"), ("map", "map"), ("limit", "limit"),
        ("ac", "acceptStarts"),
        ("pre", "pre"), ("any", "any"), ("par", "par"), ("dis", "dis"),
        ("what", "what"), ("need", "need"), ("key", "key"), ("cost", "cost"),
        ("cash", "cash"), ("spend", "spend"), ("gain", "gain"),
        ("xp", "xp"), ("sec", "sec"),
        ("kh", "kh"), ("kn", "kn"),
        ("along", "along"),
        ("grp", "group"),
        ("sl", "sl"),
        ("hold", "hold"),
        ("grind", "grind"),
        ("gc", "grindCamp"),
        ("talk", "talk"),
        ("fr", "friendly"),
        ("dd", "dead"),
        ("each", "each"),
        ("rs", "respawn"),
        ("maybe", "maybe"),
        ("rw", "rw"),
        ("mv", "moves"),
        ("bl", "blurb"),
        ("en", "escortNpc"),
        ("ni", "npcId"), ("oi", "objectId"),
        ("trip", "trip"), ("why", "why"),
        ("cq", "cq"),
        ("lt", "leadsTo"),
        ("ns", "nested"),
        ("get", "get"), ("gi", "getItems"), ("ga", "getAny"),
        ("takes", "takes"),
        ("by", "by"),
        ("seen", "seen"),
        ("made", "made"),
        ("or", "others"),
        ("fq", "forQuest"), ("rn", "reason"),
        ("pt", "part"),
        ("sid", "sid"), ("mb", "members"))
LOOP_MOST = 40
WALK_MOST = 60
MOBS_MOST = 6
HISTORY = 8
SIDE_MOST = 2
PAGE_ONLY = ("materials", "route", "anchorIndoors",
             "ahead", "shares", "stretchEnds")
SIDE_BRIEF = ("key", "name", "char", "plan", "written", "line", "prof", "anchor", "anchorIndoors", "mode", "closed", "opened",
              "rating", "reasons", "against", "fresh", "start")
PLANNING_KEEP = 10
ROUTE_KEEP = 5
ROUTES_KEPT = 8
PAGE_DRAWN = (("spn", "spawns"), ("who", "who"), ("pat", "patrols"), ("wk", "walker"), ("aln", "alone"),
              ("red", "red"))
WRITTEN_ONLY = (("gk", "gk"),)
PAGE_STEP = ("k", "ids", "text", "inst", "at", "name", "npc", "zone", "min", "tl", "target", "count", "mobs", "lv", "bosses",
             "things", "limit", "what", "cost", "careful", "xp", "sec", "along", "grp", "grind", "gc", "req",
             "pre", "any",
             "need",
             "key",
             "ic",
             "mv",
             "walk",
             "bl",
             "fr",
             "trip", "why",
             "cq",
             "lt",
             "ns",
             "get",
             "takes",
             "by",
             "seen",
             "made",
             "hearth",
             "it",
             "fm",
             "pl",
             "loop", "walk", "way", "alt",
             "cov", "acov", "sd", "asd",
             "jf", "ajf",
             "ground",
             "al", "sp", "passing",
             "fq", "rn",
             "pt",
             "nr",
             "cl",
             "hg",
             "sid", "mb", "gk",
             ) + tuple(k for k, _ in PAGE_DRAWN)
BOSSES_MOST = 16
TALK_CODES = ("P", "T", "S")
WAYS_AHEAD = 400
PART_HEAD = 262144
PRICES_PART = 30000
TAIL_PARTS = ("prices", "killers")
PLAN_LINE = re.compile(r"^  version = \d+,$", re.M)
SAVED_DIR = "plans"
JOINT_DIR = "joint"
SYNC_FILE = "_sync.json"
SAVED_BRIEF = ("key", "name", "char", "plan", "written", "line", "prof", "ic", "mode", "anchor", "anchorIndoors",
               "questLevels", "questColours", "dungeonsOut", "reaches")


def ground_height(ground):
    c, h = ground["c"], ground["h"]
    mid = (c - 1) // 2
    for r in range(0, 4):
        vals = [h[i * c + j] for i in range(mid - r, mid + r + 1) for j in range(mid - r, mid + r + 1)
                if 0 <= i < len(h) // c and 0 <= j < c and h[i * c + j] is not False]
        if vals:
            return float(vals[len(vals) // 2])
    return None


LUA_WORDS = {"and", "break", "do", "else", "elseif", "end", "false", "for", "function", "if", "in", "local", "nil", "not",
             "or", "repeat", "return", "then", "true", "until", "while"}


def lua_key(k):
    return k if re.fullmatch(r"[A-Za-z_]\w*", k, re.ASCII) and k not in LUA_WORDS else f"[{lua_string(k)}]"


def lua_value(v):
    if v is None:
        return "nil"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, numbers.Integral):
        return str(int(v))
    if isinstance(v, numbers.Real):
        return repr(round(float(v), 1))
    if isinstance(v, str):
        return lua_string(v)
    if isinstance(v, (list, tuple)):
        return "{" + ", ".join(lua_value(x) for x in v) + "}"
    return "{" + ", ".join(f"{lua_key(k)} = {lua_value(x)}" for k, x in v.items()) + "}"


def quiet_table(todo):
    silenced = todo.get("silenced") or {}
    ranks = {tid[len("bars:"):]: 0 for tid in silenced if tid.startswith("bars:")}
    never = {key: True for key, tid in WARNING_TODO.items() if tid in silenced}
    low = {}
    for key, d in (todo.get("dismissed") or {}).items():
        d = d if isinstance(d, dict) else {"sig": d}
        level, _, best = str(d.get("sig")).partition("|")
        if level != "low" or d.get("todo") in silenced:
            continue
        if key.startswith("rank:"):
            if best.isdigit():
                ranks.setdefault(key[len("rank:"):], int(best))
        elif not best:
            low[key] = True
    from errands import TODO_LINES
    chores = {key: True for key, line in sorted(TODO_LINES.items()) if line in silenced}
    return {k: dict(sorted(v.items())) for k, v in (("ranks", ranks), ("silenced", never), ("low", low), ("chores", chores))
            if v}


def quiet_line(quiet):
    return f"  quiet = {lua_value(quiet)}," if quiet else ""


def watch_line(watch):
    return f"  watch = {lua_value(watch)}," if watch else ""


def stars_line(stars):
    return f"  stars = {lua_value(stars)}," if stars else ""


def killers_line(killers):
    return f"  killers = {lua_value(killers)}," if killers else ""


def legacy_line(ids):
    return f"  legacy = {lua_value(list(ids))}," if ids else ""


def addon_line(version):
    return f"  addon = {lua_string(version)}," if version else ""


def notices_line(switches):
    return f"  notices = {lua_value(switches)}," if switches else ""


def rock_line(maps):
    return f"  rock = {lua_value(sorted(maps))}," if maps else ""


def group_line(status, offer=None, join=None, plan=None):
    if not status:
        return ""
    more = "".join(f", {k} = {lua_value(v)}" for k, v in (("offer", offer), *sorted((join or {}).items()),
                                                          ("plan", plan)) if v)
    return f"  group = {{ status = {lua_value(status)}{more} }},"


def nodes_line(nodes):
    return f"  nodes = {lua_value(dict(sorted(nodes.items())))}," if nodes else ""


def roles_line(roles):
    return f"  roles = {lua_value(roles)}," if roles else ""


def services_line(names):
    return f"  services = {lua_value(list(names))}," if names else ""


def towns_line(towns):
    return f"  towns = {lua_value(towns)}," if towns and towns.get("list") else ""


def places_line(places):
    return f"  places = {lua_value(places)}," if places else ""


def has_prices(prices):
    return bool(prices and any((prices.get("houses") or {}).values()))


def prices_line(prices):
    if not has_prices(prices):
        return ""
    houses = []
    for house, items in sorted(prices["houses"].items()):
        if not items:
            continue
        at = sorted({when for _, when in items.values()})
        place, n = {when: k for k, when in enumerate(at, 1)}, len(at) + 1
        pairs = [f"[{key}]={copper * n + place[when]}" if key.isdigit() else f"[{lua_string(key)}]={copper * n + place[when]}"
                 for key, (copper, when) in sorted(items.items())]
        parts = "".join(f",(function() return {{{','.join(pairs[k:k + PRICES_PART])}}} end)()"
                        for k in range(0, len(pairs), PRICES_PART))
        houses.append(f"[{lua_string(house)}]={{n={n},at={lua_value([int(t) for t in at])}{parts}}}")
    return f"  prices = {{realms = {lua_value(dict(sorted(prices['realms'].items())))}, houses = {{{','.join(houses)}}}}},"


def has_rewards(rewards):
    return bool(rewards and (rewards.get("quests") or rewards.get("recipes")))


def rewards_line(rewards):
    if not has_rewards(rewards):
        return ""
    quests = ", ".join(f"[{int(q)}] = {lua_value(rw)}" for q, rw in sorted((rewards.get("quests") or {}).items()))
    recipes = ", ".join(f"[{int(s)}] = {lua_value(tag)}" for s, tag in sorted((rewards.get("recipes") or {}).items()))
    return f"  rewards = {{ char = {lua_value(rewards.get('char'))}, quests = {{ {quests} }}, recipes = {{ {recipes} }} }},"


def same_shared_order(a, b):
    return all(isinstance(x.get("members"), list) and isinstance(x.get("steps"), list) for x in (a, b)) \
        and groupplan.same_order(a, b)


def has_next(nxt):
    return bool(nxt and (nxt.get("zones") or nxt.get("cq") or nxt.get("sp")))


def next_line(nxt):
    if not has_next(nxt):
        return ""
    return f"  next = {lua_value(nxt)},"


def epic_lines(name, epic, indent="  "):
    sync = epic.get("group")
    shown = {**epic, "group": groupplan.lua_record(sync)} if sync else epic
    meta = "".join(f"{k} = {lua_value(v)}, " for k, v in shown.items()
                   if k != "steps" and k not in PAGE_ONLY and v is not None)
    drawn = {k for k, _ in PAGE_DRAWN + WRITTEN_ONLY}

    def entry(st):
        return {k: v for k, v in st.items() if k not in drawn}
    return ([f"{indent}{name}{{ {meta}steps = {{"]
            + [f"{indent}  {lua_value(entry(st))}," for st in epic["steps"]]
            + [f"{indent}}} }},"])


def render(data, quiet=None, watch=None, stars=None, legacy=None, services=None, rewards=None, nxt=None, towns=None,
           places=None, roles=None, profs=None, nodes=None, rock=None, prices=None, group=None, offer=None,
           group_offer=None, addon=None, group_join=None, group_plan=None, notices=None, killers=None):
    if not has_rewards(rewards):
        rewards = None
    if not has_next(nxt):
        nxt = None
    if not (towns and towns.get("list")):
        towns = None
    if not has_prices(prices):
        prices = None
    if not data and not quiet and not watch and not stars and not legacy and not services and not rewards and not nxt \
            and not towns and not places and not roles and not profs and not nodes and not rock and not prices \
            and not group and not addon and not notices and not killers:
        return HEADER + "IndexOfAzerothShared = nil\n"
    lines = [HEADER.rstrip("\n"), "IndexOfAzerothShared = {"]
    if data:
        lines.append(f"  version = {int(data['version'])},")
    if addon:
        lines.append(addon_line(addon))
    if quiet:
        lines.append(quiet_line(quiet))
    if watch:
        lines.append(watch_line(watch))
    if stars:
        lines.append(stars_line(stars))
    if legacy:
        lines.append(legacy_line(legacy))
    if notices:
        lines.append(notices_line(notices))
    if rock:
        lines.append(rock_line(rock))
    if group:
        lines.append(group_line(group, group_offer, group_join, group_plan))
    if nodes:
        lines.append(nodes_line(nodes))
    if roles:
        lines.append(roles_line(roles))
    if services:
        lines.append(services_line(services))
    if rewards:
        lines.append(rewards_line(rewards))
    if nxt:
        lines.append(next_line(nxt))
    if towns:
        lines.append(towns_line(towns))
    if places:
        lines.append(places_line(places))
    epic = (data or {}).get("epic")
    if epic and offer and offer.get("key") == epic.get("key") and same_char(offer.get("char"), epic.get("char")):
        epic = {**epic, "offer": {k: offer[k] for k in ("id", "kind", "name", "waiting")}}
    if epic:
        lines += epic_lines("epic = ", epic)
    if profs:
        lines.append("  profs = {")
        for side in profs:
            lines += epic_lines("", side, "    ")
        lines.append("  },")
    if killers:
        lines.append(killers_line(killers))
    if prices:
        lines.append(prices_line(prices))
    lines.append("}")
    return "\n".join(lines) + "\n"


def quest_skill(ids):
    import questplan
    book = questplan.book()
    for qid in ids or ():
        q = book.quests.get(qid) or {}
        skill = q.get("skillTo") or q.get("skill")
        if skill:
            name = book.skills.get(int(skill[0]))
            return [int(skill[0]), int(skill[1]) if len(skill) > 1 else 1] + ([name] if name else [])
    return None


def drawn_way(entry):
    return {"i": entry["inst"], "at": [round(v) for v in entry["at"][:2]],
            "way": [[round(p[0]), round(p[1])] for p in entry.get("way") or ()]}


def walk_key(w):
    return w[0], tuple(w[1]), tuple(w[2])


def tried_route(plan, place):
    rides, legs = [], plan.get("legs") or ()
    for k, leg in enumerate(legs):
        if leg["kind"] == "walk":
            continue
        prev = legs[k - 1] if k else None
        out = {"k": leg["kind"], "i": leg["map"], "at": [round(v) for v in leg["at"][:2]]}
        if leg.get("vehicle"):
            out["v"] = leg["vehicle"]
        if prev and prev["kind"] == "walk" and prev["map"] == leg["map"]:
            out["from"] = [round(v) for v in prev["to"][:2]]
        if leg.get("via"):
            out["via"] = [[round(p[0]), round(p[1])] for p in leg["via"]]
        rides.append(out)
    return {"rides": rides, "walks": [place[walk_key(w)] for w in plan.get("walks") or ()]}


def walk_ends(n, key):
    return {"w": n, "i": key[0], "from": [round(v) for v in key[1][:2]], "to": [round(v) for v in key[2][:2]]}


def walk_drawn(n, w, points):
    return {"w": n, "i": w[0], "way": [[round(p[0]), round(p[1])] for p in points]}


def placed_step(node):
    step = node["step"] if "step" in node else node
    code, spot = EPIC_CODE.get(node.get("kind")), node["spot"] if "spot" in node else step_spot(node)
    if not code or not spot or spot[0] is None:
        return None
    out = {"k": code, "i": spot[0], "at": [round(spot[1]), round(spot[2])]}
    icon = objective_icon(step) if code == "O" else None
    if icon:
        out["ic"] = icon
    if code == "S" and step.get("what"):
        out["what"] = step["what"]
    if node.get("quest") or step.get("quest"):
        out["q"] = node.get("quest") or step["quest"]
    return out


def picked_quest(q, picked, crumbs):
    import questplan
    out = {"id": q["id"]}
    if q.get("name"):
        out["name"] = q["name"]
    giver = next((g for g in q.get("start") or () if g.get("map") is not None), None)
    if giver:
        out["at"] = [giver["map"], round(giver["x"], 1), round(giver["y"], 1)]
    pre = [p for p in questplan.QuestPlan.pre_of(q) if p in picked]
    if pre:
        out["pre"] = pre
    if crumbs and q["id"] in crumbs:
        out["crumb"] = True
    return out


def far_leg(a, b):
    return a[0] != b[0] or math.dist(a[1:3], b[1:3]) >= WAY_MOST


def start_word(a, start, indoors):
    if indoors is None or not start or not a:
        return None
    return indoors if (a[0], round(a[1]), round(a[2])) == (start[0], round(start[1]), round(start[2])) else None


def indoors_kw(indoors):
    return {"indoors": indoors} if indoors is not None else {}


def ride_of(a, b, find_route, want=(), indoors=None):
    if find_route is None or not far_leg(a, b):
        return None
    return find_route(a, b, *((want,) if want else ()), **indoors_kw(indoors)) or None


def expected_route(expect, ends, want, indoors, held, failed=None):
    try:
        got = expect(ends[0], ends[1], want, indoors, held)
    except storedonly.NotBuilt:
        return None
    except Exception:
        if failed:
            failed()
        return None
    return got if got and got[0] else None


def epic_steps(steps, find_way, find_route=None, start=None, find_ground=None, ahead=WAYS_AHEAD, find_danger=None,
               find_covered=None, find_height=None, progress=None, failed=None, find_indoor=None, indoors=None, noted=None,
               find_sides=None, find_mend=None):
    unbuilt = set()
    missed = []

    def ask(find, *args, **kw):
        try:
            return find(*args, **kw)
        except storedonly.NotBuilt:
            unbuilt.add(len(out))
            missed.append("unbuilt")
        except Exception:
            missed.append("failed")
            if failed:
                failed()
        return None
    rule = getattr(find_route, "rides", None)
    red_of = getattr(find_way, "danger", None)
    expect, holds = getattr(find_route, "expected", None), getattr(find_route, "holdings", None)
    held = holds.along(steps) if expect and holds else None
    expect = expect if held else None

    def ridden(a, b):
        return bool(rule) and bool(ask(rule, a, b, **indoors_kw(start_word(a, start, indoors))))

    def asked_way(inst, a, b, want=(), easy=False, guarded=False, dared=False):
        with nav.guarded(guarded), nav.dared(dared):
            return (offer_asked if dared else ask)(find_way, inst, a, b, *((want, True) if easy else (want,) if want else ()),
                                                   **indoors_kw(start_word((inst, *a[:2]), start, indoors)))

    def offer_asked(find, *args, **kw):
        try:
            return find(*args, **kw)
        except storedonly.NotBuilt:
            return None
        except Exception:
            if failed:
                failed()
        return None
    mend = []

    def asked_route(a, b, want=()):
        return ask(ride_of, a, b, find_route, want, start_word(a, start, indoors))
    out, kept, prev = [], [], ({"inst": start[0], "at": list(start[1:3])} if start else None)
    stands = False
    base = prev
    afoot = True
    for n, st in enumerate(steps):
        planreport.give_way()
        if progress:
            progress(n, len(steps), len(unbuilt), out)
        code, ids = EPIC_CODE.get(st.get("kind")), step_ids(st)
        if not code or (not ids and code != "S") or not st.get("at"):
            continue
        entry = {"k": code, "ids": ids, "inst": st["inst"], "at": [round(float(v), 1) for v in st["at"][:3]],
                 "text": st.get("text", "")}
        for key, src in CARD:
            if st.get(src) not in (None, ""):
                entry[key] = st[src]
        if code != "S" and isinstance(st.get("lv"), (int, float)) and not isinstance(st.get("lv"), bool):
            entry["wl"] = int(st["lv"])
        if st.get("hearth"):
            h = st["hearth"]
            entry["hearth"] = {"t": h["to"], "b": list(h["bind"]), "i": h["spot"][0], "s": int(h["saves"]),
                               "at": [round(float(h["spot"][1]), 1), round(float(h["spot"][2]), 1)], **({"p": True} if h.get("p") else {}),
                               **({"cd": int(h["cd"])} if h.get("cd") else {})}
        if entry.get("talk") and st.get("target"):
            entry["npc"] = st["npc"] if st.get("npc") else st["target"]
        if len(entry["at"]) < 3 and entry.get("npc") and (code in TALK_CODES or entry.get("talk")):
            entry["guess"] = True
            learnt = ask(find_height, entry["inst"], entry["at"][0], entry["at"][1], entry["npc"]) if find_height else None
            if learnt is not None:
                entry["at"].append(round(float(learnt), 1))
        if code == "D" and st.get("bosses"):
            entry["bosses"] = st["bosses"][:BOSSES_MOST]
        if code == "D" and st.get("qmobs"):
            entry["qmobs"] = st["qmobs"]
        if code == "D" and st.get("within"):
            entry["wi"] = st["within"]
        if code == "D" and st.get("carry"):
            entry["cy"] = st["carry"]
        skill = quest_skill(ids)
        if skill:
            entry["sk"] = skill
        farm = code == "S" and st.get("what") == "farm"
        if farm:
            entry["fm"], entry["it"] = st.get("farm") or "kill", st.get("item")
        if code == "O" or farm:
            if code == "O" and objective_icon(st):
                entry["ic"] = objective_icon(st)
            item = quest_item_id(st["target"]) if entry.get("ic") in ("grab", "loot") and st.get("target") else None
            if item:
                entry["it"] = item
            if st.get("who"):
                entry["mobs"] = [str(m) for m in st["who"][:MOBS_MOST]]
                entry["mi"] = list(dict.fromkeys(int(m) for m in st.get("mobs") or ()))
                if st.get("levels"):
                    entry["lv"] = [list(v) if v else [] for v in st["levels"][:MOBS_MOST]]
            if st.get("loop"):
                entry["loop"] = [[round(float(p[0]), 1), round(float(p[1]), 1)] for p in st["loop"][:LOOP_MOST]]
            elif st.get("patrols") and walks_alone(st):
                entry["walk"] = [[round(float(n), 1), round(float(w), 1)] for n, w in max(st["patrols"], key=len)[:WALK_MOST]]
            if st.get("spawns"):
                entry["ar"] = step_area(st["spawns"])
            more = other_places(st, entry.get("ar"))
            if more:
                entry["hr"] = more
        if st.get("walker") and st.get("patrols") and (code in TALK_CODES or entry.get("talk")):
            walk = st["patrols"][0]
            keep = walk if len(walk) <= WALK_MOST else [walk[round(k * (len(walk) - 1) / (WALK_MOST - 1))] for k in range(WALK_MOST)]
            entry["walk"] = [[round(float(n), 1), round(float(w), 1)] for n, w in keep]
        for key, src in PAGE_DRAWN + WRITTEN_ONLY:
            if st.get(src):
                entry[key] = st[src]
        if len(out) >= ahead:
            out.append(entry)
            kept.append(st)
            prev, stands = entry, len(entry["at"]) >= 3
            base = entry if code != "S" else base
            afoot = code != "S"
            continue
        own_z = len(entry["at"]) >= 3
        if find_ground:
            ground = ask(find_ground, entry["inst"], entry["at"][0], entry["at"][1])
            if ground:
                entry["ground"] = ground
                if not own_z and ground_height(ground) is not None:
                    entry["at"].append(ground_height(ground))
        near = prev and prev["inst"] == entry["inst"] and math.dist(prev["at"][:2], entry["at"][:2]) < WAY_MOST
        want = tuple(st.get("mobs") or ()) if code == "O" else ()
        escort = st.get("escort") if code == "O" and prev and prev["inst"] == entry["inst"] else None
        ends = ((prev["inst"], *(prev["at"] if stands else prev["at"][:2])),
                (entry["inst"], *(entry["at"] if own_z else entry["at"][:2]))) if prev else None
        far = bool(ends) and not escort and find_route is not None and far_leg(*ends)
        del missed[:]
        way, found_z = None, False
        if escort:
            entry["way"] = escort_way(prev, escort, entry["inst"], asked_way)
            near = False
        elif far:
            route = asked_route(*ends, want)
            if route:
                entry["route"] = route
            near = not route and prev["inst"] == entry["inst"] and not (missed and ridden(*ends))
        if near and (len(out) or start) and WAY_LEAST <= math.dist(prev["at"][:2], entry["at"][:2]):
            way = asked_way(entry["inst"], tuple(prev["at"]), tuple(entry["at"] if own_z else entry["at"][:2]), want,
                            guarded=True)
            end = way and not way.get("partial") and way["points"] and way["points"][-1]
            if not own_z and end and len(end) > 2 and end[2] is not None and len(entry["at"]) > 2 and code == "O" \
                    and st.get("objective") == "event" and not st.get("mobs") and not st.get("objects") \
                    and find_sides and ask(find_sides, entry["inst"], [end[:3]]) == "u":
                entry["hg"], own_z = "cave", True
                way = asked_way(entry["inst"], tuple(prev["at"]), tuple(entry["at"]), want, guarded=True)
            elif not own_z and end and len(end) > 2 and end[2] is not None:
                entry["at"][2:] = [round(float(end[2]), 1)]
                found_z = True
            if way and not way.get("partial") and len(way["points"]) > 1:
                entry["way"] = [[round(float(v), 1) for v in p[:3]] for p in way["points"][:-1]]
                if not out and start:
                    entry["way"].insert(0, [round(float(v), 1) for v in prev["at"][:2]])
                fall_marks(entry, "jf", way, 1 if not out and start else 0)
                if way.get("climbs") or way.get("drops"):
                    easy = asked_way(entry["inst"], tuple(prev["at"]), tuple(entry["at"] if own_z else entry["at"][:2]),
                                     want, True)
                    if easy and not easy.get("partial") and len(easy["points"]) > 1:
                        ez = [[round(float(v), 1) for v in p[:3]] for p in easy["points"][:-1]]
                        if not out and start:
                            ez.insert(0, [round(float(v), 1) for v in prev["at"][:2]])
                        if ez != entry["way"]:
                            entry["ez"] = ez
                if nav.may_offer(way, prev["at"][:2], entry["at"][:2]):
                    dare = nav.offered(asked_way(entry["inst"], tuple(prev["at"]),
                                                 tuple(entry["at"] if own_z else entry["at"][:2]), want, dared=True), way)
                    dw = [[round(float(v), 1) for v in p[:3]] for p in dare["points"][:-1]] \
                        if dare and len(dare["points"]) > 1 else None
                    if dw and not out and start:
                        dw.insert(0, [round(float(v), 1) for v in prev["at"][:2]])
                    if dw and dw != entry["way"]:
                        entry["dw"], entry["dsv"] = dw, round(way["length"] - dare["length"])
                        if not mend:
                            mend.append((offer_asked(find_mend) or 0) if find_mend else 0)
                        fall_marks(entry, "djf", dare, 1 if not out and start else 0, mend[0])
        if far and not entry.get("route") and not entry.get("way"):
            why = missed[0] if missed else "cut" if prev["inst"] == entry["inst"] else "map"
            entry["nr"] = why
            if noted:
                said = words.say(f"both.no-route.{why}")
                short = f" (the way on foot stops {round(way['gap'])} yd short)" if why == "cut" and way and way.get("gap") else ""
                noted(f"{entry['text'] or ids}: no route and no way from {list(ends[0])} to {list(ends[1])}: {said}{short}")
        if far and expect:
            got = expected_route(expect, ends, want, start_word(ends[0], start, indoors), held[n], failed)
            if got:
                entry["xr"], entry["xn"] = got
        walked = "way" in entry or bool(prev and afoot and prev["inst"] == entry["inst"]
                                        and math.dist(prev["at"][:2], entry["at"][:2]) < WAY_LEAST)
        if prev is not base and base and prev.get("k") == "S" and walked and base["inst"] == entry["inst"] \
                and WAY_LEAST <= math.dist(base["at"][:2], entry["at"][:2]):
            alt = asked_way(entry["inst"], tuple(base["at"]), tuple(entry["at"] if own_z else entry["at"][:2]), want,
                            guarded=True)
            if alt and not alt.get("partial") and len(alt["points"]) > 1:
                entry["alt"] = [[round(float(v), 1) for v in base["at"][:2]]] + \
                    [[round(float(v), 1) for v in p[:3]] for p in alt["points"][:-1]]
                fall_marks(entry, "ajf", alt, 1)
        if code == "S" and st.get("also"):
            entry["also"] = also_entries(st["also"], asked_way)
        h = entry.get("hearth")
        if h and h["i"] == entry["inst"] and WAY_LEAST <= math.dist(h["at"], entry["at"][:2]):
            way = asked_way(entry["inst"], tuple(h["at"]), tuple(entry["at"] if own_z else entry["at"][:2]), want)
            if way and not way.get("partial") and len(way["points"]) > 1:
                h["w"] = [[round(float(v), 1) for v in p[:3]] for p in way["points"][:-1]]
        if find_danger:
            pts = [p[:2] for p in entry.get("way") or []] + [entry["at"][:2]] + [p[:2] for p in entry.get("loop") or []] \
                + [p[:2] for piece in entry.get("route") or [] if piece.get("i") == entry["inst"] for p in piece.get("w") or []]
            careful = ask(find_danger, entry["inst"], pts)
            if careful:
                entry["careful"] = careful
        if red_of:
            step_danger(entry, prev, lambda walk: ask(red_of, entry["inst"], walk, want))
        if find_covered and len(entry["at"]) > 2 and ask(find_covered, entry["inst"], [entry["at"]]):
            entry["under"] = True
        for key, into in COVS:
            if find_indoor and entry.get(key):
                got = ask(find_indoor, entry["inst"], entry[key] + [entry["at"]])
                if got:
                    entry[into] = [k + 1 for k in got]
        for key, into in SIDES:
            if find_sides and entry.get(key):
                got = ask(find_sides, entry["inst"], entry[key] + [entry["at"]])
                if got and got.strip("-"):
                    entry[into] = got
        out.append(entry)
        kept.append(st)
        prev, stands = entry, own_z or found_z
        base = entry if code != "S" else base
        afoot = code != "S" or walked
    if progress:
        progress(len(steps), len(steps), len(unbuilt), out)
    return out


def dress_steps(steps, find_spawns=None, start=None):
    for e in steps:
        if e.get("k") == "O" and "sp" not in e and find_spawns:
            sp = find_spawns(e)
            if sp:
                e["sp"] = sp
    along_legs(steps, start)


def leg(prev, e, heights=False):
    keep = 3 if heights else 2
    legs = [piece.get("w") for piece in e.get("route") or () if piece.get("i") == e["inst"] and piece.get("w")]
    if legs:
        return [[p[:keep] for p in walk] for walk in legs]
    if prev and prev["inst"] == e["inst"]:
        return [[prev["at"][:keep]] + [b[:keep] for b in e.get("way") or ()] + [e["at"][:keep]]]
    return []


def step_danger(e, prev, danger_of):
    ends = [e["at"][:3]]
    asked = {"lg": [danger_of(walk) for walk in leg(prev, e, heights=True)]}
    if e.get("alt"):
        asked["alt"] = danger_of(e["alt"] + ends)
    for key in ("ez", "dw"):
        if e.get(key) and prev:
            asked[key] = danger_of([prev["at"][:3]] + e[key] + ends)
    h = e.get("hearth")
    if h and h.get("w"):
        asked["hw"] = danger_of([h["at"]] + h["w"] + ends)
    written = bool(e.get("way")) or any(piece.get("i") == e["inst"] and piece.get("w") for piece in e.get("route") or ())
    if written and any((d or {}).get("close") for d in asked["lg"]):
        e["cl"] = True

    def shown(d):
        return {"danger": d["danger"], "dangerNotes": d["dangerNotes"]} if d and d.get("danger") else None
    red = {k: [shown(d) for d in v] if k == "lg" else shown(v) for k, v in asked.items()}
    red = {k: v for k, v in red.items() if (any(v) if k == "lg" else v)}
    if red:
        e["red"] = red


def legs_start(epic):
    anchor = epic.get("anchor")
    return tuple(anchor[:3]) if anchor and len(anchor) >= 3 else None


def step_legs(out, start=None):
    prev = {"inst": start[0], "at": list(start[1:3])} if start else None
    legs = []
    for e in out:
        legs.append(leg(prev, e))
        prev = e
    return legs


def written_walk(step):
    return bool(step.get("way") or any(p.get("w") and p.get("i") == step.get("inst")
                                        for p in step.get("route") or ()))


def along_legs(out, start=None):
    reach = director_rules.ALONG["reach"].value
    targets = [(j, e) for j, e in enumerate(out) if e["k"] == "O" and e.get("sp")]
    pickups = [(j, e) for j, e in enumerate(out) if e["k"] == "P" and e.get("at")
               and not any(e.get(k) for k in ("maybe", "group", "ac"))]
    for k, (e, walks) in enumerate(zip(out, step_legs(out, start))):
        if not walks:
            e.pop("al", None)
            continue
        got = [j + 1 for j, t in targets if j != k and t["inst"] == e["inst"] and near_way(t["sp"], walks, reach)]
        if written_walk(e):
            got.extend(j + 1 for j, t in pickups if j > k and t["inst"] == e["inst"]
                       and not (e["k"] == "P" and e.get("npc") and e["npc"] == t.get("npc"))
                       and near_way([t["at"][:2]], walks, reach))
        if got:
            e["al"] = got
        else:
            e.pop("al", None)


FALL_KINDS = {"guard": "g", "safe": "s", "hurt": "h", "dare": "d"}


def fall_marks(entry, into, way, shift, mend=0):
    import gamedata
    facts = gamedata.spell_facts()
    name = lambda sid: ((facts.get(sid) or {}).get("move") or {}).get("name") or ""
    falls = [{**f, "spell": mend} if f["kind"] == "dare" else f
             for f in nav.falls_of(way) if f["top"] + shift >= 0 and f["yards"] is not None]
    icons = gamedata.spell_icons([name(f["spell"]) for f in falls if f.get("spell")])
    marks = [[f["top"] + shift + 1, round(f["yards"]), f["health"] or 0, f.get("spell") or 0, FALL_KINDS[f["kind"]],
              name(f.get("spell")), icons.get(name(f.get("spell")), "")] for f in falls]
    if marks:
        entry[into] = marks


def also_entries(also, find_way):
    out = []
    for e in also:
        land, at = [round(float(v), 1) for v in e["l"][1:3]], [round(float(v), 1) for v in e["at"][:3]]
        got = {"l": [e["l"][0], *land], "npc": e["npc"], "inst": e["inst"], "at": at,
               **{k: e[k] for k in ("map", "zone", "cost", "text") if e.get(k)}}
        if e["l"][0] == e["inst"] and WAY_LEAST <= math.dist(land, at[:2]):
            way = find_way(e["inst"], tuple(land), tuple(at))
            if way and not way.get("partial") and len(way["points"]) > 1:
                got["way"] = [land] + [[round(float(v), 1) for v in p[:3]] for p in way["points"][:-1]]
        out.append(got)
    return out


ESCORT_LEAD = 30.0


def escort_way(prev, escort, inst, find_way):
    lead = []
    if math.dist(prev["at"][:2], escort[0][:2]) >= ESCORT_LEAD:
        way = find_way(inst, tuple(prev["at"]), tuple(escort[0]))
        if way and not way.get("partial"):
            lead = [[round(float(v), 1) for v in p[:3]] for p in way["points"]]
    return lead + [[round(float(v), 1) for v in p[:3]] for p in escort[:-1]]


class CalledOff(Exception):
    pass


def plan_notes(epic):
    shown = [n for n in epic.get("errandNotes") or () if n.get("text") and not n.get("hidden")]
    notes, brief = [n["text"] for n in shown], [n.get("brief") or "" for n in shown]
    hidden = [n["text"] for n in epic.get("errandNotes") or () if n.get("text") and n.get("hidden")]
    missing = [{"id": q["id"], "name": q["name"], **({"onWay": True} if q.get("onWay") else {})}
               for q in epic.get("later") or () if q.get("missing")]
    later = [{"text": e["text"], "wall": e["wall"]["kind"], **({"offer": e["wall"]["offer"]} if e["wall"].get("offer") else {}),
              **({"prof": e["wall"]["prof"]} if e["wall"].get("prof") else {})}
             for e in epic.get("campLater") or ()]
    import questplan
    import speedplan
    to, back = speedplan.parse(epic.get("key"))
    later += [{"text": f"{q['name']}: {q['why'][:1].upper()}{q['why'][1:]}", "wall": "quest", "quest": q["name"],
               "why": q["why"],
               **({"id": q["id"]} if q.get("id") else {}),
               **({"back": speedplan.key_of(to, (*back, q["id"]))} if to and q.get("id") else {})}
              for q in epic.get("later") or () if q.get("why") and not q.get("missing")
              and not (q.get("skill") and q.get("inLog")) and not questplan.NOT_YOURS.match(q["why"])]
    short = [{"id": q["id"], "name": q["name"], "line": q["skill"][0], "need": q["skill"][1], "skill": q.get("skillName")}
             for q in epic.get("later") or () if q.get("skill") and q.get("inLog")]
    return {"notes": notes or None, "brief": brief if any(brief) else None, "hidden": hidden or None,
            "missing": missing or None, "later": later or None, "skillShort": short or None, "skips": epic.get("skips") or None,
            "speed": speed_note(epic.get("speed"), epic.get("steps")), "walks": epic.get("walks") or None}


SPEED_GRIND = ("xp", "sec", "name", "mobs", "map", "zone", "perHour", "inst", "at")


def speed_note(speed, steps=(), reaches=None):
    if not (speed and speed.get("to")):
        return None
    import speedplan
    g = speed.get("grind")
    return {"to": speed["to"], "upTo": (reaches or {}).get("to") or speed["to"],
            **({"grind": {k: g[k] for k in SPEED_GRIND if g.get(k) is not None}} if g else {}),
            **({"eta": round(speedplan.to_target(steps, g))} if steps else {}),
            **({"start": speed["start"]} if speed.get("start") else {}),
            **({"ways": speed["ways"]} if speed.get("ways") else {})}


def epic_notes(record):
    brief = record.get("brief") or ()
    return {"speed": record.get("speed"),
            "walks": record.get("walks"),
            "errandNotes": [{"text": t, **({"brief": brief[k]} if k < len(brief) and brief[k] else {})}
                            for k, t in enumerate(record.get("notes") or ())]
            + [{"text": t, "hidden": True} for t in record.get("hidden") or ()],
            "campLater": [{"text": e["text"], "wall": {"kind": e["wall"], **({"offer": e["offer"]} if e.get("offer") else {}),
                                                       **({"prof": e["prof"]} if e.get("prof") else {})}}
                          for e in record.get("later") or () if e.get("wall") != "quest"]}


CODE_KIND = {code: kind for kind, code in EPIC_CODE.items()}
PAGE_FROM = CARD + PAGE_DRAWN + (("loop", "loop"), ("bosses", "bosses"), ("qmobs", "qmobs"), ("mi", "mobs"),
                                 ("wi", "within"), ("cy", "carry"))


def page_step(e):
    kind, ids = CODE_KIND.get(e["k"]), list(e.get("ids") or ())
    out = {"kind": kind, "quest": ids[0] if ids else None, "text": e.get("text", ""), "inst": e.get("inst"),
           "at": e.get("at"), **({"quests": ids} if kind == "dungeon" else {})}
    out.update((src, e[key]) for key, src in PAGE_FROM if e.get(key) is not None)
    if kind == "objective" and e.get("lv"):
        out["levels"] = e["lv"]
    return out


QUEST_TEXT = datafiles.data_path("questtext.json")
TEXT_CODES = ("P", "O", "T")


def quest_texts(steps, data=None):
    if data is None:
        data = datafiles.load(QUEST_TEXT, {}).get("quests") or {}
    out, seen = [], set()
    for st in steps:
        if st.get("k") not in TEXT_CODES:
            continue
        for qid in st.get("ids") or ():
            rec = data.get(str(qid)) or {}
            if qid in seen or not (rec.get("text") or rec.get("todo")):
                continue
            seen.add(qid)
            out.append([int(qid), rec.get("text") or "", rec.get("todo") or ""])
    return out or None


def page_form(data):
    epic = data.get("epic")
    if not epic:
        return {"version": data.get("version"), "epic": epic}
    legs = step_legs(epic["steps"], legs_start(epic))
    return {"version": data.get("version"),
            "epic": {**{k: v for k, v in epic.items() if k not in ("steps", "qt")},
                     "steps": [{**{k: s[k] for k in PAGE_STEP if k in s}, **({"lg": lg} if lg else {})}
                               for s, lg in zip(epic["steps"], legs)]}}


def with_pages(form):
    epic = form.get("epic")
    if not epic:
        return form
    drawn = {k for k, _ in PAGE_DRAWN}
    return {**form, "epic": {**epic, "steps": [{k: v for k, v in s.items() if k not in drawn} for s in epic["steps"]],
                             "pages": [page_step(s) for s in epic["steps"]]}}


def closing(epic, by):
    game = by == "game"
    closed = epic.get("closed")
    if closed:
        return ({**epic, "closed": {**closed, "game": True}}, False) if game and not closed.get("game") else (None, False)
    if game and (epic.get("opened") or {}).get("game"):
        return None, False
    kept = {k: v for k, v in epic.items() if k != "opened"}
    return {**kept, "closed": {"by": by, "at": int(time.time()), "game": game}}, True


def finished(epic):
    if epic.get("steps"):
        return epic
    kept = {k: v for k, v in epic.items() if k != "opened"}
    return {**kept, "closed": {"by": "done", "at": int(time.time()), "game": True}}


def opening(epic, by):
    kept = {k: v for k, v in epic.items() if k != "closed"}
    return {**kept, "opened": {"at": int(time.time()), "game": by == "page" and bool(epic["closed"].get("game"))}}


def saved_id(char, key):
    return f"{char_key(char)}|{key}"


def saved_brief(epic):
    return {"id": saved_id(epic.get("char"), epic["key"]),
            **{k: epic[k] for k in SAVED_BRIEF if epic.get(k) is not None}}


def same_state(a, b):
    if not a or not b:
        return False
    plain = lambda s: json.loads(json.dumps(s, sort_keys=True))
    return plain(a) == plain(b)


def saved_file(folder, sid):
    return os.path.join(folder, hashlib.sha1(sid.encode("utf-8")).hexdigest()[:20] + ".json")


class Shared:
    def __init__(self, addons_dir, state_path=None):
        self.addons_dir = addons_dir
        self.state_path = state_path
        self.lock = threading.Lock()
        self.data = None
        self.working = None
        self.working_start = False
        self.asks = 0
        self.progress = None
        self.planning = None
        self.stretching = {}
        self.routing = {}
        self.failed = None
        self.noted = None
        self.broke = None
        self.plans = {}
        self.history = {}
        self.loaded = None
        self.side_loaded = set()
        self.run_start = None
        self.stops = {}
        self.top = 0
        self.switched = None
        self.aside = None
        self.profs = []
        self.saved = {}
        self.saved_bodies = {}
        self.joint_bodies = {}
        self.joints_ended = set()
        self.sync_record = None
        self.find_ground = None
        self.find_danger = None
        self.find_covered = None
        self.find_indoor = None
        self.find_sides = None
        self.find_mend = None
        self.find_height = None
        self.find_place = None
        self.quiet = {}
        self.watch = {}
        self.stars = {}
        self.killers = {}
        self.legacy = []
        self.nodes = {}
        self.services = []
        self.rewards = None
        self.next = None
        self.towns = None
        self.places = None
        self.roles = None
        self.rock = None
        self.notices = None
        self.group = None
        self.offer = None
        self.group_offer = None
        self.group_join = None
        self.group_plan = None
        self.addon = None
        self.prices = None
        self.find_rewards = None
        self.find_ends = None
        self.find_passing = None
        self.find_spawns = None
        self.load()

    def path(self):
        folder = addon_folder(self.addons_dir)
        return folder and os.path.join(folder, FILE)

    def load(self):
        if not self.state_path:
            return
        saved = store.load_json(self.state_path, {})
        self.plans = saved.get("plans") or {}
        self.history = {int(v): p for v, p in (saved.get("history") or {}).items()}
        self.run_start = saved.get("run_start")
        self.top = int(saved.get("top") or 0)
        self.aside = saved.get("aside") or None
        self.profs = saved.get("profs") or []
        self.nodes = saved.get("nodes") or {}
        self.saved = saved.get("saved") or {}
        held = [(saved.get("data") or {}).get("epic"), (((saved.get("aside") or {}).get("data")) or {}).get("epic"),
                *self.profs]
        fresh = [e for e in held if e and e.get("key") and saved_id(e.get("char"), e["key"]) not in self.saved]
        for epic in fresh:
            self.keep_saved(epic)
        if fresh:
            self.save_state()
        data, path = saved.get("data"), self.path()
        if not data or not path or not os.path.exists(path):
            return
        with open(path, encoding="utf-8") as f:
            m = re.search(r"version = (\d+)", f.read(4096))
        if m and int(m.group(1)) == int(data.get("version") or 0):
            self.data = data
            self.history.setdefault(int(data["version"]), page_form(data))

    def write(self, data):
        with self.lock:
            return self.write_locked(data)

    def write_locked(self, data, **record):
        path = self.path()
        if not path:
            return False
        write_in_place(path, self.table_text(data, record.get("profs")))
        for name, value in record.items():
            setattr(self, name, value)
        self.data = data
        self.top = max(self.top, int(data["version"]))
        self.keep_history(data)
        if "plans" in record and data.get("epic"):
            self.keep_saved(data["epic"])
        self.save_state()
        return True

    def keep_history(self, data):
        self.history[int(data["version"])] = page_form(data)
        for v in sorted(self.history)[:-HISTORY]:
            if v != self.loaded and v not in self.side_loaded:
                del self.history[v]

    def write_profs(self, profs, written=0):
        path = self.path()
        if not path:
            return False
        write_in_place(path, self.table_text(self.data, profs))
        self.profs = profs
        self.top = max(self.top, int(written or 0))
        self.save_state()
        return True

    def save_state(self):
        if self.state_path:
            store.save_json(self.state_path, {"data": self.data, "plans": self.plans, "run_start": self.run_start,
                                              "top": self.top, "history": {str(v): p for v, p in self.history.items()},
                                              "aside": self.aside, "profs": self.profs, "nodes": self.nodes,
                                              "saved": self.saved})

    def saved_folder(self):
        return self.state_path and os.path.join(os.path.dirname(self.state_path), SAVED_DIR)

    def keep_saved(self, epic):
        brief = saved_brief(epic)
        folder = self.saved_folder()
        if folder:
            store.save_json(saved_file(folder, brief["id"]), epic, indent=None)
        else:
            self.saved_bodies[brief["id"]] = epic
        self.saved = {**self.saved, brief["id"]: brief}

    def saved_plan(self, sid):
        if sid not in self.saved:
            return None
        folder = self.saved_folder()
        return store.load_json(saved_file(folder, sid), None) if folder else self.saved_bodies.get(sid)

    def keep_joint(self, body):
        had = self.joint_body(body["id"])
        if had and had["version"] > body["version"] or body["id"] in self.joints_ended:
            return False
        folder = self.state_path and os.path.join(os.path.dirname(self.state_path), JOINT_DIR)
        if folder:
            store.save_json(os.path.join(folder, f"{body['id']}.json"), body, indent=None)
        self.joint_bodies[body["id"]] = body
        with self.lock:
            epic = (self.data or {}).get("epic") or {}
            sync = epic.get("group") or {}
            if had and sync.get("id") == body["id"] and sync.get("version") == had["version"] \
                    and had["version"] < body["version"] and same_shared_order(had, body):
                self.data = {**self.data, "epic": {**epic, "group": {**groupplan.record(body),
                                                                     "steps": sync.get("steps")}}}
                self.save_state()
                path = self.path()
                if path:
                    write_in_place(path, self.table_text(self.data))
        return True

    def joint_body(self, plan_id):
        if plan_id not in self.joint_bodies and self.state_path and groupplan.PLAN_ID.fullmatch(str(plan_id)):
            path = os.path.join(os.path.dirname(self.state_path), JOINT_DIR, f"{plan_id}.json")
            got = store.load_json(path, None)
            if got is not None:
                self.joint_bodies[plan_id] = got
        return self.joint_bodies.get(plan_id)

    def end_joint(self, plan_id):
        with self.lock:
            self.joints_ended.add(plan_id)
            self.joint_bodies.pop(plan_id, None)
            if self.state_path and groupplan.PLAN_ID.fullmatch(str(plan_id)):
                try:
                    os.remove(os.path.join(os.path.dirname(self.state_path), JOINT_DIR, f"{plan_id}.json"))
                except FileNotFoundError:
                    pass
            epic = (self.data or {}).get("epic") or {}
            if (epic.get("group") or {}).get("id") != plan_id:
                return False
            self.data = {**self.data, "epic": {**epic, "group": None}}
            self.save_state()
            path = self.path()
            if path:
                write_in_place(path, self.table_text(self.data))
            return True

    def sync_path(self):
        return self.state_path and os.path.join(os.path.dirname(self.state_path), JOINT_DIR, SYNC_FILE)

    def keep_sync(self, record):
        path = self.sync_path()
        if path:
            store.save_json(path, record, indent=None)
        else:
            self.sync_record = record

    def kept_sync(self):
        path = self.sync_path()
        return store.load_json(path, None) if path else self.sync_record

    def saved_running(self, brief):
        if self.main_of(brief) and not self.main_of(brief).get("closed"):
            return True
        return any(s.get("key") == brief.get("key") and same_char(s.get("char"), brief.get("char"))
                   and not (s.get("closed") or {}).get("game") for s in self.profs)

    def main_of(self, brief):
        main = (self.data or {}).get("epic") or {}
        same = main.get("key") == brief.get("key") and same_char(main.get("char"), brief.get("char"))
        return main if same else None

    def drop_saved(self, key, char):
        with self.lock:
            sid = saved_id(char, key)
            brief = self.saved.get(sid)
            if not brief or brief.get("key") != key or not same_char(brief.get("char"), char):
                return None
            if self.saved_running(brief):
                return "running"
            self.saved = {k: v for k, v in self.saved.items() if k != sid}
            self.stretching = {k: v for k, v in self.stretching.items() if k != sid}
            folder = self.saved_folder()
            if folder:
                with contextlib.suppress(FileNotFoundError):
                    os.remove(saved_file(folder, sid))
            self.saved_bodies.pop(sid, None)
            profs = [s for s in self.profs if not (s.get("key") == brief["key"] and same_char(s.get("char"), char))]
            if len(profs) != len(self.profs):
                self.write_profs(profs)
            if self.main_of(brief):
                self.write_locked({**self.data, "epic": None})
            self.save_state()
            return "gone"

    def set_quiet(self, quiet):
        return self.set_part("quiet", quiet or {}, quiet_line)

    def set_watch(self, watch):
        return self.set_part("watch", watch or {}, watch_line)

    def set_stars(self, stars):
        return self.set_part("stars", stars or {}, stars_line)

    def set_killers(self, killers):
        return self.set_part("killers", killers, killers_line)

    def set_legacy(self, ids):
        return self.set_part("legacy", list(ids or ()), legacy_line)

    def set_nodes(self, nodes):
        wrote = self.set_part("nodes", dict(nodes or {}), nodes_line)
        if wrote:
            with self.lock:
                self.save_state()
        return wrote

    def set_services(self, names):
        return self.set_part("services", list(names or ()), services_line)

    def set_towns(self, towns):
        return self.set_part("towns", towns if towns and towns.get("list") else None, towns_line)

    def set_places(self, places):
        return self.set_part("places", places or None, places_line)

    def set_roles(self, roles):
        return self.set_part("roles", roles or None, roles_line)

    def set_addon(self, version):
        return self.set_part("addon", version or None, addon_line)

    def addon_written(self, version):
        line = addon_line(version)
        with self.lock:
            path = self.path()
            if not path or not line:
                return None
            try:
                with open(path, encoding="utf-8") as f:
                    head = f.read(PART_HEAD)
                return os.path.getmtime(path) if line + "\n" in head else None
            except OSError:
                return None

    def set_notices(self, switches):
        return self.set_part("notices", switches or None, notices_line)

    def set_rock(self, maps):
        return self.set_part("rock", sorted(maps) if maps else None, rock_line)

    def set_rewards(self, rewards):
        return self.set_part("rewards", rewards if has_rewards(rewards) else None, rewards_line)

    def set_next(self, nxt):
        return self.set_part("next", nxt if has_next(nxt) else None, next_line)

    def set_prices(self, prices):
        return self.set_part("prices", prices if has_prices(prices) else None, prices_line)

    def set_group(self, status):
        return self.set_part("group", status or None, self.group_of)

    def group_of(self, status):
        return group_line(status, self.group_offer, self.group_join, self.group_plan)

    def set_group_offer(self, offer):
        self.group_offer = offer
        return self.set_part("group", self.group, self.group_of)

    def set_group_join(self, join):
        self.group_join = join
        return self.set_part("group", self.group, self.group_of)

    def set_group_plan(self, plan):
        self.group_plan = plan
        return self.set_part("group", self.group, self.group_of)

    def set_offer(self, offer):
        with self.lock:
            if offer == self.offer:
                return False
            self.offer = offer
            path = self.path()
            if not path or self.data is None:
                return False
            write_in_place(path, self.table_text(self.data))
            return True

    def set_part(self, name, value, line_of):
        with self.lock:
            setattr(self, name, value)
            path = self.path()
            if not path:
                return False
            head = ""
            if os.path.exists(path):
                with open(path, encoding="utf-8") as f:
                    head = f.read() if name in TAIL_PARTS else f.read(PART_HEAD)
            line = line_of(value)
            holds = line + "\n" in head if line else f"\n  {name} = " not in head
            if holds or (self.data is None and PLAN_LINE.search(head)):
                return False
            write_in_place(path, self.table_text(self.data))
            return True

    def table_text(self, data, profs=None):
        epic = (data or {}).get("epic") or {}
        if epic.get("steps"):
            dress_steps(epic["steps"], self.find_spawns, legs_start(epic))
        return render(data, self.quiet, self.watch, self.stars, self.legacy, self.services, self.rewards, self.next,
                      self.towns, self.places, self.roles, self.profs if profs is None else profs, self.nodes, self.rock,
                      self.prices, self.group, self.offer, self.group_offer, self.addon, self.group_join, self.group_plan,
                      self.notices, self.killers)

    def plan_report(self, key, stage=None, finds=(), picked=None, placed=(), ordered=None, crumbs=None, at=None,
                    rounds=None, tried=None, walked=None, won=None, preview=None):
        if (stage is None and not finds and picked is None and not placed and ordered is None and at is None
                and rounds is None and preview is None):
            return
        with self.lock:
            p = self.planning
            if not p or p["key"] != key or (p.get("till") and (stage == "log" or time.time() > p["till"])):
                p = {"key": key, "stage": None, "finds": []}
            now = {"key": key, "stage": stage or p["stage"], "finds": planreport.first(p["finds"] + list(finds)) if finds else p["finds"]}
            begun = bool(stage) and stage != p["stage"]
            for name, said in (("at", at), ("rounds", rounds)):
                if said is not None or (name in p and not begun):
                    now[name] = p[name] if said is None else said
            if picked is not None or "picked" in p:
                now["picked"], now["crumbs"] = (p["picked"], p.get("crumbs")) if picked is None else (picked, crumbs)
            if placed or "placed" in p:
                now["placed"] = p.get("placed", [])
                now["placed"].extend(placed)
            if ordered is not None or "ordered" in p:
                now["ordered"] = p["ordered"] if ordered is None else ordered
                now["orders"] = p.get("orders", 0) + (ordered is not None)
            if "placed" not in now and "ordered" not in now and (preview is not None or "preview" in p):
                previous = p["preview"][0] if "preview" in p else {}
                if preview is None and picked is not None:
                    preview = ({i: previous[i] for i in picked if i in previous}, ())
                groups, path = p["preview"] if preview is None else preview
                now["preview"] = (previous if groups is None else groups, path)
                now["revision"] = p.get("revision", 0) + (preview is not None and groups is not None)
            self.planning = now

    def plan_done(self, key, now=None):
        with self.lock:
            if self.planning and self.planning["key"] == key:
                self.planning = {**self.planning, "till": (now or time.time()) + PLANNING_KEEP}

    def progress_now(self, now=None, ways_from=None, steps_from=None, quests=False, order=False):
        g, p = self.progress, self.planning
        if g and "ways" in g:
            ways = g["ways"]
            g = {k: v for k, v in g.items() if k != "ways"}
            g["found"] = len(ways)
            if ways_from is not None:
                g["ways"] = ways[ways_from:]
        if p and p.get("till") and (now or time.time()) > p["till"]:
            p = None
        if not p or (g and g["key"] != p["key"]):
            return g
        out = {**(g or {"key": p["key"]}), "stage": planreport.stage_of(p["stage"]), "finds": p["finds"]}
        if out["stage"] != p["stage"]:
            out["phase"] = p["stage"]
        if p.get("at"):
            node, k, n = p["at"]
            step = placed_step(node)
            out["at"] = {"k": k, "n": n, **({"step": step} if step else {})}
        if p.get("rounds"):
            out["rounds"] = {"n": p["rounds"][0], "of": p["rounds"][1]}
        picked, placed, ordered = p.get("picked"), p.get("placed"), p.get("ordered")
        if picked is not None:
            out["picked"] = len(picked)
            if quests:
                out["quests"] = [picked_quest(q, picked, p.get("crumbs")) for q in list(picked.values())]
        if "preview" in p:
            groups, path = p["preview"]
            out["preview"] = p["revision"]
            out["comparing"] = len(groups)
            if quests:
                out["candidates"] = [dict(step, q=qid) for qid, nodes in groups.items()
                                     for node in nodes if (step := placed_step(node))]
            if path:
                out["tour"] = path
        if placed:
            out["placed"] = n = len(placed)
            if steps_from is not None:
                out["steps"] = [s for s in map(placed_step, placed[steps_from:n]) if s]
        if ordered is not None:
            out["ordered"] = p["orders"]
            if order:
                out["order"] = [s for s in map(placed_step, list(ordered)) if s]
        return out

    def route_report(self, ask, stage=None, finds=(), picked=None, placed=(), ordered=None, crumbs=None, at=None,
                     rounds=None, tried=None, walked=None, won=None):
        if tried is None and walked is None and won is None:
            return
        with self.lock:
            r = self.routing.get(ask)
            if r is None:
                now = time.time()
                for old in [k for k, v in self.routing.items() if v["till"] and now > v["till"]]:
                    del self.routing[old]
                while len(self.routing) >= ROUTES_KEPT:
                    del self.routing[next(iter(self.routing))]
                r = self.routing[ask] = {"tried": [], "tries": 0, "walked": [], "won": None, "till": None}
            if tried is not None:
                r["tried"], r["tries"] = tried, r["tries"] + 1
            if walked is not None:
                r["walked"].append(walked)
            if won is not None:
                r["won"] = won

    def route_done(self, ask, now=None):
        with self.lock:
            if ask in self.routing:
                self.routing[ask]["till"] = (now or time.time()) + ROUTE_KEEP

    def route_progress(self, ask, walks_from=0, tried=False, now=None):
        with self.lock:
            r = self.routing.get(ask)
            if r is None or (r["till"] and (now or time.time()) > r["till"]):
                return None
            plans, walked, won, done = r["tried"], r["walked"], r["won"], bool(r["till"])
            out = {"tries": r["tries"], "walked": len(walked), "done": done}
        keys = list(dict.fromkeys(walk_key(w) for p in plans for w in p.get("walks") or ()))
        place = {k: n for n, k in enumerate(keys)}
        out["won"] = next((n for n, p in enumerate(plans) if p is won), None)
        if tried:
            out["tried"] = [tried_route(p, place) for p in plans]
            out["ends"] = [walk_ends(n, k) for n, k in enumerate(keys)]
        out["walks"] = [walk_drawn(place[walk_key(w)], w, pts) for w, pts in walked[max(0, walks_from):out["walked"]]
                        if walk_key(w) in place]
        return out

    def next_version(self):
        return max(int(time.time()), int((self.data or {}).get("version") or 0) + 1, self.top + 1)

    def ways_of(self, steps, find_way, find_route, meta=None, progress=None):
        m = meta or {}
        start, indoors = (m.get("from"), m.get("fromIndoors")) if m.get("from") else (m.get("anchor"), m.get("anchorIndoors"))
        return epic_steps(steps, find_way, find_route, tuple(start) if start else None, self.find_ground,
                          find_danger=self.find_danger, find_covered=self.find_covered, find_height=self.find_height,
                          progress=progress, failed=self.failed, find_indoor=self.find_indoor,
                          indoors=indoors if start else None, noted=self.noted, find_sides=self.find_sides,
                          find_mend=self.find_mend)

    def write_epic(self, key, steps, find_way, meta=None, find_route=None, since=None, still=None, ask=None):
        since = self.stops.get(key, 0) if since is None else since
        with self.lock:
            if ask is None:
                self.asks += 1
                ask = self.asks
            if self.asks == ask:
                self.working, self.working_start = key, bool((meta or {}).get("start"))
                self.progress = {"key": key, "done": 0, "of": len(steps), "unbuilt": 0, "since": round(time.time())}
                p = self.planning if self.planning and self.planning["key"] == key else {"finds": []}
                self.planning = {"key": key, "stage": "ways", "finds": p["finds"],
                                 **{k: p[k] for k in ("ordered", "orders") if k in p}}
        counted = {"unbuilt": 0}

        drawn = []

        def going(done, of, unbuilt, made):
            with self.lock:
                if self.stops.get(key, 0) != since or self.asks != ask:
                    raise CalledOff(key)
                counted["unbuilt"] = unbuilt
                drawn.extend(drawn_way(e) for e in made[len(drawn):])
                now = planreport.way_now(steps[done], done) if done < len(steps) else None
                self.progress = {**(self.progress or {}), "key": key, "done": done, "of": of, "unbuilt": unbuilt, "now": now,
                                 "ways": list(drawn)}
        try:
            if self.find_rewards:
                steps = [{**st, "rw": rw} if rw else st for st, rw in zip(steps, self.find_rewards(steps))]
            ends = None
            try:
                ends = self.find_ends(steps) if self.find_ends else None
            except Exception:
                if self.failed:
                    self.failed()
            steps = self.ways_of(steps, find_way, find_route, meta, progress=going)
            steps = steps + [dict(s) for s in (meta or {}).get("after") or ()]
            places = None
            try:
                places = step_places(steps, self.find_place)
                if self.find_passing and not (meta or {}).get("side"):
                    self.find_passing(steps, (meta or {}).get("anchor"))
            except Exception:
                if self.failed:
                    self.failed()
            with self.lock:
                if self.stops.get(key, 0) != since or self.asks != ask or (still and not still()):
                    return False
                meta = meta or {}
                start = bool(meta.get("start"))
                mine, _ = self.epic_of(key, meta.get("char"))
                if mine and mine.get("closed") and not start:
                    return False
                fewer = meta.get("fewer")
                if fewer is not None and counted["unbuilt"] >= fewer:
                    return False
                plan = 1 if start else int(self.plans.get(key) or 0) + 1
                version = self.next_version()
                epic = {"key": key, "name": meta.get("name"), "plan": plan, "char": meta.get("char"), "anchor": meta.get("anchor"),
                        "anchorIndoors": meta.get("anchorIndoors") if meta.get("anchor") else None,
                        "mode": meta.get("mode"), "rating": meta.get("rating"), "reasons": meta.get("reasons"), "written": version,
                        "fresh": meta.get("fresh"),
                        "questLevels": meta.get("questLevels") or None,
                        "questColours": meta.get("questColours") or None,
                        "dungeonsOut": meta.get("dungeonsOut") or None,
                        "craft": meta.get("craft") or None,
                        "maybe": meta.get("maybe") or None,
                        "next": meta.get("next") or None,
                        "reach": round(meta["reach"]) if meta.get("reach") is not None else None,
                        "notes": meta.get("notes") or None, "brief": meta.get("brief") or None,
                        "hidden": meta.get("hidden") or None,
                        "materials": meta.get("materials") or None, "route": meta.get("route") or None,
                        "against": meta.get("against"),
                        "missing": meta.get("missing") or None,
                        "skillShort": meta.get("skillShort") or None,
                        "skips": meta.get("skips") or None,
                        "walks": meta.get("walks") or None,
                        "later": meta.get("later") or None,
                        "speed": speed_note(meta.get("speed"), steps, meta.get("reaches")),
                        "reaches": meta.get("reaches") or None, "ahead": meta.get("ahead") or None,
                        "shares": meta.get("shares") or None, "stretchEnds": meta.get("stretchEnds") or None,
                        "parked": meta.get("parked") or None,
                        "asked": meta.get("asked") or None,
                        "unbuilt": counted["unbuilt"] or None,
                        "ends": ends or None,
                        "places": places,
                        "qt": quest_texts(steps),
                        "group": {**meta["group"], "steps": [e["sid"] for e in steps if e.get("sid")]}
                        if meta.get("group") and meta["group"]["id"] not in self.joints_ended else None,
                        "steps": steps}
                if meta.get("side"):
                    return self.put_side(finished({**epic, **meta["side"],
                                                   "start": version if start else (mine or {}).get("start")}))
                before = self.data
                aside = self.aside_after(meta.get("aside"), key) if start else self.aside
                return self.write_locked(
                    {"version": version, "epic": epic}, plans={**self.plans, key: plan},
                    run_start=version if start else self.run_start, aside=aside, profs=self.profs_without(epic),
                    switched={"from": before, "to": version} if meta.get("switched") and (before or {}).get("epic") else None)
        except CalledOff:
            return False
        except Exception:
            with self.lock:
                if self.asks == ask:
                    self.top = self.next_version()
                    self.broke = {"key": key, "at": self.top}
            raise
        finally:
            with self.lock:
                if self.asks == ask:
                    self.working, self.working_start, self.progress = None, False, None
                    if self.planning and self.planning["key"] == key:
                        self.planning = None

    def stretch_home(self, key, char, start):
        main = (self.data or {}).get("epic") or {}
        if main.get("key") == key and same_char(main.get("char"), char):
            return (main, True) if same_state(main.get("ahead"), start) else (None, None)
        kept = self.saved_plan(saved_id(char, key))
        return (kept, False) if kept and same_state(kept.get("ahead"), start) else (None, None)

    def extend_epic(self, key, char, start, steps, find_way, find_route=None, reaches=None, ahead=None, later=None,
                    ends=None, speed=None):
        with self.lock:
            epic, _ = self.stretch_home(key, char, start)
            if not epic:
                return False
            have = list(epic.get("steps") or ())
        last = next(((s["inst"], *s["at"][:3]) for s in reversed(have) if s.get("at") and s.get("inst") is not None),
                    None)
        if self.find_rewards:
            steps = [{**st, "rw": rw} if rw else st for st, rw in zip(steps, self.find_rewards(steps))]
        new = epic_steps(steps, find_way, find_route, last, self.find_ground, ahead=max(0, WAYS_AHEAD - len(have)),
                         find_danger=self.find_danger, find_covered=self.find_covered, find_height=self.find_height,
                         failed=self.failed, find_indoor=self.find_indoor, noted=self.noted, find_sides=self.find_sides,
                         find_mend=self.find_mend)
        while True:
            whole = [dict(s) for s in have] + new
            places = None
            try:
                places = step_places(whole, self.find_place)
                if self.find_passing:
                    self.find_passing(whole, legs_start(epic))
            except Exception:
                if self.failed:
                    self.failed()
            with self.lock:
                now, main = self.stretch_home(key, char, start)
                if not now:
                    return False
                if list(now.get("steps") or ()) != have:
                    have = list(now.get("steps") or ())
                    continue
                version = self.next_version()
                plan = int((self.plans.get(key) if main else None) or now.get("plan") or 0) + 1
                taken, said, held = {i for s in whole for i in s.get("ids") or ()}, set(), []
                for x in (now.get("later") or []) + list(later or ()):
                    name = x.get("id") or x.get("text")
                    if x.get("id") not in taken and name not in said:
                        said.add(name)
                        held.append(x)
                out = {**now, "plan": plan, "written": version, "steps": whole, "places": places,
                       "qt": (now.get("qt") or []) + [q for q in quest_texts(new) or () if q[0] not in
                                                      {x[0] for x in now.get("qt") or ()}] or None,
                       "reaches": reaches, "ahead": ahead, "later": held or None,
                       "shares": (ahead or {}).get("shares") or now.get("shares"),
                       "speed": speed_note(speed or now.get("speed"), whole, reaches),
                       "stretchEnds": {**(now.get("stretchEnds") or {}), **(ends or {})} or None,
                       "fresh": None, "rating": "minor", "reasons": None, "against": None}
                if not main:
                    self.top = max(self.top, version)
                    self.keep_saved(out)
                    self.save_state()
                    return version
                if not self.write_locked({**(self.data or {}), "version": version, "epic": out},
                                         plans={**self.plans, key: plan}):
                    return False
                return version

    def stretch_said(self, key, char, to=None, end=None, at=None, by=None):
        sid = saved_id(char, key)
        with self.lock:
            rest = {k: v for k, v in self.stretching.items() if k != sid}
            if to is not None:
                self.stretching = {**rest, sid: {"key": key, "char": char, "to": to, "end": end, "at": at, "by": by}}
            elif (self.stretching.get(sid) or {}).get("by") == by:
                self.stretching = rest

    def ends_in(self, key, char, start):
        with self.lock:
            return self.stretch_home(key, char, start)[0] is not None

    def stretching_now(self):
        epic = (self.data or {}).get("epic") or {}
        return self.stretching.get(saved_id(epic.get("char"), epic["key"])) if epic.get("key") else None

    def start_epic(self, key, steps, find_way, meta=None, find_route=None, still=None):
        start = bool((meta or {}).get("start"))
        with self.lock:
            if self.working and (not start or (meta or {}).get("side")):
                return False
            self.asks += 1
            ask = self.asks
            self.working, self.working_start = key, start
            since = self.stops.get(key, 0)
        start_thread("plan writer", self.write_epic, (key, steps, find_way, meta, find_route, since, still, ask))
        return True

    def switch_back(self, key, mode, loaded):
        with self.lock:
            sw = self.switched
            before = (sw or {}).get("from") or {}
            epic = before.get("epic") or {}
            if (not sw or (self.data or {}).get("version") != sw["to"] or loaded == sw["to"] or epic.get("key") != key
                    or (epic.get("mode") or "any") != mode):
                return False
            return self.write_locked(before, switched=None, history={v: p for v, p in self.history.items() if v != sw["to"]},
                                     plans={**self.plans, key: epic.get("plan") or self.plans.get(key)})

    def epic_of(self, key, char=None):
        epic = (self.data or {}).get("epic")
        if key and epic and epic.get("key") == key:
            return epic, None
        for at, side in enumerate(self.profs):
            if key and side.get("key") == key and (char is None or same_char(side.get("char"), char)):
                return side, at
        return None, None

    def main_epic(self):
        return (self.data or {}).get("epic") or {}

    def epic_now(self):
        with self.lock:
            return self.working, self.main_epic()

    def written(self, version):
        if not version:
            return None
        v, data = int(version), self.data or {}
        if v == data.get("version"):
            return data.get("epic")
        side = next((s for s in self.profs if s.get("written") == v), None)
        return side or (self.history.get(v) or {}).get("epic")

    def put_epic(self, at, epic, **record):
        if at is None:
            return self.write_locked({**(self.data or {}), "epic": epic}, **record)
        profs = list(self.profs)
        profs[at] = epic
        return self.write_profs(profs)

    def put_side(self, epic):
        if self.side_in_way(epic.get("char"), epic["key"]):
            return False
        at = next((i for i, s in enumerate(self.profs)
                   if s.get("key") == epic["key"] and same_char(s.get("char"), epic.get("char"))), None)
        profs = list(self.profs)
        if at is None:
            profs.append(epic)
        else:
            profs[at] = epic
        if not self.write_profs(profs, epic["written"]):
            return False
        self.plans = {**self.plans, epic["key"]: epic["plan"]}
        self.keep_history({"version": epic["written"], "epic": epic})
        self.keep_saved(epic)
        self.save_state()
        return True

    def side_in_way(self, char, key):
        running = [s for s in self.profs if same_char(s.get("char"), char) and not s.get("closed")]
        if len(running) < SIDE_MOST or any(s.get("key") == key for s in running):
            return []
        return [s.get("name") for s in running]

    def side_room(self, char, key):
        with self.lock:
            way = self.side_in_way(char, key)
            return not way, way

    def close_epic(self, key=None, by="page", char=None):
        with self.lock:
            key = key or ((self.data or {}).get("epic") or {}).get("key")
            mine, at = self.epic_of(key, char)
            if not key or (not mine and self.working != key):
                return False
            if not mine:
                self.stops[key] = self.stops.get(key, 0) + 1
                return True
            epic, stops = closing(mine, by)
            if epic is None:
                return False
            if stops:
                self.stops[key] = self.stops.get(key, 0) + 1
            return self.put_epic(at, epic, **({"switched": None} if stops and at is None else {}))

    def open_epic(self, key, by="page", char=None):
        with self.lock:
            epic, at = self.epic_of(key, char)
            if not epic or not epic.get("closed"):
                return False
            if at is not None and self.side_in_way(epic.get("char"), key):
                return False
            return self.put_epic(at, opening(epic, by))

    def set_pick(self, key, item, way, char=None):
        with self.lock:
            epic, at = self.epic_of(key, char)
            craft = (epic or {}).get("craft") or {}
            picks = dict(craft.get("picks") or {})
            if not craft or picks.get(str(item)) == way:
                return False
            picks[str(item)] = way
            return self.put_epic(at, {**epic, "craft": {**craft, "picks": picks}})

    def back(self):
        with self.lock:
            aside = self.aside
            if not aside:
                return False
            return self.put_back(aside["data"]["epic"], None, parked=aside.get("parked") or None)

    def put_back(self, kept, aside, **change):
        now = ((self.data or {}).get("epic") or {}).get("key")
        if now:
            self.stops[now] = self.stops.get(now, 0) + 1
        version = self.next_version()
        epic = {k: v for k, v in kept.items() if k not in ("closed", "opened")}
        epic.update(written=version, fresh=True, **change)
        return self.write_locked({"version": version, "epic": epic}, run_start=version, aside=aside, switched=None,
                                 plans={**self.plans, epic["key"]: epic.get("plan") or 1}, profs=self.profs_without(epic))

    def aside_after(self, aside, key):
        was = (self.data or {}).get("epic") or {}
        if aside == "keep":
            return self.aside
        if isinstance(aside, dict) and was.get("key") and was.get("key") != key:
            return {"data": self.data, "parked": aside.get("parked") or []}
        return None

    def profs_without(self, epic):
        return [s for s in self.profs if s.get("key") != epic["key"] or not same_char(s.get("char"), epic.get("char"))]

    def open_saved(self, key, char, aside=None):
        sid = saved_id(char, key)
        brief = self.saved.get(sid)
        if not brief or brief.get("key") != key or not same_char(brief.get("char"), char):
            return None
        mine, at = self.epic_of(key, char)
        if mine is not None and same_char(mine.get("char"), char):
            return True if not mine.get("closed") else self.open_epic(key, "page", char)
        kept = self.saved_plan(sid)
        if not kept:
            return None
        with self.lock:
            if kept.get("line") is None:
                return self.put_back(kept, self.aside_after(aside, key))
            version = self.next_version()
            epic = {k: v for k, v in kept.items() if k not in ("closed", "opened")}
            return self.put_side({**epic, "written": version, "start": version, "fresh": True})

    def game_guide(self, key, running, char=None, version=None):
        if version is not None and self.earlier_run(key, char, version):
            return False
        if not running:
            return self.close_epic(key, by="game", char=char)
        with self.lock:
            epic, at = self.epic_of(key, char)
            if not epic:
                return False
            if (epic.get("closed") or {}).get("game"):
                return self.put_epic(at, opening(epic, "game"))
            opened = epic.get("opened") or {}
            if not opened.get("game"):
                return False
            return self.put_epic(at, {**epic, "opened": {**opened, "game": False}})

    def earlier_run(self, key, char, version):
        epic, at = self.epic_of(key, char)
        began = self.run_start if at is None else (epic or {}).get("start")
        return bool(epic) and began is not None and int(version) < int(began)

    def brief(self):
        d = self.data or {}
        epic = d.get("epic") or {}
        return {"version": d.get("version"), "working": self.working, "key": epic.get("key"), "name": epic.get("name"),
                "stretching": self.stretching_now(),
                "plan": epic.get("plan"), "char": epic.get("char"), "anchor": epic.get("anchor"),
                "anchorIndoors": epic.get("anchorIndoors"), "mode": epic.get("mode"),
                "questLevels": epic.get("questLevels"), "questColours": epic.get("questColours"),
                "dungeonsOut": epic.get("dungeonsOut"),
                "rating": epic.get("rating"), "reasons": epic.get("reasons"), "against": epic.get("against"),
                "written": epic.get("written"), "fresh": epic.get("fresh"), "start": self.run_start, "unbuilt": epic.get("unbuilt"), "progress": self.progress_now(),
                "closed": epic.get("closed"), "opened": epic.get("opened"), "broke": self.broke,
                "group": {k: v for k, v in epic["group"].items() if k != "steps"} if epic.get("group") else None,
                "left": len(epic.get("steps") or ()),
                "asked": epic.get("asked"),
                "aside": self.aside_brief(),
                "profs": [{k: s.get(k) for k in SIDE_BRIEF} for s in self.profs]}

    def aside_brief(self):
        epic = ((self.aside or {}).get("data") or {}).get("epic") or {}
        return {**{k: epic.get(k) for k in ("key", "name", "char", "anchor", "anchorIndoors", "mode", "questLevels",
                                            "questColours", "dungeonsOut")},
                "left": len(epic.get("steps") or ())} if epic.get("key") else None

    def snapshot(self, version=None):
        last = version and int(version) == (self.data or {}).get("version")
        form = self.history.get(int(version)) if version and not last else None
        return {**with_pages(form or page_form(self.data or {})), "working": self.working, "progress": self.progress_now(),
                "stretching": self.stretching_now(),
                "towns": self.towns, "profs": [page_form({"version": s.get("written"), "epic": s})["epic"] for s in self.profs]}

    def ensure(self):
        with self.lock:
            path = self.path()
            if path and not os.path.exists(path):
                write_in_place(path, render(None))
