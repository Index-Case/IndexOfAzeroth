// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
"use strict";



const gaWord = (key, fill) => word(`page.group.ask.${key}`, fill);
let gaAsked = new Set(), gaHeld = null, gaJoin = { joinable: [], outside: [], tooBig: [] }, gaPlan = null;
const gaDialogs = new Set();

function gaHeldLine(p) {
  if (!p?.group || !planIsMine(p)) return null;
  const others = gaOthers(p), holder = (p.group.members || []).find((m) => m.key === p.group.owner)?.name || "";
  const you = !holder || holder.split("-")[0] === p.playing?.name;
  return word(you ? "page.group.joint.held.you" : "page.group.joint.held", { names: andList(others), holder });
}

function gaJoinLine(j) {
  const line = j.name ? word("page.group.join.line", { epic: j.name, names: andList(j.names) })
    : word("page.group.join.line.unnamed", { names: andList(j.names) });
  return `<li>${esc(line)} <button class="key small" data-ga-plan="${esc(j.plan)}" data-ga-yes="1">${esc(word("page.group.join.key"))}</button></li>`;
}

const GA_MARKS = { holder: "/icon/inv_banner_02.jpg", yes: "/icon/inv_misc_note_01.jpg", no: "/ui/pass.png",
                   asked: "/ui/incomplete.png", ready: "/ui/thumbsup.png", unready: "/icon/spell_shadow_sacrificialshield.jpg",
                   break: "/icon/spell_misc_drink.jpg", food: "/icon/inv_misc_food_15.jpg", repair: "/icon/ability_repair.jpg",
                   soon: "/icon/inv_misc_pocketwatch_01.jpg", reload: "img/reload.png" };
const GA_WHY = ["break", "food", "repair", "soon"];
const gaMark = (kind) => gmIcon(GA_MARKS[kind], word(`page.group.plan.${kind}`), `mark ${kind}`);
const gaReadyMark = (e) => (!e.inPlan ? "" : e.ready ? gaMark("ready") : gaMark(GA_WHY.includes(e.why) ? e.why : "unready"));

function gaPlanRow(e) {
  const live = gmMembers().find((m) => m.guid === e.guid);
  const state = e.you ? (groupNet.live?.inGame === false ? "notingame" : groupNet.live?.statusShown || gsStatus()) : live?.status;
  const marks = [gaMark(e.holder ? "holder" : e.answer in GA_MARKS ? e.answer : "asked"), gaReadyMark(e),
                 e.reload != null && gaMark("reload")];
  return `<li class="ga-member">${gmStateIcon(state)} <b${live ? ` style="color:${gmColour(live)}"` : ""}>${esc(e.name)}</b>`
    + `${e.you ? ` <span class="gm-level">${esc(word("page.group.plan.you"))}</span>` : ""}`
    + marks.filter(Boolean).join("") + "</li>";
}
function gaReadyKeys() {
  const me = gaPlan?.members?.find((e) => e.you && e.inPlan);
  if (!me) return "";
  const why = me.ready ? GA_WHY.map((w) => `<button class="key small ga-why" data-ga-why="${w}" style="--icon:url(${GA_MARKS[w]})">`
    + `${esc(word(`page.group.ready.why.${w}`))}</button>`).join("") : "";
  return `<div class="ga-ready"><button class="key small" data-ga-ready="${me.ready ? 0 : 1}" aria-pressed="${!!me.ready}"`
    + ` style="--icon:url(${GA_MARKS.ready})" title="${esc(word(me.ready ? "page.group.ready.tip.off" : "page.group.ready.tip"))}">`
    + `${esc(word("page.group.ready.key"))}</button>${why}</div>`;
}
const gaPlanList = () => (gaPlan?.members?.length ? `${gaPlan.everyone ? `<p class="ga-everyone">${esc(word("page.group.ready.everyone"))}</p>` : ""}`
  + `<ul class="ga-plan">${gaPlan.members.map(gaPlanRow).join("")}</ul>${gaReadyKeys()}` : "");

