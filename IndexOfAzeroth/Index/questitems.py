# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import os

import datafiles
from facts import faction_bit
from mapzones import world_pos
from plansteps import BUY_WORD

ROOT = os.path.dirname(os.path.abspath(__file__))
GET_FIRST = "get"
GROUP = "items"
ANY = "any"
FRIEND_MASK = 6
DEPTH = 4
FISH = "fish"

SKIPS = {
    "from the giver": "The quest hands the item over when you take it.",
    "earlier quest": "A quest before it in its chain hands the item over or gives it as a reward.",
    "own objective": "The quest collects the item as an objective of its own.",
    "own targets": "The item comes from the mobs or objects the quest's own objectives are about.",
    "in the run": "The quest is done inside a dungeon, and its run gets the item.",
    "dungeon drop": "The item comes only from inside a dungeon, a raid or a battleground.",
    "unplaced": "The sources name where the item comes from but place none of it out in the open world.",
    "unsourced": "No source says where the item comes from.",
}
FAILING = ("unplaced", "unsourced")
BROUGHT = ("from the giver", "earlier quest")
START_WHYS = {
    "rare": "the quest starts from {item}, which drops too rarely to plan round: once in {n} kills at best",
    "rare mob": "the quest starts from {item}, which only a rare mob drops often enough to plan round",
    "unknown": "the quest starts from {item}, and no source says how often it drops",
    "dungeon drop": "the quest starts from {item}, which comes only from inside a dungeon, a raid or a battleground",
    "unplaced": "the quest starts from {item}, and no source places what gives it out in the world",
    "unsourced": "the quest starts from {item}, and no source says where it comes from",
    "pp": "the quest starts from {item}, which a rogue picks from a pocket",
    "m": "the quest starts from {item}, which a profession makes",
    "i": "the quest starts from {item}, which comes inside {container}",
    "fished": "the quest starts from {item}, which is caught by fishing",
}


def shut():
    d = datafiles.load(os.path.join(ROOT, "data", "dungeons.json"), {})
    return {x["instance"] for x in (d.get("dungeons") or []) + (d.get("battlegrounds") or []) if x.get("instance") is not None}


def dungeon_areas():
    d = datafiles.load(os.path.join(ROOT, "data", "dungeons.json"), {})
    return {x["area"] for x in d.get("dungeons") or () if x.get("area")}


def spots_of(index, kind, oid, closed=()):
    rec = (index.npcs if kind == "npc" else index.objects).get(str(oid)) or {}
    out, inside = [], 0
    for area, pts in (rec.get("s") or {}).items():
        map_id = index.geo.area_map.get(str(area))
        inside += sum(1 for x, y in pts if x < 0 or y < 0)
        if map_id is None:
            continue
        for x, y in pts:
            if x < 0 or y < 0:
                continue
            w = world_pos(map_id, x / 100, y / 100)
            if w and w[0] not in closed:
                out.append([map_id, round(x, 1), round(y, 1)])
            elif w:
                inside += 1
    return out, inside


def before(quests, q):
    seen, todo = set(), list((q.get("preAll") or []) + (q.get("preAny") or []) + ([q["parent"]] if q.get("parent") else []))
    while todo:
        p = todo.pop()
        if p in seen or p not in quests:
            continue
        seen.add(p)
        o = quests[p]
        todo += (o.get("preAll") or []) + (o.get("preAny") or []) + ([o["parent"]] if o.get("parent") else [])
    return seen


def hands(q):
    return ({q["item"]} if q.get("item") else set()) | set(q.get("provided") or ())


def rewards(q):
    r = q.get("rewards") or {}
    return {i[0] if isinstance(i, list) else i for i in (r.get("items") or []) + (r.get("choice") or [])}


