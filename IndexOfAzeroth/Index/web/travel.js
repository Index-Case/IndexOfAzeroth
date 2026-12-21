// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
"use strict";

const TRAVEL_KINDS = wordsOf("page.travel.kind");
const TRAVEL_TINTS = { flight: "route-flight", zeppelin: "route-zeppelin", boat: "route-boat" };
const SIDE_TINTS = { Alliance: "route-alliance", Horde: "route-horde" };
const SETTLED_TINTS = { "route-alliance": "route-alliance-bright", "route-horde": "route-horde-bright" };
const TRAVEL_MATCH = 80;
const TRAVEL_HOVER_PX = 7;
const ROUTE_FONT_PX = 18;

const travel = { on: new Set(), data: null, key: null, loading: false, hover: null, picked: null, route: null, lit: [], faint: [] };
const travelGo = $("travel-go");
try { JSON.parse(localStorage.getItem("cc.travelRoutes") || "[]").forEach((k) => { if (k in TRAVEL_KINDS) travel.on.add(k); }); } catch (e) {   }

function travelKey(cat) {
  if (!(cat in TRAVEL_KINDS)) return "";
  const lit = travel.on.has(cat);
  return html`<button class="mob-go" data-routes="${cat}" aria-pressed="${lit ? "true" : "false"}" title="${lit
    ? word("page.travel.routes.hide", { kind: TRAVEL_KINDS[cat] })
    : word("page.travel.routes.show", { kind: TRAVEL_KINDS[cat] })}">${word("page.travel.routes")}</button>`;
}
function toggleTravel(cat) {
  if (travel.on.has(cat)) travel.on.delete(cat); else travel.on.add(cat);
  try { localStorage.setItem("cc.travelRoutes", JSON.stringify([...travel.on])); } catch (e) {   }
  redraw();
}

function refreshTravel() {
  const ticked = [...poi.sides];
  const faction = ticked.length === 1 ? ticked[0] : ticked.length ? "" : app.status?.strs?.faction || "";
  if (travel.key === faction || travel.loading) return;
  const ask = getJson(`/api/travel?faction=${encodeURIComponent(faction)}`, { share: true });
  if (!ask) return;
  travel.loading = true;
  ask.then((d) => {
    travel.data = d;
    travel.key = faction;
    if (!faction) travel.all = d;
    redraw();
  }, () => {}).finally(() => { travel.loading = false; });
}
on("update", refreshTravel);

const sailingClock = { realm: null, lines: {}, pending: false, changes: 0 };
function refreshSailings() {
  const realm = app.who?.realm;
  if (!realm || sailingClock.realm === realm || sailingClock.pending || Date.now() < sailingClock.retry) return;
  const ask = getJson("/api/sailings", { quiet: true });
  if (!ask) return;
  const changes = sailingClock.changes;
  sailingClock.pending = true;
  sailingClock.retry = Date.now() + 5000;
  ask.then((d) => {
    if (d?.realm === app.who?.realm && d.realm === realm && changes === sailingClock.changes) {
      sailingClock.realm = realm;
      sailingClock.lines = d.lines || {};
      redraw();
    }
  }, () => {}).finally(() => { sailingClock.pending = false; });
}
on("snapshot", (snap) => {
  const version = snap.groupServer?.sailingVersion;
  if (version == null || version === sailingClock.version) return;
  sailingClock.version = version;
  sailingClock.changes++;
  sailingClock.realm = null;
  sailingClock.retry = 0;
  refreshSailings();
});
on("update", refreshSailings);

function recordSailing(ride, when, missed = false) {
  const { line, port } = ride.leg, realm = app.who?.realm;
  if (!line || !realm || !Number.isFinite(when)) return;
  const version = ++sailingClock.changes;
  if (missed) delete sailingClock.lines[line];
  const sent = postJson("/api/sailings", { realm, line, port, time: when, missed }, { quiet: true });
  sent?.then((d) => {
    if (app.who?.realm !== realm || version !== sailingClock.changes) return;
    if (sailingClock.realm !== realm) sailingClock.realm = null;
    else if (d.clock) sailingClock.lines[line] = d.clock;
    else delete sailingClock.lines[line];
    redraw();
  }, () => { sailingClock.realm = null; });
}