function gaDrawer() {
  const list = gaPlanList();
  const held = gaHeld || list ? `<h3>${esc(word("page.group.joint.title"))}</h3>${gaHeld ? `<p class="ga-held">${esc(gaHeld)}</p>` : ""}${list}` : "";
  const big = (gaJoin.tooBig || []).length ? `<p class="ga-held">${esc(word("page.group.join.toobig"))}</p>` : "";
  const join = (gaJoin.joinable.length ? `<h3>${esc(word("page.group.join.title"))}</h3><ul class="ga-join">${gaJoin.joinable.map(gaJoinLine).join("")}</ul>` : "") + big;
  return held + join;
}

function gaAgainKey(m) {
  if (!gaJoin.outside.includes(m.guid)) return "";
  const asked = gaAsked.has(m.guid);
  return ` <button class="key small ga-again" data-ga-again="${esc(m.guid)}"${asked ? " disabled" : ""}`
    + ` title="${esc(word("page.group.again.tip", { name: m.name }))}">${esc(word(asked ? "page.group.again.asked" : "page.group.again"))}</button>`;
}

function gaReady(ready, why = null) {
  postJson("/api/groupserver/ready", why ? { ready, why } : { ready })?.catch((err) => askFailed(word("page.group.ready.failed"), err));
}

function gaClick(e) {
  const mark = app.drawer === "group" && e.target.closest?.("[data-ga-ready], [data-ga-why]");
  if (mark) return gaReady(mark.dataset.gaReady === "1", mark.dataset.gaWhy || null);
  const again = app.drawer === "group" && e.target.closest?.("[data-ga-again]");
  if (again && !again.disabled) {
    const member = again.dataset.gaAgain;
    gaAsked.add(member);
    postJson("/api/groupserver/askagain", { member })?.catch((err) => askFailed(word("page.group.again.failed"), err));
    renderDrawer();
    return;
  }
  const key = app.drawer === "group" && e.target.closest?.("[data-ga-plan]");
  if (!key) return;
  const plan = key.dataset.gaPlan;
  gaAnswer(plan, true);
  gaJoin = { ...gaJoin, joinable: gaJoin.joinable.filter((j) => j.plan !== plan) };
  renderDrawer();
}

function gaAnswer(plan, yes, key = null) {
  postJson("/api/groupserver/answer", { plan, yes })?.catch((err) => {
    gaDialogs.delete(key);
    askFailed(gaWord("failed"), err);
  });
}

const gaDialogKey = (a) => `group:${a.plan}:${a.again ? 1 : 0}`;
function gaDialog(a) {
  const key = gaDialogKey(a);
  gaDialogs.add(key);
  ask({ key, title: gaWord(a.again ? "again" : "title", { name: a.owner }),
        text: a.name ? gaWord("line", { name: a.owner, epic: a.name }) : gaWord("line.unnamed", { name: a.owner }),
        yes: gaWord("yes"), no: gaWord("no"), onYes: () => gaAnswer(a.plan, true, key), onNo: () => gaAnswer(a.plan, false, key) });
}
function gaDialogsFor(asks) {
  const now = new Set(asks.map(gaDialogKey));
  for (const key of [...gaDialogs]) {
    if (now.has(key)) continue;
    gaDialogs.delete(key);
    takeBackAsk(key);
  }
  for (const a of asks) if (!gaDialogs.has(gaDialogKey(a))) gaDialog(a);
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
  gaDialogsFor(snap.groupAsks || []);
  const held = gaHeldLine(snap.plan);
  const join = { joinable: snap.groupJoin?.joinable || [], outside: snap.groupJoin?.outside || [], tooBig: snap.groupJoin?.tooBig || [] };
  const plan = snap.groupPlan || null;
  if (held === gaHeld && sameData(join, gaJoin) && sameData(plan, gaPlan)) return;
  gaHeld = held;
  gaPlan = plan;
  gaAsked = new Set([...gaAsked].filter((g) => join.outside.includes(g)));
  gaJoin = join;
  if (app.drawer === "group") renderDrawer();
});
$("drawer").addEventListener("click", gaClick);
on("groupdrawer", gaDrawer);
on("grouprow", gaAgainKey);
