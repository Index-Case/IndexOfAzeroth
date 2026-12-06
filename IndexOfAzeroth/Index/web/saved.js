// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
"use strict";

const savedUi = { plans: {}, at: {}, asking: null };
const SAVED_FRESH = 5000;
const SAVED_VIEWS = { "saved-quests": "quests", "saved-profs": "profs" };

function askSaved(kind, force) {
  if (!force && savedUi.plans[kind] && Date.now() - (savedUi.at[kind] || 0) < SAVED_FRESH) return;
  const path = `/api/saved?kind=${kind}`;
  const drawn = () => { if (!questMenu.hidden && SAVED_VIEWS[questsUi.view] === kind) buildQuestMenu(); };
  askFor(path, () => getJson(path, { key: null }), { force: !!force })?.then((d) => {
    savedUi.plans[kind] = d.plans || [];
    savedUi.at[kind] = Date.now();
    drawn();
  }, drawn);
}

const SAVED_LINES = `<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3 4h10M3 8h10M3 12h10"/></svg>`;
const savedKey = (kind) => `<button class="key small glass-icon sv-key" data-view="saved-${kind}" title="${esc(word(`page.saved.key.${kind}`))}"
  aria-label="${esc(word("page.saved.key.label"))}">${SAVED_LINES}</button>`;

function savedIcon(b) {
  if (b.prof) return profIcon(b.prof);
  const kind = (b.key || "").split(":")[0];
  return { speed: "spell_nature_swiftness", zone: "inv_misc_map_01", prof: "trade_blacksmithing", craft: "trade_blacksmithing" }[kind]
    || "inv_scroll_08";
}
const savedTitle = (b) => epicTitle({ key: b.key, name: b.name });
const savedWhen = (b) => new Date((b.written || 0) * 1000).toLocaleString([], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
const savedId = (b) => `${b.char?.guid || charName(b.char)}|${b.key}`;
const BIN = `<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3 4.5h10M6.5 4.5V3h3v1.5M4.5 4.5l.7 8.5h5.6l.7-8.5M7 7v4M9 7v4"/></svg>`;

function savedRow(b) {
  const who = charName(b.char), other = !b.mine && word("page.saved.other.tip", { char: who });
  const off = other ? ` disabled title="${esc(other)}"` : "";
  const id = esc(savedId(b));
  const end = b.running ? `<small class="sv-on" title="${esc(word("page.saved.running.tip"))}">${esc(word("page.saved.running"))}</small>`
    : `<button class="key small sv-bin" data-saved-bin="${id}" title="${esc(word("page.saved.delete.tip"))}" aria-label="${esc(word("page.saved.delete.tip"))}">${BIN}</button>`;
  const asked = savedUi.asking === savedId(b) && !b.running ? `<div class="sv-ask"><span>${esc(word("page.saved.delete.ask"))}</span>
    <button class="key small" data-saved-yes="${id}">${esc(word("page.saved.yes"))}</button><button class="key small" data-saved-no="${id}">${esc(word("page.saved.no"))}</button></div>` : "";
  const made = word("page.saved.made", { char: who, when: savedWhen(b) });
  const line = b.planning ? `${made}. ${word("page.saved.planning", { to: b.planning.to, end: b.planning.end })}` : made;
  return `<div class="sv-row${b.running ? " on" : ""}"><img src="/icon/${esc(savedIcon(b))}.jpg" alt="">
    <span class="sv-name">${esc(savedTitle(b))}<small>${esc(line)}</small></span>
    <span class="sv-keys"><button class="key small" data-saved-open="${id}"${off || ` title="${esc(word("page.saved.open.tip"))}"`}>${esc(word("page.saved.open"))}</button><button class="key small" data-saved-replan="${id}"${off || ` title="${esc(word("page.saved.replan.tip"))}"`}>${esc(word("page.saved.replan"))}</button>${end}</span>
    ${asked}</div>`;
}

function savedViewHtml(view) {
  const kind = SAVED_VIEWS[view];
  askSaved(kind);
  const back = kind === "profs" ? "profs" : "log";
  const head = `<div class="qz-head"><button class="qz-back" data-view="${back}">${esc(word("page.saved.back"))}</button><span>${esc(word(`page.saved.title.${kind}`))}</span></div>`;
  const list = savedUi.plans[kind];
  if (!list) return `${head}<p class="menu-note">${askNote(`/api/saved?kind=${kind}`, { what: word(`page.saved.title.${kind}`), again: () => askSaved(kind, true) })}</p>`;
  if (!list.length) return `${head}<p class="menu-note">${esc(word(`page.saved.none.${kind}`))}</p>`;
  return `${head}<div class="qz-list">${list.map(savedRow).join("")}</div>`;
}

function openSaved(b) {
  const epic = savedTitle(b);
  postJson("/api/saved/open", { key: b.key }).then((r) => {
    if (r?.full) return showToast(word("page.saved.full", { epic, first: r.full[0], second: r.full[1] }));
    if (!r?.opened) return showToast(word("page.saved.open.failed"));
    toggleQuestMenu(false);
    if (b.line == null && app.tracks.epic?.key !== b.key) {
      app.stoppedHere = null;
      app.tracks.epic = newEpic(b.key, b.anchor || null, b.mode, b.name, b.questLevels, b.anchorIndoors ?? null, b.dungeonsOut,
        b.questColours);
      saveTrack("epic");
      refreshEpic(true);
    }
    setTimeout(refreshShared, 500);
    showToast(word("page.saved.opened", { epic }));
  }, (e) => askFailed(word("page.saved.open.failed"), e));
}

function replanSaved(b) {
  toggleQuestMenu(false);
  startEpic({ key: b.key, name: b.name, replan: true, questLevels: b.questLevels, questColours: b.questColours,
              dungeonsOut: b.dungeonsOut });
}

function deleteSaved(b, kind) {
  savedUi.asking = null;
  postJson("/api/saved/delete", { key: b.key, char: b.char }).then((r) => {
    if (r?.deleted) showToast(word("page.saved.deleted", { epic: savedTitle(b) }));
    else showToast(word("page.saved.delete.failed"));
    askSaved(kind, true);
  }, (e) => askFailed(word("page.saved.delete.failed"), e));
}

function savedRowClicked(e) {
  const btn = e.target.closest?.("button[data-saved-open], button[data-saved-replan], button[data-saved-bin], button[data-saved-yes], button[data-saved-no]");
  const kind = SAVED_VIEWS[questsUi.view];
  if (!btn || btn.disabled || !kind) return;
  const d = btn.dataset, id = d.savedOpen || d.savedReplan || d.savedBin || d.savedYes || d.savedNo;
  const b = (savedUi.plans[kind] || []).find((x) => savedId(x) === id);
  if (!b) return;
  if (d.savedOpen) return openSaved(b);
  if (d.savedReplan) return replanSaved(b);
  if (d.savedYes) return deleteSaved(b, kind);
  savedUi.asking = d.savedBin ? id : null;
  buildQuestMenu();
}
questMenu.addEventListener("click", savedRowClicked);
