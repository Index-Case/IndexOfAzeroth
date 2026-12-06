// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
"use strict";

const CHAT_MAX = 255;
const B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";

function packPoint(fx, fy) {
  const q = (f) => Math.max(0, Math.min(32767, Math.round(f * 32767)));
  let v = q(fx) * 32768 + q(fy), s = "";
  for (let i = 0; i < 5; i++) { s = B64[v % 64] + s; v = Math.floor(v / 64); }
  return s;
}

const WAY_STEP = 2;
function wayCodes(pts, near, far) {
  let cn = 0, cw = 0, first = true;
  for (const p of pts) {
    if (!first) {
      const dn = Math.round((p[0] - cn) / WAY_STEP), dw = Math.round((p[1] - cw) / WAY_STEP);
      if (dn >= -32 && dn <= 30 && dw >= -32 && dw <= 31) {
        near(dn, dw);
        cn += dn * WAY_STEP; cw += dw * WAY_STEP;
        continue;
      }
    }
    far(p, first);
    cn = p[0]; cw = p[1]; first = false;
  }
}
function packWay(cont, pts) {
  let out = "^";
  wayCodes(pts, (dn, dw) => { out += B64[dn + 32] + B64[dw + 32]; }, (p, first) => { out += (first ? "" : "_") + packPoint(...onMap(cont, p)); });
  return out;
}
function packedLength(pts) {
  let n = 1;
  wayCodes(pts, () => { n += 2; }, (p, first) => { n += first ? 5 : 6; });
  return n;
}

const RISE_REACH = 60, RISE_LEAST = 4;
function riseFrom(pts, top, all = false) {
  const end = pts[pts.length - 1];
  top ??= end?.[2];
  if (top == null || !end) return null;
  let from = -1, any = false;
  for (let i = 0; i < pts.length; i++) {
    if (from < 0 && Math.hypot(pts[i][0] - end[0], pts[i][1] - end[1]) <= RISE_REACH) from = i;
    if (from >= 0 && Math.abs(pts[i][2] == null ? 0 : top - pts[i][2]) >= RISE_LEAST) any = true;
  }
  return any || all ? { from, top } : null;
}
const UNDER_MARK = "*", HEIGHT_MARK = ":";
function heightLetters(z) {
  let v = Math.max(0, Math.min(262143, Math.round((z + 4096) * 8))), s = "";
  for (let i = 0; i < 3; i++) { s = B64[v % 64] + s; v = Math.floor(v / 64); }
  return s;
}
const RISE_STEP = 2;
const riseValue = (z, top) => Math.max(0, Math.min(63, Math.round((z == null ? 0 : top - z) / RISE_STEP) + 32));
const COVER_MARK = ".", RUN_MOST = 63;
function coverRuns(pts) {
  const runs = [];
  let inside = false, n = 0;
  const close = () => {
    while (n > RUN_MOST) { runs.push(RUN_MOST, 0); n -= RUN_MOST; }
    runs.push(n);
  };
  for (const p of pts) {
    if (!!p[3] !== inside) { close(); inside = !inside; n = 0; }
    n++;
  }
  if (inside) close();
  return runs.length ? COVER_MARK + runs.map((v) => B64[v]).join("") : "";
}
function riseToken(pts, top, { under = false, height = null, cover = false } = {}) {
  const said = height != null, r = riseFrom(pts, said ? height : top, said);
  const mark = (under ? UNDER_MARK : "") + (said ? HEIGHT_MARK + heightLetters(height) : "");
  const runs = (cover ? coverRuns(pts) : "") + fallText(pts);
  if (!r) return (mark || runs) && `!${mark}${runs}`;
  return "!" + mark + pts.slice(r.from).map((p) => B64[riseValue(p[2], r.top)]).join("") + runs;
}
const riseLength = (pts, top, { under = false, height = null, cover = false } = {}) => {
  const said = height != null, r = riseFrom(pts, said ? height : top, said);
  const mark = (under ? UNDER_MARK.length : 0) + (said ? HEIGHT_MARK.length + 3 : 0) + (cover ? coverRuns(pts).length : 0)
    + fallText(pts).length;
  return r ? 1 + mark + pts.length - r.from : mark && 1 + mark;
};
const coverToken = (pts) => { const runs = coverRuns(pts) + fallText(pts); return runs && `!${runs}`; };


