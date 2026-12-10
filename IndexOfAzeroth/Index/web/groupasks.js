// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
"use strict";

const gaWord = (key, fill) => word(`page.group.ask.${key}`, fill);
let gaAsks = [];

function gaDrawer() {
  if (!gaAsks.length) return "";
  return `<h3>${esc(gaWord("title"))}</h3><ul class="ga-asks">${gaAsks.map((a) => `<li>${esc(gaWord("line", { name: a.owner, epic: a.name }))}`
    + ` <button class="key small" data-ga-plan="${esc(a.plan)}" data-ga-yes="1">${esc(gaWord("yes"))}</button>`
    + ` <button class="key small" data-ga-plan="${esc(a.plan)}" data-ga-yes="0">${esc(gaWord("no"))}</button></li>`).join("")}</ul>`;
}

function gaClick(e) {
  const key = app.drawer === "group" && e.target.closest?.("[data-ga-plan]");
  if (!key) return;
  const plan = key.dataset.gaPlan;
  postJson("/api/groupserver/answer", { plan, yes: key.dataset.gaYes === "1" })?.catch((err) => askFailed(gaWord("failed"), err));
  gaAsks = gaAsks.filter((a) => a.plan !== plan);
  renderDrawer();
}

const gaOthers = (p) => (p.group.members || []).map((m) => m.name)
  .filter((name) => name.split("-")[0] !== p.playing?.name);
function gaJointLine(snap) {
  const p = snap.plan, a = p?.advice, loaded = snap.status?.nums?.sharedVersion || 0;
  if (p?.group && planIsMine(p) && a?.joint && a.version === p.version && (a.loaded || 0) === loaded) {
    return { ready: true, text: word("page.group.joint.ready", { names: andList(gaOthers(p)) }) };
  }
  const m = (snap.groupMaking || [])[0];
  return m ? { ready: false, text: word("page.group.joint.making", { names: andList(m.names) }) } : null;
}
function gaShowJoint(line) {
  const box = $("joint-line");
  if (!box) return;
  box.hidden = !line;
  box.classList.toggle("joint-ready", !!line?.ready);
  box.textContent = line ? line.text : "";
}

on("snapshot", (snap) => {
  gaShowJoint(gaJointLine(snap));
  const asks = snap.groupAsks || [];
  if (sameData(asks, gaAsks)) return;
  gaAsks = asks;
  if (app.drawer === "group") renderDrawer();
});
$("drawer").addEventListener("click", gaClick);
on("groupdrawer", gaDrawer);
