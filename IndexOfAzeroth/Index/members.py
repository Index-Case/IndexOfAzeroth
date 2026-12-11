# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import numbers

import races

FIELDS = ("name", "realm", "level", "xp", "rested", "cap", "side", "class_id", "race_name", "skills", "spells", "known",
          "bags", "bags_now", "done", "completed", "log", "objectives", "quest_levels", "log_most", "trivial", "auras",
          "taxi", "speed", "bind", "hearth", "skipped")
MOVING = ("xp", "rested", "hearth", "auras")
TEXT_MOST = 400
SHAPES = {"name": "text", "realm": "text", "side": "text", "race_name": "text", "bind": "text",
          "level": "whole", "xp": "whole", "rested": "whole", "cap": "whole", "class_id": "whole", "log_most": "whole",
          "hearth": "number", "trivial": "number", "speed": "number",
          "spells": "ids", "known": "ids", "bags": "ids", "done": "ids", "completed": "ids",
          "skills": "counts", "bags_now": "counts", "quest_levels": "counts", "log": "flags", "objectives": "objectives",
          "skipped": "levels", "taxi": "taxi", "auras": "auras"}


def state(member):
    def plain(v):
        if isinstance(v, (set, frozenset)):
            return sorted(plain(x) for x in v)
        if isinstance(v, dict):
            return {str(k): plain(x) for k, x in v.items()}
        if isinstance(v, (list, tuple)):
            return [plain(x) for x in v]
        return v
    return {f: plain(getattr(member, f, None)) for f in FIELDS}


def planned(body):
    out = {f: v for f, v in body.items() if f not in MOVING}
    if isinstance(out.get("bags_now"), dict):
        out["bags_now"] = {k: 1 for k, n in out["bags_now"].items() if n}
    return out


def of_state(body):
    def whole(v):
        return isinstance(v, int) and not isinstance(v, bool)

    def number(v):
        return isinstance(v, numbers.Real) and not isinstance(v, bool)

    def text(v):
        return isinstance(v, str) and len(v) <= TEXT_MOST

    def ids(v):
        return isinstance(v, list) and all(whole(x) for x in v)

    def keyed(v, ok):
        return isinstance(v, dict) and all(str(k).isdigit() and ok(x) for k, x in v.items())
    shapes = {"text": text, "whole": whole, "number": number, "ids": ids,
              "counts": lambda v: keyed(v, whole), "flags": lambda v: keyed(v, lambda x: isinstance(x, bool)),
              "objectives": lambda v: keyed(v, lambda os: isinstance(os, list) and all(
                  isinstance(o, list) and len(o) == 3 and text(o[0]) and o[1] in (True, False, None)
                  and (o[2] is None or text(o[2])) for o in os)),
              "levels": lambda v: isinstance(v, dict) and all(text(k) and whole(x) for k, x in v.items()),
              "taxi": lambda v: isinstance(v, dict) and all(k in ("ids", "hashes", "seen") and ids(x) for k, x in v.items()),
              "auras": lambda v: isinstance(v, list) and all(
                  isinstance(a, dict) and whole(a.get("id")) and all(
                      x is None or number(x) or (isinstance(x, list) and all(number(y) for y in x)) for x in a.values())
                  for a in v)}
    if not isinstance(body, dict) or not text(body.get("name")) or not body["name"]:
        raise ValueError("a member's state without the member's name")
    values = {}
    for f in FIELDS:
        v = body.get(f)
        if v is not None and not shapes[SHAPES.get(f, "text")](v):
            raise ValueError(f"a member's state with {f} of another shape")
        if SHAPES.get(f) in ("counts", "flags", "objectives") and v is not None:
            v = {int(k): ([tuple(o) for o in x] if SHAPES[f] == "objectives" else x) for k, x in v.items()}
        elif SHAPES.get(f) == "ids" and v is not None:
            v = list(v) if f == "completed" else set(v)
        values[f] = v
    return Member(**values)


class Member:

    def __init__(self, **values):
        unknown = set(values) - set(FIELDS)
        if unknown:
            raise TypeError(f"no such member value: {', '.join(sorted(unknown))}")
        for name in FIELDS:
            setattr(self, name, values.get(name))

    @property
    def race(self):
        return races.bit_of(self.race_name, self.side) if self.race_name else 0

    def means(self):
        return self.race, {"spells": self.known, "bags": self.bags_now, "done": self.completed, "skills": self.skills,
                           "level": self.level}

    def covers(self, other):
        def has(m, key):
            return set((m.taxi or {}).get(key) or ())
        _, mine = self.means()
        _, theirs = other.means()
        return (self.side == other.side and self.race == other.race and has(self, "ids") >= has(other, "ids")
                and has(self, "hashes") >= has(other, "hashes") and (self.speed or 0) >= (other.speed or 0)
                and (self.level or 0) >= (other.level or 0)
                and set(mine["spells"] or ()) >= set(theirs["spells"] or ())
                and set(mine["bags"] or ()) >= set(theirs["bags"] or ())
                and set(mine["done"] or ()) >= set(theirs["done"] or ())
                and all((mine["skills"] or {}).get(k, 0) >= v for k, v in (theirs["skills"] or {}).items()))
