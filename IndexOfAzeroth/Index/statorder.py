# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import os
import threading

import store
import storewriter

ROOT = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(ROOT, "data", "statorder.json")
NAME_MOST = 40
STATS_MOST = 60


def short_text(v):
    return isinstance(v, str) and 0 < len(v) <= NAME_MOST


class StatOrders:

    def __init__(self, path=None):
        self.path = path or PATH
        self.lock = threading.Lock()
        self.data = {k: v for k, v in store.load_json(self.path, {}).items() if isinstance(v, dict)}

    def of(self, key):
        with self.lock:
            got = self.data.get(key) or {}
            return got.get("pick"), {k: list(v) for k, v in (got.get("orders") or {}).items()}

    def _change(self, key, change):
        with self.lock:
            got = self.data.setdefault(key, {"pick": None, "orders": {}})
            change(got)
            if not got.get("pick") and not got.get("orders"):
                self.data.pop(key, None)
            storewriter.save_json_later(self.path, self.data)

    def set_order(self, key, spec, row):
        if not key or not short_text(spec) or not isinstance(row, list) or len(row) > STATS_MOST or not all(map(short_text, row)):
            return False
        self._change(key, lambda got: got["orders"].__setitem__(spec, list(dict.fromkeys(row))))
        return True

    def reset(self, key, spec):
        if not key or not short_text(spec):
            return False
        self._change(key, lambda got: got["orders"].pop(spec, None))
        return True

    def pick(self, key, spec):
        if not key or not (spec is None or short_text(spec)):
            return False
        self._change(key, lambda got: got.__setitem__("pick", spec))
        return True

    def move(self, old, new):
        with self.lock:
            if old not in self.data:
                return False
            self.data[new] = self.data.pop(old)
            storewriter.save_json_later(self.path, self.data)
            return True
