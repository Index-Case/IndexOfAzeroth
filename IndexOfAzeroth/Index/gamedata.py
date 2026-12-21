# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import json
import math
import os
import re
import threading
import time
from collections import namedtuple

import client
import facts
import game
import icons
import mainstores
import moblevels
import store
import storewriter
import talentplan
from itemtips import ItemTips
from serverlog import start_thread
from wordparts import F

ROOT = os.path.dirname(os.path.abspath(__file__))


ICONS = mainstores.path("icons")

ICON_CACHE = mainstores.path("iconcache")


def load_class_spells():
    return store.load_json(os.path.join(ROOT, "data", "classspells.json"), {})


TRAINER_PRICES = os.path.join(ROOT, "data", "trainerprices.json")


def load_trainer_prices():
    return seen_builds(store.load_json(mainstores.standing(TRAINER_PRICES), {}))


def recipe_prices(prices, recipes, build_at=None):
    if build_at is None:
        import clientfiles
        build_at = clientfiles.build_at
    seen = []
    for spell, r in (recipes or {}).items():
        said = (r or {}).get(F) or {}
        if said.get("cost") is not None:
            seen.append((int(spell), said["cost"], said.get("build"), (0,)))
    for t in ((prices or {}).get("professions") or {}).values():
        build = build_at(t.get("at") or 0)
        for s in t.get("services") or ():
            if s.get("spell") and s.get("cost") is not None:
                seen.append((int(s["spell"]), s["cost"], build, (1, t.get("at") or 0)))
    return {spell: {"cost": cost, "build": build} for spell, (cost, build) in newest_seen(seen).items()}


def newest_seen(seen):
    out, best = {}, {}
    for key, price, build, rank in seen:
        k = (game.version_key(build), rank)
        if key not in best or k > best[key]:
            best[key], out[key] = k, (price, build)
    return out


def shipped_class_prices(prices):
    levels, builds = prices.get("levels") or {}, prices.get("builds") or {}
    return {cid: {sid: [(levels.get(cid) or {}).get(sid), copper, (builds.get(cid) or {}).get(sid)]
                  for sid, copper in sorted(costs.items(), key=lambda kv: int(kv[0]))}
            for cid, costs in sorted((prices.get("classes") or {}).items(), key=lambda kv: int(kv[0])) if costs}


def class_sightings(shipped, own):
    seen = [((cid, sid), (level, copper), build, 0)
            for cid, rows in (shipped or {}).items() for sid, (level, copper, build) in rows.items()]
    own = own or {}
    for cid, costs in (own.get("classes") or {}).items():
        for sid, copper in costs.items():
            seen.append(((cid, sid), (((own.get("levels") or {}).get(cid) or {}).get(sid), copper),
                         ((own.get("builds") or {}).get(cid) or {}).get(sid), 1))
    out = {"classes": {}, "levels": {}, "builds": {}}
    for (cid, sid), ((level, copper), build) in newest_seen(seen).items():
        out["classes"].setdefault(cid, {})[sid] = copper
        out["levels"].setdefault(cid, {})[sid] = level
        out["builds"].setdefault(cid, {})[sid] = build
    return out


def seen_builds(prices):
    import clientfiles
    seen = prices.get("seen") or {}
    when = {}
    for npc, spells in (prices.get("trainers") or {}).items():
        at = (seen.get(npc) or {}).get("at") or 0
        for sid in spells:
            when[str(sid)] = max(when.get(str(sid), 0), at)
    for cid, costs in (prices.get("classes") or {}).items():
        mine = prices.setdefault("builds", {}).setdefault(cid, {})
        for sid in costs:
            if sid not in mine:
                mine[sid] = clientfiles.build_at(when.get(sid, 0))
    return prices


_icon_index = {"mtime": None, "names": {}}

_wanted = {"names": None, "lock": threading.Lock()}

INDEX_LOOK = 60
_indexed = {"at": float("-inf"), "tried": set(), "lock": threading.Lock()}
_unmade = set()


def icon_names():
    index_install()
    path = os.path.join(ICONS, "index.json")
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        return {}
    if _icon_index["mtime"] != mtime:
        _icon_index.update(mtime=mtime, names=store.load_json(path, {}).get("names", {}))
    return _icon_index["names"]


def index_install():
    now = time.monotonic()
    if now - _indexed["at"] < INDEX_LOOK or mainstores.in_main(ICONS):
        return
    with _indexed["lock"]:
        if now - _indexed["at"] < INDEX_LOOK:
            return
        _indexed["at"] = now
        try:
            build = game.installed_version()
        except (OSError, ValueError, game.GameNotFound):
            return
        path = os.path.join(ICONS, "index.json")
        was = store.load_json(path, {}) or {}
        if build in _indexed["tried"] or (was.get("build"), was.get("naming")) == (build, icons.NAMING):
            return
        _indexed["tried"].add(build)
        try:
            names = icons.names(build, stored=True)
        except (OSError, ValueError, KeyError):
            return
        store.save_json(path, {"build": build, "naming": icons.NAMING, "names": names}, indent=None)


def make_icon(fid):
    fid = int(fid)
    if fid in _unmade or mainstores.in_main(ICONS):
        return False
    if icons.make(fid, out=ICONS):
        return True
    _unmade.add(fid)
    return False


def note_wanted(name):
    with _wanted["lock"]:
        if mainstores.in_main(ICONS):
            return
        path = os.path.join(ICONS, "wanted.json")
        if _wanted["names"] is None:
            _wanted["names"] = set(store.load_json(path, []))
        if name in _wanted["names"] or len(_wanted["names"]) >= 2000:
            return
        _wanted["names"].add(name)
        os.makedirs(ICONS, exist_ok=True)
        store.save_json(path, sorted(_wanted["names"]), indent=None)