const FALL_MARK = "/";
const FALL_LETTERS = { guard: "g", safe: "s", hurt: "h", dare: "h" };
const FALL_SPELLED = new Set(["g", "s"]);
const heldBend = (p) => !!(p?.fall || p?.foot);
function fallsOn(way, start = null) {
  const at = new Map();
  for (const f of way?.falls || []) {
    if (!FALL_LETTERS[f.kind] || f.yards == null) continue;
    const top = f.top < 0 ? start : way.points?.[f.top], end = way.points?.[f.end];
    if (end && !at.has(end)) at.set(end, null);
    if (top) at.set(top, f);
  }
  return at;
}
function fallCopy(falls, p, q) {
  if (falls.has(p)) {
    const f = falls.get(p);
    if (f) q.fall = f; else q.foot = true;
  }
  return q;
}
function fallText(pts) {
  let out = "";
  pts.forEach((p, i) => {
    const kind = FALL_LETTERS[p?.fall?.kind];
    if (!kind) return;
    const n = (v, most) => Math.max(0, Math.min(most, Math.round(Number(v) || 0)));
    out += kind + b64Letters(n(i + 1, 4095), 2) + b64Letters(n(p.fall.yards, 4095), 2) + b64Letters(n(p.fall.health, 4095), 2)
      + (FALL_SPELLED.has(kind) ? b64Letters(n(p.fall.spell, 64 ** 4 - 1), 4) : "");
  });
  return out && FALL_MARK + out;
}
const fallToken = (pts) => { const t = fallText(pts); return t && `!${t}`; };


const RISE_SHOW = 40, ON_WAY = 12, WAY_BACK = 20, WAY_AHEAD = 45;
function wayRises(pts, top) {
  const r = riseFrom(pts, top);
  if (!r) return null;
  return pts.map((p, i) => [p[0], p[1], i >= r.from ? (riseValue(p[2], r.top) - 32) * RISE_STEP : null]);
}
function onStretch(a, b, px, py) {
  const dn = b[0] - a[0], dw = b[1] - a[1], len2 = dn * dn + dw * dw;
  const t = len2 > 0 ? Math.max(0, Math.min(1, ((px - a[0]) * dn + (py - a[1]) * dw) / len2)) : 0;
  return { t, d: Math.hypot(a[0] + dn * t - px, a[1] + dw * t - py), len2 };
}
function heightAlong(pts, px, py, state) {
  if (pts.length < 2) return null;
  const along = [0];
  for (let i = 1; i < pts.length; i++) {
    const a = pts[i - 1], b = pts[i], rise = a[2] != null && b[2] != null ? b[2] - a[2] : 0;
    along[i] = along[i - 1] + Math.hypot(b[0] - a[0], b[1] - a[1], rise);
  }
  const was = state.along ?? 0;
  const best = (lo, hi) => {
    let hit = null;
    for (let i = 0; i < pts.length - 1; i++) {
      if (along[i + 1] < lo || along[i] > hi) continue;
      const a = pts[i], b = pts[i + 1], { t, d } = onStretch(a, b, px, py);
      const at = along[i] + t * (along[i + 1] - along[i]), score = d + Math.abs(at - was) * 0.1;
      if (d <= ON_WAY && (!hit || score < hit.score)) {
        hit = { score, at, h: a[2] != null && b[2] != null ? a[2] + t * (b[2] - a[2]) : a[2] ?? b[2] };
      }
    }
    return hit;
  };
  const hit = best(was - WAY_BACK, was + WAY_AHEAD) || best(-Infinity, Infinity);
  if (!hit) return null;
  state.along = hit.at;
  return hit.h;
}
function riseHere(pts, leg, px, py) {
  const a = pts[leg - 1], b = pts[leg];
  if (b?.[2] == null) return null;
  if (a?.[2] == null) return b[2];
  const { t, len2 } = onStretch(a, b, px, py);
  return a[2] + (b[2] - a[2]) * (len2 > 0 ? t : 1);
}
function riseWords(rise, yards) {
  if (rise == null || yards > RISE_SHOW || Math.abs(rise) < RISE_LEAST) return null;
  return rise > 0 ? word("both.rise.above") : word("both.rise.below");
}
function heightWords(pts, top, [px, py], yards, state) {
  if (yards > RISE_SHOW) return null;
  const way = wayRises(pts, top);
  if (!way) return null;
  return riseWords(heightAlong(way, px, py, state) ?? riseHere(way, stretchOf(way, [px, py]), px, py), yards);
}

