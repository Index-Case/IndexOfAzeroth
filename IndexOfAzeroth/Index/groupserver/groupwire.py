# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import array
import base64
import hashlib
import hmac
import json
import math
import os
import re
import struct
import zlib

PROTO = 4
DEFAULT_PORT = 47610
HEADER = 13
FRAME_MOST = 64 * 1024
UNPACKED_MOST = 1024 * 1024
COMPRESS_FROM = 2048
KEY_ROUNDS = 200_000
MAC_SIZE = 8
ZERO_MAC = bytes(MAC_SIZE)
NONCE_SIZE = 16

GUID = re.compile(r"Player-[0-9]{1,6}-[0-9A-F]{8}")
FACTIONS = ("Alliance", "Horde")


class Bad(Exception):
    pass



def new_nonce():
    return os.urandom(NONCE_SIZE)


def derive_key(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, KEY_ROUNDS)


def proof(key, role, nonce, cnonce):
    return hmac.new(key, role + nonce + cnonce, hashlib.sha256).digest()


def same(a, b):
    return hmac.compare_digest(a, b)


def unhex(text, size):
    if not isinstance(text, str) or len(text) != size * 2:
        raise Bad("hex of the wrong size")
    try:
        return bytes.fromhex(text)
    except ValueError:
        raise Bad("not hex") from None



def mac(session, counter, flags, body):
    return hmac.new(session, struct.pack(">Q", counter) + bytes((flags,)) + body, hashlib.sha256).digest()[:MAC_SIZE]


