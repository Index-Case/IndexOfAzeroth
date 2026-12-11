// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
"use strict";

const NEWS_GATHER = 1500;
const NEWS_SHOW = 5000;
const NEWS_KINDS = ["came", "left", "in", "out", "holder", "ready", "unready", "break", "food", "repair", "soon"];
const groupNews = { waiting: new Map(), timer: null, fade: null, seen: null, plan: null, marks: null };

function newsHeard(kind, name) {
  if (!groupNews.waiting.has(kind)) groupNews.waiting.set(kind, []);
  const names = groupNews.waiting.get(kind);
  if (kind === "holder") names.length = 0;
  names.push(name);
  if (!groupNews.timer) groupNews.timer = setTimeout(newsShow, NEWS_GATHER);
}

function newsLine(kind, names) {
  if (kind === "holder") return names[0] === null ? word("page.group.news.holder.you") : word("page.group.news.holder.name", { name: names[0] });
  if (names.length === 1) return word(`page.group.news.${kind}.name`, { name: names[0] });
  if (names.length === 2) return word(`page.group.news.${kind}.two`, { a: names[0], b: names[1] });
  return wordCount(`page.group.news.${kind}`, names.length - 2, { a: names[0], b: names[1] });
}

function newsShow() {
  groupNews.timer = null;
  const box = $("group-news");
  const lines = NEWS_KINDS.filter((k) => groupNews.waiting.has(k)).map((k) => newsLine(k, groupNews.waiting.get(k)));
  groupNews.waiting.clear();
  if (!box || !lines.length) return;
  box.innerHTML = lines.map((l) => `<div>${esc(l)}</div>`).join("");
  box.hidden = false;
  box.classList.remove("leaving");
  clearTimeout(groupNews.fade);
  groupNews.fade = setTimeout(() => box.classList.add("leaving"), NEWS_SHOW);
}
function newsGone(e) {
  const box = e.currentTarget;
  if (e.propertyName === "opacity" && box.classList.contains("leaving")) {
    box.hidden = true;
    box.classList.remove("leaving");
    box.innerHTML = "";
  }
}
$("group-news")?.addEventListener("transitionend", newsGone);

function newsOfLines(live) {
  if (!live) return;
  const lines = live.lines || [];
  const newest = lines.reduce((t, l) => Math.max(t, l.at || 0), groupNews.seen ?? 0);
  if (groupNews.seen !== null) {
    const group = new Set((live.members || []).filter((m) => m.inGroup).map((m) => m.id));
    for (const l of lines) {
      if ((l.at || 0) > groupNews.seen && gmShows("lines", { inGroup: group.has(l.id) })) newsHeard(l.came ? "came" : "left", l.name);
    }
  }
  groupNews.seen = newest;
}

function newsPlanOf(p) {
  if (!p?.group || !planIsMine(p)) return null;
  const names = new Map((p.group.members || []).map((m) => [m.key, m.name]));
  return { id: p.group.id, names, owner: p.group.owner, me: p.playing?.name };
}
function newsOfPlan(p) {
  const was = groupNews.plan, now = newsPlanOf(p);
  groupNews.plan = now;
  if (!was || !now || was.id !== now.id) return;
  const you = (name) => name.split("-")[0] === now.me;
  for (const [key, name] of now.names) if (!was.names.has(key) && !you(name)) newsHeard("in", name);
  for (const [key, name] of was.names) if (!now.names.has(key) && !you(name)) newsHeard("out", name);
  const holder = now.owner !== was.owner && now.names.get(now.owner);
  if (holder) newsHeard("holder", you(holder) ? null : holder);
}

const newsMark = (e) => (!e.inPlan ? null : e.ready ? "ready" : NEWS_KINDS.includes(e.why) ? e.why : "unready");
function newsOfReady(p) {
  const was = groupNews.marks, now = p?.plan ? { id: p.plan, marks: new Map(p.members.map((e) => [e.guid, newsMark(e)])) } : null;
  groupNews.marks = now;
  if (!was || !now || was.id !== now.id) return;
  for (const e of p.members) {
    const mark = now.marks.get(e.guid), before = was.marks.get(e.guid);
    if (!e.you && mark && before && mark !== before) newsHeard(mark, e.name);
  }
}

on("snapshot", (snap) => {
  newsOfLines(snap.groupServer);
  newsOfPlan(snap.plan);
  newsOfReady(snap.groupPlan);
});
