# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import copy
import re
import secrets

from plansteps import EPIC_CODE, step_ids

FORMAT = 1
ID_MOST = 24
SID_MOST = 9999
KINDS = ("pickup", "objective", "turnin", "dungeon")
MEMBER_FIELDS = ("lv", "xp", "sec", "gain", "kh", "kn", "hearth", "rw")
EPIC_FIELDS = ("name", "later", "maybe", "next", "questLevels", "questColours", "dungeonsOut")
PLAN_ID = re.compile(rf"[A-Za-z0-9-]{{1,{ID_MOST}}}")
NAME_MOST = 64


ASKED = ("zone", "log")


def asks(key):
    kind, sep, _ = str(key).partition(":")
    return not sep or kind in ASKED


def new_id():
    return secrets.token_hex(8)


def step_key(step):
    if step.get("kind") == "dungeon":
        return f"D:{step.get('dungeon') or ','.join(str(i) for i in step_ids(step))}"
    part = f"#{step['part']}" if step.get("kind") == "objective" and step.get("part") is not None else ""
    return f"{EPIC_CODE[step['kind']]}:{','.join(str(i) for i in step_ids(step))}{part}"


def keyed(steps):
    seen, out = {}, []
    for s in steps:
        if s.get("kind") in KINDS:
            gk = step_key(s)
            seen[gk] = seen.get(gk, 0) + 1
            s["gk"] = gk if seen[gk] == 1 else f"{gk}~{seen[gk]}"
            out.append(s)
    return out


def marked(steps, got):
    sids = {s["gk"]: s["sid"] for s in got["steps"]}
    for s in keyed(steps):
        if s["gk"] in sids:
            s["sid"] = sids[s["gk"]]
    return steps


def numbered(steps, before=None):
    had = {s["gk"]: s["sid"] for s in (before or {}).get("steps") or ()}
    keyed(steps)
    top = max([int((before or {}).get("top") or 0), *had.values()])
    if top + sum(1 for s in steps if s["gk"] not in had) > SID_MOST:
        had, top = {}, 0
    for s in steps:
        if s["gk"] in had:
            s["sid"] = had[s["gk"]]
        else:
            top += 1
            s["sid"] = top
    return top


def body(epic, plan_id, version, owner, members, before=None):
    steps = copy.deepcopy([{k: v for k, v in s.items() if k not in MEMBER_FIELDS}
                           for s in epic["steps"] if s.get("kind") in KINDS])
    top = numbered(steps, before)
    return {"format": FORMAT, "id": plan_id, "version": int(version), "owner": owner,
            "members": [{"key": key, "name": name, "level": int(level or 1)} for key, name, level in members],
            "key": epic["key"], **{k: epic[k] for k in EPIC_FIELDS if epic.get(k) is not None},
            "top": top, "steps": steps}


def number(v, lo=None, hi=None):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and (lo is None or v >= lo) and (hi is None or v <= hi)


def whole(v, lo=None, hi=None):
    return isinstance(v, int) and number(v, lo, hi)


def same_order(a, b):
    def order(got):
        return [m["key"] for m in got["members"]], [(s["gk"], s["members"]) for s in got["steps"]]
    return order(a) == order(b)


def read(got):
    def need(ok, what):
        if not ok:
            raise ValueError(f"a joint plan's body with {what}")

    def text(v):
        return isinstance(v, str) and 0 < len(v) <= NAME_MOST
    need(isinstance(got, dict), "no fields")
    need(got.get("format") == FORMAT, f"format {got.get('format')!r}, not {FORMAT}")
    need(isinstance(got.get("id"), str) and PLAN_ID.fullmatch(got["id"]), "no plan id")
    need(whole(got.get("version"), 1), "no version")
    need(isinstance(got.get("members"), list) and got["members"]
         and all(isinstance(m, dict) and text(m.get("key")) and text(m.get("name")) and whole(m.get("level"), 1, 1000)
                 for m in got["members"]), "no members")
    names = [m["key"] for m in got["members"]]
    need(len(set(names)) == len(names), "a member twice")
    need(got.get("owner") in names, "an owner who isn't a member")
    need(isinstance(got.get("key"), str) and got["key"], "no epic")
    need(whole(got.get("top"), 0, SID_MOST), "no highest step number")
    need(isinstance(got.get("steps"), list), "no steps")
    sids = set()
    for s in got["steps"]:
        need(isinstance(s, dict) and s.get("kind") in KINDS, "a step of no shared kind")
        need(isinstance(s.get("gk"), str) and s["gk"], "a step without its key")
        need(whole(s.get("sid"), 1, got["top"]) and s["sid"] not in sids, "two steps of one number")
        sids.add(s["sid"])
        need(isinstance(s.get("members"), list) and s["members"] and set(s["members"]) <= set(names),
             "a step for someone outside the plan")
        need(s.get("party") is None or (isinstance(s["party"], dict) and set(s["party"]) <= set(names)
                                        and all(whole(v, 1, 1000) for v in s["party"].values())), "a party outside the plan")
        need(all(whole(i, 1) for i in (s.get("quests") if s["kind"] == "dungeon" else [s.get("quest")]) or ()),
             "a step of no quest")
        at = s.get("at")
        need(at is None or (whole(s.get("inst"), 0) and isinstance(at, list) and 2 <= len(at) <= 3
                            and all(number(v) for v in at)), "a step at no spot")
    return copy.deepcopy(got)


def record(got):
    return {"id": got["id"], "version": got["version"], "owner": got["owner"],
            "members": [{"key": m["key"], "name": m["name"]} for m in got["members"]]}


def names(sync):
    return {m["key"]: m["name"] for m in sync["members"]}


def lua_record(sync):
    named = names(sync)
    return {"id": sync["id"], "version": sync["version"], "owner": named.get(sync["owner"], sync["owner"]),
            "members": [m["name"] for m in sync["members"]], "steps": list(sync.get("steps") or ())}


def epic_of(got):
    return copy.deepcopy({"key": got["key"], **{k: got[k] for k in EPIC_FIELDS if k in got}, "steps": got["steps"]})
