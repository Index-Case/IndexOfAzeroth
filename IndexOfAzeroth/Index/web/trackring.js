// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
"use strict";

const TRACK_RING = { line: 1.5, under: 3, lineAlpha: 0.6, underAlpha: 0.35, glow: 14, glowAlpha: 0.12, icon: 11, gap: 4,
  ease: 0.15, near: 4, settled: 0.002 };
const MINIMAP_SHADE = 0.14;
const trackRing = { angle: null, target: null, at: 0, tracking: null, show: keptOr("cc.minimap", false) === true };

function ringTarget(you, mid, centred, near = TRACK_RING.near) {
  const dx = mid.x - you.x, dy = mid.y - you.y;
  return centred || Math.hypot(dx, dy) <= near ? -Math.PI / 2 : Math.atan2(dy, dx);
}
function ringTurn(from, to) {
  const d = (to - from) % (2 * Math.PI);
  return d > Math.PI ? d - 2 * Math.PI : d <= -Math.PI ? d + 2 * Math.PI : d;
}
function ringStep(angle, target, dt, { ease, settled } = TRACK_RING) {
  if (angle == null) return target;
  const d = ringTurn(angle, target);
  return Math.abs(d) < settled ? target : angle + d * (1 - Math.exp(-dt / ease));
}

function minimapArea(reach, perYard, square, turn = 0) {
  const r = reach * perYard;
  if (!square) return { r };
  const c = Math.cos(turn), s = Math.sin(turn);
  return { corners: [[-r, -r], [r, -r], [r, r], [-r, r]].map(([x, y]) => [x * c - y * s, x * s + y * c]) };
}

function trackShown(s) {
  const t = trackRing.tracking;
  return t?.radius && s?.pos && !s.flags?.instance && !app.dungeon && !app.replayYou && !lastSeenOnly() ? t : null;
}
function trackReach(t) {
  return t.widest || t.radius;
}
function areaPath(x, y, area) {
  if (area.r != null) { ctx.moveTo(x + area.r, y); ctx.arc(x, y, area.r, 0, Math.PI * 2); return; }
  area.corners.forEach(([cx, cy], i) => (i ? ctx.lineTo(x + cx, y + cy) : ctx.moveTo(x + cx, y + cy)));
  ctx.closePath();
}
function ringLine() {
  ctx.lineWidth = TRACK_RING.under; ctx.strokeStyle = tint("black", TRACK_RING.underAlpha); ctx.stroke();
  ctx.lineWidth = TRACK_RING.line; ctx.strokeStyle = tint("track-ring", TRACK_RING.lineAlpha); ctx.stroke();
}

function drawMinimapShade(s, size, scale) {
  const t = trackRing.show && trackShown(s), at = t && youOnScreen(size, scale);
  if (!at) return;
  const turn = s.minimap?.rotate && app.disp ? -app.disp.facing + app.view.rot : app.view.rot;
  const area = minimapArea(t.radius, yardPx(app.displayMap, size, scale), t.shape === "square", turn);
  ctx.save();
  ctx.beginPath();
  ctx.rect(0, 0, W, H);
  areaPath(at[0], at[1], area);
  ctx.fillStyle = tint("black", MINIMAP_SHADE);
  ctx.fill("evenodd");
  ctx.beginPath();
  areaPath(at[0], at[1], area);
  ringLine();
  ctx.restore();
}

function drawTrackRing(s, size, scale) {
  const t = trackShown(s), at = t?.on?.length && youOnScreen(size, scale);
  if (!at) { trackRing.angle = null; return; }
  const [x, y] = at, r = trackReach(t) * yardPx(app.displayMap, size, scale), R = TRACK_RING;
  const cv = app.clearShown || clearView(false);
  trackRing.target = ringTarget({ x, y }, { x: (cv.l + cv.r) / 2, y: cv.t }, followingYou());
  if (trackRing.angle == null) trackRing.angle = trackRing.target;
  if (trackRing.angle !== trackRing.target) redraw();
  ctx.save();
  if (r > R.glow) {
    const wash = ctx.createRadialGradient(x, y, r - R.glow, x, y, r);
    wash.addColorStop(0, tint("track-ring", 0));
    wash.addColorStop(1, tint("track-ring", R.glowAlpha));
    ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2); ctx.arc(x, y, r - R.glow, 0, Math.PI * 2, true);
    ctx.fillStyle = wash; ctx.fill();
  }
  ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2);
  ringLine();
  const n = t.on.length, apart = r > 0 ? Math.min((2 * R.icon + R.gap) / r, (2 * Math.PI) / n) : 0;
  t.on.forEach((spell, i) => {
    const a = trackRing.angle + (i - (n - 1) / 2) * apart, ix = x + r * Math.cos(a), iy = y + r * Math.sin(a);
    drawRingMarker(ix, iy, { r: R.icon, fill: tint("black"), ring: tint("track-ring", 0.9), width: 1.5, edge: 1,
                             icon: spell.icon ? markImage(`/fileicon/${spell.icon}.jpg`) : null });
    noteMark(ix, iy, { name: spell.name || word("page.minimap.tracking"), label: word("page.minimap.ring"), cat: "tracking" });
  });
  ctx.restore();
}
on("animate", (now) => {
  const dt = trackRing.at && now > trackRing.at ? Math.min(0.1, (now - trackRing.at) / 1000) : 1 / 60;
  trackRing.at = now;
  if (trackRing.angle == null || trackRing.target == null) return false;
  trackRing.angle = ringStep(trackRing.angle, trackRing.target, dt);
  return trackRing.angle !== trackRing.target;
});
on("snapshot", (snap) => {
  trackRing.tracking = snap.tracking || null;
  showMinimapKey();
});

const minimapBox = $("show-minimap");
let minimapKeyAt = null;
function showMinimapKey() {
  const can = !!trackRing.tracking?.radius;
  if (can === minimapKeyAt) return;
  minimapKeyAt = can;
  minimapBox.disabled = !can;
  $("minimap-key").title = word(can ? "page.minimap.tip" : "page.minimap.none");
}
minimapBox.checked = trackRing.show;
minimapBox.addEventListener("change", () => { trackRing.show = minimapBox.checked; keepIn("cc.minimap", trackRing.show); redraw(); });
$("minimap-label").textContent = word("page.minimap.label");
showMinimapKey();
