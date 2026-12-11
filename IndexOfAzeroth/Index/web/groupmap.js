// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
"use strict";


const gm = { glide: new Map(), drawn: [], widths: new Map(), last: 0, trails: new Map(), bloods: new Map(), labels: [],
             corpses: [], caught: null };
const gmWord = (key, fill) => word(`page.group.${key}`, fill);
const GM_ARROW = 7;
const GM_SCALE = 2 / 3;
const GM_BLOOD_MOST = 200;
const GM_BANDS = 6;
const GM_TRAIL = 0.8;
const GM_CRUMBS = 150;
const GM_RING = 13;
const GM_CORPSE_HIT = 16;
const GM_SEE_THROUGH = 0.35;
const GM_SPIN = 9;
const GM_SPIN_TURNS = 1.2;

const gmShows = (what, m) => {
  const v = options.get(`group${what}`);
  return v === "all" || (v === "group" && !!m?.inGroup);
};
const GM_HIT = 12;
const GM_FONT = "600 12px 'Open Sans', Arial, sans-serif";
const GM_GLIDE_JUMP = 0.05;

const gmMembers = () => (groupNet.live?.state === "connected" ? groupNet.live.members || [] : []);
const gmColour = (m) => CLASS_COLORS[CLASS_NAMES[m.class]] || tint("class-other");

function gmPlace(m) {
  const p = m.place;
  if (!p) return null;
  if (p.inside != null) {
    const d = dungeon.byInstance[p.inside]?.[0], e = d?.entrances?.[0];
    return e && app.maps[e.map]?.world ? { map: e.map, x: e.x / 100, y: e.y / 100, facing: null, inside: d.name } : null;
  }
  return app.maps[p.map]?.world ? { map: p.map, x: p.x, y: p.y, facing: p.facing } : null;
}

function gmGlide(now) {
  const dt = gm.last ? Math.min(0.1, Math.max(0, (now - gm.last) / 1000)) : 0;
  gm.last = now;
  const k = 1 - Math.exp(-dt * (groupNet.live?.rate || 8)), seen = new Set();
  let moving = false;
  for (const m of gmMembers()) {
    const to = gmPlace(m);
    if (!to) continue;
    seen.add(m.id);
    const at = gm.glide.get(m.id);
    if (!at || at.map !== to.map || Math.hypot(to.x - at.x, to.y - at.y) > GM_GLIDE_JUMP) {
      gm.glide.set(m.id, { ...to });
      gmCrumb(m.id, to, now);
      continue;
    }
    at.x += (to.x - at.x) * k;
    at.y += (to.y - at.y) * k;
    at.facing = to.facing;
    at.inside = to.inside;
    if (Math.hypot(to.x - at.x, to.y - at.y) > 1e-6) moving = true;
    else Object.assign(at, to);
    gmCrumb(m.id, at, now);
  }
  for (const id of gm.glide.keys()) if (!seen.has(id)) gm.glide.delete(id);
  return moving;
}

function gmCrumb(id, at, now) {
  if (at.inside) return;
  let t = gm.trails.get(id);
  if (!t || t.map !== at.map) gm.trails.set(id, (t = { map: at.map, points: [], at: 0 }));
  if (!gm.bloods.get(id)?.blood.bleeding) t.at = crumb(t.points, t.at, at.x, at.y, now);
}

function gmBleed(b, p) {
  const info = app.maps[p.map], fed = `${p.map}|${p.x}|${p.y}|${p.health}|${p.fight}|${p.dead}|${p.ghost}`;
  if (b.fed === fed || !info?.world) return;
  b.fed = fed;
  const w = toWorld(info.world, p.x, p.y);
  b.blood.report({ health: p.health ?? null, flags: { combat: !!p.fight, dead: !!p.dead, ghost: !!p.ghost } },
                 { where: { inst: info.instance, n: w.n, w: w.w, floor: null } });
}

const gmNewBlood = () => ({ blood: new Blood({ from: blood, most: GM_BLOOD_MOST }), fed: "" });