function sailingPhase(net, leg, now) {
  const clock = sailingClock.lines[leg.line];
  if (!clock || sailingClock.realm !== app.who?.realm || now < clock.time) return;
  const legs = net.crossings.filter((l) => l.line === leg.line);
  const cycle = clock.cycle, nominal = legs.reduce((n, l) => n + l.period, 0);
  if (!legs[clock.stop] || !(cycle > 0) || Math.abs(cycle - nominal) > 5) return;
  const offset = (port) => legs.slice(0, port).reduce((n, l) => n + l.period, 0);
  const elapsed = now - clock.time - (offset(leg.port) - offset(clock.stop)) * cycle / nominal;
  const since = (elapsed % cycle + cycle) % cycle;
  const prev = legs.at(leg.port - 1), dwell = prev.period * cycle / nominal - prev.seconds;
  const dep = cycle - since;
  return { since, dep, arrival: dep - dwell, docked: dep <= dwell };
}

const sailingTime = (seconds) => {
  const s = Math.ceil(seconds);
  return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0");
};

function sailingProgress(seconds, duration) {
  if (seconds <= 0) return 0;
  if (seconds >= duration) return 1;
  const ramp = Math.min(30, duration / 2);
  const t = Math.min(seconds, duration - seconds);
  const distance = (t < ramp ? t * t / (2 * ramp) : t - ramp / 2) / (duration - ramp);
  return seconds <= duration / 2 ? distance : 1 - distance;
}

function sailingConfidence(line, now) {
  const clock = sailingClock.realm === app.who?.realm && sailingClock.lines[line];
  if (!clock || !Number.isFinite(clock.time)) return null;
  return Math.max(0, Math.min(1, 1 - (now - clock.time) / (3 * 3600)));
}

function drawSailingMark(g, x, y, side, mark, confidence) {
  const r = Math.min(8, 5 + side / 60);
  const aft = side * .17, across = side * (mark.kind === "boat" ? .108 : .15) + 1;
  const c = Math.cos(mark.angle), s = Math.sin(mark.angle);
  g.save();
  g.translate(Math.round(x - aft*c - across*s), Math.round(y - aft*s + across*c));
  g.globalAlpha *= confidence ? .38 + .62 * confidence : .88;
  g.fillStyle = tint("panel-deep", .94);
  g.beginPath();
  g.arc(0, 0, r, 0, 2 * Math.PI);
  g.fill();
  g.strokeStyle = tint("bronze-light");
  g.lineWidth = .8;
  g.stroke();
  if (confidence) {
    g.strokeStyle = tint("leaf-green");
    g.lineWidth = r * .31;
    g.lineCap = g.lineJoin = "round";
    g.beginPath();
    g.moveTo(-.52 * r, 0);
    g.lineTo(-.16 * r, .37 * r);
    g.lineTo(.53 * r, -.42 * r);
    g.stroke();
  } else {
    g.fillStyle = tint("gold-bright");
    g.font = `bold ${Math.round(1.7 * r)}px sans-serif`;
    g.textAlign = "center";
    g.textBaseline = "middle";
    g.fillText("?", 0, .08 * r);
  }
  g.restore();
}