def stored_icon(size, name=None, fid=None):
    names = icon_names()
    fid = fid or names.get(name)
    path = fid and os.path.join(ICONS, str(size), f"{fid}.jpg")
    if path and (os.path.exists(path) or make_icon(fid) and os.path.exists(path)):
        return True, path
    lacked = fid and icons.shipped(fid, size)
    if lacked:
        return True, lacked
    old = (os.path.join(ICON_CACHE, f"f{fid}.jpg") if size == 64 and fid
           else os.path.join(ICON_CACHE if size == 36 else os.path.join(ICON_CACHE, "large"), f"{name}.jpg") if name else None)
    if old and os.path.exists(old):
        return True, old
    note_wanted(name or f"f{fid}")
    q = names.get("inv_misc_questionmark")
    for path in (q and os.path.join(ICONS, str(size), f"{q}.jpg"), os.path.join(ICON_CACHE, "inv_misc_questionmark.jpg")):
        if path and os.path.exists(path):
            return False, path
    return False, None


BUILD_CACHE = os.path.join(ROOT, "data", "buildcache")

ITEM_TIPS = ItemTips()
SPELL_TIPS = ItemTips("spell")


_tables = {}


def client_table(name, key):
    path = os.path.join(ROOT, "data", name)
    mtime = store.paced(path, lambda: store.stamp(path))
    if mtime is None:
        return None, {}, {}
    got = _tables.get((name, key))
    if not got or got[0] != mtime:
        data = store.load_json(path, {}).get(key, {})
        got = _tables[(name, key)] = (mtime, data, {k.lower(): v for k, v in data.items()})
    return got


def spell_icons(names):
    _, _, lower = client_table("spells.json", "spells")
    return {n: lower[n.lower()] for n in names if n.lower() in lower}


BATTLEGROUND = 3
_battleground_icons = {}


def battleground_icons():
    try:
        build = client.installed_version()
        if build not in _battleground_icons:
            stored = client.stored_build("BattlemasterList", build)
            rows = [r for r in (client.rows("BattlemasterList", stored, stored=True) if stored else ())
                    if str(r.get("InstanceType")) == str(BATTLEGROUND) and r.get("Name_lang")]
            own = {r["Name_lang"]: int(r.get("IconFileDataID") or 0) for r in rows}
            given = [fid for fid in own.values() if fid]
            most = max(set(given), key=given.count) if given else None
            _battleground_icons[build] = {name: fid or most for name, fid in own.items() if fid or most}
        return _battleground_icons[build]
    except (OSError, ValueError, KeyError, game.GameNotFound):
        return {}


COUNTER = 1
SHEET_TABS = {128: "kills", 133: "quests", 14807: "dungeons", 132: "professions", 21: "pvp"}
_statistics = {}


def statistics():
    try:
        build = client.installed_version()
        if build not in _statistics:
            stored = client.stored_build("Achievement_Category", build)
            cats = {int(r["ID"]): r for r in (client.rows("Achievement_Category", stored, stored=True) if stored else ())}
            stored = client.stored_build("Achievement", build)
            out = {}
            for r in client.rows("Achievement", stored, stored=True) if stored else ():
                if not int(r.get("Flags") or 0) & COUNTER or not r.get("Title_lang"):
                    continue
                path, c = [], int(r.get("Category") or 0)
                while c in cats and len(path) < 10:
                    path.append(c)
                    c = int(cats[c].get("Parent") or -1)
                if len(path) < 2:
                    continue
                top, leaf = path[-2], path[0]
                out[int(r["ID"])] = {"name": r["Title_lang"], "tab": SHEET_TABS.get(top), "category": cats[top]["Name_lang"],
                                     "group": cats[leaf]["Name_lang"] if leaf != top else None,
                                     "order": [int(cats[top].get("Ui_order") or 0), int(cats[leaf].get("Ui_order") or 0),
                                               int(r.get("Ui_order") or 0)]}
            _statistics[build] = out
        return _statistics[build]
    except (OSError, ValueError, KeyError, game.GameNotFound):
        return {}


_spell_looks = {}
_spell_looks_lock = threading.Lock()


def spell_looks(ids):
    try:
        build = client.installed_version()
    except (OSError, ValueError, game.GameNotFound):
        return {}
    with _spell_looks_lock:
        if build not in _spell_looks:
            _spell_looks[build] = None
            start_thread("spell looks", _read_spell_looks, (build,))
        looks = _spell_looks[build]
    return {i: {"name": looks[i][0], "icon": looks[i][1]} for i in ids if i in looks} if looks else {}


def _read_spell_looks(build):
    looks = {}
    try:
        names, misc = (client.stored_build(t, build) for t in ("SpellName", "SpellMisc"))
        if names and misc:
            icons = {int(r["SpellID"]): int(r.get("SpellIconFileDataID") or 0)
                     for r in client.rows("SpellMisc", misc, stored=True) if int(r.get("DifficultyID") or 0) == 0}
            looks = {int(r["ID"]): (r.get("Name_lang") or "", icons.get(int(r["ID"]), 0))
                     for r in client.rows("SpellName", names, stored=True)}
    except (OSError, ValueError, KeyError):
        pass
    with _spell_looks_lock:
        _spell_looks[build] = looks


ITEM_CLASS = 9
ITEM_MAX_STACK = 11
_item_classes = {}


def item_classes():
    mtime, rows, _ = client_table("items.json", "items")
    if mtime not in _item_classes:
        items = {i: r[ITEM_CLASS:ITEM_CLASS + 2] for i, r in rows.items()
                 if len(r) > ITEM_CLASS + 1 and r[ITEM_CLASS] is not None}
        stacks = {i: r[ITEM_MAX_STACK] for i, r in rows.items() if len(r) > ITEM_MAX_STACK}
        _item_classes.clear()
        _item_classes[mtime] = (items, client_table("items.json", "classes")[1], client_table("items.json", "subs")[1],
                                stacks)
    return _item_classes[mtime]