const stepHeight = (pts, ground, [px, py], state) => heightAlong(pts, px, py, state) ?? groundHeight(ground, px, py);
function groundHeight(g, px, py) {
  if (!g || !Array.isArray(g.h) || !g.c || !g.s) return null;
  const rows = Math.floor(g.h.length / g.c), fi = (g.n - px) / g.s, fj = (g.w - py) / g.s;
  const i0 = Math.floor(fi), j0 = Math.floor(fj);
  if (i0 < 0 || j0 < 0 || i0 + 1 >= rows || j0 + 1 >= g.c) return null;
  const at = (i, j) => { const v = g.h[i * g.c + j]; return typeof v === "number" ? v : null; };
  const a = at(i0, j0), b = at(i0, j0 + 1), c = at(i0 + 1, j0), d = at(i0 + 1, j0 + 1);
  if (a == null || b == null || c == null || d == null) return a ?? b ?? c ?? d;
  const u = fi - i0, v = fj - j0;
  return a * (1 - u) * (1 - v) + b * (1 - u) * v + c * u * (1 - v) + d * u * v;
}

const RIDE_CODES = { boat: "B", zeppelin: "Z", airship: "A", tram: "T", flight: "F" };
function rideWords(leg) {
  if (leg.kind === "door" || leg.kind === "teleport") return { code: "D", text: leg.name };
  if (leg.kind === "hearth") return { code: "H", text: leg.name.replace(/^Hearthstone to /, "") };
  return { code: RIDE_CODES[leg.vehicle] || "B", text: leg.name.replace(/^.*? to /, "") };
}

const BEND_TOLERANCE = 3;
function bendShift(a, b, c) {
  if (a[2] == null || b[2] == null || c[2] == null) return stretchYards(b, a, c);
  const d = [c[0] - a[0], c[1] - a[1], c[2] - a[2]], len = d[0] ** 2 + d[1] ** 2 + d[2] ** 2;
  const u = len ? Math.max(0, Math.min(1, ((b[0] - a[0]) * d[0] + (b[1] - a[1]) * d[1] + (b[2] - a[2]) * d[2]) / len)) : 0;
  return Math.hypot(b[0] - a[0] - u * d[0], b[1] - a[1] - u * d[1], b[2] - a[2] - u * d[2]);
}

function leastBend(pts, { from = 1, to = pts.length - 2, kept = null, ring = false, before = null, within = null, whole = null, at = null,
                          far = false } = {}) {
  const n = pts.length;
  to = Math.min(to, ring ? n - 1 : n - 2);
  if (far) {
    while (to >= from && kept?.(to)) to--;
    if (to < from) return -1;
    let k = to;
    while (k > from && !kept?.(k - 1)) k--;
    from = k;
  }
  const shift = (a, b, c) => {
    const ia = at?.get(a), ic = at?.get(c);
    if (ia == null || ic == null) return bendShift(a, b, c);
    let most = 0;
    for (let k = (ia + 1) % whole.length; k !== ic; k = (k + 1) % whole.length) most = Math.max(most, bendShift(a, whole[k], c));
    return most;
  };
  let drop = -1, least = Infinity;
  for (let i = from; i <= to; i++) {
    if (kept?.(i) || heldBend(pts[i])) continue;
    const a = ring ? pts[(i - 1 + n) % n] : pts[i - 1] || before || pts[i], b = pts[i], c = ring ? pts[(i + 1) % n] : pts[i + 1];
    const cost = within != null ? shift(a, b, c) : Math.abs((b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1]));
    if (cost < least && (within == null || cost < within)) { least = cost; drop = i; }
  }
  return drop;
}

function trimToFit(pts, fits, bends = {}) {
  const whole = pts.slice(), at = new Map(whole.map((p, i) => [p, i]));
  for (let drop; (drop = leastBend(pts, { ...bends, far: false, within: BEND_TOLERANCE, whole, at })) >= 0;) pts.splice(drop, 1);
  while (!fits()) {
    const drop = leastBend(pts, bends);
    if (drop < 0) return false;
    pts.splice(drop, 1);
  }
  return true;
}


const CAREFUL_MOST = 2;
const CAREFUL_BENDS = 12;
const ELITE_WORDS = /\((?:level [^ )]+ )?(?:rare )?elite[,)]/;

