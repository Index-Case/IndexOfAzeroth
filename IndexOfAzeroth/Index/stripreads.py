# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import os
import pickle
import subprocess
import sys
import threading
import time
import traceback
import types

from protocol import StripError
from serverlog import start_thread

ROOT = os.path.dirname(os.path.abspath(__file__))
WINDOW_AWAY = ("WoW window not found", "WoW is minimized")
AWAY_WAIT = 1.0
HANG = 5.0
FIRST_HANG = 20.0
START_GAP = 1.0
BACKLOG_MOST = 64 << 20
BACKLOG_EXIT = 3
CHUNK = 1 << 16


class Read:

    __slots__ = ("at", "late", "running", "seq", "payload", "info", "error", "sight", "raised", "sent", "taken")

    def __init__(self, at):
        self.at, self.late, self.running = at, 0.0, False
        self.seq = self.payload = self.info = self.error = self.sight = self.raised = self.sent = self.taken = None

    def __getstate__(self):
        return tuple(getattr(self, k) for k in self.__slots__)

    def __setstate__(self, state):
        for k, v in zip(self.__slots__, state):
            setattr(self, k, v)


def read_once(reader, clock, due):
    started, read = clock.time(), Read(None)
    try:
        read.seq, read.payload, read.info = reader.read()
    except StripError as e:
        read.error = str(e)
        try:
            read.sight = reader.sight() if hasattr(reader, "sight") else None
        except Exception as e:
            read.raised = e
    except Exception as e:
        read.raised = e
    read.at = clock.time()
    read.late = read.at - min(due, started)
    return read


def reads(reader, pace, clock=time, running=None):
    due = None
    while True:
        started = clock.time()
        read = read_once(reader, clock, started if due is None else due)
        read.running = bool(running and running())
        read.sent = read.taken = read.at
        yield read
        away = read.error in WINDOW_AWAY
        if away:
            clock.sleep(AWAY_WAIT)
        due = started + pace.interval
        clock.sleep(max(0, due - clock.time()))
        if away:
            due = started + AWAY_WAIT


class Here:

    def __init__(self, reader, clock=time):
        self.interval = 0.0
        self.going = reads(reader, self, clock)

    def __iter__(self):
        return self.going

    def pace(self, interval):
        self.interval = interval


def framed(word):
    data = pickle.dumps(word)
    return len(data).to_bytes(4, "little") + data


def unframed(held):
    while len(held) >= 4:
        n = int.from_bytes(held[:4], "little")
        if len(held) < 4 + n:
            return
        data = bytes(held[4:4 + n])
        del held[:4 + n]
        yield pickle.loads(data)


def write_all(fd, data):
    view = memoryview(data)
    while view:
        view = view[os.write(fd, view):]


def binary(fd):
    if sys.platform == "win32":
        import msvcrt
        msvcrt.setmode(fd, os.O_BINARY)
    return fd


