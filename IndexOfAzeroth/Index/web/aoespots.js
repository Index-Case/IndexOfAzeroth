// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
"use strict";

const aoeSpots = { data: null, key: "" };
const AOE_SPOT_ICON = "spell_nature_wispsplode";
const AOE_PACK_YARDS = 40;
const AOE_RING_FROM = 16;

function refreshAoeSpots() {
  const s = app.state;
  if (!aoeSpotsOn() || !s?.level) return;
  const key = new URLSearchParams({ level: s.level, faction: app.status?.strs?.faction || "", who: app.character || "" }).toString();
  if (key === aoeSpots.key) return;
  getJson(`/api/aoespots?${key}`, { key: "aoespots" })?.then((d) => {
    aoeSpots.data = d;
    aoeSpots.key = key;
    redraw();
  }, () => {   });
}

const aoeLegend = () => word("page.layers.aoe-spots.legend");

function drawAoeSpots(s, size, scale) {
  const d = aoeSpots.data;
  if (!aoeSpotsOn() || !d || app.dungeon || layers.hide.on) return;
  const marks = [];
  for (const spot of d.spots) {
    for (const p of spot.at) {
      const [x, y] = toScreen(p.x / 100, p.y / 100, size, scale, spot.map);
      if (x > -POI_SIZE && y > -POI_SIZE && x < W + POI_SIZE && y < H + POI_SIZE) marks.push({ x, y, spot, p });
    }
  }
  if (!marks.length) return;
  const name = aoeLegend(), crimson = tint("kill-crimson"), icon = iconImage(AOE_SPOT_ICON);
  const ring = AOE_PACK_YARDS * yardPx(app.displayMap, size, scale);
  noteOverlay(name, crimson, crimson);
  drawLit(name, crimson, () => {
    for (const m of marks) {
      if (ring >= AOE_RING_FROM) {
        ctx.save();
        ctx.beginPath(); ctx.arc(m.x, m.y, ring, 0, Math.PI * 2);
        ctx.fillStyle = tint("kill-crimson", 0.12); ctx.fill();
        ctx.setLineDash([5, 4]); ctx.lineWidth = 1.5; ctx.strokeStyle = tint("kill-crimson", 0.8); ctx.stroke();
        ctx.restore();
      }
      drawRingMarker(m.x, m.y, { r: 11, edge: 2, fill: tint("rare-mark"), ring: crimson, width: 2.5, icon });
    }
  });
  if (overlayOff(name)) return;
  for (const m of marks) {
    poi.drawn.push({ x: m.x, y: m.y, map: m.spot.map, p: { name: m.spot.name, sub: aoeSpotAt(m.spot, m.p), cat: "aoe", icon: AOE_SPOT_ICON,
      x: m.p.x / 100, y: m.p.y / 100, aoeSpot: m.spot, aoePoint: m.p } });
  }
}

const aoeSpotAt = (spot, p) => word("page.layers.spot.at", { zone: spot.zone || "", x: p.x.toFixed(1), y: p.y.toFixed(1) });
const aoeSpecName = (spec) => ({ arcane: word("page.layers.spot.arcane"), frost: word("page.layers.spot.frost"),
  either: word("page.layers.spot.either") })[spec];

function aoePullLine([least, most]) {
  return least === most ? word("page.layers.spot.pull", { n: least }) : word("page.layers.spot.pull.big", { least, most });
}

function aoeSpotTip(p) {
  const s = p.aoeSpot, at = p.aoePoint, d = aoeSpots.data;
  const head = (text) => html`<span class="tip-head">${text}</span>`;
  const line = (text, cls = "") => html`<p${cls ? raw(` class="${cls}"`) : ""}>${text}</p>`;
  const count = at.count == null ? "" : line(at.count === 1 ? word("page.layers.spot.count.one", { n: at.count })
    : word("page.layers.spot.count", { n: at.count }));
  const mobs = s.mobs.map((m) => html`<p>${m.name} ${mobLevelHtml(m.levels)}</p>`);
  const spec = s.spec ? html`${head(aoeSpecName(s.spec))}${line(s.specWhy)}` : line(word("page.layers.spot.unknown"));
  const respawn = s.respawn ? line(word("page.layers.spot.respawn", { n: Math.max(1, Math.round(s.respawn / 60)) })) : "";
  const notes = [s.untested && word("page.layers.spot.untested"), s.unchecked && word("page.layers.spot.unchecked"),
    s.sightings && word("page.layers.spot.sightings")].filter(Boolean).map((t) => line(t, "tip-note"));
  const undead = d.undead ? html`${head(word("page.layers.spot.undead.head"))}${line(word("page.layers.spot.undead"))}` : "";
  return html`<div class="tip-aoe"><b>${s.name}</b><small>${aoeSpotAt(s, at)}</small>${count}
    ${head(word("page.layers.spot.mobs"))}${mobs}${spec}${head(word("page.layers.spot.why"))}${line(s.why)}
    ${line(aoePullLine(d.pull))}${s.pull === "moving" ? line(word("page.layers.spot.pull.moving")) : ""}${respawn}
    ${s.dangers?.length ? html`${head(word("page.layers.spot.dangers"))}<ul>${s.dangers.map((t) => html`<li>${t}</li>`)}</ul>` : ""}
    ${notes}${undead}<small class="tip-flavour">${word("page.layers.spot.click")}</small></div>`;
}

on("start", function startAoeSpots() { setInterval(refreshAoeSpots, 1000); });
