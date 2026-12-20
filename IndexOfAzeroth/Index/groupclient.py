# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import collections
import math
import os
import queue
import re
import select
import socket
import ssl
import threading
import time

import groupplan
import sailings
import store
import storedonly
from groupserver import groupwire as wire
from protocol import split_key
from serverlog import log_error

ROOT = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(ROOT, "data", "groupserver.json")
PLAN_FORMAT = groupplan.FORMAT
CONNECT_WAIT = 10.0
SEND_WAIT = 10.0
PING_EVERY = 10.0
QUIET_MOST = 30.0
BACKOFF_FIRST, BACKOFF_MOST = 2.0, 120.0
GAME_GONE = 60.0
AIM_EVERY = 1.0
PUBLISH_EVERY = 1 / 8
SEND_RATE, SEND_BURST = 16.0, 30.0
SHEET_EVERY = 10.0
MEMBERS_MOST = 5000
LINES_MOST = 30
DUNGEON_KINDS = ("party", "raid")
HOST = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?|[0-9A-Fa-f:.]{2,45}")
DEFAULTS = {"host": "", "port": wire.DEFAULT_PORT, "password": "", "tls": False, "startup": False, "status": "online"}
WHY_HERE = ("unreachable", "lost", "proof", "character", "address", "server-older", "index-older")



def load(path=None):
    kept = store.load_json(path or PATH, {})
    out = dict(DEFAULTS)
    if isinstance(kept, dict):
        for k, v in kept.items():
            if k in DEFAULTS and fits(k, v):
                out[k] = v
    return out


def fits(key, value):
    if key == "host":
        return isinstance(value, str) and (value == "" or bool(HOST.fullmatch(value)))
    if key == "port":
        return type(value) is int and 0 < value < 65536
    if key == "password":
        return isinstance(value, str) and len(value) <= 200
    if key in ("tls", "startup"):
        return type(value) is bool
    if key == "status":
        return value in wire.STATUSES
    return False


def public(settings):
    return {**{k: v for k, v in settings.items() if k != "password"}, "hasPassword": bool(settings.get("password"))}


def older(proto):
    return "server-older" if proto < wire.PROTO else "index-older"


class Refused(Exception):

    def __init__(self, why):
        super().__init__(why)
        self.why = why



class Line:

    def __init__(self, sock):
        self.sock, self.buf = sock, b""
        self.session, self.sent, self.got = None, 0, 0
        self.tokens, self.filled = SEND_BURST, time.monotonic()

    def send(self, msg):
        now = time.monotonic()
        self.tokens = min(SEND_BURST, self.tokens + (now - self.filled) * SEND_RATE)
        self.filled = now
        if self.tokens < 1:
            time.sleep((1 - self.tokens) / SEND_RATE)
            self.tokens, self.filled = 1, time.monotonic()
        self.tokens -= 1
        self.sock.sendall(wire.pack(msg, self.session, self.sent))
        if self.session:
            self.sent += 1

    def frame(self):
        if len(self.buf) < wire.HEADER:
            return None
        length, flags, tag = wire.header(self.buf[:wire.HEADER])
        if len(self.buf) < wire.HEADER + length:
            return None
        body = self.buf[wire.HEADER:wire.HEADER + length]
        self.buf = self.buf[wire.HEADER + length:]
        return flags, tag, body

    def fill(self, wait):
        pending = getattr(self.sock, "pending", None)
        if not (pending and pending()) and not select.select([self.sock], [], [], wait)[0]:
            return False
        try:
            data = self.sock.recv(65536)
        except (ssl.SSLWantReadError, BlockingIOError):
            return False
        if not data:
            raise Refused("lost")
        self.buf += data
        if len(self.buf) > wire.HEADER + wire.FRAME_MOST * 2:
            raise wire.Bad("a server sending past the caps")
        return True

    def read(self, wait):
        end = time.monotonic() + wait
        while True:
            got = self.frame()
            if got is not None:
                msg = wire.unpack(*got, self.session, self.got)
                if self.session:
                    self.got += 1
                return msg
            left = end - time.monotonic()
            if left <= 0:
                raise TimeoutError("no message")
            self.fill(left)

    def reply(self, session, wait):
        end = time.monotonic() + wait
        while (got := self.frame()) is None:
            left = end - time.monotonic()
            if left <= 0:
                raise TimeoutError("no answer to the login")
            self.fill(left)
        return wire.unpack_reply(*got, session)



