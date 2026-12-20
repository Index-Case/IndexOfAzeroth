# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import math
from functools import lru_cache
from statistics import median

from scipy.spatial import cKDTree

import mapzones
import nav

SAMPLE = 60
NEAR = 160
HUB_ROAD = 900
DUNGEON = 300
SEVERE = 10
NORMAL = 2


class Walk(tuple):

    def __new__(cls, yards, counted, cut, points):
        walk = super().__new__(cls, (yards, counted, cut))
        walk.points = points
        return walk


@lru_cache(maxsize=4)
def camps(world, inst, off):
    rows = []
    spots = world.mob_spots()
    for npc, mob in world.mobs.items():
        if mob[3] or not mob[1] or not world.attacks(npc, 0) or not world.fightable(npc, off):
            continue
        rows.extend((n, w, (mob[1] + mob[2]) / 2) for (n, w, i), share in spots.get(npc, ()) if i == inst and share)
    return (cKDTree([row[:2] for row in rows]), rows) if rows else (None, [])


def samples(start, points):
    x, y = start[:2]
    for point in points:
        a, b = point[:2]
        length = math.hypot(a - x, b - y)
        count = math.ceil(length / SAMPLE)
        for k in range(count):
            t = (k + 0.5) / count
            yield x + (a - x) * t, y + (b - y) * t, length / count
        x, y = a, b


class Traffic:
    def __init__(self, hub, side, level):
        self.hub, self.side, self.level = hub, side, level
        data = getattr(hub.routes, "data", {})
        self.hubs = [(n["map"], *n["at"][:2]) for n in data.get("flights", {}).get("nodes", ())
                     if n.get("side") != side]
        self.hubs.extend(r[end][:3] for r in data.get("rides", ()) for end in ("a", "b")
                         if r.get("side") != side and end in r)
        levels = {d["instance"]: d["levels"][1] for d in getattr(getattr(hub, "dungeons", None), "list", ())
                  if d.get("instance") and len(d.get("levels") or ()) >= 2}
        self.doors = [(*d["outside"][:3], levels[d["inside"][0]]) for d in data.get("doors", ())
                      if d.get("outside") and d.get("inside") and levels.get(d["inside"][0]) and d.get("side") != side]
        self.tiles = {}
        self.measured = {}

    def road(self, inst, n, w):
        r, c = nav.cell_of(n, w)
        key = inst, c // 128, r // 128
        if key not in self.tiles:
            tile = nav.navstore.load_npz(nav.road_path(*key))
            self.tiles[key] = tile.get("road") if tile else None
        road = self.tiles[key]
        if road is None:
            return False
        r, c = r % 128, c % 128
        return road[max(0, r-1):r+2, max(0, c-1):c+2].max() >= 64

    def assess(self, inst, start, points):
        if inst not in (0, 1) or not points:
            return 0, 0, 0
        world = self.hub.world
        tree, rows = camps(world, inst, world.off_events())
        doors = [(x,y,l) for i,x,y,l in self.doors if i == inst]
        hubs = [(x,y) for i,x,y in self.hubs if i == inst]
        penalty = severe = peak = 0
        for n, w, yards in samples(start, points):
            zone = self.hub.zone_pvp.get(str(mapzones.zone_holding(inst, n, w)))
            if zone != "contested" and zone != ("Horde" if self.side == "Alliance" else "Alliance"):
                continue
            def nearby(a, b):
                if tree is None:
                    return 0
                ids = tree.query_ball_point((a, b), NEAR)
                return median(rows[i][2] for i in ids) if len(ids) >= 3 else 0
            expected = max([nearby(n, w)] + [l for x,y,l in doors if math.hypot(n-x, w-y) <= DUNGEON])
            if hubs and expected < self.level + SEVERE:
                x, y = min(hubs, key=lambda p: math.hypot(n-p[0], w-p[1]))
                d = math.hypot(n-x, w-y)
                if 0 < d <= HUB_ROAD and self.road(inst, n, w):
                    expected = max(expected, nearby(n + 2*NEAR*(n-x)/d, w + 2*NEAR*(w-y)/d))
            gap = expected - self.level
            if gap <= NORMAL:
                continue
            peak = max(peak, math.floor(expected))
            penalty += yards * ((min(gap, SEVERE) - NORMAL) / (SEVERE - NORMAL)) ** 2
            if gap >= SEVERE:
                severe += yards
        return penalty, severe, peak

    def weigh(self, plan, walk, result):
        if walk not in self.measured:
            self.measured[walk] = self.assess(walk[0], walk[1], getattr(result, "points", ()))
        penalty, severe, peak = self.measured[walk]
        if severe:
            plan["exposedYards"] = plan.get("exposedYards", 0) + severe
            plan["pvpLevel"] = max(plan.get("pvpLevel", 0), peak)
        return penalty
