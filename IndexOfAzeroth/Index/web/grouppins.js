// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
"use strict";

const gp = { hidden: new Set(keptOr("cc.pinsHidden", []).filter((k) => typeof k === "string")), drawn: [], open: null, typed: null, first: null };
const gpWord = (key, fill) => word(`page.pins.${key}`, fill);
const GP_MOST = 5, GP_NOTE = 140;
const GP_HEAD = 6, GP_TALL = 16;
const GP_FONT = "600 11px 'Open Sans', Arial, sans-serif";
const GP_LABEL = 24;

function gpCut(text, most) {
  const t = text.trim();
  if (t.length <= most) return t;
  const head = t.slice(0, most + 1), space = head.lastIndexOf(" ");
  return (space > 0 ? head.slice(0, space) : t.slice(0, most)).trim();
}

const gpKey = (p) => `${p.owner}:${p.pin}`;
const gpLive = () => (groupNet.live?.state === "connected" ? groupNet.live : null);
const gpPins = () => gpLive()?.pins || [];
const gpMine = (p) => p.owner === gpLive()?.you;
function gpOwner(p) {
  if (gpMine(p)) return { name: app.who?.name || "", colour: classColor() || tint("gold"), you: true };
  const m = gpLive()?.members.find((x) => x.id === p.owner);
  return m ? { name: m.name, colour: gmColour(m), inGroup: m.inGroup } : null;
}

function gpKeep() {
  if (gpLive()) for (const k of gp.hidden) if (!gpPins().some((p) => gpKey(p) === k)) gp.hidden.delete(k);
  keepIn("cc.pinsHidden", [...gp.hidden]);
}

function gpScreen(p, size, scale) {
  const info = app.maps[p.m];
  if (!info?.world) return null;
  const at = toWorld(info.world, p.x, p.y), f = worldToFrac(app.displayMap, { inst: info.instance, n: at.n, w: at.w }, app.maps, worldRound());
  return f ? toScreen(f[0], f[1], size, scale, app.displayMap) : null;
}

function gpDraw(size, scale) {
  gp.drawn = [];
  const members = new Map(gmMembers().map((m) => [m.id, m]));
  const pins = gpPins().filter((p) => !gp.hidden.has(gpKey(p)) && (gpMine(p) || gmShows("pins", members.get(p.owner))));
  if (!pins.length || !size) return;
  ctx.save();
  ctx.font = GP_FONT;
  ctx.textAlign = "center";
  ctx.textBaseline = "bottom";
  for (const p of pins) {
    const who = gpOwner(p), at = who && gpScreen(p, size, scale);
    if (!at || !(at[0] > -40 && at[1] > -40 && at[0] < W + 40 && at[1] < H + 40)) continue;
    const [x, y] = at, hy = y - GP_TALL;
    gp.drawn.push({ key: gpKey(p), box: [x - GP_HEAD - 3, hy - GP_HEAD - 3, x + GP_HEAD + 3, y + 2] });
    ctx.beginPath();
    ctx.moveTo(x, y);
    ctx.lineTo(x - GP_HEAD * 0.8, hy + GP_HEAD * 0.6);
    ctx.arc(x, hy, GP_HEAD, Math.PI * 0.8, Math.PI * 0.2);
    ctx.closePath();
    ctx.fillStyle = who.colour;
    ctx.strokeStyle = tint("black");
    ctx.lineWidth = gp.open === gpKey(p) ? 2.5 : 1.5;
    ctx.fill();
    ctx.stroke();
    ctx.beginPath();
    ctx.arc(x, hy, GP_HEAD * 0.35, 0, Math.PI * 2);
    ctx.fillStyle = tint("black");
    ctx.fill();
    const note = gpCut(p.note || "", GP_LABEL);
    const label = note ? gpWord("label.note", { name: who.name, note }) : gpWord("label", { name: who.name });
    const w = ctx.measureText(label).width, ly = hy - GP_HEAD - 2, box = [x - w / 2, ly - 13, x + w / 2, ly];
    if (gm.labels.some((b) => box[0] < b[2] && box[2] > b[0] && box[1] < b[3] && box[3] > b[1])) continue;
    gm.labels.push(box);
    ctx.lineWidth = 3;
    ctx.strokeText(label, x, ly);
    ctx.fillStyle = who.colour;
    ctx.fillText(label, x, ly);
  }
  ctx.restore();
  gpPlaceCard(size, scale);
}