function drawTimetable(size, scale) {
  if (!app.who?.realm || app.dungeon || app.replayYou || sailingClock.realm !== app.who.realm) return;
  const map = app.displayMap, now = Date.now() / 1000, labels = [], networks = crossingNetwork();
  let moving = false, departure = Infinity;
  for (const kind of ["boat", "zeppelin"]) {
    const net = networks?.[kind], visible = kindShown(kind) && travel.data?.[kind]?.crossings;
    for (const leg of net?.crossings || []) {
      const phase = sailingPhase(net, leg, now);
      if (!phase) continue;
      const from = net.stops[leg.from], to = net.stops[leg.to];
      const dock = visible && visible.some((l) => l.line === leg.line && l.port === leg.port) &&
        worldToFrac(map, from, app.maps, worldRound(map));
      if (dock) {
        const [x,y] = toScreen(...dock, size, scale, map);
        if (x >= 0 && x < W && y >= 0 && y < H) {
          const arrival = phase.docked ? "Docked" : "Arr ~" + sailingTime(phase.arrival);
          labels.push({ x, y, text: arrival + "   Dep ~" + sailingTime(phase.dep) });
        }
      }
      if (leg.line === app.crossing?.leg.line || (!phase.docked && phase.since >= leg.seconds)) continue;
      const progress = phase.docked ? 0 : sailingProgress(phase.since, leg.seconds);
      const ride = { ...crossingTrack(leg.track), leg, from, to };
      const path = crossingPath(ride, map, size);
      let mark;
      if (path) {
        const pts = path.map(([x,y]) => toScreen(x, y, size, scale, map)), cum = lengths(pts);
        mark = pointAt(pts, cum, cum.at(-1) * progress);
      } else {
        const at = ride.total * progress;
        const i = ride.yards.findIndex((v,j) => j && j !== ride.split && v >= at);
        if (i < 1) continue;
        const [inst,n,w] = ride.track[i-1], [,n2,w2] = ride.track[i];
        const f = (at - ride.yards[i-1]) / (ride.yards[i] - ride.yards[i-1] || 1);
        const p = worldToFrac(map, {inst,n:n+(n2-n)*f,w:w+(w2-w)*f}, app.maps, worldRound(map));
        if (!p) continue;
        const [x,y] = toScreen(...p, size, scale, map);
        mark = { x, y, angle: Math.atan2(n-n2, w-w2) + app.view.rot };
      }
      if (!mark || mark.x < -72 || mark.x > W+72 || mark.y < -72 || mark.y > H+72) continue;
      drawVehicle({ ...mark, kind, line: leg.line }, yardPx(map, size, scale));
      moving ||= !phase.docked;
      if (phase.docked) departure = Math.min(departure, phase.dep * 1000);
    }
  }
  if (labels.length) {
    ctx.save();
    ctx.font = "bold 12px sans-serif";
    ctx.textAlign = "left";
    ctx.textBaseline = "middle";
    const placed = [];
    for (const label of labels) {
      const w = ctx.measureText(label.text).width + 16;
      const x = Math.max(2, label.x + w + 23 > W ? label.x - w - 20 : label.x + 20);
      let y = Math.max(12, Math.min(H-12, label.y - 20));
      const step = y < H/2 ? 23 : -23;
      while (placed.some((p) => Math.abs(p.y-y) < 23 && p.x < x+w && x < p.x+p.w)) y += step;
      placed.push({ x, y, w });
      ctx.fillStyle = "rgba(7,19,25,0.93)";
      ctx.fillRect(x, y-10, w, 20);
      ctx.fillStyle = tint("gold");
      ctx.fillText(label.text, x+8, y);
    }
    ctx.restore();
  }
  redrawIn(moving ? 160 : Math.min(departure, labels.length ? 1000 : Infinity));
}

const departures = new Map();
const DECK_YARDS = 45;
const crossingLoading = (ride) => ride.split > 0 && !ride.last.across &&
  ride.last.at >= ride.yards[Math.max(0, ride.split - 2)] - DECK_YARDS;

function crossingNetwork() {
  const d = travel.data;
  if (!travel.all && !travel.request && (d?.boat?.crossings || d?.zeppelin?.crossings)) {
    const ask = getJson("/api/travel?faction=", { share: true });
    if (ask) travel.request = ask.then((all) => { travel.all = all; redraw(); }, () => {}).finally(() => { travel.request = null; });
  }
  return travel.all || d;
}

