# The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
import gzip
import hashlib
import hmac
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import pagesettings
import playerstores
import store
import storedonly
from auction import SERVED, house_key, read_whole, row_key
from characters import (REGION_WORDS, RULESET_TYPES, forget_realm_house, learn_realm_house, realm_cluster,
                        realm_house, realm_region, realm_stand_in, realm_type)
from serverlog import log_error

ROOT = os.path.dirname(os.path.abspath(__file__))
BASE = "https://indexca.se/prices"
PATH = os.path.join(ROOT, "data", "prices.json")
SETTING = "cc.serverPrices"
ASK_EVERY = 300
LOOK_EVERY = 60
ASK_PLAYING = 50
TIMEOUT = 60
BACKOFF_FIRST = 300
BACKOFF_MOST = 6 * 3600
CREDIT = "Auction data from Blizzard Entertainment's World of Warcraft API (Battle.net)."


def sign(secret, method, path, stamp):
    return hmac.new(secret.encode(), f"{method}\n{path}\n{stamp}".encode(), hashlib.sha256).hexdigest()


def house_id(region, ruleset, house):
    return f"{region}-{int(ruleset)}-{int(house)}"


class Refused(Exception):

    def __init__(self, what, wait=None, forget=False, status=None):
        super().__init__(what)
        self.wait, self.forget, self.status = wait, forget, status