function gpAt(mx, my) {
  for (let k = gp.drawn.length - 1; k >= 0; k--) {
    const [x0, y0, x1, y1] = gp.drawn[k].box;
    if (mx >= x0 && mx <= x1 && my >= y0 && my <= y1) return gp.drawn[k].key;
  }
  return null;
}
const gpFind = (key) => gpPins().find((p) => gpKey(p) === key) || null;


function gpFirst(e) {
  if (e.detail > 1) return;
  const r = canvas.getBoundingClientRect(), mx = e.clientX - r.left, my = e.clientY - r.top;
  const pin = gpAt(mx, my), size = app.curSize;
  const f = size && toMap(mx, my, size, scaleFor(size));
  gp.first = { pin, spot: pin || !f ? null : fracToWorld(app.displayMap, f.x, f.y, app.maps, worldRound()) };
}

function gpDouble() {
  const first = gp.first;
  gp.first = null;
  if (!first) return;
  if (first.pin) return gpHide(first.pin);
  if (!gpLive()) return showToast(gpWord("offline"));
  if (app.dungeon) return showToast(gpWord("inside"));
  const map = first.spot && continentMapOf(first.spot.inst), f = map && worldToFrac(map.id, first.spot, app.maps);
  if (!f || !(f[0] >= 0 && f[0] <= 1 && f[1] >= 0 && f[1] <= 1)) return showToast(gpWord("nowhere"));
  const mine = gpPins().filter(gpMine);
  if (mine.length >= GP_MOST) return showToast(gpWord("full", { n: mine.length }));
  let number = 1;
  while (mine.some((p) => p.pin === number)) number++;
  gpSend({ pin: number, map: map.id, x: f[0], y: f[1], scope: "all" });
}

function gpSend(body) {
  return postJson("/api/groupserver/pin", body)?.catch((e) => askFailed(gpWord("failed"), e));
}

function gpHide(key) {
  gp.hidden.add(key);
  if (gp.open === key) gpClose();
  gpKeep();
  gsDrawn();
  redraw();
}
function gpShow(key) {
  gp.hidden.delete(key);
  gpKeep();
  gsDrawn();
  redraw();
}


const gpCard = (() => {
  const el = document.createElement("div");
  el.className = "pin-card";
  el.hidden = true;
  document.body.append(el);
  return el;
})();

function gpCardHtml(p) {
  const who = gpOwner(p), mine = gpMine(p), scope = (s) => `<button class="key small" data-pin-scope="${s}" aria-pressed="${p.scope === s}"`
    + ` title="${esc(gpWord(`scope.${s}.tip`))}">${esc(gpWord(`scope.${s}`))}</button>`;
  const head = `<div class="pin-head"><b style="color:${who.colour}">${esc(mine ? gpWord("card.mine") : gpWord("card.of", { name: who.name }))}</b>`
    + `<span class="pin-end">${helpButton("pins")}${mine ? `<button class="key small square x-mark" data-pin-remove="1" title="${esc(gpWord("remove.tip"))}">&times;</button>` : ""}</span></div>`;
  const body = mine
    ? `<textarea id="pin-note" maxlength="${GP_NOTE}" placeholder="${esc(gpWord("note.box", { most: GP_NOTE }))}">${esc(gp.typed ?? p.note ?? "")}</textarea>`
      + `<div class="pin-keys"><button class="key small" data-pin-save="1">${esc(gpWord("save"))}</button></div>`
      + `<div class="pin-scope"><span>${esc(gpWord("scope"))}</span><span class="opt-pair">${scope("all")}${scope("group")}</span></div>`
    : `<p class="pin-note${p.note ? "" : " muted"}">${esc(p.note || gpWord("note.none"))}</p>`
      + (who.inGroup ? `<div class="pin-keys"><button class="key small" data-pin-guide="1" title="${esc(gpWord("guide.tip"))}">${esc(gpWord("guide"))}</button></div>` : "");
  return `${head}${body}<p class="pin-hide muted">${esc(gpWord("hide"))}</p>`;
}

