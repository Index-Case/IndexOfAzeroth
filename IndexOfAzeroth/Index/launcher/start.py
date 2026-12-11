# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import collections
import http.server
import json
import os
import re
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
INSTALL = os.path.dirname(HERE)
for _p in (HERE, INSTALL):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import appwindow
import layout
import shortcuts
import store
import updatenews
import updater
import words
import workers

PORT = 8766
ADDON = "IndexOfAzeroth"
RETRY = 30.0
POLL = 5.0
KEEP = 5.0
SHOW = 3.0
MB = 1 << 20
AUTO = 200 * MB
CHECK = 600.0
ENDING = 30.0
PACE = 30.0
SETTLE = 5.0
PAGE = os.path.join(HERE, "page.html")
WEB = os.path.join(INSTALL, "web")
KINDS = {".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".webp": "image/webp",
         ".woff2": "font/woff2", ".png": "image/png", ".ico": "image/x-icon"}


def by_itself(size):
    return size <= AUTO


class Pace:

    def __init__(self):
        self.seen = collections.deque()
        self.began = None

    def add(self, now, done):
        if self.began is None:
            self.began = now
        self.seen.append((now, done))
        while len(self.seen) > 2 and now - self.seen[1][0] >= PACE:
            self.seen.popleft()

    def left(self, total):
        if not self.seen or self.seen[-1][0] - self.began < SETTLE:
            return None
        (t0, d0), (t1, d1) = self.seen[0], self.seen[-1]
        if t1 <= t0 or d1 <= d0:
            return None
        return max(0, total - d1) * (t1 - t0) / (d1 - d0)


def time_left(seconds):
    if seconds < 60:
        return words.say("page.launcher.left-soon")
    if seconds < 120:
        return words.say("page.launcher.left-minute")
    if seconds < 90 * 60:
        return words.say("page.launcher.left-minutes", {"minutes": round(seconds / 60)})
    return words.say("page.launcher.left-hours", {"hours": round(seconds / 3600)})


def downloading_line(done, total, left=None):
    values = {"done": f"{done // MB:,}", "total": f"{total // MB:,}"}
    if left is None:
        return words.say("page.launcher.installing", values)
    return words.say("page.launcher.installing-left", {**values, "left": time_left(left)})


class WindowClosed(Exception):
    pass