class Prices:

    def __init__(self, path=None, opener=None, now=time.time, base=BASE, sleep=time.sleep):
        self.path, self.now, self.base, self.sleep = path or PATH, now, base.rstrip("/"), sleep
        self.opener = opener
        self.lock = threading.Lock()
        self.data = store.load_json(playerstores.standing(self.path), {})
        self.data.setdefault("houses", {})

    def save(self):
        try:
            store.save_json(self.path, self.data)
        except OSError:
            log_error("writing the prices service's state")


    def _open(self, method, path, headers=(), body=None):
        req = urllib.request.Request(self.base + path, data=body, method=method,
                                     headers={"User-Agent": "TheIndex", "Accept-Encoding": "gzip", **dict(headers)})
        try:
            storedonly.refuse(f"the prices service: {path}")
            with (self.opener or urllib.request.urlopen)(req, timeout=TIMEOUT) as resp:
                status, got, raw = resp.status, resp.headers, resp.read()
        except urllib.error.HTTPError as e:
            status, got, raw = e.code, e.headers, e.read() or b""
        except (OSError, ValueError) as e:
            raise Refused(f"no answer: {e}") from None
        if raw and ((got or {}).get("Content-Encoding") or "").lower() == "gzip":
            raw = gzip.decompress(raw)
        return status, got, raw

    def _signed(self, path, method="GET"):
        if not self.data.get("key") or not self.data.get("secret"):
            self.register()
        stamp = str(int(self.now()))
        return {"X-Index-Key": self.data["key"], "X-Index-Time": stamp,
                "X-Index-Sign": sign(self.data["secret"], method, path, stamp)}

    def register(self):
        status, got, raw = self._open("POST", "/v1/register", {"Content-Type": "application/json"}, b"{}")
        if status != 201:
            raise Refused(f"register: {status} {_error(raw)}", _retry(got))
        d = json.loads(raw)
        with self.lock:
            self.data.update(key=d["key"], secret=d["secret"])
            self.save()

    def ask(self, region, ruleset, house, fresh=False, playing=False):
        query = {"region": region, "ruleset": int(ruleset), "house": int(house)}
        if playing:
            query["playing"] = 1
        query = urllib.parse.urlencode(query)
        path = f"/v1/prices?{query}"
        headers = self._signed(path)
        etag = (self.data["houses"].get(house_id(region, ruleset, house)) or {}).get("etag")
        if etag and not fresh:
            headers["If-None-Match"] = etag
        status, got, raw = self._open("GET", path, headers)
        if status == 304:
            return "same"
        _refused(status, got, raw)
        answer = json.loads(raw)
        if answer.get("format") != 2:
            raise Refused(f"an answer of format {answer.get('format')}")
        answer["etag"] = got.get("ETag")
        return answer

    def realm_house(self, region, ruleset, name, kind, house=None):
        query = {"region": region, "ruleset": int(ruleset), "cluster": name, "kind": kind}
        if house is not None:
            query["house"] = int(house)
        path = "/v1/house?" + urllib.parse.urlencode(query)
        method = "GET" if house is None else "POST"
        status, got, raw = self._open(method, path, self._signed(path, method), b"" if house is not None else None)
        _refused(status, got, raw)
        told = json.loads(raw).get("house")
        return None if told is None else int(told)

    def number_house(self, number, kind, where=None, sample=None):
        query = {"number": str(number), "kind": kind}
        if where is not None:
            query.update(region=where[0], ruleset=int(where[1]), house=int(where[2]))
        path = "/v1/realm?" + urllib.parse.urlencode(query)
        method = "GET" if where is None else "POST"
        body = None
        if where is not None:
            body = json.dumps({"sample": [list(t) for t in sorted(sample)]}).encode() if sample else b""
        heads = {**self._signed(path, method), **({"Content-Type": "application/json"} if body else {})}
        status, got, raw = self._open(method, path, heads, body)
        _refused(status, got, raw)
        told = json.loads(raw)
        if told.get("house") is None or told.get("region") is None or told.get("ruleset") is None:
            return None
        return str(told["region"]), int(told["ruleset"]), int(told["house"])


    def keep_sample(self, number, kind, region, listings, at):
        with self.lock:
            self.data.setdefault("numbers", {}).setdefault(str(number), {})["sample"] = {
                "kind": kind, "region": region, "at": at, "listings": sorted(list(t) for t in listings)}
            self.save()

    def number(self, number):
        with self.lock:
            return json.loads(json.dumps((self.data.get("numbers") or {}).get(str(number)) or {}))

    def keep_number(self, number, **fields):
        with self.lock:
            self.data.setdefault("numbers", {}).setdefault(str(number), {}).update(fields)
            self.save()


    def due(self, hid):
        with self.lock:
            return self.now() >= ((self.data["houses"].get(hid) or {}).get("next") or 0)

    def note(self, hid, answer=None, refused=None, every=ASK_EVERY):
        now = self.now()
        with self.lock:
            mine = self.data["houses"].setdefault(hid, {})
            mine["asked"] = now
            if refused is None:
                mine.update(next=now + every, fails=0, error=None, answered=now)
                if isinstance(answer, dict):
                    mine.update(etag=answer.get("etag"), modified=answer.get("modified"), name=answer.get("name"),
                                credit=answer.get("credit") or CREDIT, nextSnapshot=answer.get("nextSnapshot"))
            else:
                fails = mine.get("fails", 0) + 1
                wait = refused.wait or min(BACKOFF_MOST, BACKOFF_FIRST * 2 ** (fails - 1))
                mine.update(next=now + wait, fails=fails, error=str(refused))
                if refused.forget:
                    self.data.pop("key", None)
                    self.data.pop("secret", None)
            self.save()

    def learned(self):
        with self.lock:
            return {k: v["place"] for k, v in (self.data.get("clusters") or {}).items() if v.get("place") is not None}

    def told(self):
        with self.lock:
            return {k: v["told"] for k, v in (self.data.get("clusters") or {}).items() if v.get("told") is not None}

    def places(self):
        return {**self.told(), **self.learned()}

    def keep_told(self, name, place):
        with self.lock:
            self.data.setdefault("clusters", {}).setdefault(name, {})["told"] = place
            self.save()

    def unreported(self):
        with self.lock:
            return {k: (v["place"], v.get("kind")) for k, v in (self.data.get("clusters") or {}).items()
                    if v.get("place") is not None and v.get("reported") != v["place"]}

    def keep_reported(self, name, place):
        with self.lock:
            self.data.setdefault("clusters", {}).setdefault(name, {})["reported"] = place
            self.save()

    def tried(self, name):
        with self.lock:
            return ((self.data.get("clusters") or {}).get(name) or {}).get("scan")

    def keep_match(self, name, scan, place, alone, kind=None):
        with self.lock:
            kept = self.data.setdefault("clusters", {}).setdefault(name, {})
            kept.update(scan=scan, alone={str(p): n for p, n in alone.items()})
            if place is not None:
                kept.update(place=place, kind=kind)
            self.save()

    def status(self, hid):
        with self.lock:
            mine = dict(self.data["houses"].get(hid) or {})
        mine.pop("etag", None)
        return mine

    def fetch(self, region, ruleset, house):
        hid = house_id(region, ruleset, house)
        if not self.due(hid):
            return None
        try:
            got = self.ask(region, ruleset, house, playing=True)
        except Refused as e:
            self.note(hid, refused=e)
            return None
        except (ValueError, KeyError, TypeError, AttributeError, EOFError) as e:
            self.note(hid, refused=Refused(f"an answer that can't be read: {e}"))
            return None
        self.note(hid, got, every=ASK_PLAYING)
        return got if isinstance(got, dict) else None


