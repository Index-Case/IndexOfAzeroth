# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import contextlib
import email.utils
import html
import ipaddress
import json
import math
import os
import re
import socket
import time
from urllib.parse import parse_qs, unquote

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from errands import spell_states
from indoors import Indoors
import storedonly
import mainstores
import nav
import planreport
import picksreport
import game
import gaps
import protocol
from itemtips import MISSING
import races
import books
import aoespots
import legacy
import legacynodes
from characters import counted, realm_label, same_rules, seen_record
import camping
import datafiles
import dayrecord
import financials
import crafting
import farmspots
import itemsources
import nextupgrades
import recipeups
import hidden
import mapzones
from mapzones import (city_names, dock_pois, learnt_entrances, learnt_way_in, nearest_dock, portal_pois, portals_in,
                      zone_names)
import npcs
import market
from groupserver import groupwire as wire
import groupplan
import groupsync
import counting
import countingcraft
import profearn
import goods
import pictures
import questplan
import questtext
import pagesettings
import notices
import jsontext
import streams
import updates
import updatenews
import upgrades
import talentplan
import youtube
import walksahead
import wayoverlay
from serverlog import log_error, log_note
from gamedata import ITEM_TIPS, SPELL_TIPS, item_ids, item_infos, load_todo, mend, save_todo, spell_facts, spell_icons, stat_weights, statistics, stored_icon, todo_answer, todo_lock
import sailings
from planning import (me_record, NoRoom, asked_epic, last_ask, open_asks, open_saved, saved_plans, planning_why, carried_now, covered_split, game_prices, playing_char, playing_now, prof_panel,
                      profession_summary, quest_marks, quest_zones, quests_done, round_or_through, start_fresh, wanted, way_danger, weigh_route, camp_opens,
                      camp_state, class_chains, game_waits, planned_blind, quest_levels_of, route_travel, skips_held, speed_offer, your_spec, UNDER_ROCK,
                      quest_epic, dungeons_out_of, quest_colours_of, Playing)
from gathering import (GATHER_SEARCH_KEEP, GRIND_MAPS_MOST, GRIND_SEARCH_SECONDS, SEARCHES_MOST, GatherSearch,
                       _searches_lock, camp_walk, safest_way, sweep_reach)
from shared import quiet_table
from shared import indoors_kw
from dungeons import share_stars
from epicwatch import plan_mode
from levelreport import valid_key
import levelshots

ROOT = os.path.dirname(os.path.abspath(__file__))


STARTED = round(time.time())

WEB = os.path.join(ROOT, "web")


TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".json": "application/json", ".jpg": "image/jpeg",
         ".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon", ".ttf": "font/ttf",
         ".woff2": "font/woff2", ".gif": "image/gif", ".webp": "image/webp",
         ".ogg": "audio/ogg", ".mp3": "audio/mpeg", ".wav": "audio/wav"}


MAX_BODY = 1 << 20
DRAIN_S = 2.0

MY_NAMES = {"localhost", socket.gethostname().lower()}


def whole(v, default=0):
    return int(v) if isinstance(v, str) and v.isdecimal() and len(v) <= 12 else default


def show_of(q):
    return "all" if q.get("show") == "all" else "here"


def risk_of(q):
    try:
        r = float(q.get("risk", ""))
    except (TypeError, ValueError):
        return 1.0
    return min(2.0, max(0.2, r)) if math.isfinite(r) else 1.0


LEATHERS_MOST = 64


def leather_ids(v):
    return tuple(sorted({i for i in (whole(p) for p in (v or "").split(",")[:LEATHERS_MOST]) if i}))


def finite(v):
    x = float(v)
    if not math.isfinite(x):
        raise ValueError(f"not a finite number: {v}")
    return x


def tenth(x):
    return math.floor(x * 10 + 0.5) / 10


ROUTES = {}

SHAPED = []


def serves(method, path, end=None, fetches=None, only_here=None):
    def register(route):
        route.fetches = fetches
        route.only_here = only_here
        if end is None:
            ROUTES[method, path] = route
        else:
            SHAPED.append((method, path, end, route))
        return route
    return register


def reading_stores(route):
    return contextlib.nullcontext() if getattr(route, "fetches", None) else storedonly.stored_only()


def route_for(method, path):
    route = ROUTES.get((method, path))
    if route:
        return route, ()
    for m, start, end, route in SHAPED:
        if m == method and path.startswith(start) and path.endswith(end) and len(path) >= len(start) + len(end):
            return route, (path[len(start):len(path) - len(end)],)
    return None, ()


def page_file(path):
    return not path.startswith("/api/") and route_for("GET", path)[0] is None


@serves("GET", "/events")
def get_events(h, hub):
    return h.stream()


@serves("GET", "/api/state")
def get_state(h, hub):
    return h.send_json(hub.snapshot()[1])


@serves("GET", "/api/maps")
def get_maps(h, hub):
    waiting = mapzones.zones_unknown(hub)
    if waiting:
        return h.send_json({"waiting": waiting}, status=409)
    read = datafiles.load(datafiles.data_path("maps.json"))
    maps = {**read, "maps": {k: dict(v) for k, v in (read.get("maps") or {}).items()}}
    maps["maps"].update({k: dict(v) for k, v in hub.dungeons.floors.items()})
    for mid, levels in hub.zone_levels.items():
        if mid in maps["maps"]:
            maps["maps"][mid]["levels"] = levels
    for mid, kind in hub.zone_pvp.items():
        if mid in maps["maps"]:
            maps["maps"][mid]["pvp"] = kind
    for mid, areas in (*mapzones.AREAS.items(), *mapzones.CONTINENT_AREAS.items()):
        if mid in maps["maps"]:
            maps["maps"][mid]["areas"] = areas
    for mid in UNDER_ROCK:
        if str(mid) in maps["maps"]:
            maps["maps"][str(mid)]["rock"] = True
    version = hub.tiles.get("version")
    for mid, m in maps["maps"].items():
        if m.get("art"):
            m["picture"] = pictures.stamp(pictures.worldmap_spec(mid, m["art"], version))
        if m.get("highlight"):
            m["highlightPicture"] = pictures.stamp(pictures.glow_spec(m["highlight"], version))
    for mid, m in maps["maps"].items():
        sig = pictures.paperup_sig(mid, None if m.get("art") else m.get("area"))
        if sig:
            m["paperup"] = sig
    return h.send_json(maps)


@serves("GET", "/api/hidden")
def get_hidden(h, hub):
    return h.send_json({"places": {str(k): v for k, v in hidden.places_now().items()}})


@serves("GET", "/api/dungeonpicks")
def get_dungeonpicks(h, hub):
    import dungeon_picks
    import planning
    return h.send_json(dungeon_picks.overview(hub, planning.quest_reader(hub), []))


@serves("GET", "/api/dungeons")
def get_dungeons(h, hub):
    xp = hub.world.xp
    share = (lambda level, mob: xp.share(level, mob, inside=True)) if xp.measured(inside=True) else None
    return h.send_json([with_card(hub, d) for d in hub.dungeons.summary(whole(h.query().get("level")), share,
                                                                         hub.characters.max_level())])


def with_card(hub, d):
    if not d.get("card"):
        return d
    return {**d, "cardPicture": pictures.stamp(pictures.card_spec(d, hub.tiles.get("version")))}


@serves("GET", "/api/dungeon/", "")
def get_dungeon(h, hub, key):
    body = hub.dungeons.detail(key, questplan.book().quests)
    if body is None:
        return h.send_error(404)
    walked = body.get("instance") and not body.get("coming") and all(e.get("described") for e in body["entrances"]) \
        and learnt_way_in(hub, body["instance"])
    if walked:
        body = {**body, "entrances": [walked]}
    return h.send_json({**with_card(hub, body), "portals": [p for p in hub.routes.portals() if p["dungeon"] == body["name"]]})


def send_tooltip(h, tips, oid, named=None, keyed=False):
    oid = protocol.parse_key(oid) if keyed else whole(oid)
    if not oid:
        return h.send_error(404)
    body = tips.tooltip(oid)
    if isinstance(body, dict):
        return h.send_json(body, cache=True)
    base = protocol.split_key(oid)[0]
    known = named(base) if named else {}
    gaps.note(f"{tips.kind}-tip", base, "tooltip", known.get("name"))
    return h.send_json({"missing" if body == MISSING else "none": True, **known}, status=404)


@serves("POST", "/api/gap")
def post_gap(h, hub, body):
    try:
        heard = gaps.note(body.get("kind"), body.get("id"), body.get("where"), body.get("name"))
    except ValueError:
        return h.send_error(400)
    return h.send_json({"heard": heard})


def item_named(item_id):
    it = item_infos([item_id]).get(str(item_id))
    return {"name": it["n"], "quality": it["q"]} if it else {}


@serves("GET", "/api/tooltip/", "")
def get_tooltip(h, hub, item):
    return send_tooltip(h, ITEM_TIPS, item, item_named, keyed=True)


@serves("GET", "/api/spelltip/", "")
def get_spelltip(h, hub, spell):
    return send_tooltip(h, SPELL_TIPS, spell)


def send_asked(h, ask, none=None):
    try:
        found = ask()
    except ValueError as e:
        return h.send_error(400, str(e))
    except storedonly.Unreadable as e:
        return h.send_error(502, str(e))
    except OSError as e:
        return h.send_error(504, str(e))
    return h.send_error(404, none) if found is None else h.send_json(found)


@serves("GET", "/api/youtube/channel", fetches="the video window: the channel of the video you paste, from YouTube")
def get_youtube_channel(h, hub):
    q = h.query()
    return send_asked(h, lambda: youtube.channel(video=q.get("video"), handle=q.get("handle")),
                      none="YouTube has no such video or channel")


@serves("GET", "/api/video/live", fetches="the video window: whether a saved stream is live, from its site")
def get_video_live(h, hub):
    q = h.query()
    return send_asked(h, lambda: {"live": streams.live(q.get("site"), q.get("channel"))})


def fall_notes(falls, heal=0):
    facts = spell_facts()
    name = lambda sid: ((facts.get(sid) or {}).get("move") or {}).get("name") or ""
    falls = [{**f, "spell": heal} if f["kind"] == "dare" and heal else f for f in falls]
    icons = spell_icons([name(f["spell"]) for f in falls if f.get("spell") and name(f["spell"])])
    return [{**f, **({"spellName": name(f["spell"]), "icon": icons.get(name(f["spell"]))} if f.get("spell") else {}),
             **({"formName": name(f["form"])} if f.get("form") else {})} for f in falls]


FALL_FORMAT = 25


def falls_told(hub):
    nums = (getattr(hub, "status", None) or {}).get("nums") or {}
    return (nums.get("lineFormat") or 0) >= FALL_FORMAT