function stretchYards(p, a, b) {
  const dn = b[0] - a[0], dw = b[1] - a[1], len = dn * dn + dw * dw;
  const u = len ? Math.max(0, Math.min(1, ((p[0] - a[0]) * dn + (p[1] - a[1]) * dw) / len)) : 0;
  return Math.hypot(p[0] - a[0] - u * dn, p[1] - a[1] - u * dw);
}
function stretchOf(pts, p) {
  let best = 0, least = Infinity;
  for (let i = 1; i < pts.length; i++) {
    const d = stretchYards(p, pts[i - 1], pts[i]);
    if (d < least) { least = d; best = i; }
  }
  return best;
}
function wayNotes(way, from = 0) {
  const out = [];
  (way?.danger || []).forEach((span, k) => {
    if (from > 0 && stretchOf(way.points || [], span[span.length - 1]) < from) return;
    out.push(...(way.dangerNotes?.[k] || []));
  });
  return out;
}
function carefulPick(notes) {
  const once = [...new Set(notes)], elite = once.filter((n) => ELITE_WORDS.test(n));
  return [...elite, ...once.filter((n) => !elite.includes(n))].slice(0, CAREFUL_MOST);
}
function carefulForms(notes) {
  const forms = notes.map((_, k) => notes.slice(0, notes.length - k));
  const first = notes[0] || "", cut = first.indexOf("): ");
  if (cut >= 0) forms.push([first.slice(0, cut + 1)]);
  forms.push([]);
  return forms;
}
const carefulText = (notes) => notes.map((n) => n.replace(/;/g, ",").replace(/[~=|\x00-\x1f\x7f]/g, "").trim().replace(/\s+/g, "_"))
  .filter(Boolean).join(";");
function carefulToken(notes, lead = " ?") {
  const text = carefulText(notes);
  return text ? lead + text : "";
}
const carefulLength = (notes) => carefulToken(notes).length;


const TRADE_LEAD = "/ioa t ", TRADE_LETTER = "A", TRADE_CHECK_LETTER = "B", TRADE_HOURS_LETTER = "C",
  TRADE_SUFFIX_LETTER = "D";
