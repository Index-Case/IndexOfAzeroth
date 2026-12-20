// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
"use strict";

const talents = { open: false, menu: false, timer: 0, picking: false };
const TW_CELL = 66, TW_ROW = 104;
const TW_ICON = 40;

hotkey(["n"], () => (talents.open ? closeTalents() : openTalents()));
closable(LAYER.reader, () => talents.open, () => closeTalents());

function openTalents() {
  talents.preview = null;
  talents.open = true;
  askPlayer(true);
  renderTalents();
  clearInterval(talents.timer);
  talents.timer = setInterval(() => askPlayer(false), PLAYER_FRESH);
}
function closeTalents() {
  talents.open = talents.menu = false;
  clearInterval(talents.timer);
  $("talents").hidden = true;
}
on("playerShown", () => { if (talents.open) renderTalents(); });

const rankLine = (level, rank, ranks) => `<span class="tw-lvl${level == null ? " taken" : ""}">${level == null ? "taken" : `lvl ${level}`}</span> ${rank}/${ranks}`;

function talentCell(t, plan) {
  const levels = plan?.levels?.[String(t.node)] || null, have = plan?.ranks?.[String(t.node)] || 0;
  const shown = levels ? levels.length : plan?.sequence ? 0 : have;
  const positions = plan?.sequence?.[t.node] || [];
  const change = plan?.changes?.[t.node];
  const mark = change ? `<b class="tw-diff ${have < change.want ? "tw-less" : "tw-more"}"
    aria-label="${esc(word("page.talents.compare.ranks", { ...change, max: t.ranks }))}">${have < change.want ? "−" : "+"}${Math.abs(have - change.want)}</b>` : "";
  const lines = (levels || []).map((lv, i) => `<div>${rankLine(lv, i + 1, t.ranks)}</div>`).join("");
  return `<div class="tw-cell${levels ? " lit" : ""}${have && (!plan?.sequence || change) ? " have" : ""}" style="grid-row:${t.row + 1};grid-column:${t.col + 1}" data-hover="talent:${t.node}">
    <span class="tw-icon"><img src="/fileicon/${esc(t.icon)}.jpg" alt=""><span class="tw-rank">${shown}/${t.ranks}</span>${mark}</span>
    ${plan?.sequence ? `<div class="tw-sequence">${positions.map((n, i) => `<span class="${i < shown ? "tw-active" : ""}">${n}</span>`).join(" ")}</div>` : lines ? `<div class="tw-levels">${lines}</div>` : ""}</div>`;
}

function treeArrows(tree) {
  const at = Object.fromEntries(tree.talents.map((t) => [t.node, t]));
  const cx = (t) => t.col * TW_CELL + TW_CELL / 2, top = (t) => t.row * TW_ROW, mid = (t) => top(t) + TW_ICON / 2;
  const paths = [];
  for (const t of tree.talents) {
    for (const n of [...(t.needs || []), ...(t.anyOf || [])]) {
      const s = at[n];
      if (!s) continue;
      if (s.col === t.col) paths.push(`M${cx(s)} ${top(s) + TW_ICON} V${top(t) - 3}`);
      else if (s.row === t.row) paths.push(`M${cx(s) + Math.sign(t.col - s.col) * TW_ICON / 2} ${mid(s)} H${cx(t) - Math.sign(t.col - s.col) * (TW_ICON / 2 + 3)}`);
      else paths.push(`M${cx(s) + Math.sign(t.col - s.col) * TW_ICON / 2} ${mid(s)} H${cx(t)} V${top(t) - 3}`);
    }
  }
  const rows = Math.max(0, ...tree.talents.map((t) => t.row)) + 1;
  return `<svg class="tw-arrows" width="${4 * TW_CELL}" height="${rows * TW_ROW}" aria-hidden="true">
    <defs><marker id="tw-head" viewBox="0 0 8 8" refX="6" refY="4" markerWidth="6" markerHeight="6" orient="auto"><path d="M0 0L8 4L0 8z"/></marker></defs>
    ${paths.map((d) => `<path d="${d}" marker-end="url(#tw-head)"/>`).join("")}</svg>`;
}

function treeHtml(tree, i, plan) {
  const points = tree.talents.reduce((sum, t) => sum + (plan?.levels?.[String(t.node)]?.length || 0), 0);
  const rows = Math.max(0, ...tree.talents.map((t) => t.row)) + 1;
  return `<section class="tw-tree${(plan?.mainTree || plan?.build?.tree) === i + 1 ? " main" : ""}">
    <h3 class="tw-name">${esc(tree.name)}<small>${points} points</small></h3>
    <div class="tw-grid" style="grid-template-rows:repeat(${rows},${TW_ROW}px)">${treeArrows(tree)}${tree.talents.map((t) => talentCell(t, plan)).join("")}</div></section>`;
}