HOUSES = {"Alliance": (110, 111, 112, 119, 123), "Horde": (113, 114, 115, 120, 124),
          "Neutral": (116, 117, 118, 121, 125)}
REGIONS = {word: region for region, word in REGION_WORDS.items()}
RULESETS = {word: rs for rs, word in RULESET_TYPES.items()}
GAME_REGIONS = {1: "us", 3: "eu"}
MATCH_GAP = 2.1
CLUSTER_HOUSE = {("EU", "PvP", "5"): 0}
ODD_LEAST = 10000
MATCH_LEAST = 100
MATCH_LEAD = 2


def cluster_of(realm):
    c = (realm_region(realm), realm_type(realm), realm_cluster(realm))
    return c if all(c) else None


def cluster_name(cluster):
    return "|".join(cluster)


def house_of(realm, faction, learned=None):
    number = realm_stand_in(realm)
    if number is not None:
        got = realm_house(number)
        return None if got is None or faction not in HOUSES else (got["region"], got["ruleset"],
                                                                  HOUSES[faction][got["place"]])
    c = side_ok(realm, faction)
    if c is None:
        return None
    at = CLUSTER_HOUSE.get(c)
    if at is None:
        at = (learned or {}).get(cluster_name(c))
    return None if at is None else (REGIONS[c[0]], RULESETS[c[1]], HOUSES[faction][at])


def odd(buy):
    return buy > ODD_LEAST and buy % 100 != 0


def scan_listings(scan):
    return {(row_key(a[0], a[1]), a[2], a[3]) for a in scan.auctions() if odd(a[3])}


def answer_listings(answer):
    return {(key, qty, buy) for key, e in (answer.get("prices") or {}).items()
            for buy, qty, _band, _n in e.get("listings") or () if odd(buy)}


def match(mine, candidates):
    alone = {p: 0 for p in candidates}
    for t in mine:
        inside = [p for p, s in candidates.items() if t in s]
        if len(inside) == 1:
            alone[inside[0]] += 1
    ranked = sorted(alone.values(), reverse=True) + [0, 0]
    best = max(alone, key=alone.get) if alone else None
    sure = best is not None and ranked[0] >= MATCH_LEAST and ranked[0] >= MATCH_LEAD * ranked[1]
    return (best if sure else None), alone


def newest_scan(hub, realm, faction, cluster):
    house = hub.auction.house(realm, faction)
    with house.lock:
        metas = [m for m in house.scans if m.get("source") != SERVED and read_whole(m)]
    for m in reversed(metas):
        scan = house.scan(m["id"])
        if scan is not None and cluster_of(scan.realm) == cluster:
            return scan
    return None


def learn(hub, client, realm, faction):
    c = side_ok(realm, faction)
    if c is None:
        return None
    name = cluster_name(c)
    scan = newest_scan(hub, realm, faction, c)
    if scan is None or client.tried(name) == scan.id or not client.due(f"match-{name}"):
        return None
    mine, sets = scan_listings(scan), {}
    for place, house in enumerate(HOUSES[faction]):
        try:
            sets[place] = answer_listings(client.ask(REGIONS[c[0]], RULESETS[c[1]], house, fresh=True))
        except Refused as e:
            client.note(f"match-{name}", refused=e)
            return None
        except (ValueError, KeyError, TypeError, AttributeError, EOFError) as e:
            client.note(f"match-{name}", refused=Refused(f"an answer that can't be read: {e}"))
            return None
    place, alone = match(mine, sets)
    client.keep_match(name, scan.id, place, alone, faction)
    return place


def side_ok(realm, faction):
    c = cluster_of(realm)
    return c if c is not None and faction in HOUSES and c[0] in REGIONS and c[1] in RULESETS else None