function boardCrossing(p, now) {
  const networks = crossingNetwork();
  let best = null;
  for (const kind of ["boat", "zeppelin"]) {
    const net = networks?.[kind];
    for (const leg of net?.crossings || []) {
      const from = net.stops[leg.from], to = net.stops[leg.to];
      if (!from || !to || !leg.track?.length || !(leg.seconds > 0) || from.inst !== p.inst) continue;
      const d = Math.hypot(p.n - from.n, p.w - from.w);
      let start = departures.get(leg);
      if (d > 180) { departures.delete(leg); continue; }
      if ((!start || start.character !== app.character) && d <= TRAVEL_MATCH) {
        start = { ...crossingTrack(leg.track), kind, leg, from, to, character: app.character };
        departures.set(leg, start);
      }
      if (!start || start.character !== app.character) continue;
      const pos = crossingPosition(start, p);
      if (!pos || pos.off > DECK_YARDS || pos.across) { departures.delete(leg); continue; }
      const dt = (now - start.time) / 1000, speed = app.state.speed;
      if (!start.last || pos.at < start.last.at - 5 || dt > 4 || dt < 0 || (start.moves && now - start.moved > 2500)) {
        start.origin = pos.at;
        start.moves = start.personal = 0;
        start.moved = now;
      } else {
        if (!start.moves && !speed && !start.speed) start.personal = 0;
        start.personal += Math.max(start.speed, speed) * dt;
        if (pos.at > start.last.at + 0.05) {
          if (pos.at - start.last.at > 15 + dt * 60) { departures.delete(leg); continue; }
          if (!start.moves) start.depart = now;
          start.moved = now;
          start.moves++;
        }
      }
      const phase = sailingPhase(net, leg, Date.now() / 1000);
      if (phase?.docked && phase.dep <= 8 && d < 30 && !speed) start.waiting = now;
      if (phase && phase.since > 18 && phase.since < 30 && now - start.waiting < 38000 && d < 30 && !speed &&
          !start.moves && [app.route, app.tracks?.epic?.route].some((r) => r?.legs?.find((l) => l.line)?.line === leg.line)) {
        recordSailing(start, Date.now() / 1000, true);
      }
      start.time = now;
      start.speed = speed;
      start.last = pos;
      const moved = pos.at - start.origin;
      if (start.moves >= 2 && moved >= 35 && moved - start.personal >= 30 && (!best || pos.off < best.last.off)) best = start;
    }
  }
  if (!best) return;
  departures.clear();
  const v = app.view;
  const placed = regionOf(best.from.inst, app.maps) && regionOf(best.to.inst, app.maps);
  if (followingYou() && !app.replayYou && !v.backTo && placed) {
    best.before = { zoom: v.zoom, world: v.world, continent: v.continent, zoneZoom: v.zoneZoom };
    v.zoneZoom = v.zoom;
    v.world = best.from.inst !== best.to.inst || !continentMap(best.from.inst);
    v.continent = v.world ? null : "crossing";
    app.band.pull = 0;
  }
  best.started = now;
  best.forward = 0;
  best.deckSpeed = (best.last.at - best.origin) * 1000 / Math.max(1000, now - best.depart);
  recordSailing(best, (Date.now() - (now - best.depart)) / 1000);
  app.crossing = best;
  redraw();
}

function finishCrossing() {
  const ride = app.crossing;
  departures.clear();
  if (!ride) return;
  if (ride.before) Object.assign(app.view, ride.before);
  app.crossing = null;
  redraw();
}