def identity(hub):
    c = hub.characters.playing() if hub else None
    if not c:
        return None
    me = {"guid": c.get("guid"), "name": (c.get("name") or "")[:24], "realm": (c.get("realm") or "")[:64],
          "faction": c.get("faction"), "class": c.get("classId"), "race": (c.get("race") or "")[:24],
          "level": ((hub.state or {}).get("level")) or c.get("level")}
    if c.get("guild"):
        me["guild"] = c["guild"][:64]
    return me if wire.fits(wire.ME, me) else None


def place_of(state):
    state = state or {}
    inst = state.get("instance") or {}
    if inst.get("kind") in DUNGEON_KINDS and inst.get("id"):
        return {"t": "pos", "in": int(inst["id"])}
    pos = state.get("pos")
    if not pos or not state.get("map"):
        return {"t": "pos"}
    f = state.get("facing") or 0.0
    flags = state.get("flags") or {}
    out = {"t": "pos", "m": int(state["map"]), "x": _u16(pos["x"]), "y": _u16(pos["y"]),
           "f": _u16((f % (2 * math.pi)) / (2 * math.pi)),
           "s": (wire.FIGHT if flags.get("combat") else 0) | (wire.DEAD if flags.get("dead") else 0)
           | (wire.GHOST if flags.get("ghost") else 0)}
    health = state.get("health")
    health = state.get("healthGuess") if health is None else health
    if isinstance(health, (int, float)) and not isinstance(health, bool):
        out["h"] = max(0, min(1000, round(health * 10)))
    return out


PRESENCES = ("ingame", "reloading", "loading", "unknown", "gone")
UNLOAD_EVERY = 0.5
RELOAD_NEAR = 5.0


def presence(hub, now=None):
    from strip import STRIP_GAP
    read = getattr(hub, "read_at", None)
    if read is None:
        return "ingame"
    now = time.time() if now is None else now
    link = getattr(hub, "link", None) or {}
    watched = now - max(read, getattr(hub, "started", 0.0) or 0.0)
    if link.get("reloading") and watched <= GAME_GONE:
        return "reloading"
    quiet = now - read
    if quiet <= STRIP_GAP:
        return "ingame"
    if link.get("window") == "shown":
        unload = saved_unload(hub, read, now)
        if unload == "logout" or watched > GAME_GONE:
            return "gone"
        return "reloading" if unload == "reload" else "loading"
    return "unknown" if quiet <= GAME_GONE or game_running() else "gone"


RELOAD_MARK = re.compile(r'\["reloadAt"\]\s*=\s*(\d+)')


def saved_unload(hub, since, now):
    seen = getattr(hub, "unload_seen", None)
    if seen and seen["since"] == since and now - seen["at"] < UNLOAD_EVERY:
        return seen["said"]
    said, stamps = None, dict((seen or {}).get("stamps") or {})
    for path in saved_files(hub):
        try:
            written = os.path.getmtime(path)
        except OSError:
            continue
        if written <= since:
            continue
        mark = stamps.get(path)
        if not mark or mark[0] != written:
            try:
                with open(path, encoding="utf-8", errors="replace") as f:
                    found = RELOAD_MARK.findall(f.read())
            except OSError:
                continue
            mark = stamps[path] = (written, int(found[-1]) if found else None)
        if mark[1] is None:
            continue
        said = "reload" if mark[1] >= since - RELOAD_NEAR else said or "logout"
    hub.unload_seen = {"since": since, "at": now, "said": said, "stamps": stamps}
    return said