AURA_STUN, AURA_CONFUSE, AURA_TRANSFORM, AURA_FEAR, AURA_CHARM = 12, 5, 56, 7, 6
AURA_SILENCE, AURA_ROOT, AURA_SNARE = 27, 26, 33
AUTO_REPEAT = 0x20
PASSIVE = 0x40
ANY_FORM = 0x80000
E_DAMAGE = {2, 17, 31, 121}
E_HEAL, E_FULL_HEAL = 10, 67
E_TRIGGER, E_SUMMON_PET, E_PROFICIENCY = 64, 56, 60
E_THREAT_DROP, E_AREA_TRIGGER = 79, 179
E_TELEPORT, E_RESURRECT = 252, 329
DEST_HOME = 9
AURA_HOT, AURA_STEALTH, AURA_TICK_SPELL = 8, 16, 23
AURA_SPEED, AURA_FORM, AURA_IMMUNE = 31, 36, 39
AURA_FEIGN, AURA_ABSORB, AURA_MOUNT = 66, 69, 78
AURA_BREATH, AURA_WATER_WALK = 82, 104
AURA_GROUND_TICKS = 226
AURA_SWIM, AURA_FEATHER, AURA_HOVER, AURA_SAFE_FALL, AURA_DAMAGE_IMMUNE = 58, 105, 106, 144, 40
E_ON_UNIT = {6, 35}
PHYSICAL = 1
AURA_RIDE, AURA_RUN_ALWAYS, AURA_RIDE_ALWAYS, AURA_RUN_APART, AURA_RIDE_APART = 32, 129, 130, 171, 172
OUTDOORS = 0x8000
E_SKILL = 118
E_CREATE_ITEM = 24
SKILL_STEP = 75
SPEED_AURAS = {AURA_SPEED: "run", AURA_RUN_ALWAYS: "always", AURA_RUN_APART: "apart", AURA_RIDE: "ride",
               AURA_RIDE_ALWAYS: "ride_always", AURA_RIDE_APART: "ride_apart"}
QUOTED = re.compile(r"\$(\d+)[a-zA-Z]")
AREA_ENEMIES = {15, 16}
CASTER, PET, ENEMY = 1, 5, 6
ARMOR_SKILLS, WEAPON_SKILLS = "8", "6"
ON_USE = "0"
TRINKET = "12"
_spell_facts = {}


def control_kind(auras):
    for kind, has in (("stun", AURA_STUN in auras), ("polymorph", {AURA_CONFUSE, AURA_TRANSFORM} <= auras),
                      ("fear", AURA_FEAR in auras), ("disorient", AURA_CONFUSE in auras),
                      ("charm", AURA_CHARM in auras), ("silence", AURA_SILENCE in auras),
                      ("root", AURA_ROOT in auras), ("snare", AURA_SNARE in auras)):
        if has:
            return kind
    return None


def effect_traits(effects):
    out = set()
    hits_area = any({e.get("ImplicitTarget_0"), e.get("ImplicitTarget_1")} & AREA_ENEMIES for e in effects)
    ticks = any(e.get("EffectAura") == AURA_GROUND_TICKS for e in effects)
    for e in effects:
        kind, aura, target = e.get("Effect"), e.get("EffectAura"), e.get("ImplicitTarget_0")
        friendly = target not in AREA_ENEMIES and target != ENEMY
        if hits_area and (kind in E_DAMAGE or kind == E_AREA_TRIGGER and ticks):
            out.add("area")
        for has, trait in ((aura == AURA_STEALTH, "stealth"), (aura == AURA_SPEED and target == CASTER, "speed"),
                           (aura == AURA_FORM, "form"), (aura == AURA_MOUNT, "mount"),
                           (kind == E_SUMMON_PET, "pet"), (kind == E_TELEPORT, "teleport"),
                           ((kind in (E_HEAL, E_FULL_HEAL) or aura == AURA_HOT) and target != PET, "heal"),
                           (kind == E_RESURRECT, "resurrect"),
                           ((aura == AURA_FEIGN or kind == E_THREAT_DROP) and target == CASTER, "escape"),
                           (aura == AURA_IMMUNE and friendly, "immune"), (aura == AURA_ABSORB and friendly, "absorb"),
                           (aura in (AURA_BREATH, AURA_WATER_WALK), "water")):
            if has:
                out.add(trait)
    return out


def move_facts(effects):
    out = {}
    for e in effects:
        aura, points = e.get("EffectAura"), e.get("EffectBasePointsF") or 0
        targets = {e.get("ImplicitTarget_0"), e.get("ImplicitTarget_1")}
        if targets & AREA_ENEMIES or ENEMY in targets:
            out["enemy"] = 1
            continue
        mine = e.get("ImplicitTarget_0") == CASTER
        if aura in SPEED_AURAS:
            if points > out.get(SPEED_AURAS[aura], 0):
                out[SPEED_AURAS[aura]] = points
        elif aura == AURA_MOUNT and mine:
            out["mount"] = 1
        elif aura == AURA_SWIM and points > out.get("swim", 0):
            out["swim"] = points
        elif aura == AURA_WATER_WALK:
            out["water"] = 1
        elif aura in (AURA_FEATHER, AURA_HOVER):
            out["fall"] = "float"
        elif aura in (AURA_IMMUNE, AURA_DAMAGE_IMMUNE) and int(e.get("EffectMiscValue_0") or 0) & PHYSICAL:
            out.setdefault("fall", "immune")
        elif aura == AURA_SAFE_FALL and points > out.get("safe", 0):
            out["safe"] = points
        elif aura in (AURA_STUN, AURA_ROOT) and mine:
            out["still"] = 1
        elif aura == AURA_FORM and mine:
            out["form"] = int(e.get("EffectMiscValue_0") or 0)
        elif aura == AURA_HOT and e.get("ImplicitTarget_0") != PET and e.get("Effect") in E_ON_UNIT:
            out["mend"] = 1
    return out