function updateCrossing(now = performance.now()) {
  const ride = app.crossing, state = app.state;
  if (app.dungeon || state?.flags?.taxi || state?.flags?.dead || state?.flags?.ghost ||
      (ride && (ride.character !== app.character || now - ride.started > ride.leg.seconds * 1000 + 30000))) {
    return finishCrossing();
  }
  const p = app.link?.ok && playerWorld();
  if (!ride) {
    if (!p || !Number.isFinite(state.speed) || state.speed < 0) return departures.clear();
    return boardCrossing(p, now);
  }
  const pos = p && crossingPosition(ride, p);
  if (p && (!pos || pos.off > DECK_YARDS || pos.at < ride.last.at - DECK_YARDS)) return finishCrossing();
  if (p && p.inst === ride.to.inst && Math.hypot(p.n - ride.to.n, p.w - ride.to.w) < 20) {
    if (!ride.docking || Math.hypot(p.n - ride.docking.n, p.w - ride.docking.w) > 0.5) {
      ride.docking = { n: p.n, w: p.w, time: now };
    }
    if (state.speed > 0 || now - ride.docking.time >= 1500) return finishCrossing();
  } else ride.docking = null;
  if (pos && state.speed > 0 && !crossingLoading(ride)) {
    const walk = ride.walking ??= { since: now, at: pos.at, time: now, yards: 0 };
    walk.yards += state.speed * (now - walk.time) / 1000;
    walk.time = now;
    if (now - walk.since > 3000) {
      if (pos.at - walk.at <= walk.yards + 2) return finishCrossing();
      ride.walking = null;
    }
  } else ride.walking = null;
  if (pos && (pos.at > ride.last.at || (pos.across && !ride.last.across))) {
    const dt = (now - ride.time) / 1000;
    if (dt > 0 && dt < 2 && pos.across === ride.last.across) {
      const along = pos.at - ride.last.at;
      if (state.speed > 0) {
        const step = Math.min(state.speed * dt, Math.max(-state.speed * dt, along - ride.deckSpeed * dt));
        ride.forward = Math.max(-24, Math.min(24, ride.forward + step));
      } else ride.deckSpeed += (along / dt - ride.deckSpeed) * Math.min(1, dt);
    }
    if (pos.across && !ride.last.across) ride.resume = { time: now, from: crossingProgress(ride, now) };
    ride.last = pos;
    ride.time = now;
  }
  if (now - ride.time > (crossingLoading(ride) ? 30000 : 6000)) return finishCrossing();
  if (ride.before && app.replayYou) {
    Object.assign(app.view, ride.before);
    ride.before = null;
  }
}
on("update", () => updateCrossing());

function crossingProgress(ride, now) {
  const gap = ride.split < 0 ? 0 : Math.min(20, ride.leg.seconds / 5) / ride.leg.seconds;
  const live = ride.last.at / ride.total * (1 - gap) + (ride.last.across ? gap : 0);
  if (ride.resume && now < ride.resume.time + 4000) {
    const t = Math.max(0, now - ride.resume.time) / 4000;
    return ride.resume.from + (live - ride.resume.from) * t * t * (3 - 2 * t);
  }
  const estimate = Math.max(0, now - ride.time) / (1000 * ride.leg.seconds);
  return Math.min(1, live + (crossingLoading(ride) ? Math.min(gap, estimate) : 0));
}

function crossingPath(ride, map, size) {
  const on = (p) => worldToFrac(map, p, app.maps, worldRound(map));
  const a = on(ride.from), b = on(ride.to);
  if (!a || !b) return null;
  if (!ride.leg.curve?.length && ride.split < 0) {
    return [a, ...ride.track.map(([inst, n, w]) => on({ inst, n, w })), b];
  }
  const px = ([x, y]) => [x * size.w, y * size.h];
  return crossingCurve(ride.leg.curve, px(a), px(b)).map(([x, y]) => [x / size.w, y / size.h]);
}

function fitCrossing(size) {
  const path = crossingPath(app.crossing, app.displayMap, size);
  if (!path || !(W && H)) return;
  const xs = path.map(([x]) => x), ys = path.map(([, y]) => y), cv = app.clearShown || clearView();
  const l = Math.min(...xs), r = Math.max(...xs), t = Math.min(...ys), b = Math.max(...ys);
  const fit = Math.min((cv.r - cv.l) / ((r - l) * size.w), (cv.b - cv.t) / ((b - t) * size.h));
  app.view.zoom = Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, fit * (1 - 2 * ROUTE_MARGIN) / Math.min(W / size.w, H / size.h)));
  centreInClear([(l + r) / 2, (t + b) / 2], size, cv);
}