class Items:
    def __init__(self, index, side, mobs=None, quests=None, professions=None, shores=None):
        self.professions = professions if professions is not None else \
            datafiles.load(os.path.join(ROOT, "data", "professions.json"), {}).get("items") or {}
        self.shores = shores if shores is not None else \
            datafiles.load(os.path.join(ROOT, "data", "fishing_spots.json"), {}).get("areas") or {}
        if mobs is None:
            mobs = datafiles.load(os.path.join(ROOT, "data", "world.json"), {}).get("mobs", {})
        if quests is None:
            import questplan
            quests = questplan.book().quests
        self.index, self.side, self.mobs, self.quests = index, side, mobs, quests
        self.bit, self.closed, self.dungeons = faction_bit(side), shut(), dungeon_areas()

    def name(self, kind, i):
        return ((self.index.npcs if kind == "npc" else self.index.objects).get(str(i)) or {}).get("n")

    def classify(self, q, item, count=None, depth=0):
        rec = self.index.items.get(str(item)) or {}
        full = {**(self.quests.get(q["id"]) or {}), **q}
        for k in ("item", "provided", "itemCounts", "preAll", "preAny", "parent"):
            if not q.get(k) and full.get(k):
                q = {**q, k: full[k]}
        count = count or int((q.get("itemCounts") or {}).get(str(item)) or 1)
        given = hands(q)
        if item in given or set(rec.get("i") or ()) & given:
            return [], "from the giver"
        for p in before(self.quests, q):
            o = self.quests[p]
            if item in hands(o) | rewards(o) or set(rec.get("i") or ()) & hands(o) or p in (rec.get("r") or ()):
                return [], "earlier quest"
        name = rec.get("n")
        targets = q.get("targets") or []
        if name and any(t["kind"] in ("loot", "talk") and t["name"] == name and not t.get(GET_FIRST) for t in targets):
            return [], "own objective"
        if rec.get("pp"):
            return self.pocket(item, name, rec["pp"], count)
        fished = self.fished(item, name, count)
        if name and any(rec.get(k) for k in ("d", "o", "v")):
            got, why = self.found(q, item, rec, count)
            if fished and why in FAILING + ("dungeon drop",):
                return fished, None
            if why not in FAILING or not rec.get("m"):
                return got, why
        if fished:
            return fished, None
        if rec.get("m") and depth < DEPTH:
            out, whys = [], []
            for reagent, n in rec["m"]:
                got, why = self.classify(q, reagent, count * n, depth + 1)
                if why in FAILING:
                    return [], why
                out, whys = out + got, whys + [why] if why else whys
            return out, None if out else whys[0]
        if name and any(rec.get(k) for k in ("d", "o", "v")):
            return self.found(q, item, rec, count)
        return [], "in the run" if q.get("zone") in self.dungeons else "unsourced"

    def fished(self, item, name, count):
        areas = ((self.professions.get(str(item)) or {}).get("loot") or {}).get("fished") or ()
        spots = []
        for a in areas:
            spots += [s for s in self.shores.get(str(a)) or () if s not in spots]
        name = name or (self.professions.get(str(item)) or {}).get("n")
        if not spots or not name:
            return []
        return [{"kind": FISH, "name": name, "count": count, "spots": spots, GET_FIRST: int(item),
                 "text": f"Fish for {f'{count} ' if count > 1 else ''}{name}"}]

    def goods(self):
        if not hasattr(self, "_goods"):
            self._goods = {(v.get("n") or "").lower(): int(i) for i, v in self.professions.items()
                           if v.get("n") and (v.get("made") or (v.get("loot") or {}).get("gathered")
                                              or (v.get("loot") or {}).get("skinned"))}
        return self._goods

    def bought(self, q, auction, bags=()):
        goods, out, npcs = self.goods(), [], None
        for t in q.get("targets") or ():
            item = goods.get((t.get("name") or "").lower()) if t.get("kind") == "loot" and not t.get("inside") else None
            if item is None or item in bags:
                out.append(t)
                continue
            npcs = auction(q) if npcs is None else npcs
            spots = [s for n in npcs for s in spots_of(self.index, "npc", n, self.closed)[0]]
            if not spots:
                out.append(t)
                continue
            count, name = t.get("count") or 1, t["name"]
            out.append({"kind": "talk", "buy": True, "auction": True, "name": name, "count": count, "spots": spots,
                        GET_FIRST: item, "mobs": list(npcs),
                        "names": {str(m): self.name("npc", m) for m in npcs if self.name("npc", m)},
                        "text": f"{BUY_WORD} {f'{count} ' if count > 1 else ''}{name} at the auction house"})
        return {**q, "targets": out} if any(t.get("auction") for t in out) else q

    def pocket(self, item, name, npcs, count):
        spots = [s for n in npcs for s in spots_of(self.index, "npc", n, self.closed)[0]]
        if not spots:
            return [], "dungeon drop"
        who = self.name("npc", npcs[0])
        return [{"kind": "pickpocket", "name": name, "count": count, "spots": spots, GET_FIRST: int(item), "mobs": list(npcs),
                 "text": f"Pick {who}'s pocket for {name}" if len(npcs) == 1 and who else f"Pick pockets for {name}"}], None

    def found(self, q, item, rec, count, keep=None):
        targets = q.get("targets") or []
        sources = self.index.item_sources(item)
        npcs = [int(i) for kind, i in sources if kind == "npc"]
        objects = [int(i) for kind, i in sources if kind == "object"]
        own_mobs = {m for t in targets for m in t.get("mobs") or ()}
        own_objects = {o for t in targets for o in t.get("objects") or ()}
        if targets and set(npcs) <= own_mobs and set(objects) <= own_objects:
            return [], "own targets"
        fights = [m for m in npcs if str(m) in self.mobs and not self.mobs[str(m)][FRIEND_MASK] & self.bit]
        friends = [m for m in npcs if m not in fights]
        sold = {int(i) for i in rec.get("v") or ()}
        if keep:
            fights, friends = [m for m in fights if keep("npc", m)], [m for m in friends if keep("talk", m)]
            objects, sold = [o for o in objects if keep("object", o)], {m for m in sold if keep("talk", m)}
        inside, whose, spots = 0, [], []
        for fights, objects, friends in ((fights, objects, []), ([], [], friends), ([], [], sorted(sold))):
            whose = [("npc", m) for m in fights + friends] + [("object", o) for o in objects]
            spots = []
            for kind, oid in whose:
                got, shut_in = spots_of(self.index, kind, oid, self.closed)
                spots, inside = spots + got, inside + shut_in
            if spots:
                break
        else:
            return [], "in the run" if q.get("zone") in self.dungeons else "dungeon drop" if inside else "unplaced"
        name = rec["n"]
        t = {"name": name, "count": count, "spots": spots, GET_FIRST: int(item)}
        if fights or objects:
            one = len(fights) == 1 and not objects and self.name("npc", fights[0])
            t["kind"] = "kill" if one else "loot"
            if one:
                t["text"] = f"Kill {one} for {f'{count} ' if count > 1 else ''}{name}"
        else:
            buy = all(m in sold for m in friends)
            one = len(friends) == 1 and self.name("npc", friends[0])
            t["kind"], t["buy"] = "talk", buy
            if one:
                t["who"] = one
            t["text"] = f"{BUY_WORD if buy else 'Get'} {f'{count} ' if count > 1 else ''}{name}" + (f" from {one}" if one else "")
        mob_ids = [i for kind, i in whose if kind == "npc"]
        if t["kind"] == "talk":
            t["names"] = {str(m): self.name("npc", m) for m in mob_ids if self.name("npc", m)}
        return [{**t, **({"mobs": mob_ids} if mob_ids else {}), **({"objects": objects} if objects else {})}], None

    def start_way(self, q):
        from itemsources import COUNT_ON
        from layers import RARE_RANKS
        starts = q.get("start") or []
        items = [g for g in starts if g.get("item")]
        if not items or any(g.get("map") is not None for g in starts):
            return None, None
        whys = []
        for g in items:
            item, name = g["item"], g.get("name") or f"item {g['item']}"
            for p in sorted(before(self.quests, q)):
                o = self.quests[p]
                if item in hands(o) | rewards(o):
                    return {"quest": p}, None
            rec = self.index.items.get(str(item)) or {}
            chance = g.get("drops") or {}
            rare = lambda m: (self.mobs.get(str(m)) or [None] * 4)[3] in RARE_RANKS
            sure = {k for k, c in chance.items() if c >= COUNT_ON and not (k.startswith("npc:") and rare(k[4:]))}
            if any(rec.get(k) for k in ("d", "o", "v")):
                bare = {**q, "targets": []}
                placed, why = self.found(bare, item, rec, 1)
                if not placed:
                    whys.append(START_WHYS["dungeon drop" if why == "dungeon drop" else "unplaced"].format(item=name))
                    continue
                sold = {int(i) for i in rec.get("v") or ()}
                got, _ = self.found(bare, item, rec, 1, keep=lambda kind, i: kind == "talk" and i in sold
                                    or f"{'object' if kind == 'object' else 'npc'}:{i}" in sure)
                if got:
                    return got[0], None
                common = [c for k, c in chance.items() if not (k.startswith("npc:") and rare(k[4:]))]
                whys.append(START_WHYS["dungeon drop"].format(item=name) if sure else
                            START_WHYS["rare"].format(item=name, n=f"{round(1 / max(common)):,}") if common and max(common) else
                            START_WHYS["rare mob"].format(item=name) if chance else START_WHYS["unknown"].format(item=name))
                continue
            kinds = [k for k in ("pp", "m", "i") if rec.get(k)]
            if kinds:
                inside = (self.index.items.get(str(rec["i"][0])) or {}).get("n") if kinds[0] == "i" else None
                whys.append(START_WHYS[kinds[0]].format(item=name, container=inside or "another item"))
            elif self.fished(item, name, 1):
                whys.append(START_WHYS["fished"].format(item=name))
            else:
                whys.append(START_WHYS["unsourced"].format(item=name))
        return None, whys[0] if whys else None

    def get_targets(self, q):
        out = []
        for i in q.get("items") or ():
            got, _ = self.classify(q, i)
            out += [t for t in got if not any(o[GET_FIRST] == t[GET_FIRST] for o in out)]
        return grouped(q, out)

    def reasons(self, q):
        return [(i, self.classify(q, i)[1]) for i in q.get("items") or ()]