function gmFeed() {
  const live = groupNet.live;
  if (live?.state !== "connected") {
    gm.trails.clear();
    gm.bloods.clear();
    gm.caught = null;
    return;
  }
  const key = `${live.server}|${live.you}`;
  if (gm.caught !== key) {
    gm.caught = key;
    getJson("/api/groupserver/tracks", { quiet: true })?.then((tracks) => { (tracks || []).forEach(gmTrack); redraw(); }, () => {});
  }
  const ids = new Set();
  for (const m of live.members) {
    ids.add(m.id);
    const p = m.place;
    if (p && p.inside == null) gmBleed(gm.bloods.get(m.id) || gm.bloods.set(m.id, gmNewBlood()).get(m.id), p);
  }
  for (const kept of [gm.bloods, gm.trails]) for (const id of [...kept.keys()]) if (!ids.has(id)) kept.delete(id);
}

function gmTrack(t) {
  if (!gmMembers().some((m) => m.id === t.id)) return;
  gm.trails.set(t.id, { map: t.m, at: 0, points: t.trail.map(([x, y]) => ({ x: x / 65535, y: y / 65535 })) });
  const b = gmNewBlood();
  gm.bloods.set(t.id, b);
  for (const [map, x, y, h, s] of t.blood) {
    gmBleed(b, { map, x: x / 65535, y: y / 65535, health: h < 0 ? null : h / 10, fight: !!(s & 1), dead: !!(s & 2), ghost: !!(s & 4) });
  }
}

function gmBloods() {
  const out = [];
  for (const m of gmMembers()) {
    const b = gm.bloods.get(m.id), map = gmShows("blood", m), pool = gmShows("corpses", m);
    if (b?.blood.trail.length && (map || pool)) out.push({ blood: b.blood, map, pool });
  }
  return out;
}

function gmCrumbs(size, scale) {
  for (const m of gmMembers()) {
    const t = gm.trails.get(m.id);
    if (t?.points.length && gmShows("trails", m) && app.maps[t.map]?.world) {
      const o = toScreen(0, 0, size, scale, t.map), a = toScreen(1, 0, size, scale, t.map), b = toScreen(0, 1, size, scale, t.map);
      const ax = a[0] - o[0], ay = a[1] - o[1], bx = b[0] - o[0], by = b[1] - o[1];
      drawCrumbs(t.points.slice(-GM_CRUMBS), (p) => [o[0] + ax * p.x + bx * p.y, o[1] + ay * p.x + by * p.y], GM_BANDS,
                 gmColour(m), GM_TRAIL);
    }
  }
}

function gmWidth(text) {
  let w = gm.widths.get(text);
  if (w === undefined) {
    if (gm.widths.size > 2000) gm.widths.clear();
    gm.widths.set(text, (w = ctx.measureText(text).width));
  }
  return w;
}

const gmTag = (m) => ({ busy: gmWord("busy"), away: gmWord("away"), notingame: gmWord("notingame") })[m.status] || "";
const gmLoading = (m) => m.status === "reloading" || m.status === "loading";
const gmSeeThrough = (m) => gmLoading(m) || m.status === "unknown";
const GM_STATES = { online: "inv_misc_gem_emerald_02", busy: "spell_holy_divineprotection", away: "spell_holy_elunesgrace",
                    offline: "ability_stealth", notingame: "ability_vanish", reloading: "spell_frost_stun",
                    loading: "spell_arcane_portaldalaran", unknown: "inv_misc_questionmark" };
const gmIcon = (src, words, cls = "") => `<img class="gm-icon${cls ? ` ${cls}` : ""}" src="${src}" alt="${esc(words)}" title="${esc(words)}">`;
function gmStateIcon(status) {
  const s = GM_STATES[status] ? status : "online";
  return gmIcon(`/icon/${GM_STATES[s]}.jpg`, gmWord(`state.${s}`), `gm-state ${s}`);
}

function gmLabel(m, at) {
  const label = gmWord("label", { name: m.name, level: m.level });
  const tag = gmTag(m);
  return [label, tag && `(${tag})`, at.inside && gmWord("label.inside", { dungeon: at.inside })].filter(Boolean).join(" ");
}

function gmDraw(size, scale) {
  const out = gmOnScreen(size, scale);
  gm.drawn = out.map((o) => ({ id: o.m.id, x: o.x, y: o.y }));
  gm.labels = [];
  gmCorpses(size, scale);
  if (!out.length) return;
  gmFights(out);
  gmArrows(out);
  gmSpinners(out);
  gmLabels(out, size, scale);
}