def spell_facts():
    try:
        build = client.installed_version()
        if build not in _spell_facts:
            _spell_facts[build] = _read_spell_facts(build)
        return _spell_facts[build]
    except (OSError, ValueError, KeyError, game.GameNotFound):
        return {}


def _read_spell_facts(build):
    def table(name):
        stored = client.stored_build(name, build)
        return client.rows(name, stored, stored=True) if stored else []
    out = {}
    fact = lambda sid: out.setdefault(int(sid), {})
    auras, effects = {}, {}
    fields = ("Effect", "EffectAura", "ImplicitTarget_0", "ImplicitTarget_1", "EffectTriggerSpell", "EffectMiscValue_0",
              "EffectIndex")
    for r in table("SpellEffect"):
        auras.setdefault(int(r["SpellID"]), set()).add(int(r.get("EffectAura") or 0))
        effects.setdefault(int(r["SpellID"]), []).append({**{k: int(r.get(k) or 0) for k in fields},
                                                          "EffectBasePointsF": round(float(r.get("EffectBasePointsF") or 0))})
    for sid, a in auras.items():
        kind = control_kind(a)
        if kind:
            fact(sid)["cc"] = kind
    for sid, e in effects.items():
        if any(x["Effect"] == E_TELEPORT and DEST_HOME in (x["ImplicitTarget_0"], x["ImplicitTarget_1"]) for x in e):
            fact(sid)["home"] = 1
    own = {sid: effect_traits(e) for sid, e in effects.items()}
    for sid, e in effects.items():
        traits = set(own[sid])
        for x in e:
            if x["Effect"] == E_TRIGGER or x["EffectAura"] == AURA_TICK_SPELL:
                traits |= own.get(x["EffectTriggerSpell"], set())
        if traits:
            fact(sid)["traits"] = sorted(traits)
    moves = {sid: m for sid, m in ((sid, move_facts(e)) for sid, e in effects.items()) if set(m) - {"enemy"}}
    for sid, by_rank in _talent_points(table).items():
        ranked = {rank: move_facts([{**x, "EffectBasePointsF": points.get(x["EffectIndex"], x["EffectBasePointsF"])}
                                    for x in effects.get(sid, ())]) for rank, points in by_rank.items()}
        if sid in moves and all(set(m) - {"enemy"} for m in ranked.values()):
            moves[sid]["ranks"] = ranked
    for sid, e in effects.items():
        for x in e:
            if x["Effect"] == E_SKILL and x["EffectMiscValue_0"]:
                fact(sid)["teaches"] = [x["EffectMiscValue_0"], x["EffectBasePointsF"]]
    categories = {r["ID"]: r.get("CategoryID") for r in table("SkillLine")}
    kinds = {ARMOR_SKILLS: "armor", WEAPON_SKILLS: "weapon"}
    for r in table("SkillLineAbility"):
        sid = int(r.get("Spell") or 0)
        kind = kinds.get(str(categories.get(r.get("SkillLine"))))
        if kind and any(x["Effect"] == E_PROFICIENCY for x in effects.get(sid, ())):
            fact(sid)["skill"] = kind
    lasts = {r["ID"]: int(r.get("Duration") or 0) for r in table("SpellDuration")}
    casting, anywhere, outside = {}, set(), set()
    for r in table("SpellMisc"):
        if int(r.get("Attributes_0") or 0) & OUTDOORS:
            outside.add(int(r["SpellID"]))
        if int(r.get("Attributes_2") or 0) & AUTO_REPEAT:
            fact(r["SpellID"])["auto"] = 1
        if int(r.get("Attributes_0") or 0) & PASSIVE:
            fact(r["SpellID"])["passive"] = 1
        if lasts.get(r.get("DurationIndex"), 0) > 0:
            fact(r["SpellID"])["dur"] = lasts[r["DurationIndex"]] / 1000
        casting[int(r["SpellID"])] = r.get("CastingTimeIndex")
        if int(r.get("Attributes_2") or 0) & ANY_FORM:
            anywhere.add(int(r["SpellID"]))
    for r in table("SpellCooldowns"):
        cd = max(int(r.get("RecoveryTime") or 0), int(r.get("CategoryRecoveryTime") or 0)) / 1000
        if cd > 0:
            f = fact(r["SpellID"])
            f["cd"] = max(f.get("cd", 0), cd)
    casts = {r["ID"]: int(r.get("Base") or 0) / 1000 for r in table("SpellCastTimes")}
    for sid, e in effects.items():
        if any(x["Effect"] == E_CREATE_ITEM for x in e) and sid in casting:
            fact(sid)["cast"] = casts.get(casting[sid], 0.0)
    kinds ={r["ID"]: r.get("InventoryType") for r in table("Item")}
    effects = {r["ID"]: r for r in table("ItemEffect") if r.get("TriggerType") == ON_USE}
    for r in sorted(table("ItemXItemEffect"), key=lambda r: int(r["ItemID"])):
        e = effects.get(r["ItemEffectID"])
        if not e or not int(e.get("SpellID") or 0):
            continue
        use = "trinket" if kinds.get(r["ItemID"]) == TRINKET else "consumable" if int(e.get("Charges") or 0) < 0 \
            else None
        f = fact(e["SpellID"])
        if use and f.get("use") != "trinket" and (use == "trinket" or "item" not in f):
            f["item"], f["use"] = int(r["ItemID"]), use
    _note_moves(out, moves, table, casting, anywhere, outside, casts)
    return {sid: f for sid, f in out.items() if f}


def _talent_points(table):
    spell_of = {r["ID"]: int(r.get("SpellID") or 0) for r in table("TraitDefinition")}
    curves = {}
    for r in table("CurvePoint"):
        curves.setdefault(r["CurveID"], []).append((float(r.get("Pos_0") or 0), float(r.get("Pos_1") or 0)))
    out = {}
    for r in table("TraitDefinitionEffectPoints"):
        sid = spell_of.get(r["TraitDefinitionID"])
        for rank, figure in curves.get(r["CurveID"], ()):
            if sid and rank >= 1 and rank == int(rank):
                out.setdefault(sid, {}).setdefault(int(rank), {})[int(r.get("EffectIndex") or 0)] = round(figure)
    return out


