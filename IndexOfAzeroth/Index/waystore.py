# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import contextlib
import hashlib
import json
import os
import re
import struct
import sys
import threading
import zlib
from collections import OrderedDict

import jsontext
import mainstores

FORMAT = 1
ROLE = "server"
FRAME = struct.Struct("<II")
STRING, WAY, HEAD = 1, 2, 3
TILE_ROWS = 128
TILES_HELD = 400
OPEN_HELD = 48


def varint(n, out):
    n = (n << 1) ^ (n >> 63) if -(1 << 63) <= n < (1 << 63) else None
    if n is None:
        raise OverflowError("a varint past 64 bits")
    while n > 0x7F:
        out.append((n & 0x7F) | 0x80)
        n >>= 7
    out.append(n)


def read_varint(buf, at):
    shift = n = 0
    while True:
        b = buf[at]
        at += 1
        n |= (b & 0x7F) << shift
        if b < 0x80:
            return (n >> 1) ^ -(n & 1), at
        shift += 7


def text(s, out):
    raw = s.encode("utf-8")
    varint(len(raw), out)
    out += raw


def read_text(buf, at):
    n, at = read_varint(buf, at)
    return bytes(buf[at:at + n]).decode("utf-8"), at + n


def tenths(points):
    out = []
    for p in points:
        if not isinstance(p, list) or len(p) not in (2, 3) or not all(type(v) is float for v in p):
            return None
        ints = [round(v * 10) for v in p]
        if any(i / 10 != v for i, v in zip(ints, p)):
            return None
        out.append(ints)
    return out


def pack_way(way):
    out = bytearray()
    points = way.get("points")
    ints = tenths(points) if isinstance(points, list) else None
    if ints is None:
        out.append(1)
        out += jsontext.dumps(way).encode("utf-8")
        return bytes(out)
    out.append(0)
    text(jsontext.dumps({**way, "points": None}), out)
    varint(len(ints), out)
    last = [0, 0, 0]
    for p in ints:
        out.append(len(p))
        for i, v in enumerate(p):
            varint(v - last[i], out)
            last[i] = v
    return bytes(out)


def unpack_way(raw):
    if raw[0] == 1:
        return json.loads(bytes(raw[1:]).decode("utf-8"))
    fields, at = read_text(raw, 1)
    way = json.loads(fields)
    n, at = read_varint(raw, at)
    last, points = [0, 0, 0], []
    for _ in range(n):
        size = raw[at]
        at += 1
        p = []
        for i in range(size):
            step, at = read_varint(raw, at)
            last[i] += step
            p.append(last[i] / 10)
        points.append(p)
    way["points"] = points
    return way


def digest(key_text):
    return hashlib.blake2b(key_text.encode("utf-8"), digest_size=16).digest()


def split_data(data):
    return repr(tuple(data[:-1])), repr(data[-1])


def frames(buf, at=0):
    out = []
    while at + FRAME.size <= len(buf):
        size, crc = FRAME.unpack_from(buf, at)
        end = at + FRAME.size + size
        if size == 0 or end > len(buf):
            break
        body = buf[at + FRAME.size:end]
        if zlib.crc32(body) != crc:
            break
        out.append((body, end))
        at = end
    return out


def framed(body):
    return FRAME.pack(len(body), zlib.crc32(body)) + body


def string_record(sid, s):
    out = bytearray([STRING])
    varint(sid, out)
    text(s, out)
    return framed(bytes(out))


def way_record(key_digest, rules_sid, head_sid, tail, box, way):
    out = bytearray([WAY])
    out += key_digest
    varint(rules_sid, out)
    varint(head_sid, out)
    text(tail, out)
    if box is None:
        out.append(0)
    elif len(box) == 4 and all(hasattr(v, "__index__") and not isinstance(v, bool) for v in box):
        out.append(1)
        for v in box:
            varint(int(v), out)
    else:
        out.append(2)
        text(jsontext.dumps(list(box)), out)
    out += pack_way(way)
    return framed(bytes(out))