function gmFights(out) {
  const fighting = out.filter((o) => o.m.place?.fight && !o.at.inside && gmShows("fights", o.m));
  if (!fighting.length) return;
  ctx.save();
  ctx.beginPath();
  for (const o of fighting) {
    ctx.moveTo(o.x + GM_RING, o.y);
    ctx.arc(o.x, o.y, GM_RING, 0, Math.PI * 2);
  }
  ctx.lineWidth = 4;
  ctx.strokeStyle = tint("black", 0.6);
  ctx.stroke();
  ctx.lineWidth = 2;
  ctx.strokeStyle = tint("kill-crimson");
  ctx.stroke();
  ctx.restore();
}

function gmCorpses(size, scale) {
  gm.corpses = [];
  for (const m of gmMembers()) {
    const pool = gmShows("corpses", m) && gm.bloods.get(m.id)?.blood.trail.find((s) => s.pic === BLOOD_POOL.name);
    const at = pool && worldOnScreen(pool.inst, pool.n, pool.w, size, scale);
    if (at) gm.corpses.push({ id: m.id, name: m.name, x: at[0], y: at[1], spot: pool });
  }
}

function gmCorpseAt(mx, my) {
  let best = null, near = GM_CORPSE_HIT;
  for (const c of gm.corpses) {
    const r = Math.hypot(c.x - mx, c.y - my);
    if (r <= near) { best = c; near = r; }
  }
  return best;
}

function gmGuideCorpse(c) {
  spotGuide({ name: gmWord("corpse.guide", { name: c.name }), zone: "", inst: c.spot.inst, wx: c.spot.n, wy: c.spot.w,
              sub: gmWord("corpse.sub") });
}

function gmOnScreen(size, scale) {
  const members = gmMembers(), out = [];
  if (!members.length || !size) return out;
  const round = worldRound();
  for (const m of members) {
    const at = gm.glide.get(m.id) || gmPlace(m), info = at && app.maps[at.map];
    if (!info?.world) continue;
    const p = toWorld(info.world, at.x, at.y), f = worldToFrac(app.displayMap, { inst: info.instance, n: p.n, w: p.w }, app.maps, round);
    if (!f) continue;
    const [x, y] = toScreen(f[0], f[1], size, scale, app.displayMap);
    if (x > -40 && y > -40 && x < W + 40 && y < H + 40) out.push({ m, at, x, y });
  }
  return out;
}

function gmArrows(out) {
  const gold = { lit: tint("arrow-lit"), gold: tint("gold"), shade: tint("arrow-shade"), rim: tint("black") }, looks = new Map();
  ctx.save();
  for (const o of out) {
    ctx.globalAlpha = gmSeeThrough(o.m) ? GM_SEE_THROUGH : o.m.status === "online" ? 1 : 0.6;
    if (o.at.facing == null) {
      const key = `${gmColour(o.m)}|${ctx.globalAlpha}`;
      (looks.get(key) || looks.set(key, []).get(key)).push(o);
      continue;
    }
    const look = looks.get(o.m.class) || looks.set(o.m.class, arrowLook(gmColour(o.m), gold)).get(o.m.class);
    ctx.save();
    ctx.translate(o.x, o.y);
    ctx.scale(GM_SCALE, GM_SCALE);
    paintArrow(ctx, 0, 0, -o.at.facing + app.view.rot, look, null, dpr);
    ctx.restore();
  }
  ctx.lineJoin = "round";
  ctx.lineWidth = 1.5;
  ctx.strokeStyle = tint("black");
  for (const [key, list] of looks) {
    if (typeof key !== "string") continue;
    const [colour, alpha] = key.split("|");
    ctx.globalAlpha = +alpha;
    ctx.fillStyle = colour;
    ctx.beginPath();
    for (const o of list) gmShape(o.x, o.y);
    ctx.fill();
    ctx.stroke();
  }
  ctx.restore();
}

function gmSpinners(out, now = Date.now()) {
  const turning = out.filter((o) => gmLoading(o.m));
  if (!turning.length) return;
  const from = ((now / 1000) * GM_SPIN_TURNS % 1) * Math.PI * 2;
  ctx.save();
  ctx.lineCap = "round";
  ctx.beginPath();
  for (const o of turning) {
    ctx.moveTo(o.x + GM_SPIN * Math.cos(from), o.y + GM_SPIN * Math.sin(from));
    ctx.arc(o.x, o.y, GM_SPIN, from, from + Math.PI * 1.5);
  }
  ctx.lineWidth = 4;
  ctx.strokeStyle = tint("black", 0.7);
  ctx.stroke();
  ctx.lineWidth = 2;
  ctx.strokeStyle = tint("ivory");
  ctx.stroke();
  ctx.restore();
}
function gmTurning() {
  const drawn = new Set(gm.drawn.map((d) => d.id));
  return gmMembers().some((m) => gmLoading(m) && drawn.has(m.id));
}

