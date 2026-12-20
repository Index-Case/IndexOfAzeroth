// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
"use strict";

const PVP_REFRESH_MS = 30000;
const PVP_ICONS = { skull: "inv_misc_bone_humanskull_01", group: "inv_misc_groupneedmore", kb: "achievement_bg_killingblow_most",
  melee: "ability_meleedamage", revenge: "ability_warrior_revenge", ambush: "ability_rogue_ambush", duel: "ability_dualwield",
  one: "ability_warrior_challange", notice: "inv_misc_note_01" };
const pv = { open: false, data: null, failed: false, search: "", timer: 0, fight: null, shown: null, fightFailed: false,
  origin: null, ...keptOr("cc.pvp", {}) };
pv.filter = PVP_FILTERS.includes(pv.filter) ? pv.filter : "all";
pv.by = PVP_GROUPINGS.includes(pv.by) ? pv.by : "class";
pv.bgs = pv.bgs === true;
pv.autos = pv.autos !== false;
const PV_PARTS = ["progress", "record", "breakdown"];
if (!PV_PARTS.includes(pv.part) && pv.part !== "") {
  pv.part = pv.closed?.record ? (pv.closed.breakdown ? "" : "breakdown") : pv.closed?.breakdown ? "record" : "progress";
}

const keepPvp = () => keepIn("cc.pvp", { filter: pv.filter, by: pv.by, bgs: pv.bgs, autos: pv.autos, part: pv.part });
const PV_WORDS = { window: wordsOf("page.pvp.window"), stats: wordsOf("page.pvp.stats"), filters: wordsOf("page.pvp.filters"),
  table: wordsOf("page.pvp.table"), notice: wordsOf("page.pvp.notice"), fight: wordsOf("page.pvp.fight") };
const pvW = (key, fill) => { const dot = key.indexOf("."); return fillWords(PV_WORDS[key.slice(0, dot)]?.[key.slice(dot + 1)], fill) ?? ""; };
const pvCount = (key, n) => pvW(n === 1 && pvW(`${key}.one`) ? `${key}.one` : key, { n });
const pvSide = () => (app.status?.strs?.faction === "Horde" ? "horde" : "alliance");
const pvBanner = () => (pvSide() === "horde" ? "inv_bannerpvp_01" : "inv_bannerpvp_02");
const pvIcon = (name, tip = "", more = "") => (name ? `<img class="pv-ico${more ? ` ${more}` : ""}" src="/icon/${esc(name)}.jpg" alt=""${tip ? ` title="${esc(tip)}"` : ""}>` : "");
const pvFileIcon = (fid, tip = "") => (fid ? `<img class="pv-ico" src="/fileicon/${+fid}.jpg" alt=""${tip ? ` title="${esc(tip)}"` : ""}>` : "");
const pvClassIcon = (cls, tip = "") => (CLASS_ICONS[cls] ? pvIcon(`classicon_${CLASS_ICONS[cls]}`, tip) : "");
const pvName = (name, clsName) => `<span class="pv-name"${CLASS_COLORS[clsName] ? ` style="color:${esc(CLASS_COLORS[clsName])}"` : ""}>${esc(name || "")}</span>`;
const pvZone = (r) => r.bg?.name || r.zone || app.maps?.[r.map]?.name || "";
const pvDate = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short" });
const pvClock = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit" });
const pvWhen = (t) => `${pvDate.format(t * 1000)} ${pvClock.format(t * 1000)}`;
const pvWL = (rec) => `<span class="pv-w">${esc(pvW("stats.won.short", { n: rec.wins }))}</span> <span class="pv-l">${esc(pvW("stats.lost.short", { n: rec.losses }))}</span>`;


function pvLevel(o, me) {
  if (o?.level) return `<span class="pv-lvl"${me ? ` style="color:${levelColor(o.level, false, me)}"` : ""}>${o.level}</span>`;
  if (o?.least) return `<span class="pv-lvl pv-floor" title="${esc(pvW("table.level.floor.tip", { level: o.least }))}">${esc(pvW("table.level.floor", { level: o.least }))}</span>`;
  return `<span class="pv-lvl pv-floor" title="${esc(pvW("table.level.none.tip"))}">${esc(pvW("table.level.none"))}</span>`;
}

