# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import collections
import ctypes
import ctypes.wintypes as wt
import os
import sys
import threading
import time

WINDOW = 60.0
GAP = 2.0
SEQ = 256
SLOW = 0.1
TICK = 0.01
LATE = 0.025
TOLD = 1.0


class LinkStats:
    def __init__(self):
        self.frames = collections.deque()
        self.lost = collections.deque()
        self.slow = collections.deque()
        self.stale = collections.deque()
        self.delays = collections.deque()
        self.waits = collections.deque()
        self.last = None
        self.unread_why = None
        self.unread_seen = set()

    def behind(self, seq, now):
        if self.last is None:
            return False
        prev, at = self.last
        old = (seq - prev) % SEQ >= SEQ // 2 and now - at <= GAP
        if old:
            self.stale.append((now, 1))
        return old

    def frame(self, seq, kind, now):
        if self.last is not None:
            prev, at = self.last
            skipped = (seq - prev) % SEQ - 1
            if 0 < skipped < SEQ // 2 and now - at <= GAP:
                self.lost.append((now, skipped))
        self.last = (seq, now)
        self.frames.append((now, kind))
        self.trim(now)

    def unread(self, seq, why, now):
        new = why not in self.unread_seen
        self.unread_seen.add(why)
        self.unread_why = why
        self.frame(seq, "unread", now)
        return new

    def most(self, kind, now):
        self.trim(now)
        ts = [t for t, k in self.frames if k == kind]
        return max((b - a for a, b in zip(ts, ts[1:])), default=None)

    def work(self, seconds, now):
        if seconds > SLOW:
            self.slow.append((now, seconds))

    def handled(self, at, sent, taken, done):
        self.delays.append((at, done - at, (sent - at, taken - sent, done - taken)))

    def held(self, seconds, by, now):
        self.waits.append((now, seconds, by))

    def gauge(self):
        from serverlog import start_thread
        return start_thread("interpreter gauge", Gauge(self.held).run)

    def trim(self, now):
        for q in (self.frames, self.lost, self.slow, self.stale, self.delays, self.waits):
            while q and now - q[0][0] > WINDOW:
                q.popleft()

    def summary(self, now):
        self.trim(now)
        waits = list(self.waits)
        longest = max(waits, key=lambda w: w[1], default=None)
        delays = [s for _, s, _ in self.delays]
        parts = list(zip(*(p for _, _, p in self.delays))) or [(), (), ()]
        ms = lambda xs: [round(1000 * sum(xs) / len(xs)), round(1000 * max(xs))] if xs else [0, 0]
        span = max(1e-6, min(WINDOW, now - self.frames[0][0])) if len(self.frames) > 1 else None
        read, lost = len(self.frames), sum(n for _, n in self.lost)
        times = collections.defaultdict(list)
        for t, k in self.frames:
            times[k].append(t)
        kinds = {}
        for k, ts in times.items():
            gaps = [b - a for a, b in zip(ts, ts[1:])]
            kinds[k] = {"n": len(ts), "every": round(sum(gaps) / len(gaps), 2) if gaps else None,
                        "most": round(max(gaps), 2) if gaps else None, "age": round(now - ts[-1], 1)}
        return {"fps": round(read / span, 1) if span else 0, "lost": lost, "stale": len(self.stale),
                "lostPct": round(100 * lost / (read + lost), 1) if read + lost else 0,
                "stalls": len(self.slow), "stallMost": round(1000 * max((s for _, s in self.slow), default=0)),
                "delay": round(1000 * sum(delays) / len(delays)) if delays else 0,
                "delayMost": round(1000 * max(delays, default=0)),
                "delayParts": {"sent": ms(parts[0]), "taken": ms(parts[1]), "handled": ms(parts[2])},
                "kinds": kinds, "unreadWhy": self.unread_why if "unread" in kinds else None,
                "waitMost": round(1000 * longest[1]) if longest else 0, "waitBy": longest[2] if longest else None}


class Gauge:

    def __init__(self, noted, clock=time.time):
        self.noted, self.clock = noted, clock
        self.k = ctypes.PyDLL("kernel32", use_last_error=True)
        self.k.OpenThread.restype = wt.HANDLE
        self.k.OpenThread.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
        self.k.QueryThreadCycleTime.argtypes = [wt.HANDLE, ctypes.POINTER(ctypes.c_ulonglong)]
        self.k.QueryThreadCycleTime.restype = wt.BOOL
        self.k.CloseHandle.argtypes = [wt.HANDLE]
        self.threads = {}
        self.told = {}

    def list_threads(self):
        live = {t.native_id: (t.name, t.ident) for t in threading.enumerate() if t.native_id}
        for tid in [tid for tid in self.threads if tid not in live]:
            self.k.CloseHandle(self.threads.pop(tid)[0])
        for tid, (name, ident) in live.items():
            if tid in self.threads:
                self.threads[tid][1:] = [name, ident]
            else:
                handle = self.k.OpenThread(0x0800, False, tid)
                if handle:
                    self.threads[tid] = [handle, name, ident]

    def cycles(self):
        out, c = {}, ctypes.c_ulonglong()
        for tid, (handle, _, _) in self.threads.items():
            if self.k.QueryThreadCycleTime(handle, ctypes.byref(c)):
                out[tid] = c.value
        return out

    def run(self):
        me = threading.get_native_id()
        self.list_threads()
        before = self.cycles()
        while True:
            t0 = time.perf_counter()
            time.sleep(TICK)
            late = time.perf_counter() - t0 - TICK
            self.list_threads()
            now = self.cycles()
            if late >= LATE:
                ran = {tid: c - before.get(tid, 0) for tid, c in now.items() if tid != me}
                top = max(ran, key=ran.get, default=None)
                holder = self.threads[top] if top is not None and ran[top] > 0 and top in self.threads else None
                self.noted(late, holder[1] if holder else None, self.clock())
                if late >= TOLD and holder:
                    self.tell(late, holder)
            before = now

    def tell(self, late, holder):
        _, name, ident = holder
        if self.clock() - self.told.get(name, -WINDOW) < WINDOW:
            return
        self.told[name] = self.clock()
        frame, where = sys._current_frames().get(ident), []
        while frame is not None and len(where) < 3:
            where.append(f"{os.path.basename(frame.f_code.co_filename)}:{frame.f_lineno} {frame.f_code.co_name}")
            frame = frame.f_back
        from serverlog import log_note
        log_note(f"the interpreter held {round(1000 * late)} ms by the thread {name}, at {' < '.join(where) or '?'}")
