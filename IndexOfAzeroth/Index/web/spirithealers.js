// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
"use strict";

const spiritHealers = { data: null, asked: false, onMap: false, hover: null, marks: [], mine: null };
try { spiritHealers.onMap = localStorage.getItem("cc.spiritHealers") === "1"; } catch (e) {   }
const SPIRIT_ICON = "spell_holy_resurrection";
const SPIRIT_MARK = 9;
const spiritName = () => word("page.layers.name.spirit");
const spiritSide = () => app.status?.strs?.faction || null;

function askSpiritHealers() {
  if (spiritHealers.data || spiritHealers.asked) return;
  const asked = getJson("/api/spirithealers");
  if (!asked) return;
  spiritHealers.asked = true;
  asked.then((d) => {
    for (const g of d.grounds) {
      const box = [Infinity, Infinity, -Infinity, -Infinity];
      for (const r of g.rings) for (let i = 0; i < r.length; i += 2) {
        box[0] = Math.min(box[0], r[i]); box[1] = Math.min(box[1], r[i + 1]);
        box[2] = Math.max(box[2], r[i]); box[3] = Math.max(box[3], r[i + 1]);
      }
      g.box = box;
    }
    spiritHealers.byId = new Map(d.healers.map((h) => [h.id, h]));
    spiritHealers.data = d;
    redraw();
  }, () => {   }).finally(() => { spiritHealers.asked = false; });
}

function spiritHealersOnMap(on) {
  spiritHealers.onMap = on;
  try { localStorage.setItem("cc.spiritHealers", on ? "1" : "0"); } catch (e) {   }
  redraw();
}
function spiritRowChanged(e) {
  if (e.target.dataset.own !== "spirithealers") return;
  e.stopPropagation();
  spiritHealersOnMap(e.target.checked);
}
$("layer-menu").addEventListener("change", spiritRowChanged, true);
on("layerMenu", () => `<div class="layer-group">${word("page.layers.group.death")}</div><label><input type="checkbox" data-own="spirithealers"${spiritHealers.onMap ? " checked" : ""}>
  <img src="/icon/${SPIRIT_ICON}.jpg" alt="" class="layer-sub-icon"> ${spiritName()} <small>${word("page.layers.spirit.line")}</small></label>`);

const spiritShown = () => spiritHealers.onMap && !app.dungeon && !layers.hide.on;

function spiritProjector(inst, size, scale) {
  const o = worldOnScreen(inst, 0, 0, size, scale), a = worldOnScreen(inst, 1000, 0, size, scale), b = worldOnScreen(inst, 0, 1000, size, scale);
  if (!o || !a || !b) return null;
  const nx = (a[0] - o[0]) / 1000, ny = (a[1] - o[1]) / 1000, wx = (b[0] - o[0]) / 1000, wy = (b[1] - o[1]) / 1000;
  return (n, w) => [o[0] + nx * n + wx * w, o[1] + ny * n + wy * w];
}

function spiritPath(g, at) {
  const path = new Path2D();
  for (const r of g.rings) {
    for (let i = 0; i < r.length; i += 2) {
      const [x, y] = at(r[i], r[i + 1]);
      if (i) path.lineTo(x, y); else path.moveTo(x, y);
    }
    path.closePath();
  }
  return path;
}

function spiritHolds(g, n, w) {
  const b = g.box;
  if (n < b[0] || n > b[2] || w < b[1] || w > b[3]) return false;
  let inside = false;
  for (const r of g.rings) {
    for (let i = 0, j = r.length - 2; i < r.length; j = i, i += 2) {
      if ((r[i + 1] > w) !== (r[j + 1] > w) && n < (r[j] - r[i]) * (w - r[i + 1]) / (r[j + 1] - r[i + 1]) + r[i]) inside = !inside;
    }
  }
  return inside;
}

function spiritYou() {
  const m = app.disp && app.maps[app.dispMap];
  return m?.world ? { inst: m.instance, ...toWorld(m.world, app.disp.x, app.disp.y) } : null;
}

function spiritGrounds(side) {
  const d = spiritHealers.data, byId = spiritHealers.byId;
  const grounds = d.grounds.filter((g) => byId.has(g.healer) && sidesTicked(g.sides));
  const me = side ? spiritYou() : null;
  const mine = me ? d.grounds.find((g) => g.sides.includes(side) && byId.get(g.healer)?.inst === me.inst && spiritHolds(g, me.n, me.w)) || null : null;
  return { grounds, mine, me };
}

