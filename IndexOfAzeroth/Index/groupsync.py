# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import json
import threading
import time

import groupplan
import members
from characters import same_char
from groupserver import groupwire as wire
from serverlog import log_error, log_note

ASK_SECONDS = 60.0
STATE_EVERY = 1.0
HELD_SECONDS = 60.0
RESEND_EVERY = 10.0
KINDS = ("quest",)


def whom(m):
    return m.get("guid") or ""


def gone_from(roster, key):
    return roster is not None and isinstance(key, str) and bool(wire.GUID.fullmatch(key)) and key not in roster


class Sync:

    def __init__(self, hub, client, now=time.monotonic, wall=time.time):
        self.hub, self.client, self.now, self.wall = hub, client, now, wall
        self.lock = threading.Lock()
        self.made = {}
        self.asked = {}
        self.joined = {}
        self.held = {}
        self.kept = None
        self.state_n = int(wall() * 1000) % wire.BIG[2]
        self.ready_id, self.shown_ready = groupplan.new_id(), None
        client.listeners.append(self.heard)
        client.ticks += [self.send_state, self.share_ready, self.settle, self.share_offer, self.catch_up]

    def members_now(self):
        with self.client.lock:
            ids = {whom(m): mid for mid, m in self.client.members.items()}
            group = {whom(m) for mid, m in self.client.members.items() if mid in self.client.group} \
                if self.client.state == "connected" else None
        return ids, group

    def who_of(self, mid):
        with self.client.lock:
            m = self.client.members.get(mid)
        return whom(m) if m else None


    def offer(self, key, name, char):
        with self.client.lock:
            group = set(self.client.group)
            asked = {mid: m for mid, m in self.client.members.items()
                     if mid in group and m.get("planFormat") == groupplan.FORMAT}
        if not asked:
            return None
        with self.lock:
            plan, self.ready_id = self.ready_id, groupplan.new_id()
        body = {"id": plan, "kind": "quest", "key": key, "name": name, "planFormat": groupplan.FORMAT}
        if not self.client.send({"t": "offer", "v": wire.V["offer"], "plan": plan, "to": sorted(asked), "body": body}):
            return None
        with self.lock:
            before = list(self.made)
        if before:
            self.end(made=before)
        with self.lock:
            self.made = {plan:{"key": key, "name": name, "char": char, "at": self.now(), "wall": self.wall(),
                                "asked": {whom(m): m.get("name") or "" for m in asked.values()}, "yes": set(),
                                "no": set(), "states": {}, "handed": {}}}
            self.keep()
        self.share_offer()
        timer = threading.Timer(ASK_SECONDS, self.poke)
        timer.daemon = True
        timer.start()
        return plan

    def asking(self, key):
        with self.lock:
            return next((plan for plan, m in self.made.items() if m["key"] == key), None)

    def ready(self):
        with self.client.lock:
            them = sorted(whom(m) for mid, m in self.client.members.items()
                          if mid in self.client.group and m.get("planFormat") == groupplan.FORMAT)
        with self.lock:
            running = bool(self.joined) or any(m["states"] for m in self.made.values())
            return {"id": self.ready_id, "waiting": them} if them and not running else None

    def busy(self):
        self.settle()
        now = self.now()
        with self.lock:
            inside = {p for p, m in self.made.items() if now - m["at"] < ASK_SECONDS}
        open_ask = self.waiting()
        return bool(open_ask and open_ask["id"] in inside)

    def share_ready(self):
        got = self.ready()
        sh = getattr(self.hub, "shared", None)
        if got != self.shown_ready and sh is not None:
            self.shown_ready = got
            sh.set_group_offer(got)

    def waits(self, epic, me, done, log):
        from epicwatch import step_done
        sync = epic.get("group")
        if not sync:
            return {}
        named, known, out = groupplan.names(sync), self.known(), {}
        for k, s in enumerate(epic.get("steps") or ()):
            mb = s.get("mb") or ()
            if me not in mb or not step_done(s, done or set(), log or {}):
                continue
            left = [named.get(m, m) for m in mb if m != me
                    and not (m in known and step_done(s, known[m][0] or set(), known[m][1] or {}))]
            if left:
                out[k] = left
        return out

    def owned(self, epic, c):
        with self.lock:
            for plan, m in self.made.items():
                states = [m["states"][w][:2] for w in sorted(m["states"]) if w in m["yes"]]
                ready = set(m["asked"]) <= set(m["states"]) | m["no"] or self.now() - m["at"] >= ASK_SECONDS
                if m["key"] == epic.get("key") and states and ready and same_char(m["char"], epic.get("char")):
                    me = c.get("me") or {}
                    return {"id": plan, "members": states,
                            "owner": (c.get("member"), me.get("name") or "", (c.get("who") or {}).get("level") or 1)}
        return None

    def making(self):
        sh = getattr(self.hub, "shared", None)
        with self.lock:
            out = [(plan, [m["asked"][mid] for mid in sorted(m["yes"])]) for plan, m in self.made.items() if m["yes"]]
            out += [(plan, [self.asked[plan]["name"]]) for plan in self.joined if plan in self.asked]
        kept = getattr(sh, "joint_bodies", {})
        return [{"plan": plan, "names": names} for plan, names in out if plan not in kept]

    def hand_out(self, body):
        with self.lock:
            m = self.made.get(body["id"])
            yes = sorted(m["yes"]) if m else []
        ids, _ = self.members_now()
        self.carry_plan(body, {w: ids[w] for w in yes if w in ids})

    def carry_plan(self, body, to):
        if not to:
            return
        if not self.client.carry("plan", body["id"], sorted(to.values()), body):
            log_error("a joint plan too big for the group server")
            return
        with self.lock:
            m = self.made.get(body["id"])
            if m is not None:
                m["handed"].update({w: (body["version"], self.now()) for w in to})

    def catch_up(self):
        sh = getattr(self.hub, "shared", None)
        with self.lock:
            plans = {plan: (sorted(m["yes"]), dict(m["handed"])) for plan, m in self.made.items() if m["yes"]}
        if not plans or sh is None:
            return
        ids, _ = self.members_now()
        with self.client.lock:
            said = {mid: (p.get("plan"), p.get("version") or 0) for mid, p in self.client.progress.items()}
        now = self.now()
        for plan, (yes, handed) in plans.items():
            body = sh.joint_body(plan)
            if body is None:
                continue
            latest = body["version"]

            def due(w):
                has = said.get(ids[w], (None, 0))
                sent, at = handed.get(w, (0, None))
                return (has[1] if has[0] == plan else 0) < latest and (sent < latest or now - at >= RESEND_EVERY)
            to = {w: ids[w] for w in yes if w in ids and due(w)}
            if to:
                self.carry_plan(body, to)

    def waiting(self):
        _, group = self.members_now()
        with self.lock:
            for plan, m in self.made.items():
                left = [w for w in sorted(m["asked"])
                        if w not in m["yes"] | m["no"] and (group is None or w in group)]
                if left:
                    return {"key": m["key"], "char": m["char"], "id": plan, "kind": "quest", "name": m["name"],
                            "waiting": left}
        return None

    def share_offer(self):
        sh = getattr(self.hub, "shared", None)
        if sh is not None:
            try:
                sh.set_offer(self.waiting())
            except Exception:
                log_error("writing the open ask for the add-on")


    def answer(self, plan, yes):
        with self.lock:
            a = self.asked.get(plan)
            if a is None:
                self.held[plan] = (bool(yes), self.now())
                return False
            if a["answer"] is not None:
                return False
        to = self.members_now()[0].get(a["owner"])
        if to is None:
            return False
        with self.lock:
            a["answer"] = bool(yes)
            if yes:
                self.joined[plan] = {"owner": a["owner"], "char": a["char"], "began": False, "sent": None,
                                     "at": self.now() - STATE_EVERY}
            self.keep()
        self.client.send({"t": "answer", "v": wire.V["answer"], "plan": plan, "to": to, "yes": bool(yes)})
        if yes:
            self.send_state()
        self.publish()
        return True

    def game_answer(self, got):
        return self.answer(got["plan"], got["yes"])

    def send_state(self):
        from planning import Playing
        now = self.now()
        with self.lock:
            due = [(p, j) for p, j in self.joined.items() if now - j["at"] >= STATE_EVERY]
        if not due:
            return
        ids, body = self.members_now()[0], None
        for plan, j in due:
            to = ids.get(j["owner"])
            if to is None:
                continue
            body = members.state(Playing(self.hub)) if body is None else body
            sent = j["sent"] or {}
            unheard = sent.get("n") != j.get("heard") and now - j["at"] >= RESEND_EVERY
            if (body, to) == (sent.get("body"), sent.get("to")) and not unheard:
                continue
            with self.lock:
                self.state_n = self.state_n % wire.BIG[2] + 1
                n = self.state_n
            if self.client.carry("planstate", plan, [to], body, n=n):
                with self.lock:
                    j["sent"], j["at"] = {"body": body, "to": to, "n": n}, now

    def asks(self):
        with self.lock:
            return [{"plan": p, "owner": a["name"], "name": a["body"].get("name"), "kind": a["body"].get("kind")}
                    for p, a in self.asked.items() if a["answer"] is None]

    def known(self):
        with self.lock:
            out = {s[0].name: (s[0].done, s[0].log or {}) for made in self.made.values() for s in made["states"].values()}
            plans = list(self.joined)
        sh = getattr(self.hub, "shared", None)
        with self.client.lock:
            group = {whom(m): mid for mid, m in self.client.members.items() if mid in self.client.group}
            logs = {mid: {e["id"]: bool(e.get("done")) for e in q.get("entries") or ()}
                    for mid, q in self.client.quests.items()}
            done = {mid: set(p["done"]) for mid, p in self.client.progress.items() if "done" in p}
        for plan in plans:
            body = sh.joint_body(plan) if sh is not None else None
            for m in (body or {}).get("members") or ():
                mid = group.get(m["key"])
                if mid in logs and m["key"] not in out:
                    out[m["key"]] = (done.get(mid), logs[mid])
        return out


    def heard(self, msg):
        kind = msg["t"]
        try:
            if kind == "offered":
                self.offered(msg)
            elif kind == "answered":
                self.answered(msg)
            elif kind == "planstate":
                self.state_came(msg)
            elif kind == "planheard":
                self.heard_came(msg)
            elif kind == "plan":
                self.plan_came(msg)
        except ValueError:
            log_error(f"a group server {kind} message dropped")

    def offered(self, msg):
        body = msg["body"]
        if body.get("planFormat") != groupplan.FORMAT or body.get("kind") not in KINDS:
            return
        with self.client.lock:
            m = self.client.members.get(msg["from"])
        if m is None:
            return
        owner, char = whom(m), self.playing()
        with self.lock:
            if msg["plan"] in self.asked:
                return
            ended = ([p for p, j in self.joined.items() if j["owner"] == owner],
                     [p for p, a in self.asked.items() if a["owner"] == owner])
        if any(ended):
            self.end(joined=ended[0], asked=ended[1])
        with self.lock:
            self.asked[msg["plan"]] = {"owner": owner, "name": m.get("name") or "", "body": body, "at": self.now(),
                                       "answer": None, "char": char}
            held = self.held.pop(msg["plan"], None)
            self.keep()
        if held and self.now() - held[1] <= HELD_SECONDS:
            self.answer(msg["plan"], held[0])
        self.publish()

    def answered(self, msg):
        who = self.who_of(msg["from"])
        with self.lock:
            m = self.made.get(msg["plan"])
            if m is None or who not in m["asked"]:
                return
            (m["yes"] if msg["yes"] else m["no"]).add(who)
            (m["no"] if msg["yes"] else m["yes"]).discard(who)
            if not msg["yes"]:
                m["states"].pop(who, None)
            self.keep()
        self.share_offer()
        self.poke()

    def state_came(self, msg):
        state, who = members.of_state(msg["body"]), self.who_of(msg["from"])
        planned = members.planned(msg["body"])
        with self.lock:
            m = self.made.get(msg["plan"])
            if m is None or who not in m["yes"]:
                return
            before = m["states"].get(who)
            m["states"][who] = (state, m["asked"][who], planned)
            changed = before is None or before[2] != planned
            if changed:
                self.keep()
        self.client.send({"t": "planheard", "v": wire.V["planheard"], "plan": msg["plan"], "to": msg["from"],
                          "n": msg["n"]})
        if changed:
            self.poke()

    def heard_came(self, msg):
        with self.lock:
            j = self.joined.get(msg["plan"])
            if j is not None and j["owner"] == self.who_of(msg["from"]):
                j["heard"] = msg["n"]

    def plan_came(self, msg):
        from planning import take_joint
        with self.lock:
            j = self.joined.get(msg["plan"])
        version = msg["body"].get("version")
        if j is None or j["owner"] != self.who_of(msg["from"]) or not isinstance(version, int):
            return
        with self.lock:
            if version <= j.get("took", 0):
                return
            j["took"] = version
        take_joint(self.hub, msg["body"])


    def record(self):
        return {"made": {plan: {"key": m["key"], "name": m["name"], "char": m["char"], "wall": m["wall"],
                                "asked": m["asked"], "yes": sorted(m["yes"]), "no": sorted(m["no"]),
                                "states": {w: [s[2], s[1]] for w, s in m["states"].items()}}
                         for plan, m in self.made.items()},
                "joined": {plan: {"owner": j["owner"], "char": j["char"], "began": j["began"]}
                           for plan, j in self.joined.items()},
                "asked": {plan: {"owner": a["owner"], "name": a["name"], "body": a["body"], "char": a["char"]}
                          for plan, a in self.asked.items() if a["answer"] is None}}

    def keep(self):
        keep = getattr(getattr(self.hub, "shared", None), "keep_sync", None)
        if keep is None:
            return
        record = self.record()
        text = json.dumps(record, sort_keys=True, default=repr)
        if text == self.kept:
            return
        try:
            keep(record)
            self.kept = text
        except OSError:
            log_error("keeping the joint plans' sync")

    def take_up(self):
        sh = getattr(self.hub, "shared", None)
        try:
            got = sh.kept_sync() if sh is not None else None
            made, joined, asked = self.read_record(got) if got else ({}, {}, {})
        except (AttributeError, KeyError, TypeError, ValueError):
            log_error("the joint plans' kept sync dropped")
            made, joined, asked = {}, {}, {}
        with self.lock:
            self.made, self.joined, self.asked = made, joined, asked
        for m in made.values():
            left = ASK_SECONDS - (self.now() - m["at"])
            if left > 0:
                timer = threading.Timer(left, self.poke)
                timer.daemon = True
                timer.start()
        ended = self.settle()
        if ended:
            log_note(f"the joint plans' sync: {ended} kept across the restart ended with their plans")
        self.share_offer()
        self.publish()
        self.poke()

    def read_record(self, got):
        def plan_id(p):
            if not groupplan.PLAN_ID.fullmatch(p):
                raise ValueError(f"a plan id {p!r}")
            return p
        now, wall = self.now(), self.wall()
        made = {}
        for plan, m in got["made"].items():
            asked = {str(w): str(name) for w, name in m["asked"].items()}
            yes, no = set(m["yes"]) & set(asked), set(m["no"]) & set(asked)
            made[plan_id(plan)] = {
                "key": str(m["key"]), "name": str(m["name"]), "char": dict(m["char"]), "wall": float(m["wall"]),
                "at": now - max(0.0, wall - float(m["wall"])), "asked": asked, "yes": yes, "no": no,
                "states": {w: (members.of_state(body), asked[w], body) for w, (body, _) in m["states"].items() if w in yes},
                "handed": {}}
        joined = {plan_id(plan): {"owner": str(j["owner"]), "char": j["char"], "began": bool(j["began"]), "sent": None,
                                  "at": now - STATE_EVERY} for plan, j in got["joined"].items()}
        asked = {plan_id(plan): {"owner": str(a["owner"]), "name": str(a["name"]), "body": dict(a["body"]), "at": now,
                                 "answer": None, "char": a["char"]} for plan, a in got["asked"].items()}
        return made, joined, asked

    def playing(self):
        from planning import playing_char
        return playing_char(self.hub)

    def roster(self):
        got = (getattr(self.hub, "extra", None) or {}).get("roster")
        guids = got.get("guids") if isinstance(got, dict) else None
        return set(guids) if isinstance(guids, list) else None

    def settle(self):
        sh = getattr(self.hub, "shared", None)
        epic = sh.main_epic() if sh is not None else {}
        working = getattr(sh, "working", None)
        me, roster = self.playing(), self.roster()
        _, group = self.members_now()
        on = not epic.get("closed")

        def other(char):
            return me is not None and char is not None and not same_char(me, char)

        def copy_of(p, char):
            return on and (epic.get("group") or {}).get("id") == p and same_char(epic.get("char"), char)

        def owner_key(p):
            return ((sh.joint_body(p) if sh is not None else None) or {}).get("owner")
        with self.lock:
            made = [p for p, m in self.made.items() if other(m["char"])
                    or not (on and epic.get("key") == m["key"] and same_char(epic.get("char"), m["char"])
                            or working == m["key"])
                    or not m["yes"] and all(w in m["no"] or (group is not None and w not in group) for w in m["asked"])]
            left = {p: [w for w, s in m["states"].items() if gone_from(roster, s[0].name)]
                    for p, m in self.made.items() if p not in made}
            left = {p: ws for p, ws in left.items() if ws}
            began = [p for p, j in self.joined.items() if not j["began"] and copy_of(p, j["char"])]
            for p in began:
                self.joined[p]["began"] = True
            joined = [p for p, j in self.joined.items() if other(j["char"])
                      or j["began"] and not copy_of(p, j["char"]) or gone_from(roster, owner_key(p))]
            asked = [p for p, a in self.asked.items() if a["answer"] is None and other(a["char"])]
            if began and not (made or joined or asked or left):
                self.keep()
        if made or joined or asked or left:
            self.end(made, joined, asked, left)
        return len(made) + len(joined) + len(asked)

    def end(self, made=(), joined=(), asked=(), left=None):
        sh = getattr(self.hub, "shared", None)
        for p in [*made, *joined]:
            if sh is not None and hasattr(sh, "end_joint"):
                try:
                    sh.end_joint(p)
                except OSError:
                    log_error("ending a joint plan's record")
        with self.lock:
            for p in made:
                self.made.pop(p, None)
            for p in joined:
                self.joined.pop(p, None)
            for p in asked:
                self.asked.pop(p, None)
            for p, ws in (left or {}).items():
                m = self.made.get(p)
                for w in ws if m else ():
                    m["yes"].discard(w)
                    m["no"].add(w)
                    m["states"].pop(w, None)
            self.keep()
        self.share_offer()
        self.publish()
        self.poke()

    def poke(self):
        watch = getattr(self.hub, "watch", None)
        if watch is not None:
            watch.poke()

    def publish(self):
        if hasattr(self.hub, "publish"):
            self.hub.publish(groupAsks=self.asks())