class Process:

    def __init__(self, reader=None, note=None, sleep=time.sleep):
        from serverlog import log_note
        self.reader, self.note, self.sleep = reader, note or log_note, sleep
        self.interval = None
        self.proc = None
        self.started = 0.0
        self.since, self.hang, self.why = None, FIRST_HANG, None
        self.said = False
        self.closed = False

    def start(self):
        import game
        import workers
        wait = START_GAP - (time.monotonic() - self.started)
        if wait > 0:
            self.sleep(wait)
        self.started = time.monotonic()
        self.proc = subprocess.Popen([game.console_python(), os.path.join(ROOT, "stripreads.py"), *(self.reader or ())],
                                     cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        workers.end_with_me(self.proc._handle)
        binary(self.proc.stdin.fileno())
        binary(self.proc.stdout.fileno())
        self.hang, self.why = FIRST_HANG, None
        self.tell(("pace", self.interval))

    def tell(self, word):
        proc = self.proc
        if proc is not None:
            try:
                write_all(proc.stdin.fileno(), framed(word))
            except (OSError, ValueError):
                pass

    def stop(self, why=None):
        proc, self.proc = self.proc, None
        code = None
        if proc is not None:
            if proc.poll() is None:
                proc.kill()
            try:
                proc.wait(5)
            except subprocess.TimeoutExpired:
                pass
            code = proc.returncode
            for pipe in (proc.stdin, proc.stdout):
                try:
                    pipe.close()
                except OSError:
                    pass
        if why and not self.said:
            self.said = True
            why = "held more reads than the Index took" if code == BACKLOG_EXIT else why
            self.note(f"the strip's reader process {why}" + (f" (its exit code {code})" if code is not None else "")
                      + ": started again")

    def watch(self):
        while not self.closed:
            self.sleep(1.0)
            proc, since = self.proc, self.since
            if proc is not None and since is not None and time.monotonic() - since > self.hang and proc.poll() is None:
                self.why = f"sent no read for {self.hang:.0f} seconds"
                proc.kill()

    def __iter__(self):
        start_thread("strip reader watch", self.watch)
        held = bytearray()
        while True:
            if self.proc is None:
                try:
                    self.start()
                except OSError as e:
                    self.stop(f"could not start ({e})")
                    continue
                held.clear()
            self.since = time.monotonic()
            try:
                got = os.read(self.proc.stdout.fileno(), CHUNK)
            except (OSError, ValueError):
                got = b""
            self.since = None
            if not got:
                self.stop(self.why or "ended")
                continue
            taken = time.time()
            self.hang, self.said = HANG, False
            held += got
            for sent, batch in unframed(held):
                for data in batch:
                    read = pickle.loads(data)
                    read.sent, read.taken = sent, taken
                    yield read

    def pace(self, interval):
        if interval != self.interval:
            self.interval = interval
            self.tell(("pace", interval))

    def close(self):
        self.closed = True
        self.stop()


class Sender:

    def __init__(self, fd):
        self.fd, self.waiting, self.held = fd, [], 0
        self.ready = threading.Condition()
        start_thread("strip reads sent", self.run)

    def put(self, read):
        try:
            data = pickle.dumps(read)
        except Exception as e:
            read.raised = RuntimeError(f"{type(e).__name__}: {e}")
            data = pickle.dumps(read)
        with self.ready:
            self.waiting.append(data)
            self.held += len(data)
            if self.held > BACKLOG_MOST:
                os._exit(BACKLOG_EXIT)
            self.ready.notify_all()

    def sent(self, most):
        end = time.monotonic() + most
        with self.ready:
            while self.waiting and time.monotonic() < end:
                self.ready.wait(0.05)

    def run(self):
        while True:
            with self.ready:
                while not self.waiting:
                    self.ready.wait()
                batch, self.waiting, self.held = self.waiting, [], 0
            try:
                write_all(self.fd, framed((time.time(), batch)))
            except OSError:
                os._exit(0)


def child(file=None, name=None):
    out = binary(os.dup(1))
    nowhere = os.open(os.devnull, os.O_WRONLY)
    os.dup2(nowhere, 1)
    binary(0)
    pace, held = types.SimpleNamespace(interval=None), bytearray()

    def heard():
        got = os.read(0, 4096)
        if not got:
            os._exit(0)
        held.extend(got)
        for word in unframed(held):
            pace.interval = word[1]
    while pace.interval is None:
        heard()

    def listen():
        while True:
            heard()
    start_thread("strip pace", listen)
    sender = Sender(out)
    try:
        import game
        if file:
            import runpy
            reader = runpy.run_path(file)[name]()
        else:
            from capture import StripReader
            reader = StripReader()
        for read in reads(reader, pace, running=game.seen_running):
            if read.raised is not None:
                crossing(read.raised)
            sender.put(read)
    except BaseException as e:
        read = Read(time.time())
        read.raised = crossing(e) if isinstance(e, Exception) else RuntimeError(repr(e))
        sender.put(read)
        sender.sent(5)
        os._exit(1)


def crossing(error):
    error.add_note("Raised in the strip's reader process:\n" + "".join(traceback.format_tb(error.__traceback__)).rstrip())
    return error


if __name__ == "__main__":
    import stripreads
    stripreads.child(*sys.argv[1:3])