Gait = namedtuple("Gait", "swim swim_by water safe safe_by safe_form guard guard_kind guard_lasts guard_cd",
                  defaults=(0, 0, 0, 0, 0, 0, "", 0.0, 0.0))


def movement(spells, bags=None):
    if spells is None:
        return None
    import nav
    known = spell_facts()
    moves = known_moves(known, spells, bags)
    shapes = {m["form"]: sid for sid, m in moves.items() if m.get("form")}
    swim, swim_by, water, safe, safe_by, safe_form, guards = 0, 0, 0, 0, 0, 0, []
    for sid, m in moves.items():
        form = next((shapes[f] for f in m.get("forms", ()) if f in shapes), None) if m.get("forms") else 0
        if form is None:
            continue
        if m.get("swim", 0) > swim:
            swim, swim_by = m["swim"], sid
        if m.get("water") and not water:
            water = sid
        if m.get("safe", 0) > safe:
            safe, safe_by, safe_form = m["safe"], sid, form
        lasts = (known.get(sid) or {}).get("dur", 0)
        if m.get("fall") and not m.get("still") and not 0 < lasts <= nav.GUARD_EDGE:
            guards.append((((known.get(sid) or {}).get("cd") or 0), -(lasts or float("inf")), sid, m["fall"], lasts))
    cd, _, guard, kind, lasts = min(guards) if guards else (0.0, 0, 0, "", 0.0)
    if not (swim or water or safe or guard):
        return None
    return Gait(1 + swim / 100, swim_by, water, safe, safe_by, safe_form, guard, kind, float(lasts), float(cd))


def mend(spells, bags=None):
    if spells is None:
        return 0
    known = spell_facts()
    moves = known_moves(known, spells, bags)
    shapes = {m["form"] for m in moves.values() if m.get("form")}
    heals = [(m.get("cast", 0.0), sid) for sid, m in moves.items() if m.get("mend") and not (known.get(sid) or {}).get("cd")
             and not (known.get(sid) or {}).get("passive") and (not m.get("forms") or shapes & set(m["forms"]))]
    return min(heals)[1] if heals else 0


def known_moves(known, spells, bags=None, talents=None):
    moves = {}
    for sid in sorted(int(s) for s in spells):
        m = (known.get(sid) or {}).get("move")
        if m and not m.get("enemy") and all((bags or {}).get(i) for i in m.get("reagents", ())):
            moves[sid] = m
    for sid, rank in sorted((talents or {}).items()):
        m = (known.get(int(sid)) or {}).get("move")
        ranks = (m or {}).get("ranks") or {}
        at = max((r for r in ranks if r <= rank), default=None)
        if m and not m.get("enemy") and rank > 0:
            moves[int(sid)] = {**m, **(ranks[at] if at else {})}
    return moves


Speeds = namedtuple("Speeds", "speed by foot ride boost")
STRETCH = 120.0


def _speed(moves):
    def rule(main, always, apart):
        top = max((m.get(main, 0) for m in moves), default=0)
        product = math.prod(1 + m.get(always, 0) / 100 for m in moves)
        return max(product, 1 + max((m.get(apart, 0) for m in moves), default=0) / 100) * (1 + top / 100), top
    foot, top = rule("run", "always", "apart")
    return foot, rule("ride", "ride_always", "ride_apart")[0], top


def speeds(spells, bags=None, talents=None):
    if spells is None:
        return None
    known = spell_facts()
    moves = known_moves(known, spells, bags, talents)
    lasting = lambda sid: not (known.get(sid) or {}).get("cd")
    shapes = {m["form"]: sid for sid, m in moves.items() if m.get("form")}
    foot = (1.0, 0, 0)
    for form, shape in [(0, 0)] + sorted(shapes.items()):
        here = {sid: m for sid, m in moves.items()
                if not m.get("mount") and (not m.get("forms") or form in m["forms"]) and (not m.get("form") or sid == shape)}
        kept = [m for sid, m in here.items() if lasting(sid)]
        on, _, top = _speed(kept)
        gain, boost = 0.0, 0
        for sid, m in here.items():
            f = known.get(sid) or {}
            if not lasting(sid) and f.get("dur") and m.get("run", 0) > top:
                g = (_speed(kept + [m])[0] - on) * min(1.0, f["dur"] / f["cd"])
                gain, boost = (g, sid) if g > gain else (gain, boost)
        cast = moves[shape].get("cast", 0.0) if shape else 0.0
        got = (on + gain) * max(0.0, STRETCH - cast) / STRETCH
        lead = max((s for s in here if lasting(s) and here[s].get("run")),
                   key=lambda s: (here[s]["run"], s == shape), default=0)
        if got > foot[0]:
            foot = (got, lead or boost, boost)
    ride = (0.0, 0)
    ways, items, lines, taught = mounts()
    have = {int(s) for s in spells}
    rank = max((f["teaches"][1] for f in (known.get(s) or {} for s in have)
                if (f.get("teaches") or [None])[0] in lines), default=0) * SKILL_STEP
    held = sorted(have | {items[i] for i, n in (bags or {}).items() if n and int(i) in items})
    for sid in held:
        for need, asks, figure in ways.get(sid, ()):
            if need <= rank and (not asks or asks in have or rank and asks in taught):
                cast = ((known.get(sid) or {}).get("move") or {}).get("cast", 0.0)
                got = _speed([m for s, m in moves.items() if lasting(s) and not m.get("forms") and not m.get("form")]
                             + [{"ride": figure}])[1] * max(0.0, STRETCH - cast) / STRETCH
                ride = max(ride, (got, sid))
    best = max(foot[0], ride[0])
    if best <= 1.0:
        return None
    speed = round(facts.RUN_SPEED * best, 1)
    return Speeds(speed, ride[1] if ride[0] > foot[0] else foot[1], round(facts.RUN_SPEED * foot[0], 1),
                round(facts.RUN_SPEED * ride[0], 1), foot[2])