def saved_files(hub):
    auction = getattr(hub, "auction", None)
    if auction is None or not hasattr(auction, "saved_files"):
        return []
    try:
        import game
        return auction.saved_files(game.wtf_dir())
    except Exception:
        return []


def game_running():
    import game
    return game.seen_running()


def shown_status(picked, state, where="ingame"):
    if picked != "offline" and where != "ingame":
        return "notingame" if where == "gone" else where
    afk = ((state or {}).get("act") or {}).get("afk")
    return "away" if picked == "online" and afk else picked


def _u16(v):
    return max(0, min(65535, round(float(v) * 65535)))


def quests_of(hub):
    entries = ((hub.extra.get("questlog") or {}).get("entries")) if hub else None
    if entries is None:
        return None
    out = []
    for e in entries:
        if not isinstance(e, dict) or not e.get("id"):
            continue
        q = {"id": int(e["id"]), "done": bool(e.get("complete")), "failed": bool(e.get("failed")),
             "objectives": [_objective(o) for o in (e.get("objectives") or ()) if isinstance(o, dict)][:10]}
        if isinstance(e.get("level"), int) and 0 <= e["level"] <= 100:
            q["level"] = e["level"]
        if isinstance(e.get("timer"), int) and 0 <= e["timer"] <= 10 ** 7:
            q["timer"] = e["timer"]
        out.append(q)
    return {"t": "quests", "v": wire.V["quests"], "entries": out[:35]}


def _objective(o):
    out = {"have": _count(o.get("done")), "need": _count(o.get("need")), "done": bool(o.get("finished"))}
    if isinstance(o.get("text"), str):
        out["text"] = o["text"][:200]
    if isinstance(o.get("type"), str):
        out["type"] = o["type"][:24]
    return out


def _count(v):
    return max(0, min(100000, int(v or 0)))


def progress_of(hub, saying=()):
    if hub is None:
        return None
    epic = hub.extra.get("epic") or {}
    out, first = {"t": "progress", "v": wire.V["progress"]}, set()
    sh = getattr(hub, "shared", None)
    plan = (getattr(sh, "data", None) or {}).get("epic") or {}
    joint = plan.get("group") or {}
    if wire.fits(wire.PLAN_ID, joint.get("id")):
        kept = sh.joint_body(joint["id"]) if hasattr(sh, "joint_body") else None
        out.update(plan=joint["id"], version=int((kept or joint).get("version") or 0),
                   done=handed_in(hub, plan.get("steps") or ()))
        wanted = reload_wanted(hub, plan)
        if wanted is not None:
            out["reload"] = wanted
        for say in saying:
            out.update(say(joint["id"]))
    if epic.get("running") and epic.get("cur"):
        steps, cur = plan.get("steps") or [], epic["cur"]
        if 0 < cur <= len(steps):
            s = steps[cur - 1]
            out["text"] = str(s.get("text") or "")[:200]
            first = {i for i in (s.get("ids") or ()) if isinstance(i, int)}
            if isinstance(s.get("gk"), str) and "plan" in out:
                out["gk"] = s["gk"][:96]
    quests = quests_of(hub)
    if quests is None and "text" not in out and "plan" not in out:
        return None
    entries = sorted((quests or {}).get("entries", ()), key=lambda q: q["id"] not in first)
    out["quests"] = [[q["id"], [[o["have"], o["need"]] for o in q["objectives"]]] for q in entries][:35]
    return out


def reload_wanted(hub, epic):
    advice = getattr(getattr(hub, "watch", None), "advice", None) or {}
    version = ((epic or {}).get("group") or {}).get("version")
    if advice.get("rating") not in ("worth", "needed") or type(version) is not int or not wire.fits(wire.BIG, version):
        return None
    return version