@serves("GET", "/api/path")
def get_path(h, hub):
    q, world = h.query(), hub.world
    ghost = q.get("ghost") == "1"

    def height(v):
        if not v:
            return None
        parts = [finite(x) for x in v.split(",")]
        return tuple(parts) if len(parts) == 2 else parts[0]
    try:
        inst = int(q["inst"])
        start, goal = (finite(q["fn"]), finite(q["fw"])), (finite(q["tn"]), finite(q["tw"]))
        start_z, goal_z = height(q.get("fz")), height(q.get("tz"))
    except (KeyError, ValueError):
        return h.send_error(400)
    indoor_flag = {"1": True, "0": False}.get(q.get("indoors"))
    want = wanted((q.get("want") or "").split(","))
    try:
        avoid, asked = None, contextlib.nullcontext()
        mode = "" if ghost else q.get("mode") or ""
        if not mode and q.get("level") and not ghost and not hub.paths.terrain.is_dungeon(inst):
            mode = "round"
        if mode == "gather":
            level, faction = whole(q.get("level"), 1) or 1, q.get("faction", "")
            layer, types = q.get("layer", ""), tuple(t for t in q.get("types", "").split("|") if t)
            dd = q.get("daredevil") == "1"
            avoid = (("gather", level, faction, layer, types, dd),
                     world.gather_rows(inst, level, faction, layer, types, daredevil=dd), "gather")
            asked = safest_way(dd)
        elif mode in ("round", "safe", "fight"):
            level, faction = whole(q.get("level"), 1) or 1, q.get("faction", "")
            mobs = world.threats(inst, level, faction, fight=mode == "fight", want=want)
            avoid = ((mode, level, faction, want) + ((world.level_cap(),) if mode == "fight" else ()), mobs) \
                + (("seek",) if mode == "fight" else ("roads",) if mode == "safe" else ())
        level = None if ghost else whole(q.get("level"))
        told = nav.guarded(falls_told(hub))
        with (nav.wm.background() if q.get("bg") == "1" else contextlib.nullcontext()), asked, told:
            body = round_or_through(hub, inst, start, goal, start_z, goal_z, indoor_flag, ghost, avoid, level or None, mode,
                                    side=q.get("faction") or None)
        body = dict(body) if body else body
        if body and q.get("easy") == "1" and not ghost and mode != "gather" and not body.get("partial") \
                and (body.get("climbs") or body.get("drops")):
            with nav.easy_way():
                easy = round_or_through(hub, inst, start, goal, start_z, goal_z, indoor_flag, ghost, avoid, level or None,
                                        mode, side=q.get("faction") or None)
            if easy and easy.get("points") and not easy.get("partial"):
                covered, indoor = covered_split(hub, inst, easy["points"], rooms=True)
                body["easy"] = {"points": easy["points"], "length": easy["length"], "covered": covered, "indoor": indoor}
        if body and q.get("dare") == "1" and not ghost and mode != "gather" and falls_told(hub) \
                and nav.may_offer(body, start, goal):
            with nav.wm.background() if q.get("bg") == "1" else contextlib.nullcontext(), nav.dared():
                dare = nav.offered(round_or_through(hub, inst, start, goal, start_z, goal_z, indoor_flag, ghost, avoid,
                                                    level or None, mode, side=q.get("faction") or None), body)
            if dare and dare.get("points"):
                covered, indoor = covered_split(hub, inst, dare["points"], rooms=True)
                body["dare"] = {"points": dare["points"], "length": dare["length"], "covered": covered, "indoor": indoor,
                                "saves": round(body["length"] - dare["length"]),
                                "falls": fall_notes(nav.falls_of(dare), mend(*hub.characters.moves_said()))}
        if body and body.get("drops"):
            body["falls"] = fall_notes(nav.falls_of(body))
        if body and body.get("overZones"):
            body["overZones"] = zone_names(hub, body["overZones"])
        if body and body.get("enemyCities"):
            body["enemyCities"] = city_names(hub, body["enemyCities"])
        if body and body.get("enemyGoal"):
            body["enemyGoal"] = (city_names(hub, [body["enemyGoal"]]) or [None])[0]
        if body and body.get("points"):
            body["covered"], body["indoor"] = covered_split(hub, inst, body["points"], rooms=True)
        if body and q.get("level") and not ghost:
            body.update(way_danger(hub, inst, body.get("points"), whole(q.get("level"), 1) or 1, q.get("faction", ""), want,
                                   start=start))
    except storedonly.NotStored:
        return h.send_error(404, "Not stored yet")
    except OSError as e:
        return h.send_error(502, str(e))
    return h.send_json(body)


@serves("GET", "/api/patches")
def get_patches(h, hub):
    body = hub.patches.snapshot() if hub.patches else {"patches": []}
    return h.send_json({**body, "started": STARTED})


@serves("GET", "/api/pack")
def get_pack(h, hub):
    return h.send_json(hub.pack.snapshot())


@serves("GET", "/api/shared")
def get_shared(h, hub):
    asked = whole(h.query().get("version"))
    body = hub.shared.snapshot(asked) if hub.shared else {"version": None, "working": None, "epic": None}
    epic = body.get("epic")
    if epic and epic.get("group"):
        me = Playing(hub)
        waits = hub.groupsync.waits(epic, me.name, me.done, me.log)
        body["epic"] = {**epic, "steps": [{**s, "held": waits[k]} if k in waits else s for k, s in enumerate(epic["steps"])]}
    body["profs"] = [carried_now(hub, p) for p in body.get("profs") or ()]
    body["playing"] = playing_char(hub)
    return h.send_json(body)


@serves("GET", "/api/shared/progress")
def get_shared_progress(h, hub):
    q = h.query()
    at = lambda name: whole(q[name]) if name in q else None
    return h.send_json(hub.shared.progress_now(ways_from=at("from"), steps_from=at("steps"), quests="quests" in q,
                                               order="order" in q) if hub.shared else None)


@serves("GET", "/api/activity")
def get_activity(h, hub):
    busy = planning_why(hub)
    watch = getattr(hub, "watch", None)
    return h.send_json({**nav.ACTIVITY.now(), "asked": bool(busy), "busy": busy, "asks": open_asks(), "lastAsk": last_ask(),
                        "replanned": getattr(watch, "replanned", None)})


@serves("GET", "/api/navfill")
def get_navfill(h, hub):
    return h.send_json(hub.navfill.snapshot())


@serves("GET", "/api/ahead")
def get_ahead(h, hub):
    return h.send_json(walksahead.summary_read())


@serves("GET", "/api/ahead/found")
def get_ahead_found(h, hub):
    return h.send_json(walksahead.FOUND.since(whole(h.query().get("from")) or 0))


@serves("GET", "/api/ahead/tiles")
def get_ahead_tiles(h, hub):
    q = h.query()
    return h.send_json({"tiles": wayoverlay.OVERLAY.tiles(whole(q.get("i")), wayoverlay.parse_keys(q.get("t")))})


@serves("GET", "/api/ahead/tile")
def get_ahead_tile(h, hub):
    q = h.query()
    keys = wayoverlay.parse_keys(q.get("t"))
    path = keys and wayoverlay.OVERLAY.path(whole(q.get("i")), *keys[0])
    if not path or not os.path.isfile(path):
        return h.send_error(404)
    return h.send_file(path, cache=True)


@serves("GET", "/api/route")
def get_route(h, hub):
    q = h.query()
    try:
        start = (int(q["si"]), finite(q["sn"]), finite(q["sw"]))
        goal = (int(q["gi"]), finite(q["gn"]), finite(q["gw"]))
    except (KeyError, ValueError):
        return h.send_error(400)
    indoor_flag = {"1": True, "0": False}.get(q.get("indoors"))
    ghost = q.get("ghost") == "1"
    taxi = None if ghost else hub.characters.known_taxi()
    bind = None if ghost else q.get("hearth") or None
    if bind and ("cooldown" in q or "reserve" in q):
        bind = (bind, min(3600, whole(q.get("cooldown"))), min(3600, whole(q.get("reserve"), 300)))
    ask, shared = whole(q.get("ask")), hub.shared
    told = planreport.reporting(lambda *said: shared.route_report(ask, *said)) if ask and shared else contextlib.nullcontext()
    try:
        with told:
            plan = weigh_route(hub, start, goal, q.get("name", ""), q.get("side") or None, taxi,
                               bind, ghost=ghost, **indoors_kw(indoor_flag))
    finally:
        if ask and shared:
            shared.route_done(ask)
    crossed = {start[0], goal[0]} | {leg.get("i") for leg in plan.get("legs") or () if isinstance(leg, dict)}
    plan["noFlights"] = not ghost and bool(hub.characters.flights_unseen(crossed))
    return h.send_json(plan)


@serves("GET", "/api/route/progress")
def get_route_progress(h, hub):
    q = h.query()
    ask = whole(q.get("ask"))
    return h.send_json(hub.shared.route_progress(ask, whole(q.get("walks")), tried="tried" in q)
                       if ask and hub.shared else None)


@serves("GET", "/api/respawns")
def get_respawns(h, hub):
    return h.send_json({"timers": hub.respawns.current(), "now": time.time()})


@serves("GET", "/api/heights")
def get_heights(h, hub):
    return h.send_json({"heights": hub.heights_seen.listed()})


@serves("GET", "/api/auction/status")
def get_auction_status(h, hub):
    return h.send_json(hub.auction.status())


@serves("GET", "/api/counting")
def get_counting(h, hub):
    return h.send_json(counting.answer(hub, h.query().get("house") or None))


@serves("POST", "/api/counting/recalculate")
def post_counting_recalculate(h, hub, body):
    house = body.get("house") if isinstance(body, dict) and isinstance(body.get("house"), str) else None
    return h.send_json(counting.answer(hub, house or None, redo=True))


@serves("GET", "/api/counting/item")
def get_counting_item(h, hub):
    q = h.query()
    return h.send_json(counting.item(hub, q.get("house") or None, q.get("item"), whole(q.get("since"))))


@serves("GET", "/api/counting/market")
def get_counting_market(h, hub):
    return h.send_json(counting.market(hub, h.query().get("house") or None))


@serves("GET", "/api/counting/craft")
def get_counting_craft(h, hub):
    q = h.query()
    return h.send_json(countingcraft.answer(hub, q.get("house") or None, q.get("all") == "1", show_of(q)))


@serves("GET", "/api/counting/professions")
def get_counting_professions(h, hub):
    q = h.query()
    return h.send_json(profearn.answer(hub, q.get("house") or None, q.get("prof") or None, q.get("effort") or None))


@serves("GET", "/api/counting/auctions")
def get_counting_auctions(h, hub):
    q = h.query()
    return h.send_json(goods.auctions(hub, q.get("house") or None, which=show_of(q)))


@serves("GET", "/api/counting/goods")
def get_counting_goods(h, hub):
    q = h.query()
    return h.send_json(goods.held(hub, q.get("house") or None, which=show_of(q)))


@serves("GET", "/api/counting/odds")
def get_counting_odds(h, hub):
    return h.send_json(counting.odds(hub, h.query().get("house") or None))


@serves("GET", "/api/counting/record")
def get_counting_record(h, hub):
    q = h.query()
    return h.send_json(counting.record(hub, q.get("house") or None, show_of(q)))


def picks_options(q):
    return show_of(q), q.get("vendor") == "1", risk_of(q)


@serves("GET", "/api/counting/picks")
def get_counting_picks(h, hub):
    q = h.query()
    return h.send_json(counting.picks(hub, q.get("house") or None, *picks_options(q)))


@serves("GET", "/api/counting/picks/steps")
def get_counting_picks_steps(h, hub):
    q = h.query()
    folder = hub.auction.house_of(q.get("house") or None)["folder"]
    key = counting.picks_name(hub, *picks_options(q))
    got = picksreport.since(folder, key, whole(q.get("from")))
    if not got:
        return h.send_json({"run": None})
    keys = {s["i"] for s in got["steps"] if s.get("i")} | {k for s in got["steps"] for k in s.get("order", ())} | set(got["next"])
    return h.send_json({**got, "items": hub.auction.infos(sorted(keys))})


@serves("GET", "/api/auction/feed")
def get_auction_feed(h, hub):
    q = h.query()
    return h.send_json(hub.auction.feed_since(whole(q.get("since")), min(500, whole(q.get("most"), 500) or 500)))


@serves("GET", "/api/auction/prices")
def get_auction_prices(h, hub):
    q = h.query()
    keys = [str(k) for k in map(protocol.parse_key, q.get("ids", "").split(",")) if k is not None][:400]
    return h.send_json(hub.auction.prices(keys, q.get("house") or None))


@serves("GET", "/api/auction/items")
def get_auction_items(h, hub):
    q = h.query()
    return h.send_json(hub.auction.items(q.get("house") or None, q.get("q", "")[:60], whole(q.get("most")) or None))


@serves("GET", "/api/market/search")
def get_market_search(h, hub):
    q = h.query()
    text = q.get("q", "").strip()
    if not text:
        return h.send_error(400)
    return h.send_json(market.answer(hub.auction, text, q.get("full") == "1", itemsources.lookup(hub).keys))


@serves("GET", "/api/market/item/", "",
        fetches="the Market menu: an item looked up, its icon when our store lacks it, from the client's files")
def get_market_item(h, hub, item):
    item_id = whole(item)
    body = market.fetch_item(item_id) if item_id else None
    return h.send_json(body) if body else h.send_error(404)


@serves("POST", "/api/auction/demo")
def post_auction_demo(h, hub, body):
    n = body.get("auctions", 4000)
    speed = body.get("speed", 3)
    if not isinstance(n, int) or isinstance(n, bool) or not 1 <= n <= 50000 \
            or not isinstance(speed, (int, float)) or isinstance(speed, bool) or not 0.2 <= speed <= 100:
        return h.send_error(400)
    if not hub.auction.play_demo(auctions=n, speed=float(speed)):
        return h.send_error(409)
    return h.send_json(hub.auction.brief())


@serves("GET", "/api/characters")
def get_characters(h, hub):
    snap = hub.characters.snapshot()
    every = (snap.get("chars") or {}).values()
    here_key = _here_key(hub)
    near = counted(snap.get("chars") or {}, here_key)
    here = (snap.get("chars") or {}).get(here_key)
    shown_realm = lambda c: realm_label(c.get("realm")) if c.get("realm") else ""
    named = lambda c, same: {**c, **({"realmName": shown_realm(c)} if shown_realm(c) else {}),
                             **({} if same else {"otherRules": True})}
    chars = {}
    for key, c in (snap.get("chars") or {}).items():
        shown = races.shown_name(c.get("race"), c.get("faction", "")) if c.get("race") else None
        seen = seen_record(key, c, every, mapzones.zone_map_named)
        chars[key] = named({**c, **({"raceName": shown} if shown else {}), **({"seen": seen} if seen else {})}, key in near)
    snap = {**snap, "chars": chars,
            "removed": {k: named(r, same_rules(r, here)) for k, r in (snap.get("removed") or {}).items()}}
    return h.send_json({**snap, "legacyBoard": legacy.board(snap.get("legacy"), snap.get("chars") or {}), "now": time.time()})


