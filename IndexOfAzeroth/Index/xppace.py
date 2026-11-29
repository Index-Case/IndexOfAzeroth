# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import threading
import time

WINDOW = 15 * 60
PAUSE = 3 * 60
MOST = 4000


class XPPace:
    def __init__(self, clock=time.time):
        self.clock = clock
        self.lock = threading.Lock()
        self.chars = {}

    def note(self, who, session_xp):
        if who is None or not isinstance(session_xp, (int, float)):
            return
        now = self.clock()
        with self.lock:
            c = self.chars.setdefault(who, {"seen": None, "gains": []})
            seen, c["seen"] = c["seen"], session_xp
            if seen is not None and session_xp > seen:
                c["gains"].append((now, session_xp - seen))
                del c["gains"][:-MOST]

    def per_hour(self, who):
        with self.lock:
            gains = list((self.chars.get(who) or {}).get("gains") or ())
        if not gains:
            return None
        now = self.clock()
        play = min(now - gains[-1][0], PAUSE)
        xp = 0
        for i in range(len(gains) - 1, -1, -1):
            xp += gains[i][1]
            gap = min(gains[i][0] - gains[i - 1][0], PAUSE) if i else PAUSE
            if play + gap >= WINDOW:
                part = (WINDOW - play) / gap if gap else 1
                xp -= gains[i][1] * (1 - part)
                play = WINDOW
                break
            play += gap
        return xp / play * 3600 if play > 0 else None
