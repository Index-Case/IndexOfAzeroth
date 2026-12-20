// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
"use strict";

const AHEAD_POLL = 5000;
const waysAhead = { said: undefined, timer: 0, reading: false };

function readAhead() {
  waysAhead.timer = 0;
  if (app.drawer !== "link") return;
  waysAhead.reading = true;
  getJson("/api/ahead", { key: null, quiet: true }).then((s) => {
    waysAhead.said = s || null;
    if (app.drawer === "link") renderDrawer();
  }, () => {}).then(() => {
    waysAhead.reading = false;
    if (app.drawer === "link") waysAhead.timer = setTimeout(readAhead, AHEAD_POLL);
  });
}

function followAhead() {
  if (!waysAhead.timer && !waysAhead.reading) readAhead();
}

function aheadSection() {
  followAhead();
  return `<h3>${esc(word("page.ahead.heading"))}</h3><p class="muted">${esc(word("page.ahead.about"))}</p>`
    + `${aheadFigures(waysAhead.said)}${aheadBoxes()}`;
}

function aheadFigures(s) {
  if (s === undefined) return "";
  if (!s) return `<p>${esc(word("page.ahead.none"))}</p>`;
  const a = s.askings || {}, held = s.heldBy && (s.heldBy === "memory" ? "page.ahead.held.memory" : "page.ahead.held.queue");
  const on = s.on ? word("page.ahead.now.value", { epic: epicTitle({ key: s.on.key, name: s.on.name }), level: s.on.level })
    : a.left ? word("page.ahead.now.none") : word("page.ahead.now.finished");
  const row = (label, value) => `<tr><th>${esc(word(label))}</th><td>${esc(value)}</td></tr>`;
  return `<table class="facts">${row("page.ahead.done", num(a.done || 0))}${row("page.ahead.left", num(a.left || 0))}`
    + `${row("page.ahead.kept", num(s.ways?.kept || 0))}${row("page.ahead.now", on)}`
    + `${held ? row("page.ahead.held", word(held)) : ""}</table>`;
}
on("statusData", aheadSection);

const FOUND_POLL = 500;
const FOUND_STAY = 20000;
const FOUND_KEEP = 400;
const AHEAD_WAYS_ALPHA = 0.75;
const AHEAD_TINT = "ahead-ways";
const aheadFound = { on: false, n: 0, drawn: freshPlanWays("ahead"), timer: 0, reading: false };

function readFound() {
  aheadFound.timer = 0;
  if (!aheadFound.on) return;
  aheadFound.reading = true;
  getJson(`/api/ahead/found?from=${aheadFound.n}`, { key: null, quiet: true }).then((p) => {
    if (!p || !aheadFound.on) return;
    if (p.n < aheadFound.n) aheadFound.n = 0;
    const now = performance.now(), ways = p.ways.filter((w) => w.n > aheadFound.n && w.way.length > 1)
      .map((w) => ({ i: w.i, at: w.way.at(-1), way: w.way, came: now }));
    aheadFound.n = p.n;
    addPlanWays(aheadFound.drawn, ways, now);
    letGoFound();
  }, () => {}).then(() => {
    aheadFound.reading = false;
    if (aheadFound.on) aheadFound.timer = setTimeout(readFound, FOUND_POLL);
  });
}

function letGoFound() {
  const d = aheadFound.drawn, over = d.list.length - FOUND_KEEP;
  if (over <= 0) return;
  d.list.splice(0, over);
  d.grow = { ...d.grow, from: Math.max(0, d.grow.from - over) };
}

function foundStrength(x, now) {
  const since = now - x.came - FOUND_STAY;
  return lessMotion() ? (since < 0 ? 1 : 0) : clamp01(1 - since / PLAN_WAYS_FADE);
}

function animateWaysAhead(now) {
  const d = aheadFound.drawn;
  if (!d.list.length) return false;
  if (d.list.every((x) => foundStrength(x, now) === 0)) {
    Object.assign(d, freshPlanWays("ahead"));
    return false;
  }
  return true;
}
on("animate", animateWaysAhead);