def ask_told(client, realm, faction):
    c = side_ok(realm, faction)
    if c is None or c in CLUSTER_HOUSE:
        return False
    name, hid = cluster_name(c), f"told-{cluster_name(c)}"
    if not client.due(hid):
        return False
    try:
        house = client.realm_house(REGIONS[c[0]], RULESETS[c[1]], name, faction)
    except Refused as e:
        client.note(hid, refused=e)
        return True
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        client.note(hid, refused=Refused(f"an answer that can't be read: {e}"))
        return True
    client.note(hid)
    client.keep_told(name, HOUSES[faction].index(house) if house in HOUSES[faction] else None)
    return True


def report(client, faction):
    for name, (place, kind) in client.unreported().items():
        hid = f"report-{name}"
        c = tuple(name.split("|"))
        kind = kind if kind in HOUSES else faction
        if kind not in HOUSES or len(c) != 3 or c[0] not in REGIONS or c[1] not in RULESETS or not client.due(hid):
            continue
        try:
            client.realm_house(REGIONS[c[0]], RULESETS[c[1]], name, kind, HOUSES[kind][place])
        except Refused as e:
            client.note(hid, refused=e)
            continue
        except (ValueError, KeyError, TypeError, AttributeError, IndexError) as e:
            client.note(hid, refused=Refused(f"an answer that can't be read: {e}"))
            continue
        client.note(hid)
        client.keep_reported(name, place)



def match_candidates(region):
    regions = [region] if region in REGIONS.values() else sorted(REGIONS.values())
    return [(r, rs, place) for r in regions for rs in sorted(RULESETS.values()) for place in range(len(HOUSES["Horde"]))]


def learn_number(client, realm, faction):
    number = realm_stand_in(realm)
    kept = client.number(number) if number else {}
    sample = kept.get("sample")
    if not sample or kept.get("tried") == sample["at"] or (realm_house(number) or {}).get("how") == "matched":
        return None
    kind = sample.get("kind") if sample.get("kind") in HOUSES else faction
    if kind not in HOUSES or not client.due(f"match-#{number}"):
        return None
    mine, sets = {tuple(t) for t in sample["listings"]}, {}
    for k, (region, ruleset, place) in enumerate(match_candidates(sample.get("region"))):
        if k:
            client.sleep(MATCH_GAP)
        try:
            sets[(region, ruleset, place)] = mine & answer_listings(
                client.ask(region, ruleset, HOUSES[kind][place], fresh=True))
        except Refused as e:
            if e.status in (400, 404):
                sets[(region, ruleset, place)] = set()
                continue
            client.note(f"match-#{number}", refused=e)
            return None
        except (ValueError, KeyError, TypeError, AttributeError, EOFError) as e:
            client.note(f"match-#{number}", refused=Refused(f"an answer that can't be read: {e}"))
            return None
    client.note(f"match-#{number}")
    best, alone = match(mine, sets)
    client.keep_number(number, tried=sample["at"], alone={"|".join(map(str, p)): n for p, n in alone.items() if n})
    if best is None:
        return None
    learn_realm_house(number, best[0], best[1], best[2], "matched")
    client.keep_number(number, matched=list(best), kind=kind, reported=None)
    return best


def ask_number(client, realm, faction):
    number = realm_stand_in(realm)
    if number is None or faction not in HOUSES or (realm_house(number) or {}).get("how") == "matched":
        return False
    hid = f"told-#{number}"
    if not client.due(hid):
        return False
    try:
        told = client.number_house(number, faction)
    except Refused as e:
        client.note(hid, refused=e)
        return True
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        client.note(hid, refused=Refused(f"an answer that can't be read: {e}"))
        return True
    client.note(hid)
    if told is not None and told[1] in RULESET_TYPES and told[2] in HOUSES[faction]:
        learn_realm_house(number, told[0], told[1], HOUSES[faction].index(told[2]), "told")
    elif told is None:
        forget_realm_house(number, "told")
    return True


