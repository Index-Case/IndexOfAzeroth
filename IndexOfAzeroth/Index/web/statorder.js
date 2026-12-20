// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
"use strict";

const statOrder = { vertical: false, open: false, data: null, failed: false, drag: null, focus: null, character: null };

const soShown = (d = statOrder.data) => (d ? d.specs.find((s) => s.name === (d.pick || d.played)) || d.specs[0] || null : null);

function openStatOrder() {
  Object.assign(statOrder, { open: true, failed: false, character: app.character });
  $("stat-order").hidden = false;
  paintStatOrder();
  getJson("/api/statorder", { key: null }).then((d) => takeStatOrder(d), () => { statOrder.failed = true; paintStatOrder(); });
}
function closeStatOrder() {
  statOrder.open = false;
  $("stat-order").hidden = true;
}
function takeStatOrder(d, changed) {
  statOrder.data = d;
  paintStatOrder();
  if (changed) refreshUpgradeWeights();
}

function refreshUpgradeWeights() {
  loadStatWeights(true);
  if (market.view === "upgrades") askUpgrades();
}
function sendStatOrder(url, body) {
  postJson(url, body)?.then((d) => takeStatOrder(d, true), (e) => askFailed(word("page.statorder.what"), e));
}

function moveStat(from, to) {
  const s = soShown();
  if (!s || from === to || to < 0 || to >= s.row.length) return;
  const row = [...s.row];
  row.splice(to, 0, row.splice(from, 1)[0]);
  s.row = row;
  statOrder.focus = row[to];
  paintStatOrder();
  sendStatOrder("/api/statorder", { spec: s.name, order: row });
}
function dropPlace(from, at, after) {
  const to = at + (after ? 1 : 0);
  return to > from ? to - 1 : to;
}

try { statOrder.vertical = localStorage.getItem("cc.statVertical") === "1"; } catch {}

function statEffect(s, k) {
  const spec = s.spec || s.name, cls = Number(s.classId);
  let key = k;
  if (k === "str" && s.role === "tank" && cls !== 11) key = "shield";
  if (k === "str" && spec === "Feral") key = "cat";
  if (k === "agi" && cls === 4) key = "rogue";
  if (k === "agi" && cls === 3) key = "bow";
  if (k === "int" && cls === 3) key = "aim";
  if (k === "spi" && cls === 5 && spec === "Holy") key = "guidance";
  if (k === "spellcrit" && s.role === "healer") key = "healcrit";
  if (k === "blockvalue" && cls === 1 && spec === "Protection") key = "slam";
  if (/^res/.test(k)) key = "resist";
  if (/^pen/.test(k)) key = "pen";
  if (/^sp(fire|frost|shadow|nature|holy|arcane)$/.test(k)) key = "school";
  if (cls === 8 && (k === "sp" || k === "sp" + spec.toLowerCase()) && ["Fire", "Frost"].includes(spec)) key = spec.toLowerCase();
  if (cls === 5 && spec === "Shadow" && ["sp", "spshadow"].includes(k)) key = "shadow";
  return spec + " · " + word("page.statorder.effect." + key);
}

function statOrderHtml() {
  const head = `<div class="gp-title so-title"><span>${word("page.statorder.title")}</span>${helpButton("statorder")}</div>`;
  const foot = (reset) => `<div class="gp-foot">${reset}<button class="key small" data-so="close">${word("page.statorder.close")}</button></div>`;
  const d = statOrder.data, s = soShown(d);
  if (!s) return `${head}<p class="muted">${word(statOrder.failed ? "page.statorder.failed" : "page.statorder.asking")}</p>${foot("")}`;
  const options = [`<option value=""${d.pick ? "" : " selected"}>${esc(word("page.statorder.played", { spec: d.played }))}</option>`,
    ...d.specs.map((x) => `<option value="${esc(x.name)}"${d.pick === x.name ? " selected" : ""}>${esc(x.name)}</option>`)].join("");
  const line = d.pick ? word("page.statorder.picked", { spec: d.pick, played: d.played }) : word("page.statorder.playing", { spec: d.played });
  const moved = s.row.join() !== s.default.join();
  const boxes = s.row.map((k, i) => `<button class="so-box${i ? "" : " top"}" title="${esc(statEffect(s, k))}" draggable="true" role="listitem" data-so-at="${i}" data-so-stat="${esc(k)}"
      aria-label="${esc(word("page.statorder.box", { stat: PRIO_WORDS[k] || k, place: i + 1, of: s.row.length }))}"><small>${i + 1}</small><span>${esc(PRIO_WORDS[k] || k)}</span>${statOrder.vertical ? `<span class="so-effect">${esc(statEffect(s, k))}</span>` : ""}</button>`).join("");
  const inherited = s.covered ? s.row.filter(k => !s.covered.includes(k)).map(k => PRIO_WORDS[k] || k) : [];
  const assumption = s.covered && [1, 3, 4].includes(s.classId) ? word("page.statorder.source." + s.classId) : "";
  return `${head}<div class="so-pick"><label for="so-pick">${word("page.statorder.pick")}</label><select id="so-pick">${options}</select>
    <button class="key small" data-so="flip" title="${word(statOrder.vertical ? "page.statorder.hints" : "page.statorder.details")}">${word(statOrder.vertical ? "page.statorder.horizontal" : "page.statorder.vertical")}</button>
    <span class="so-line${d.pick ? " picked" : ""}">${esc(line)}</span></div>
    ${assumption ? `<p class="muted">${esc(assumption)}</p>` : ""}
    ${inherited.length ? `<p class="muted">${esc(word("page.statorder.inherited", { stats: inherited.join(", ") }))}</p>` : ""}
    <div class="so-row${statOrder.vertical ? " vertical" : ""}" role="list" aria-label="${esc(word("page.statorder.row", { spec: s.name }))}">${boxes}</div>
    <div class="so-ends"><span>${word("page.statorder.most")}</span><span>${word("page.statorder.least")}</span></div>
    ${foot(`<button class="key small" data-so="reset"${moved ? "" : ` disabled title="${esc(word("page.statorder.reset.none"))}"`}>${word("page.statorder.reset")}</button>`)}`;
}
function paintStatOrder() {
  const box = $("stat-order");
  if (!box || !statOrder.open) return;
  box.innerHTML = statOrderHtml();
  if (statOrder.focus) box.querySelector(`.so-box[data-so-stat="${CSS.escape(statOrder.focus)}"]`)?.focus();
}