const pvSideCount = (n, tip) => `<span class="pv-count" title="${esc(tip)}">${pvIcon(PVP_ICONS.group)}${n}</span>`;
const pvSkull = (side) => pvIcon(PVP_ICONS.skull, pvW(`table.skull.${side}.tip`), "pv-skull");

function pvLevelTd(r, side, body) {
  const ok = r.honourable?.[side === "you" ? "them" : "you"];
  const kind = ok == null || !body ? "" : ok ? "honour" : "dishonour";
  return `<td class="pv-lvl-cell${kind ? ` pv-${kind}able` : ""}"${kind ? ` title="${esc(pvW(`table.level.${side}.${kind}.tip`))}"` : ""}>${body}</td>`;
}

function pvYouCell(r) {
  return `${r.you?.level ? `<span class="pv-lvl">${r.you.level}</span>` : pvLevel(null)}${r.attackers > 1 ? pvSideCount(r.attackers,pvW("table.count.you.tip", { theirs: r.attackers })) : ""}${r.skull === "you" ? pvSkull("you") : ""}`;
}

const pvTheirCell = (r) => (r.opp ? `${pvLevel(r.opp, r.you?.level)}${r.skull === "them" ? pvSkull("them") : ""}` : "");

function pvResultCell(r) {
  const key = r.duel ? `duel.${r.outcome}` : r.outcome;
  const look = r.duel ? "duel" : { won: "won", lost: "lost", guards: "guards" }[r.outcome] || "away";
  const tip = r.duel ? pvW("table.duel.tip") : pvW(`table.${r.outcome}.tip`);
  const count = r.one ? `<span class="pv-one" title="${esc(pvW("table.one.tip"))}">${esc(pvW("table.one"))}</span>`
    : `<span class="pv-heads">${esc(pvW("table.count", { ours: r.ours, theirs: r.theirs }))}</span>`;
  return `<span class="pv-out ${look}" title="${esc(tip)}">${esc(pvW(`table.${key}`))}</span>${count}${r.duel ? pvIcon(PVP_ICONS.duel, tip) : ""}${r.revenge ? pvIcon(PVP_ICONS.revenge, pvW(`table.revenge.${r.revenge}.tip`)) : ""}${r.onMob ? pvIcon(PVP_ICONS.ambush, pvW("table.mob.tip")) : ""}`;
}

function pvOpponentCell(r) {
  const o = r.opp;
  if (!o) return "";
  const who = [o.title, o.name, o.guild ? `<${o.guild}>` : ""].filter(Boolean).join(" ");
  return `${pvClassIcon(o.cls, o.clsName || "")}${o.race?.icon ? pvIcon(o.race.icon, o.race.name) : ""}<span title="${esc(who)}">${pvName(o.name, o.clsName)}</span>${r.ours > 1 ? pvSideCount(r.ours,pvW("table.count.them.tip", { ours: r.ours })) : ""}`;
}

function pvKillCell(r) {
  const k = r.kb;
  if (!k) return "";
  if (!k.by) return esc(pvW("table.kb.unknown"));
  if (!k.confirmed) {
    const name = k.by === "you" ? pvW("table.kb.you") : k.name;
    return `<span class="pv-dim" title="${esc(pvW("fight.seq.last-hit.tip"))}">${esc(name ? pvW("table.kb.last-hit", { name }) : pvW("table.kb.unknown"))}</span>`;
  }
  const who = k.by === "you" ? `<span class="pv-name">${esc(pvW("table.kb.you"))}</span>`
    : k.by === "npc" ? `<span class="pv-name" title="${esc(k.name || "")}">${esc(pvW("table.kb.guards"))}</span>`
      : pvName(k.name || pvW("table.kb.unknown"), k.clsName);
  const spell = k.swing ? pvIcon(PVP_ICONS.melee, pvW("table.kb.melee")) : pvIcon(pv.data?.icons?.[k.spell], k.spell || "");
  return `${spell}${who}`;
}

function pvWhereCell(r) {
  if (r.bg) return `${pvFileIcon(r.bg.icon, pvW("table.bg.tip", { zone: r.bg.name }))}<span class="pv-bg">${esc(r.bg.name)}</span>`;
  return esc(pvZone(r));
}