def handed_in(hub, steps):
    from planning import quest_state
    named = {i for s in steps if s.get("gk") for i in (s.get("ids") or ()) if isinstance(i, int) and i > 0}
    done = quest_state(hub)[0] or set()
    return sorted(named & set(done))[:wire.DONE_MOST]


def sheet_of(hub):
    if hub is None:
        return None
    sheet = {}
    worn = hub.extra.get("equipped") or {}
    items = worn.get("items") if isinstance(worn, dict) else None
    keys = (worn.get("keys") if isinstance(worn, dict) else None) or ()
    extra = hub.extra.get("sheet") or {}
    gems = extra.get("gear") or {}
    if items:
        gear = []
        for slot, item in enumerate(items[:19], start=1):
            if item:
                g = {"slot": min(slot, 19), "item": int(item)}
                bonus = split_key(keys[slot - 1])[1] if slot <= len(keys) else ()
                if bonus:
                    g["bonus"] = list(bonus)[:8]
                more = gems.get(slot) or gems.get(str(slot)) or {}
                g.update({k: more[k] for k in ("enchant", "gems", "bonus") if k in more})
                gear.append(g)
        sheet["gear"] = gear
    nums = ((hub.status or {}).get("nums") or {}) if isinstance(hub.status, dict) else {}
    trees = [nums.get(f"tree{t}Points") for t in (1, 2, 3)]
    if None not in trees:
        sheet["trees"] = [int(t) for t in trees]
    for k in ("talents", "stats"):
        if extra.get(k):
            sheet[k] = extra[k]
    return {"t": "sheet", "sheet": sheet} if sheet and wire.fits(wire.SHEET, sheet) else None


def roster_of(hub):
    guids = (hub.extra.get("roster") or {}).get("guids") if hub else None
    if not isinstance(guids, list):
        return {"t": "roster", "guids": []}
    return {"t": "roster", "guids": [g for g in guids if isinstance(g, str) and wire.GUID.fullmatch(g)][:40]}