def grouped(q, targets):
    out, by = [], {}
    for t in targets:
        key = (t["kind"], tuple(t.get("mobs") or ()), tuple(t.get("objects") or ()))
        if key in by:
            by[key].append(t)
        else:
            by[key] = [t]
            out.append(key)
    merged = []
    for key in out:
        ts = by[key]
        if len(ts) == 1:
            merged.append(ts[0])
            continue
        first, names = ts[0], [t["name"] for t in ts]
        listed = ", ".join(names[:-1]) + " and " + names[-1]
        t = {**first, GROUP: [x[GET_FIRST] for x in ts], "count": 1}
        if first["kind"] == "talk":
            who = first.get("who")
            verb, has = (BUY_WORD, "sells") if first.get("buy") else ("Get", "hands over")
            t[ANY] = True
            t["text"] = (f"{verb} what {q['name']} needs from {who}. {who} {has} {listed}." if who else
                         f"{verb} what {q['name']} needs from the nearest NPC who {has} {listed}.")
        else:
            t["text"] = f"Collect {listed}"
        merged.append(t)
    return merged


def get_targets(index, q, side, mobs=None, quests=None):
    return Items(index, side, mobs, quests).get_targets(q)


def got_outside(t):
    return bool(t.get("spots")) and not t.get(GET_FIRST) and not t.get("inside") and not t.get("unsure")