const pvHonourCell = (r) => (r.honour ? `${pvIcon(`pvpcurrency-honor-${pvSide()}`)}${esc(pvW("table.honour.value", { n: r.honour }))}` : "");

function pvRow(r) {
  const when = pvWhen(r.t);
  const name = [when, r.opp?.name, pvW(`table.${r.duel ? "duel." : ""}${r.outcome}`), pvZone(r)].filter(Boolean).join(", ");
  return `<tr class="pv-row ${r.one ? "one" : ""}" data-fight="${esc(r.id)}" title="${esc(pvW("fight.open.tip"))}"><td class="pv-when"><button class="fight-open" id="pv-row-${esc(r.id)}" aria-label="${esc(name)}">${esc(when)}</button></td>
    ${pvLevelTd(r, "you", pvYouCell(r))}${pvLevelTd(r, "them", pvTheirCell(r))}
    <td class="pv-result">${pvResultCell(r)}</td><td class="pv-opp">${pvOpponentCell(r)}</td><td class="pv-kb">${pvKillCell(r)}</td>
    <td class="pv-time">${esc(pvW("table.seconds", { n: Math.round(r.secs) }))}</td><td class="pv-where">${pvWhereCell(r)}</td>
    <td class="pv-honour">${pvHonourCell(r)}</td></tr>`;
}

function pvSearchText(r) {
  const o = r.opp || {};
  return [...r.foes.map((f) => f.name), o.clsName, o.race?.name, o.level || o.least, o.guild, pvZone(r),
    pvW(`table.${r.duel ? `duel.${r.outcome}` : r.outcome}`)].filter((x) => x != null).join(" ");
}


const pvTile = (label, value, sub = "", tip = "", icon = "") => `<div class="pv-tile"${tip ? ` tabindex="0" data-pv-tip title="${esc(tip)}"` : ""}>
  <span class="pv-tile-n">${icon}${value}</span><span class="pv-tile-label">${esc(label)}</span>${sub ? `<span class="pv-tile-sub">${sub}</span>` : ""}</div>`;

const pvFocusTip = (tip) => `tabindex="0" data-pv-tip title="${esc(tip)}" aria-label="${esc(tip)}"`;
const pvNote = (label, body, tip) => `<div class="pv-note" ${tip ? pvFocusTip(tip) : ""}><span class="pv-note-label">${esc(label)}</span><span class="pv-note-body">${body}</span></div>`;

function pvPlayerStat(label, most, line) {
  if (!most) return pvNote(label, `<small>${esc(pvW("stats.nobody"))}</small>`);
  const count = pvCount(line, most.n);
  return pvNote(label, `${pvClassIcon(most.opp.cls, most.opp.clsName || "")}${pvName(most.opp.name, most.opp.clsName)}<small>${esc(count)}</small>`,
    [label, most.opp.name, count].join("\n"));
}

function pvSpellStat(label, s) {
  if (!s) return pvNote(label, `<small>${esc(pvW("stats.nobody"))}</small>`);
  const amount = pvW("stats.spell.line", { n: num(s.n) });
  return pvNote(label, `${pvIcon(pv.data?.icons?.[s.spell])}<span class="pv-name">${esc(s.spell)}</span><small>${esc(amount)}</small>`,
    [label, s.spell, amount].join("\n"));
}

const pvRateColor = (rate) => (rate < 50 ? tintBetween("zero", "gold", rate / 50) : tintBetween("gold", "quest-green", (rate - 50) / 50));
const pvRate = (rate) => (rate == null ? "" : `<span class="pv-rate" style="color:${pvRateColor(rate)}">${esc(pvW("stats.rate.value", { rate }))}</span>`);
const pvRecord = (rec) => `${pvWL(rec)} ${pvRate(pvpRate(rec))}`;
function pvRateBar(rec) {
  const rate = pvpRate(rec);
  return `<span class="pv-bar">${rate == null ? "" : `<i style="width:${rate}%;background:${pvRateColor(rate)}"></i>`}</span>`;
}