const TRADE_HEAD = TRADE_LEAD.length + 1 + 2 + 2, TRADE_CHECK_HEAD = TRADE_HEAD + 5;
const TRADE_ACTS = { buy: "b", post: "p", cancel: "c", vendor: "v" };
const TRADE_ID_SHORT = 64 ** 3 - 1, TRADE_ID_MOST = 64 ** 4 - 1, TRADE_UNITS_MOST = 64 ** 2 - 1, TRADE_PRICE_MOST = 64 ** 5 - 1;
const TRADE_HOURS_MOST = 64 ** 5 - 1;
const TRADE_SUFFIX_MARK = ":", TRADE_SUFFIX_LETTERS = 3, TRADE_SUFFIX_MOST = 64 ** 3 - 1;
const TRADE_DURATIONS = [1, 2, 3];
const TRADE_PARTS_MOST = 63;
function b64Letters(v, n) {
  let s = "";
  for (let i = 0; i < n; i++) { s = B64[v % 64] + s; v = Math.floor(v / 64); }
  return s;
}
function tradeEntry(p, check = false) {
  const lead = TRADE_ACTS[p?.act], units = Number(p?.units);
  const key = String(p?.item ?? "").split(":"), item = Number(key[0]);
  const suffix = key.length === 2 ? Number(key[1]) : null;
  const price = p?.act === "buy" ? Math.floor(Number(p?.price)) : Math.round(Number(p?.price));
  const hours = check && check !== true && check.hours;
  const bySuffix = !!(check && check !== true && check.suffix);
  if (!lead || key.length > 2 || !Number.isInteger(item) || item < 1 || item > TRADE_ID_MOST) return null;
  if (suffix != null && (!bySuffix || !Number.isInteger(suffix) || suffix < 1 || suffix > TRADE_SUFFIX_MOST)) return null;
  if (!Number.isInteger(units) || units < 1 || units > TRADE_UNITS_MOST) return null;
  if (!Number.isFinite(price) || price < 1 || price > TRADE_PRICE_MOST) return null;
  if (p.act === "post" && !TRADE_DURATIONS.includes(Number(p.duration))) return null;
  const short = item <= TRADE_ID_SHORT;
  return (short ? lead.toUpperCase() : lead) + b64Letters(item, short ? 3 : 4)
    + (suffix != null ? TRADE_SUFFIX_MARK + b64Letters(suffix, TRADE_SUFFIX_LETTERS) : "")
    + b64Letters(units, 2) + b64Letters(price, 5)
    + (p.act === "post" ? B64[Number(p.duration)] : "") + (check && p.act === "post" ? b64Letters(tradeFloor(p.floor), 5) : "")
    + (hours && p.act === "buy" ? b64Letters(tradeHours(p.hours), 5) : "");
}
function tradeFloor(floor) {
  const f = Math.ceil(Number(floor));
  return Number.isFinite(f) && f > 0 && f <= TRADE_PRICE_MOST ? f : 0;
}
function tradeHours(hours) {
  const h = Math.round(Number(hours));
  return Number.isFinite(h) && h > 0 && h <= TRADE_HOURS_MOST ? h : 0;
}
function tradeStamp(entries) {
  let h = 0;
  for (const ch of entries.join("")) h = (h * 31 + ch.charCodeAt(0)) % 4096;
  return b64Letters(h, 2);
}
function tradeLines(picks, check = null) {
  const hours = !!(check && check !== true && check.hours);
  const entries = (picks || []).map((p) => tradeEntry(p, check)), good = entries.filter(Boolean);
  const room = CHAT_MAX - (check ? TRADE_CHECK_HEAD : TRADE_HEAD), parts = [];
  for (const e of good) {
    const last = parts[parts.length - 1];
    if (last && last.join("").length + e.length <= room) last.push(e);
    else parts.push([e]);
  }
  const stamp = tradeStamp(good), kept = parts.slice(0, TRADE_PARTS_MOST);
  const minutes = Math.floor(Number(check?.scanned) / 60);
  const head = !check ? TRADE_LETTER : check.suffix ? TRADE_SUFFIX_LETTER : hours ? TRADE_HOURS_LETTER : TRADE_CHECK_LETTER;
  const scanned = !check ? "" : b64Letters(Number.isFinite(minutes) && minutes > 0 && minutes <= TRADE_PRICE_MOST ? minutes : 0, 5);
  return { lines: kept.map((p, i) => TRADE_LEAD + head + stamp + B64[i + 1] + B64[kept.length] + scanned + p.join("")),
           held: kept.map((p) => p.length), bad: entries.length - good.length,
           over: parts.slice(TRADE_PARTS_MOST).reduce((n, p) => n + p.length, 0) };
}

if (typeof module === "object") {
  module.exports = { CHAT_MAX, B64, packPoint, WAY_STEP, wayCodes, packWay, packedLength, RISE_REACH, RISE_LEAST, riseFrom,
                     UNDER_MARK, HEIGHT_MARK, heightLetters, RISE_STEP, riseValue, COVER_MARK, RUN_MOST, coverRuns, coverToken,
                     riseToken, riseLength, FALL_MARK, FALL_LETTERS, FALL_SPELLED, heldBend, fallsOn, fallCopy, fallText,
                     fallToken, RISE_SHOW, ON_WAY,
                     WAY_BACK, WAY_AHEAD, wayRises, onStretch, heightAlong, riseHere, riseWords, heightWords, stepHeight, groundHeight, RIDE_CODES,
                     rideWords, BEND_TOLERANCE, bendShift, leastBend, trimToFit,
                     CAREFUL_MOST, CAREFUL_BENDS, ELITE_WORDS, stretchYards, stretchOf, wayNotes, carefulPick, carefulForms,
                     carefulText, carefulToken, carefulLength,
                     TRADE_LEAD, TRADE_LETTER, TRADE_CHECK_LETTER, TRADE_HOURS_LETTER, TRADE_SUFFIX_LETTER, TRADE_HEAD,
                     TRADE_CHECK_HEAD, TRADE_ACTS, tradeFloor,
                     tradeHours, TRADE_ID_SHORT, TRADE_ID_MOST, TRADE_UNITS_MOST, TRADE_PRICE_MOST, TRADE_HOURS_MOST,
                     TRADE_SUFFIX_MARK, TRADE_SUFFIX_LETTERS, TRADE_SUFFIX_MOST, TRADE_DURATIONS,
                     TRADE_PARTS_MOST, b64Letters, tradeEntry, tradeStamp, tradeLines };
}