@serves("GET", "/api/runs")
def get_runs(h, hub):
    return h.send_json(hub.dungeons.run_log())


@serves("GET", "/api/layerzones")
def get_layerzones(h, hub):
    q = h.query()
    try:
        body = hub.world.zone_scores(int(q["instance"]), int(q.get("level") or 1), q.get("faction", ""), q.get("all") == "1",
                                     int(q.get("skin") or 0), ah=q.get("ah") == "1", skinning=whole(q.get("skinning")),
                                     leathers=leather_ids(q.get("leathers")))
    except (KeyError, ValueError):
        return h.send_error(400)
    return h.send_json(body)


@serves("GET", "/api/nodezones")
def get_nodezones(h, hub):
    try:
        body = hub.world.zone_nodes(int(h.query()["instance"]))
    except (KeyError, ValueError):
        return h.send_error(400)
    return h.send_json(body)


@serves("GET", "/api/nodekinds")
def get_nodekinds(h, hub):
    return h.send_json(hub.world.node_kinds())


@serves("GET", "/api/leatherkinds")
def get_leatherkinds(h, hub):
    return h.send_json(hub.world.skin_kinds())


@serves("GET", "/api/leatherzones")
def get_leatherzones(h, hub):
    q = h.query()
    try:
        body = hub.world.zone_leathers(int(q["instance"]), q.get("faction", ""))
    except (KeyError, ValueError):
        return h.send_error(400)
    return h.send_json(body)


def level_range(text):
    lo, dash, hi = text.partition("-")
    if not dash:
        raise ValueError(f"a level range: {text}")
    return int(lo), int(hi) if hi else None


def wait_for_inputs(hub, character, key, limit=30):
    end = time.monotonic() + limit
    while character == hub.characters.current:
        version = hub.version
        reason = game_waits(hub, key)
        if not reason or time.monotonic() >= end:
            return reason
        with hub.cond:
            hub.cond.wait_for(lambda: hub.version != version, timeout=max(0, min(1, end - time.monotonic())))
    return "waiting for the original character"


@serves("GET", "/api/epic")
def get_epic(h, hub):
    q = h.query()
    try:
        anchor = (int(q["inst"]), finite(q["n"]), finite(q["w"])) if q.get("inst") else None
        parked = {int(p) for p in (q.get("parked") or "").split(".") if p}
        levels = [level_range(r) for r in (q.get("levels") or "").split(".") if r]
        colours = quest_colours_of(q["key"], [c for c in (q.get("colours") or "").split(".") if c])
        out = dungeons_out_of(q["key"], [k for k in (q.get("out") or "").split(".") if k])
        if q.get("waitFor"):
            waiting = wait_for_inputs(hub, q["waitFor"], q["key"])
            if waiting:
                return h.send_json({"waiting": waiting}, status=409)
        body = carried_now(hub, asked_epic(hub, q["key"], anchor, parked=parked, quest_levels=levels, dungeons_out=out,
                                           quest_colours=colours, **indoors_kw({"1": True, "0": False}.get(q.get("indoors")))))
    except (KeyError, ValueError):
        return h.send_error(400)
    if body is None:
        return h.send_error(404)
    if body.get("waiting"):
        return h.send_json(body, status=409)
    return h.send_json(body)


@serves("GET", "/api/epic/skips")
def get_epic_skips(h, hub):
    key = h.query().get("key")
    if not key:
        return h.send_error(400)
    return h.send_json({"skips": skips_held(hub, key)})


@serves("GET", "/api/epic/speed")
def get_epic_speed(h, hub):
    s = hub.state or {}
    return h.send_json({"speed": speed_offer(hub), "cap": bool(s.get("level")) and s["level"] >= hub.characters.max_level()})


@serves("GET", "/api/epic/nested")
def get_epic_nested(h, hub):
    q = h.query()
    try:
        anchor = (int(q["inst"]), finite(q["n"]), finite(q["w"])) if q.get("inst") else None
        levels = [level_range(r) for r in (q.get("levels") or "").split(".") if r]
        key = q["key"]
    except (KeyError, ValueError):
        return h.send_error(400)
    if planned_blind(hub):
        return h.send_json({"nested": []})
    return h.send_json(quest_epic(hub, key, anchor, quest_levels=levels, nested=True) or {"nested": []})


@serves("GET", "/api/quests")
def get_quests(h, hub):
    waiting = planned_blind(hub)
    if waiting:
        return h.send_json({"waiting": waiting}, status=409)
    return h.send_json({"zones": quest_zones(hub), "campOpens": camp_opens(), "classChains": class_chains(hub)})


@serves("GET", "/api/questsdone")
def get_questsdone(h, hub):
    return h.send_json({"quests": quests_done(hub)})


@serves("GET", "/api/questmarks")
def get_questmarks(h, hub):
    map_id = whole(h.query().get("map"), None)
    if map_id is None:
        return h.send_error(400)
    return h.send_json({"map": map_id, "marks": quest_marks(hub, map_id)})


@serves("GET", "/api/questtext")
def get_questtext(h, hub):
    try:
        wtf = game.wtf_dir()
    except game.GameNotFound:
        wtf = None
    ids = [i for i in map(whole, h.query().get("ids", "").split(",")) if i]
    return h.send_json(questtext.texts(ids, hub.characters.playing(), wtf))


@serves("GET", "/api/grindloop")
def get_grindloop(h, hub):
    q = h.query()
    try:
        item = whole(q.get("item")) or None
        maps = sorted(farmspots.farm_for(hub.world).zones()) if item else \
            [int(m) for m in (q.get("maps") or q["map"]).split(",") if m][:GRIND_MAPS_MOST]
        near = (finite(q["n"]), finite(q["w"])) if q.get("n") else None
        level, faction = int(q.get("level") or 1), q.get("faction", "")
        body = hub.world.grind_loop(maps, level, faction, near,
                                    walk=lambda inst, ids: camp_walk(hub, inst, level, faction, ids),
                                    until=time.time() + GRIND_SEARCH_SECONDS,
                                    gold=q.get("gold") == "1",
                                    near_inst=int(q["i"]) if q.get("i") else None,
                                    all_levels=q.get("all") == "1",
                                    aoe=whole(q.get("aoe")),
                                    skin=whole(q.get("skin")),
                                    ah=q.get("ah") == "1",
                                    skinning=itemsources.skinning(itemsources.me_of(hub)) if item else whole(q.get("skinning")),
                                    leathers=leather_ids(q.get("leathers")),
                                    item=item,
                                    mobs=[int(m) for m in q.get("mobs", "").split(",") if m] if item else (),
                                    travel=route_travel(hub) if item else None,
                                    places=itemsources.places(hub, faction) if item else None)
    except (KeyError, ValueError):
        return h.send_error(400)
    return h.send_json(body)


@serves("GET", "/api/gatherspot")
def get_gatherspot(h, hub):
    q = h.query()
    item = whole(q.get("item"))
    try:
        here = (int(q["i"]), finite(q["n"]), finite(q["w"])) if q.get("i") else None
    except (KeyError, ValueError):
        return h.send_error(400)
    if not item:
        return h.send_error(400)
    skills = {k: whole(q.get(k)) for k in ("mining", "herbalism")}
    faction = q.get("faction", "")
    spots = farmspots.farm_for(hub.world).spots(item, max(1, whole(q.get("level"), 1)), faction, here, skills,
                                                kill=False, travel=route_travel(hub), places=itemsources.places(hub, faction),
                                                names={q["node"]} if q.get("node") else ())["spots"]
    return h.send_json(spots[0] if spots else None)


@serves("GET", "/api/itemgivers")
def get_itemgivers(h, hub):
    item = whole(h.query().get("item"))
    if not item:
        return h.send_error(400)
    return h.send_json(itemsources.lookup(hub).givers(item))


@serves("GET", "/api/giverspots")
def get_giverspots(h, hub):
    q = h.query()
    kind, key = q.get("kind", ""), q.get("key", "").strip()
    if kind not in ("mob", "node", "water") or not key or kind != "node" and not key.isdigit():
        return h.send_error(400)
    return h.send_json({"kind": kind, "key": key, "spots": itemsources.lookup(hub).spots(kind, key)})


@serves("GET", "/api/itemsources")
def get_itemsources(h, hub):
    item = whole(h.query().get("item"))
    if not item:
        return h.send_error(400)
    return h.send_json(itemsources.lookup(hub).sources(item))


@serves("GET", "/api/nextupgrades")
def get_nextupgrades(h, hub):
    kind = h.query().get("kind")
    if kind in ("dungeon", "raid"):
        return h.send_json(nextupgrades.answer(hub, kind))
    finds = getattr(hub, "finds", None)
    return h.send_json(finds.read() if finds else {**nextupgrades.answer(hub), "ready": True})


@serves("POST", "/api/upgradefinds")
def post_upgradefinds(h, hub, body):
    key, finds = hub.characters.current, getattr(hub, "finds", None)
    if not key or not finds:
        return h.send_error(404)
    body = body if isinstance(body, dict) else {}
    kept = finds.kept
    ok = (kept.seen(key, body["seen"]) if "seen" in body else kept.dismiss(key, body["dismiss"]) if "dismiss" in body
          else kept.popped(key, body["popped"]) if "popped" in body else False)
    return h.send_json(finds.tell()) if ok else h.send_error(400)


@serves("POST", "/api/snipefinds")
def post_snipefinds(h, hub, body):
    key, snipes = hub.characters.current, getattr(hub, "snipes", None)
    if not key or not snipes:
        return h.send_error(404)
    body = body if isinstance(body, dict) else {}
    ok = snipes.told(key, body.get("told"), body.get("scan"))
    return h.send_json(snipes.look()) if ok else h.send_error(400)


@serves("GET", "/api/profupgrades")
def get_profupgrades(h, hub):
    q = h.query()
    line = whole(q.get("line"))
    body = recipeups.answer(hub, line, q.get("q", "").strip()[:60] or None) if line else None
    return h.send_json(body) if body else h.send_error(404)


@serves("GET", "/api/gathersearch")
def get_gathersearch(h, hub):
    q = h.query()
    searches = hub.gather_searches
    with _searches_lock:
        for sid in [k for k, s in searches.items() if s.finished and time.time() - s.finished > GATHER_SEARCH_KEEP]:
            del searches[sid]
        search = searches.get(q["id"]) if q.get("id") else None
    if q.get("id"):
        if not search:
            return h.send_error(404)
        if q.get("stop") == "1":
            search.stopped = True
        return h.send_json(search.snapshot(whole(q.get("since"), 0)))
    try:
        types = [t for t in q.get("types", "").split("|") if t]
        maps = [int(m) for m in (q.get("maps") or q["map"]).split(",") if m.strip()][:GRIND_MAPS_MOST]
        params = {"maps": maps, "layer": q["layer"], "types": types, "skill": whole(q.get("skill"), None),
                  "near": (finite(q["n"]), finite(q["w"])) if q.get("n") else None,
                  "level": whole(q.get("level"), 0) or (hub.state or {}).get("level") or 1,
                  "faction": q.get("faction", ""), "speed": hub.characters.travel_speed(),
                  "client": q.get("client", ""), "daredevil": q.get("daredevil") == "1",
                  "reach": sweep_reach(hub, q["layer"])}
    except (KeyError, ValueError):
        return h.send_error(400)
    with _searches_lock:
        for s in searches.values():
            if s.params.get("client") == params["client"]:
                s.stopped = True
        busy = sum(1 for s in searches.values() if s.state == "running" and not s.stopped)
        search = GatherSearch(hub, params) if busy < SEARCHES_MOST else None
        if search:
            searches[search.id] = search
    if not search:
        return h.send_error(429, f"{busy} gathering searches are running. Ask again when one of them is done")
    return h.send_json({"id": search.id})


@serves("GET", "/api/spellicons")
def get_spellicons(h, hub):
    return h.send_json(spell_icons([n for n in h.query().get("names", "").split("|") if n]))


@serves("GET", "/api/iteminfo")
def get_iteminfo(h, hub):
    return h.send_json(item_infos([i for i in map(whole, h.query().get("ids", "").split(",")) if i][:400]))


@serves("GET", "/api/itemids")
def get_itemids(h, hub):
    return h.send_json(item_ids([n for n in h.query().get("names", "").split("|") if n][:50]))


@serves("GET", "/api/itemstats")
def get_itemstats(h, hub):
    ids = [i for i in map(protocol.parse_key, h.query().get("ids", "").split(",")) if i][:20]
    return h.send_json({str(i): ITEM_TIPS.stats(i) for i in ids})


@serves("GET", "/api/gear")
def get_gear(h, hub):
    try:
        with open(os.path.join(ROOT, "data", "gear.json"), "rb") as f:
            return h.send_bytes(f.read(), TYPES[".json"])
    except OSError:
        return h.send_error(404)