def report_numbers(client, sides):
    for number, kept in list((client.data.get("numbers") or {}).items()):
        got = realm_house(number)
        if not kept.get("matched") or kept.get("reported") == kept["matched"] or not got or got["how"] != "matched":
            continue
        kind = kept.get("kind") if kept.get("kind") in HOUSES else None
        hid = f"report-#{number}"
        if kind is None or not client.due(hid):
            continue
        where = (got["region"], got["ruleset"], HOUSES[kind][got["place"]])
        sample = {tuple(t) for t in (kept.get("sample") or {}).get("listings") or ()}
        try:
            client.number_house(number, kind, where, sample)
        except Refused as e:
            client.note(hid, refused=e)
            if e.status == 400:
                client.keep_number(number, reported=kept["matched"], refused=str(e))
            continue
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            client.note(hid, refused=Refused(f"an answer that can't be read: {e}"))
            continue
        client.note(hid)
        client.keep_number(number, reported=kept["matched"], refused=None)
    for realm, faction, number in sorted(sides or ()):
        if realm_stand_in(realm) is not None or not number:
            continue
        where = house_of(realm, faction, client.learned())
        hid = f"named-#{number}"
        if where is None or client.number(number).get("named") == list(where) or not client.due(hid):
            continue
        try:
            client.number_house(number, faction, where)
        except Refused as e:
            client.note(hid, refused=e)
            continue
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            client.note(hid, refused=Refused(f"an answer that can't be read: {e}"))
            continue
        client.note(hid)
        client.keep_number(number, named=list(where))



def wanted(hub):
    c = hub.characters.last() or {}
    if not c.get("realm") or not c.get("faction"):
        return None
    return house_key(c["realm"], c["faction"]), c["realm"], c["faction"]


def look(hub, client, settings=None):
    hub.auction.expire_served()
    got = wanted(hub)
    if not got or not asks_on(settings):
        return None
    realm, faction = got[1], got[2]
    numbered = realm_stand_in(realm) is not None
    if numbered:
        learn_number(client, realm, faction)
    elif house_of(realm, faction, client.learned()) is None:
        learn(hub, client, realm, faction)
    report(client, faction)
    report_numbers(client, hub.characters.sides())
    where = house_of(realm, faction, client.learned())
    if where is None:
        asked = ask_number(client, realm, faction) if numbered else ask_told(client, realm, faction)
        where = house_of(realm, faction, client.places())
        if where is None and asked:
            hub.publish(auction=hub.auction.brief())
    if where is None:
        return None
    was = client.status(house_id(*where)).get("error")
    answer = client.fetch(*where)
    if answer is not None:
        hub.auction.take_served(realm, faction, answer)
    elif client.status(house_id(*where)).get("error") != was:
        hub.publish(auction=hub.auction.brief())
    return answer


def watch(hub, client, stop=None, every=LOOK_EVERY):
    while not (stop and stop.is_set()):
        try:
            look(hub, client)
        except Exception:
            log_error("asking the prices service")
        if stop:
            stop.wait(every)
        else:
            time.sleep(every)


def brief(hub, client, settings=None):
    got = wanted(hub)
    where = house_of(got[1], got[2], client.places()) if got else None
    out = {"on": asks_on(settings), "house": got[0] if got else None, "known": where is not None}
    if where is not None:
        out.update(client.status(house_id(*where)))
    elif got and realm_stand_in(got[1]) is not None:
        number = realm_stand_in(got[1])
        kept = client.number(number)
        sample = kept.get("sample")
        out["why"] = ("unsure" if sample and kept.get("tried") == sample.get("at") else "matching" if sample
                      else "open" if client.status(f"told-#{number}").get("asked") else "asking")
    elif got:
        c = side_ok(got[1], got[2])
        name = cluster_name(c) if c else None
        out["why"] = ("name" if c is None else "unclear" if client.tried(name)
                      else "scan" if client.status(f"told-{name}").get("asked") else "asking")
    out.setdefault("credit", CREDIT)
    return out


def _refused(status, got, raw):
    if status != 200:
        what = _error(raw)
        raise Refused(f"{status} {what}".strip(), _retry(got),
                      forget=status == 403 or (status == 401 and what != "time out of range"), status=status)


def _error(raw):
    try:
        return str(json.loads(raw).get("error") or "")
    except (ValueError, AttributeError):
        return ""


def _retry(headers):
    try:
        return max(1, int(headers.get("Retry-After")))
    except (AttributeError, TypeError, ValueError):
        return None


def asks_on(path=None):
    return pagesettings.load(path).get(SETTING, True) is not False
