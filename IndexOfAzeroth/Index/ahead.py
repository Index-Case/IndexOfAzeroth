# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import threading

LOOK = 5.0
UNREAD = object()


class Watch:
    what = "the answers worked out ahead"
    picks = False
    shown = True

    def __init__(self, hub, log=None):
        self.hub, self.log = hub, log
        self.woken = threading.Event()
        self.lock = threading.Lock()
        self.answers = {}
        self.sigs = {}
        self.looked = {}

    def keys(self):
        return [()]

    def signature(self, *key):
        raise NotImplementedError

    def work(self, *key):
        raise NotImplementedError

    def moved(self, key, sig):
        return sig != self.sigs.get(key, UNREAD)

    def holds(self, *key):
        with self.lock:
            return key in self.answers

    def idle(self, first=False):
        import planning
        import walksahead
        if not (first and self.shown) and planning.asked_now(self.hub):
            return "someone asked for a plan or a way"
        if self.picks:
            import auctionpicks
            if auctionpicks.running():
                return "a Buy and Sell answer is being worked out"
        return walksahead.Ahead.memory()

    def look(self):
        ran = False
        for key in self.keys():
            sig = self.signature(*key)
            with self.lock:
                self.looked[key] = sig
            if sig is None or not self.moved(key, sig) or self.idle(not self.holds(*key)):
                continue
            answer, done = self.work(*key)
            with self.lock:
                if answer is not None:
                    self.answers[key] = answer
                if done:
                    self.sigs[key] = sig
            ran = True
        return ran

    def watch(self):
        while True:
            try:
                self.look()
            except Exception:
                (self.log or __import__("serverlog").log_error)(self.what)
            self.woken.wait(LOOK)
            self.woken.clear()

    def wake(self):
        self.woken.set()

    def now(self, *key):
        return self.signature(*key)

    def read(self, *key):
        with self.lock:
            answer, sig = self.answers.get(key), self.sigs.get(key, UNREAD)
        fresh = sig is not UNREAD and self.now(*key) == sig
        if not fresh:
            self.wake()
        return answer, not fresh


class Houses(Watch):
    picks = True

    def __init__(self, hub, log=None, start=lambda name, work: work()):
        super().__init__(hub, log)
        self.start = start
        self.wanted = set()
        self.read_from = set()

    def name(self, *key):
        raise NotImplementedError

    def key_of(self, house, name):
        raise NotImplementedError

    def houses(self):
        return sorted(h for h in {self.hub.auction.default_house()} | self.wanted if h)

    def read_kept(self, house):
        import auctionpicks
        got = self.hub.auction.house_of(house)
        if not got["folder"]:
            return
        for name, v in auctionpicks.read_kept(got["folder"], auctionpicks.ANSWERS).items():
            key = self.key_of(house, name)
            if key is not None and isinstance(v, list) and len(v) == 2 and isinstance(v[1], dict):
                with self.lock:
                    self.answers.setdefault(key, v[1])

    def look(self):
        for house in self.houses():
            if house not in self.read_from:
                self.read_from.add(house)
                self.read_kept(house)
        return super().look()

    def kept(self, folder, key, rests, make):
        import auctionpicks
        answer, working = auctionpicks.kept(folder, self.name(*key), rests, make, self.start)
        if working:
            answer, working = auctionpicks.kept(folder, self.name(*key), rests, make, self.start)
        return answer, not working

    def read(self, *key):
        house = key[0]
        if house not in self.wanted and house != self.hub.auction.default_house():
            self.wanted.add(house)
        return super().read(*key)