@serves("GET", "/api/classspells")
def get_classspells(h, hub):
    cs, st = hub.class_spells or {}, hub.status or {}
    cid = whole(h.query().get("class"), 0) or st.get("classId")
    c = (cs.get("classes") or {}).get(str(cid))
    if not c:
        return h.send_error(404)
    mine = st.get("classId") == cid
    me = (hub.characters.playing() or {}) if mine else {}
    race = races.bit_of(me.get("race"), (st.get("strs") or {}).get("faction", ""))
    level = (hub.state or {}).get("level") or 1
    known = hub.characters.known_spells() if mine else None
    if known is not None:
        pets = hub.characters.known_pet_spells()
        known |= {s["id"] for v in c["levels"].values() for s in v["spells"] if s.get("petSpell") in pets}
    states = spell_states(c["levels"], known, race, level if mine else 0)
    game = game_prices(hub).get(str(cid)) or {}
    levels = {}
    for lv, v in c["levels"].items():
        spells = [{**s, "state": states.get(s["id"]), **({"cost": game[s["id"]], "game": True} if s["id"] in game else {})}
                  for s in v["spells"] if s.get("pet") != "beast"]
        own = [s for s in spells if s.get("trainer") is not False and not s.get("races") and not s.get("needs")]
        levels[lv] = {**v, "spells": spells, "cost": sum(s["cost"] for s in own)
                      if own and all(s.get("cost") is not None for s in own) else v.get("cost")}
    gated, unknown = gated_levels(cs.get("gated") or {}, cid, me, known, level if mine else 0)
    near = {cat: nearest_service(hub, cat) for cat in sorted({e["at"] for v in gated.values() for e in v if e.get("at")})} if mine else {}
    return h.send_json({"class": cid, "name": c["name"], "levels": levels, "mine": mine, "level": level if mine else None,
                        "maxLevel": hub.characters.max_level(), "known": known is not None, "trained": (st.get("nums") or {}).get("trainedLevel") if mine else None,
                        "gated": gated, "gatedUnknown": unknown, "nearest": near,
                        "trees": talent_trees(c, cid), "spec": upgrades.spec_tree(st.get("nums") or {}) if mine else 0,
                        "talentPlan": talentplan.talent_plan(c, cid, (talentplan.builds().get("classes") or {}).get(str(cid)),
                                                             st.get("nums") or {}, hub.talentranks.ranks(hub.characters.current),
                                                             level, hub.characters.talent_build(), legacynodes.points(me),
                                                             hub.characters.leveling_build()) if mine else None,
                        **({"petTrainer": nearest_service(hub, "pettrainer")} if mine and any(s.get("pet") == "trainer" for v in levels.values()
                                                                                            for s in v["spells"]) else {})})


def talent_trees(c, cid):
    roles = upgrades.tree_roles(stat_weights()).get(str(cid)) or []
    return [{**t, "roles": roles[i] if i < len(roles) else []} for i, t in enumerate(c.get("trees") or ())]


GATED_AT = {"riding": "riding", "weapon": "weapons"}


def gated_levels(gated, cid, me, known, level):
    out, have = {}, set(known or ())
    mine = list((gated.get("classes") or {}).get(str(cid), {}).items())
    point_levels = legacynodes.points(me)
    if point_levels is not None:
        needs = {e["spent"] for _, entries in mine for e in entries if e["kind"] == "talent" and e.get("spent")}
        mine = [(lv, [e for e in entries if e["kind"] != "talent"]) for lv, entries in mine]
        mine += [(str(lv), [e]) for lv, e in talentplan.point_steps(point_levels, needs)]
    trainers = me.get("profTrainers") or {}
    for name in dict.fromkeys([p["name"] for p in me.get("professions") or ()] + sorted(me.get("recipes") or {})):
        seen = {r["spell"]: r for r in (trainers.get(name) or {}).get("ranks") or ()}
        for lv, entries in ((gated.get("professions") or {}).get(name) or {}).items():
            for e in entries:
                said = seen.get(e["id"])
                if said:
                    have |= {e["id"]} if said.get("known") else set()
                    e = {k: v for k, v in e.items() if k not in ("classic", "forever")} | {"cost": said.get("cost", e.get("cost")), "game": True}
                    lv = str(said.get("level") or lv)
                mine.append((lv, [{**e, "at": name.lower().replace(" ", "")}]))
    for lv, entries in mine:
        for e in entries:
            reached = int(lv) <= level
            state = (("known" if reached else "later") if e["kind"] in ("talent", "milestone")
                     else "known" if e.get("id") in have else "unknown" if known is None and reached else "learn" if reached else "later")
            out.setdefault(lv, []).append({**e, "state": state, **({"at": GATED_AT[e["kind"]]} if e["kind"] in GATED_AT else {})})
    return dict(sorted(out.items(), key=lambda kv: int(kv[0]))), (gated.get("unknown") or {}).get(str(cid)) or []


def nearest_service(hub, cat):
    s, st = hub.state or {}, hub.status or {}
    pos, world = s.get("pos"), getattr(hub, "world", None)
    if not pos or s.get("map") is None or world is None:
        return None
    return world.nearest(s["map"], pos["x"], pos["y"], (st.get("strs") or {}).get("faction", ""), {cat})


def _asked_char(h, hub):
    key = h.query().get("char")
    if key is not None and not valid_key(key):
        h.send_error(400)
        return None
    return hub.characters.resolve(key) if key else _here_key(hub)


def _here_key(hub):
    return hub.characters.resolve(hub.characters.current or (hub.characters.last_seen() or {}).get("character") or "")


@serves("GET", "/api/levelreports")
def get_levelreports(h, hub):
    key = _asked_char(h, hub)
    if key is None:
        return None
    if not key:
        return h.send_json({"char": None, "reports": []})
    hub.levelreports.ensure(key)
    record = getattr(hub, "dayrecord", None)
    counting = record.counting(key) if record else set()
    reports = [dict(r, counting=True) if r.get("level") in counting else r for r in hub.levelreports.of(key)]
    return h.send_json({"char": key, "reports": reports})



@serves("GET", "/api/replay/days")
def get_replay_days(h, hub):
    key = _asked_char(h, hub)
    if key is None:
        return None
    return h.send_json({"char": key or None, "days": hub.dayrecord.days(key) if key else []})


@serves("GET", "/api/replay/day")
def get_replay_day(h, hub):
    key, day = _asked_char(h, hub), h.query().get("day") or ""
    if key is None:
        return None
    if not dayrecord.is_day(day):
        return h.send_error(400)
    got = hub.dayrecord.view(key, day) if key else {"events": [], "me": None, "placed": False}
    names = {e["spn"] for e in got["events"] if e.get("spn")}
    rec = (hub.characters.snapshot().get("chars") or {}).get(key) or {}
    return h.send_json({"char": key or None, "day": day, **got, "icons": spell_icons(sorted(names)),
                        "className": rec.get("className")})


@serves("GET", "/api/pvp")
def get_pvp(h, hub):
    key = _asked_char(h, hub)
    if key is None:
        return None
    return h.send_json(hub.pvp.brief(key) if key else {"char": None, "fights": [], "off": [], "icons": {}})


@serves("GET", "/api/pvp/fight")
def get_pvp_fight(h, hub):
    key = _asked_char(h, hub)
    if key is None:
        return None
    got = hub.pvp.opened(key, h.query().get("id") or "") if key else None
    return h.send_json(got) if got else h.send_error(404)


def _meter_range(h, hub):
    key, q = _asked_char(h, hub), h.query()
    if key is None:
        return None
    try:
        return key, float(q["from"]) if q.get("from") else None, float(q["to"]) if q.get("to") else None
    except ValueError:
        h.send_error(400)
        return None


@serves("GET", "/api/meter")
def get_meter(h, hub):
    asked = _meter_range(h, hub)
    if asked is None:
        return None
    key, since, until = asked
    if not key:
        return h.send_json({"char": None, "building": 0, "fighting": False, "last": None, "now": None, "fights": [],
                            "cut": 0, "events": []})
    return h.send_json(hub.meterdays.answer(key, since, until))


@serves("GET", "/api/meter/spells")
def get_meter_spells(h, hub):
    asked = _meter_range(h, hub)
    if asked is None:
        return None
    key, since, until = asked
    if not key:
        return h.send_json({"char": None, "building": 0, "cut": 0, "spells": [], "auras": [], "fights": []})
    return h.send_json(hub.meterdays.spells(key, since, until))


@serves("GET", "/api/meter/rotation")
def get_rotation(h, hub):
    import rotation
    key = _asked_char(h, hub)
    if key is None:
        return None
    if not key:
        return h.send_json({"char": None, "fights": []})
    when = h.query().get("t")
    try:
        anchor = float(when) if when else None
    except ValueError:
        return h.send_error(400)
    with hub.characters.lock:
        char = hub.characters.data["chars"].get(key) or {}
        cid = char.get("classId") or 0
    classes = (hub.class_spells or {}).get("classes", {})
    if anchor is None:
        playing = key == hub.characters.current
        nums = ((hub.status or {}).get("nums") or {}) if playing else {}
        points = [nums.get(f"tree{i}Points") for i in range(1, 4)]
        current = {"talents": points if all(isinstance(n, int) for n in points) else None,
                   "lvl": (hub.state or {}).get("level") if playing else None}
        book = hub.characters.known_spells() if playing else None
        return h.send_json(rotation.overview(hub.meterdays, key, cid, classes, current, book))
    return h.send_json(rotation.review(hub.meterdays, key, cid, classes, anchor))


@serves("GET", "/api/meter/fight")
def get_meter_fight(h, hub):
    key = _asked_char(h, hub)
    if key is None:
        return None
    try:
        t = float(h.query().get("t") or "")
    except ValueError:
        return h.send_error(400)
    got = hub.meterdays.fight(key, t) if key else None
    return h.send_json(got) if got else h.send_error(404)


@serves("GET", "/api/replay/kills")
def get_replay_kills(h, hub):
    key, q = _asked_char(h, hub), h.query()
    if key is None:
        return None
    try:
        until = float(q.get("until") or time.time())
        since = float(q.get("since") or until - 3600)
    except ValueError:
        return h.send_error(400)
    if until - since > 31 * 86400:
        return h.send_error(400)
    return h.send_json({"char": key or None, "kills": hub.dayrecord.kills(key, since, until) if key else []})


@serves("GET", "/api/financials")
def get_financials(h, hub):
    q = h.query()
    scope, rng = q.get("scope") or "char", q.get("range") or "7d"
    try:
        picked = (float(q["from"]), float(q["to"])) if q.get("from") and q.get("to") else None
    except ValueError:
        return h.send_error(400)
    if scope not in ("char", "account") or rng not in financials.RANGES or (picked and picked[1] <= picked[0]):
        return h.send_error(400)
    key = _asked_char(h, hub)
    if key is None:
        return None
    return h.send_json(hub.financials.answer(scope, key or None, rng, picked, q.get("realms") == "all"))


@serves("POST", "/api/financials")
def post_financials(h, hub, body):
    source, waste = body.get("source"), body.get("waste")
    if body.get("do") != "waste" or not isinstance(source, str) or len(source) > 400 \
            or not (waste is None or isinstance(waste, bool)):
        return h.send_error(400)
    return h.send_json({"changed": hub.financials.marks.set(source, waste)})


@serves("GET", "/levelshot/", ".jpg")
def get_levelshot(h, hub, name):
    path = levelshots.path_of(name, hub.levelreports.shots)
    return h.send_file(path, cache=True) if path else h.send_error(404)


@serves("POST", "/api/levelreports")
def post_levelreports(h, hub, body):
    char, level = body.get("char"), body.get("level")
    if body.get("do") != "seen" or not valid_key(char) or not isinstance(level, int) or isinstance(level, bool):
        return h.send_error(400)
    return h.send_json({"changed": hub.levelreports.seen(hub.characters.resolve(char), level)})


@serves("GET", "/api/professions")
def get_professions(h, hub):
    return h.send_json({"professions": profession_summary(hub)})


@serves("GET", "/api/profepics")
def get_profepics(h, hub):
    return h.send_json(prof_panel(hub))


@serves("POST", "/api/talentbuild")
def post_talentbuild(h, hub, body):
    build = body.get("build") if isinstance(body, dict) else None
    if build is not None and not isinstance(build, str):
        return h.send_error(400)
    cid = (hub.status or {}).get("classId")
    if not hub.characters.playing() or not cid:
        return h.send_error(409, "The game hasn't said who's playing yet")
    if build and not any(b.get("key") == build for b in (talentplan.builds().get("classes") or {}).get(str(cid)) or ()):
        return h.send_error(404)
    leveling = isinstance(body, dict) and body.get("leveling") is True
    return h.send_json({"changed": hub.characters.talent_build(build, pick=True, leveling=leveling)})


@serves("POST", "/api/profepics",
        only_here="starts or stops a profession epic, its chores written into the running plan in Shared.lua")