function aheadNow(onNow) {
  aheadFound.on = !!onNow;
  if (aheadFound.on) {
    if (!aheadFound.timer && !aheadFound.reading) readFound();
  } else {
    clearTimeout(aheadFound.timer);
    aheadFound.timer = 0;
    Object.assign(aheadFound.drawn, freshPlanWays("ahead"));
  }
  redraw();
  if (app.drawer === "link") renderDrawer();
}
options.hooks.aheadnow = { shown: () => false, changed: aheadNow };

const TILES_POLL = 3000;
const TILES_MOST = 36;
const TILES_HELD = 64;
const ALL_WAYS_ALPHA = 0.35;
const aheadAll = { on: false, inst: null, keys: [], far: false, asked: "", held: new Map(), timer: 0, reading: false };

function readTiles() {
  aheadAll.timer = 0;
  if (!aheadAll.on) return;
  const inst = aheadAll.inst, keys = aheadAll.keys, view = `${inst} ${keys.join(",")}`;
  aheadAll.asked = view;
  if (!keys.length) return;
  aheadAll.reading = true;
  getJson(`/api/ahead/tiles?i=${inst}&t=${keys.join(",")}`, { key: null, quiet: true }).then((p) => {
    if (!p || !aheadAll.on) return null;
    return Promise.all(Object.entries(p.tiles || {}).filter(([key, v]) => v != null && aheadAll.held.get(`${inst} ${key}`)?.v !== v)
      .map(([key, v]) => getJson(`/api/ahead/tile?i=${inst}&t=${key}&v=${v}`, { key: null, quiet: true }).then((d) => {
        if (d) holdTile(`${inst} ${key}`, { v, d });
      }, () => {})));
  }, () => {}).then(() => {
    aheadAll.reading = false;
    if (!aheadAll.on) return;
    redraw();
    aheadAll.timer = setTimeout(readTiles, aheadAll.asked === `${aheadAll.inst} ${aheadAll.keys.join(",")}` ? TILES_POLL : 0);
  });
}

function holdTile(key, tile) {
  aheadAll.held.delete(key);
  aheadAll.held.set(key, tile);
  while (aheadAll.held.size > TILES_HELD) aheadAll.held.delete(aheadAll.held.keys().next().value);
}

function tilesInView(size, scale) {
  const info = app.maps?.[app.displayMap], keys = [];
  let far = false;
  if (info?.world && !app.dungeon) {
    const [c0, c1, r0, r1] = screenTiles(info, size, scale);
    far = (c1 - c0 + 1) * (r1 - r0 + 1) > TILES_MOST;
    if (!far) for (let r = r0; r <= r1; r++) for (let c = c0; c <= c1; c++) keys.push(`${r}_${c}`);
  }
  const inst = info?.instance ?? null, view = `${inst} ${keys.join(",")}`;
  if (far !== aheadAll.far) {
    aheadAll.far = far;
    if (app.drawer === "link") renderDrawer();
  }
  Object.assign(aheadAll, { inst, keys });
  if (view !== aheadAll.asked && !aheadAll.reading) {
    clearTimeout(aheadAll.timer);
    aheadAll.timer = setTimeout(readTiles, 0);
  }
}

const allPicture = { canvas: null, g: null, key: "" };

function drawAllWays(size, scale) {
  tilesInView(size, scale);
  const tiles = aheadAll.keys.map((key) => [key, aheadAll.held.get(`${aheadAll.inst} ${key}`)]).filter(([, t]) => t?.d?.s?.length);
  if (!tiles.length) return;
  const [n0, w0] = tiles[0][1].d.o, D = 1000;
  const a = worldOnScreen(aheadAll.inst, n0, w0, size, scale), bn = worldOnScreen(aheadAll.inst, n0 + D, w0, size, scale),
    bw = worldOnScreen(aheadAll.inst, n0, w0 + D, size, scale);
  if (!a || !bn || !bw) return;
  const w = Math.round(W * dpr), h = Math.round(H * dpr);
  const key = `${aheadAll.inst} ${w} ${h} ${dpr} ${a} ${bn} ${bw} ${tiles.map(([k, t]) => `${k}:${t.v}`)}`;
  if (key !== allPicture.key) {
    allPicture.key = key;
    paintAllWays(tiles.map(([, t]) => t.d), a, bn, bw, D, w, h);
  }
  ctx.drawImage(allPicture.canvas, 0, 0, W, H);
}

