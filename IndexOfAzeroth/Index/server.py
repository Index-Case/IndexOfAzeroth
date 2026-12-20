# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import thispc
thispc.answer()

import argparse
import os
import sys
import time

import appwindow
import minimap_track
import trackdots
from addons import AddonManager, AddonState
from dungeons import share_stars
import storedonly
import game
import pricesclient
from clientrunner import ClientRunner
from pending import Pending, addon_folder
from meterfile import MeterFile
from pvp import KillerHistory
from shared import Shared, quiet_table
import stepplaces
from warnmoves import WarnMoves
from gamedata import load_todo
from gamedata import mend
from updates import Updates
import updatenews
from pack import Pack, apply_staged
from epicwatch import EpicWatch
from nextzones import NextZones
import questplan
import storewriter
from serverlog import ASK_WAIT, log_error, log_note, log_threads, start_thread, watch_answers
from planning import (QuestPicks, covered_points, ground_sides, indoor_points, dress_epic, ends_finder, passing_finder, epic_context, plan_epic, reward_finder,
                      plan_ways, group_levels, shared_ground_finder, shared_route_finder, shared_way_finder, spells_building,
                      table_spawns, unknown_giver, warm_paths, resume_stretches, stretch_end, go_on, planning_busy)
from strip import strip_loop
from npcs import warm_npcs
from handler import TYPES, PageServer, make_handler, whole
from hub import Hub, reload_data, share_nodes, share_prices, share_watch
from layers import lay_gathered
import nav
from navfill import Fill
import upgradefinds
import countingcraft
import profearn
import grindbar
import snipefinds
import walksahead
import workers

ROOT = os.path.dirname(os.path.abspath(__file__))


def wtf_or_none():
    try:
        return game.wtf_dir()
    except game.GameNotFound:
        return None


def screenshots_or_none():
    try:
        return game.screenshots_dir()
    except game.GameNotFound:
        return None