def talent_spells(cls, ranks, points=None):
    trees = ((load_class_spells().get("classes") or {}).get(str(cls)) or {}).get("trees") or ()
    nodes = talentplan.node_trees(trees)
    ranks = {int(n): r for n, r in (ranks or {}).items() if str(n).isdigit()}
    if points is not None:
        ranks, _ = talentplan.live_ranks(ranks, points, (), nodes)
    return {nodes[n][1]["id"]: r for n, r in ranks.items() if n in nodes and nodes[n][1].get("id") and r > 0}


_mounts = {}


def mounts():
    try:
        build = client.installed_version()
        if build not in _mounts:
            _mounts[build] = _read_mounts(build)
        return _mounts[build]
    except (OSError, ValueError, KeyError, game.GameNotFound):
        return {}, {}, set(), set()


LEARNED_WITH_LINE = "1"


def _read_mounts(build):
    def table(name):
        stored = client.stored_build(name, build)
        return client.rows(name, stored, stored=True) if stored else []
    known = spell_facts()
    caps = {r["ID"]: r for r in table("MountCapability")}
    kinds = {}
    for r in table("MountTypeXCapability"):
        kinds.setdefault(r["MountTypeID"], []).append(r["MountCapabilityID"])
    ways = {}
    for m in table("Mount"):
        sid = int(m.get("SourceSpellID") or 0)
        for cid in kinds.get(m.get("MountTypeID"), ()):
            c = caps.get(cid) or {}
            if int(c.get("ReqMapID") or 0) >= 0 or any(int(c.get(k) or 0) for k in ("ReqAreaID", "ReqSpellAuraID",
                                                                                      "PlayerConditionID")):
                continue
            figure = ((known.get(int(c.get("ModSpellAuraID") or 0)) or {}).get("move") or {}).get("ride", 0)
            if sid and figure > 0:
                ways.setdefault(sid, []).append((int(c.get("ReqRidingSkill") or 0), int(c.get("ReqSpellKnownID") or 0),
                                                 figure))
    uses = {r["ID"]: int(r.get("SpellID") or 0) for r in table("ItemEffect") if r.get("TriggerType") == ON_USE}
    items = {int(r["ItemID"]): uses[r["ItemEffectID"]] for r in table("ItemXItemEffect")
             if uses.get(r["ItemEffectID"]) in ways}
    asked = {k for w in ways.values() for _, k, _ in w if k}
    abilities = table("SkillLineAbility")
    lines = {int(r["SkillLine"]) for r in abilities if int(r.get("Spell") or 0) in asked}
    taught = {int(r["Spell"]) for r in abilities if int(r.get("SkillLine") or 0) in lines
              and str(r.get("AcquireMethod")) == LEARNED_WITH_LINE}
    return ways, items, lines, taught


def _note_moves(out, moves, table, casting, anywhere, outside=(), casts=None):
    passive = {sid for sid, f in out.items() if f.get("passive")}
    forms_of = {}
    for r in table("SpellShapeshift"):
        mask = int(r.get("ShapeshiftMask_0") or 0) & 0xFFFFFFFF | (int(r.get("ShapeshiftMask_1") or 0) & 0xFFFFFFFF) << 32
        if mask and int(r["SpellID"]) not in anywhere:
            forms_of[int(r["SpellID"])] = [f + 1 for f in range(64) if mask >> f & 1]
    shapes = {sid for sid, m in moves.items() if m.get("form")}
    for r in table("Spell"):
        sid = int(r["ID"])
        if sid not in shapes:
            continue
        text = f"{r.get('Description_lang') or ''} {r.get('AuraDescription_lang') or ''}"
        for q in dict.fromkeys(int(q) for q in QUOTED.findall(text)):
            m = moves.get(q)
            if q != sid and q in passive and m and not m.get("enemy"):
                for k, v in m.items():
                    if k != "form" and (k not in moves[sid] or isinstance(v, (int, float)) and v > moves[sid][k]):
                        moves[sid][k] = v
    if casts is None:
        casts = {r["ID"]: int(r.get("Base") or 0) / 1000 for r in table("SpellCastTimes")}
    reagents ={int(r["SpellID"]): [int(r[f"Reagent_{k}"]) for k in range(8) if int(r.get(f"Reagent_{k}") or 0) > 0]
                for r in table("SpellReagents")}
    names = {int(r["ID"]): r.get("Name_lang") for r in table("SpellName") if int(r["ID"]) in moves}
    for sid, m in moves.items():
        f = out.setdefault(sid, {})
        f["move"] = {**m, "name": names.get(sid) or "", "cast": casts.get(casting.get(sid), 0.0),
                     **({"reagents": reagents[sid]} if reagents.get(sid) else {}),
                     **({"forms": forms_of[sid]} if sid in forms_of else {}),
                     **({"outdoors": 1} if sid in outside else {})}


FIRST_KEY = ("stealth", "speed", "teleport", "area", "heal", "resurrect", "escape", "immune")
EACH_KEY = ("form", "pet", "mount")


def _rank_up(spell):
    rank = (spell.get("rank") or "").split()
    return bool(spell.get("prev")) or (len(rank) == 2 and rank[0] == "Rank" and rank[1].isdigit() and int(rank[1]) > 1)