function paintAllWays(tiles, a, bn, bw, D, w, h) {
  if (!allPicture.canvas) {
    allPicture.canvas = document.createElement("canvas");
    allPicture.g = allPicture.canvas.getContext("2d");
  }
  const c = allPicture.canvas, pic = allPicture.g;
  if (c.width !== w || c.height !== h) { c.width = w; c.height = h; }
  pic.setTransform(1, 0, 0, 1, 0, 0);
  pic.clearRect(0, 0, w, h);
  pic.setTransform(dpr, 0, 0, dpr, 0, 0);
  const [n0, w0] = tiles[0].o;
  const nx = (bn[0] - a[0]) / D, ny = (bn[1] - a[1]) / D, wx = (bw[0] - a[0]) / D, wy = (bw[1] - a[1]) / D;
  pic.lineWidth = 1;
  pic.strokeStyle = tint(AHEAD_TINT, ALL_WAYS_ALPHA);
  pic.beginPath();
  for (const t of tiles) {
    const dn = t.o[0] - n0, dw = t.o[1] - w0, g = t.g, s = t.s;
    for (let k = 0; k + 3 < s.length; k += 4) {
      const n1 = dn - s[k] * g, w1 = dw - s[k + 1] * g, n2 = dn - s[k + 2] * g, w2 = dw - s[k + 3] * g;
      pic.moveTo(a[0] + n1 * nx + w1 * wx, a[1] + n1 * ny + w1 * wy);
      pic.lineTo(a[0] + n2 * nx + w2 * wx, a[1] + n2 * ny + w2 * wy);
    }
  }
  pic.stroke();
}

function aheadAllOn(onNow) {
  aheadAll.on = !!onNow;
  clearTimeout(aheadAll.timer);
  Object.assign(aheadAll, { timer: 0, asked: "", far: false });
  if (!aheadAll.on) {
    aheadAll.held.clear();
    if (allPicture.canvas) allPicture.canvas.width = allPicture.canvas.height = 0;
    allPicture.key = "";
  }
  redraw();
  if (app.drawer === "link") renderDrawer();
}
options.hooks.aheadall = { shown: () => false, changed: aheadAllOn };

function drawWaysAhead(size, scale) {
  if (aheadAll.on) drawAllWays(size, scale);
  const d = aheadFound.drawn;
  if (!aheadFound.on || !d.list.length) return;
  const now = performance.now();
  drawPlanWays(d.list.map((x) => ({ ...x, a: foundStrength(x, now) })), size, scale, AHEAD_WAYS_ALPHA, planWaysDrawn(d, now),
    AHEAD_TINT);
}

function aheadBoxes() {
  const box = (id, name) => `<tr><th><label><input type="checkbox" data-ahead="${id}"${options.get(id) ? " checked" : ""}> `
    + `${esc(word(name))}</label></th><td>${esc(word(`${name}.text`))}</td></tr>`;
  return `<table class="facts">${box("aheadnow", "page.ahead.box.now")}${box("aheadall", "page.ahead.box.all")}</table>`
    + `${aheadAll.on && aheadAll.far ? `<p class="muted">${esc(word("page.ahead.all.zoom"))}</p>` : ""}`;
}

function aheadSwitched(e) {
  const id = e.target.dataset?.ahead;
  if (id) options.set(id, e.target.checked);
}
$("drawer").addEventListener("change", aheadSwitched);

if (typeof module === "object") {
  module.exports = { AHEAD_POLL, waysAhead, readAhead, followAhead, aheadSection, FOUND_POLL, FOUND_STAY, FOUND_KEEP,
    AHEAD_WAYS_ALPHA, AHEAD_TINT, aheadFound, readFound, foundStrength, animateWaysAhead, aheadNow, drawWaysAhead,
    aheadBoxes, aheadSwitched, TILES_POLL, TILES_MOST, TILES_HELD, ALL_WAYS_ALPHA, aheadAll, readTiles, holdTile, tilesInView,
    allPicture, drawAllWays, paintAllWays, aheadAllOn };
}