def read_record(body, strings):
    kind = body[0]
    if kind == STRING:
        sid, at = read_varint(body, 1)
        s, _ = read_text(body, at)
        return STRING, (sid, s)
    if kind == HEAD:
        return HEAD, read_varint(body, 1)[0]
    if kind != WAY:
        raise ValueError(f"no record kind {kind}")
    key_digest, at = bytes(body[1:17]), 17
    rules_sid, at = read_varint(body, at)
    head_sid, at = read_varint(body, at)
    tail, at = read_text(body, at)
    flag, at = body[at], at + 1
    if flag == 0:
        box = None
    elif flag == 1:
        box = []
        for _ in range(4):
            v, at = read_varint(body, at)
            box.append(v)
    else:
        raw, at = read_text(body, at)
        box = json.loads(raw)
    return WAY, (key_digest, (strings[rules_sid], strings[head_sid], tail, box, bytes(body[at:])))


def _lock(fd):
    if sys.platform == "win32":
        import msvcrt
        os.lseek(fd, 0, os.SEEK_SET)
        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True
    import fcntl
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True


class Tile:

    def __init__(self):
        self.read = {}
        self.ways = {}


class Store:

    def __init__(self, folder, version):
        self.folder, self.version = folder, version
        self.root = os.path.join(folder, f"p{version}")
        self.lock = threading.Lock()
        self.tiles = OrderedDict()
        self.writer = None
        self.open = OrderedDict()
        self.puts = 0

    def tile_dir(self, instance):
        return os.path.join(self.root, str(instance))

    def get(self, instance, tile, key_text, accept=lambda rules, head, tail, box: True):
        d = digest(key_text)
        with self.lock:
            held = self._tile(instance, tile)
            got = self._read(held, d)
            if got is None or not accept(*got[:4]):
                self._grow(instance, tile, held)
                got = self._read(held, d)
        if got is None or not accept(*got[:4]):
            return None
        rules, head, tail, box, packed = got
        return rules, head, tail, box, unpack_way(packed)

    @staticmethod
    def _read(held, d):
        got = held.ways.get(d)
        try:
            return None if got is None else read_record(got[0], got[1])[1][1]
        except (KeyError, ValueError, IndexError, UnicodeDecodeError):
            return None

    def _tile(self, instance, tile):
        at = (instance,) + tuple(tile)
        held = self.tiles.get(at)
        if held is None:
            held = self.tiles[at] = Tile()
            self._grow(instance, tile, held)
            while len(self.tiles) > TILES_HELD:
                self.tiles.popitem(last=False)
        self.tiles.move_to_end(at)
        return held

    def _grow(self, instance, tile, held):
        folder = self.tile_dir(instance)
        prefix = f"{tile[0]}_{tile[1]}."
        try:
            names = [n for n in os.listdir(folder) if n.startswith(prefix) and n.endswith(".pack")]
        except OSError:
            return
        for name in names:
            path = os.path.join(folder, name)
            at, strings, fmt = held.read.get(path, (0, {}, None))
            try:
                with open(path, "rb") as f:
                    f.seek(at)
                    buf = f.read()
            except OSError:
                continue
            for body, end in frames(buf):
                kind = body[0]
                if kind == WAY and fmt == FORMAT:
                    held.ways[bytes(body[1:17])] = (body, strings)
                else:
                    try:
                        kind, got = read_record(body, strings)
                    except (KeyError, ValueError, IndexError, UnicodeDecodeError):
                        break
                    if kind == HEAD:
                        fmt = got
                    elif fmt != FORMAT:
                        break
                    else:
                        strings[got[0]] = got[1]
                held.read[path] = (at + end, strings, fmt)

    def put(self, instance, tile, key_text, rules, data, box, way):
        mainstores.refuse_write(self.root)
        head, tail = split_data(data)
        with self.lock:
            fd, sids = self._pack(instance, tile)
            out = bytearray()
            for s in (rules, head):
                if s not in sids:
                    sids[s] = len(sids)
                    out += string_record(sids[s], s)
            out += way_record(digest(key_text), sids[rules], sids[head], tail, box, way)
            os.write(fd, bytes(out))
            self.puts += 1
            held = self.tiles.get((instance,) + tuple(tile))
            if held is not None:
                self._grow(instance, tile, held)

    def _writer_name(self):
        if self.writer is None:
            folder = os.path.join(self.root, "writers")
            os.makedirs(folder, exist_ok=True)
            for n in range(1, 1000):
                name = ROLE if n == 1 else f"{ROLE}-{n}"
                fd = os.open(os.path.join(folder, name + ".lock"), os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0))
                if _lock(fd):
                    self.writer = (name, fd)
                    break
                os.close(fd)
            else:
                raise OSError(f"no writer name free under {folder}")
        return self.writer[0]

    def _pack(self, instance, tile):
        name = f"{tile[0]}_{tile[1]}.{self._writer_name()}.pack"
        path = os.path.join(self.tile_dir(instance), name)
        got = self.open.get(path)
        if got is not None:
            self.open.move_to_end(path)
            return got
        os.makedirs(self.tile_dir(instance), exist_ok=True)
        fd = os.open(path, os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0))
        try:
            size, buf = os.fstat(fd).st_size, bytearray()
            while len(buf) < size:
                piece = os.read(fd, size - len(buf))
                if not piece:
                    break
                buf += piece
            good, sids, fmt = 0, {}, None
            for body, end in frames(buf):
                if body[0] == HEAD:
                    fmt = read_varint(body, 1)[0]
                elif body[0] == STRING:
                    sid, at = read_varint(body, 1)
                    sids[read_text(body, at)[0]] = sid
                good = end
            if fmt not in (None, FORMAT):
                good, sids = 0, {}
            if good != size:
                os.ftruncate(fd, good)
            os.lseek(fd, good, os.SEEK_SET)
            if good == 0:
                head = bytearray([HEAD])
                varint(FORMAT, head)
                os.write(fd, framed(bytes(head)))
        except BaseException:
            os.close(fd)
            raise
        got = self.open[path] = [fd, sids]
        while len(self.open) > OPEN_HELD:
            _, (old, _) = self.open.popitem(last=False)
            with contextlib.suppress(OSError):
                os.close(old)
        return got

    def close(self):
        with self.lock:
            for fd, _ in self.open.values():
                with contextlib.suppress(OSError):
                    os.close(fd)
            self.open.clear()
            if self.writer is not None:
                with contextlib.suppress(OSError):
                    os.close(self.writer[1])
                self.writer = None

    def count(self):
        ways, keys, size = 0, set(), 0
        for top, _, names in os.walk(self.root):
            for name in names:
                if not name.endswith(".pack"):
                    continue
                with open(os.path.join(top, name), "rb") as f:
                    buf = f.read()
                size += len(buf)
                for body, _ in frames(buf):
                    if body[0] == WAY:
                        ways += 1
                        keys.add(bytes(body[1:17]))
        return ways, len(keys), size