def _talent_levels(c, cls, build):
    trees = (c or {}).get("trees") or []
    b = talentplan.your_build(talentplan.builds().get("classes", {}).get(str(cls)), [], int(cls), build)
    if not trees or not b:
        return [], None
    nodes = talentplan.node_trees(trees)
    order = talentplan.plan(b["order"], {}, nodes)
    first = {}
    for n, at in zip(order, talentplan.step_levels(len(order), 1, 0)):
        first.setdefault(n, at)
    row = lambda n: nodes[n][1].get("row") or 0
    deepest = max((row(n) for n in first if nodes[n][0] == b.get("tree")), default=None)
    return [(at, nodes[n][1], nodes[n][0] == b.get("tree") and row(n) == deepest) for n, at in first.items()], \
        b.get("key")


def class_gains(cls, build=None):
    data = load_class_spells()
    c = (data.get("classes") or {}).get(str(cls)) or {}
    known = spell_facts()
    out = []
    for lv, row in (c.get("levels") or {}).items():
        for s in row.get("spells") or ():
            f = known.get(s["id"]) or {}
            out.append({"level": int(lv), "kind": "skill" if f.get("skill") else "spell", "id": s["id"],
                        "name": s["name"], "traits": list(f.get("traits") or ()), "skill": f.get("skill"),
                        "rank_up": _rank_up(s), "prev": s.get("prev")})
    for lv, rows in ((data.get("gated") or {}).get("classes", {}).get(str(cls)) or {}).items():
        for g in rows:
            if g.get("kind") in ("riding", "weapon"):
                out.append({"level": int(lv), "kind": "riding" if g["kind"] == "riding" else "skill", "id": g.get("id"),
                            "name": g.get("name"), "traits": [], "skill": "weapon" if g["kind"] == "weapon" else None})
    talents, _ = _talent_levels(c, cls, build)
    for at, t, capstone in talents:
        f = known.get(t.get("id")) or {}
        out.append({"level": at, "kind": "talent", "id": t.get("id"), "name": t.get("name"),
                    "traits": list(f.get("traits") or ()), "pressed": bool(known) and not f.get("passive"),
                    "capstone": capstone})
    out.sort(key=lambda g: (g["level"], g["kind"] != "talent", g["id"] or 0))
    talented = {t.get("name") for tree in c.get("trees") or () for t in tree.get("talents") or ()}
    had = {t for g in out if g.get("rank_up") and not g.get("prev") and g["name"] not in talented for t in g["traits"]}
    before = set(had)
    for i, g in enumerate(out):
        if i and g["level"] != out[i - 1]["level"]:
            before = set(had)
        new = [t for t in g["traits"] if t in EACH_KEY or (t in FIRST_KEY and t not in before)]
        g["key"] = (None if g.get("rank_up") else new[0] if new else "riding" if g["kind"] == "riding"
                    else "armor" if g.get("skill") == "armor" else "capstone" if g.get("capstone")
                    else "pressed" if g.get("pressed") else None)
        had.update(g["traits"])
    return [{k: g[k] for k in ("level", "kind", "id", "name", "traits", "key")} for g in out if not g.get("rank_up")]


def key_levels(cls, level=0, build=None):
    out = {}
    for g in class_gains(cls, build):
        if g["key"] and g["level"] > level:
            out.setdefault(g["level"], []).append({"kind": g["kind"], "id": g["id"], "name": g["name"],
                                                   "trait": g["key"]})
    return [{"level": lv, "gains": gains} for lv, gains in sorted(out.items())]


SPEED_PLAN_XP = 655_000


def speed_limit(level, target, xp=0):
    costs = facts.xp_table()
    remaining = SPEED_PLAN_XP + max(0, xp or 0)
    for lv in range(level, min(target, facts.MAX_LEVEL)):
        cost = costs.get(lv)
        if not cost or cost > remaining:
            return lv
        remaining -= cost
    return min(target, facts.MAX_LEVEL)


def plan_end(cls, level, build=None, xp=0):
    keys = [k["level"] for k in key_levels(cls, 0, build)]
    behind = max((k for k in keys if k <= level), default=1)
    ahead = [k for k in keys if k > level] + [facts.MAX_LEVEL]
    target = ahead[1 if level > (behind + ahead[0]) / 2 and ahead[0] < facts.MAX_LEVEL else 0]
    return speed_limit(level, target, xp)


def class_traits(cls, build=None):
    out = {}
    for g in class_gains(cls, build):
        for t in g["traits"]:
            out.setdefault(t, []).append({"level": g["level"], "id": g["id"], "name": g["name"]})
    return out


def item_name(item):
    return (client_table("items.json", "items")[1].get(str(item)) or [None])[0]


ITEM_BUY = 6
ITEM_STACK = 7
ITEM_REQUIRED = 5
ITEM_SELL = 8
ITEM_QUALITY, ITEM_LEVEL = 1, 4
ITEM_PRICED = 12
SELL_SEEN, SELL_TABLE, SELL_WORKED = "game", "table", "worked out"


def sell_price(item):
    seen = seen_prices.price(item) if seen_prices else None
    if seen is not None:
        return seen, SELL_SEEN
    import protocol
    import suffixes
    import vendorprice
    ident, bonuses = protocol.split_key(item)
    row = client_table("items.json", "items")[1].get(str(ident)) or ()
    if len(row) > ITEM_SELL and row[ITEM_SELL] is not None:
        return row[ITEM_SELL], SELL_TABLE
    figures = client_table("items.json", "prices")[1]
    if len(row) <= ITEM_PRICED or not figures:
        return None, None
    level, quality = suffixes.level_and_quality(row[ITEM_LEVEL], row[ITEM_QUALITY], bonuses)
    if level is None:
        return None, None
    inv, variance, random_value = row[ITEM_PRICED]
    copper = vendorprice.sell(figures, inv, row[ITEM_CLASS], row[ITEM_CLASS + 1], quality, level, variance,
                              random_value, row[ITEM_STACK])
    return (copper, SELL_WORKED) if copper is not None else (None, None)


def item_sell_price(item):
    return sell_price(item)[0]


SEEN_PRICES = os.path.join(ROOT, "data", "vendor_seen.json")
seen_prices = None