function gpOpen(key) {
  gp.open = key;
  gp.typed = null;
  gpRefresh();
  redraw();
}
function gpClose() {
  gp.open = null;
  gp.typed = null;
  gpCard.hidden = true;
  redraw();
}
function gpRefresh() {
  const p = gp.open && !gp.hidden.has(gp.open) ? gpFind(gp.open) : null;
  if (!p || !gpOwner(p)) {
    if (gp.open) gpClose();
    return;
  }
  setHtml(gpCard, gpCardHtml(p));
  gpCard.hidden = false;
}
function gpPlaceCard(size, scale) {
  const p = gp.open && gpFind(gp.open), at = p && gpScreen(p, size, scale);
  if (!at) return;
  const r = canvas.getBoundingClientRect(), w = gpCard.offsetWidth || 0, h = gpCard.offsetHeight || 0;
  let x = r.left + at[0] + 14, y = r.top + at[1] - GP_TALL - 10;
  if (x + w > innerWidth - 8) x = r.left + at[0] - 14 - w;
  y = Math.max(8, Math.min(y, innerHeight - h - 8));
  gpCard.style.left = `${Math.round(Math.max(8, x))}px`;
  gpCard.style.top = `${Math.round(y)}px`;
}

function gpCardClick(e) {
  const p = gpFind(gp.open);
  if (!p) return;
  const keep = { pin: p.pin, map: p.m, x: p.x, y: p.y, scope: p.scope, note: p.note || "" };
  const scope = e.target.closest("[data-pin-scope]");
  if (e.target.closest("[data-pin-save]")) {
    gpSend({ ...keep, note: (gp.typed ?? p.note ?? "").slice(0, GP_NOTE) });
    gp.typed = null;
  } else if (scope) gpSend({ ...keep, scope: scope.dataset.pinScope });
  else if (e.target.closest("[data-pin-remove]")) {
    gpSend({ pin: p.pin, remove: true });
    gpClose();
  } else if (e.target.closest("[data-pin-guide]")) gpGuide(p);
}

function gpGuide(p) {
  const info = app.maps[p.m], at = toWorld(info.world, p.x, p.y), who = gpOwner(p);
  spotGuide({ name: gpWord("guide.name", { name: who.name }), zone: "", inst: info.instance, wx: at.n, wy: at.w, sub: gpWord("guide.sub") });
}


function gpDismissed() {
  const pins = gpPins().filter((p) => gp.hidden.has(gpKey(p)) && gpOwner(p));
  if (!pins.length) return "";
  return `<h3>${esc(gpWord("dismissed"))}</h3><ul class="gp-dismissed">${pins.map((p) => {
    const who = gpOwner(p);
    return `<li><b style="color:${who.colour}">${esc(p.note ? gpWord("dismissed.line", { name: who.name, note: p.note }) : who.name)}</b>`
      + `<button class="key small" data-pin-show="${esc(gpKey(p))}" title="${esc(gpWord("dismissed.show.tip"))}">${esc(gpWord("dismissed.show"))}</button></li>`;
  }).join("")}</ul>`;
}
function gpDrawerClick(e) {
  const show = app.drawer === "group" && e.target.closest?.("[data-pin-show]");
  if (show) gpShow(show.dataset.pinShow);
}

canvas.addEventListener("click", gpFirst);
canvas.addEventListener("dblclick", gpDouble);
gpCard.addEventListener("click", gpCardClick);
gpCard.addEventListener("input", (e) => { if (e.target.id === "pin-note") gp.typed = e.target.value; });
$("drawer").addEventListener("click", gpDrawerClick);
closable(LAYER.menu, () => !gpCard.hidden, gpClose);
on("livedraw", gpDraw);
on("groupdrawer", gpDismissed);
on("groupserver", () => { gpKeep(); gpRefresh(); });