_stores = {}
_stores_lock = threading.Lock()


def store(folder, version):
    at = (os.path.normcase(os.path.abspath(folder)), version)
    with _stores_lock:
        if at not in _stores:
            _stores[at] = Store(folder, version)
        return _stores[at]


def puts():
    with _stores_lock:
        return sum(s.puts for s in _stores.values())


def close_all():
    with _stores_lock:
        for s in _stores.values():
            s.close()


def prune(folder, version):
    try:
        names = os.listdir(folder)
    except OSError:
        return 0
    if f"p{version}" not in names:
        return 0
    gone, here = 0, os.path.normcase(os.path.abspath(folder))
    with _stores_lock:
        older = [s for (at, v), s in _stores.items() if at == here and v < version]
    for s in older:
        s.close()
    for name in names:
        m = re.fullmatch(r"p(\d+)", name)
        if not m or int(m[1]) >= version:
            continue
        for top, dirs, files in os.walk(os.path.join(folder, name), topdown=False):
            for f in files:
                with contextlib.suppress(OSError):
                    os.remove(os.path.join(top, f))
                    gone += 1
            with contextlib.suppress(OSError):
                os.rmdir(top)
    return gone


def tile_ways(paths):
    newest = {}
    for path in paths:
        try:
            with open(path, "rb") as f:
                buf = f.read()
        except OSError:
            continue
        fmt = None
        for body, _ in frames(buf):
            if body[0] == WAY and fmt == FORMAT:
                newest[bytes(body[1:17])] = body
            elif body[0] == HEAD:
                fmt = read_varint(body, 1)[0]
            elif body[0] != STRING or fmt != FORMAT:
                break
    for body in newest.values():
        try:
            yield unpack_way(read_record(body, _ANY_STRING)[1][1][4])
        except (KeyError, ValueError, IndexError, UnicodeDecodeError):
            continue


class _AnyString(dict):

    def __missing__(self, key):
        return None


_ANY_STRING = _AnyString()


def way_tile(row, col):
    return row // TILE_ROWS, col // TILE_ROWS