function gmLabels(out, size, scale) {
  const shown = app.maps[app.displayMap], pad = 4;
  const yards = shown?.world ? Math.abs(shown.world.left - shown.world.right) / (size.w * scale) : 1;
  const gap = Math.min(40, Math.max(pad, yards * 2));
  const order = out.filter((o) => gmShows("names", o.m))
    .sort((a, b) => (b.m.inGroup - a.m.inGroup) || Math.hypot(a.x - W / 2, a.y - H / 2) - Math.hypot(b.x - W / 2, b.y - H / 2));
  ctx.save();
  ctx.font = GM_FONT;
  ctx.textAlign = "left";
  ctx.textBaseline = "middle";
  ctx.lineWidth = 3;
  ctx.strokeStyle = tint("black");
  const placed = gm.labels;
  for (const o of order) {
    const text = gmLabel(o.m, o.at), w = gmWidth(text), box = [o.x + 10, o.y - 8, o.x + 10 + w, o.y + 8];
    if (!o.m.inGroup && placed.some((b) => box[0] - gap < b[2] && box[2] + gap > b[0] && box[1] - gap < b[3] && box[3] + gap > b[1])) continue;
    placed.push(box);
    ctx.strokeText(text, box[0], o.y);
    ctx.fillStyle = gmColour(o.m);
    ctx.fillText(text, box[0], o.y);
  }
  ctx.restore();
}

function gmShape(x, y) {
  const r = GM_ARROW * 0.8;
  ctx.moveTo(x, y - r); ctx.lineTo(x + r, y); ctx.lineTo(x, y + r); ctx.lineTo(x - r, y); ctx.closePath();
}

function gmAt(mx, my) {
  let best = null, near = GM_HIT;
  for (const d of gm.drawn) {
    const r = Math.hypot(d.x - mx, d.y - my);
    if (r <= near) { best = d.id; near = r; }
  }
  return best;
}


function gmWhere(m) {
  const p = m.place;
  if (p?.inside != null) {
    const d = dungeon.byInstance[p.inside]?.[0];
    return d ? gmWord("inside", { dungeon: d.name }) : gmWord("inside.unknown");
  }
  return p?.map != null && app.maps[p.map] ? gmWord("where", { zone: app.maps[p.map].name }) : gmWord("nowhere");
}

const gmThing = (text) => String(text || "").replace(/:\s*\d+\s*\/\s*\d+\s*$/, "").trim();

function gmProgress(m) {
  const p = m.progress;
  if (!p) return "";
  const [quest, counts] = p.quests?.[0] || [];
  const names = p.names?.[String(quest)] || [];
  const k = (counts || []).findIndex(([have, need]) => have < need);
  if (k >= 0) {
    const [have, need] = counts[k], thing = gmThing(names[k]);
    if (thing) return gmWord("progress", { name: m.name, have, need, thing });
  }
  if (p.text) return gmWord(k < 0 && counts?.length ? "progress.done" : "progress.step", { name: m.name, step: p.text });
  return "";
}

function gmRow(m) {
  const there = gmPlace(m);
  const locate = `<button class="key small square alt-locate" data-gm-locate="${m.id}"${there ? "" : " disabled"}>${LOCATE_ICON}</button>`;
  const progress = m.inGroup ? gmProgress(m) : "";
  const p = m.place || {}, fight = p.fight && gmShows("fights", m), dead = (p.dead || p.ghost) && gmShows("corpses", m);
  const corpse = dead && gm.bloods.get(m.id)?.blood.trail.some((s) => s.pic === BLOOD_POOL.name)
    ? ` <button class="key small gm-corpse" data-gm-corpse="${m.id}" title="${esc(gmWord("corpse.tip"))}">${esc(gmWord("corpse"))}</button>` : "";
  return `<div class="gm-row${m.inGroup ? " in-group" : ""}" data-gm-member="${m.id}">${locate}<div class="gm-words">`
    + `<div class="gm-who">${gmStateIcon(m.status)} <b style="color:${gmColour(m)}">${esc(m.name)}</b> <span class="gm-level">${esc(m.level)}</span>`
    + `${m.inGroup ? ` <span class="gm-tag group">${esc(gmWord("ingroup"))}</span>` : ""}`
    + `${fight ? ` <span class="gm-tag fight">${esc(gmWord("fight"))}</span>` : ""}${dead ? ` <span class="gm-tag dead">${esc(gmWord("dead"))}</span>` : ""}${corpse}`
    + `${emit("grouprow", m).join("")}</div>`
    + `<div class="gm-where">${esc(gmWhere(m))}</div>`
    + `${progress ? `<div class="gm-progress">${esc(progress)}</div>` : ""}`
    + `${m.planSame === false ? `<div class="gm-version">${esc(gmWord("other.version"))}</div>` : ""}</div></div>`;
}

