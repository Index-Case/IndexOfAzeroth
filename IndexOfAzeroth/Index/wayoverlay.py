# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import os
import subprocess
import threading
import time

import mainstores
import nav
import store
import waystore

FOLDER = "overlay"
WANTED = "wanted.json"
INDEX = "index.json"
RESULT = "builder.json"
TILES_MOST = 36
WANTED_FOR = 15.0
WANT_AGAIN = 5.0
GRID = 8
SEGMENTS_MOST = 1500
BUILD_LIMIT = 3600
TILE = nav.TILE


def folder(ways=None):
    ways = nav.ways_folder() if ways is None else ways
    return os.path.join(ways, FOLDER) if ways else None


def tile_key(instance, row, col):
    return f"{int(instance)}/{int(row)}_{int(col)}"


def packs(instance, row, col, ways=None):
    ways = nav.ways_folder() if ways is None else ways
    if not ways:
        return []
    where = os.path.join(ways, f"p{nav.WAYS_VERSION}", str(int(instance)))
    prefix = f"{int(row)}_{int(col)}."
    return sorted(path for name, path in mainstores.listing(where).items()
                  if name.startswith(prefix) and name.endswith(".pack"))


def stamp(paths):
    out = []
    for path in paths:
        got = store.stamp(path)
        if got:
            out.append([os.path.basename(path), got[1]])
    return out


def segments(ways, instance, row, col, grid=GRID, most=SEGMENTS_MOST):
    north, west = nav.CORNER - row * TILE, nav.CORNER - col * TILE
    counts = {}
    for way in ways:
        last = None
        for p in way.get("points") or ():
            at = (round((north - p[0]) / grid), round((west - p[1]) / grid))
            if last is not None and at != last:
                seg = (last, at) if last < at else (at, last)
                counts[seg] = counts.get(seg, 0) + 1
            last = at
    kept = sorted(counts, key=lambda s: -counts[s])[:most]
    return {"g": grid, "o": [round(north, 1), round(west, 1)], "s": [v for a, b in kept for v in (*a, *b)]}


class Overlay:

    def __init__(self, ways=None, start=None, clock=time.time):
        self.ways, self.clock = ways, clock
        self.start = start or self.start_builder
        self.lock = threading.Lock()
        self.proc = None
        self.asked = (None, 0.0)

    def root(self):
        return folder(self.ways)

    def path(self, instance, row, col):
        root = self.root()
        return root and os.path.join(root, str(int(instance)), f"{int(row)}_{int(col)}.json")

    def tiles(self, instance, keys):
        out = {}
        for row, col in keys[:TILES_MOST]:
            got = store.stamp(self.path(instance, row, col)) if self.root() else None
            out[f"{row}_{col}"] = str(got[0]) if got else None
        if self.root():
            self.want([[int(instance), int(row), int(col)] for row, col in keys[:TILES_MOST]])
        return out

    def want(self, tiles):
        now = self.clock()
        with self.lock:
            same = self.asked[0] == tiles and now - self.asked[1] < WANT_AGAIN
            if not same:
                store.save_json(os.path.join(self.root(), WANTED), {"at": now, "tiles": tiles}, indent=None)
                self.asked = (tiles, now)
            if self.proc is None or self.proc.poll() is not None:
                self.proc = self.start()

    def start_builder(self):
        import game
        root = os.path.dirname(os.path.abspath(__file__))
        tools = os.path.join(root, "tools")
        log = open(os.path.join(self.root(), "builder.log"), "ab")
        try:
            return subprocess.Popen([game.console_python(), os.path.join(tools, "run_step.py"),
                                     os.path.join(self.root(), RESULT), str(BUILD_LIMIT), os.path.abspath(__file__)],
                                    cwd=root, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        finally:
            log.close()


OVERLAY = Overlay()


def build(ways=None, clock=time.time, sleep=time.sleep, rest=2.0):
    root = folder(ways)
    if not root:
        return 0
    index_path = os.path.join(root, INDEX)
    index = store.load_json(index_path, {}) or {}
    made = 0
    while True:
        wanted = store.load_json(os.path.join(root, WANTED), None) or {}
        if clock() - (wanted.get("at") or 0) > WANTED_FOR:
            return made
        did = False
        for instance, row, col in wanted.get("tiles") or ():
            paths = packs(instance, row, col, ways)
            now = stamp(paths)
            key = tile_key(instance, row, col)
            out = os.path.join(root, str(int(instance)), f"{int(row)}_{int(col)}.json")
            if index.get(key) == now and os.path.exists(out):
                continue
            store.save_json(out, segments(waystore.tile_ways(paths), instance, row, col), indent=None)
            index[key] = now
            store.save_json(index_path, index, indent=None)
            made, did = made + 1, True
            break
        if not did:
            sleep(rest)


def parse_keys(text):
    out = []
    for part in (text or "").split(",")[:TILES_MOST]:
        row, _, col = part.partition("_")
        if row.lstrip("-").isdigit() and col.lstrip("-").isdigit() and len(part) <= 9:
            out.append((int(row), int(col)))
    return out


def builder_main():
    import thispc
    thispc.answer()
    import workers
    workers._priority(workers.BELOW_NORMAL)
    root = folder()
    if not root:
        return 0
    os.makedirs(root, exist_ok=True)
    fd = os.open(os.path.join(root, "builder.lock"), os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0))
    try:
        if not waystore._lock(fd):
            return 0
        print(f"wayoverlay: {build()} tile drawings made", flush=True)
        return 0
    finally:
        os.close(fd)


if __name__ == "__main__":
    import sys
    sys.exit(builder_main())