function buildMenu(plan) {
  if (!plan) return "";
  const list = talents.menu ? `<div class="tw-menu" role="menu">${(plan.builds || []).map((b) => `<button class="tw-build${b.key === plan.build.key ? " on" : ""}" role="menuitem" data-tw-build="${esc(b.key)}">${esc(b.name)}${b.note ? `<small>${esc(b.note)}</small>` : ""}</button>`).join("")}</div>` : "";
  return `<div class="tw-pick"><button class="key small" data-tw="menu" aria-haspopup="true" aria-expanded="${talents.menu}" title="${word("page.talents.build.tip")}">${word("page.talents.build", { name: esc(plan.build.name) })} &#9662;</button>${
    plan.picked ? `<button class="key small" data-tw="reset" title="${word("page.talents.reset.tip")}">${word("page.talents.reset")}</button>` : ""}${list}</div>`;
}

function talentPreview(plan, level) {
  if (!plan?.order) return plan;
  const phases = plan.useLeveling ? plan.leveling || [] : [];
  const phase = level === 60 ? null : [...phases].reverse().find(p => p.level <= level) || phases[0];
  const order = phase?.order || plan.order;
  const slots = plan.pointLevels || order.map((_, i) => i + 10);
  const sequence = {}, levels = {};
  order.forEach((node, i) => {
    (sequence[node] ||= []).push(i + 1);
    if (slots[i] <= level) (levels[node] ||= []).push(slots[i]);
  });
  return { ...plan, sequence, levels, display: phase?.name || plan.build.name, summary: phase?.note || plan.build.note };
}

function talentComparison(plan) {
  if (!plan?.order || !plan.level || !plan.confirmed) return null;
  const target = talentPreview(plan, plan.level);
  const changes = {};
  let fewer = 0, extra = 0;
  for (const id of new Set([...Object.keys(target.levels), ...Object.keys(plan.ranks)])) {
    const have = plan.ranks[id] || 0, want = target.levels[id]?.length || 0;
    if (have === want) continue;
    changes[id] = { have, want, level: plan.level, name: target.display };
    fewer += Math.max(0, want - have);
    extra += Math.max(0, have - want);
  }
  return { changes, fewer, extra, name: target.display, level: plan.level };
}

function talentComparisonLine(plan) {
  if (!plan.known || !plan.level) return "";
  const result = talentComparison(plan);
  if (!result) return `<small class="tw-hint">${word("page.talents.compare.wait")}</small>`;
  const { fewer, extra, name, level } = result;
  if (!fewer && !extra && !Object.keys(plan.ranks).length) return "";
  const labels = [esc(word("page.talents.compare", { name, level }))];
  if (!fewer && !extra) labels.push(word("page.talents.compare.same"));
  if (fewer) labels.push(`<b class="tw-less">−${fewer} ${word("page.talents.compare.less")}</b>`);
  if (extra) labels.push(`<b class="tw-more">+${extra} ${word("page.talents.compare.more")}</b>`);
  if (plan.unspent) labels.push(word("page.talents.compare.free", { count: plan.unspent }));
  return `<div class="tw-compare">${labels.join(" · ")}</div>`;
}

function refreshTalentGear() {
  askPlayer(true);
  if (typeof refreshUpgradeWeights === "function") refreshUpgradeWeights();
}

function talentChanges(plan) {
  if (!plan.useLeveling || !plan.leveling?.length) return "";
  const phases = [...plan.leveling, { level: 60, name: plan.build.name, order: plan.order }];
  const labels = phases.map(p => `${p.level} · ${esc(p.name)}`);
  let resets = 0;
  for (let i = 1; i < phases.length; i++) {
    const next = phases[i];
    const count = (plan.pointLevels || []).filter(l => l < next.level).length || next.level - 10;
    const available = next.order.slice(0, count + 1);
    const current = plan.level >= phases[i - 1].level && plan.level < next.level;
    const held = current && plan.known && !plan.assumed ? Object.entries(plan.ranks || {})
      .flatMap(([node, ranks]) => Array(ranks).fill(Number(node))) : [];
    const previous = phases[i - 1].order.slice(0, count);
    for (const node of held) {
      const match = previous.indexOf(node);
      previous.splice(match < 0 ? -1 : match, 1);
    }
    if ([...held, ...previous].some(node => {
      const index = available.indexOf(node);
      if (index < 0) return true;
      available.splice(index, 1);
      return false;
    })) {
      labels[i] += " (" + word("page.talents.respec") + ")";
      resets++;
    }
  }
  return `<div class="tw-stages">${labels.join(" &nbsp; / &nbsp; ")}</div>${resets ? `<small class="tw-cost">${word("page.talents.cost")}</small>` : ""}`;
}

function talentControls(plan, level) {
  if (!plan?.order) return "";
  return `<div class="tw-tools"><div class="tw-range">
    <label for="tw-slider">${word("page.talents.level")} <output id="tw-number">${level}</output></label>
    <input id="tw-slider" type="range" min="1" max="60" step="1" value="${level}">
    <label><input id="tw-leveling" type="checkbox"${plan.useLeveling ? " checked" : ""}> ${word("page.talents.leveling")}</label>
    </div><div class="tw-summary"><strong id="tw-phase">${esc(talentPreview(plan, level).display)}</strong> · <span id="tw-note">${esc(talentPreview(plan, level).summary)}</span></div>
    ${talentComparisonLine(plan)}${talentChanges(plan)}<small class="tw-hint">${word("page.talents.sequence")}</small></div>`;
}

