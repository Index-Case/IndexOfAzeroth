# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import json
import os

import ahead
import facts
import store
import storewriter

ROOT = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(ROOT, "data", "grindbar.json")


def xp_of(scores):
    return {int(z["map"]): z["xp"] for z in scores}


def zone_xp(hub, inst, level, side):
    bar = getattr(hub, "grindbar", None)
    if bar is not None:
        return bar.zones(hub.world, inst, level, side)
    return xp_of(hub.world.zone_scores(inst, level, side))


def name_of(key):
    return "|".join(str(k) for k in key)


def key_of(name):
    parts = name.split("|")
    if len(parts) != 3 or not parts[0].lstrip("-").isdigit() or not parts[1].isdigit():
        return None
    return int(parts[0]), int(parts[1]), parts[2]


class Bar(ahead.Watch):
    what = "the grinding bar"
    shown = False

    def __init__(self, hub, path=PATH, log=None):
        super().__init__(hub, log)
        self.path = path
        self.read_kept()

    def read_kept(self):
        got = store.load_json(self.path, {})
        for name, v in ((got or {}).get("kept") or {}).items():
            key = key_of(name)
            if key is None or not isinstance(v, dict) or not isinstance(v.get("by"), str):
                continue
            try:
                answer = {int(m): x for m, x in v.get("xp") or ()}
            except (TypeError, ValueError):
                continue
            with self.lock:
                self.answers[key], self.sigs[key] = answer, v["by"]

    def keys(self):
        import planning
        import speedplan
        me = planning.Playing(self.hub)
        level, side = me.level, me.side
        to = speedplan.parse(planning.speed_key(self.hub, self.hub.characters.talent_build()) or "")[0]
        if not level or not side or not to:
            return []
        return [(inst, lv, side) for lv in range(level, to + 1) for inst in facts.open_world()]

    def signature(self, inst, level, side):
        return self.signature_of(self.hub.world, inst, level, side)

    @staticmethod
    def signature_of(world, inst, level, side):
        mark = world.data_mark()
        if mark is None:
            return None
        return json.dumps([mark, world.measures(), inst, level, side], separators=(",", ":"))

    def work(self, inst, level, side):
        answer, by = self.made(self.hub.world, (inst, level, side))
        return answer, by is not None and by == self.looked.get((inst, level, side))

    def zones(self, world, inst, level, side):
        key = (inst, level, side)
        by = self.signature_of(world, *key)
        with self.lock:
            answer, was = self.answers.get(key), self.sigs.get(key)
        if answer is not None and by is not None and by == was:
            return answer
        return self.made(world, key, by)[0]

    def made(self, world, key, by=None):
        by = self.signature_of(world, *key) if by is None else by
        answer = xp_of(world.zone_scores(*key))
        if by is None or self.signature_of(world, *key) != by:
            return answer, None
        with self.lock:
            self.answers[key], self.sigs[key] = answer, by
        self.save()
        return answer, by

    def save(self):
        def snapshot():
            with self.lock:
                return {"kept": {name_of(k): {"by": self.sigs[k], "xp": sorted([m, x] for m, x in a.items())}
                                 for k, a in sorted(self.answers.items(), key=lambda kv: name_of(kv[0]))
                                 if k in self.sigs}}
        storewriter.save_json_later(self.path, snapshot, indent=None)