function pvChip(g) {
  const name = [g.clsName, g.race?.name].filter(Boolean).join(" "), rate = pvpRate(g);
  return `<span class="pv-chip" style="--rate:${pvRateColor(rate ?? 0)}" title="${esc(pvW("stats.chip.tip", { name, wins: g.wins, losses: g.losses }))}">${g.cls ? pvClassIcon(g.cls) : ""}${g.race?.icon ? pvIcon(g.race.icon) : g.race ? `<span class="pv-chip-word">${esc(g.race.name)}</span>` : ""}${pvRate(rate)}</span>`;
}

const pvBreakRow = (label, parts, nameOf) => (parts.length ? `<span class="pv-break-label">${esc(label)}</span>${parts.map((g) =>
  `<span class="pv-break-cell" title="${esc(pvW("stats.group.tip", { name: nameOf(g), wins: g.wins, losses: g.losses }))}"><span class="pv-break-name">${esc(nameOf(g))}</span>
    <span class="pv-break-rec">${pvRecord(g)}</span>${pvRateBar(g)}</span>`).join("")}` : "");

function pvTakenHtml(taken) {
  const total = taken.reduce((a, x) => a + x.n, 0);
  const color = (x) => (x.school === "rest" ? "var(--pewter)" : `var(--school-${PF_SCHOOLS[x.school]})`);
  const parts = taken.map((x) => ({ ...x, name: pvW(`stats.school.${x.school}`), share: Math.round((x.n / total) * 100) }));
  const body = taken.length ? `<span class="pf-bar pv-taken-bar">${parts.map((x) => `<i style="flex:${x.n};background:${color(x)}" title="${esc(pvW("stats.taken.tip", { name: x.name, n: num(x.n), share: x.share }))}"></i>`).join("")}</span>
    <span class="pv-taken-key">${parts.map((x) => `<span title="${esc(pvW("stats.taken.tip", { name: x.name, n: num(x.n), share: x.share }))}"><i style="background:${color(x)}"></i>${esc(x.name)} ${x.share}%</span>`).join("")}</span>`
    : `<small>${esc(pvW("stats.nobody"))}</small>`;
  return `<div class="pv-note pv-taken"><span class="pv-note-label">${esc(pvW("stats.school"))}</span>${body}</div>`;
}

function pvRecordHtml(s) {
  const rate = s.rate == null ? `<span class="pv-dim">${esc(pvW("stats.rate.none"))}</span>` : pvRate(s.rate);
  const seconds = (n, key) => n == null ? `<span class="pv-dim">${esc(pvW(key))}</span>` : esc(pvW("stats.seconds", { n }));
  const record = [pvTile(pvW("stats.wins"), `<span class="pv-w">${s.record.wins}</span>`), pvTile(pvW("stats.losses"), `<span class="pv-l">${s.record.losses}</span>`),
    pvTile(pvW("stats.rate"), rate)].join("");
  const details = [pvTile(pvW("stats.one"), `<span class="pv-tile-rec">${pvRecord(s.one)}</span>`, "", "", pvIcon(PVP_ICONS.one)),
    pvTile(pvW("stats.kbs"), s.kbs, "", "", pvIcon(PVP_ICONS.kb)), pvTile(pvW("stats.assists"), s.assists, "", pvW("stats.assists.tip")),
    pvTile(pvW("stats.ganks"), `<span class="${s.ganks ? "pv-l" : ""}">${s.ganks}</span>`, "", pvW("stats.ganks.tip"), pvIcon(PVP_ICONS.skull)),
    pvTile(pvW("stats.ttk"), seconds(s.ttk, "stats.ttk.none"), esc(pvCount("stats.sample", s.ttkFights)), pvW("stats.ttk.tip")),
    pvTile(pvW("stats.personal"), seconds(s.personalTtk, "stats.personal.none"),
      esc([pvCount("stats.kills", s.kbs), pvCount("stats.sample", s.personalFights)].join(", ")), pvW("stats.personal.tip")),
    pvTile(pvW("stats.honour"), num(s.honour), esc(pvW("stats.honour.today", { n: num(s.today) })), "", pvIcon(`pvpcurrency-honor-${pvSide()}`)),
    pvTile(pvW("stats.streak"), s.streak, esc(pvW("stats.streak.best", { n: s.best })), pvW("stats.streak.tip"))].join("");
  const notes = [pvPlayerStat(pvW("stats.nemesis"), s.nemesis, "stats.nemesis.line"),
    pvPlayerStat(pvW("stats.favourite"), s.favourite, "stats.favourite.line"),
    pvSpellStat(pvW("stats.most"), s.most), pvSpellStat(pvW("stats.least"), s.least), pvTakenHtml(s.taken)].join("");
  return `<div class="pv-tiles"><div class="pv-tile-group record">${record}</div><div class="pv-tile-group details">${details}</div></div>
    <div class="pv-notes">${notes}</div>`;
}

