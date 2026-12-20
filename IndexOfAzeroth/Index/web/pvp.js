// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
"use strict";

const PVP_REFRESH_MS = 30000;
const PVP_ICONS = { skull: "inv_misc_bone_humanskull_01", group: "inv_misc_groupneedmore", kb: "achievement_bg_killingblow_most",
  melee: "ability_meleedamage", revenge: "ability_warrior_revenge", ambush: "ability_rogue_ambush", duel: "ability_dualwield",
  one: "ability_warrior_challange", notice: "inv_misc_note_01" };
const pv = { open: false, data: null, failed: false, search: "", timer: 0, fight: null, shown: null, fightFailed: false,
  scroll: 0, ...keptOr("cc.pvp", {}) };
pv.filter = PVP_FILTERS.includes(pv.filter) ? pv.filter : "all";
pv.by = PVP_GROUPINGS.includes(pv.by) ? pv.by : "class";
pv.bgs = pv.bgs === true;
pv.autos = pv.autos !== false;
pv.closed = { record: pv.closed?.record === true, breakdown: pv.closed?.breakdown === true };

const keepPvp = () => keepIn("cc.pvp", { filter: pv.filter, by: pv.by, bgs: pv.bgs, autos: pv.autos, closed: pv.closed });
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
const pvWhen = (t) => { const d = new Date(t * 1000);
  return `${d.toLocaleDateString("en-GB", { day: "numeric", month: "short" })} ${d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })}`; };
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
  const who = k.by === "you" ? `<span class="pv-name">${esc(pvW("table.kb.you"))}</span>`
    : k.by === "npc" ? `<span class="pv-name" title="${esc(k.name || "")}">${esc(pvW("table.kb.guards"))}</span>`
      : k.by ? pvName(k.name, k.clsName)
        : `<span class="pv-name">${esc(pvW("table.kb.fall"))}</span>`;
  const spell = k.swing ? pvIcon(PVP_ICONS.melee, pvW("table.kb.melee")) : pvIcon(pv.data?.icons?.[k.spell], k.spell || "");
  return `${spell}${who}`;
}

function pvWhereCell(r) {
  if (r.bg) return `${pvFileIcon(r.bg.icon, pvW("table.bg.tip", { zone: r.bg.name }))}<span class="pv-bg">${esc(r.bg.name)}</span>`;
  return esc(pvZone(r));
}

const pvHonourCell = (r) => (r.honour ? `${pvIcon(`pvpcurrency-honor-${pvSide()}`)}${esc(pvW("table.honour.value", { n: r.honour }))}` : "");