def post_profepics(h, hub, body):
    do, name, char = body.get("do"), body.get("name"), body.get("char")
    if do not in ("start", "stop", "hide", "unhide") or not isinstance(name, str) or (char is not None and not isinstance(char, str)):
        return h.send_error(400)
    current = hub.characters.snapshot()["current"] if hub.characters.playing() else None
    char = hub.characters.resolve(char) if char else char
    if do == "start":
        if not current or (char and char != current):
            return h.send_error(409, "You can only start a profession epic for the character you are playing")
        row = next((r for r in prof_panel(hub)["list"] if r["name"] == name), None)
        if not row:
            return h.send_error(404)
        if not row["can"]:
            return h.send_error(409, row["why"] or "This profession epic isn't open to you")
    changed = hub.characters.prof_epic(name, do, key=None if not char or char == current else char)
    if changed and getattr(hub, "watch", None):
        hub.watch.poke()
    return h.send_json({"changed": changed})


@serves("GET", "/api/books")
def get_books(h, hub):
    got = books.answer(hub.characters)
    return h.send_json(got) if got else h.send_error(404)


CAMP_USE = re.compile(r"Use:\s*(.+)")


def camp_use(item):
    tip = ITEM_TIPS.tooltip(item)
    if not isinstance(tip, dict):
        return None
    text = html.unescape(re.sub(r"<[^>]+>", " ", tip.get("tooltip") or ""))
    found = CAMP_USE.search(re.sub(r"\s+", " ", text))
    if not found:
        return None
    use = re.split(r"\s*\((?:\d+ \w+ )?Cooldown\)|\s*Max Stack:|\s*Sell Price:", found.group(1))[0]
    return use.strip() or None


@serves("GET", "/api/camp")
def get_camp(h, hub):
    got = camping.panel(camping.load(), camp_state(hub), camp_use)
    return h.send_json(got) if got else h.send_error(404)


@serves("GET", "/api/prospectpictures")
def get_prospectpictures(h, hub):
    folder = os.path.join(ROOT, "web", "img")
    try:
        names = sorted(n for n in os.listdir(folder) if n.lower().startswith("prospecting")
                       and n.lower().rsplit(".", 1)[-1] in ("jpg", "jpeg", "png", "webp"))
    except OSError:
        names = []
    return h.send_json([f"img/{n}" for n in names])


@serves("GET", "/api/statweights")
def get_statweights(h, hub):
    weights = stat_weights()
    return h.send_json({**weights, "you": your_spec(hub, weights)}) if weights else h.send_error(404)


def stat_rows(hub, weights):
    you = your_spec(hub, weights)
    specs = upgrades.stat_choices(weights, you["cls"], Playing(hub).level)
    rows = []
    for s in specs:
        got = your_spec(hub, weights, pick=s["name"])
        rows.append({"name": s["name"], "role": s.get("role"), "row": got["row"], "default": got["default"],
                     "spec": s.get("original", s["name"]), "classId": you["cls"]})
        if "profile" in s:
            profile = s["profile"]
            rows[-1]["covered"] = sorted(set(profile["w"]) | set(profile["order"]))
    auto = you.get("auto", you["played"])
    return {"pick": you["name"] if you.get("manual", you["picked"]) else None,
            "played": auto, "specs": rows}


@serves("GET", "/api/statorder")
def get_statorder(h, hub):
    weights = stat_weights()
    return h.send_json(stat_rows(hub, weights)) if weights else h.send_error(404)


@serves("POST", "/api/statorder")
def post_statorder(h, hub, body):
    weights, key = stat_weights(), hub.characters.current
    if not weights or not key:
        return h.send_error(404)
    body = body if isinstance(body, dict) else {}
    me = Playing(hub)
    names = {s["name"] for s in upgrades.stat_choices(weights, me.class_id, me.level)}
    if "pick" in body:
        ok = (body["pick"] is None or body["pick"] in names) and hub.statorder.pick(key, body["pick"])
    else:
        ok = body.get("spec") in names and hub.statorder.set_order(key, body["spec"], body.get("order"))
    return h.send_json(stat_rows(hub, weights)) if ok else h.send_error(400)


@serves("POST", "/api/statorder/reset")
def post_statorder_reset(h, hub, body):
    weights, key = stat_weights(), hub.characters.current
    if not weights or not key:
        return h.send_error(404)
    ok = hub.statorder.reset(key, (body if isinstance(body, dict) else {}).get("spec"))
    return h.send_json(stat_rows(hub, weights)) if ok else h.send_error(400)


def send_picture(h, spec):
    if not spec:
        return h.send_error(404)
    path, current = pictures.on_hand(spec)
    if not path:
        return h.send_error(404, "Not stored yet")
    asked = h.query().get("v")
    return h.send_file(path, cache=current if asked is None else asked == pictures.stamp(spec))


@serves("GET", "/card/", ".jpg")
def get_card(h, hub, key):
    d = hub.dungeons.by_key.get(key)
    if not d or not d.get("card"):
        return h.send_error(404)
    return send_picture(h, pictures.card_spec(d, hub.tiles.get("version")))


@serves("GET", "/api/rares")
def get_rares(h, hub):
    map_id = whole(h.query().get("map"))
    rares = hub.rares["by_map"].get(map_id, [])
    out = [{**r, "at": [r["at"][0] / 100, r["at"][1] / 100], "spots": [[x / 100, y / 100] for x, y in r["spots"]],
            "walks": mapzones.patrols_on(hub, map_id, r["id"])} for r in rares]
    ids = {str(i) for r in rares for i in r["loot"]}
    return h.send_json({"map": map_id, "rares": out, "items": {i: hub.rares["items"][i] for i in ids if i in hub.rares["items"]}})


@serves("GET", "/api/aoespots")
def get_aoe_spots(h, hub):
    q, me = h.query(), hub.characters.playing() or {}
    undead = bool(me.get("race")) and races.shown_name(me["race"], me.get("faction", "")) == "Undead"
    return h.send_json({**aoespots.for_character(hub.world, whole(q.get("level"), 1), q.get("faction", "")), "undead": undead})


@serves("GET", "/api/npcs")
def get_npcs(h, hub):
    q = h.query()
    text = q.get("q", "").strip()
    try:
        here = (int(q["inst"]), finite(q["n"]), finite(q["w"])) if q.get("inst") else None
    except (KeyError, ValueError):
        return h.send_error(400)
    if not text:
        return h.send_error(400)
    book = npcs.npc_book(hub)
    faction = q.get("faction", "") if q.get("faction") in ("Alliance", "Horde") else ""
    return h.send_lines(npcs.answer(book, text, q.get("full") == "1", here, faction, getattr(hub.world, "spot_heights", None)))


@serves("GET", "/api/npcspots")
def get_npc_spots(h, hub):
    name = h.query().get("name", "").strip()
    if not name:
        return h.send_error(400)
    spots = npcs.heat_spots(npcs.npc_book(hub), name)
    if spots is None:
        return h.send_error(404)
    return h.send_json({"name": name, "spots": spots})


@serves("GET", "/api/indoor")
def get_indoor(h, hub):
    q = h.query()
    try:
        inst = int(q["inst"])
        found = hub.indoors.find(inst, finite(q["x"]), finite(q["y"]), finite(q["z"]) if q.get("z") else None)
    except (KeyError, ValueError):
        return h.send_error(400)
    if found:
        found = {**found, "portals": portals_in(hub, inst, found["world"])}
    return h.send_json(found)


@serves("GET", "/indoor/", ".png")
def get_indoor_picture(h, hub, name):
    if not name.replace("_", "").isdigit():
        return h.send_error(404)
    local = mainstores.find("indoorcache", name + ".png", root=ROOT)
    if not os.path.exists(local):
        return h.send_error(404)
    return h.send_file(local, cache=True)


@serves("GET", "/dungeonmap/", ".png")
def get_dungeonmap(h, hub, inst):
    if not re.fullmatch(r"[0-9]+(-[a-z]+[0-9]*)?", inst):
        return h.send_error(404)
    local = mainstores.find("dungeonmaps", f"{inst}.png", root=ROOT)
    if not os.path.exists(local):
        return h.send_error(404)
    return h.send_file(local, cache=True)


@serves("GET", "/dungeonbake/", ".jpg")
def get_dungeonbake(h, hub, inst):
    local = mainstores.find("dungeonbake", f"{inst}.jpg", root=ROOT)
    if not inst.isdigit() or not os.path.exists(local):
        return h.send_error(404)
    return h.send_file(local, cache=True)


@serves("GET", "/fileicon/", ".jpg")
def get_fileicon(h, hub, fid):
    fid = whole(fid)
    if not fid:
        return h.send_error(404)
    found, icon = stored_icon(64, fid=fid)
    return h.send_file(icon, cache=found) if icon else h.send_error(404)


@serves("GET", "/api/layers")
def get_layers(h, hub):
    q = h.query()
    num = lambda k: whole(q.get(k))
    skills = {k: num(k) for k in ("mining", "herbalism", "skinning", "fishing")}
    skills["skinned"] = whole(q.get("skinned"), skills["skinning"])
    return h.send_json(hub.world.build(num("map"), max(1, num("level")), q.get("faction", ""), skills, q.get("all") == "1",
                                       ah=q.get("ah") == "1",
                                       leathers=leather_ids(q.get("leathers"))))


@serves("GET", "/api/todo")
def get_todo(h, hub):
    with todo_lock:
        todo = load_todo()
    return h.send_json(todo_answer(todo))


@serves("GET", "/api/settings")
def get_settings(h, hub):
    return h.send_json(pagesettings.load())


@serves("POST", "/api/settings")
def post_settings(h, hub, body):
    changes = body.get("set") if isinstance(body, dict) else None
    kept = pagesettings.change(changes)
    if kept is None:
        return h.send_error(400)
    if notices.touches(changes):
        try:
            notices.write(hub)
        except OSError:
            log_error("the notices' switches into Shared.lua")
    return h.send_json(kept)



@serves("GET", "/api/groupserver")
def get_groupserver(h, hub):
    return h.send_json(hub.groupserver.public())


@serves("POST", "/api/groupserver")
def post_groupserver(h, hub, body):
    kept = hub.groupserver.change(body.get("set") if isinstance(body, dict) else None)
    return h.send_error(400) if kept is None else h.send_json(kept)


@serves("POST", "/api/groupserver/connect", fetches="the group server: Connect and Disconnect in its Options")
def post_groupserver_connect(h, hub, body):
    on = body.get("on") if isinstance(body, dict) else None
    if type(on) is not bool:
        return h.send_error(400)
    storedonly.refuse("the group server")
    return h.send_json(hub.groupserver.connect() if on else hub.groupserver.disconnect())


@serves("POST", "/api/groupserver/status")
def post_groupserver_status(h, hub, body):
    ok = hub.groupserver.set_status(body.get("status") if isinstance(body, dict) else None)
    return h.send_json(hub.groupserver.public()) if ok else h.send_error(400)


@serves("POST", "/api/groupserver/answer")
def post_groupserver_answer(h, hub, body):
    if not isinstance(body, dict) or not isinstance(body.get("plan"), str) or not isinstance(body.get("yes"), bool):
        return h.send_error(400)
    return h.send_json({"sent": hub.groupsync.answer(body["plan"], body["yes"])})


@serves("POST", "/api/groupserver/ready")
def post_groupserver_ready(h, hub, body):
    ready, why = (body.get("ready"), body.get("why")) if isinstance(body, dict) else (None, None)
    if type(ready) is not bool or why not in (None, *groupsync.READY_WHY) or (ready and why is not None):
        return h.send_error(400)
    return h.send_json({"set": hub.groupsync.set_ready(ready, why)})


@serves("POST", "/api/groupserver/askagain")
def post_groupserver_askagain(h, hub, body):
    member = body.get("member") if isinstance(body, dict) else None
    if not isinstance(member, str) or not wire.GUID.fullmatch(member):
        return h.send_error(400)
    return h.send_json({"sent": hub.groupsync.ask_again(member)})


@serves("POST", "/api/groupserver/plan")
def post_groupserver_plan(h, hub, body):
    key = body.get("key") if isinstance(body, dict) else None
    if not isinstance(key, str) or not key or not groupplan.asks(key):
        return h.send_error(400)
    started = start_fresh(hub, key, None, plan_mode(body.get("mode")))
    return h.send_json({"started": bool(started), "plan": hub.groupsync.asking(key) if started else None})


@serves("POST", "/api/groupserver/pin")
def post_groupserver_pin(h, hub, body):
    if not isinstance(body, dict):
        return h.send_error(400)
    g = hub.groupserver
    if body.get("remove") is True:
        ok = g.unpin(body.get("pin"))
    else:
        x, y = body.get("x"), body.get("y")
        ok = (type(x) in (int, float) and type(y) in (int, float) and 0 <= x <= 1 and 0 <= y <= 1
              and g.pin(body.get("pin"), body.get("map"), x, y, body.get("scope", "all"), body.get("note") or None))
    return h.send_json({"ok": True}) if ok else h.send_error(400)