function pvBreakdownHtml(s) {
  const switches = PVP_GROUPINGS.map((by) => `<button class="key small" data-by="${by}" aria-pressed="${pv.by === by}">${esc(pvW(`stats.by.${by}`))}</button>`).join("");
  const chips = s.matchups[pv.by].map(pvChip).join("");
  const breakdown = [
    pvBreakRow(pvW("stats.outnumbered"), s.outnumbered, (g) => (g.key >= 3 ? pvW("stats.outnumbered.more") : pvW("stats.outnumbered.n", { n: g.key }))),
    pvBreakRow(pvW("stats.gap"), s.gap, (g) => pvW(`stats.gap.${g.key}`)),
    pvBreakRow(pvW("stats.zones"), s.zones, (g) => g.key),
    pvBreakRow(pvW("stats.hours"), s.hours, (g) => pvW(`stats.hours.${g.key}`)),
  ].join("");
  return `<div class="pv-matchups"><span class="pv-switch">${switches}</span><span class="pv-chips">${chips}</span></div>
    ${breakdown ? `<div class="pv-break">${breakdown}</div>` : ""}`;
}

function pvStatsHtml(rows) {
  const record = pvpRecord(rows);
  const controls = PV_PARTS.map((name) => `<button class="key small" data-part="${name}" aria-expanded="${pv.part === name}"
    aria-pressed="${pv.part === name}" title="${esc(pvW(name === "progress" ? "stats.progress.tip" : "stats.part.tip"))}">${esc(pvW(`stats.part.${name}`))}</button>`).join("");
  let panel = "", reset = "";
  if (pv.part === "progress" && record.n) {
    pvPrepareProgress(rows);
    panel = `<div id="pv-plot" class="tc-box ck-ends mg-plot" aria-label="${esc(pvW("stats.part.progress"))}" aria-describedby="pv-keys">
      <div id="pv-draw"></div><div class="mg-pick" id="pv-pick" hidden></div></div>
      <div id="pv-keys" class="pv-dim">${esc(pvW("stats.progress.keys"))}</div><div id="pv-point"></div>`;
    reset = `<button class="key small" id="pv-reset" title="${esc(pvW("stats.progress.controls"))}">${esc(pvW("stats.progress.reset"))}</button>`;
  } else if (pv.part === "record") panel = pvRecordHtml(pvpStats(rows, pvZone));
  else if (pv.part === "breakdown") panel = pvBreakdownHtml(pvpStats(rows, pvZone));
  const summary = record.n ? pvRecord(record) : esc(pvW("stats.rate.none"));
  const scope = pvW(pv.bgs ? "stats.scope.bg" : "stats.scope.world");
  return `<div class="pv-summary"><span title="${esc(pvW("stats.scope.tip"))}">${esc(scope)} · ${esc(pvCount("stats.scope.count", record.n))} · ${summary}</span>${controls}${reset}</div>${panel}`;
}


const pvGraph = { data: null, points: [], axis: null, view: null, whole: null, visible: [], selected: null };

function pvRedraw() {
  if (pvGraph.frame) return;
  pvGraph.frame = requestAnimationFrame(() => { pvGraph.frame = null; drawPvProgress(); });
}