function drawCrossing(size, scale) {
  const ride = app.crossing;
  if (!ride || app.replayYou) return null;
  const map = app.displayMap;
  const path = !ride.before && app.maps[map]?.world && yardPx(map, size, scale) > 0.7
    ? null : crossingPath(ride, map, size);
  if (!path) {
    if (!app.disp) return null;
    const i = ride.yards.findIndex((at, j) => j > 0 && j !== ride.split && at >= ride.last.at &&
      (ride.split < 0 || (j > ride.split) === ride.last.across));
    if (i < 1) return null;
    const [, n, w] = ride.track[i - 1], [, nextN, nextW] = ride.track[i];
    const [x, y] = toScreen(app.disp.x, app.disp.y, size, scale);
    return { x, y, angle: Math.atan2(n - nextN, w - nextW) + app.view.rot, kind: ride.kind, local: true };
  }
  const pts = path.map(([x, y]) => toScreen(x, y, size, scale, map)), cum = lengths(pts);
  const end = cum.at(-1), at = end * crossingProgress(ride, performance.now());
  ctx.save();
  ctx.lineCap = "round";
  ctx.setLineDash([0.1, 13]);
  strokeLine(pts, tint("black", 0.85), 7);
  strokeLine(pts, tint("white", 0.8), 3.5);
  strokeLine(stretch(pts, cum, 0, at), tint("gold"), 5);
  ctx.restore();
  if (crossingLoading(ride) || (ride.resume && performance.now() < ride.resume.time + 4000)) redrawIn(50);
  return { ...pointAt(pts, cum, at), kind: ride.kind };
}

function stopNear(kind, inst, n, w) {
  let best = null, least = TRAVEL_MATCH;
  (travel.data?.[kind]?.stops || []).forEach((s, i) => {
    const d = s.inst === inst ? Math.hypot(s.n - n, s.w - w) : Infinity;
    if (d < least) { least = d; best = i; }
  });
  return best;
}

function stopOfSpot(d) {
  if (!d || !(d.p.cat in TRAVEL_KINDS) || d.map == null) return null;
  const f = fracToWorld(d.map, d.p.x, d.p.y);
  return f ? stopNear(d.p.cat, f.inst, f.n, f.w) : null;
}

function stopsOfSpot(d) {
  const out = [];
  for (const p of d?.p.group || (d ? [d.p] : [])) {
    const kind = p.cat, stop = stopOfSpot({ ...d, p });
    if (stop != null && !out.some((s) => s.kind === kind && s.stop === stop)) out.push({ kind, stop });
  }
  return out.length ? out : null;
}

function travelPlace(d) {
  if (d?.p.cat === "boat") return "";
  const i = stopOfSpot(d);
  return i == null ? "" : travel.data[d.p.cat].stops[i].name;
}

function litStops() {
  const shown = [...travel.hover || [], ...travel.picked?.stops || []]
    .filter((s, i, all) => all.findIndex((o) => o.kind === s.kind && o.stop === s.stop) === i);
  if (shown.length) return shown;
  const g = app.guide;
  if (!g || !(g.cat in TRAVEL_KINDS) || g.wx == null) return null;
  const i = stopNear(g.cat, g.instance, g.wx, g.wy);
  return i == null ? null : [{ kind: g.cat, stop: i }];
}

function routesAvoid(size, scale) {
  const m = app.displayMap === WORLD_MAP ? maelstromOn(app.maps[WORLD_MAP]) : null;
  if (!m) return [];
  const [x, y] = toScreen(m.x, m.y, size, scale, WORLD_MAP);
  return [{ x, y, r: m.r * size.w * scale }];
}

function strokeLine(pts, color, width) {
  ctx.beginPath();
  pts.forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
  ctx.strokeStyle = color; ctx.lineWidth = width;
  ctx.stroke();
}

const FAINT_EDGE = [0.45, 3], FAINT_INK = [0.8, 1.6];
function drawFaintRoute(pts, ink) {
  strokeLine(pts, tint("black", FAINT_EDGE[0]), FAINT_EDGE[1]);
  strokeLine(pts, tint(ink, FAINT_INK[0]), FAINT_INK[1]);
}

