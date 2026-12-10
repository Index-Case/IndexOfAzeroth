# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import threading
import time

import groupplan
import members
from characters import same_char
from groupserver import groupwire as wire
from serverlog import log_error

ASK_SECONDS = 60.0
STATE_EVERY = 1.0
HELD_SECONDS = 60.0
KINDS = ("quest",)


class Sync:

    def __init__(self, hub, client, now=time.monotonic):
        self.hub, self.client, self.now = hub, client, now
        self.lock = threading.Lock()
        self.made = {}
        self.asked = {}
        self.joined = {}
        self.held = {}
        self.answers_seen = None
        self.ready_id, self.shown_ready = groupplan.new_id(), None
        client.listeners.append(self.heard)
        client.ticks += [self.send_state, self.share_ready]


    def offer(self, key, name, char):
        with self.client.lock:
            group = set(self.client.group)
            asked = {mid: m.get("name") or "" for mid, m in self.client.members.items()
                     if mid in group and m.get("planFormat") == groupplan.FORMAT}
        if not asked:
            return None
        with self.lock:
            plan, self.ready_id = self.ready_id, groupplan.new_id()
        body = {"id": plan, "kind": "quest", "key": key, "name": name, "planFormat": groupplan.FORMAT}
        if not self.client.send({"t": "offer", "v": wire.V["offer"], "plan": plan, "to": sorted(asked), "body": body}):
            return None
        with self.lock:
            self.made = {plan: {"key": key, "name": name, "char": char, "at": self.now(), "asked": asked, "yes": set(),
                                "no": set(), "states": {}}}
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
            names = sorted(m.get("name") or "" for mid, m in self.client.members.items()
                           if mid in self.client.group and m.get("planFormat") == groupplan.FORMAT)
        with self.lock:
            running = bool(self.joined) or any(m["states"] for m in self.made.values())
            return {"id": self.ready_id, "waiting": names} if names and not running else None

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
                states = [m["states"][mid] for mid in sorted(m["states"]) if mid in m["yes"]]
                ready = set(m["asked"]) <= set(m["states"]) | m["no"] or self.now() - m["at"] >= ASK_SECONDS
                if m["key"] == epic.get("key") and states and ready and same_char(m["char"], epic.get("char")):
                    me = c.get("me") or {}
                    return {"id": plan, "members": states,
                            "owner": (c.get("member"), me.get("name") or "", (c.get("who") or {}).get("level") or 1)}
        return None

    def hand_out(self, body):
        with self.lock:
            m = self.made.get(body["id"])
            to = sorted(m["yes"]) if m else []
        if to and not self.client.carry("plan", body["id"], to, body):
            log_error("a joint plan too big for the group server")

    def waiting(self):
        with self.client.lock:
            group = set(self.client.group)
        with self.lock:
            for plan, m in self.made.items():
                left = [name for mid, name in sorted(m["asked"].items()) if mid not in m["yes"] | m["no"] and mid in group]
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
            a["answer"] = bool(yes)
            owner = a["owner"]
        self.client.send({"t": "answer", "v": wire.V["answer"], "plan": plan, "to": owner, "yes": bool(yes)})
        if yes:
            with self.lock:
                self.joined[plan] = {"owner": owner, "sent": None, "at": self.now() - STATE_EVERY}
            self.send_state()
        self.publish()
        return True

    def game_answer(self, got):
        if got["n"] == self.answers_seen:
            return False
        self.answers_seen = got["n"]
        return self.answer(got["plan"], got["yes"])

    def send_state(self):
        from planning import Playing
        with self.lock:
            due = [(p, j) for p, j in self.joined.items() if self.now() - j["at"] >= STATE_EVERY]
        if not due:
            return
        body = members.state(Playing(self.hub))
        for plan, j in due:
            if body != j["sent"] and self.client.carry("planstate", plan, [j["owner"]], body):
                with self.lock:
                    j["sent"], j["at"] = body, self.now()

    def asks(self):
        with self.lock:
            return [{"plan": p, "owner": a["name"], "name": a["body"].get("name"), "kind": a["body"].get("kind")}
                    for p, a in self.asked.items() if a["answer"] is None]

    def known(self):
        with self.lock:
            out = {m.name: (m.done, m.log or {}) for made in self.made.values() for m, _ in made["states"].values()}
            plans = list(self.joined)
        sh = getattr(self.hub, "shared", None)
        with self.client.lock:
            group = {(m.get("name") or ""): mid for mid, m in self.client.members.items() if mid in self.client.group}
            logs = {mid: {e["id"]: bool(e.get("done")) for e in q.get("entries") or ()}
                    for mid, q in self.client.quests.items()}
        for plan in plans:
            body = sh.joint_body(plan) if sh is not None else None
            for m in (body or {}).get("members") or ():
                mid = group.get(m["name"])
                if mid in logs and m["key"] not in out:
                    out[m["key"]] = (None, logs[mid])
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
            elif kind == "plan":
                self.plan_came(msg)
        except ValueError:
            log_error(f"a group server {kind} message dropped")

    def offered(self, msg):
        body = msg["body"]
        if body.get("planFormat") != groupplan.FORMAT or body.get("kind") not in KINDS:
            return
        with self.client.lock:
            name = (self.client.members.get(msg["from"]) or {}).get("name") or ""
        with self.lock:
            if msg["plan"] in self.asked:
                return
            self.asked[msg["plan"]] = {"owner": msg["from"], "name": name, "body": body, "at": self.now(), "answer": None}
            held = self.held.pop(msg["plan"], None)
        if held and self.now() - held[1] <= HELD_SECONDS:
            self.answer(msg["plan"], held[0])
        self.publish()

    def answered(self, msg):
        with self.lock:
            m = self.made.get(msg["plan"])
            if m is None or msg["from"] not in m["asked"]:
                return
            (m["yes"] if msg["yes"] else m["no"]).add(msg["from"])
            (m["no"] if msg["yes"] else m["yes"]).discard(msg["from"])
        self.share_offer()
        self.poke()

    def state_came(self, msg):
        state = members.of_state(msg["body"])
        with self.lock:
            m = self.made.get(msg["plan"])
            if m is None or msg["from"] not in m["yes"]:
                return
            m["states"][msg["from"]] = (state, m["asked"][msg["from"]])
        self.poke()

    def plan_came(self, msg):
        from planning import take_joint
        with self.lock:
            j = self.joined.get(msg["plan"])
        if j is None or j["owner"] != msg["from"]:
            return
        take_joint(self.hub, msg["body"])

    def poke(self):
        watch = getattr(self.hub, "watch", None)
        if watch is not None:
            watch.poke()

    def publish(self):
        if hasattr(self.hub, "publish"):
            self.hub.publish(groupAsks=self.asks())