function pvPrepareProgress(rows) {
  if (pvGraph.data === pv.data && pvGraph.bgs === pv.bgs) return;
  const points = pvpProgress(rows);
  const first = points[0].t, last = points[points.length - 1].t;
  const gap = Math.max(1, (last - first) * 0.01);
  const whole = { from: first - gap, to: last + gap };
  const keep = pvGraph.data?.char === pv.data.char && pvGraph.bgs === pv.bgs && pvGraph.axis?.zoomed();
  const view = keep ? zoomAbout(pvGraph.view, pvGraph.view.from, 1, whole, 1) : whole;
  Object.assign(pvGraph, { data: pv.data, bgs: pv.bgs, points, whole, view });
  pvGraph.axis = zoomAxis({
    axis: () => $("pv-plot"), box: () => $("pv-pick"),
    view: () => pvGraph.view, whole: () => pvGraph.whole, least: 1, pickLeast: 1,
    show(v) { pvGraph.view = v; pvRedraw(); },
    click(t, e) {
      const id = e.target.closest?.("[data-pv-point]")?.dataset.pvPoint;
      if (id) pfOpen(id, true);
    },
  });
}

function pvMarkPoint(index) {
  const plot = $("pv-plot"), dots = pvGraph.visible;
  const dot = dots[index];
  plot.tabIndex = dot ? 0 : -1;
  if (!dot) {
    for (const attr of ["role", "aria-valuemin", "aria-valuemax", "aria-valuenow", "aria-valuetext"]) plot.removeAttribute(attr);
    $("pv-point").textContent = "";
    return;
  }
  pvGraph.selected = dot.data["pv-point"];
  plot.setAttribute("role", "slider");
  plot.setAttribute("aria-valuemin", 1);
  plot.setAttribute("aria-valuemax", dots.length);
  plot.setAttribute("aria-valuenow", index + 1);
  plot.setAttribute("aria-valuetext", dot.title);
  $("pv-point").textContent = dot.title.split("\n").join(" · ");
  plot.querySelector(".pv-selected")?.classList.remove("pv-selected");
  plot.querySelector(`[data-pv-point="${pvGraph.selected}"]`)?.classList.add("pv-selected");
}

function drawPvProgress() {
  const plot = $("pv-plot");
  if (!pv.open || !plot || pv.part !== "progress" || pv.fight != null || pvGraph.data !== pv.data || !pvGraph.axis) return;
  const width = Math.floor(plot.getBoundingClientRect().width);
  if (!width) return;
  const { points, view, axis } = pvGraph;
  const line = [], dots = [];
  let prior = null;
  for (const point of points) {
    const { row, t, v, wins, losses } = point;
    if (t > view.to) break;
    if (t >= view.from) {
      if (prior != null) {
        if (!line.length) line.push({ t: view.from, v: prior });
        line.push({ t, v: prior });
      }
      line.push({ t, v });
      const title = point.title ||= [pvWhen(t), row.opp?.name, pvW(`table.${row.outcome}`),
        pvW("stats.progress.record", { wins, losses, rate: v })].filter(Boolean).join("\n");
      dots.push({ t, v, title, data: { "pv-point": row.id } });
    }
    prior = v;
  }
  if (prior != null) {
    if (!line.length) line.push({ t: view.from, v: prior });
    line.push({ t: view.to, v: prior });
  }
  const values = { ...valueTicks(100), label: (rate) => pvW("stats.rate.value", { rate }) };
  $("pv-draw").innerHTML = timeChartSvg({ id: "pvp", width, view, line, dots, values,
    plot: Math.round(Math.max(80, Math.min(150, window.innerHeight * 0.13))), scale: timeScale(view.from, view.to, width) });
  $("pv-reset").disabled = !axis.zoomed();
  pvGraph.visible = dots;
  const selected = dots.findIndex((d) => d.data["pv-point"] === pvGraph.selected);
  pvMarkPoint(selected < 0 ? dots.length - 1 : selected);
  if (typeof ckWatchWidth === "function") (pvGraph.watchWidth ||= ckWatchWidth(pvRedraw))(plot);
}

