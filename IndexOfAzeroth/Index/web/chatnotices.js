// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
"use strict";

const NOTICES_ASKED_MS = 600000;
const NOTICES_FRESH_MS = 120000;
const NOTICES_ROWS = 4;
const NOTICES_ICON = "inv_misc_note_01";
const noticesSeen = { asked: new Map() };

const noticeKey = (e) => `${e.kind}:${e.name}:${e.kind === "trade" ? `${e.item}:${e.bonus || ""}` : e.dungeon}`;

const noticeRole = (r) => word(`page.notices.role.${r}`);
function noticeRoles(roles) {
  return roles.reduce((out, r, i, all) => (i === 0 ? noticeRole(r) : i < all.length - 1 ? `${out}, ${noticeRole(r)}`
    : word("page.notices.roles.or", { roles: out, role: noticeRole(r) })), "");
}

const noticeWhat = (e) => e.what || (e.kind === "trade" ? word("page.notices.item", { n: e.item }) : e.dungeon);

function noticeWords(e) {
  const said = { seller: e.name, channel: e.channel || "?", what: noticeWhat(e) };
  if (e.kind === "trade") {
    const money = { price: moneyText(e.price), ah: moneyText(e.ah), total: moneyText(e.price * e.units), n: e.units, item: said.what };
    return { title: word("page.notices.title.trade"),
      text: word(e.units > 1 ? "page.notices.trade.lot" : "page.notices.trade.each", { ...said, ...money }) };
  }
  const group = { ...said, dungeon: said.what };
  return { title: word("page.notices.title.lfm"),
    text: e.note ? word("page.notices.lfm.note", { ...group, role: noticeRole(e.role), spec: e.note })
      : word("page.notices.lfm", { ...group, roles: noticeRoles(e.wants) }) };
}

function noticesToAsk(list = app.notices, now = Date.now(), asked = noticesSeen.asked) {
  return (list || []).filter((e) => e.alert && now - e.at * 1000 < NOTICES_FRESH_MS
    && !(now - (asked.get(noticeKey(e)) ?? -Infinity) < NOTICES_ASKED_MS));
}

function applyNotices(now = Date.now()) {
  for (const e of noticesToAsk(app.notices, now)) {
    noticesSeen.asked.set(noticeKey(e), now);
    const w = noticeWords(e);
    ask({ title: w.title, text: w.text, more: word("page.notices.more"), yes: word("page.notices.ok"), no: false });
  }
}

function noticeAge(at, now = Date.now()) {
  const s = Math.max(0, Math.floor(now / 1000 - at));
  return s < 60 ? word("page.notices.age.seconds", { n: s }) : word("page.notices.age.minutes", { n: Math.floor(s / 60) });
}

function noticesHtml(list = app.notices, now = Date.now()) {
  if (!list?.length) return "";
  const rows = list.slice(0, NOTICES_ROWS).map((e) => `<div class="st-queue-what">${esc(word("page.notices.row",
    { what: noticeWhat(e), seller: e.name, age: noticeAge(e.at, now) }))}</div>`).join("");
  return `<div class="st-head st-queue"><img class="st-hic" src="/icon/${NOTICES_ICON}.jpg" alt="">${esc(word("page.notices.head"))}</div>${rows}`;
}

if (typeof module === "object") {
  module.exports = { NOTICES_ASKED_MS, NOTICES_FRESH_MS, NOTICES_ROWS, noticesSeen, noticeKey, noticeRoles, noticeWords,
    noticesToAsk, applyNotices, noticeAge, noticesHtml };
}