function spiritStroke(path, width, alpha) {
  ctx.lineJoin = "round";
  ctx.lineWidth = width + 2; ctx.strokeStyle = tint("black", 0.45 * alpha); ctx.stroke(path);
  ctx.lineWidth = width; ctx.strokeStyle = tint("bone-white", alpha); ctx.stroke(path);
}

function drawSpiritGrounds(s, size, scale) {
  if (!spiritShown()) return;
  if (!spiritHealers.data) return askSpiritHealers();
  const name = spiritName(), bone = tint("bone-white"), byId = spiritHealers.byId;
  const { grounds, mine } = spiritGrounds(spiritSide());
  spiritHealers.mine = mine ? mine.healer : null;
  noteOverlay(name, bone, bone);
  const at = new Map(), lit = [];
  drawLit(name, bone, () => {
    ctx.save();
    for (const g of grounds) {
      const inst = byId.get(g.healer).inst;
      if (!at.has(inst)) at.set(inst, spiritProjector(inst, size, scale));
      const to = at.get(inst);
      if (!to) continue;
      const path = spiritPath(g, to);
      if (g.healer === spiritHealers.hover) { lit.push(path); continue; }
      spiritStroke(path, 1.25, 0.55);
    }
    for (const path of lit) spiritStroke(path, 2.5, 1);
    ctx.restore();
  });
}

function drawSpiritHealers(s, size, scale) {
  spiritHealers.marks = [];
  if (!spiritShown() || !spiritHealers.data) return;
  const name = spiritName(), icon = iconImage(SPIRIT_ICON), byId = spiritHealers.byId;
  const marks = [];
  for (const h of spiritHealers.data.healers) {
    if (!sidesTicked(h.sides)) continue;
    const q = worldOnScreen(h.inst, h.at[0], h.at[1], size, scale);
    if (!q || !(q[0] > -POI_SIZE && q[1] > -POI_SIZE && q[0] < W + POI_SIZE && q[1] < H + POI_SIZE)) continue;
    marks.push({ x: q[0], y: q[1], h });
  }
  const mine = spiritHealers.mine != null ? byId.get(spiritHealers.mine) : null;
  const you = mine ? youOnScreen(size, scale) : null;
  const to = mine ? worldOnScreen(mine.inst, mine.at[0], mine.at[1], size, scale) : null;
  drawLit(name, tint("bone-white"), () => {
    if (you && to) {
      ctx.save();
      ctx.lineCap = "round";
      ctx.lineWidth = 3; ctx.strokeStyle = tint("black", 0.12);
      ctx.beginPath(); ctx.moveTo(you[0], you[1]); ctx.lineTo(to[0], to[1]); ctx.stroke();
      ctx.lineWidth = 1.5; ctx.strokeStyle = tint("bone-white", 0.3);
      ctx.beginPath(); ctx.moveTo(you[0], you[1]); ctx.lineTo(to[0], to[1]); ctx.stroke();
      ctx.restore();
    }
    for (const m of marks) {
      const lit = m.h.id === spiritHealers.hover;
      drawRingMarker(m.x, m.y, { r: SPIRIT_MARK, edge: 1.5, fill: tint("black", 0.6), ring: tint("bone-white", lit ? 1 : 0.7),
        width: lit ? 2.5 : 1.75, icon });
    }
  });
  if (overlayOff(name)) return;
  spiritHealers.marks = marks;
  for (const m of marks) {
    const sub = m.h.linked ? "" : word("page.layers.spirit.unlinked", { zone: m.h.name });
    poi.drawn.push({ x: m.x, y: m.y, tipOnly: true, p: { name: m.h.name, sub, cat: "spirit" } });
  }
}

function spiritHover(e) {
  const r = canvas.getBoundingClientRect(), mx = e.clientX - r.left, my = e.clientY - r.top;
  let best = null, bestD = SPIRIT_MARK + 4;
  for (const m of spiritHealers.marks) {
    const d = Math.hypot(m.x - mx, m.y - my);
    if (d < bestD) { best = m.h.id; bestD = d; }
  }
  if (best !== spiritHealers.hover) { spiritHealers.hover = best; redraw(); }
}
canvas.addEventListener("pointermove", spiritHover);
canvas.addEventListener("pointerleave", () => { if (spiritHealers.hover != null) { spiritHealers.hover = null; redraw(); } });