function gmLines() {
  const group = new Set(gmMembers().filter((m) => m.inGroup).map((m) => m.id));
  const lines = (groupNet.live?.lines || []).filter((l) => gmShows("lines", { inGroup: group.has(l.id) })).slice(-8).reverse();
  return lines.length ? `<ul class="gm-lines">${lines.map((l) => `<li><b style="color:${gmColour(l)}">${esc(gmWord(l.came ? "came" : "left", { name: l.name }))}</b></li>`).join("")}</ul>` : "";
}

const GM_NEXT = { all: "group", group: "none", none: "all" };
function gmSwitches() {
  return `<div class="gm-shows">${GROUP_SHOWS.map((what) => {
    const v = options.get(`group${what}`);
    return `<button class="key small gm-show ${v}" data-gm-show="${what}" title="${esc(word(`page.options.group.${what}.text`))}">`
      + `${esc(gmWord("show", { thing: word(`page.options.group.${what}`), who: word(`page.options.group.shows.${v}`) }))}</button>`;
  }).join("")}</div>`;
}

function gmDrawer() {
  const live = groupNet.live, head = `<div class="gm-head">${gsStatusKeys()}${gsConnectKeys()}${gmSwitches()}</div>`;
  if (live?.state !== "connected") return `${head}<p class="muted">${esc(gmWord("off"))}</p>`;
  const members = [...live.members].sort((a, b) => (b.inGroup - a.inGroup) || a.name.localeCompare(b.name));
  const list = members.length ? members.map(gmRow).join("") : `<p class="muted">${esc(gmWord("none"))}</p>`;
  return `${head}<h3>${esc(wordCount("page.group.members", members.length))}</h3><div class="gm-list">${list}</div>${gmLines()}`
    + emit("groupdrawer").join("");
}

function gmClicked(e) {
  if (app.drawer !== "group" || gsKeyClick(e)) return;
  const show = e.target.closest?.("[data-gm-show]");
  if (show) return options.set(`group${show.dataset.gmShow}`, GM_NEXT[options.get(`group${show.dataset.gmShow}`)]);
  const corpse = e.target.closest?.("[data-gm-corpse]");
  if (corpse) {
    const m = gmMembers().find((x) => x.id === +corpse.dataset.gmCorpse);
    const pool = m && gm.bloods.get(m.id)?.blood.trail.find((s) => s.pic === BLOOD_POOL.name);
    if (pool) gmGuideCorpse({ name: m.name, spot: pool });
    return;
  }
  const locate = e.target.closest?.("[data-gm-locate]");
  if (locate) {
    const m = gmMembers().find((x) => x.id === +locate.dataset.gmLocate), at = m && gmPlace(m);
    if (at) showSeen({ map: at.map, pos: { x: at.x, y: at.y } });
    return;
  }
  const row = !e.target.closest?.("button") && e.target.closest?.("[data-gm-member]");
  if (row) emit("groupsheet", +row.dataset.gmMember);
}

DRAWERS.group = gmDrawer;
DRAWER_TITLES.group = gmWord("title");
{
  const key = document.querySelector('.key[data-drawer="group"]');
  key.title = gmWord("key.tip");
  key.insertAdjacentText("beforeend", gmWord("key"));
}
$("drawer").addEventListener("click", gmClicked);
on("livedraw", gmDraw);
on("crumbs", gmCrumbs);
on("memberblood", gmBloods);
on("animate", gmGlide);
on("animate", gmTurning);
on("groupserver", () => { gmFeed(); if (app.drawer === "group") renderDrawer(); redraw(); });
