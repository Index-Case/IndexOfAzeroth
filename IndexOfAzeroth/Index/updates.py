# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import hashlib
import os
import threading
import time

import updatenews
from serverlog import start_thread

ROOT = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(ROOT, "web")
LOOK_EVERY = 5.0
SLACK = 2.0
ADDON = "IndexOfAzeroth"
SERVER_WRITTEN = {"pending.lua", "shared.lua", "meterdetail.lua"}
VERSION_LENGTH = 12


def page_version(root=ROOT):
    git = os.path.join(root, ".git")
    try:
        if os.path.isfile(git):
            with open(git, encoding="utf-8") as f:
                git = f.read().split("gitdir:", 1)[1].strip()
        with open(os.path.join(git, "HEAD"), encoding="utf-8") as f:
            head = f.read().strip()
        if not head.startswith("ref: "):
            return head[:7]
        ref, common = head[5:], git
        if os.path.isfile(os.path.join(git, "commondir")):
            with open(os.path.join(git, "commondir"), encoding="utf-8") as f:
                common = os.path.normpath(os.path.join(git, f.read().strip()))
        for base in (git, common):
            if os.path.isfile(os.path.join(base, ref)):
                with open(os.path.join(base, ref), encoding="utf-8") as f:
                    return f.read().strip()[:7]
        with open(os.path.join(common, "packed-refs"), encoding="utf-8") as f:
            for line in f:
                if line.strip().endswith(" " + ref):
                    return line.split()[0][:7]
    except (OSError, IndexError):
        pass
    return ""


def newest(folder, pick):
    try:
        return max((e.stat().st_mtime for e in os.scandir(folder) if e.is_file() and pick(e.name.lower())), default=0.0)
    except OSError:
        return 0.0


def addon_files(folder):
    toc_name = os.path.basename(os.path.normpath(folder)) + ".toc"
    toc = os.path.join(folder, toc_name)
    try:
        with open(toc, encoding="utf-8-sig") as f:
            lines = [line.strip() for line in f]
    except OSError:
        return []
    listed = [line.replace("\\", "/") for line in lines if line and not line.startswith("#")]
    out = [(toc_name.lower(), toc), ("bindings.xml", os.path.join(folder, "Bindings.xml"))]
    out += [(name.lower(), os.path.join(folder, *name.split("/"))) for name in listed
            if name.lower() not in SERVER_WRITTEN]
    return out


def addon_stamps(files):
    out = []
    for name, path in files:
        try:
            st = os.stat(path)
            out.append((name, st.st_mtime_ns, st.st_size))
        except OSError:
            out.append((name, None, None))
    return tuple(out)


def addon_version(folder):
    files = addon_files(folder)
    if not files:
        return ""
    digest = hashlib.sha256()
    for name, path in files:
        try:
            with open(path, "rb") as f:
                data = f.read()
        except OSError:
            data = None
        digest.update(name.encode("utf-8") + b"\0")
        digest.update(b"-\0" if data is None else str(len(data)).encode() + b"\0" + data)
    return digest.hexdigest()[:VERSION_LENGTH]


class Updates:
    def __init__(self, hub, addon_folder, log=None, version="", stop=None, root=ROOT):
        self.hub = hub
        self.addon_folder = addon_folder
        self.loaded_at = None
        self.running = None
        self.held = (None, "")
        self.stamped = None
        self.wake = threading.Event()
        self.log = log
        self.version = version
        self.stop, self.root = stop, root

    def note_status(self, nums):
        seconds = nums.get("sessionSeconds")
        if isinstance(seconds, (int, float)):
            at = time.time() - seconds
            if self.loaded_at is None or abs(at - self.loaded_at) > SLACK:
                self.loaded_at = at
                self.running = None
                self.wake.set()

    def note_loaded(self, addons):
        entry = (addons or {}).get(ADDON) or {}
        running = (entry.get("version") or "") if entry.get("state") == "loaded" else ""
        if running != self.running:
            self.running = running
            self.wake.set()

    def held_version(self, folder):
        files = addon_files(folder)
        stamps = addon_stamps(files)
        if stamps != self.held[0]:
            self.held = (stamps, addon_version(folder) if files else "")
        return self.held[1]

    def addon_ask(self, folder):
        held = self.held_version(folder)
        shared = getattr(self.hub, "shared", None)
        if shared and held and held != self.stamped:
            shared.set_addon(held)
            self.stamped = held
        if self.running is None or not held or self.running == held:
            return None, None
        written = shared.addon_written(held) if shared else None
        loaded_since = written is not None and self.loaded_at is not None and self.loaded_at > written + SLACK
        return ("not-loaded" if loaded_since else "reload"), {"game": self.running, "index": held}

    def look(self):
        out = {"web": round(newest(WEB, lambda n: n.endswith((".js", ".css", ".html")))), "addon": None}
        folder = self.addon_folder()
        if folder:
            ask, versions = self.addon_ask(folder)
            if ask:
                out["addon"], out["addonVersions"] = ask, versions
        if self.version:
            if self.stop and updatenews.stop_asked(self.root):
                start_thread("update stop", self.stop)
            out["index"] = {"version": self.version, "news": updatenews.news(self.root), "addon": updatenews.addon(self.root)}
        return out

    def watch(self):
        last = None
        while True:
            try:
                now = self.look()
                if now != last:
                    self.hub.publish(updates=now)
                    last = now
            except Exception:
                if self.log:
                    self.log("looking for updates")
            self.wake.wait(LOOK_EVERY)
            self.wake.clear()

    def start(self):
        start_thread("updates", self.watch)