function pvRow(r) {
  return `<tr class="pv-row ${r.one ? "one" : ""}" data-fight="${esc(r.id)}" title="${esc(pvW("fight.open.tip"))}"><td class="pv-when">${esc(pvWhen(r.t))}</td>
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


const pvTile = (label, value, sub = "", tip = "", icon = "") => `<div class="pv-tile"${tip ? ` title="${esc(tip)}"` : ""}>
  <span class="pv-tile-n">${icon}${value}</span><span class="pv-tile-label">${esc(label)}</span>${sub ? `<span class="pv-tile-sub">${sub}</span>` : ""}</div>`;

const pvNote = (label, body) => `<div class="pv-note"><span class="pv-note-label">${esc(label)}</span><span class="pv-note-body">${body}</span></div>`;

function pvPlayerStat(label, most, line) {
  return pvNote(label, most ? `${pvClassIcon(most.opp.cls, most.opp.clsName || "")}${pvName(most.opp.name, most.opp.clsName)}<small>${esc(pvCount(line, most.n))}</small>`
    : `<small>${esc(pvW("stats.nobody"))}</small>`);
}

function pvSpellStat(label, s) {
  return pvNote(label, s ? `${pvIcon(pv.data?.icons?.[s.spell], s.spell)}<span class="pv-name">${esc(s.spell)}</span><small>${esc(pvW("stats.spell.line", { n: num(s.n) }))}</small>`
    : `<small>${esc(pvW("stats.nobody"))}</small>`);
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

function pvStatsHtml(rows) {
  const s = pvpStats(rows, pvZone);
  const rate = s.rate == null ? `<span class="pv-dim">${esc(pvW("stats.rate.none"))}</span>` : pvRate(s.rate);
  const ttk = s.ttk == null ? `<span class="pv-dim">${esc(pvW("stats.ttk.none"))}</span>` : esc(pvW("stats.seconds", { n: s.ttk }));
  const record = [pvTile(pvW("stats.wins"), `<span class="pv-w">${s.record.wins}</span>`), pvTile(pvW("stats.losses"), `<span class="pv-l">${s.record.losses}</span>`),
    pvTile(pvW("stats.rate"), rate)].join("");
  const details = [pvTile(pvW("stats.one"), `<span class="pv-tile-rec">${pvRecord(s.one)}</span>`, "", "", pvIcon(PVP_ICONS.one)),
    pvTile(pvW("stats.kbs"), s.kbs, "", "", pvIcon(PVP_ICONS.kb)), pvTile(pvW("stats.assists"), s.assists, "", pvW("stats.assists.tip")),
    pvTile(pvW("stats.ganks"), `<span class="${s.ganks ? "pv-l" : ""}">${s.ganks}</span>`, "", pvW("stats.ganks.tip"), pvIcon(PVP_ICONS.skull)),
    pvTile(pvW("stats.ttk"), ttk, "", pvW("stats.ttk.tip")),
    pvTile(pvW("stats.honour"), num(s.honour), esc(pvW("stats.honour.today", { n: num(s.today) })), "", pvIcon(`pvpcurrency-honor-${pvSide()}`)),
    pvTile(pvW("stats.streak"), s.streak, esc(pvW("stats.streak.best", { n: s.best })), pvW("stats.streak.tip"))].join("");
  const notes = [pvPlayerStat(pvW("stats.nemesis"), s.nemesis, "stats.nemesis.line"),
    pvPlayerStat(pvW("stats.favourite"), s.favourite, "stats.favourite.line"),
    pvSpellStat(pvW("stats.most"), s.most), pvSpellStat(pvW("stats.least"), s.least), pvTakenHtml(s.taken)].join("");
  const switches = PVP_GROUPINGS.map((by) => `<button class="key small" data-by="${by}" aria-pressed="${pv.by === by}">${esc(pvW(`stats.by.${by}`))}</button>`).join("");
  const chips = s.matchups[pv.by].map(pvChip).join("");
  const breakdown = [
    pvBreakRow(pvW("stats.outnumbered"), s.outnumbered, (g) => (g.key >= 3 ? pvW("stats.outnumbered.more") : pvW("stats.outnumbered.n", { n: g.key }))),
    pvBreakRow(pvW("stats.gap"), s.gap, (g) => pvW(`stats.gap.${g.key}`)),
    pvBreakRow(pvW("stats.zones"), s.zones, (g) => g.key),
    pvBreakRow(pvW("stats.hours"), s.hours, (g) => pvW(`stats.hours.${g.key}`)),
  ].join("");
  const part = (name, html) => {
    const shut = pv.closed[name];
    return `<div class="pv-part${shut ? " closed" : ""}"><div class="pv-part-body">${shut ? `<span class="pv-part-label">${esc(pvW(`stats.part.${name}`))}</span>` : html}</div>
      <button class="key small square pv-part-key" data-part="${name}" aria-expanded="${!shut}" title="${esc(pvW("stats.part.tip"))}">${shut ? "+" : "&minus;"}</button></div>`;
  };
  return part("record", `<div class="pv-tiles"><div class="pv-tile-group record">${record}</div><div class="pv-tile-group details">${details}</div></div>
    <div class="pv-notes">${notes}</div>`)
    + part("breakdown", `<div class="pv-matchups"><span class="pv-switch">${switches}</span><span class="pv-chips">${chips}</span></div>
    ${breakdown ? `<div class="pv-break">${breakdown}</div>` : ""}`);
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

function renderPvp() {
  if (!pv.open) return;
  const fights = pv.data?.fights || [];
  const opened = pv.fight != null;
  let body;
  if (opened) body = pfBodyHtml();
  else if (!pv.data) body = `<p class="muted">${esc(pv.failed ? pvW("window.failed") : pvW("window.loading"))}</p>`;
  else if (!fights.length) body = `<p class="muted pv-empty">${esc(pvW("window.empty"))}</p>`;
  else {
    const counted = pvpCounted(fights, pv.bgs);
    const shown = pvpShown(fights, { filter: pv.filter, search: pv.search, bgs: pv.bgs }, pvSearchText, matchesSearch);
    body = `${pvNoticeHtml()}<div class="pv-stats">${pvStatsHtml(counted)}</div><div class="pv-list">${pvFiltersHtml()}<div class="pv-scroll">${pvTableHtml(shown)}</div></div>`;
  }
  const back = opened ? `<button class="key small" data-back="1" title="${esc(pvW("fight.back.tip"))}">${esc(pvW("fight.back"))}</button>` : "";
  setHtml($("pvp"), `<div class="j-bar"><span class="j-bar-keys">${back}</span><span class="j-bar-title">${esc(pvW("window.title"))}</span>
    <span class="j-bar-end">${helpButton("pvp")}<button class="key small square x-mark" data-close="1" title="${esc(pvW("window.close.tip"))}">&times;</button></span></div>
    <div class="j-body pv-body${opened ? " pf-body" : ""}">${body}</div>`);
}

function loadPvp() {
  getJson("/api/pvp", { force: true })?.then((j) => { pv.data = j; pv.failed = false; renderPvp(); },
    () => { pv.failed = true; renderPvp(); });
}

function openPvp() {
  pv.open = true;
  emit("window", "pvp");
  $("pvp").hidden = false;
  renderPvp();
  loadPvp();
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
  if (b.dataset.filter) { pv.filter = b.dataset.filter; keepPvp(); return renderPvp(); }
  if (b.dataset.by) { pv.by = b.dataset.by; keepPvp(); return renderPvp(); }
  if (b.dataset.part) { pv.closed[b.dataset.part] = !pv.closed[b.dataset.part]; keepPvp(); return renderPvp(); }
  if (b.dataset.bgs) { pv.bgs = b.dataset.bgs === "1"; keepPvp(); return renderPvp(); }
});
$("pvp").addEventListener("input", (e) => {
  if (e.target.id === "pv-search") { pv.search = e.target.value; renderPvp(); }
});

closable(LAYER.journal, () => pv.open, closePvp);
on("window", (w) => { if (w !== "pvp" && pv.open) closePvp(); });
