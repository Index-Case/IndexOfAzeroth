# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import concurrent.futures
import contextlib
import ctypes
import gc
import json
import multiprocessing
import os
import pickle
import sys
import tempfile
import threading
import time
import jsontext
import store

LOADED_ONLY = ("data", "plans", "suites")
ENV = "WCC_WORKERS"
LEAVE = 2
BELOW_NORMAL = 0x4000
PROCESSES = 2
PLAYER = 8
GB = 1 << 30
RUN_COMMIT = 6 * GB
KEEP_SHARE = 0.10
QUEUE = os.path.join(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir(), "wcc-heavy")
HELD = "WCC_HEAVY_TURN"
POLL = 5.0
ROOM_WAIT_MOST = 600
YOUNG_NS = 5 * 10**9
LOCK_AT = 1 << 20


def playing():
    import game
    return game.running()


def count(leave=LEAVE, most=None, builder=False, player=False):
    env = os.environ.get(ENV, "").strip()
    cores = (os.cpu_count() or 1) - leave
    n = (int(env) if env.isdigit() else cores if (builder or player) and not playing()
         else min(PLAYER if player else PROCESSES, cores))
    if most is not None:
        n = min(n, most)
    return max(1, n)


def places(cores=None):
    return max(1, ((cores or os.cpu_count() or 1) - LEAVE) // PROCESSES)


SEARCH_ENV = "WCC_SEARCH_THREADS"
CPU_BAR = 0.85
MEMORY_BAR = 0.85
SEARCH_COMMIT = 256 << 20
SEARCH_MOST = 8
LOOK_EVERY = 2.0


_cores = []


def cores():
    if _cores:
        return _cores[0]
    n = os.cpu_count() or 1
    got = (n, 0, n)
    if sys.platform == "win32":
        import ctypes
        import struct
        k32 = ctypes.WinDLL("kernel32")
        size = ctypes.c_uint32(0)
        k32.GetLogicalProcessorInformationEx(0, None, ctypes.byref(size))
        buf = ctypes.create_string_buffer(size.value)
        if size.value and k32.GetLogicalProcessorInformationEx(0, buf, ctypes.byref(size)):
            raw, at, found = buf.raw, 0, []
            while at < size.value:
                rel, length = struct.unpack_from("<II", raw, at)
                if rel == 0 and length:
                    groups = struct.unpack_from("<H", raw, at + 30)[0]
                    logical = sum(bin(struct.unpack_from("<Q", raw, at + 32 + 16 * g)[0]).count("1") for g in range(groups))
                    found.append((raw[at + 9], logical))
                at += length or size.value
            if found:
                top = max(e for e, _ in found)
                p = sum(1 for e, _ in found if e == top)
                got = (p, len(found) - p, sum(k for _, k in found))
    _cores.append(got)
    return got


_times = {"at": None, "system": None, "mine": None, "others": 0.0}


def others_load():
    if sys.platform != "win32":
        return 0.0
    import ctypes
    now = time.monotonic()
    if _times["at"] is not None and now - _times["at"] < LOOK_EVERY:
        return _times["others"]
    idle, kernel, user = (ctypes.c_uint64() for _ in range(3))
    if not ctypes.WinDLL("kernel32").GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
        return 0.0
    system = (kernel.value + user.value - idle.value, kernel.value + user.value)
    t = os.times()
    mine = (t.user + t.system) * 1e7
    if _times["system"] is not None and system[1] > _times["system"][1]:
        busy = (system[0] - _times["system"][0]) - (mine - _times["mine"])
        _times["others"] = min(1.0, max(0.0, busy / (system[1] - _times["system"][1])))
    _times.update(at=now, system=system, mine=mine)
    return _times["others"]


def search_threads():
    env = os.environ.get(SEARCH_ENV, "").strip()
    if env.isdigit():
        return max(1, int(env))
    p, e, logical = cores()
    n = min(p + e - LEAVE, SEARCH_MOST)
    if playing():
        n = min(n, e + p // 2)
    n = min(n, int(logical * (CPU_BAR - others_load())))
    room = commit()
    if room:
        free, limit = room
        n = min(n, int((free - (1 - MEMORY_BAR) * limit) // SEARCH_COMMIT))
    return max(1, n)


LANE_COMMIT = 6 * GB
LANES_MOST = 4


def lanes(alive=0):
    env = os.environ.get(ENV, "").strip()
    if env.isdigit():
        return max(1, min(int(env), LANES_MOST))
    p, e, logical = cores()
    n = min(p + e - LEAVE, LANES_MOST)
    if playing():
        n = min(n, PROCESSES)
    n = min(n, int(logical * (CPU_BAR - others_load())))
    room = commit()
    if room:
        free, limit = room
        n = min(n, alive + int((free - (1 - MEMORY_BAR) * limit) // LANE_COMMIT))
    return max(1, n)


class Gate:

    def __init__(self, rule=search_threads):
        self.rule, self.cond, self.running, self.most, self.at = rule, threading.Condition(), 0, 1, None

    def limit(self):
        now = time.monotonic()
        if self.at is None or now - self.at >= LOOK_EVERY:
            self.most, self.at = self.rule(), now
        return self.most

    @contextlib.contextmanager
    def held(self):
        with self.cond:
            while self.running >= self.limit():
                self.cond.wait(LOOK_EVERY)
            self.running += 1
        try:
            yield
        finally:
            with self.cond:
                self.running -= 1
                self.cond.notify()


SEARCHES = Gate()


ROOT = os.path.dirname(os.path.abspath(__file__))
ROOM = "room.json"


def _room_kept(path):
    try:
        with open(path, encoding="utf-8") as f:
            got = json.load(f).get("room")
    except (OSError, ValueError, AttributeError):
        return None
    return got if isinstance(got, int) and not isinstance(got, bool) and got >= 1 else None


def machine_room(folder=None, root=None):
    path = os.path.join(folder or QUEUE, ROOM)
    if not os.path.isdir(os.path.join(root or ROOT, ".git")):
        return _room_kept(path) or places()
    mine = places()
    if _room_kept(path) != mine:
        with contextlib.suppress(OSError):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            store.save_json(path, {"room": mine}, indent=None)
    return mine


class _MemoryStatus(ctypes.Structure):
    _fields_ = [("length", ctypes.c_uint32), ("load", ctypes.c_uint32), ("total_phys", ctypes.c_uint64),
                ("avail_phys", ctypes.c_uint64), ("total_commit", ctypes.c_uint64),
                ("avail_commit", ctypes.c_uint64), ("total_virtual", ctypes.c_uint64),
                ("avail_virtual", ctypes.c_uint64), ("avail_extended", ctypes.c_uint64)]


def _memory_status():
    if sys.platform != "win32":
        return None
    st = _MemoryStatus()
    st.length = ctypes.sizeof(st)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
        return None
    return st


def commit():
    st = _memory_status()
    return (st.avail_commit, st.total_commit) if st else None


def physical():
    st = _memory_status()
    return (st.avail_phys, st.total_phys) if st and st.total_phys else None


def ram_pressure():
    room = physical()
    return bool(room and room[0] <= (1 - MEMORY_BAR) * room[1])


def ram_lanes(alive):
    room = physical()
    if not room:
        return LANES_MOST
    free, total = room
    spare = free - (1 - MEMORY_BAR) * total
    if spare <= 0:
        return 0
    return min(LANES_MOST, alive + int(spare // LANE_COMMIT))


def memory_short(memory=commit):
    got = memory()
    if not got:
        return None
    free, limit = got
    wanted = RUN_COMMIT + KEEP_SHARE * limit
    if free >= wanted:
        return None
    return f"memory: {free / GB:.0f} GB free to commit, {wanted / GB:.0f} GB wanted"


def room_for(what, say=print, short=None, poll=POLL, sleep=time.sleep, most=ROOM_WAIT_MOST):
    short = short or memory_short
    waited, why = 0.0, short()
    if why:
        say(f"{what} waits for memory: {why}")
    while why and waited < most:
        sleep(poll)
        waited += poll
        why = short()
    return not why


def _sized(nbytes):
    return f"{nbytes / GB:.1f} GB" if nbytes >= GB else f"{nbytes / (1 << 20):.0f} MB"


def feed_short(payload, workers, memory=None):
    got = (memory or commit)()
    if not got:
        return None
    free, limit = got
    wanted = payload * workers + KEEP_SHARE * limit
    if free >= wanted:
        return None
    return (f"payload: {_sized(payload * workers)} over {workers} workers, {_sized(free)} free to commit, "
            f"{_sized(wanted)} wanted")


def _priority(cls=None):
    if sys.platform != "win32":
        return None
    import ctypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.GetCurrentProcess.restype = ctypes.c_void_p
    k32.GetPriorityClass.argtypes = [ctypes.c_void_p]
    k32.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    had = k32.GetPriorityClass(k32.GetCurrentProcess())
    if cls is not None:
        k32.SetPriorityClass(k32.GetCurrentProcess(), cls)
    return had


KILL_ON_JOB_CLOSE = 0x2000
BREAKAWAY_OK = 0x800
BREAKAWAY = 0x01000000
_EXTENDED_LIMITS = 9
_ACCOUNTING = 1
_JOB_QUERY = 0x0004
_held_job = []
_held_all = []
_handed = {}
HANDON = os.path.join(ROOT, "data", "handon")


def _kernel32():
    import ctypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.restype = ctypes.c_void_p
    k.CreateJobObjectW.argtypes = (ctypes.c_void_p, ctypes.c_wchar_p)
    k.OpenJobObjectW.restype = ctypes.c_void_p
    k.OpenJobObjectW.argtypes = (ctypes.c_uint32, ctypes.c_int, ctypes.c_wchar_p)
    k.SetInformationJobObject.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32)
    k.QueryInformationJobObject.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32,
                                            ctypes.c_void_p)
    k.AssignProcessToJobObject.argtypes = (ctypes.c_void_p, ctypes.c_void_p)
    k.GetCurrentProcess.restype = ctypes.c_void_p
    k.CloseHandle.argtypes = (ctypes.c_void_p,)
    return k


def job(name=None, breakaway=False):
    if sys.platform != "win32":
        return None
    import ctypes

    class Basic(ctypes.Structure):
        _fields_ = [("user_time", ctypes.c_int64), ("job_user_time", ctypes.c_int64), ("flags", ctypes.c_uint32),
                    ("least_set", ctypes.c_size_t), ("most_set", ctypes.c_size_t), ("processes", ctypes.c_uint32),
                    ("affinity", ctypes.c_size_t), ("priority", ctypes.c_uint32), ("scheduling", ctypes.c_uint32)]

    class Extended(ctypes.Structure):
        _fields_ = [("basic", Basic), ("io", ctypes.c_uint64 * 6), ("process_memory", ctypes.c_size_t),
                    ("job_memory", ctypes.c_size_t), ("peak_process", ctypes.c_size_t), ("peak_job", ctypes.c_size_t)]
    k = _kernel32()
    held = k.CreateJobObjectW(None, name)
    if not held:
        return None
    limits = Extended()
    limits.basic.flags = KILL_ON_JOB_CLOSE | (BREAKAWAY_OK if breakaway else 0)
    if not k.SetInformationJobObject(held, _EXTENDED_LIMITS, ctypes.byref(limits), ctypes.sizeof(limits)):
        k.CloseHandle(held)
        return None
    return held


def hold_all():
    if _held_all:
        return True
    if sys.platform != "win32":
        return False
    held = job(breakaway=True)
    k = _kernel32()
    if held and k.AssignProcessToJobObject(held, k.GetCurrentProcess()):
        _held_all.append(held)
        return True
    import ctypes
    from serverlog import Expected, log_error
    log_error("putting the Index in its job",
              Expected(f"Windows refused it (error {ctypes.get_last_error()}): what it starts may outlive it"))
    if held:
        k.CloseHandle(held)
    return False


def broken_away(args, **popen):
    import subprocess
    if sys.platform != "win32":
        return subprocess.Popen(args, **popen)
    flags = popen.pop("creationflags", 0)
    try:
        return subprocess.Popen(args, creationflags=flags | BREAKAWAY, **popen)
    except PermissionError:
        from serverlog import Expected, log_error
        log_error(f"starting {os.path.basename(str(args[0]))} outside the Index's job",
                  Expected("a job round the Index refuses it: the process ends with the Index's job"))
        return subprocess.Popen(args, creationflags=flags, **popen)


def hand_on(args, what, folder=None, **popen):
    folder = folder or HANDON
    proc = broken_away(args, **popen)
    if sys.platform != "win32":
        return proc
    _sweep(folder)
    name = f"Local\\wcc-hand-{os.getpid()}-{time.time_ns()}"
    held = job(name)
    if not held or not _kernel32().AssignProcessToJobObject(held, int(proc._handle)):
        import ctypes
        from serverlog import Expected, log_error
        log_error(f"putting {what} in its job", Expected(f"Windows refused it (error {ctypes.get_last_error()}): it "
                                                         "may outlive the Index"))
        return proc
    _handed[name] = held
    with contextlib.suppress(OSError):
        os.makedirs(folder, exist_ok=True)
        store.save_json(os.path.join(folder, _record_name(name)), {"job": name, "pid": proc.pid, "what": what,
                                                                   "by": os.getpid(), "at": round(time.time())},
                        indent=None)
    return proc


def _record_name(name):
    return name.rsplit("\\", 1)[-1] + ".json"


def _records(folder):
    try:
        names = sorted(n for n in os.listdir(folder) if n.endswith(".json"))
    except OSError:
        return []
    out = []
    for n in names:
        got = store.load_json(os.path.join(folder, n), None)
        if isinstance(got, dict) and isinstance(got.get("job"), str):
            out.append((os.path.join(folder, n), got))
    return out


def _empty(held):
    import ctypes

    class Accounting(ctypes.Structure):
        _fields_ = [("times", ctypes.c_int64 * 4), ("faults", ctypes.c_uint32), ("processes", ctypes.c_uint32),
                    ("active", ctypes.c_uint32), ("ended", ctypes.c_uint32)]
    got = Accounting()
    if not _kernel32().QueryInformationJobObject(held, _ACCOUNTING, ctypes.byref(got), ctypes.sizeof(got), None):
        return False
    return got.active == 0


def _sweep(folder):
    for name, held in list(_handed.items()):
        if _empty(held):
            _kernel32().CloseHandle(held)
            del _handed[name]
            _remove(os.path.join(folder, _record_name(name)))


def take_over(folder=None):
    folder = folder or HANDON
    if sys.platform != "win32":
        return []
    _sweep(folder)
    taken = []
    for path, rec in _records(folder):
        name = rec["job"]
        if name in _handed:
            taken.append(rec)
            continue
        held = _kernel32().OpenJobObjectW(_JOB_QUERY, False, name)
        if not held:
            _remove(path)
            continue
        if _empty(held):
            _kernel32().CloseHandle(held)
            _remove(path)
            continue
        _handed[name] = held
        taken.append(rec)
    return taken


def end_with_me(handle, held=None):
    if sys.platform != "win32":
        return False
    if held is None:
        if not _held_job:
            _held_job.append(job())
        held = _held_job[0]
    if held and _kernel32().AssignProcessToJobObject(held, int(handle)):
        return True
    import ctypes
    from serverlog import Expected, log_error
    log_error("putting a started process in its starter's job",
              Expected(f"Windows refused it (error {ctypes.get_last_error()}): the process may outlive its starter"))
    return False


def _lock(fh, at=LOCK_AT):
    import msvcrt
    fh.seek(at)
    try:
        msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        return False
    return True


def _unlock(fh, at=LOCK_AT):
    import msvcrt
    fh.seek(at)
    with contextlib.suppress(OSError):
        msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)


def _remove(*paths):
    for path in paths:
        with contextlib.suppress(OSError):
            os.remove(path)


def queue(folder=None, now_ns=None):
    folder = folder or QUEUE
    now_ns = now_ns or time.time_ns()
    try:
        names = sorted(n[:-len(".ticket")] for n in os.listdir(folder) if n.endswith(".ticket"))
    except OSError:
        return []
    out = []
    for name in names:
        ticket, going = os.path.join(folder, name + ".ticket"), os.path.join(folder, name + ".going")
        try:
            with open(ticket, "rb") as fh:
                words = fh.read(LOCK_AT)
                ended = now_ns - int(name.split("-")[0]) > YOUNG_NS and _lock(fh)
                if ended:
                    _unlock(fh)
        except (OSError, ValueError):
            continue
        if ended:
            _remove(going, ticket)
            continue
        try:
            entry = json.loads(words.decode("utf-8"))
        except ValueError:
            entry = {}
        out.append({**entry, "name": name, "going": os.path.isfile(going)})
    return out


def holding(folder=None):
    return [r for r in queue(folder) if not r.get("idle")]


def waits(pid, folder=None):
    if os.environ.get(HELD):
        return False
    return any(r.get("pid") == pid and not r["going"] for r in queue(folder))


def _said(runs):
    return ", ".join(f"{r.get('what') or '?'} in {r.get('root') or '?'}" for r in runs)


def _must_wait(folder, name, room, short):
    runs = queue(folder)
    ahead = [r for r in runs if not r["going"] and (name is None or r["name"] < name)]
    on = [r for r in runs if r["going"]]
    room = room or machine_room(folder)
    if ahead:
        return ("ahead", [r["name"] for r in ahead]), (
            f"{len(ahead)} heavy run{'s' if len(ahead) != 1 else ''} ahead in the queue ({_said(ahead)})")
    if len(on) >= room:
        return ("full", [r["name"] for r in on]), (
            f"{len(on)} heavy run{'s' if len(on) != 1 else ''} going, as many as the machine takes at once ({_said(on)})")
    memory = short()
    return (("memory",), memory) if memory else None


@contextlib.contextmanager
def turn(what, root=None, folder=None, room=None, short=None, say=print, poll=POLL, sleep=time.sleep, wait=True,
         idle=False):
    had = _priority(BELOW_NORMAL if wait else None)
    if os.environ.get(HELD):
        try:
            yield True
        finally:
            _priority(had)
        return
    folder, short, given = folder or QUEUE, short or memory_short, room
    os.makedirs(folder, exist_ok=True)
    name = f"{time.time_ns():020d}-{os.getpid()}"
    ticket, going = os.path.join(folder, name + ".ticket"), os.path.join(folder, name + ".going")
    fh = open(ticket, "w+b")
    try:
        fh.write(jsontext.dumps({"pid": os.getpid(), "what": what, "root": root or os.getcwd(),
                                 **({"idle": True} if idle else {})}).encode("utf-8"))
        fh.flush()
        _lock(fh)
        told, roomy = None, True
        while True:
            got = _must_wait(folder, name, given, short)
            if not got:
                break
            if not wait:
                roomy = False
                break
            key, why = got
            if key != told:
                say(f"{what}: waiting for the machine, {why}")
                told = key
            sleep(poll)
        open(going, "wb").close()
        if told:
            say(f"{what}: its turn came, running")
        if wait:
            os.environ[HELD] = name
        try:
            yield roomy
        finally:
            if wait:
                os.environ.pop(HELD, None)
    finally:
        _remove(going)
        _unlock(fh)
        fh.close()
        _remove(ticket)
        _priority(had)


class Inline(concurrent.futures.Executor):

    def __init__(self, setup=None, args=()):
        if setup:
            setup(*args)

    def submit(self, fn, *args, **kwargs):
        future = concurrent.futures.Future()
        try:
            future.set_result(fn(*args, **kwargs))
        except BaseException as e:
            future.set_exception(e)
        return future

    def map(self, fn, *iterables, timeout=None, chunksize=1):
        return (fn(*args) for args in zip(*iterables))


class Pool(concurrent.futures.ProcessPoolExecutor):

    def __init__(self, n, setup=None, args=(), what=None, wait=True):
        self._turn = turn(what or os.path.basename(sys.argv[0] or "python"), wait=wait)
        roomy = self._turn.__enter__()
        try:
            self.size = n if roomy else min(n, PLAYER)
            super().__init__(self.size, initializer=_worker_start, initargs=(setup, args))
        except BaseException:
            self._give_back()
            raise

    def _spawn_process(self):
        super()._spawn_process()
        end_with_me(next(reversed(self._processes.values())).sentinel)

    def _give_back(self):
        held, self._turn = self._turn, None
        if held:
            held.__exit__(None, None, None)

    def shutdown(self, wait=True, **kwargs):
        try:
            super().shutdown(wait, **kwargs)
        finally:
            self._give_back()


def _worker_start(setup, args):
    _priority(BELOW_NORMAL)
    if setup:
        setup(*args)


def pool(n, setup=None, args=(), what=None, wait=True):
    if n <= 1:
        return Inline(setup, args)
    return Pool(n, setup, args, what, wait)


_given = None


def _give(shared):
    global _given
    _given = shared


def _batch(work, batch):
    return [work(_given, item) for item in batch]


def _pickled(what):
    return len(pickle.dumps(what))


@contextlib.contextmanager
def mapped(work, items, shared=None, what=None, least=2, batch=1):
    n = count(player=True)
    if len(items) < least or n < 2:
        yield (work(shared, item) for item in items)
        return
    batches = [items[i:i + batch] for i in range(0, len(items), batch)]
    size = min(n, len(batches))
    feed = _pickled((_give, (shared,))) + max(_pickled((_batch, work, b)) for b in batches)
    why = feed_short(feed, size)
    held = None
    if why:
        from serverlog import Expected, log_error
        log_error(f"the worker processes of {what}", Expected(why))
    else:
        try:
            held = pool(size, _give, (shared,), what, wait=False)
        except Exception:
            from serverlog import log_error
            log_error(f"starting the worker processes of {what}")
    try:
        yield _mapped_on(held, work, batches, shared, what)
    finally:
        if held is not None:
            held.shutdown(wait=False, cancel_futures=True)


def _mapped_on(held, work, batches, shared, what):
    futures = [held.submit(_batch, work, b) for b in batches] if held is not None else [None] * len(batches)
    told = False
    for b, future in zip(batches, futures):
        got = None
        if future is not None:
            try:
                got = future.result()
            except Exception:
                if not told:
                    from serverlog import log_error
                    log_error(f"a worker process of {what}")
                    told = True
        yield from got if got is not None else (work(shared, item) for item in b)


_holding = {"runs": 0, "was": False}
_holding_lock = threading.Lock()


@contextlib.contextmanager
def uncollected():
    with _holding_lock:
        _holding["runs"] += 1
        if _holding["runs"] == 1:
            _holding["was"] = gc.isenabled()
            gc.disable()
    try:
        yield
    finally:
        with _holding_lock:
            _holding["runs"] -= 1
            back = not _holding["runs"] and _holding["was"]
            if back:
                gc.enable()
        if back:
            gc.collect()


def freeze_alive():
    gc.collect(1)
    gc.freeze()


def apart(work, *args, what=None):
    if count(player=True) < 2:
        return work(*args)
    try:
        held = Pool(1, what=what, wait=False)
    except Exception:
        from serverlog import log_error
        log_error(f"starting the worker process of {what}")
        return work(*args)
    try:
        try:
            return held.submit(work, *args).result()
        except concurrent.futures.process.BrokenProcessPool:
            from serverlog import log_error
            log_error(f"the worker process of {what}")
            return work(*args)
    finally:
        held.shutdown(wait=False, cancel_futures=True)


def gate(n):
    return multiprocessing.BoundedSemaphore(n)


def gated(fn, at):
    if at is None:
        return fn
    inner = getattr(fn, "ungated", fn)

    def run(*args, **kwargs):
        with at:
            return inner(*args, **kwargs)
    run.ungated = inner
    return run
