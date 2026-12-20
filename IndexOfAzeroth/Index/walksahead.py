# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import contextlib
import multiprocessing
import os
import threading
import time
import traceback

import carried
import game
import nav
import workers
from serverlog import log_error, log_note

ENV = "DGG_WALKSAHEAD"
LOOK = 5.0
STEP = 0.25
AWAY = 60.0
NEXT_NEAR = 0.8
REORDER = 500.0
HOLD_SHARE, DROP_SHARE = 0.85, 0.90
SUMMARY = "ahead.json"
DONE = "ahead_done.json"
FAILURES_KEPT = 10
FOUND_KEPT, FOUND_POINTS, WATCHED_FOR = 400, 400, 10.0
FOUND_SENT = 40


def on(root=None, env=None):
    env = os.environ if env is None else env
    return game.writes_game(root) or env.get(ENV) == "1"


def summary_read(folder=None):
    import mainstores
    import store
    folder = nav.ways_folder() if folder is None else folder
    return store.load_json(mainstores.standing(os.path.join(folder, SUMMARY)), None) if folder else None


class Found:

    def __init__(self, clock=time.monotonic):
        import collections
        self.clock, self.lock = clock, threading.Lock()
        self.ways = collections.deque(maxlen=FOUND_KEPT)
        self.n, self.until = 0, 0.0

    def add(self, instance, way):
        if self.clock() >= self.until or not isinstance(way, dict):
            return
        points = way.get("points") or ()
        if len(points) < 2:
            return
        every = -(-len(points) // FOUND_POINTS)
        thin = list(points[::every]) + ([points[-1]] if (len(points) - 1) % every else [])
        drawn = [[round(p[0]), round(p[1])] for p in thin]
        with self.lock:
            self.n += 1
            self.ways.append({"n": self.n, "i": instance, "way": drawn})

    def since(self, n):
        with self.lock:
            self.until = self.clock() + WATCHED_FOR
            newer = [w for w in self.ways if w["n"] > n]
            return {"n": self.n, "ways": newer[-FOUND_SENT:]}


FOUND = Found()


def memory_use(memory=workers.commit):
    got = memory()
    if not got or not got[1]:
        return None
    return 1.0 - got[0] / got[1]


def ring_levels(level, cap, near_next):
    def ring(at):
        if near_next and at == level + 1:
            return -1
        return 2 * abs(at - level) - (at > level)
    return sorted(range(1, cap + 1), key=ring)


def queue(open_epic, level, cap, zones_at, near_next, speed_at=None):
    seen = set()

    def fresh(asking):
        if asking[0] and asking not in seen:
            seen.add(asking)
            return True
        return False
    levels = ring_levels(level, cap, near_next)
    for at in (level, level + 1):
        if at <= cap and fresh((open_epic, at)):
            yield open_epic, at
    if speed_at and fresh((speed_at(level), level)):
        yield speed_at(level), level
    for at in levels:
        for key in zones_at(at):
            if fresh((key, at)):
                yield key, at
    for at in levels if speed_at else ():
        key = speed_at(at)
        if fresh((key, at)):
            yield key, at


class Seen:

    def __init__(self, hub, level):
        self.__dict__.update(_hub=hub, _level=level)

    def __getattr__(self, name):
        return getattr(self._hub, name)

    @property
    def state(self):
        state = self._hub.state
        if not state or state.get("level") == self._level:
            return state
        return {**state, "level": self._level, "xp": 0}


def found(paths, to_hand, args, kwargs):
    with nav.to_hand(on_disk=to_hand == "disk") if to_hand else contextlib.nullcontext():
        return paths.find(*args, **kwargs)


def lane_process(conn):
    import storewriter
    import waystore
    waystore.ROLE = "lane"
    workers._priority(workers.BELOW_NORMAL)
    nav.wm.serve_built()
    paths = nav.Paths()
    held, seen = {}, {}

    def back(*ask):
        conn.send(ask)
        return conn.recv()

    def populated(inst):
        if inst not in seen:
            got = back("populated", inst, held[inst][0] if inst in held else None)
            if got[0] == "new":
                held[inst] = got[1:]
            seen[inst] = held[inst][1]
        return seen[inst]

    paths.populated_of = populated
    paths.room_indoors = lambda *spot: back("indoors", spot)[1]
    while True:
        try:
            ask = conn.recv()
        except (EOFError, OSError):
            break
        if ask[0] == "stop":
            break
        if ask[0] == "tables":
            paths.set_tables(**ask[1])
            continue
        _, switches, to_hand, args, kwargs = ask
        seen.clear()
        kept = waystore.puts()
        try:
            way = carried.Carried(found, switches)(paths, to_hand, args, kwargs)
            answer = ("found", way, paths.rules, waystore.puts() - kept)
        except nav.NotBuilt as e:
            answer = ("unbuilt", e.what)
        except Exception as e:
            e.add_note("Raised in the walks ahead process:\n" + "".join(traceback.format_exception(e)).rstrip())
            answer = ("raised", e)
        try:
            conn.send(answer)
        except Exception as e:
            conn.send(("raised", RuntimeError(f"{type(e).__name__}: {e}")))
    storewriter.flush_later()
    waystore.close_all()


def start_process(conn, target=lane_process):
    process = multiprocessing.get_context("spawn").Process(target=target, args=(conn,), name="walks ahead",
                                                           daemon=True)
    process.start()
    workers.end_with_me(process.sentinel)
    conn.close()
    return process


class Lane:

    def __init__(self, hub, wanted=lambda: True, hold=lambda: False, start=start_process, sleep=time.sleep,
                 drop=lambda: False, pool=None):
        self.hub, self.wanted, self.hold, self.start, self.sleep, self.drop = hub, wanted, hold, start, sleep, drop
        self.pool = pool
        self.lock = threading.Lock()
        self.off = False
        self.gone = False
        self.process = self.conn = self.rules = None
        self.wilds = {}
        self.asks, self.waited, self.kept = 0, 0.0, 0

    def wait(self):
        import planning
        began = time.monotonic()
        while True:
            if self.off or not self.wanted():
                self.off = True
                raise planning.AheadOff()
            if self.process is not None and self.drop():
                self.down(kill=True)
            if not self.hold():
                self.waited += time.monotonic() - began
                return
            if self.process is not None and time.monotonic() - began > AWAY:
                self.down()
            self.sleep(STEP)

    def going(self, *progress):
        with self.lock:
            self.wait()

    def up(self):
        if self.process is None:
            self.conn, theirs = multiprocessing.get_context("spawn").Pipe()
            self.process = self.start(theirs)
            self.rules = None
        return self.conn

    def down(self, kill=False):
        process, conn, self.process, self.conn = self.process, self.conn, None, None
        self.wilds.clear()
        if process is None:
            return
        with contextlib.suppress(Exception):
            if not kill:
                conn.send(("stop",))
                process.join(15)
        with contextlib.suppress(Exception):
            if process.is_alive():
                process.terminate()
            conn.close()

    def stop(self):
        self.off = True
        process = self.process
        with contextlib.suppress(Exception):
            if process is not None:
                process.terminate()

    def find(self, *args, **kwargs):
        import planning
        with self.lock:
            got, rules = None, None
            while got is None:
                self.wait()
                paths = self.hub.paths
                rules = paths.rules
                try:
                    got = self.asked(paths, rules, args, kwargs)
                except (EOFError, OSError):
                    self.gone = not self.off
                    self.down(kill=True)
                    self.off = True
                    raise planning.AheadOff() from None
            self.asks += 1
            if got[0] == "unbuilt":
                raise nav.NotBuilt(got[1])
            if got[0] == "raised":
                raise got[1]
            if got[2] != rules:
                self.down(kill=True)
                self.off = True
                log_note("walks ahead: the lane's walk rules differ from the Index's, the asking is called off")
                raise planning.AheadOff()
            self.kept += got[3] if len(got) > 3 else 0
            FOUND.add(args[0] if args else kwargs.get("instance"), got[1])
            return got[1]

    def asked(self, paths, rules, args, kwargs):
        conn = self.up()
        if rules != self.rules:
            tables = paths.walk_tables
            conn.send(("tables", {"zone_levels": tables["zone_levels"], "capitals": tables["capitals"],
                                  "gait": tables.get("gait")}))
            self.rules = rules
        conn.send(("find", carried.values(), nav._to_hand.get(), args, kwargs))
        while True:
            while not conn.poll(STEP):
                if self.off or not self.process.is_alive():
                    raise EOFError
                if self.drop():
                    self.down(kill=True)
                    return None
            got = conn.recv()
            if got[0] == "populated":
                wilds = paths.populated_of(got[1]) if paths.populated_of else None
                self.wilds[got[1]] = wilds
                conn.send(("same",) if got[2] == id(wilds) else ("new", id(wilds), wilds))
            elif got[0] == "indoors":
                conn.send(("room", paths.room_indoors(*got[1]) if paths.room_indoors else None))
            else:
                return got


class Ahead:

    def __init__(self, hub, log=log_error, folder=None, note=log_note):
        self.hub, self.log, self.note = hub, log, note
        self.folder = folder if folder is not None else nav.ways_folder()
        self.done = {}
        self.kept = self.read_done()
        self.lock = threading.RLock()
        self.running = {}
        self.lanes = {}
        self.roomed = None
        self.queued = None
        self.listed = {}
        self.ordered = {}
        self.held = None
        self.failures = []

    def read_done(self):
        import store
        got = store.load_json(os.path.join(self.folder, DONE), None) if self.folder else None
        return dict((got or {}).get("askings") or {})

    @property
    def now(self):
        with self.lock:
            return self.running[min(self.running)] if self.running else None

    def alive(self):
        with self.lock:
            return sum(1 for lane in self.lanes.values() if lane.process is not None)

    def room(self):
        now = time.monotonic()
        with self.lock:
            alive = self.alive()
            available = workers.ram_lanes(alive)
            if self.roomed is None or now - self.roomed[0] >= workers.LOOK_EVERY:
                self.roomed = (now, min(workers.lanes(alive), available))
            return min(self.roomed[1], available)

    def idle(self, slot=0):
        import planning
        hub = self.hub
        if planning.playing_char(hub) is None:
            return "the game has reported no character since the Index started"
        blind = planning.planned_blind(hub) or planning.objectives_unknown(hub)
        if blind:
            return blind
        built = self.building()
        if built:
            return built
        room = self.room()
        if not room:
            return self.hold("memory: not enough physical RAM for a background route")
        with self.lock:
            running = slot in self.lanes and self.lanes[slot].process is not None
            full = not running and self.alive() >= room
        if slot >= room or full:
            return "the machine has no room for another lane now"
        return self.waited()

    def building(self):
        fill, rebuilder = getattr(self.hub, "navfill", None), getattr(self.hub, "rebuilder", None)
        if (fill and fill.running()) or (rebuilder and rebuilder.running.locked()):
            return "the navigation or the data is being built"
        return None

    def waited(self):
        import planning
        why = self.machine() or ("someone asked for a plan or a way" if planning.asked_now(self.hub) else None)
        return self.hold(why) if why or self.room() else None

    def free_for_trips(self):
        return self.building() or self.waited()

    @staticmethod
    def machine():
        short = Ahead.memory()
        if short:
            return short
        runs = workers.holding()
        if runs:
            r = runs[0]
            return f"the machine queue: {r.get('what') or '?'} in {r.get('root') or '?'}" + (
                f" and {len(runs) - 1} more" if len(runs) > 1 else "")
        return None

    @staticmethod
    def memory():
        if workers.ram_pressure():
            return "memory: physical RAM is at least {:.0%} full".format(workers.MEMORY_BAR)
        use = memory_use()
        if use is not None and use >= HOLD_SHARE:
            return f"memory: {use:.0%} of the commit limit in use"
        return workers.memory_short()

    def hold(self, why):
        kind = why and ("memory" if why.startswith("memory") else "machine queue" if why.startswith("the machine queue")
                        else None)
        with self.lock:
            was = self.held[0] if self.held else None
            if kind != was:
                if was:
                    self.note(f"walks ahead: going on after the hold for {was}")
                if kind:
                    self.note(f"walks ahead: holding, {why}")
                self.held = (kind, why) if kind else None
                self.summary()
        return why

    def open_epic(self):
        import planning
        sh = getattr(self.hub, "shared", None)
        epic = ((sh.data or {}) if sh else {}).get("epic") or {}
        if not epic.get("key") or epic.get("closed") \
                or not planning.same_char(epic.get("char"), planning.playing_char(self.hub)):
            return None
        return epic

    def zones(self, level):
        import planning
        hub = self.hub
        side = self.side()
        at = (hub.characters.current, side, getattr(hub, "data_version", 0), level)
        if at not in self.listed:
            out = []
            for zone in planning.quest_zones(Seen(hub, level)):
                band = hub.zone_levels.get(str(zone["id"]))
                whose = (getattr(hub, "zone_pvp", None) or {}).get(str(zone["id"]))
                if not band or not band[0] <= level <= band[1] or (whose in ("Alliance", "Horde") and whose != side):
                    continue
                try:
                    centre = tuple(hub.world.geo.to_world(zone["id"], 0.5, 0.5)[:3])
                except Exception:
                    centre = None
                out.append((zone["id"], centre))
            self.listed[at] = out
        here = planning.here_now(hub)

        def far(centre):
            if not (here and centre and centre[2] == here[0]):
                return (1, 0.0)
            return (0, ((centre[0] - here[1]) ** 2 + (centre[1] - here[2]) ** 2) ** 0.5)
        return [f"zone:{zone}" for zone, _ in sorted(self.listed[at], key=lambda z: (far(z[1]), z[0]))]

    def side(self):
        return ((self.hub.status or {}).get("strs") or {}).get("faction")

    def speed_at(self, level):
        import speedplan
        cls = (self.hub.status or {}).get("classId")
        build = getattr(self.hub.characters, "talent_build", lambda: None)()
        return speedplan.start_key(cls, level, build) if cls else None

    def order(self):
        state = self.hub.state or {}
        level, cap = state.get("level") or 1, self.hub.characters.max_level()
        near = bool(state.get("xpMax")) and (state.get("xp") or 0) >= NEXT_NEAR * state["xpMax"]
        return level, cap, near, (self.open_epic() or {}).get("key")

    def askings(self):
        import planning
        hub = self.hub
        level, cap, near, opened = self.order()
        here = planning.here_now(hub)
        by = (hub.characters.current, level, cap, near, opened, getattr(hub, "data_version", 0),
              here and (here[0], round(here[1] / REORDER), round(here[2] / REORDER)))
        if self.queued != by:
            self.queued, self.ordered = by, {}

        def zones_at(at):
            if at not in self.ordered:
                self.ordered[at] = self.zones(at)
            return self.ordered[at]
        return queue(opened, level, cap, zones_at, near, self.speed_at)

    def stamp(self):
        import hashlib
        try:
            files, rules = self.hub.paths.ways_data(0, None)[:2]
            held = (nav.WAYS_VERSION, nav.Paths.kept_rules(), files, rules)
        except Exception:
            return None
        return hashlib.blake2b(repr(held).encode("utf-8"), digest_size=12).hexdigest()

    def done_sig(self, key, level, stamp=None):
        hub = self.hub
        return (hub.characters.current, key, level, self.side(), (hub.status or {}).get("classId"),
                self.stamp() if stamp is None else stamp)

    @staticmethod
    def sig_text(sig):
        import json
        return json.dumps(list(sig))

    def is_done(self, sig):
        return sig in self.done or self.sig_text(sig) in self.kept

    def wanted(self, sig):
        return sig == self.done_sig(sig[1], sig[2])

    def run(self, key, level, stamp=None, slot=0):
        import planning
        hub, sig = self.hub, self.done_sig(key, level, stamp)
        epic = self.open_epic() or {}
        mine = epic if epic.get("key") == key else {}
        here = planning.here_now(hub)
        anchor = (here[0], round(float(here[1]), 1), round(float(here[2]), 1)) if here else None
        lane = Lane(hub, wanted=lambda: self.wanted(sig), hold=lambda: self.idle(slot) is not None,
                    drop=lambda: workers.ram_pressure() or (memory_use() or 0.0) >= DROP_SHARE,
                    pool=planning.ahead_pool(slot))
        with self.lock:
            self.lanes[slot] = lane
            self.running[slot] = {"key": key, "level": level, "since": round(time.time()), "name": self.label(key)}
        self.summary(sig[-1])
        began = time.monotonic()
        try:
            ran = planning.ask_ahead(Seen(hub, level), lane, key, anchor, mode=mine.get("mode") or "any",
                                     parked=set(mine.get("parked") or ()),
                                     quest_levels=planning.quest_levels_of(key, mine.get("questLevels") or ()),
                                     quest_colours=planning.quest_colours_of(key, mine.get("questColours") or ()),
                                     dungeons_out=planning.dungeons_out_of(key, mine.get("dungeonsOut") or ()),
                                     indoors=planning.indoors_of(hub.state or {}))
            if not lane.off:
                secs = round(time.monotonic() - began - lane.waited)
                if ran:
                    with self.lock:
                        self.kept[self.sig_text(sig)] = {"s": secs, "asked": lane.asks, "kept": lane.kept,
                                                         "at": round(time.time())}
                        self.save_done()
                    self.note(f"walks ahead: {key} at level {level} done, {lane.kept} ways kept, "
                              f"{lane.asks - lane.kept} found kept or with no way, {secs} s")
                else:
                    self.failed(sig, key, level, "the plan came out empty or waiting")
        except planning.AheadOff:
            if lane.gone:
                self.failed(sig, key, level, "the lane's process went away")
        except Exception as e:
            import traceback
            last = traceback.extract_tb(e.__traceback__)[-1:]
            where = f" ({os.path.basename(last[0].filename)}:{last[0].lineno})" if last else ""
            self.failed(sig, key, level, f"{type(e).__name__}: {e}{where}")
        finally:
            lane.down(kill=lane.off)
            with self.lock:
                self.lanes.pop(slot, None)
                self.running.pop(slot, None)
            self.summary(sig[-1])

    def label(self, key):
        import planning
        try:
            return planning.epic_label(self.hub, key)
        except Exception:
            return None

    def failed(self, sig, key, level, what):
        self.note(f"walks ahead failed: {key} at level {level}: {what}")
        with self.lock:
            self.done[sig] = False
            self.failures = (self.failures + [{"key": key, "level": level, "what": what, "at": round(time.time())}])[
                -FAILURES_KEPT:]

    def save_done(self):
        import store
        if self.folder:
            os.makedirs(self.folder, exist_ok=True)
            store.save_json(os.path.join(self.folder, DONE), {"askings": self.kept}, indent=None)

    def summary(self, stamp=None):
        if not self.folder:
            return None
        import store
        with self.lock:
            return self.summed(store, stamp)

    def summed(self, store, stamp):
        try:
            stamp = self.stamp() if stamp is None else stamp
            level = self.order()[0]
            done = left = 0
            rings = {}
            for key, at in self.askings():
                ok = self.sig_text(self.done_sig(key, at, stamp)) in self.kept
                done, left = done + ok, left + (not ok)
                ring = abs(at - level)
                rings[ring] = rings.get(ring, True) and ok
            whole = 0
            while rings.get(whole):
                whole += 1
            records = list(self.kept.values())
            secs = [r["s"] for r in records if r.get("s") is not None]
            mean = sum(secs) / len(secs) if secs else None
            room = self.room()
            out = {"updated": time.strftime("%Y-%m-%d %H:%M:%S"), "on": self.now,
                   "running": [self.running[s] for s in sorted(self.running)], "lanes": room,
                   "held": self.held[1] if self.held else None, "heldBy": self.held[0] if self.held else None,
                   "askings": {"done": done, "left": left, "failedThisRun": sum(1 for v in self.done.values() if not v)},
                   "rings": {"around": level, "doneFromYours": whole, "of": len(rings)},
                   "ways": {"kept": sum(r.get("kept") or 0 for r in records),
                            "asked": sum(r.get("asked") or 0 for r in records)},
                   "failures": self.failures,
                   "estimate": {"secondsLeft": round(mean * left / room) if mean is not None and room else None,
                                "secondsAnAsking": round(mean) if mean is not None else None}}
            os.makedirs(self.folder, exist_ok=True)
            store.save_json(os.path.join(self.folder, SUMMARY), out)
            return out
        except Exception:
            self.log("the walks ahead's summary")
            return None

    def look(self, slot=0):
        import profearn
        if not slot and self.free_for_trips() is None:
            try:
                if profearn.trips_ahead(self.hub, lambda: self.free_for_trips() is None):
                    return True
            except Exception:
                self.log("the gathering trips ahead")
        if self.idle(slot):
            return False
        stamp = self.stamp()
        with self.lock:
            taken = {(r["key"], r["level"]) for r in self.running.values()}
            mine = next(((key, level) for key, level in self.askings()
                         if (key, level) not in taken and not self.is_done(self.done_sig(key, level, stamp))), None)
            if mine is None:
                return False
            self.running[slot] = {"key": mine[0], "level": mine[1], "since": round(time.time())}
        try:
            self.run(*mine, stamp, **({"slot": slot} if slot else {}))
        finally:
            with self.lock:
                self.running.pop(slot, None)
        return True

    def watching(self, slot, sleep=time.sleep):
        while True:
            sleep(LOOK)
            try:
                self.look(slot)
            except Exception:
                self.log("the walks ahead")

    def watch(self, sleep=time.sleep):
        import contextvars
        for slot in range(1, workers.LANES_MOST):
            threading.Thread(target=contextvars.copy_context().run, args=(self.watching, slot, sleep),
                             name=f"walks ahead {slot + 1}", daemon=True).start()
        self.watching(0, sleep)

    def stop(self):
        with self.lock:
            lanes = list(self.lanes.values())
        for lane in lanes:
            lane.stop()

    def snapshot(self):
        return {"now": self.now, "done": len(self.done)}