def carried(world, q, in_run):
    out, seen = [], set()
    starts = {g["item"] for g in q.get("start") or () if g.get("item")}
    for i in sorted(hands(q) - starts):
        rec = world.index.items.get(str(i)) or {}
        if rec.get("n"):
            out.append({"item": i, "name": rec["n"], "got": None, "why": "from the giver"})
            seen.add(i)
    for i in q.get("items") or ():
        if i in seen:
            continue
        got, why = world.classify(q, i)
        name = (world.index.items.get(str(i)) or {}).get("n")
        if name and (got or why in BROUGHT):
            out.append({"item": i, "name": name, "got": next((t for t in got if t.get(GET_FIRST) == i), got[0] if got else None),
                        "why": why})
    for t in q.get("targets") or () if in_run else ():
        if t.get("kind") == "loot" and got_outside(t):
            out.append({"item": None, "name": t["name"], "got": t, "why": None})
    return out


def kept_out(t, bags):
    have = [i in bags for i in t.get(GROUP) or [t[GET_FIRST]]]
    return any(have) if t.get(ANY) else all(have)


def adder(index, bags=(), side=None, mobs=None, quests=None, auction=None):
    bags, kept, world, traded = set(bags), {}, Items(index, side, mobs, quests), {}

    def with_gets(q):
        if auction:
            if q["id"] not in traded:
                traded[q["id"]] = world.bought(q, auction, bags)
            q = traded[q["id"]]
        if not q.get("items"):
            return q
        if q["id"] not in kept:
            kept[q["id"]] = world.get_targets(q)
        gets = [t for t in kept[q["id"]] if not kept_out(t, bags)]
        return {**q, "targets": gets + list(q.get("targets") or ())} if gets else q
    return with_gets
