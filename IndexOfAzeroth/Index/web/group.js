// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
"use strict";

const groupNet = { live: null, setting: null, typed: { host: null, port: null, password: "" } };
const gsWord = (key, fill) => word(`page.options.group.${key}`, fill);
const GS_STATUSES = ["online", "busy", "offline"];
const GS_WHY = wordsOf("page.options.group.why");

function gsConnection() {
  const live = groupNet.live, s = groupNet.setting;
  return { state: live?.state ?? s?.state ?? "disconnected", why: live ? live.why : s?.why ?? null,
           wanted: live?.wanted ?? s?.wanted ?? false, server: live?.server || "" };
}

const gsStatus = () => groupNet.setting?.status ?? groupNet.live?.status ?? "online";

function gsStateLine(c = gsConnection()) {
  if (c.state === "connected") return gsWord("state.connected", { server: c.server });
  if (c.state === "connecting") return gsWord("state.connecting");
  return GS_WHY[c.why] ? gsWord("state.why", { why: GS_WHY[c.why] }) : gsWord("state.disconnected");
}

function gsStatusKeys(cls = "") {
  const now = gsStatus() === "away" ? "online" : gsStatus(), live = groupNet.live;
  const shown = live?.inGame === false ? "notingame" : live?.statusShown === "away" ? "away" : null;
  const tag = shown ? `<span class="gs-away"${shown === "notingame" ? ` title="${esc(gsWord("status.notingame.tip"))}"` : ""}>`
    + `${esc(gsWord(`status.${shown}`))}</span>` : "";
  return `<span class="opt-pair gs-status${cls}">${GS_STATUSES.map((s) => `<button class="key small" data-gs-status="${s}" aria-pressed="${s === now}">`
    + `${esc(gsWord(`status.${s}`))}</button>`).join("")}${tag}</span>`;
}

function gsConnectKeys() {
  const c = gsConnection(), on = c.state !== "disconnected" || c.wanted;
  return `<span class="opt-line gs-connect"><button class="key small" data-gs-connect="1"${c.state === "disconnected" ? "" : " disabled"}>${esc(gsWord("connect"))}</button>`
    + `<button class="key small" data-gs-connect="0"${on ? "" : " disabled"}>${esc(gsWord("disconnect"))}</button>`
    + `<span class="opt-state gs-state ${c.state}">${esc(gsStateLine(c))}</span></span>`;
}

const gsToggle = (key, on) => `<span class="opt-pair"><button class="key small" data-gs-set="${key}" data-gs-to="1" aria-pressed="${on}">${esc(word("page.options.window.on"))}</button>`
  + `<button class="key small" data-gs-set="${key}" data-gs-to="0" aria-pressed="${!on}">${esc(word("page.options.window.off"))}</button></span>`;
const gsRow = (name, text, control, wide = true, help = "") => `<div class="opt-row${wide ? " wide" : ""}"><div class="opt-words">`
  + `<div class="opt-name with-help">${esc(name)}${help}</div><div class="opt-text">${esc(text)}</div></div>${control}</div>`;

function gsPanel() {
  const s = groupNet.setting;
  if (!s) gsRead();
  const t = groupNet.typed, host = t.host ?? s?.host ?? "", port = t.port ?? String(s?.port ?? "");
  return gsRow(gsWord("connection"), gsWord("connection.text"), gsConnectKeys(), true, helpButton("groupserver"))
    + gsRow(gsWord("status"), gsWord("status.text"), gsStatusKeys())
    + gsRow(gsWord("address"), gsWord("address.text"), `<div class="opt-line"><input id="gs-host" type="text" spellcheck="false" autocomplete="off"`
      + ` placeholder="${esc(gsWord("address.box"))}" value="${esc(host)}"><input id="gs-port" class="gs-port" type="text" inputmode="numeric"`
      + ` placeholder="${esc(gsWord("port.box"))}" value="${esc(port)}"></div>`)
    + gsRow(gsWord("password"), gsWord("password.text"), `<div class="opt-line"><input id="gs-password" type="password" autocomplete="new-password"`
      + ` placeholder="${esc(gsWord(s?.hasPassword ? "password.set" : "password.box"))}" value="${esc(t.password)}">`
      + `<button class="key small" data-gs-save="1">${esc(gsWord("save"))}</button></div>`)
    + gsRow(gsWord("tls"), gsWord("tls.text"), gsToggle("tls", !!s?.tls), false)
    + gsRow(gsWord("startup"), gsWord("startup.text"), gsToggle("startup", !!s?.startup), false);
}

function gsRead() {
  getJson("/api/groupserver", { quiet: true })?.then(gsTook, () => {});
}
function gsTook(setting) {
  groupNet.setting = setting;
  gsDrawn();
}
function gsDrawn() {
  if (options.isOpen && options.cat === "group") options.refresh();
  emit("groupserver");
}

function gsInput(e) {
  const box = { "gs-host": "host", "gs-port": "port", "gs-password": "password" }[e.target.id];
  if (box) groupNet.typed[box] = e.target.value;
}

function gsChanges() {
  const t = groupNet.typed, s = groupNet.setting || {}, out = {};
  if (t.host != null && t.host.trim() !== s.host) out.host = t.host.trim();
  if (t.port != null && t.port.trim() !== String(s.port)) out.port = /^\d{1,5}$/.test(t.port.trim()) ? Number(t.port.trim()) : t.port;
  if (t.password) out.password = t.password;
  return out;
}

function gsSend(changes, saved = null) {
  return postJson("/api/groupserver", { set: changes })?.then((setting) => {
    groupNet.typed = { host: null, port: null, password: "" };
    gsTook(setting);
    if (saved) showToast(saved);
  }, (e) => (e?.status === 400 ? showToast(gsWord("refused")) : askFailed(gsWord("save.failed"), e)));
}

function gsConnect(on) {
  return postJson("/api/groupserver/connect", { on })?.then(gsTook, (e) => askFailed(gsWord("connect.failed"), e));
}

function gsPick(status) {
  return postJson("/api/groupserver/status", { status })?.then(gsTook, (e) => askFailed(gsWord("status.failed"), e));
}

function gsKeyClick(e) {
  const status = e.target.closest?.("[data-gs-status]");
  if (status) return gsPick(status.dataset.gsStatus), true;
  const link = e.target.closest?.("[data-gs-connect]");
  if (link && !link.disabled) return gsConnect(link.dataset.gsConnect === "1"), true;
  return false;
}

function gsClick(e) {
  if (gsKeyClick(e)) return;
  if (e.target.closest("[data-gs-save]")) return gsSend(gsChanges(), gsWord("saved"));
  const set = e.target.closest("[data-gs-set]");
  if (set) gsSend({ [set.dataset.gsSet]: set.dataset.gsTo === "1" });
}

on("snapshot", (snap) => {
  const was = groupNet.live;
  groupNet.live = snap.groupServer || null;
  if (sameData(was, groupNet.live)) return;
  if (groupNet.setting && groupNet.live) Object.assign(groupNet.setting, { state: groupNet.live.state, why: groupNet.live.why, wanted: groupNet.live.wanted });
  gsDrawn();
});

options.hooks.group = { panel: gsPanel, click: gsClick, input: gsInput };
for (const what of GROUP_SHOWS) options.hooks[`group${what}`] = { changed: () => emit("groupserver") };
