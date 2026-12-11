# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import json
import threading
import time

import groupplan
import members
from characters import char_key, same_char
from groupserver import groupwire as wire
from serverlog import log_error, log_note

ASK_SECONDS = 60.0
STATE_EVERY = 1.0
HELD_SECONDS = 60.0
RESEND_EVERY = 10.0
HANDOVER_SECONDS = 60.0
KINDS = ("quest",)
READY_WHY = ("break", "food", "repair", "soon")


def whom(m):
    return m.get("guid") or ""


def wins(version, who, had, holder):
    return version > had or version == had and who < holder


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
        self.gone = {}
        self.marks = {}
        self.kept = None
        self.state_n = int(wall() * 1000) % wire.BIG[2]
        self.ready_id, self.shown_ready = groupplan.new_id(), None
        client.listeners.append(self.heard)
        self.shown_join = None
        self.shown_plan = None
        self.too_big = set()
        client.ticks += [self.send_state, self.share_ready, self.settle, self.share_offer, self.catch_up, self.hand_over,
                         self.share_join, self.unready_gone, self.share_plan]
        client.saying.append(self.said)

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
                    fresh = m.pop("fresh", False)
                    return {"id": plan, "members": states, "fresh": fresh,
                            "owner": (c.get("member"), me.get("name") or "", (c.get("who") or {}).get("level") or 1)}
        return None

    def replan(self, key, char):
        sh = getattr(self.hub, "shared", None)
        with self.lock:
            m = next((m for m in self.made.values() if m["key"] == key and same_char(m["char"], char) and m["yes"]),
                     None)
            if m is not None:
                m["fresh"] = True
            followed = [(p, j["owner"]) for p, j in self.joined.items() if same_char(j["char"], char)]
        if m is not None:
            self.poke()
            return True
        ids = self.members_now()[0]
        for plan, owner in followed:
            if ((sh.joint_body(plan) if sh is not None else None) or {}).get("key") == key and owner in ids:
                self.client.send({"t": "planmember", "v": wire.V["planmember"], "plan": plan, "to": [ids[owner]],
                                  "state": "replan"})
                return True
        return False

    def replan_asked(self, msg):
        who = self.who_of(msg["from"])
        with self.lock:
            m = self.made.get(msg["plan"])
            if m is None or who not in m["yes"] or msg["state"] != "replan":
                return
            m["fresh"] = True
        self.poke()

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
        with self.lock:
            m = self.made.get(body["id"])
            if m is not None and m.get("unsent") == body["version"]:
                return
        if not self.client.carry("plan", body["id"], sorted(to.values()), body):
            with self.lock:
                if m is not None:
                    m["unsent"] = body["version"]
            log_note(f"a joint plan's version {body['version']} too big for the group server: the next version is "
                     "tried")
            return
        with self.lock:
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
        if yes and any(j["plan"] == plan for j in self.joinable()):
            return self.join(plan)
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
        if got.get("again"):
            return self.ask_again(got["again"])
        if "ready" in got:
            return self.set_ready(got["ready"], got.get("why") if got.get("why") in READY_WHY else None, got["plan"])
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
            else:
                self.cant_join(plan, to)

    def cant_join(self, plan, to):
        log_note("your planning state is too big for the group server: out of the joint plan")
        self.client.send({"t": "answer", "v": wire.V["answer"], "plan": plan, "to": to, "yes": False})
        with self.lock:
            self.too_big.add(plan)
            if plan in self.asked:
                self.asked[plan]["answer"] = False
        self.end(joined=[plan])
        self.share_join()

    def asks(self):
        with self.lock:
            return [{"plan": p, "owner": a["name"], "name": a["body"].get("name"), "kind": a["body"].get("kind"),
                     "again": a["body"].get("again") is True}
                    for p, a in self.asked.items() if a["answer"] is None]

    def joinable(self):
        with self.client.lock:
            running = {}
            for mid, p in self.client.progress.items():
                m = self.client.members.get(mid)
                if mid in self.client.group and m and isinstance(p.get("plan"), str):
                    running.setdefault(p["plan"], []).append(m.get("name") or "")
        with self.lock:
            return [{"plan": p, "names": sorted(names), "name": ((self.asked.get(p) or {}).get("body") or {}).get("name")
                     or ""} for p, names in sorted(running.items())
                    if p not in self.joined and p not in self.made
                    and (self.asked.get(p) or {"answer": False})["answer"] is not None]

    def join(self, plan):
        with self.client.lock:
            to = sorted(mid for mid, p in self.client.progress.items() if p.get("plan") == plan and mid in self.client.group)
        if not to:
            return False
        with self.lock:
            self.joined[plan] = {"owner": None, "char": self.playing(), "began": False, "sent": None,
                                 "at": self.now() - STATE_EVERY}
            if plan in self.asked:
                self.asked[plan]["answer"] = True
            self.keep()
        for mid in to:
            self.client.send({"t": "answer", "v": wire.V["answer"], "plan": plan, "to": mid, "yes": True})
        self.publish()
        return True

    def ask_again(self, who):
        ids, group = self.members_now()
        with self.lock:
            plan = next((p for p, m in self.made.items() if who not in m["yes"]), None)
            m = self.made.get(plan)
        if m is None or who not in ids or group is None or who not in group:
            return False
        with self.client.lock:
            name = (self.client.members.get(ids[who]) or {}).get("name") or ""
        body = {"id": plan, "kind": "quest", "key": m["key"], "name": m["name"], "planFormat": groupplan.FORMAT,
                "again": True}
        if not self.client.send({"t": "offer", "v": wire.V["offer"], "plan": plan, "to": [ids[who]], "body": body}):
            return False
        with self.lock:
            m["asked"][who] = name
            m["no"].discard(who)
            self.keep()
        self.share_offer()
        self.publish()
        return True

    def share_join(self):
        with self.lock:
            too_big = sorted(self.too_big)
        got = {"joinable": self.joinable(), "outside": self.outside(), "tooBig": too_big}
        if got == self.shown_join:
            return
        self.shown_join = got
        if hasattr(self.hub, "publish"):
            self.hub.publish(groupJoin=got)
        sh = getattr(self.hub, "shared", None)
        if sh is not None and hasattr(sh, "set_group_join"):
            first = got["joinable"][0] if got["joinable"] else None
            word = {"join": first and {"plan": first["plan"], "names": first["names"]}, "outside": got["outside"] or None}
            sh.set_group_join(word if any(word.values()) else None)

    def outside(self):
        with self.client.lock:
            group = sorted(whom(m) for mid, m in self.client.members.items()
                           if mid in self.client.group and m.get("planFormat") == groupplan.FORMAT)
        with self.lock:
            m = next(iter(self.made.values()), None)
            return [w for w in group if w not in m["yes"]] if m else []

    def plan_list(self):
        from groupclient import reload_wanted
        sh = getattr(self.hub, "shared", None)
        _, epic = sh.epic_now() if sh is not None else (None, {})
        epic = epic or {}
        sync = {} if epic.get("closed") else epic.get("group") or {}
        playing = self.playing()
        me = char_key(playing) if playing else None
        plan, holder, order = sync.get("id"), sync.get("owner"), list(sync.get("members") or ())
        with self.lock:
            if not plan and self.made:
                plan, holder = next(iter(self.made)), me
                order = [{"key": me, "name": (playing or {}).get("name") or ""}] if me else []
            if not plan:
                return None
            answers, mark = self.answers_of(plan) or [], dict(self.marks.get(plan) or {})
        with self.client.lock:
            named = {whom(m): m.get("name") or "" for m in self.client.members.values()}
            said = {whom(self.client.members[mid]): p for mid, p in self.client.progress.items()
                    if mid in self.client.members and p.get("plan") == plan}
        rows = {}
        for m in order:
            if isinstance(m.get("key"), str) and m["key"]:
                rows[m["key"]] = {"name": m.get("name") or "", "answer": None if m["key"] == holder else "yes"}
        for guid, answer, name in answers:
            if guid not in rows:
                rows[guid] = {"name": name, "answer": answer}
        mine = reload_wanted(self.hub, epic) if sync.get("id") == plan else None
        members = []
        for guid, row in rows.items():
            you, p = guid == me, said.get(guid) or {}
            word = mark if you else p
            in_plan = row["answer"] in (None, "yes")
            ready = in_plan and bool(word.get("ready"))
            why = word.get("why") if in_plan and not ready and isinstance(word.get("why"), str) else None
            members.append({"guid": guid, "name": named.get(guid) or row["name"], "holder": guid == holder,
                            "answer": row["answer"], "inPlan": in_plan, "you": you, "ready": ready, "why": why,
                            "reload": mine if you else p.get("reload")})
        members.sort(key=lambda e: (not e["holder"], not e["inPlan"], e["name"].lower(), e["guid"]))
        taking = [m for m in members if m["inPlan"]]
        return {"plan": plan, "holder": holder, "everyone": len(taking) >= 2 and all(m["ready"] for m in taking),
                "members": members}

    def answers_of(self, plan):
        m = self.made.get(plan)
        if m is not None:
            return [[w, "yes" if w in m["yes"] else "no" if w in m["no"] else "asked", (name or "")[:24]]
                    for w, name in sorted(m["asked"].items(), key=lambda a: (a[1] or "").lower())][:40]
        j = self.joined.get(plan)
        return [list(a) for a in j["answers"]] if j and j.get("answers") else None

    def said(self, plan):
        with self.lock:
            mark = self.marks.get(plan) or {}
            out = {"ready": True} if mark.get("ready") else {"why": mark["why"]} if mark.get("why") else {}
            if plan in self.made:
                out["answers"] = self.answers_of(plan)
        return out

    def set_ready(self, ready, why=None, plan=None):
        got = self.plan_list()
        if type(ready) is not bool or got is None or plan not in (None, got["plan"]) or why not in (None, *READY_WHY):
            return False
        if not any(m["you"] and m["inPlan"] for m in got["members"]):
            return False
        with self.lock:
            if got["plan"] not in self.made and got["plan"] not in self.joined:
                return False
            self.marks[got["plan"]] = {"ready": True} if ready else {"why": why} if why else {}
            self.keep()
        self.share_plan()
        return True

    def unready_gone(self):
        from groupclient import presence
        with self.lock:
            if not any(m.get("ready") for m in self.marks.values()):
                return
        if presence(self.hub) != "gone":
            return
        with self.lock:
            self.marks = {p: m for p, m in self.marks.items() if not m.get("ready")}
            self.keep()
        self.share_plan()

    def share_plan(self):
        got = self.plan_list()
        if got == self.shown_plan:
            return
        self.shown_plan = got
        if hasattr(self.hub, "publish"):
            self.hub.publish(groupPlan=got)
        sh = getattr(self.hub, "shared", None)
        if sh is not None and hasattr(sh, "set_group_plan"):
            lua = got and {"id": got["plan"], "holder": got["holder"],
                           "members": [{k: v for k, v in m.items() if v not in (None, False) and k != "you"}
                                       for m in got["members"]]}
            sh.set_group_plan(lua)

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
            if kind == "progress":
                self.progress_came(msg)
            elif kind == "offered":
                self.offered(msg)
            elif kind == "answered":
                self.answered(msg)
            elif kind == "planstate":
                self.state_came(msg)
            elif kind == "planheard":
                self.heard_came(msg)
            elif kind == "plan":
                self.plan_came(msg)
            elif kind == "planmember":
                self.replan_asked(msg)
        except ValueError:
            log_error(f"a group server {kind} message dropped")

    def progress_came(self, msg):
        who = self.who_of(msg.get("id"))
        with self.lock:
            j = self.joined.get(msg.get("plan"))
            if j is None or who is None or who != j["owner"] or "answers" not in msg:
                return
            answers = [list(a) for a in msg["answers"]]
            if answers != j.get("answers"):
                j["answers"] = answers
                self.keep()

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
            a = self.asked.get(msg["plan"])
            again = a is not None and body.get("again") is True and a["answer"] is False \
                and msg["plan"] not in self.joined
            if again:
                a.update(owner=owner, name=m.get("name") or "", answer=None, at=self.now(),
                         body={**a["body"], "again": True})
                self.keep()
        if again:
            self.publish()
        if a is not None:
            return
        with self.lock:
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
        with self.client.lock:
            m = self.client.members.get(msg["from"])
            name, there = (m or {}).get("name") or "", msg["from"] in self.client.group
        with self.lock:
            m = self.made.get(msg["plan"])
            if m is not None and who and who not in m["asked"] and msg["yes"] and there:
                m["asked"][who] = name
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
        body, who, plan = msg["body"], self.who_of(msg["from"]), msg["plan"]
        version = body.get("version")
        if who is None or not isinstance(version, int) or body.get("id") != plan:
            return
        sh = getattr(self.hub, "shared", None)
        with self.lock:
            j, m = self.joined.get(plan), self.made.get(plan)
            if j is not None:
                if j["owner"] != who and not (body.get("owner") == who and (
                        j["owner"] is None or wins(version, who, j.get("took", 0), j["owner"]))):
                    return
                if j["owner"] == who and version <= j.get("took", 0):
                    return
                if j["owner"] != who:
                    j.update(owner=who, heard=None)
            elif m is not None:
                mine = ((sh.joint_body(plan) if sh is not None else None) or {}).get("version", 0)
                if body.get("owner") != who or not wins(version, who, mine, char_key(m["char"])):
                    return
                self.made.pop(plan)
                j = self.joined[plan] = {"owner": who, "char": m["char"], "began": True, "sent": None,
                                         "at": self.now() - STATE_EVERY}
                self.keep()
            else:
                return
            j["took"] = version
            self.gone.pop(plan, None)
            named = char_key(j["char"]) in {k.get("key") for k in body.get("members") or () if isinstance(k, dict)}
            if not named and j["owner"] == who and not j["began"] and body.get("members") is not None:
                return
        if m is not None:
            self.share_offer()
        take_joint(self.hub, body)

    def hand_over(self):
        from groupclient import presence
        sh = getattr(self.hub, "shared", None)
        if self.members_now()[1] is None or sh is None:
            return
        with self.client.lock:
            group = {whom(m) for mid, m in self.client.members.items()
                     if mid in self.client.group and m.get("status") != "notingame"}
        playing = presence(self.hub) != "gone"
        now = self.now()
        with self.lock:
            plans = [(p, j["owner"], j["char"]) for p, j in self.joined.items()]
        for plan, owner, char in plans:
            body = sh.joint_body(plan)
            if body is None or owner in group:
                self.gone.pop(plan, None)
                continue
            if now - self.gone.setdefault(plan, now) < HANDOVER_SECONDS:
                continue
            me = char_key(char)
            there = [k["key"] for k in body.get("members") or () if k["key"] != owner
                     and (k["key"] == me and playing or k["key"] in group)]
            if not there:
                continue
            self.gone.pop(plan, None)
            if min(there) == me:
                self.take_over(plan, body, me)
            else:
                with self.lock:
                    j = self.joined.get(plan)
                    if j is not None:
                        j.update(owner=min(there), heard=None)
                self.publish()

    def take_over(self, plan, body, me):
        names = {k["key"]: k["name"] for k in body.get("members") or ()}
        others = {k: n for k, n in names.items() if k != me}
        with self.lock:
            j = self.joined.pop(plan, None)
            if j is None:
                return
            asked, yes, no = dict(others), set(others), set()
            for guid, answer, name in j.get("answers") or ():
                if guid != me and guid not in others:
                    asked[guid] = name
                    if answer == "yes":
                        yes.add(guid)
                    elif answer == "no":
                        no.add(guid)
            self.made[plan] = {"key": body["key"], "name": body.get("name") or "", "char": j["char"], "at": self.now(),
                               "wall": self.wall(), "asked": asked, "yes": yes, "no": no, "states": {}, "handed": {}}
            self.keep()
        nxt = {**body, "version": body["version"] + 1, "owner": me}
        sh = self.hub.shared
        sh.keep_joint(nxt)
        self.hand_out(nxt)
        log_note(f"a joint plan taken over as its holder at version {nxt['version']}")
        timer = threading.Timer(ASK_SECONDS, self.poke)
        timer.daemon = True
        timer.start()
        self.share_offer()
        self.publish()
        self.poke()


    def record(self):
        return {"made": {plan: {"key": m["key"], "name": m["name"], "char": m["char"], "wall": m["wall"],
                                "asked": m["asked"], "yes": sorted(m["yes"]), "no": sorted(m["no"]),
                                "states": {w: [s[2], s[1]] for w, s in m["states"].items()}}
                         for plan, m in self.made.items()},
                "joined": {plan: {"owner": j["owner"], "char": j["char"], "began": j["began"],
                                  "answers": j.get("answers") or []}
                           for plan, j in self.joined.items()},
                "asked": {plan: {"owner": a["owner"], "name": a["name"], "body": a["body"], "char": a["char"]}
                          for plan, a in self.asked.items() if a["answer"] is None},
                "ready": {plan: dict(m) for plan, m in self.marks.items()
                          if m and (plan in self.made or plan in self.joined)}}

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
            made, joined, asked, ready = self.read_record(got) if got else ({}, {}, {}, {})
        except (AttributeError, KeyError, TypeError, ValueError):
            log_error("the joint plans' kept sync dropped")
            made, joined, asked, ready = {}, {}, {}, {}
        with self.lock:
            self.made, self.joined, self.asked, self.marks = made, joined, asked, ready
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
                                  "at": now - STATE_EVERY,
                                  "answers": [[str(g), str(a), str(n)] for g, a, n in j.get("answers") or ()]}
                  for plan, j in got["joined"].items()}
        asked = {plan_id(plan): {"owner": str(a["owner"]), "name": str(a["name"]), "body": dict(a["body"]), "at": now,
                                 "answer": None, "char": a["char"]} for plan, a in got["asked"].items()}
        ready = {plan_id(plan): ({"ready": True} if m.get("ready") is True else
                                 {"why": m["why"]} if m.get("why") in READY_WHY else {})
                 for plan, m in (got.get("ready") or {}).items() if plan in made or plan in joined}
        return made, joined, asked, ready

    def playing(self):
        from planning import playing_char
        return playing_char(self.hub)

    def roster(self):
        got = (getattr(self.hub, "extra", None) or {}).get("roster")
        guids = got.get("guids") if isinstance(got, dict) else None
        return set(guids) if isinstance(guids, list) else None

    def settle(self):
        sh = getattr(self.hub, "shared", None)
        working, epic = sh.epic_now() if sh is not None else (None, {})
        me, roster = self.playing(), self.roster()
        _, group = self.members_now()
        on = not epic.get("closed")

        def other(char):
            return me is not None and char is not None and not same_char(me, char)

        def copy_of(p, char):
            return on and (epic.get("group") or {}).get("id") == p and same_char(epic.get("char"), char)

        def alone(p, j):
            body = (sh.joint_body(p) if sh is not None else None) or {}
            me = char_key(j["char"])
            others = {k["key"] for k in body.get("members") or ()} | {j["owner"], body.get("owner")}
            others = {k for k in others if k and k != me}
            return bool(others) and all(gone_from(roster, k) for k in others)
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
                      or j["began"] and not copy_of(p, j["char"]) or alone(p, j)]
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
            for p in [*made, *joined]:
                self.marks.pop(p, None)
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
        self.share_plan()
        self.publish()
        self.poke()

    def poke(self):
        watch = getattr(self.hub, "watch", None)
        if watch is not None:
            watch.poke()

    def publish(self):
        if hasattr(self.hub, "publish"):
            self.hub.publish(groupAsks=self.asks())
