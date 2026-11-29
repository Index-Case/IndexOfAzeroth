# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import http.client
import os
import time
import urllib.error
import urllib.parse
import urllib.request

import mainstores
import store
import storedonly

TRIES = 3
WAIT = 1.0
AGENT = {"User-Agent": "Mozilla/5.0"}


class _Stay(urllib.request.HTTPRedirectHandler):

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


STAY = urllib.request.build_opener(_Stay).open


def once(url, timeout=60, headers=None, follow=True):
    open_url = urllib.request.urlopen if follow else STAY
    host = urllib.parse.urlparse(url).hostname or ""
    hold_off(host)
    began = time.time()
    try:
        with open_url(urllib.request.Request(url, headers={**AGENT, **(headers or {})}), timeout=timeout) as resp:
            body = resp.read()
    except urllib.error.HTTPError as e:
        if e.code in REFUSALS:
            raise Refused(host, note_health(host, REFUSED, began=began)) from e
        note_health(host, ANSWERED if e.code < 500 else FAILED, began=began)
        raise
    except http.client.HTTPException as e:
        note_health(host, FAILED, began=began)
        raise OSError(f"{url}: {e!r}") from e
    except OSError:
        note_health(host, FAILED, began=began)
        raise
    note_health(host, ANSWERED, began=began)
    return body


HEALTH = os.environ.get("WCC_SOURCE_HEALTH") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "data",
                                                             "buildcache", "source-health.json")
REFUSALS = (403, 429)
ANSWERED, REFUSED, FAILED = "answered", "refused", "failed"
NOTHING = "nothing"
DOWN_AFTER = 86400
NOTE_EVERY = 300
_noted = {}


REFUSED_FIRST = 3600
REFUSED_MOST = 7 * 86400
_REFUSAL = ("refusedSince", "refusedUntil", "refusals", "refusedRun")
_held = {}


class Refused(OSError):

    def __init__(self, host, until):
        when = (f"until {time.strftime('%d %b %H:%M', time.localtime(until))}" if until > time.time()
                else "for the rest of this run")
        super().__init__(f"{host} turned us away, so it is asked nothing {when}")
        self.host, self.until = host, until


def builder_run():
    return os.environ.get(store.BUILDER_RUN) or None


def _noted_in(h, outcome, now, began):
    h["asked"] = round(now)
    if outcome == ANSWERED:
        h["answered"] = round(now)
        h.pop("failingSince", None)
        if began >= h.get("refusedUntil", 0):
            for k in _REFUSAL:
                h.pop(k, None)
    elif outcome == REFUSED:
        h.setdefault("refusedSince", round(now))
        if began >= h.get("refusedUntil", 0):
            h["refusals"] = h.get("refusals", 0) + 1
            h["refusedUntil"] = round(now + min(REFUSED_FIRST * 2 ** (h["refusals"] - 1), REFUSED_MOST), 1)
        if builder_run():
            h["refusedRun"] = builder_run()
    else:
        h.setdefault("failingSince", round(now))


def note_health(host, outcome, now=None, began=None):
    now = time.time() if now is None else now
    began = now if began is None else began
    if not host:
        return now if outcome == REFUSED else None
    last = _noted.get(host)
    if outcome == ANSWERED and last and last[0] == ANSWERED and now - last[1] < NOTE_EVERY:
        return None
    _noted[host] = (outcome, now)
    h = dict(_held.get(host) or {})
    _noted_in(h, outcome, now, began)
    try:
        with store.locked(HEALTH):
            health = store.load_json(HEALTH, {})
            kept = health.setdefault(host, {})
            _noted_in(kept, outcome, now, began)
            store.save_json(HEALTH, health, indent=None)
            h = kept
    except OSError:
        pass
    held = {k: h[k] for k in ("refusedUntil", "refusedRun") if k in h}
    if held:
        _held[host] = held
    else:
        _held.pop(host, None)
    return h.get("refusedUntil") if outcome == REFUSED else None


def refusal(host, now=None):
    now = time.time() if now is None else now
    run, held = builder_run(), 0
    records = [_held.get(host)]
    for at in (HEALTH, mainstores.under(HEALTH)):
        if at:
            try:
                records.append((store.load_json(at, {}) or {}).get(host))
            except (OSError, AttributeError):
                pass
    for h in records:
        if not isinstance(h, dict):
            continue
        until = h.get("refusedUntil") or 0
        if until > now or (run and h.get("refusedRun") == run):
            held = max(held, until or now)
    return held


def hold_off(host):
    until = refusal(host)
    if until:
        raise Refused(host, until)


def down(now=None, health=None):
    now = time.time() if now is None else now
    health = store.load_json(HEALTH, {}) if health is None else health
    out = []
    for host, h in (health or {}).items():
        refused, failing = h.get("refusedSince"), h.get("failingSince")
        if refused is not None and now - refused >= DOWN_AFTER:
            out.append({"host": host, "what": REFUSED, "since": refused, "answered": h.get("answered")})
        elif failing is not None and now - failing >= DOWN_AFTER:
            out.append({"host": host, "what": NOTHING, "since": failing, "answered": h.get("answered")})
    return sorted(out, key=lambda d: (d["since"], d["host"]))


def get(url, timeout=60, headers=None, tries=TRIES, follow=True):
    storedonly.refuse(url)
    last = None
    for attempt in range(tries):
        try:
            return once(url, timeout, headers, follow)
        except Refused:
            raise
        except urllib.error.HTTPError as e:
            if storedonly.not_there(e):
                raise
            last = e
        except OSError as e:
            last = e
        if attempt < tries - 1:
            time.sleep(WAIT * 2 ** attempt)
    raise last


def kept(url, path, max_age=None, timeout=300):
    name = os.path.basename(path)
    copy = mainstores.standing(path)
    have = os.path.exists(copy)
    due = have and (store.refresh_due(name) or (max_age is not None and time.time() - os.path.getmtime(copy) >= max_age))
    if have and not due:
        with open(copy, "rb") as f:
            return f.read()
    try:
        data = get(url, timeout=timeout)
    except OSError:
        if have:
            with open(copy, "rb") as f:
                return f.read()
        raise
    os.makedirs(os.path.dirname(path), exist_ok=True)
    store.write_fetched(path, data)
    store.refreshed(name)
    return data