{
  const pane = $("pvp"), over = (e) => e.target.closest?.("#pv-plot");
  let drag = null;
  pane.addEventListener("pointerdown", (e) => {
    if (e.button !== 0 || !over(e)) return;
    drag = over(e);
    pvGraph.axis.down(e);
  });
  pane.addEventListener("wheel", (e) => { if (over(e)) pvGraph.axis.wheel(e); }, { passive: false });
  pane.addEventListener("dblclick", (e) => { if (over(e)) pvGraph.axis.whole(); });
  addEventListener("pointermove", (e) => { if (drag && drag === $("pv-plot")) pvGraph.axis.move(e); });
  addEventListener("pointerup", (e) => {
    if (drag && drag === $("pv-plot")) pvGraph.axis.up(e);
    drag = null;
  });
  addEventListener("pointercancel", () => {
    if (drag && $("pv-pick")) $("pv-pick").hidden = true;
    drag = null;
  });
  addEventListener("resize", pvRedraw);
  pane.addEventListener("keydown", (e) => {
    if (e.target.id !== "pv-plot" || !pvGraph.visible.length) return;
    const last = pvGraph.visible.length - 1, i = Number(e.target.getAttribute("aria-valuenow")) - 1;
    const move = { Home: 0, End: last, ArrowLeft: i - 1, ArrowDown: i - 1, ArrowRight: i + 1, ArrowUp: i + 1 };
    if (e.key !== "Enter" && !Object.hasOwn(move, e.key)) return;
    e.preventDefault();
    if (e.key === "Enter") pfOpen(pvGraph.selected, true);
    else pvMarkPoint(Math.min(last, Math.max(0, move[e.key])));
  });
  pane.addEventListener("focusin", ({ target }) => {
    if (!target.matches?.("[data-pv-tip]:focus-visible")) return;
    const rect = target.getBoundingClientRect();
    titleFor = target;
    titleTip.textContent = titleOf(target);
    titleTip.hidden = false;
    placeTitleTip({ clientX: rect.left, clientY: rect.bottom });
  });
  pane.addEventListener("focusout", ({ target }) => { if (titleFor === target) hideTitleTip(); });
}


function pvNoticeHtml() {
  const off = pv.data?.off || [];
  if (!off.length) return "";
  const at = (t) => new Date(t * 1000).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  const tip = [...off.map(([a, b]) => pvW("notice.stretch", { day: new Date(a * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "short" }), from: at(a), to: at(b) })),
    pvW("notice.how")].join("\n");
  return `<p class="pv-notice" title="${esc(tip)}">${pvIcon(PVP_ICONS.notice)}${esc(pvCount("notice.off", off.length))}</p>`;
}

function pvFiltersHtml() {
  const tabs = PVP_FILTERS.map((f) => `<button class="pv-tab" data-filter="${f}" aria-pressed="${pv.filter === f}">${esc(pvW(`filters.${f}`))}</button>`).join("");
  const set = (on) => `<button class="key small" data-bgs="${on ? 1 : 0}" aria-pressed="${pv.bgs === on}">${esc(word(`page.options.window.${on ? "on" : "off"}`))}</button>`;
  return `<div class="pv-filters"><span class="pv-tabs">${tabs}</span>${searchBox("pv-search", pvW("filters.search"), pv.search)}
    <span class="pv-bgs" title="${esc(pvW("filters.bgs.tip"))}">${esc(pvW("filters.bgs"))}<span class="opt-pair">${set(true)}${set(false)}</span></span></div>`;
}

const PV_COLUMNS = ["when", "you", "theirs", "result", "opponent", "kb", "time", "where", "honour"];
function pvTableHtml(rows) {
  const heads = PV_COLUMNS.map((k) => `<th class="pv-h-${k}">${esc(pvW(`table.${k}`))}</th>`).join("");
  const body = rows.length ? rows.map(pvRow).join("") : `<tr><td colspan="${PV_COLUMNS.length}" class="pv-none">${esc(pvW("filters.nothing"))}</td></tr>`;
  return `<table class="pv-table"><thead><tr>${heads}</tr></thead><tbody>${body}</tbody></table>`;
}