class Launch:

    def __init__(self, install=INSTALL, get=updater.http_get, game=None, start=None, answer=None, sleep=time.sleep,
                 public_key=updater.PUBLIC_KEY, port_free=None):
        self.install, self.get, self.sleep, self.public_key = install, get, sleep, public_key
        self.game = game
        self.start = start or (lambda: appwindow.start_server(PORT))
        self.server = None
        self.answer = answer or (lambda: appwindow.answers(PORT, 1))
        self.port_free = port_free or (lambda: appwindow.take_port(PORT) == "free")
        self.ready = None
        self.offered = None
        self.declined = None
        self.lock = threading.Lock()
        self.done = self.total = 0
        self.pace = Pace()
        self.say("page.launcher.checking")
        self.choice, self.chosen = None, threading.Event()
        self.addon_new = None
        self.news = None
        self.news_seen = False
        self.clock = time.monotonic
        self.closed = threading.Event()

    def watch_window(self, grace=None, first=None):
        closed = self.closed = threading.Event()
        return appwindow.Pages(stop=closed.set, grace=appwindow.GRACE if grace is None else grace,
                               first=appwindow.FIRST_PAGE if first is None else first)

    def window_gone(self):
        return self.closed.is_set()

    def server_gone(self):
        return self.server is None or self.server.poll() is not None

    def still_open(self):
        if self.window_gone():
            raise WindowClosed()


    def say(self, key, **values):
        with self.lock:
            self.phase, self.values = key, values

    def state(self):
        with self.lock:
            line = (self.downloading() if self.phase == "page.launcher.installing"
                    else words.say(self.phase, self.values)) or ""
            out = {"phase": self.phase.rsplit(".", 1)[-1], "line": line, "done": self.done, "total": self.total,
                   "title": words.say("page.launcher.title")}
            if self.phase == "page.launcher.updated":
                out.update(size=words.say("page.launcher.update-size", self.values), update=words.say("page.launcher.update"),
                           later=words.say("page.launcher.later"), changes=self.values.get("changes", ""))
            elif self.phase == "page.launcher.new-installer":
                out.update(link=updater.INSTALLER_URL, download=words.say("page.launcher.download"))
            elif self.news:
                out.update(news=words.say("page.launcher.updated", self.news), changes=self.news["changes"])
                self.news_seen = True
            return out

    def choose(self, choice):
        if choice in ("update", "later"):
            self.choice = choice
            self.chosen.set()


    def newest(self):
        while True:
            try:
                return updater.fetch_manifest(self.get, self.public_key)
            except (OSError, updater.UpdateRefused) as e:
                if updater.installed_manifest(self.install, self.public_key):
                    return None
                self.cannot(e)

    def cannot(self, why):
        if isinstance(why, updater.UpdateRefused):
            self.say("page.launcher.refused")
        else:
            self.say("page.launcher.offline")
        self.wait(RETRY)

    def wait(self, seconds):
        for _ in range(int(seconds)):
            self.still_open()
            self.sleep(1)

    def downloading(self):
        return downloading_line(self.done, self.total, self.pace.left(self.total))

    def download(self, manifest, tell=None):
        todo = updater.needed(self.install, manifest, self.public_key)
        with self.lock:
            self.done, self.total = 0, updater.Manifest.total_size(todo)
            self.pace = Pace()
            self.pace.add(self.clock(), 0)
        before = 0
        for pack in todo:
            def progress(got, _size, base=before):
                with self.lock:
                    was = self.done // MB
                    self.done = base + got
                    self.pace.add(self.clock(), self.done)
                    line = self.downloading()
                if tell and self.done // MB != was:
                    tell(self.done // MB, self.total // MB, line)
            if tell:
                with self.lock:
                    line = self.downloading()
                tell(before // MB, self.total // MB, line)
            else:
                self.still_open()
                self.say("page.launcher.installing")
            updater.download_pack(pack, self.install, self.get, progress)
            before += pack.size

    def running(self):
        return self.load_game().running()

    def chosen_within(self, seconds=None):
        end = None if seconds is None else self.clock() + seconds
        while not self.chosen.wait(1):
            self.still_open()
            if end is not None and self.clock() >= end:
                return None
        self.chosen.clear()
        return self.choice

    def update(self):
        while True:
            manifest = self.newest()
            installed = updater.installed_manifest(self.install, self.public_key)
            if not manifest or (installed and installed.version == manifest.version):
                return False
            if updater.too_old(self.install, manifest):
                if installed:
                    return False
                self.say("page.launcher.new-installer")
                self.wait(RETRY)
                continue
            alone = False
            if installed:
                size = self.size(manifest)
                alone = by_itself(size)
                if not alone:
                    self.say("page.launcher.updated", version=manifest.version, size=max(1, round(size / MB)),
                             changes=manifest.changes)
                    if self.chosen_within() != "update":
                        self.declined = manifest.version
                        return False
            try:
                self.download(manifest)
            except (OSError, updater.UpdateRefused) as e:
                if installed:
                    return False
                self.cannot(e)
                continue
            updater.apply_update(self.install, manifest, self.public_key)
            if alone:
                with self.lock:
                    self.news = {"version": manifest.version, "changes": manifest.changes}
            self.say("page.launcher.starting")
            return True

    def size(self, manifest):
        return updater.Manifest.total_size(updater.needed(self.install, manifest, self.public_key))

    def load_game(self):
        if self.game is None:
            import game
            self.game = game
        return self.game

    def client(self):
        game = self.load_game()
        while True:
            if game.client_in(game.load_config().get("folder")):
                return
            found = game.clients()
            running = {game.norm(f) for f in game.running_folders() if f}
            pick = found if len(found) == 1 else [c for c in found if game.norm(c["folder"]) in running]
            if len(pick) == 1:
                game.install(pick[0]["folder"])
                game.storewriter.flush_later()
                return
            if found:
                self.say("page.launcher.several")
            else:
                self.say("page.launcher.no-client")
            self.wait(POLL)
            game.forget()

    def addon(self):
        held = os.path.join(self.install, "addon", ADDON)
        if not os.path.isdir(held):
            return
        target = os.path.join(self.load_game().game_addons_dir(), ADDON)
        if not toc_version(target):
            self.addon_new = "new-running" if self.running() else "new"
        put_addon(held, target)
        updatenews.tell_addon(self.install, self.addon_new)

    def serve(self):
        for attempt in range(2):
            self.say("page.launcher.starting")
            self.server = self.start()
            for _ in range(int(appwindow.START)):
                if self.answer():
                    updater.confirm_update(self.install)
                    return True
                self.sleep(1)
            if not updater.rollback_update(self.install):
                break
            with self.lock:
                self.news = None
        return False

    def news_shown(self):
        end = self.clock() + SHOW
        while self.news and not self.news_seen and self.clock() < end:
            self.sleep(0.1)

    def run(self, page=None):
        updater.recover(self.install)
        updatenews.clear(self.install)
        try:
            self.update()
            self.client()
        except WindowClosed:
            return False
        if page:
            self.news_shown()
            page.shutdown()
            page.server_close()
        if not self.serve():
            self.say("page.launcher.failed")
            if page:
                again = page_server(self, page.server_address[1])
                threading.Thread(target=again.serve_forever, daemon=True, name="launcher page").start()
                while not self.window_gone():
                    self.sleep(1)
            return False
        self.addon()
        return True


    def watch(self):
        due = self.clock()
        while not self.server_gone():
            if updatenews.closed(self.install):
                self.ended()
                return
            if self.ready:
                if self.put_in_running(self.ready):
                    return
            elif self.offered:
                self.answered()
            elif self.clock() >= due:
                due = self.clock() + CHECK
                self.look()
            self.sleep(POLL)

    def ended(self):
        if self.server is None:
            return
        try:
            self.server.wait(ENDING)
        except Exception:
            pass

    def look(self):
        try:
            manifest = updater.fetch_manifest(self.get, self.public_key)
        except (OSError, updater.UpdateRefused):
            return
        installed = updater.installed_manifest(self.install, self.public_key)
        if not installed or manifest.version in (installed.version, self.declined):
            return
        if updater.too_old(self.install, manifest):
            updatenews.tell(self.install, {"step": "installer", "version": manifest.version, "link": updater.INSTALLER_URL})
            return
        size = self.size(manifest)
        if by_itself(size):
            self.fetch(manifest, told=False)
            return
        self.offered = manifest
        updatenews.chosen(self.install)
        updatenews.tell(self.install, {"step": "offer", "version": manifest.version, "size": max(1, round(size / MB)),
                                       "changes": manifest.changes})

    def answered(self):
        choice = updatenews.chosen(self.install)
        if choice is None:
            return
        manifest, self.offered = self.offered, None
        if choice == "update":
            self.fetch(manifest, told=True)
        else:
            self.declined = manifest.version
            updatenews.tell(self.install, None)

    def fetch(self, manifest, told):
        def progress(done, total, line):
            updatenews.tell(self.install, {"step": "downloading", "version": manifest.version, "done": done, "total": total,
                                           "line": line})
        try:
            self.download(manifest, progress if told else (lambda done, total, line: None))
        except (OSError, updater.UpdateRefused):
            if told:
                updatenews.tell(self.install, None)
            return
        self.ready = manifest

    def put_in_running(self, manifest):
        updatenews.tell(self.install, {"step": "installing", "version": manifest.version})
        updatenews.ask_stop(self.install)
        while not self.server_gone():
            self.sleep(1)
        for _ in range(int(appwindow.START)):
            if self.port_free():
                break
            self.sleep(1)
        if updatenews.closed(self.install):
            return True
        updatenews.clear(self.install)
        self.ready = None
        try:
            updater.apply_update(self.install, manifest, self.public_key)
        except (OSError, updater.UpdateRefused):
            updater.rollback_update(self.install)
        self.serve()
        installed = updater.installed_manifest(self.install, self.public_key)
        if installed and installed.version == manifest.version:
            updatenews.tell(self.install, {"step": "updated", "version": manifest.version, "changes": manifest.changes})
        else:
            self.declined = manifest.version
        self.addon()
        return False


def toc_version(folder):
    try:
        with open(os.path.join(folder, ADDON + ".toc"), encoding="utf-8-sig") as f:
            for line in f:
                if line.lower().startswith("## version:"):
                    return updater.version_key(line.split(":", 1)[1])
    except OSError:
        pass
    return ()


def put_addon(held, target):
    if toc_version(target) > toc_version(held):
        return "newer"
    for top, _, files in os.walk(held):
        for name in files:
            src = os.path.join(top, name)
            with open(src, "rb") as f:
                store.write_bytes(os.path.join(target, os.path.relpath(src, held)), f.read())
    for name in layout.SERVER_WRITTEN:
        dst = os.path.join(target, name)
        if not os.path.exists(dst):
            open(dst, "wb").close()
    return "put"


def page_files(page=PAGE):
    with open(page, encoding="utf-8") as f:
        return sorted(set(re.findall(r'(?:src|href)="([\w./-]+)"', f.read())))


def page_server(launch, port=PORT, page=PAGE, web=WEB):
    files = set(page_files(page))
    window = launch.watch_window()
    ending = threading.Event()

    class Server(http.server.ThreadingHTTPServer):
        def server_close(self):
            ending.set()
            super().server_close()

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send(self, code, body, kind):
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path in ("/", "/index.html"):
                with open(page, "rb") as f:
                    self.send(200, f.read(), "text/html; charset=utf-8")
            elif self.path == "/launcher/state":
                self.send(200, json.dumps(launch.state()).encode("utf-8"), "application/json")
            elif self.path == "/launcher/events":
                self.stream()
            elif self.path[1:] in files and os.path.isfile(os.path.join(web, self.path[1:])):
                with open(os.path.join(web, self.path[1:]), "rb") as f:
                    self.send(200, f.read(), KINDS.get(os.path.splitext(self.path)[1], "application/octet-stream"))
            else:
                self.send(404, b"", "text/plain")

        def do_POST(self):
            if self.path != "/launcher/choice":
                return self.send(404, b"", "text/plain")
            try:
                body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 1024)) or b"{}")
            except ValueError:
                body = {}
            launch.choose(body.get("choice") if isinstance(body, dict) else None)
            self.send(204, b"", "text/plain")

        def stream(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            window.opened()
            try:
                while True:
                    self.wfile.write(b": keepalive\n\n")
                    self.wfile.flush()
                    if ending.wait(KEEP):
                        return
            except OSError:
                return
            finally:
                window.closed()

    return Server(("127.0.0.1", port), Handler)


def say_alone(text):
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, words.say("page.launcher.title"), 0x40)
    except (OSError, AttributeError):
        print(text)


def main():
    workers.hold_all()
    got = appwindow.take_port(PORT)
    if got == "up":
        appwindow.open_window(appwindow.page_url(PORT))
        return 0
    if got == "held":
        say_alone(words.say("page.launcher.port"))
        return 1
    launch = Launch()
    page = page_server(launch)
    threading.Thread(target=page.serve_forever, daemon=True, name="launcher page").start()
    appwindow.open_window(appwindow.page_url(PORT))
    threading.Thread(target=shortcuts.keep, args=(INSTALL, words.say("page.launcher.title")), daemon=True,
                     name="shortcuts").start()
    if not launch.run(page):
        return 1
    launch.watch()
    return 0


if __name__ == "__main__":
    sys.exit(main())