function routeBox() {
  const cv = app.clearShown || clearView();
  return { left: cv.l, top: cv.t, right: cv.r, bottom: cv.b };
}

function drawLitRoute(l, taken) {
  const ink = l.tint, box = routeBox(), hovered = travel.route === l.id, measure = (ch) => ctx.measureText(ch).width;
  const named = hovered || l.ours;
  const marks = named ? routeMarks(l.pts, box, l.names, measure, 7, l.settle, ROUTE_FONT_PX, taken)
    || edgeMarks(l.pts, box, l.names, measure, ROUTE_FONT_PX, taken, l.dest) : null;
  const pieces = marks ? piecesOutside(l.pts, marks.gaps) : [l.pts];
  for (const p of pieces) strokeLine(p, tint("black", 0.6), 4.5);
  for (const p of pieces) strokeLine(p, tint(ink, hovered ? 1 : 0.9), hovered ? 3 : 2.5);
  if (!marks) return;
  const { x, y, angle, alpha } = marks.diamond;
  ctx.save();
  ctx.globalAlpha = alpha;
  ctx.translate(x, y); ctx.rotate(angle + Math.PI / 4);
  ctx.fillStyle = tint(ink); ctx.strokeStyle = tint("black", 0.8); ctx.lineWidth = 1.5;
  ctx.fillRect(-4.5, -4.5, 9, 9); ctx.strokeRect(-4.5, -4.5, 9, 9);
  ctx.restore();
  ctx.textAlign = "center"; ctx.textBaseline = "middle"; ctx.lineWidth = 4;
  ctx.strokeStyle = tint("black", 0.85);
  for (const n of marks.names) {
    ctx.fillStyle = tintBetween(ink, SETTLED_TINTS[ink] || "white", n.white);
    ctx.globalAlpha = n.alpha;
    for (const c of n.letters) {
      ctx.save();
      ctx.translate(c.x, c.y); ctx.rotate(c.angle);
      ctx.strokeText(c.ch, 0, 0); ctx.fillText(c.ch, 0, 0);
      ctx.restore();
    }
  }
  ctx.globalAlpha = 1;
}

function tintBetween(from, to, t) {
  if (!t) return tint(from);
  const p = tintRgb(from), q = tintRgb(to);
  return `rgb(${p.map((c, i) => Math.round(c + (q[i] - c) * t)).join(", ")})`;
}

function settleNames(taken) {
  const box = routeBox();
  const band = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ? 0 : SETTLE_BAND;
  travel.lit.filter((l) => l.dest != null)
    .map((l) => { const spot = l.pts[l.dest ? l.pts.length - 1 : 0]; return { l, spot, t: settled(spot, box, band) }; })
    .sort((p, q) => q.t - p.t)
    .forEach(({ l, spot, t }) => {
      const lift = t > 0 ? placeLevel(taken, spot, ctx.measureText(l.names[l.dest]).width, ROUTE_FONT_PX) : -SETTLE_LIFT;
      l.settle = { end: l.dest, t, lift };
    });
}