def pack(message, session=None, counter=0):
    body = json.dumps(message, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    flags = 0
    if len(body) >= COMPRESS_FROM:
        body, flags = zlib.compress(body, 6), 1
    if len(body) > FRAME_MOST:
        raise Bad("a message too big to send")
    tag = mac(session, counter, flags, body) if session else ZERO_MAC
    return struct.pack(">IB", len(body), flags) + tag + body


def header(raw):
    length, flags = struct.unpack(">IB", raw[:5])
    if length > FRAME_MOST or flags & ~1:
        raise Bad("a frame too big or with unknown flags")
    return length, flags, raw[5:HEADER]


def unpack(flags, tag, body, session=None, counter=0):
    want = mac(session, counter, flags, body) if session else ZERO_MAC
    if not same(tag, want):
        raise Bad("a frame whose MAC fails")
    if flags & 1:
        d = zlib.decompressobj()
        try:
            body = d.decompress(body, UNPACKED_MOST)
        except zlib.error:
            raise Bad("a body that doesn't inflate") from None
        if d.unconsumed_tail or not d.eof:
            raise Bad("a body that inflates past the cap")
    try:
        message = json.loads(body.decode("utf-8"), parse_constant=_no_constant)
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise Bad("a body that isn't JSON") from None
    if not isinstance(message, dict) or not isinstance(message.get("t"), str):
        raise Bad("a message with no type")
    return message


def unpack_reply(flags, tag, body, session):
    if same(tag, ZERO_MAC):
        message = unpack(flags, tag, body)
        if message["t"] not in ("refused", "bye"):
            raise Bad("an answer to a login with no MAC")
        return message
    return unpack(flags, tag, body, session, 0)


def _no_constant(name):
    raise ValueError(name)



def INT(lo, hi):
    return ("int", lo, hi)


def NUM(lo, hi):
    return ("num", lo, hi)


def STR(most, pattern=None):
    return ("str", most, re.compile(pattern) if pattern else None)


def LIST(most, item):
    return ("list", most, item)


def TUPLE(*items):
    return ("tuple", items)


def OBJ(required, optional=None):
    return ("obj", required, optional or {})


def ENUM(*values):
    return ("enum", values)


def ANY(*specs):
    return ("any", specs)


def BOX(depth_most, count_most, text_most):
    return ("box", depth_most, count_most, text_most)


def EXACT(value):
    return ("exact", value)


def OPEN(default, *values):
    return ("open", default, values)


WORD = re.compile(r"[a-z][a-z0-9]{0,31}")


BOOL = ("bool",)
ID = INT(1, 2 ** 31)
HEX16 = STR(32, r"[0-9a-f]{32}")
HEX32 = STR(64, r"[0-9a-f]{64}")


def fits(spec, value):
    kind = spec[0]
    if kind == "int":
        return type(value) is int and spec[1] <= value <= spec[2]
    if kind == "num":
        return type(value) in (int, float) and spec[1] <= value <= spec[2]
    if kind == "bool":
        return type(value) is bool
    if kind == "str":
        return isinstance(value, str) and len(value) <= spec[1] and (spec[2] is None or bool(spec[2].fullmatch(value)))
    if kind == "enum":
        return isinstance(value, str) and value in spec[1]
    if kind == "open":
        return isinstance(value, str) and value in spec[2]
    if kind == "exact":
        return type(value) is type(spec[1]) and value == spec[1]
    if kind == "list":
        return isinstance(value, list) and len(value) <= spec[1] and all(fits(spec[2], v) for v in value)
    if kind == "tuple":
        return isinstance(value, list) and len(value) == len(spec[1]) and all(map(fits, spec[1], value))
    if kind == "any":
        return any(fits(s, value) for s in spec[1])
    if kind == "obj":
        if not isinstance(value, dict):
            return False
        req, opt = spec[1], spec[2]
        if any(k not in value for k in req) or any(k not in req and k not in opt for k in value):
            return False
        return all(fits(req.get(k) or opt[k], v) for k, v in value.items())
    if kind == "box":
        return isinstance(value, dict) and boxed(value, *spec[1:])
    return False


def boxed(value, depth_most, count_most, text_most):
    stack, count = [(value, 1)], 0
    while stack:
        v, d = stack.pop()
        count += 1
        if d > depth_most or count > count_most:
            return False
        if isinstance(v, dict):
            if any(len(k) > text_most for k in v):
                return False
            stack += [(x, d + 1) for x in v.values()]
        elif isinstance(v, list):
            stack += [(x, d + 1) for x in v]
        elif isinstance(v, str) and len(v) > text_most:
            return False
    return True


class Unknown(Exception):
    pass


def known(spec, value, passed):
    kind = spec[0]
    if kind == "open":
        if not isinstance(value, str) or len(value) > 32:
            raise Bad("a word of the wrong shape")
        if value in spec[2]:
            return value
        if not WORD.fullmatch(value) or spec[1] is None:
            raise Unknown(value) if WORD.fullmatch(value) else Bad("a word of the wrong shape")
        passed[0] += 1
        return spec[1]
    if kind == "obj":
        if not isinstance(value, dict):
            raise Bad("not an object")
        req, opt = spec[1], spec[2]
        if any(k not in value for k in req):
            raise Bad("an object without a field it needs")
        out = {}
        for k, v in value.items():
            if k in req or k in opt:
                out[k] = known(req.get(k) or opt[k], v, passed)
            else:
                passed[0] += 1
        return out
    if kind == "list":
        if not isinstance(value, list) or len(value) > spec[1]:
            raise Bad("a list of the wrong shape")
        return [known(spec[2], v, passed) for v in value]
    if kind == "tuple":
        if not isinstance(value, list) or len(value) != len(spec[1]):
            raise Bad("a tuple of the wrong shape")
        return [known(s, v, passed) for s, v in zip(spec[1], value)]
    if not fits(spec, value):
        raise Bad("a value of the wrong shape")
    return value


def read(message, schemas):
    spec = schemas.get(message.get("t"))
    if spec is None:
        return None, 1
    passed = [0]
    try:
        out = known(spec, {k: v for k, v in message.items() if k != "t"}, passed)
    except Unknown:
        return None, 1
    out = {"t": message["t"], **out}
    if out["t"] in CARRIED:
        whole, part = "body" in out, [k in out for k in PART]
        if whole == any(part) or (not whole and not (all(part) and out["part"] < out["parts"])):
            raise Bad("a carried body neither whole nor one part")
    return out, passed[0]



NAME = STR(24)
ME = OBJ({"guid": STR(40, GUID.pattern), "name": NAME, "realm": STR(64), "faction": ENUM(*FACTIONS),
          "class": INT(1, 20), "race": STR(24), "level": INT(1, 100)},
         {"guild": STR(64)})
STATUSES = ("online", "busy", "away", "offline")
PRESENT = ("reloading", "loading", "unknown", "notingame")
SAID = OPEN("online", *STATUSES, *PRESENT)
SHOWN = OPEN("online", "online", "busy", "away", *PRESENT)
MEMBER = OBJ({"id": ID, "guid": STR(40, GUID.pattern), "name": NAME, "realm": STR(64), "faction": ENUM(*FACTIONS), "class": INT(1, 20),
              "race": STR(24), "level": INT(1, 100), "planFormat": INT(0, 1000), "release": STR(32),
              "status": SHOWN},
             {"guild": STR(64)})
U16 = INT(0, 65535)
PINS_MOST = 5
NOTE_MOST = 140
PIN = INT(1, 1000)
SCOPE = ENUM("all", "group")
BIG = INT(0, 2 ** 31)
COUNT = INT(0, 100000)
STAT = ANY(INT(-2 ** 53, 2 ** 53), STR(64))
SHEET = OBJ({}, {"gear": LIST(19, OBJ({"slot": INT(0, 19), "item": BIG},
                                      {"enchant": BIG, "gems": LIST(4, BIG), "bonus": LIST(8, BIG)})),
                 "talents": LIST(300, TUPLE(BIG, INT(0, 10))),
                 "trees": LIST(3, INT(0, 100)),
                 "stats": LIST(400, TUPLE(BIG, STAT))})
PLAN_ID = STR(32, r"[A-Za-z0-9_-]{1,32}")
TO = LIST(40, ID)
MAP = INT(0, 100000)
HEALTH = INT(0, 1000)
FIGHT, DEAD, GHOST = 1, 2, 4
FLAGS = INT(0, FIGHT | DEAD | GHOST)
POS = TUPLE(ID, MAP, U16, U16, U16, INT(-1, 1000), FLAGS)
TRAIL_MOST = 400
BLOOD_MOST = 600
TRACK = OBJ({"id": ID, "m": MAP, "trail": LIST(TRAIL_MOST, TUPLE(U16, U16)),
             "blood": LIST(BLOOD_MOST, TUPLE(MAP, U16, U16, INT(-1, 1000), FLAGS))})
GK = STR(96)

V = {"quests": 2, "progress": 3, "offer": 2, "answer": 1, "plan": 2, "planstate": 2, "planheard": 1, "planmember": 2}
OBJECTIVE = OBJ({"have": COUNT, "need": COUNT}, {"text": STR(200), "type": STR(24), "done": BOOL})
QUEST = OBJ({"id": ID}, {"level": INT(0, 100), "done": BOOL, "failed": BOOL, "timer": INT(0, 10 ** 7),
                         "objectives": LIST(10, OBJECTIVE)})
QUESTS = {"v": EXACT(V["quests"]), "entries": LIST(35, QUEST)}
DONE_MOST = 2000
ANSWER = OPEN("asked", "yes", "no", "asked")
PROGRESS = ({"v": EXACT(V["progress"])},
            {"plan": PLAN_ID, "version": BIG, "gk": GK, "text": STR(200),
             "quests": LIST(35, TUPLE(ID, LIST(10, TUPLE(COUNT, COUNT)))),
             "done": LIST(DONE_MOST, ID),
             "reload": BIG,
             "ready": BOOL, "why": STR(16, r"[a-z]{1,16}"),
             "answers": LIST(40, TUPLE(STR(40, GUID.pattern), ANSWER, NAME))})
OFFER_BODY = BOX(6, 300, 400)
PLAN_BODY = BOX(16, 400000, 2000)
STATE_BODY = BOX(8, 40000, 400)
PARTS_MOST = 40
PART_CHARS = 48000
PART = {"part": INT(0, PARTS_MOST - 1), "parts": INT(1, PARTS_MOST), "data": STR(PART_CHARS, r"[A-Za-z0-9+/]*={0,2}")}
STANCE = OPEN(None, "keep", "solo", "back", "replan")

SAILINGS = OBJ({"lines": LIST(32, OBJ({"line": STR(96), "stop": INT(0, 15), "time": NUM(1, 10**11),
                                      "cycle": ANY(EXACT(0), NUM(30, 7200))}))})
CLIENT = {
    "sailings": SAILINGS,
    "login": OBJ({"proto": INT(0, 1000), "planFormat": INT(0, 1000), "release": STR(32), "cnonce": HEX16,
                  "proof": HEX32, "me": ME, "status": SAID}),
    "pos": OBJ({}, {"m": MAP, "x": U16, "y": U16, "f": U16, "h": HEALTH, "s": FLAGS, "in": BIG}),
    "me": OBJ({}, {"level": INT(1, 100), "guild": STR(64)}),
    "status": OBJ({"status": SAID}),
    "pin": OBJ({"pin": PIN, "m": INT(0, 100000), "x": U16, "y": U16, "scope": SCOPE}, {"note": STR(NOTE_MOST)}),
    "unpin": OBJ({"pin": PIN}),
    "roster": OBJ({"guids": LIST(40, STR(40, GUID.pattern))}),
    "sheet": OBJ({"sheet": SHEET}),
    "ask": OBJ({"id": ID}),
    "quests": OBJ(QUESTS),
    "progress": OBJ(*PROGRESS),
    "offer": OBJ({"v": EXACT(V["offer"]), "plan": PLAN_ID, "to": TO, "body": OFFER_BODY}),
    "answer": OBJ({"v": EXACT(V["answer"]), "plan": PLAN_ID, "to": ID, "yes": BOOL}),
    "plan": OBJ({"v": EXACT(V["plan"]), "plan": PLAN_ID, "to": TO}, {"body": PLAN_BODY, **PART}),
    "planstate": OBJ({"v": EXACT(V["planstate"]), "plan": PLAN_ID, "to": TO, "n": BIG}, {"body": STATE_BODY, **PART}),
    "planheard": OBJ({"v": EXACT(V["planheard"]), "plan": PLAN_ID, "to": ID, "n": BIG}),
    "planmember": OBJ({"v": EXACT(V["planmember"]), "plan": PLAN_ID, "to": TO, "state": STANCE}),
    "ping": OBJ({}),
}

WHY = ENUM("password", "version", "full", "busy", "bad", "slow", "quiet", "replaced", "stopping", "rate")
SERVER = {
    "sailings": SAILINGS,
    "hello": OBJ({"proto": INT(0, 1000), "salt": HEX16, "nonce": HEX16, "name": STR(64)}),
    "refused": OBJ({"why": WHY}, {"proto": INT(0, 1000)}),
    "welcome": OBJ({"proof": HEX32, "you": ID, "members": LIST(100000, MEMBER), "rate": NUM(0.1, 10),
                    "bothFactions": BOOL}),
    "join": OBJ({"member": MEMBER}),
    "leave": OBJ({"id": ID}),
    "member": OBJ({"id": ID}, {"level": INT(1, 100), "guild": STR(64), "status": SHOWN}),
    "pin": OBJ({"id": ID, "pin": PIN, "m": INT(0, 100000), "x": U16, "y": U16, "scope": SCOPE},
               {"note": STR(NOTE_MOST)}),
    "unpin": OBJ({"id": ID, "pin": PIN}),
    "moved": OBJ({}, {"p": LIST(100000, POS), "in": LIST(100000, TUPLE(ID, BIG)), "gone": LIST(100000, ID)}),
    "rate": OBJ({"rate": NUM(0.1, 10)}),
    "track": TRACK,
    "group": OBJ({"ids": LIST(40, ID)}),
    "sheet": OBJ({"id": ID}, {"sheet": SHEET}),
    "quests": OBJ({"id": ID, **QUESTS}),
    "progress": OBJ({"id": ID, **PROGRESS[0]}, PROGRESS[1]),
    "offered": OBJ({"v": EXACT(V["offer"]), "plan": PLAN_ID, "from": ID, "to": TO, "body": OFFER_BODY}),
    "answered": OBJ({"v": EXACT(V["answer"]), "plan": PLAN_ID, "from": ID, "yes": BOOL}, {"busy": BOOL}),
    "plan": OBJ({"v": EXACT(V["plan"]), "plan": PLAN_ID, "from": ID}, {"body": PLAN_BODY, **PART}),
    "planstate": OBJ({"v": EXACT(V["planstate"]), "plan": PLAN_ID, "from": ID, "n": BIG}, {"body": STATE_BODY, **PART}),
    "planheard": OBJ({"v": EXACT(V["planheard"]), "plan": PLAN_ID, "from": ID, "n": BIG}),
    "planmember": OBJ({"v": EXACT(V["planmember"]), "plan": PLAN_ID, "from": ID, "state": STANCE}),
    "bye": OBJ({"why": WHY}),
    "ping": OBJ({}),
}
CARRIED = ("plan", "planstate")


def check(message, schemas):
    spec = schemas.get(message.get("t"))
    if spec is None or not fits(spec, {k: v for k, v in message.items() if k != "t"}):
        return False
    if message["t"] in CARRIED:
        whole, part = "body" in message, [k in message for k in PART]
        if whole == any(part) or (not whole and not (all(part) and message["part"] < message["parts"])):
            return False
    return True



def split(body):
    raw = json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    if len(raw) > UNPACKED_MOST:
        raise ValueError("a body past the cap")
    if len(zlib.compress(raw, 6)) < FRAME_MOST - 1024:
        return [{"body": body}]
    packed = base64.b64encode(zlib.compress(raw, 9)).decode("ascii")
    size = PART_CHARS - PART_CHARS % 4
    chunks = [packed[i:i + size] for i in range(0, len(packed), size)]
    if len(chunks) > PARTS_MOST:
        raise ValueError("a body in too many parts")
    return [{"part": i, "parts": len(chunks), "data": c} for i, c in enumerate(chunks)]


class Joiner:

    JOINS_MOST = 8

    def __init__(self):
        self.open = {}

    def add(self, sender, message, spec):
        if "body" in message:
            return message["body"]
        key = (sender, message["t"], message["plan"])
        got = self.open.get(key)
        if got is None or got["parts"] != message["parts"]:
            got = self.open[key] = {"parts": message["parts"], "got": {}}
            while len(self.open) > self.JOINS_MOST:
                del self.open[next(iter(self.open))]
        got["got"][message["part"]] = message["data"]
        if len(got["got"]) < got["parts"]:
            return None
        del self.open[key]
        try:
            packed = base64.b64decode("".join(got["got"][i] for i in range(got["parts"])), validate=True)
            d = zlib.decompressobj()
            raw = d.decompress(packed, UNPACKED_MOST)
            if d.unconsumed_tail or not d.eof:
                return None
            body = json.loads(raw.decode("utf-8"), parse_constant=_no_constant)
        except (ValueError, zlib.error, UnicodeDecodeError, RecursionError):
            return None
        return body if fits(spec, body) else None



PLACE_KEYS = ("m", "x", "y")


def pos_kind(msg):
    keys = set(msg) - {"t"}
    if keys == {"in"}:
        return "inside"
    if not keys:
        return "nowhere"
    if "in" not in keys and keys >= set(PLACE_KEYS):
        return "place"
    return None


class Track:

    TRAIL_GAP = 0.5
    TRAIL_STEP = 98

    __slots__ = ("m", "trail", "blood", "at", "last")

    def __init__(self):
        self.clear()

    def clear(self):
        self.m, self.trail, self.blood, self.at, self.last = None, array.array("H"), array.array("l"), None, None

    def __bool__(self):
        return bool(self.trail) or bool(self.blood)

    def add(self, m, x, y, h, s, now):
        if m != self.m or not self.trail:
            self.m, self.trail = m, array.array("H", (x, y))
            self.at = now
        elif now - self.at >= self.TRAIL_GAP and math.hypot(x - self.trail[-2], y - self.trail[-1]) > self.TRAIL_STEP:
            self.trail.extend((x, y))
            self.at = now
            if len(self.trail) > 2 * TRAIL_MOST:
                del self.trail[:2]
        if (h, s) != self.last:
            self.last = (h, s)
            if not s:
                self.blood = array.array("l", (m, x, y, h, s))
            else:
                self.blood.extend((m, x, y, h, s))
                if len(self.blood) > 5 * BLOOD_MOST:
                    del self.blood[:5]

    @classmethod
    def load(cls, msg):
        t = cls()
        t.m = msg["m"]
        t.trail = array.array("H", (v for point in msg["trail"] for v in point))
        t.blood = array.array("l", (v for entry in msg["blood"] for v in entry))
        t.at = float("-inf")
        t.last = tuple(msg["blood"][-1][3:]) if msg["blood"] else None
        return t

    def message(self, mid):
        if not self:
            return None
        t, b = self.trail, self.blood
        return {"t": "track", "id": mid, "m": self.m, "trail": [[t[i], t[i + 1]] for i in range(0, len(t), 2)],
                "blood": [list(b[i:i + 5]) for i in range(0, len(b), 5)]}