function previewTrees(d, plan, level) {
  const view = talentPreview(plan, level);
  if (view?.sequence) {
    view.changes = talentComparison(plan)?.changes;
    const totals = d.trees.map(tree => tree.talents.reduce((n, talent) => n + (view.sequence[talent.node]?.length || 0), 0));
    view.mainTree = totals.indexOf(Math.max(...totals)) + 1;
  }
  return d.trees.map((tree, i) => treeHtml(tree, i, view)).join("");
}

$("talents").addEventListener("input", e => {
  if (e.target.id !== "tw-slider") return;
  const level = talents.preview = Number(e.target.value), d = player.data;
  $("tw-number").textContent = String(level);
  const preview = talentPreview(d.talentPlan, level);
  $("tw-phase").textContent = preview.display;
  $("tw-note").textContent = preview.summary;
  $("tw-preview").innerHTML = previewTrees(d, d.talentPlan, level);
});

$("talents").addEventListener("change", e => {
  if (e.target.id !== "tw-leveling") return;
  const plan = player.data.talentPlan;
  const leveling = e.target.checked;
  postJson("/api/talentbuild", {build: plan.build.key, leveling})
    .then(() => { plan.useLeveling = leveling; renderTalents(); refreshTalentGear(); },
      err => { renderTalents(); askFailed(word("page.talents.failed"), err); });
});

function renderTalents() {
  const d = player.data, box = $("talents"), plan = d?.talentPlan;
  if (talents.who !== app.character) { talents.preview = null; talents.who = app.character; }
  const level = talents.preview ?? Math.min(60, Math.max(1, plan?.level || d?.level || 1));
  const bar = `<div class="rd-bar"><span class="rd-keys">${buildMenu(plan)}</span>
    <span class="rd-title">${word("page.talents.title")}<small>${(plan?.order && esc(d.name)) || ((d && word("page.talents.lit.who", { who: esc(playerName()), name: esc(d.name) }))
      ?? word("page.talents.lit"))}</small></span>
    <span class="rd-keys"><button class="key small square x-mark" data-tw="close" title="${word("page.talents.close.tip")}">&times;</button></span></div>`;
  const body = !d ? `<p class="muted">${spellsNote(word("page.talents.none"))}</p>`
    : !(d.trees || []).length ? `<p class="muted">${word("page.talents.none.class", { name: esc(d.name) })}</p>`
    : `${plan && !plan.known ? `<p class="muted tw-note">${word("page.talents.reload")}</p>` : ""}
      ${talentControls(plan, level)}
      <div id="tw-preview" class="tw-trees">${previewTrees(d, plan, level)}</div>`;
  setHtml(box, `${bar}<div class="rd-scroll tw-scroll">${body}</div>`);
  box.hidden = false;
}

function talentHoverHtml(name) {
  const node = name.slice("talent:".length), d = player.data, { t, tip } = talentTip(node);
  if (!t) return "";
  const preview = talentPreview(d.talentPlan, talents.preview ?? d.talentPlan?.level ?? d.level);
  const levels = preview?.sequence ? (preview.sequence[node] || []).map(n => preview.pointLevels?.[n - 1] ?? n + 9) : d.talentPlan?.levels?.[node] || [];
  const ranks = levels.map((lv, i) => `<div class="sp-line">${rankLine(lv, i + 1, t.ranks)}</div>`).join("");
  const have = d.talentPlan?.ranks?.[node] || 0;
  const change = talentComparison(d.talentPlan)?.changes[node];
  const difference = change ? `<div class="sp-line ${have < change.want ? "tw-less" : "tw-more"}">${esc(word("page.talents.compare.ranks", { ...change, max: t.ranks }))}</div>` : "";
  return `<div class="sp-tip">${spellTipHtml(tip, have, t.ranks) || `<b class="q">${esc(t.name)}</b>`}${difference}${ranks ? `<div class="sp-line sp-first">${word("page.talents.hover")}</div>${ranks}` : ""}</div>`;
}
HOVERS["talent:"] = (pinned, name) => talentHoverHtml(name);

function talentsClicked(e) {
  const pick = e.target.closest("button[data-tw-build]"), key = e.target.closest("button[data-tw]")?.dataset.tw;
  if (key === "close") return closeTalents();
  if (key === "menu") { talents.menu = !talents.menu; return renderTalents(); }
  if (key === "reset" || pick) {
    talents.menu = false;
    postJson("/api/talentbuild", { build: pick ? pick.dataset.twBuild : null, ...(pick && player.data?.talentPlan?.useLeveling ? {leveling: true} : {}) })
      .then(refreshTalentGear, (err) => askFailed(word("page.talents.failed"), err));
    renderTalents();
  }
}
$("talents").addEventListener("click", talentsClicked);
