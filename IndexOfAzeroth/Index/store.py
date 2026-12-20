# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import contextlib
import hashlib
import json
import os
import re
import sys
import threading
import time
import jsontext
import mainstores
import storedonly
import storewriter
try:
    import msvcrt
except ImportError:
    msvcrt = None

ROOT = os.path.dirname(os.path.abspath(__file__))
REFRESH = os.path.join(ROOT, "data", "buildcache", "refresh.json")
if os.environ.get("WCC_TRAFFIC_LOG"):
    import traffic
    traffic.log_to_file(os.environ["WCC_TRAFFIC_LOG"])

MISSING = os.path.join(ROOT, "data", "buildcache", "missing.json")
RECHECK = 86400
_lock = threading.RLock()
SWAP_TRIES, SWAP_WAIT = 50, 0.04


@contextlib.contextmanager
def locked(path):
    mainstores.refuse_write(path)
    with _lock:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".lock", "a+b") as f:
            if msvcrt:
                while True:
                    try:
                        f.seek(0)
                        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                        break
                    except OSError:
                        time.sleep(0.02)
            try:
                yield
            finally:
                if msvcrt:
                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


def write_bytes(path, data):
    mainstores.refuse_write(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    part =f"{path}.{os.getpid()}.{threading.get_ident()}.part"
    with open(part, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    for attempt in range(SWAP_TRIES):
        try:
            os.replace(part, path)
            forget_kept(path)
            return
        except PermissionError:
            if attempt == SWAP_TRIES - 1:
                with contextlib.suppress(OSError):
                    os.remove(part)
                raise
            time.sleep(SWAP_WAIT)


def save_json(path, obj, indent=1, sort_keys=False):
    write_bytes(path, jsontext.dumps(obj, indent, sort_keys).encode("utf-8"))


def write_fetched(path, data):
    write_bytes(path, data)
    given = storedonly.given()
    if given is not None:
        given.stored(path, data)


def stamp(path):
    try:
        st = path.stat() if isinstance(path, os.DirEntry) else os.stat(path)
    except OSError:
        return None
    return st.st_mtime_ns, st.st_size


_digests = {}


def digest(path):
    now = stamp(path)
    if now is None:
        return None
    with _lock:
        got = _digests.get(path)
    if got is not None and got[0] == now:
        return got[1]
    h = hashlib.blake2b(digest_size=16)
    try:
        with open(path, "rb") as f:
            for block in iter(lambda: f.read(1 << 20), b""):
                h.update(block)
    except OSError:
        return None
    with _lock:
        _digests[path] = (now, h.hexdigest())
    return h.hexdigest()


_kept = {}


def kept(path, read, missing=None, how=None):
    with _lock:
        held = _kept.setdefault((path, read if how is None else how), [threading.Lock(), None, None])
    with held[0]:
        now = stamp(path)
        if now is None:
            held[1] = held[2] = None
            return missing
        if held[1] != now:
            held[2], held[1] = read(path), now
        return held[2]


def kept_json(path, default, shape=None):
    def shaped(p):
        got = load_json(p, default, pieces=True)
        return got if shape is None or got is default else shape(got)
    if storewriter.waiting(path) is not None:
        return shaped(path)
    return kept(path, shaped, default, ("json", shape))


def forget_kept(path):
    with _lock:
        for key in [k for k in _kept if k[0] == path]:
            del _kept[key]
    with _paced_lock:
        _paced.pop(path, None)


PACE = 1.0
PACE_IDLE = 60.0
_paced = {}
_paced_lock = threading.Lock()
_looker = []


def paced(key, look):
    if PACE <= 0:
        return look()
    now = time.monotonic()
    with _paced_lock:
        got = _paced.get(key)
        if got is not None and now - got[1] < 3 * PACE:
            got[2] = now
            return got[0]
    answer = look()
    with _paced_lock:
        _paced[key] = [answer, now, now, look]
        if not _looker:
            from serverlog import start_thread
            _looker.append(start_thread("file looks", _look_again))
    return answer


def _look_again():
    while True:
        time.sleep(PACE or 1.0)
        now = time.monotonic()
        with _paced_lock:
            for key in [k for k, v in _paced.items() if now - v[2] > PACE_IDLE]:
                del _paced[key]
            due = [(k, v[3]) for k, v in _paced.items() if now - v[1] >= PACE]
        for key, look in due:
            try:
                answer = look()
            except Exception:
                continue
            with _paced_lock:
                if key in _paced:
                    _paced[key][0], _paced[key][1] = answer, time.monotonic()


def load_json(path, default, hook=None, pieces=False):
    def decode(text):
        if hook is None and (pieces or len(text) >= BATCH_THRESHOLD):
            return decode_pieces(text, pieces)
        return json.loads(text, object_hook=hook)
    waiting = storewriter.waiting(path)
    if waiting is not None:
        return decode(waiting)
    for attempt in range(SWAP_TRIES):
        try:
            with open(path, encoding="utf-8") as f:
                return decode(f.read())
        except FileNotFoundError:
            return default
        except PermissionError:
            if attempt == SWAP_TRIES - 1:
                raise
            time.sleep(SWAP_WAIT)
        except ValueError:
            if mainstores.in_main(path):
                return default
            try:
                os.replace(path, f"{path}.unreadable-{time.strftime('%Y%m%d-%H%M%S')}")
            except OSError:
                pass
            return default


_SPACE = re.compile(r"[ \t\n\r]*")
_MEMBER = json.JSONDecoder()
PIECES_DEPTH = 2
BATCH_THRESHOLD = 1024 * 1024
YIELD_CHARS = 256 * 1024


def _batches(text):
    if len(text) < BATCH_THRESHOLD:
        return {}
    import native
    try:
        runs = native.call("json_batches", text)
    except UnicodeEncodeError:
        return {}
    return {i: end for start, end in runs or () if (i := _SPACE.match(text, start).end()) < end}


def decode_pieces(text, pieces=True):
    if isinstance(text, (bytes, bytearray)):
        text = text.decode(json.detect_encoding(text), "surrogatepass")
    if text.startswith("\ufeff"):
        return json.loads(text)
    batches = _batches(text)
    if not batches and not pieces:
        return json.loads(text)
    try:
        value, end = _piece(text, _SPACE.match(text).end(), PIECES_DEPTH, batches)
        if _SPACE.match(text, end).end() != len(text):
            raise ValueError("extra data")
        return value
    except (ValueError, IndexError, RecursionError):
        return json.loads(text)


def _batch(text, start, end, opening, closing):
    if start // YIELD_CHARS != end // YIELD_CHARS:
        time.sleep(1e-6)
    return json.loads(opening + text[start:end] + closing)


def _piece(s, i, depth, batches):
    c = s[i:i + 1]
    if (depth > 0 or batches) and c == "{":
        out = {}
        i = _SPACE.match(s, i + 1).end()
        if s[i:i + 1] == "}":
            return out, i + 1
        while True:
            end = batches.get(i)
            if end is not None:
                out.update(_batch(s, i, end, "{", "}"))
                i = end
            else:
                if s[i:i + 1] != '"':
                    raise ValueError("expecting a key")
                key, i = json.decoder.scanstring(s, i + 1, True)
                i = _SPACE.match(s, i).end()
                if s[i:i + 1] != ":":
                    raise ValueError("expecting a colon")
                out[key], i = _piece(s, _SPACE.match(s, i + 1).end(), depth - 1, batches)
            i = _SPACE.match(s, i).end()
            if s[i:i + 1] == "}":
                return out, i + 1
            if s[i:i + 1] != ",":
                raise ValueError("expecting a comma")
            i = _SPACE.match(s, i + 1).end()
    if (depth > 0 or batches) and c == "[":
        out = []
        i = _SPACE.match(s, i + 1).end()
        if s[i:i + 1] == "]":
            return out, i + 1
        while True:
            end = batches.get(i)
            if end is not None:
                out.extend(_batch(s, i, end, "[", "]"))
                i = end
            else:
                value, i = _piece(s, i, depth - 1, batches)
                out.append(value)
            i = _SPACE.match(s, i).end()
            if s[i:i + 1] == "]":
                return out, i + 1
            if s[i:i + 1] != ",":
                raise ValueError("expecting a comma")
            i = _SPACE.match(s, i + 1).end()
    return _MEMBER.raw_decode(s, i)


def _marks():
    return set(load_json(REFRESH, []))


def mark_refresh(names):
    names = set(names)
    if not names:
        return
    with locked(REFRESH):
        save_json(REFRESH, sorted(_marks() | names))


def refresh_due(name):
    return name in _marks()


def refreshed(name):
    if not refresh_due(name):
        return
    with locked(REFRESH):
        marks = _marks()
        if name in marks:
            save_json(REFRESH, sorted(marks - {name}))



def running_builder():
    base = os.path.basename(sys.argv[0]) if sys.argv and sys.argv[0] else ""
    return base[6:-3] if base.startswith("build_") and base.endswith(".py") else None


BUILDER_RUN = "WCC_BUILDER_RUN"


def start_builder_run():
    os.environ[BUILDER_RUN] = f"{os.getpid()}.{time.time_ns()}"


def builder_run():
    return os.environ.get(BUILDER_RUN) or str(os.getpid())


def mark_missing(source, names, builder=None):
    names = set(names)
    if not names:
        return
    builder, now = builder or running_builder(), round(time.time())
    with locked(MISSING):
        m = load_json(MISSING, {})
        for n in names:
            e = m.setdefault(f"{source}|{n}", {"source": source, "name": n, "since": now})
            e["asked"] = now
            if builder:
                e["builder"] = builder
        save_json(MISSING, m, indent=None)


def found(source, names):
    names = set(names)
    if not names or not any(e["source"] == source and e["name"] in names for e in missing()):
        return
    with locked(MISSING):
        m = load_json(MISSING, {})
        for n in names:
            m.pop(f"{source}|{n}", None)
        save_json(MISSING, m, indent=None)


def missing(source=None):
    return [e for e in load_json(MISSING, {}).values() if source is None or e["source"] == source]


def missing_due(source, name):
    e = load_json(MISSING, {}).get(f"{source}|{name}")
    return bool(e) and time.time() - e.get("asked", 0) >= RECHECK


def missing_builders():
    return {e["builder"] for e in missing() if e.get("builder")}