@serves("GET", "/api/groupserver/tracks")
def get_groupserver_tracks(h, hub):
    return h.send_json(hub.groupserver.kept_tracks())


@serves("GET", "/api/groupserver/sheet", fetches="the group server: a member's inspect sheet asked of it")
def get_groupserver_sheet(h, hub):
    mid = whole(h.query().get("id"))
    if not mid:
        return h.send_error(400)
    sheet, named = hub.groupserver.ask_sheet(mid), statistics()
    held = {str(s[0]): named[s[0]] for s in (sheet or {}).get("stats") or () if s[0] in named}
    return h.send_json({"id": mid, "sheet": sheet, "statistics": held})


@serves("POST", "/api/update", only_here="answers a release's update offer, which the launcher downloads and puts in")
def post_update(h, hub, body):
    watch = getattr(hub, "updates", None)
    if not getattr(watch, "version", ""):
        return h.send_error(404)
    if not updatenews.choose(watch.root, body.get("choice") if isinstance(body, dict) else None):
        return h.send_error(400)
    return h.send_json({"ok": True})


@serves("GET", "/api/weaponskills")
def get_weapon_skills(h, hub):
    return h.send_json(hub.world.weapon_skills)


@serves("GET", "/api/poi")
def get_poi(h, hub):
    q = h.query()
    map_id = whole(q.get("map"))
    body = hub.world.pois(map_id, q.get("faction", ""), hub.entrances.get(map_id), journal=hub.dungeons)
    learnt = learnt_entrances(hub, map_id, [p for p in body["pois"] if not p.get("described")])
    walked = {p["name"].lower().removeprefix("the ") for p in learnt}
    body["pois"] = [p for p in body["pois"] if not (p.get("described") and p["name"].lower().removeprefix("the ") in walked)]
    body["pois"] += portal_pois(hub, map_id) + learnt + dock_pois(hub, map_id)
    return h.send_json(body)


@serves("GET", "/api/travel")
def get_travel(h, hub):
    return h.send_json(hub.routes.networks(h.query().get("faction") or None))


@serves("GET", "/api/sailings")
def get_sailings(h, hub):
    realm = me_record(hub).get("realm")
    return h.send_json({"realm": realm, "lines": sailings.clocks(realm, hub.routes.data["rides"])})


@serves("POST", "/api/sailings")
def post_sailings(h, hub, body):
    realm = me_record(hub).get("realm")
    ride = next((r for r in hub.routes.data["rides"] if r["name"] == body.get("line")), None)
    port, stamp = body.get("port"), body.get("time")
    if (not realm or realm != body.get("realm") or not ride or type(port) is not int
            or type(stamp) not in (int, float) or not 0 <= port < len(ride.get("crossings", ()))
            or not time.time() - 180 <= stamp <= time.time() + 2):
        return h.send_error(400)
    return h.send_json({"clock": sailings.observe(realm, ride, port, stamp, body.get("missed") is True)})


@serves("GET", "/api/nearest")
def get_nearest(h, hub):
    q, world = h.query(), hub.world
    try:
        map_id, fx, fy = int(q["map"]), finite(q["x"]), finite(q["y"])
        detail = int(q["detail"]) if q.get("detail") else None
        goods = [int(i) for i in q.get("goods", "").split(",") if i]
        npcs = [int(i) for i in q.get("npcs", "").split(",") if i]
    except (KeyError, ValueError):
        return h.send_error(400)
    cats, items = set(q.get("cats", "").split(",")), [i for i in q.get("items", "").split("|") if i]
    if "boat" in cats:
        return h.send_json(nearest_dock(hub, map_id, fx, fy, q.get("faction", "")))
    if cats & ENTRANCE_KINDS:
        return h.send_json(world.nearest_entrance(map_id, fx, fy, q.get("faction", ""), cats, journal=hub.dungeons))
    ammo = q.get("ammo") if q.get("ammo") in ("arrow", "bullet") else None
    best = (goods and world.nearest(map_id, fx, fy, q.get("faction", ""), cats, goods=goods)) or \
        (npcs and world.nearest(map_id, fx, fy, q.get("faction", ""), cats, npcs=npcs)) or \
        (items and world.nearest(map_id, fx, fy, q.get("faction", ""), cats, items, ammo)) or \
        world.nearest(map_id, fx, fy, q.get("faction", ""), cats, ammo=ammo, detail=detail)
    return h.send_json(best)


ENTRANCE_KINDS = {"dungeon", "raid", "battleground"}


@serves("GET", "/highlight/", ".png")
def get_highlight(h, hub, fid):
    fid = whole(fid)
    if fid not in mapzones.HIGHLIGHTS:
        return h.send_error(404)
    return send_picture(h, pictures.glow_spec(fid, hub.tiles.get("version")))


@serves("GET", "/icon/", ".jpg")
def get_icon(h, hub, rest):
    size, _, name = rest.rpartition("/")
    if size not in ("", "large") or not name or len(name) > 80 or not all(c.isascii() and (c.isalnum() or c in "_-") for c in name):
        return h.send_error(404)
    found, icon = stored_icon(56 if size else 36, name=name)
    return h.send_file(icon, cache=found) if icon else h.send_error(404)


@serves("GET", "/api/tiles")
def get_tiles(h, hub):
    tiles = pictures.floor_tiles(hub.tiles, hub.dungeons.floors)
    specs = {inst: {key: pictures.tile_spec(tiles, inst, key) for key in keys} for inst, keys in tiles["instances"].items()}
    stamps = {inst: {key: not pictures.tile_blank(spec) and pictures.stamp(spec) for key, spec in keys.items()}
              for inst, keys in specs.items()}
    return h.send_json({**tiles, "instances": {inst: {k: s for k, s in keys.items() if s} for inst, keys in stamps.items()}})


@serves("GET", "/tile/", ".jpg")
def get_tile(h, hub, rest):
    parts = rest.split("/")
    if len(parts) != 2 or not parts[0].isdigit() or not parts[1].replace("_", "").isdigit():
        return h.send_error(404)
    return send_picture(h, pictures.tile_spec(pictures.floor_tiles(hub.tiles, hub.dungeons.floors), parts[0], parts[1]))


def built_file(path, shape):
    d = datafiles.load(path)
    if not (isinstance(d, dict) and shape(d)):
        raise datafiles.Unread(f"{os.path.basename(path)} isn't the shape the page reads")
    return d


def stamped(version, path):
    return f"{version}.{int(os.path.getmtime(path))}"


RENDER = mainstores.path("rendertiles")
TILE_KEY = re.compile(r"[0-9]+_[0-9]+")
RENDER_ID = re.compile(r"[0-9]+(-level[0-9]+)?")
RENDER_KINDS = {"tile": ("render", "", "", ".jpg"), "level": (None, "", "", ".webp"), "shape": ("render", "shape", "shape", ".png"),
                "mask": ("render", "mask", None, ".png"), "heights": ("heights", "", "heights", ".bin"),
                "seafield": ("seafield", "", "seafield", ".bin"), "inlandfield": ("inlandfield", "", "inlandfield", ".bin")}


DUNGEON_RENDER = mainstores.find("dungeonrender", root=ROOT)


def dungeon_renders():
    got = datafiles.load(os.path.join(DUNGEON_RENDER, "index.json"), None)
    return (got.get("renders") or {}) if isinstance(got, dict) else {}


def render_file(kind, rid, key):
    world, folder, dungeon, ext = RENDER_KINDS[kind]
    entry = dungeon_renders().get(rid)
    if entry is None:
        if not rid.isdigit() or world is None:
            return None
        path = os.path.join(RENDER if world == "render" else HEIGHTS, folder, rid, key + ext) if world in ("render", "heights") \
            else sea_store(world, rid, key + ext)
        return path if os.path.isfile(path) else None
    if renders_tile(entry, kind, key):
        path = dungeon is not None and os.path.join(DUNGEON_RENDER, dungeon, rid, key + ext)
        return path if path and os.path.isfile(path) else None
    return render_file(kind, str(entry["on"]), key) if entry.get("on") is not None else None


def renders_tile(entry, kind, key):
    if key in (entry.get("keys") or ()):
        return True
    box = entry.get("water") if kind in ("seafield", "inlandfield") else None
    if not box or not TILE_KEY.fullmatch(key):
        return False
    col, row = map(int, key.split("_"))
    return box[0] <= col <= box[2] and box[1] <= row <= box[3]


def render_masks():
    out, root = {}, os.path.join(RENDER, "mask")
    for inst in (os.listdir(root) if os.path.isdir(root) else []):
        folder = os.path.join(root, inst)
        if inst.isdigit() and os.path.isdir(folder):
            out[inst] = sorted(n[:-4] for n in os.listdir(folder) if n.endswith(".png") and TILE_KEY.fullmatch(n[:-4]))
    return out


@serves("GET", "/api/rendertiles")
def get_render_tiles(h, hub):
    path = os.path.join(RENDER, "index.json")
    index = built_file(path, lambda d: isinstance(d.get("instances"), dict))
    out, masks, dungeons = {**index}, render_masks(), os.path.join(DUNGEON_RENDER, "index.json")
    out["version"] = stamped(index.get("version"), path)
    renders = dungeon_renders()
    if renders:
        out["instances"], out["shape"], out["pictures"] = dict(index["instances"]), dict(index.get("shape") or {}), {}
        out["version"] += f".{int(os.path.getmtime(dungeons))}"
    for rid, entry in renders.items():
        own, on = list(entry.get("keys") or ()), entry.get("on")
        covered = set(own)
        out["instances"][rid] = own + ([] if on is None else [k for k in index["instances"].get(str(on), ()) if k not in covered])
        out["shape"][rid] = on is None or bool(out["shape"].get(str(on)))
        if entry.get("picture", "jpg") != "jpg":
            out["pictures"][rid] = entry["picture"]
        if on is not None and str(on) in masks:
            masks[rid] = [k for k in masks[str(on)] if k not in covered]
    return h.send_json({**out, "masks": masks})


def render_route(h, kind, rest, **send):
    parts = rest.split("/")
    if len(parts) != 2 or not RENDER_ID.fullmatch(parts[0]) or not (
            TILE_KEY.fullmatch(parts[1]) or (kind == "heights" and parts[1] == "coarse")):
        return h.send_error(404)
    path = render_file(kind, parts[0], parts[1])
    return h.send_file(path, **send) if path else h.send_error(404)


@serves("GET", "/rendermask/", ".png")
def get_render_mask(h, hub, rest):
    return render_route(h, "mask", rest)


@serves("GET", "/rendershape/", ".png")
def get_render_shape(h, hub, rest):
    return render_route(h, "shape", rest)


@serves("GET", "/rendertile/", ".jpg")
def get_render_tile(h, hub, rest):
    return render_route(h, "tile", rest, cache=True)


@serves("GET", "/rendertile/", ".webp")
def get_render_level(h, hub, rest):
    return render_route(h, "level", rest, cache=True)


LIGHT_TINT = os.path.join(ROOT, "data", "lighttint.json")


@serves("GET", "/api/lighttint")
def get_light_tint(h, hub):
    return h.send_json(built_file(LIGHT_TINT, lambda d: isinstance(d.get("instances"), dict)))


TORCHES = os.path.join(ROOT, "data", "torches.json")


@serves("GET", "/api/torches")
def get_torches(h, hub):
    return h.send_json(built_file(TORCHES, lambda d: isinstance(d.get("instances"), dict) and isinstance(d.get("colours"), list)))


ROADWAYS = os.path.join(ROOT, "data", "roadways.json")


@serves("GET", "/api/roadways")
def get_roadways(h, hub):
    return h.send_json(built_file(ROADWAYS, lambda d: isinstance(d.get("instances"), dict)))


SPIRIT_HEALERS = os.path.join(ROOT, "data", "spirithealers.json")


@serves("GET", "/api/spirithealers")
def get_spirit_healers(h, hub):
    return h.send_json(built_file(SPIRIT_HEALERS, lambda d: isinstance(d.get("healers"), list)
                                  and isinstance(d.get("grounds"), list)))


CLOUDS = os.path.join(ROOT, "data", "clouds")
CLOUD_PIECE = re.compile(r"[a-z_]+_[0-9]+")


@serves("GET", "/api/clouds")
def get_clouds(h, hub):
    index = built_file(os.path.join(CLOUDS, "index.json"),
                       lambda d: isinstance(d.get("instances"), dict) and isinstance(d.get("pieces"), list))
    return h.send_json({k: index[k] for k in ("version", "pieceTiles", "pieces", "instances", "areas", "circles") if k in index})


@serves("GET", "/clouds/", ".png")
def get_cloud_piece(h, hub, rest):
    if not CLOUD_PIECE.fullmatch(rest):
        return h.send_error(404)
    path = os.path.join(CLOUDS, "pieces", rest + ".png")
    return h.send_file(path, cache=True) if os.path.isfile(path) else h.send_error(404)