class Group:

    def __init__(self, hub=None, path=None, opener=None, now=time.monotonic):
        self.hub, self.path, self.now = hub, path or PATH, now
        self.sailing_version = 0
        self.opener = opener
        self.lock = threading.Lock()
        self.settings = load(self.path)
        self.wanted = self.settings["startup"]
        self.state, self.why = "disconnected", None
        self.wake, self.stopping = threading.Event(), threading.Event()
        self.outbox = queue.Queue()
        self.listeners = []
        self.ticks = []
        self.saying = []
        self.lines = collections.deque(maxlen=LINES_MOST)
        self.keys = {}
        self.sheet_came = threading.Condition(self.lock)
        self.line = None
        self.backoff, self.reached = BACKOFF_FIRST, False
        self.passed = 0
        self.forget()
        self.version, self.told = 0, 0

    def forget(self):
        self.server_name, self.you, self.rate, self.both = None, None, 4.0, False
        self.members, self.places, self.group, self.pins = {}, {}, frozenset(), {}
        self.quests, self.progress, self.sheets = {}, {}, {}
        self.tracks = {}
        self.joiner = wire.Joiner()


    def public(self):
        with self.lock:
            return {**public(self.settings), "state": self.state, "why": self.why, "wanted": self.wanted}

    def change(self, changes):
        if not isinstance(changes, dict) or not all(k in DEFAULTS and k != "status" and fits(k, v)
                                                    for k, v in changes.items()):
            return None
        with self.lock:
            again = any(changes.get(k, self.settings[k]) != self.settings[k] for k in ("host", "port", "password", "tls"))
            self.settings.update(changes)
            self.save()
        if again and self.wanted:
            self.drop()
        return self.public()

    def save(self):
        try:
            store.save_json(self.path, self.settings)
        except OSError:
            log_error("writing the setting for the group server")

    def connect(self):
        with self.lock:
            self.wanted, self.why, self.backoff = True, None, BACKOFF_FIRST
        self.wake.set()
        return self.public()

    def disconnect(self):
        with self.lock:
            self.wanted = False
        self.drop()
        return self.public()

    def drop(self):
        line = self.line
        if line is not None:
            try:
                line.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        self.wake.set()

    def set_status(self, status):
        if status not in wire.STATUSES:
            return False
        with self.lock:
            self.settings["status"] = status
            self.save()
        self.changed()
        self.share_status()
        return True

    def share_status(self):
        sh = getattr(self.hub, "shared", None)
        if sh is not None:
            try:
                sh.set_group(lua_status(self.settings["status"]))
            except Exception:
                log_error("writing the group status for the add-on")

    def send(self, msg):
        if not wire.check(msg, wire.CLIENT):
            return False
        if self.state == "connected":
            self.outbox.put(msg)
        return True

    def pin(self, number, m, x, y, scope="all", note=None):
        msg = {"t": "pin", "pin": number, "m": m, "x": _u16(x), "y": _u16(y), "scope": scope}
        if note:
            msg["note"] = note
        return self.send(msg)

    def unpin(self, number):
        return self.send({"t": "unpin", "pin": number})

    def carry(self, kind, plan, to, body, **more):
        try:
            pieces = wire.split(body)
        except ValueError:
            return False
        msgs = [{"t": kind, "v": wire.V[kind], "plan": plan, "to": list(to), **more, **p} for p in pieces]
        if not all(wire.check(m, wire.CLIENT) for m in msgs):
            return False
        for m in msgs:
            self.send(m)
        return True

    def ask_sheet(self, mid, wait=2.0):
        with self.lock:
            self.sheets.pop(mid, None)
        if not self.send({"t": "ask", "id": mid}):
            return None
        end = self.now() + wait
        with self.sheet_came:
            while mid not in self.sheets and self.now() < end and self.state == "connected":
                self.sheet_came.wait(max(0.01, end - self.now()))
            return self.sheets.get(mid)


    def changed(self):
        with self.lock:
            self.version += 1

    def brief(self):
        with self.lock:
            members = []
            for mid, m in self.members.items():
                out = dict(m)
                out["place"] = self.places.get(mid)
                out["inGroup"] = mid in self.group
                out["planSame"] = m.get("planFormat") == PLAN_FORMAT
                if mid in self.progress:
                    out["progress"] = {k: v for k, v in self.progress[mid].items() if k not in ("t", "id", "v")}
                    out["progress"]["names"] = objective_names(self.quests.get(mid), out["progress"].get("quests"))
                members.append(out)
            pins = [{**p, "owner": mid, "pin": n, "x": p["x"] / 65535, "y": p["y"] / 65535}
                    for (mid, n), p in self.pins.items()]
            return {"state": self.state, "why": self.why, "wanted": self.wanted, "server": self.server_name,
                    "you": self.you, "status": self.settings["status"], "rate": self.rate,
                    "statusShown": shown_status(self.settings["status"], getattr(self.hub, "state", None)),
                    "inGame": presence(self.hub) != "gone",
                    "members": members, "pins": pins, "sailingVersion": self.sailing_version,
                    "lines": list(self.lines), "bothFactions": self.both}

    def kept_tracks(self):
        with self.lock:
            return [t.message(mid) for mid, t in self.tracks.items() if t]

    def publish(self, force=False):
        if self.hub is None or (self.version == self.told and not force):
            return
        self.told = self.version
        self.hub.publish(groupServer=self.brief())


    def aim(self):
        with self.lock:
            s = tuple(self.settings[k] for k in ("host", "port", "password", "tls"))
        me = identity(self.hub)
        return s + ((me or {}).get("guid"),)

    def run(self, stop=None):
        stop = stop or self.stopping
        tried = None
        self.share_status()
        while not stop.is_set():
            if not self.wanted:
                self.wake.wait(1.0)
                self.wake.clear()
                continue
            aim = self.aim()
            if aim != tried:
                with self.lock:
                    self.backoff = BACKOFF_FIRST
                tried = aim
            self.reached, failed = False, True
            try:
                self.session(stop)
                failed = False
            except Refused as e:
                self.ended(e.why)
                failed = e.why != "character"
                if e.why in ("password", "version", "server-older", "index-older", "replaced", "proof", "address"):
                    with self.lock:
                        self.wanted = False
            except wire.Bad:
                self.ended("bad")
            except (OSError, TimeoutError, ssl.SSLError):
                self.ended("unreachable" if self.state == "connecting" else "lost")
            except Exception:
                log_error("talking to the group server")
                self.ended("lost")
            if self.wanted and not stop.is_set():
                with self.lock:
                    if self.reached or not failed:
                        self.backoff = BACKOFF_FIRST
                    wait = self.backoff
                    if failed and not self.reached:
                        self.backoff = min(BACKOFF_MOST, wait * 2)
                self.rest(wait, aim, stop)

    def rest(self, seconds, aim, stop):
        end = self.now() + seconds
        while not stop.is_set() and self.wanted:
            left = end - self.now()
            if left <= 0 or self.wake.wait(min(AIM_EVERY, left)) or self.aim() != aim:
                break
        self.wake.clear()

    def ended(self, why):
        with self.lock:
            self.state, self.why = "disconnected", (why if self.wanted else None)
            self.line = None
            self.forget()
            self.version += 1
        while not self.outbox.empty():
            self.outbox.get_nowait()
        with self.sheet_came:
            self.sheet_came.notify_all()
        self.publish()

    def session(self, stop):
        with self.lock:
            s = dict(self.settings)
        if not s["host"] or not s["password"]:
            raise Refused("address")
        me = identity(self.hub)
        if me is None:
            raise Refused("character")
        with self.lock:
            self.state, self.why = "connecting", None
            self.version += 1
        self.publish()
        storedonly.refuse("the group server")
        sock = (self.opener or socket.create_connection)((s["host"], s["port"]), timeout=CONNECT_WAIT)
        try:
            if s["tls"]:
                sock = ssl.create_default_context().wrap_socket(sock, server_hostname=s["host"])
            sock.settimeout(SEND_WAIT)
            self.line = line = Line(sock)
            self.talk(line, s, me, stop)
        finally:
            self.line = None
            try:
                sock.close()
            except OSError:
                pass

    def talk(self, line, s, me, stop):
        hello = self.take(line.read(CONNECT_WAIT)) or {}
        if hello.get("t") == "refused":
            raise Refused(hello["why"])
        if hello.get("t") != "hello":
            raise wire.Bad("no hello")
        if hello["proto"] != wire.PROTO:
            raise Refused(older(hello["proto"]))
        salt, nonce = wire.unhex(hello["salt"], wire.NONCE_SIZE), wire.unhex(hello["nonce"], wire.NONCE_SIZE)
        key = self.keys.get((s["password"], salt))
        if key is None:
            self.keys = {(s["password"], salt): wire.derive_key(s["password"], salt)}
            key = self.keys[(s["password"], salt)]
        cnonce = wire.new_nonce()
        status = shown_status(s["status"], self.hub.state if self.hub else None, presence(self.hub))
        line.send({"t": "login", "proto": wire.PROTO, "planFormat": PLAN_FORMAT, "release": release_of(),
                   "cnonce": cnonce.hex(), "proof": wire.proof(key, b"client", nonce, cnonce).hex(), "me": me,
                   "status": status})
        session = wire.proof(key, b"session", nonce, cnonce)
        reply = self.take(line.reply(session, CONNECT_WAIT))
        if reply is None:
            raise wire.Bad("an answer of the wrong shape")
        if reply["t"] in ("refused", "bye"):
            raise Refused(older(reply["proto"]) if reply["why"] == "version" and "proto" in reply else reply["why"])
        if reply["t"] != "welcome":
            raise wire.Bad("no welcome")
        if not wire.same(wire.unhex(reply["proof"], 32), wire.proof(key, b"server", nonce, cnonce)):
            raise Refused("proof")
        line.session, line.got = session, 1
        with self.lock:
            self.forget()
            self.state, self.why = "connected", None
            self.reached = True
            self.server_name, self.you, self.rate = hello["name"], reply["you"], reply["rate"]
            self.both = reply["bothFactions"]
            for m in reply["members"][:MEMBERS_MOST]:
                self.members[m["id"]] = m
            self.version += 1
        self.publish(force=True)
        rides = getattr(getattr(self.hub, "routes", None), "data", {}).get("rides", ())
        exchange = sailings.Exchange(me["realm"], rides, os.path.join(os.path.dirname(self.path), "sailings.json"))
        self.loop(line, me["guid"], stop, status, exchange)

    def loop(self, line, guid, stop, status="online", exchange=None):
        last = {"status": {"t": "status", "status": status}}
        sent_at, heard_at, sheet_at, pos_at = self.now(), self.now(), -SHEET_EVERY, -1.0
        while not stop.is_set() and self.wanted:
            now = self.now()
            who = identity(self.hub)
            if who and (who["guid"] != guid or (exchange and who["realm"] != exchange.realm)):
                raise Refused("lost")
            news, where = [], presence(self.hub)
            if now - pos_at >= 1 / self.rate:
                news.append(place_of(self.hub.state if self.hub else None) if where != "gone" else {"t": "pos"})
                pos_at = now
            if who:
                news.append({"t": "me", **{k: who[k] for k in ("level", "guild") if k in who}})
            with self.lock:
                picked = self.settings["status"]
            news.append({"t": "status", "status": shown_status(picked, self.hub.state if self.hub else None, where)})
            news += [roster_of(self.hub), quests_of(self.hub), progress_of(self.hub, self.saying)]
            if exchange:
                try:
                    news.append(exchange.news())
                except OSError:
                    log_error("reading transport times")
                    exchange = None
            if now - sheet_at >= SHEET_EVERY:
                news.append(sheet_of(self.hub))
            for msg in news:
                if msg is None or last.get(msg["t"]) == msg:
                    continue
                if msg["t"] == "sheet":
                    sheet_at = now
                elif msg["t"] == "status":
                    self.changed()
                last[msg["t"]] = msg
                if wire.check(msg, wire.CLIENT):
                    line.send(msg)
                    sent_at = now
            for tick in list(self.ticks):
                try:
                    tick()
                except Exception:
                    log_error("a group server turn's caller")
            while not self.outbox.empty():
                line.send(self.outbox.get_nowait())
                sent_at = now
            if now - sent_at >= PING_EVERY:
                line.send({"t": "ping"})
                sent_at = now
            if line.fill(0.05):
                heard_at = self.now()
            while (got := line.frame()) is not None:
                msg = self.take(wire.unpack(*got, line.session, line.got))
                line.got += 1
                if msg is not None and msg["t"] == "sailings":
                    try:
                        if exchange and exchange.receive(msg["lines"]):
                            self.sailing_version += 1
                            self.changed()
                    except OSError:
                        log_error("saving transport times")
                elif msg is not None:
                    self.heard(msg)
            if self.now() - heard_at > QUIET_MOST:
                raise Refused("lost")
            self.publish_due()

    def take(self, msg):
        got, passed = wire.read(msg, wire.SERVER)
        self.passed += passed
        return got

    def publish_due(self):
        now = self.now()
        if now - getattr(self, "_published", -PUBLISH_EVERY) >= PUBLISH_EVERY and self.version != self.told:
            self._published = now
            self.publish()

    def heard(self, msg):
        kind = msg["t"]
        if kind == "bye":
            raise Refused(msg["why"])
        with self.lock:
            if kind == "join":
                m = msg["member"]
                if m["id"] not in self.members and len(self.members) >= MEMBERS_MOST:
                    raise wire.Bad("a server naming too many members")
                self.members[m["id"]] = m
                self.lines.append({"at": time.time(), "id": m["id"], "name": m["name"], "class": m["class"],
                                   "came": True})
            elif kind == "leave":
                m = self.members.pop(msg["id"], None)
                for kept in (self.places, self.quests, self.progress, self.sheets, self.tracks):
                    kept.pop(msg["id"], None)
                self.pins = {k: p for k, p in self.pins.items() if k[0] != msg["id"]}
                if m:
                    self.lines.append({"at": time.time(), "id": m["id"], "name": m["name"], "class": m["class"],
                                       "came": False})
            elif kind == "member":
                if msg["id"] in self.members:
                    self.members[msg["id"]].update({k: v for k, v in msg.items() if k not in ("t", "id")})
            elif kind == "moved":
                now = self.now()
                for mid, m, x, y, f, h, s in msg.get("p", ()):
                    if mid in self.members:
                        self.places[mid] = {"map": m, "x": x / 65535, "y": y / 65535, "facing": f / 65535 * 2 * math.pi,
                                            "health": None if h < 0 else h / 10, "fight": bool(s & wire.FIGHT),
                                            "dead": bool(s & wire.DEAD), "ghost": bool(s & wire.GHOST)}
                        self.tracks.setdefault(mid, wire.Track()).add(m, x, y, h, s, now)
                for mid, inst in msg.get("in", ()):
                    if mid in self.members:
                        self.places[mid] = {"inside": inst}
                for mid in msg.get("gone", ()):
                    self.places.pop(mid, None)
            elif kind == "rate":
                self.rate = msg["rate"]
            elif kind == "track":
                if msg["id"] in self.members:
                    self.tracks[msg["id"]] = wire.Track.load(msg)
            elif kind == "group":
                self.group = frozenset(msg["ids"])
            elif kind == "sheet":
                self.sheets[msg["id"]] = msg.get("sheet")
                self.sheet_came.notify_all()
            elif kind in ("quests", "progress"):
                (self.quests if kind == "quests" else self.progress)[msg["id"]] = msg
            elif kind == "pin":
                if msg["id"] == self.you or msg["id"] in self.members:
                    if len(self.pins) >= MEMBERS_MOST * wire.PINS_MOST:
                        raise wire.Bad("a server sending too many pins")
                    self.pins[(msg["id"], msg["pin"])] = {k: msg[k] for k in ("m", "x", "y", "scope", "note")
                                                          if k in msg}
            elif kind == "unpin":
                self.pins.pop((msg["id"], msg["pin"]), None)
            self.version += kind != "ping"
        if kind in wire.CARRIED:
            body = self.joiner.add(msg["from"], msg, wire.PLAN_BODY if kind == "plan" else wire.STATE_BODY)
            if body is None:
                return
            msg = {**{k: v for k, v in msg.items() if k not in wire.PART}, "body": body}
        if kind in ("offered", "answered", "plan", "planstate", "planheard", "planmember", "quests", "progress"):
            for hear in list(self.listeners):
                try:
                    hear(msg)
                except Exception:
                    log_error("a group server message handed on")


def objective_names(quests, progress, most=3):
    entries = {q["id"]: q for q in (quests or {}).get("entries", ())}
    return {str(qid): [o.get("text", "") for o in entries[qid].get("objectives", ())]
            for qid, _ in (progress or ())[:most] if qid in entries}


def lua_status(status):
    return {"offline": "invisible", "busy": "busy"}.get(status, "online")


def release_of():
    try:
        from launcher import updater
        return (getattr(updater, "installed_version", lambda: "")() or "")[:32]
    except Exception:
        return ""