function renderPvp(keepScroll = false) {
  if (!pv.open) return;
  const top = keepScroll && $("pv-body")?.scrollTop;
  const table = keepScroll && $("pv-results")?.scrollTop;
  const left = keepScroll && $("pv-results")?.scrollLeft;
  const stats = keepScroll && $("pv-stats")?.scrollTop;
  const fights = pv.data?.fights || [];
  const opened = pv.fight != null;
  let body;
  if (opened) body = pfBodyHtml();
  else if (!pv.data) body = `<p class="muted">${esc(pv.failed ? pvW("window.failed") : pvW("window.loading"))}</p>`;
  else if (!fights.length) body = `<p class="muted pv-empty">${esc(pvW("window.empty"))}</p>`;
  else {
    const counted = pvpCounted(fights, pv.bgs);
    const shown = pvpShown(fights, pv, pvSearchText, matchesSearch);
    body = `${pvNoticeHtml()}<div class="pv-stats" id="pv-stats">${pvStatsHtml(counted)}</div><div class="pv-list">${pvFiltersHtml()}<div class="pv-scroll" id="pv-results">${pvTableHtml(shown)}</div></div>`;
  }
  const back = opened ? `<button class="key small" id="pv-back" data-back="1" title="${esc(pvW("fight.back.tip"))}">${esc(pvW("fight.back"))}</button>` : "";
  setHtml($("pvp"), `<div class="j-bar"><span class="j-bar-keys">${back}</span><span class="j-bar-title">${esc(pvW("window.title"))}</span>
    <span class="j-bar-end">${helpButton("pvp")}<button class="key small square x-mark" data-close="1" title="${esc(pvW("window.close.tip"))}">&times;</button></span></div>
    <div id="pv-body" class="j-body pv-body${opened ? " pf-body" : ""}">${body}</div>`);
  if (top) $("pv-body").scrollTop = top;
  if (table && $("pv-results")) $("pv-results").scrollTop = table;
  if (left && $("pv-results")) $("pv-results").scrollLeft = left;
  if (stats && $("pv-stats")) $("pv-stats").scrollTop = stats;
  drawPvProgress();
}

function loadPvp(menu) {
  const key = app.character;
  if (pv.for !== key) {
    Object.assign(pv, { for: key, data: null, failed: false, fight: null, shown: null, search: "", origin: null });
    pvGraph.selected = null;
    pvGraph.data = null;
  }
  if (!key) return;
  const request = menu || askPvpHistory();
  if (!request) return;
  pv.request = request;
  const current = () => pv.request === request && key === app.character;
  Promise.resolve(request).then((j) => {
    if (!current() || !j || (key && j.char && key !== j.char)) return;
    pv.data = j;
    pv.failed = false;
    renderPvp(true);
  }, () => {
    if (!current()) return;
    pv.failed = true;
    renderPvp(true);
  });
}

function openPvp(menu) {
  pv.open = true;
  emit("window", "pvp");
  $("pvp").hidden = false;
  loadPvp(menu);
  renderPvp();
  clearInterval(pv.timer);
  pv.timer = setInterval(loadPvp, PVP_REFRESH_MS);
}

function closePvp() {
  pv.open = false;
  clearInterval(pv.timer);
  $("pvp").hidden = true;
}

$("pvp").addEventListener("click", (e) => {
  const b = e.target.closest("button");
  if (!b) return;
  if (b.dataset.close) return closePvp();
  if (b.id === "pv-reset") return pvGraph.axis.whole();
  if (b.dataset.filter) { pv.filter = b.dataset.filter; keepPvp(); return renderPvp(); }
  if (b.dataset.by) { pv.by = b.dataset.by; keepPvp(); return renderPvp(); }
  if (b.dataset.part) { pv.part = pv.part === b.dataset.part ? "" : b.dataset.part; keepPvp(); return renderPvp(); }
  if (b.dataset.bgs) { pv.bgs = b.dataset.bgs === "1"; keepPvp(); return renderPvp(); }
});
$("pvp").addEventListener("input", (e) => {
  if (e.target.id !== "pv-search") return;
  pv.search = e.target.value;
  setHtml($("pv-results"), pvTableHtml(pvpShown(pv.data.fights, pv, pvSearchText, matchesSearch)));
  $("pv-results").scrollTop = 0;
});

on("snapshot", () => {
  if (!pv.open || pv.for === app.character) return;
  loadPvp();
  renderPvp();
});

closable(LAYER.journal, () => pv.open, closePvp);
on("window", (w) => { if (w !== "pvp" && pv.open) closePvp(); });