DETAILVIEW = mainstores.path("detailview")
DETAILVIEW_FILE = re.compile(r"(minimap|render)/[0-9]+/(mid/)?[0-9]+_[0-9]+\.webp|crests/(alliance|horde)\.png")


@serves("GET", "/api/detailview")
def get_detailview(h, hub):
    path = os.path.join(DETAILVIEW, "index.json")
    index = built_file(path, lambda d: isinstance(d.get("overviews"), dict))
    version = stamped(index["version"], path) if index.get("version") is not None else None
    return h.send_json({"version": version, "chunk": index.get("chunk"), "tilePx": index.get("tilePx"),
                        "overviews": index.get("overviews", {}), "midPx": index.get("midPx"), "mid": index.get("mid", {}),
                        "names": index.get("names", {}), "places": index.get("places", {}),
                        "capitals": index.get("capitals", {}), "crests": index.get("crests", [])})


@serves("GET", "/detailview/", "")
def get_detailview_file(h, hub, rest):
    if not DETAILVIEW_FILE.fullmatch(rest):
        return h.send_error(404)
    path = os.path.join(DETAILVIEW, *rest.split("/"))
    return h.send_file(path, cache=True) if os.path.isfile(path) else h.send_error(404)


HEIGHTS = mainstores.path("heights")


@serves("GET", "/api/heights/", ".bin")
def get_height_map(h, hub, rest):
    return render_route(h, "heights", rest, checked=True)


@serves("GET", "/api/fog/", ".png")
def get_fog(h, hub, rest):
    key, _, instance = rest.rpartition("/")
    key = unquote(key)
    if not valid_key(key) or not instance.isdigit():
        return h.send_error(404)
    key = hub.characters.resolve(key)
    made = hub.fog.get(hub.characters.explored_of(key), key, int(instance))
    return h.send_bytes(made, TYPES[".png"]) if made else h.send_error(404)


def sea_store(name, *parts):
    return mainstores.find(name, *parts)


def sea_index(name):
    def read(path):
        try:
            with open(path, encoding="utf-8") as f:
                got = json.load(f)
        except (OSError, ValueError):
            got = {}
        return got if isinstance(got, dict) else {}
    index = read(sea_store(name, "index.json"))
    out = {"version": index.get("version", 0), "instances": dict(index.get("instances", {}))}
    mine = read(os.path.join(DUNGEON_RENDER, name, "index.json")).get("instances") or {}
    for rid, entry in dungeon_renders().items():
        if entry.get("on") is not None:
            out["instances"][rid] = sorted(k for k in mine.get(rid, ()) if renders_tile(entry, name, k)) + [
                k for k in out["instances"].get(str(entry["on"]), ()) if not renders_tile(entry, name, k)]
    return out


@serves("GET", "/api/seafield")
def get_sea_index(h, hub):
    return h.send_json(sea_index("seafield"))


@serves("GET", "/api/seafield/", ".bin")
def get_sea_field(h, hub, rest):
    return send_field_tile(h, "seafield", rest)


@serves("GET", "/api/inlandfield")
def get_inland_index(h, hub):
    return h.send_json(sea_index("inlandfield"))


@serves("GET", "/api/inlandfield/", ".bin")
def get_inland_field(h, hub, rest):
    return send_field_tile(h, "inlandfield", rest)


def send_field_tile(h, name, rest):
    parts = rest.split("/")
    if len(parts) != 2 or not parts[0].isdigit() or not TILE_KEY.fullmatch(parts[1]):
        return h.send_error(404)
    path = render_file(name, parts[0], parts[1])
    return h.send_file(path) if path else h.send_error(404)


@serves("GET", "/api/seamask")
def get_sea_mask_index(h, hub):
    try:
        with open(sea_store("seamask", "index.json"), encoding="utf-8") as f:
            index = json.load(f)
    except (OSError, ValueError):
        index = {}
    return h.send_json({"version": index.get("version", 0), **({"world": index["world"]} if index.get("world") else {})})


@serves("GET", "/api/seamask/", ".png")
def get_sea_mask(h, hub, rest):
    if rest != "world":
        return h.send_error(404)
    path = sea_store("seamask", "world.png")
    return h.send_file(path) if os.path.isfile(path) else h.send_error(404)


def tree_file(*parts):
    return mainstores.find("trees", *parts)


@serves("GET", "/api/trees/", ".json")
def get_trees(h, hub, rest):
    parts = rest.split("/")
    good = parts == ["index"] or (len(parts) == 2 and parts[0].isdigit() and parts[1].count("_") == 1
                                  and parts[1].replace("_", "").isdigit())
    path = good and tree_file(*parts[:-1], parts[-1] + ".json")
    return h.send_file(path) if path and os.path.isfile(path) else h.send_error(404)


@serves("GET", "/api/trees/shape/", ".png")
def get_tree_shape(h, hub, rest):
    parts = rest.split("/")
    good = len(parts) == 2 and parts[0].isdigit() and TILE_KEY.fullmatch(parts[1])
    path = good and tree_file("shape", parts[0], parts[1] + ".png")
    return h.send_file(path, cache=True) if path and os.path.isfile(path) else h.send_error(404)


@serves("GET", "/api/trees/roof/", ".png")
def get_tree_roof(h, hub, rest):
    parts = rest.split("/")
    good = len(parts) == 2 and parts[0].isdigit() and TILE_KEY.fullmatch(parts[1])
    path = good and tree_file("roof", parts[0], parts[1] + ".png")
    return h.send_file(path, cache=True) if path and os.path.isfile(path) else h.send_error(404)


def send_tree_sided(h, kind, rest):
    parts = rest.split("/")
    good = len(parts) == 3 and parts[0].isdigit() and parts[1].isdigit() and TILE_KEY.fullmatch(parts[2])
    path = good and tree_file(kind, parts[0], parts[1], parts[2] + ".png")
    return h.send_file(path, cache=True) if path and os.path.isfile(path) else h.send_error(404)


@serves("GET", "/api/trees/far/", ".png")
def get_tree_far(h, hub, rest):
    return send_tree_sided(h, "far", rest)


@serves("GET", "/api/trees/close/", ".png")
def get_tree_close(h, hub, rest):
    return send_tree_sided(h, "close", rest)


def road_picture(instance, col, row):
    import io
    import numpy as np
    import navstore
    from PIL import Image
    kept = navstore.load_npz(nav.road_path(instance, col, row))
    road = kept.get("road") if kept else None
    if road is None:
        return None
    rgba = np.zeros(road.shape + (4,), np.uint8)
    rgba[..., 3] = road
    buf = io.BytesIO()
    Image.fromarray(rgba, "RGBA").save(buf, "PNG")
    return buf.getvalue()


@serves("GET", "/api/trees/roads/", ".png")
def get_tree_roads(h, hub, rest):
    parts = rest.split("/")
    good = len(parts) == 2 and parts[0].isdigit() and TILE_KEY.fullmatch(parts[1])
    made = good and road_picture(int(parts[0]), *map(int, parts[1].split("_")))
    return h.send_bytes(made, TYPES[".png"], cache=True) if made else h.send_error(404)


@serves("GET", "/api/trees/models/", ".png")
def get_tree_model(h, hub, fid):
    path = fid.isdigit() and tree_file("models", f"{fid}.png")
    return h.send_file(path) if path and os.path.isfile(path) else h.send_error(404)


@serves("GET", "/worldmap/", ".jpg")
def get_worldmap(h, hub, map_id):
    art = mapzones.MAPS.get(map_id, {}).get("art") or hub.dungeons.floors.get(map_id, {}).get("art")
    return send_picture(h, art and pictures.worldmap_spec(map_id, art, hub.tiles.get("version")))


@serves("GET", "/paperup/", ".jpg")
def get_paperup(h, hub, map_id):
    m = mapzones.MAPS.get(map_id, {})
    return send_picture(h, pictures.paperup_spec(map_id, None if m.get("art") else m.get("area")))


@serves("GET", "/ui/", ".png")
def get_ui_picture(h, hub, name):
    return send_picture(h, pictures.ui_spec(name))


@serves("GET", "/map/", ".jpg")
def get_zone_art(h, hub, area):
    area = whole(area)
    if not area or not any(m.get("area") == area for m in mapzones.MAPS.values()):
        return h.send_error(404)
    return send_picture(h, pictures.zone_art_spec(area))


@serves("POST", "/api/respawns")
def post_respawns(h, hub, body):
    if not isinstance(body.get("forget"), str):
        return h.send_error(400)
    hub.respawns.forget(body["forget"])
    return h.send_json({})


@serves("POST", "/api/characters")
def post_characters(h, hub, body):
    forget, restore = body.get("forget"), body.get("restore")
    if isinstance(restore, str):
        return h.send_json({"restored": hub.characters.restore(restore)})
    if not isinstance(forget, str):
        return h.send_error(400)
    if body.get("confirm") != "FORGET":
        return h.send_error(400, "Type FORGET to take a character off the board")
    hub.characters.forget(forget)
    return h.send_json({})


@serves("POST", "/api/pending", only_here="writes Pending.lua in the game's addon folder")
def post_pending(h, hub, body):
    line = body.get("line")
    if isinstance(line, str) and line.startswith(("/ioa ", "/ioa ")) and len(line) <= 20000:
        title = body.get("guide") if isinstance(body.get("guide"), str) else ""
        page = body.get("page") if isinstance(body.get("page"), str) else ""
        what = body.get("what") if isinstance(body.get("what"), str) else ""
        paste = body.get("paste") if isinstance(body.get("paste"), str) and len(body["paste"]) <= 20000 else ""
        character = body.get("character")
        if character and character != hub.characters.current:
            return h.send_json({"written": False})
        owner = playing_char(hub) if character else playing_now(hub)
        written = bool(hub.pending) and hub.pending.set(line, owner, title[:80], page[:40], what[:12], paste)
    elif body.get("clear") is True:
        written = bool(hub.pending) and hub.pending.clear(body.get("kind") if body.get("kind") in ("go", "loop") else "go")
    else:
        return h.send_error(400)
    return h.send_json({"written": written})


@serves("POST", "/api/shared/epic", only_here="writes an epic into Shared.lua in the game's addon folder")
def post_shared_epic(h, hub, body):
    try:
        key, anchor = str(body["key"]), body.get("anchor")
        anchor = (int(anchor[0]), tenth(finite(anchor[1])), tenth(finite(anchor[2]))) if anchor else None
        parked = body.get("parked") or []
        if not isinstance(parked, list):
            raise TypeError("parked: a list of quest IDs")
        parked = {int(q) for q in parked}
        levels = body.get("questLevels") or []
        if not isinstance(levels, list):
            raise TypeError("questLevels: a list of level ranges")
        levels = quest_levels_of(key, levels)
        colours = body.get("questColours") or []
        if not isinstance(colours, list):
            raise TypeError("questColours: a list of colour names")
        colours = quest_colours_of(key, colours)
        out = body.get("dungeonsOut") or []
        if not isinstance(out, list):
            raise TypeError("dungeonsOut: a list of dungeon keys")
        out = dungeons_out_of(key, out)
        indoors = body.get("indoors")
        if not (indoors is None or isinstance(indoors, bool)):
            raise TypeError("indoors: true, false or null")
        built = body.get("built")
        if not (built is None or (isinstance(built, str) and len(built) <= 64)):
            raise TypeError("built: the token of the plan the page shows, or null")
    except (ValueError, KeyError, TypeError, IndexError):
        return h.send_error(400)
    if not hub.shared:
        return h.send_json({"started": False})
    character = body.get("character")
    if character:
        if character != hub.characters.current:
            return h.send_json({"started": False, "changed": True})
        waiting = wait_for_inputs(hub, character, key, 30 if body.get("wait") else 0)
        if waiting:
            return h.send_json({"started": False, "waiting": waiting})
    version, last, side = (hub.shared.data or {}).get("version"), hub.shared.run_start, body.get("side") is True
    try:
        started = start_fresh(hub, key, anchor, plan_mode(body.get("mode")), parked, side=side,
                              quest_levels=levels, quest_colours=colours, dungeons_out=out, built=built,
                              **indoors_kw(indoors))
    except NoRoom as full:
        return h.send_json({"started": False, "full": list(full.args)})
    log_note(f"page start {key}{' side by side' if side else ''}: click {body.get('click')}, "
             f"{'sent again' if body.get('again') is True else 'first send'}, "
             f"table at version {version}, last start written {last}, started {started}")
    if started is None:
        return h.send_error(404)
    return h.send_json({"started": started})


@serves("POST", "/api/shared/mode", only_here="has the epic's plan in Shared.lua written again its new way")
def post_shared_mode(h, hub, body):
    key, mode = body.get("key"), body.get("mode")
    if not isinstance(key, str) or not key or mode not in ("safe", "fight", "any"):
        return h.send_error(400)
    return h.send_json({"asked": bool(hub.watch) and hub.watch.ask_mode(key, mode, playing_char(hub))})