function statOrderClicked(e) {
  const b = e.target.closest("button");
  if (!b || b.disabled) return;
  if (b.dataset.so === "flip") {
    statOrder.vertical = !statOrder.vertical;
    try { localStorage.setItem("cc.statVertical", statOrder.vertical ? "1" : "0"); } catch {}
    paintStatOrder();
    return;
  }
  if (b.dataset.so === "close") closeStatOrder();
  else if (b.dataset.so === "reset") { statOrder.focus = null; sendStatOrder("/api/statorder/reset", { spec: soShown().name }); }
}
function statOrderPicked(e) {
  if (e.target.id !== "so-pick") return;
  statOrder.focus = null;
  sendStatOrder("/api/statorder", { pick: e.target.value || null });
}
function statOrderKey(e) {
  const b = e.target.closest?.(".so-box");
  if (!b) return false;
  const at = +b.dataset.soAt, last = soShown().row.length - 1;
  const to = { ArrowLeft: at - 1, ArrowRight: at + 1, ArrowUp: at - 1, ArrowDown: at + 1, Home: 0, End: last }[e.key];
  if (to === undefined) return false;
  e.preventDefault();
  moveStat(at, Math.max(0, Math.min(last, to)));
  return true;
}
function statOrderDrag(e) {
  const b = e.target.closest?.(".so-box");
  if (e.type === "dragstart") {
    if (!b) return;
    statOrder.drag = +b.dataset.soAt;
    e.dataTransfer.effectAllowed = "move";
    e.dataTransfer.setData("text/plain", b.dataset.soStat);
    b.classList.add("dragged");
    return;
  }
  if (e.type === "dragend") { statOrder.drag = null; paintStatOrder(); return; }
  const row = e.target.closest?.(".so-row");
  if (statOrder.drag === null || !row) return;
  e.preventDefault();
  const boxes = Array.from(row.querySelectorAll(".so-box")), vertical = statOrder.vertical;
  const r = row.getBoundingClientRect();
  const pos = vertical ? e.clientY - r.top + row.scrollTop : e.clientX - r.left + row.scrollLeft;
  const anchor = boxes.findIndex(x => pos < (vertical ? x.offsetTop + x.offsetHeight / 2 : x.offsetLeft + x.offsetWidth / 2));
  const from = statOrder.drag, to = dropPlace(from, anchor < 0 ? boxes.length : anchor, false);
  if (e.type === "dragover") {
    const offset = x => vertical ? x.offsetTop : x.offsetLeft;
    const axis = vertical ? "translateY" : "translateX";
    boxes.forEach((box, i) => {
      const slot = i === from ? to : from < i && i <= to ? i - 1 : to <= i && i < from ? i + 1 : i;
      box.style.transform = axis + "(" + (offset(boxes[slot]) - offset(box)) + "px)";
    });
  } else if (e.type === "drop") {
    statOrder.drag = null;
    if (from === to) paintStatOrder();
    else moveStat(from, to);
  }
}

const statOrderKeyHtml = () => `<button type="button" class="key small so-open" data-stat-order title="${esc(word("page.statorder.hover"))}">${word("page.statorder.key")}</button>`;

if (typeof document !== "undefined" && document.getElementById("stat-order")) {
  const box = $("stat-order");
  box.addEventListener("click", statOrderClicked);
  box.addEventListener("change", statOrderPicked);
  for (const kind of ["dragstart", "dragover", "drop", "dragend"]) box.addEventListener(kind, statOrderDrag);
  document.addEventListener("click", (e) => { if (e.target.closest?.("[data-stat-order]")) openStatOrder(); });
  closable(LAYER.question, () => statOrder.open, closeStatOrder);
  on("snapshot", () => { if (statOrder.open && app.character !== statOrder.character) openStatOrder(); });
}

if (typeof module !== "undefined") {
  module.exports = { statOrder, soShown, openStatOrder, closeStatOrder, takeStatOrder, moveStat, dropPlace, statOrderHtml,
    statOrderClicked, statOrderPicked, statOrderKey, statOrderDrag, statOrderKeyHtml };
}