class SeenPrices:

    def __init__(self, path=SEEN_PRICES):
        self.path, self.lock = path, threading.Lock()
        kept = store.load_json(path, {})
        self.data = {str(k): v for k, v in kept.items() if isinstance(v, int) and v >= 0} if isinstance(kept, dict) else {}
        self.version = 0

    def note(self, pairs):
        news = False
        with self.lock:
            for key, copper in pairs:
                if isinstance(copper, int) and copper >= 0 and self.data.get(str(key)) != copper:
                    self.data[str(key)], news = copper, True
            if news:
                self.version += 1
                storewriter.save_json_later(self.path, dict(self.data), indent=None)
        return news

    def price(self, key):
        with self.lock:
            return self.data.get(str(key))


def item_unit_price(item):
    row = client_table("items.json", "items")[1].get(str(item)) or ()
    price = row[ITEM_BUY] if len(row) > ITEM_BUY else 0
    if not price:
        return None
    return price / ((row[ITEM_STACK] if len(row) > ITEM_STACK else 0) or 1)


def item_infos(ids):
    import protocol
    import suffixes
    _, items, _ = client_table("items.json", "items")
    out, words = {}, None
    for i in ids:
        item, bonuses = protocol.split_key(i)
        it = items.get(str(item)) if item else None
        if not it:
            continue
        if bonuses and words is None:
            words = suffixes.tables() or ()
        key = str(protocol.item_key(item, bonuses))
        out[key] = {"n": suffixes.suffixed_name(it[0], bonuses, words) if bonuses else it[0], "q": it[1],
                    "icon": it[2] or "inv_misc_questionmark"}
        if len(it) > 3 and it[3]:
            out[key]["quest"] = 1
    return out


_names = {"mtime": None, "ids": {}}


def item_ids(names):
    mtime, items, _ = client_table("items.json", "items")
    if _names["mtime"] != mtime:
        ids = {}
        for item_id, row in items.items():
            ids[row[0]] = None if row[0] in ids else int(item_id)
        _names.update(mtime=mtime, ids=ids)
    return {n: _names["ids"][n] for n in names if _names["ids"].get(n)}


_quest_names = {"mtime": None, "ids": {}}


def quest_item_id(name):
    mtime, items, _ = client_table("items.json", "items")
    if _quest_names["mtime"] != mtime:
        ids = {}
        for item_id, row in items.items():
            if len(row) > 3 and row[3]:
                ids[row[0]] = None if row[0] in ids else int(item_id)
        _quest_names.update(mtime=mtime, ids=ids)
    if name in _quest_names["ids"]:
        return _quest_names["ids"][name]
    return item_ids([name]).get(name)


STAT_WEIGHTS = os.path.join(ROOT, "data", "stat_weights.json")

STAT_WEIGHTS_MINE = os.path.join(ROOT, "data", "stat_weights_mine.json")


_weights = {"stamps": None, "data": None}


def stat_weights():
    stamps = (store.stamp(STAT_WEIGHTS), store.stamp(STAT_WEIGHTS_MINE))
    if _weights["stamps"] != stamps:
        _weights.update(data=read_stat_weights(), stamps=stamps)
    return _weights["data"]


def read_stat_weights():
    data = store.load_json(STAT_WEIGHTS, None)
    if not data:
        return None
    try:
        with open(STAT_WEIGHTS_MINE, encoding="utf-8") as f:
            mine = json.load(f)
        data["mine"] = "applied"
    except FileNotFoundError:
        mine = {}
    except ValueError as e:
        mine, data["mine"] = {}, f"data/stat_weights_mine.json doesn't read: {e}"
    for cls, specs in mine.items() if isinstance(mine, dict) else ():
        for spec in data["classes"].get(cls, {}).get("specs", []):
            for name in ("*", spec["name"]):
                for stat, weight in (specs.get(name) or {}).items() if isinstance(specs, dict) else ():
                    if not isinstance(weight, (int, float)):
                        continue
                    for block in (spec, spec.get("leveling") or {}):
                        if "w" in block:
                            block["w"][stat] = weight
                            block["talents"] = [t for t in block.get("talents") or () if t.get("stat") != stat]
    return data


def load_rares():
    try:
        with open(os.path.join(ROOT, "data", "rares.json"), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {"by_map": {}, "items": {}}
    by_map = {}
    for r in data["rares"]:
        levels, kind = moblevels.from_text(r.get("level"))
        r.update(levels=moblevels.game(r.get("id"), levels or moblevels.of_data(r.get("id"))), kind=kind)
        by_map.setdefault(r["map"], []).append(r)
    for rares in by_map.values():
        rares.sort(key=lambda r: r["name"])
    return {"by_map": by_map, "items": data["items"]}


def load_tiles():
    path = os.path.join(ROOT, "data", "tiles.json")
    if not os.path.exists(path):
        return {"version": None, "instances": {}}
    with open(path, encoding="utf-8") as f:
        return json.load(f)


TODO_PATH = os.path.join(ROOT, "data", "todo.json")

todo_lock = threading.Lock()

WARNING_TODO = {"ammo": "restock:ammo", "petUnhappy": "character:feedPet", "shards": "restock:shards",
                "mhPoison": "restock:mhPoison", "ohPoison": "restock:ohPoison", "poisons": "restock:poisons",
                "water": "restock:water", "ankh": "restock:ankhs", "earthTotem": "restock:earthTotem",
                "fireTotem": "restock:fireTotem", "waterTotem": "restock:waterTotem", "airTotem": "restock:airTotem",
                "durability": "character:repair"}


def load_todo():
    return {"silenced": {}, "dismissed": {}, **store.load_json(TODO_PATH, {})}


def todo_answer(todo):
    return {**todo, "tracks": WARNING_TODO}


def save_todo(todo):
    store.save_json(TODO_PATH, todo)


def silenced_todos():
    with todo_lock:
        return set(load_todo().get("silenced") or ())