def dev_module():
    path = game.dev_hooks()
    if not path:
        return None
    import importlib.util
    if game.DEV_DIR not in sys.path:
        sys.path.insert(0, game.DEV_DIR)
    spec = importlib.util.spec_from_file_location("dev_serve", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_dev(hub, dev):
    return dev.Hooks(hub, TYPES, whole) if dev else None


def start_tracker(hub):
    if not minimap_track.ON:
        return None
    from capture import WindowRegion
    tracker = minimap_track.MinimapTracker(hub, WindowRegion())
    start_thread("minimap tracker", tracker.run)
    return tracker


def start_dots(hub):
    if not trackdots.ON:
        return None
    from capture import WindowRegion
    reader = trackdots.DotReader(hub, WindowRegion(), changed=lambda: lay_gathered(hub.world, hub.gathered.all))
    start_thread("minimap dots", reader.run)
    return reader




PIPELINE, SERVING, RELEASE, PLAYED, KEYED = "pipeline", "serving", "release", "played", "keyed"
JOBS = {
    "patch notes": PIPELINE,
    "rebuild": PIPELINE,
    "addon manager": PIPELINE,
    "navigation fill": PIPELINE,
    "client runner": RELEASE,
    "addons read": RELEASE,
    "path warm-up": SERVING,
    "walks ahead": PLAYED,
    "upgrade finds": SERVING,
    "crafting ahead": SERVING,
    "professions ahead": SERVING,
    "snipe finds": SERVING,
    "NPC book": SERVING,
    "developer's additions": SERVING,
    "auction scans saved": SERVING,
    "prices service": KEYED,
    "group server": SERVING,
    "level ups saved": SERVING,
    "talent ranks saved": SERVING,
    "money record saved": SERVING,
    "day recording": SERVING,
    "epic watcher": SERVING,
    "plan stretches": SERVING,
    "quest book": SERVING,
    "strip reader": SERVING,
    "minimap dots": SERVING,
    "answer watch": SERVING,
}
AFTER_ZONES = frozenset({"patch notes", "rebuild", "addon manager", "navigation fill", "client runner", "addons read",
                         "path warm-up", "walks ahead", "upgrade finds", "crafting ahead", "professions ahead",
                         "snipe finds", "NPC book", "plan stretches", "auction scans saved", "money record saved",
                         "level ups saved", "talent ranks saved"})
PIPELINE_ENV = "DGG_PIPELINE"


def pipeline_on(dev, asked=False, root=None, env=None):
    env = os.environ if env is None else env
    return bool(dev) and (game.writes_game(root) or bool(asked) or env.get(PIPELINE_ENV) == "1")


def jobs_on(pipeline, release=False, played=False, keyed=False):
    return {job for job, kind in JOBS.items() if kind == SERVING or (kind == PIPELINE and pipeline)
            or (kind == RELEASE and release) or (kind == PLAYED and played) or (kind == KEYED and keyed)}


def start_job(on, job, target, args=(), kwargs=None):
    if job not in on:
        return None
    return start_thread(job, target, args, kwargs)


def start_jobs(on, jobs, zones_set):
    for job in jobs:
        if job[0] not in AFTER_ZONES:
            start_job(on, *job)
    later = [job for job in jobs if job[0] in AFTER_ZONES and job[0] in on]

    def after():
        began = time.perf_counter()
        zones_set.wait()
        for job in later:
            start_job(on, *job)
        log_note(f"the jobs after the zone tables started {time.perf_counter() - began:.1f} s after listening: "
                 + ", ".join(job[0] for job in later))
    if later:
        start_thread("jobs after the zone tables", after)


def background_work(hub):
    rebuilder, fill = getattr(hub, "rebuilder", None), getattr(hub, "navfill", None)
    runner, meter = getattr(hub, "clientrunner", None), getattr(hub, "meterdays", None)
    return bool((rebuilder and rebuilder.running.locked()) or (fill and fill.running()) or nav.ACTIVITY.now()["working"]
                or (runner and runner.running.locked()) or (meter and meter.running()) or spells_building())




class StartClock:
    def __init__(self, now=time.perf_counter):
        self.now, self.begun = now, now()
        self.at, self.parts = self.begun, []

    def mark(self, part):
        t = self.now()
        self.parts.append((part, t - self.at))
        self.at = t

    def line(self):
        said = ", ".join(f"{part} {secs:.1f} s" for part, secs in self.parts)
        return f"the Index's start: {self.at - self.begun:.1f} s ({said})"


def main():
    workers.hold_all()
    workers.take_over()
    clock = StartClock()
    jobs = []
    later = lambda *job: jobs.append(job)
    dev = dev_module()
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--lan", action="store_true")
    ap.add_argument("--window", action="store_true", help="open the page in its own window (appwindow.py) once serving")
    ap.add_argument("--on-close", choices=("keep", "stop"), default=appwindow.ON_CLOSE["dev" if dev else "release"],
                    help="what closing the last window does to the server: the dev copy keeps it, a release stops it")
    ap.add_argument("--pipeline", action="store_true",
                    help="run the rebuild pipeline from a git worktree too, for a builder's test (also DGG_PIPELINE=1)")
    if dev:
        dev.arguments(ap)
    args = ap.parse_args()
    stand_in = dev.stand_in(args) if dev else None
    host = "0.0.0.0" if args.lan else "127.0.0.1"
    server = PageServer((host, args.port), None, bind_and_activate=False)
    try:
        if appwindow.take_port(args.port) != "free":
            raise OSError("the port is held")
        server.server_bind()
    except OSError as e:
        server.server_close()
        if args.window:
            appwindow.open_window(appwindow.page_url(args.port))
            return
        raise SystemExit(f"The Index of Azeroth can't have port {args.port}: {e}")
    clock.mark("the port")

    workers.room_for("the Index's start", say=log_note)
    clock.mark("memory")
    game.keep_lead()
    log_threads()
    applied = apply_staged()
    nav.wm.serve_built()
    pipeline = pipeline_on(dev, args.pipeline)
    on = set() if stand_in else jobs_on(pipeline, release=not dev, played=walksahead.on(), keyed=game.writes_game())
    clock.mark("before the data")
    hub = Hub()
    workers.freeze_alive()
    clock.mark("the data")
    hub.navfill = Fill(log_error)
    if "navigation fill" in on:
        hub.paths.terrain.wanted = hub.navfill.want
    hub.rebuilder = hub.clientrunner = hub.tracker = hub.trackdots = hub.addons = hub.pending = hub.shared = hub.meterfile = hub.watch = None
    hub.moves = WarnMoves()
    hub.moves.took(load_todo())
    hub.updates = Updates(hub, lambda: addon_folder(game.addons_dir), log_error,
                          version=updatenews.running_version(game.RELEASE_LIST),
                          stop=lambda: hub.pages.for_update(held=lambda: planning_busy(hub)))
    hub.updates.start()
    hub.pack = Pack(applied, log_error)
    hub.dev = load_dev(hub, dev)
    clock.mark("the updates and the developer's additions")
    if stand_in:
        stand_in(hub)
    else:
        hub.tracker = start_tracker(hub)
        hub.trackdots = start_dots(hub)
        if pipeline:
            hub.patches = dev.PatchNotes(hub)
            hub.rebuilder = dev.Rebuilder(hub, lambda: reload_data(hub), on_client=hub.patches.see_build)
        clock.mark("the pipeline")
        later("rebuild", hub.rebuilder and hub.rebuilder.watch)
        if "client runner" in on:
            hub.clientrunner = ClientRunner(hub, lambda: reload_data(hub))
        later("client runner", hub.clientrunner and hub.clientrunner.watch)
        if pipeline:
            hub.addons = AddonManager(hub, lambda: hub.rebuilder.start("an addon installed", "sources"),
                                      site=dev.AddonSite())
        elif "addons read" in on:
            hub.addons = AddonState(hub)
        clock.mark("the addons")
        later("path warm-up", warm_paths, (hub,))
        later("navigation fill", hub.navfill.watch)
        later("NPC book", warm_npcs, (hub,))
        later("addon manager", hub.addons and hub.addons.watch)
        later("addons read", hub.addons and hub.addons.watch)
        later("patch notes", hub.patches and hub.patches.watch)
        clock.mark("the first jobs")
        if hub.dev and hasattr(hub.dev, "started") and "developer's additions" in on:
            hub.dev.started(hub, log_error, pipeline=pipeline)
        clock.mark("the developer's parts")
        later("auction scans saved", hub.auction.watch_saved, (wtf_or_none, log_error))
        later("prices service", pricesclient.watch, (hub, hub.prices))
        later("group server", hub.groupserver.run)
        later("money record saved", hub.ledger.watch_saved, (wtf_or_none, log_error))
        later("level ups saved", hub.levelreports.watch_saved, (wtf_or_none, log_error),
                  {"shots_dir": screenshots_or_none})
        later("talent ranks saved", hub.talentranks.watch_saved, (wtf_or_none, log_error))
        later("day recording", hub.dayrecord.watch, (), {"log_error": log_error})
        clock.mark("the saved files' watches")
        hub.pending = Pending(game.game_addons_dir, os.path.join(ROOT, "data", "pending.json"))
        hub.shared = Shared(game.game_addons_dir, os.path.join(ROOT, "data", "shared.json"))
        hub.meterfile = MeterFile(hub.dayrecord, game.game_addons_dir,
                                  lambda: hub.characters.current if hub.characters.confirmed() is not None else None,
                                  loaded=lambda: hub.updates.loaded_at, log_error=log_error,
                                  class_id=lambda: (hub.characters.playing() or {}).get("classId"))
        hub.dayrecord.followers.append(hub.meterfile)
        hub.dayrecord.followers.append(KillerHistory(hub.pvp, lambda: hub.characters.current, hub.shared.set_killers))
        clock.mark("the game's files")
        hub.shared.failed = lambda: log_error("a plan's way")
        hub.shared.noted = lambda line: log_note(f"a plan's step {line}")
        hub.shared.find_ground = shared_ground_finder(hub)
        hub.shared.find_danger = lambda inst, pts: hub.dangerous.careful(
            inst, pts, ((hub.status or {}).get("strs") or {}).get("faction") or None)
        hub.shared.find_covered = lambda inst, pts: covered_points(hub, inst, pts)
        hub.shared.find_indoor = lambda inst, pts: indoor_points(hub, inst, pts)
        hub.shared.find_sides = lambda inst, pts: ground_sides(hub, inst, pts)
        hub.shared.find_mend = lambda: mend(*hub.characters.moves_said())
        hub.shared.find_height = hub.heights_seen.height
        hub.shared.find_place = stepplaces.place_finder(hub)
        hub.shared.find_rewards = reward_finder(hub)
        hub.shared.find_ends = ends_finder(hub)
        hub.shared.find_passing = passing_finder(hub)
        hub.shared.find_spawns = table_spawns(hub, lambda: ((hub.status or {}).get("strs") or {}).get("faction") or None)
        clock.mark("the plan's finders")
        for name, keep in (("Pending.lua", hub.pending), ("Shared.lua", hub.shared), ("MeterDetail.lua", hub.meterfile)):
            try:
                keep.ensure()
            except OSError:
                log_error(f"setting up {name}")
        clock.mark("the game's files set up")
        hub.moves.shared = hub.shared
        hub.groupsync.take_up()
        try:
            hub.shared.set_quiet(quiet_table(load_todo()))
        except OSError:
            log_error("writing the quiet warnings into Shared.lua")
        try:
            share_watch(hub)
        except OSError:
            log_error("writing the watch list into Shared.lua")
        share_stars(hub)
        share_nodes(hub)
        share_prices(hub)
        clock.mark("the addon's lists")
        hub.watch = EpicWatch(hub.shared, lambda key, anchor, parked, kept, indoors=None, others=():
                              (lambda e: None if e and e.get("waiting") else e)(plan_epic(hub, key, anchor, parked,
                                                                                         kept=kept, indoors=indoors,
                                                                                         others=others)),
                              lambda key, epic, at, **how: dress_epic(hub, key, epic, at, **how),
                              lambda mode: shared_way_finder(hub, mode), lambda: epic_context(hub), log_error,
                              lambda mode: shared_route_finder(hub, mode), answers=hub.offers, unknown=unknown_giver,
                              rewards=QuestPicks(hub),
                              nexts=NextZones(hub),
                              reckon=lambda steps, others=(): group_levels(hub, steps, others=others),
                              group=hub.groupsync.owned, hand_out=hub.groupsync.hand_out,
                              ways=lambda start=None, indoors=None: plan_ways(hub, start=start, indoors=indoors),
                              stretch_end=lambda plan, here: stretch_end(hub, plan, here),
                              go_on=lambda key, mode, ask, before: start_thread("plan stretches", go_on,
                                                                                (hub, key, mode, ask, before)),
                              noted=lambda line: log_note(f"a long plan {line}"))
        clock.mark("the plan's watcher")
        later("epic watcher", storedonly.stored_only()(hub.watch.run))
        later("plan stretches", storedonly.stored_only()(resume_stretches), (hub,))
        hub.ahead = walksahead.Ahead(hub)
        later("walks ahead", storedonly.stored_only()(hub.ahead.watch))
        hub.finds = upgradefinds.Finds(hub)
        later("upgrade finds", storedonly.stored_only()(hub.finds.watch))
        hub.snipes = snipefinds.Snipes(hub)
        later("snipe finds", storedonly.stored_only()(hub.snipes.watch))
        hub.crafting = countingcraft.Ahead(hub)
        later("crafting ahead", storedonly.stored_only()(hub.crafting.watch))
        hub.professions = profearn.Ahead(hub)
        later("professions ahead", storedonly.stored_only()(hub.professions.watch))
        hub.grindbar = grindbar.Bar(hub)
        later("grinding bar ahead", storedonly.stored_only()(hub.grindbar.watch))
        later("quest book", questplan.book)
        later("strip reader", storedonly.stored_only()(strip_loop), (hub,))
    storewriter.on_write_error(lambda path: log_error(f"saving {os.path.basename(path)}"))
    clock.mark("the last jobs")
    server.RequestHandlerClass = make_handler(hub)
    server.server_activate()
    clock.mark("listening")
    start_jobs(on, jobs, hub.zones_set)
    clock.mark("the background jobs started")
    log_note(clock.line())
    start_job(on, "answer watch", watch_answers, (lambda: appwindow.answers(args.port, 4 * ASK_WAIT),))
    hub.pages = appwindow.Pages(stop=(lambda: server.shutdown()) if args.on_close == "stop" else None,
                                busy=lambda: background_work(hub), closing=lambda: updatenews.tell_closed(ROOT))
    if args.window:
        start_thread("app window", appwindow.open_window, (appwindow.page_url(args.port),))
    print(f"The Index of Azeroth on http://localhost:{args.port}" + (" and your LAN address" if args.lan else ""))
    server.serve_forever()
    ended(hub)


def ended(hub, flush=storewriter.flush_later, leave=os._exit):
    if getattr(hub, "ahead", None):
        hub.ahead.stop()
    try:
        flush()
    finally:
        log_note("the Index stopped")
        leave(0)


if __name__ == "__main__":
    main()
