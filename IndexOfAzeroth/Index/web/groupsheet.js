// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
"use strict";

const gsh = { open: false, id: null, tab: "gear", sheet: null, named: {}, trees: {} };
const gshWord = (key, fill) => word(`page.sheet.${key}`, fill);
const GSH_TABS = ["gear", "talents", "kills", "quests", "dungeons", "professions", "pvp"];

const gshTabOf = (s) => s.tab || `game:${s.category}`;
function gshTabs() {
  const more = Object.values(gsh.named).filter((s) => !s.tab).sort((a, b) => a.order[0] - b.order[0]).map(gshTabOf);
  return [...GSH_TABS, ...new Set(more)];
}
const gshTabName = (t) => (t.startsWith("game:") ? t.slice(5) : gshWord(`tab.${t}`));

const gshMember = () => groupNet.live?.members?.find((m) => m.id === gsh.id) || null;

function openSheet(id) {
  Object.assign(gsh, { open: true, id, sheet: null, named: {} });
  askSheet();
  renderSheet();
}
function closeSheet() {
  gsh.open = false;
  $("group-sheet").hidden = true;
}
function askSheet() {
  const id = gsh.id;
  gsh.sheet = null;
  getJson(`/api/groupserver/sheet?id=${id}`, { force: true })?.then((d) => {
    if (gsh.id !== id) return;
    gsh.sheet = d.sheet || false;
    gsh.named = d.statistics || {};
    const items = (d.sheet?.gear || []).map((g) => g.item);
    if (items.length) wantItemInfo(items, renderSheet);
    renderSheet();
  }, (e) => { if (gsh.id === id) { gsh.sheet = false; renderSheet(); askFailed(gshWord("failed"), e); } });
}

function wantTrees(cls) {
  if (gsh.trees[cls] !== undefined) return;
  gsh.trees[cls] = null;
  getJson(`/api/classspells?class=${cls}`)?.then((d) => { gsh.trees[cls] = d.trees || []; renderSheet(); }, () => { delete gsh.trees[cls]; });
}

function sheetGear(sheet) {
  if (!sheet.gear?.length) return `<p class="muted">${esc(gshWord("gear.none"))}</p>`;
  const items = [];
  for (const g of sheet.gear) items[g.slot - 1] = g.item;
  const col = (slots) => `<div class="doll-col">${slots.map((s) => dollSlot(s, items, false)).join("")}</div>`;
  return `<div class="doll">${col(DOLL_LEFT)}<div class="doll-mid"></div>${col(DOLL_RIGHT)}`
    + `<div class="doll-weapons">${DOLL_WEAPONS.map((s) => dollSlot(s, items, false)).join("")}</div></div>`;
}

function sheetTalents(sheet, m) {
  const trees = gsh.trees[m.class];
  if (!sheet.talents?.length && !sheet.trees?.length) return `<p class="muted">${esc(gshWord("talents.none"))}</p>`;
  if (trees === undefined) wantTrees(m.class);
  if (!trees) return `<p class="muted">${esc(gshWord("asking"))}</p>`;
  const plan = { ranks: Object.fromEntries((sheet.talents || []).map(([node, rank]) => [String(node), rank])) };
  return `<div class="tw-trees gsh-trees">${trees.map((tree, i) => {
    const rows = Math.max(0, ...tree.talents.map((t) => t.row)) + 1;
    const points = sheet.trees?.[i] ?? tree.talents.reduce((sum, t) => sum + (plan.ranks[String(t.node)] || 0), 0);
    return `<section class="tw-tree"><h3 class="tw-name">${esc(gshWord("talents.tree", { tree: tree.name }))}<small>${esc(wordCount("page.sheet.talents.points", points))}</small></h3>`
      + `<div class="tw-grid" style="grid-template-rows:repeat(${rows},${TW_ROW}px)">${treeArrows(tree)}${tree.talents.map((t) => talentCell(t, plan)).join("")}</div></section>`;
  }).join("")}</div>`;
}

function sheetStats(sheet, tab) {
  const rows = (sheet.stats || []).map(([id, v]) => ({ ...gsh.named[String(id)], v })).filter((s) => s.name && gshTabOf(s) === tab)
    .sort((a, b) => !!a.group - !!b.group || a.order[1] - b.order[1] || a.order[2] - b.order[2]);
  if (!rows.length) return `<p class="muted">${esc(gshWord("stats.none"))}</p>`;
  let html = "", group = null;
  for (const s of rows) {
    if (s.group && s.group !== group) html += `<tr class="gsh-group"><th colspan="2">${esc(s.group)}</th></tr>`;
    group = s.group;
    html += `<tr><th>${esc(s.name)}</th><td>${esc(typeof s.v === "number" ? s.v.toLocaleString("en-GB") : s.v)}</td></tr>`;
  }
  return `<table class="facts gsh-stats">${html}</table>`;
}

function renderSheet() {
  if (!gsh.open) return;
  const m = gshMember(), box = $("group-sheet");
  const bar = `<div class="j-bar"><span class="j-bar-keys"></span><span class="j-bar-title">${esc(gshWord("title"))}</span>`
    + `<span class="j-bar-end"><button class="key small square x-mark" data-close="1" title="${esc(gshWord("close.tip"))}">&times;</button></span></div>`;
  let body;
  if (!m) body = `<p class="muted">${esc(gshWord("none"))}</p>`;
  else {
    const who = gshWord("who", { level: m.level, race: m.race, class: CLASS_NAMES[m.class] || "" });
    const head = `<div class="gsh-head"><b class="gsh-name" style="color:${gmColour(m)}">${esc(m.name)}</b><span>${esc(who)}</span>`
      + `${m.guild ? `<span class="gsh-guild">${esc(gshWord("guild", { guild: m.guild }))}</span>` : ""}<span class="muted">${esc(gshWord("realm", { realm: m.realm }))}</span></div>`;
    const tabs = `<div class="gsh-tabs" role="tablist">${gshTabs().map((t) => `<button class="key small" role="tab" data-gsh-tab="${esc(t)}" aria-pressed="${t === gsh.tab}">`
      + `${esc(gshTabName(t))}</button>`).join("")}</div>`;
    const s = gsh.sheet;
    const shown = s === null ? `<p class="muted">${esc(gshWord("asking"))}</p>`
      : s === false ? `<p class="muted">${esc(gshWord("none"))}</p><button class="key small" data-gsh-again="1">${esc(gshWord("again"))}</button>`
      : gsh.tab === "gear" ? sheetGear(s) : gsh.tab === "talents" ? sheetTalents(s, m) : sheetStats(s, gsh.tab);
    body = `${head}${tabs}<div class="gsh-tab">${shown}</div>`;
  }
  setHtml(box, `${bar}<div class="j-body gsh-body">${body}</div>`);
  box.hidden = false;
}

function sheetClicked(e) {
  if (e.target.closest("[data-close]")) return closeSheet();
  const tab = e.target.closest("[data-gsh-tab]");
  if (tab) {
    gsh.tab = tab.dataset.gshTab;
    return renderSheet();
  }
  if (e.target.closest("[data-gsh-again]")) {
    askSheet();
    renderSheet();
  }
}

$("group-sheet").addEventListener("click", sheetClicked);
closable(LAYER.journal, () => gsh.open, closeSheet);
on("groupsheet", openSheet);
on("groupserver", () => { if (gsh.open) renderSheet(); });