@serves("POST", "/api/shared/stop", only_here="marks the epic closed in Shared.lua in the game's addon folder")
def post_shared_stop(h, hub, body):
    key = body.get("key")
    done = bool(hub.shared) and hub.shared.close_epic(str(key) if key else None, by="page", char=playing_char(hub))
    return h.send_json({"stopped": done})


@serves("POST", "/api/shared/open", only_here="marks the epic open again in Shared.lua in the game's addon folder")
def post_shared_open(h, hub, body):
    key = body.get("key")
    if not isinstance(key, str) or not key:
        return h.send_error(400)
    if not hub.shared:
        return h.send_json({"opened": False})
    me = playing_char(hub)
    if hub.shared.open_epic(key, by="page", char=me):
        return h.send_json({"opened": True})
    side, at = hub.shared.epic_of(key, me)
    room, running = hub.shared.side_room(me, key) if side and at is not None else (True, [])
    return h.send_json({"opened": False, **({} if room else {"full": running})})


@serves("POST", "/api/shared/pick", only_here="keeps a crafting epic's pick in Shared.lua in the game's addon folder")
def post_shared_pick(h, hub, body):
    key, item, way = body.get("key"), body.get("item"), body.get("way")
    if not isinstance(key, str) or not key or not isinstance(item, int) or way not in crafting.WAYS:
        return h.send_error(400)
    return h.send_json({"set": bool(hub.shared) and hub.shared.set_pick(key, item, way, char=playing_char(hub))})


@serves("POST", "/api/shared/back", only_here="writes the epic set aside back into Shared.lua in the game's addon folder")
def post_shared_back(h, hub, body):
    return h.send_json({"back": bool(hub.shared) and hub.shared.back()})


@serves("GET", "/api/saved")
def get_saved(h, hub):
    kind = h.query().get("kind")
    if kind not in ("quests", "profs"):
        return h.send_error(400)
    return h.send_json({"plans": saved_plans(hub, kind == "profs")})


@serves("POST", "/api/saved/open", only_here="writes a saved plan into Shared.lua in the game's addon folder")
def post_saved_open(h, hub, body):
    key = body.get("key")
    if not isinstance(key, str) or not key:
        return h.send_error(400)
    if not hub.shared:
        return h.send_json({"opened": False})
    return h.send_json(open_saved(hub, key))


@serves("POST", "/api/saved/delete", only_here="deletes a saved plan, and writes Shared.lua when one was kept closed there")
def post_saved_delete(h, hub, body):
    key, char = body.get("key"), body.get("char")
    if not isinstance(key, str) or not key or not isinstance(char, dict) or not isinstance(char.get("name"), str):
        return h.send_error(400)
    got = hub.shared.drop_saved(key, char) if hub.shared else None
    return h.send_json({"deleted": got == "gone", "running": got == "running"})


@serves("POST", "/api/addons", fetches="the addons' install and updates: Check addons now",
        only_here="installs and updates the addons in the game's addon folder")
def post_addons(h, hub, body):
    if hub.addons:
        hub.addons.check_now()
    return h.send_json({"started": bool(hub.addons)})


@serves("POST", "/api/pack", only_here="writes a pack into your Downloads or reads one in, long work")
def post_pack(h, hub, body):
    if body.get("do") == "import":
        path = str(body.get("path") or "").strip().strip('"')
        if not os.path.isfile(path):
            return h.send_json({"started": False, "message": "There is no file at that path"})
        started = hub.pack.import_(path)
    else:
        started = hub.pack.export()
    return h.send_json({"started": started})


@serves("POST", "/api/rebuild", fetches="the pipeline itself: Check sources now and Rebuild everything, in the Sources drawer",
        only_here="starts the pipeline, long work")
def post_rebuild(h, hub, body):
    what = body.get("what")
    started = hub.rebuilder.start("rebuild asked for on the page", "sources" if what == "sources" else None) if hub.rebuilder else False
    return h.send_json({"started": started})


@serves("POST", "/api/wish", only_here="writes the starred loot into Shared.lua in the game's addon folder")
def post_wish(h, hub, body):
    if not isinstance(body.get("toggle"), int) or isinstance(body["toggle"], bool):
        return h.send_error(400)
    stars = hub.dungeons.toggle_wish(hub.characters.current, body["toggle"])
    if stars is None:
        return h.send_error(409)
    share_stars(hub)
    hub.publish()
    return h.send_json(stars)


def moved_warnings(moved):
    if not isinstance(moved, dict) or not all(
            isinstance(d, dict) and isinstance(d.get("sig"), str) and d["sig"].startswith("low|") and isinstance(d.get("todo"), str)
            for d in moved.values()):
        return None
    return {k[:200]: {"sig": d["sig"][:40], "todo": d["todo"][:200]} for k, d in moved.items()}


@serves("POST", "/api/todo", only_here="writes the quiet warnings into Shared.lua in the game's addon folder")
def post_todo(h, hub, body):
    moved = moved_warnings(body["dismiss"]) if "dismiss" in body else {}
    if moved is None:
        return h.send_error(400)
    with todo_lock:
        todo = load_todo()
        if isinstance(body.get("silence"), str):
            todo["silenced"][body["silence"]] = str(body.get("label", body["silence"]))[:200]
        if isinstance(body.get("unsilence"), str):
            todo["silenced"].pop(body["unsilence"], None)
        todo["dismissed"].update(moved)
        if isinstance(body.get("unmove"), str):
            todo["dismissed"].pop(body["unmove"], None)
        save_todo(todo)
        if getattr(hub, "moves", None):
            hub.moves.took(todo)
        if hub.shared:
            try:
                hub.shared.set_quiet(quiet_table(todo))
            except OSError:
                log_error("writing the quiet warnings into Shared.lua")
    if ("silence" in body or "unsilence" in body) and getattr(hub, "watch", None):
        hub.watch.poke()
    return h.send_json(todo_answer(todo))


ART = os.path.join(WEB, "art")
ART_NAME = set("abcdefghijklmnopqrstuvwxyz0123456789-")


def art_names(folder=ART):
    try:
        files = os.listdir(folder)
    except OSError:
        return []
    names = (f[:-4].lower() for f in files if f.lower().endswith(".png"))
    return sorted(n for n in names if n and set(n) <= ART_NAME)


class PageServer(ThreadingHTTPServer):
    request_queue_size = socket.SOMAXCONN
    allow_reuse_address = False
    daemon_threads = True


def make_handler(hub):
    if getattr(hub, "indoors", None) is None:
        hub.indoors = Indoors()

    class Handler(BaseHTTPRequestHandler):
        timeout = 30

        def log_message(self, fmt, *args):
            pass

        def refused(self):
            host = self.headers.get("Host") or ""
            name = host[1:host.find("]")] if host.startswith("[") else host.rsplit(":", 1)[0]
            if name and name.lower() not in MY_NAMES:
                try:
                    ipaddress.ip_address(name)
                except ValueError:
                    return "Ask by this PC's address"
            if self.headers.get("Sec-Fetch-Site") in ("cross-site", "same-site") and not (
                    self.command == "GET" and self.headers.get("Sec-Fetch-Dest") == "document"
                    and page_file(self.path.split("?")[0])):
                return "Not from another site"
            if self.command == "POST":
                if not (self.headers.get("Content-Type") or "").startswith("application/json"):
                    return "Send JSON"
            route = route_for(self.command, self.path.split("?")[0])[0]
            if getattr(route, "only_here", None) and not ipaddress.ip_address(self.client_address[0]).is_loopback:
                return "Only from this PC"
            return None

        def query(self):
            return {k: v[0] for k, v in parse_qs(self.path.partition("?")[2]).items()}

        def drained(self):
            n = whole(self.headers.get("Content-Length") or "0", 0)
            if not 0 < n <= MAX_BODY:
                return
            was = self.connection.gettimeout()
            self.connection.settimeout(DRAIN_S)
            try:
                while n > 0:
                    got = self.rfile.read1(min(n, 65536))
                    if not got:
                        break
                    n -= len(got)
            finally:
                self.connection.settimeout(was)

        def read_json(self, most=MAX_BODY):
            n = whole(self.headers.get("Content-Length") or "0", -1)
            if not 0 <= n <= most:
                self.send_error(413 if n > most else 400)
                return None
            try:
                body = json.loads(self.rfile.read(n) or b"{}")
            except ValueError:
                body = None
            if not isinstance(body, dict):
                self.send_error(400, "A JSON object")
                return None
            return body

        def failed(self, where):
            log_error(where)
            with contextlib.suppress(OSError):
                self.send_error(500)

        def send_bytes(self, body, ctype, cache=False, status=200, tag=None):
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            stamped = "v" in self.query()
            if tag:
                self.send_header("ETag", tag[0])
                self.send_header("Last-Modified", tag[1])
            self.send_header("Cache-Control", "no-cache" if tag else ("max-age=31536000, immutable" if stamped else "max-age=86400") if cache else "no-store")
            self.end_headers()
            self.wfile.write(body)

        def send_json(self, body, status=200, cache=False):
            self.send_bytes(jsontext.dumps(body).encode(), TYPES[".json"], cache, status)

        def send_lines(self, parts):
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            for part in parts:
                self.wfile.write(jsontext.dumps(part).encode() + b"\n")
                self.wfile.flush()

        def send_file(self, path, cache=False, checked=False):
            ext = os.path.splitext(path)[1]
            tag = None
            if checked:
                st = os.stat(path)
                tag = (f'"{st.st_size:x}-{st.st_mtime_ns:x}"', email.utils.formatdate(st.st_mtime, usegmt=True))
                if tag[0] in (self.headers.get("If-None-Match") or "") or self.headers.get("If-Modified-Since") == tag[1]:
                    self.send_response(304)
                    self.send_header("ETag", tag[0])
                    self.send_header("Last-Modified", tag[1])
                    self.send_header("Cache-Control", "no-cache")
                    self.end_headers()
                    return
            with open(path, "rb") as f:
                self.send_bytes(f.read(), TYPES.get(ext, "application/octet-stream"), cache, tag=tag)

        def send_web_file(self, path):
            local = os.path.normpath(os.path.join(WEB, path.lstrip("/")))
            if local.startswith(os.path.join(WEB, "")) and os.path.isfile(local):
                return self.send_file(local)
            self.send_error(404)

        def do_GET(self):
            path = self.path.split("?")[0]
            why = self.refused()
            if why:
                return self.send_error(403, why)
            try:
                route, rest = route_for("GET", path)
                with reading_stores(route):
                    if path == "/":
                        return self.send_page()
                    dv = getattr(hub, "dev", None)
                    if dv and dv.get(self, path):
                        return
                    if route:
                        return route(self, hub, *rest)
                    self.send_web_file(path)
            except storedonly.NotStored:
                with contextlib.suppress(OSError):
                    self.send_error(404, "Not stored yet")
            except (ConnectionError, TimeoutError):
                pass
            except OSError as e:
                with contextlib.suppress(OSError):
                    self.send_error(502, str(e))
            except Exception:
                self.failed(f"GET {path}")

        def do_POST(self):
            where = self.path.split("?")[0]
            why = self.refused()
            if why:
                with contextlib.suppress(OSError):
                    self.drained()
                return self.send_error(403, why)
            try:
                dv = getattr(hub, "dev", None)
                body = self.read_json((dv.body_limit(where) if dv else None) or MAX_BODY)
                if body is None:
                    return
                route, rest = route_for("POST", where)
                with reading_stores(route):
                    if route:
                        return route(self, hub, body, *rest)
                    if dv and dv.post(self, where, body):
                        return
                    self.send_error(404)
            except storedonly.NotStored:
                with contextlib.suppress(OSError):
                    self.send_error(404, "Not stored yet")
            except (ConnectionError, TimeoutError):
                pass
            except Exception:
                self.failed(f"POST {where}")

        def send_page(self):
            with open(os.path.join(WEB, "index.html"), "rb") as f:
                page = f.read()
            page = page.replace(b'<meta name="page-version" content="">',
                                f'<meta name="page-version" content="{updates.page_version()}">'.encode())
            page = page.replace(b'<html lang="en" data-art="">', f'<html lang="en" data-art="{" ".join(art_names())}">'.encode())
            dv = getattr(hub, "dev", None)
            return self.send_bytes(dv.page(self, page) if dv else page, TYPES[".html"])

        def stream(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            seen = -1
            pages = getattr(hub, "pages", None)
            if pages:
                pages.opened()
            try:
                while True:
                    with hub.cond:
                        hub.cond.wait_for(lambda: hub.version != seen, timeout=5)
                    version, message = hub.encoded()
                    if version == seen:
                        self.wfile.write(b": keepalive\n\n")
                    else:
                        self.wfile.write(message)
                        seen = version
                    self.wfile.flush()
            except (ConnectionError, BrokenPipeError, OSError):
                return
            finally:
                if pages:
                    pages.closed()

    return Handler