function drawTravel(size, scale) {
  travel.lit = []; travel.faint = [];
  const key = placeTravelGo(size, scale);
  const d = travel.data;
  if (!d || app.dungeon) return;
  const lit = litStops() || [], up = [Math.sin(app.view.rot), -Math.cos(app.view.rot)], away = routesAvoid(size, scale);
  ctx.save();
  ctx.lineCap = "round"; ctx.lineJoin = "round";
  for (const kind of Object.keys(TRAVEL_KINDS)) {
    const net = d[kind], mine = new Set(lit.filter((s) => s.kind === kind).map((s) => s.stop)), faint = travel.on.has(kind) && !poi.hide.on;
    if (!net || (!faint && !mine.size)) continue;
    const at = net.stops.map((s) => worldOnScreen(s.inst, s.n, s.w, size, scale));
    net.links.forEach(([i, j, side], li) => {
      const active = app.crossing;
      if (active?.kind === kind && !app.replayYou) {
        const same = (s, t) => s.inst === t.inst && s.n === t.n && s.w === t.w;
        if ((same(active.from, net.stops[i]) && same(active.to, net.stops[j])) ||
            (same(active.to, net.stops[i]) && same(active.from, net.stops[j]))) return;
      }
      const on = mine.has(i) || mine.has(j), a = at[i], b = at[j];
      if (!a || !b || (!on && !faint)) return;
      const pts = curve(a, steered(a, bowed(a, b, up), b, away), b);
      const own = on && !(mine.has(i) && mine.has(j)) ? (mine.has(i) ? i : j) : null;
      const names = [i === own ? "" : net.stops[i].name, j === own ? "" : net.stops[j].name];
      const ink = (kind === "flight" && SIDE_TINTS[side]) || TRAVEL_TINTS[kind];
      const route = { id: `${kind}:${li}`, kind, tint: ink, pts, ours: on, names, dest: own == null ? null : i === own ? 1 : 0 };
      if (on || route.id === travel.route) travel.lit.push(route);
      else { travel.faint.push(route); drawFaintRoute(pts, ink); }
    });
  }
  serifFont ||= getComputedStyle(document.documentElement).getPropertyValue("--serif").trim() || "Georgia, serif";
  ctx.font = `${ROUTE_FONT_PX}px ${serifFont}`;
  const taken = key ? [key] : [];
  settleNames(taken);
  travel.lit.forEach((l) => drawLitRoute(l, taken));
  ctx.restore();
}

function travelHover(e) {
  const r = canvas.getBoundingClientRect(), mx = e.clientX - r.left, my = e.clientY - r.top;
  const hover = stopsOfSpot(spotAt(mx, my));
  const onIt = (l) => offLine(l.pts, mx, my) < TRAVEL_HOVER_PX;
  const near = hover ? null : travel.lit.find(onIt) || travel.faint.find(onIt);
  const route = near ? near.id : null;
  if (JSON.stringify(hover) !== JSON.stringify(travel.hover) || route !== travel.route) {
    travel.hover = hover; travel.route = route;
    redraw();
  }
}
canvas.addEventListener("pointermove", travelHover);

function pickTravel(hit) {
  const was = travel.picked, p = hit && spotPlace(hit);
  const at = p && fracToWorld(hit.map ?? app.state?.map, p.x, p.y);
  travel.picked = at ? { hit, stops: stopsOfSpot(hit) || [], at } : null;
  if (travel.picked) travelGo.title = word("page.travel.go", { what: poiWhat(p.cat) });
  if (was || travel.picked) redraw();
  return was;
}

function sameTravelPick(pick, hit) {
  const a = spotPlace(pick.hit), b = spotPlace(hit);
  return (pick.hit.map ?? null) === (hit.map ?? null) && a.cat === b.cat && a.x === b.x && a.y === b.y;
}

function placeTravelGo(size, scale) {
  const pk = travel.picked, box = routeBox();
  const at = pk && !app.dungeon ? worldOnScreen(pk.at.inst, pk.at.n, pk.at.w, size, scale) : null;
  const shown = !!at && at[0] >= box.left && at[0] <= box.right && at[1] >= box.top && at[1] <= box.bottom;
  travelGo.classList.toggle("out", shown);
  travelGo.tabIndex = shown ? 0 : -1;
  if (!shown) return null;
  const left = Math.round(at[0] + POI_SIZE / 2 + 6), top = Math.round(at[1]), h = Number(travelGo.offsetHeight) || 0;
  travelGo.style.left = `${left}px`;
  travelGo.style.top = `${top}px`;
  return { left, right: left + (Number(travelGo.offsetWidth) || 0), top: top - h / 2, bottom: top + h / 2 };
}
travelGo.addEventListener("click", () => { if (travel.picked) guideToMapSpot(travel.picked.hit); });
canvas.addEventListener("pointerleave", () => {
  if (!travel.hover && !travel.route) return;
  travel.hover = null; travel.route = null;
  redraw();
});
