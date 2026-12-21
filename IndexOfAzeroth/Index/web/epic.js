// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
"use strict";


const epicWay = (way) => (way === "safe" || way === "fight" ? way : "any");
const newEpic = (key, anchor, way = "any", name = word("page.epic.title.quest.none"), questLevels = null, anchorIndoors = null,
  dungeonsOut = null, questColours = null) => ({ kind: "epic", key, anchor, anchorIndoors: anchor ? anchorIndoors ?? null : null,
  way: epicWay(way), questLevels: questLevels?.length ? questLevels : null, dungeonsOut: dungeonsOut?.length ? dungeonsOut : null,
  questColours: questColours?.length ? questColours : null, data: null, step: null, name, stops: [], at: 0, lap: 1 });
function epicTitle(t) {
  const kind = (t?.key || "").split(":")[0], name = (t?.name || "").replace(/(\s+(quests?|epic|crafting))+$/i, "");
  const cls = CLASS_ICONS[player.data?.class];
  const quest = (who) => (who ? word("page.epic.title.quest", { name: who }) : word("page.epic.title.quest.none"));
  if (kind === "zone") return name ? word("page.epic.title.zone", { name }) : word("page.epic.title.zone.none");
  if (kind === "log") return quest(app.who?.name);
  if (kind === "class") return cls ? quest(cls[0].toUpperCase() + cls.slice(1)) : word("page.epic.title.class.none");
  if (kind === "prof") return name ? word("page.epic.title.prof", { name }) : word("page.epic.title.prof.none");
  if (kind === "camp") return word("page.epic.title.camp");
  if (kind === "craft") return word("page.craft.title", { item: name });
  if (kind === "speed") return t.name || word("page.quests.speed");
  return quest(name);
}
const isCraft = (key) => (key || "").startsWith("craft:");
const isProfEpic = (key) => /^(craft|prof):/.test(key || "");

function startEpic(d) {
  const run = app.tracks.epic, label = d.label || word("page.epic.label", { name: d.name });
  const held = heldPlan(d);
  if (held) return askKept(d, label, held);
  const kept = !d.replan && (keptEpic(d.key) || keptSide(d.key));
  if (kept) return kept === app.plan ? reopenEpic(kept) : reopenSide(kept);
  if (sideRunning(d.key)) return startSide(d, label);
  if (run && run.key !== d.key && isProfEpic(d.key)) {
    const said = { epic: label, running: run.name }, full = sideFull(d.key);
    return ask({ title: word("page.craft.side.title", said), text: word("page.craft.side.ask", said), more: word("page.craft.side.more", said),
                 yes: word("page.craft.side.yes"), yesOff: full && word("page.craft.side.full", { ...said, first: full[0], second: full[1] }),
                 also: { label: word("page.craft.side.replace"), on: () => beginEpic(d, label) },
                 no: word("page.craft.side.no"), onYes: () => startSide(d, label) });
  }
  if (run && run.key !== d.key && !d.replan) {
    return ask({ title: word("page.epic.one.title"), text: word("page.epic.one.text", { running: run.name, epic: label }),
                 yes: word("page.epic.one.yes"), no: word("page.epic.one.no"), onYes: () => nestedFirst(d, label) });
  }
  nestedFirst(d, label);
}
function nestedFirst(d, label, fresh = false) {
  if (d.replan || isProfEpic(d.key)) return beginEpic(d, label);
  const owner = app.character;
  const me = playerWorld(), s = startSettings(d), q = new URLSearchParams({ key: d.key });
  if (me) { q.set("inst", me.inst); q.set("n", me.n.toFixed(1)); q.set("w", me.w.toFixed(1)); }
  if (s.questLevels) q.set("levels", s.questLevels.map(([lo, hi]) => `${lo}-${hi ?? ""}`).join("."));
  return getJson(`/api/epic/nested?${q}`, { key: null }).then((r) => {
    if (owner !== app.character) return;
    const first = !fresh && r?.nested?.[0], runs = r?.include || [];
    if (first) {
      const said = { name: d.name, dungeon: first.name, quest: first.quest, opener: first.opener };
      return ask({ title: word("page.epic.nested.title", said), text: word("page.epic.nested.text", said),
                   more: word("page.epic.nested.more", said), yes: word("page.epic.nested.yes"),
                   onYes: () => startEpic({ key: first.key, name: first.name }),
                   also: { label: word("page.epic.nested.no"), on: () => beginEpic(d, label) }, no: word("page.epic.nested.not-now") });
    }
    if (!runs.length) return beginEpic(d, label);
    const dungeon = andList(runs.map((x) => x.name));
    return ask({ title: word("page.epic.include.title", { dungeon }),
                 text: runs.map((x) => word("page.epic.include.text", { quest: x.quest, opener: x.opener, dungeon: x.name })).join(" "),
                 more: wordCount("page.epic.include.more", runs.length, { dungeon }), yes: word("page.epic.include.yes"),
                 onYes: () => beginEpic({ ...d, dungeonsOut: [] }, label),
                 also: { label: word("page.epic.include.no"), on: () => beginEpic({ ...d, dungeonsOut: runs.map((x) => x.key) }, label) },
                 no: word("page.epic.include.not-now") });
  }, () => owner === app.character && beginEpic(d, label));
}

const asideEpic = () => (isProfEpic(app.plan?.key) && app.plan?.aside && planIsMine({ ...app.plan.aside, playing: app.plan.playing })
  ? app.plan.aside : null);
function backKey() {
  const a = asideEpic(), name = a && epicTitle(a);
  return a ? `<button data-epic-back title="${esc(word("page.craft.back.tip", { epic: name }))}">${esc(word("page.craft.back", { epic: name }))}</button>` : "";
}
function backEpic() {
  const a = asideEpic();
  if (!a) return;
  postJson("/api/shared/back", {}).then((r) => {
    if (!r?.back) return refreshShared();
    app.stoppedHere = null;
    app.tracks.epic = newEpic(a.key, a.anchor || null, a.mode, a.name, a.questLevels, a.anchorIndoors, a.dungeonsOut, a.questColours);
    saveTrack("epic");
    refreshEpic(true);
    setTimeout(refreshShared, 500);
    showToast(word("page.craft.back.done", { epic: epicTitle(a) }));
  }, (e) => askFailed(word("page.craft.back.failed"), e));
}

const PICK_KEY = { vendor: "buy", auction: "buy", grind: "grind", gather: "grind", quest: "quest", craft: "craft" };
function materialsHtml(t) {
  const rows = t?.data?.materials, crafts = craftsHtml(t);
  if (!rows?.length) return crafts;
  return `${crafts}<div class="plan-materials"><span class="plan-next-label">${esc(word("page.craft.materials"))}</span>${rows.map(materialRowHtml).join("")}</div>`;
}
function craftsHtml(t) {
  const rows = t?.data?.route;
  if (!rows?.length) return "";
  const line = (r) => `<div class="guide-line">${esc(word("page.craft.route.row", { from: r.from, to: r.to, count: num(r.crafts),
    item: r.item, colour: r.colour }))}</div>`;
  return `<div class="plan-next"><span class="plan-next-label">${esc(word("page.craft.route"))}</span><div>${rows.map(line).join("")}</div></div>`;
}
const MATERIAL_WAY = { vendor: (f) => word("page.craft.row.vendor", f), grind: (f) => word("page.craft.row.grind", f),
  gather: (f) => word("page.craft.row.gather", f), quest: (f) => word("page.craft.row.quest", f), craft: (f) => word("page.craft.row.craft", f) };
function materialWay(r) {
  const fill = { item: r.name, count: num(r.short), zone: r.zone, quest: r.quest };
  if (r.pick === "auction") return esc(word("page.craft.row.auction", { ...fill, coins: "\u0001" })).replace("\u0001", money(r.cost));
  return esc((MATERIAL_WAY[r.pick] || ((f) => word("page.craft.row.none", f)))(fill));
}
function materialRowHtml(r, i) {
  const need = r.kind === "pattern" ? word("page.craft.row.pattern", { item: r.name })
    : r.banked ? word("page.craft.row.need.bank", { count: num(r.need), item: r.name, have: num(r.have), bank: num(r.banked) })
      : word("page.craft.row.need", { count: num(r.need), item: r.name, have: num(r.have) });
  return `<div class="plan-material" style="--depth:${Math.max(0, r.depth - 1)}"><div class="pm-item"><img class="market-ic q${r.q}"
    src="/icon/${r.iconStored ? r.icon : "inv_misc_questionmark"}.jpg" alt=""><span class="market-name q${r.q}">${esc(r.name)}</span></div>
    <div class="guide-line">${esc(need)}</div><div class="guide-line muted">${materialWay(r)}</div>
    <span class="market-keys">${ITEM_KEYS.map((k) => itemKeyHtml(r, i, k, { hover: "pick", on: PICK_KEY[r.pick] })).join("")}</span></div>`;
}
function pickMaterial(t, i, key) {
  const r = t?.data?.materials?.[i];
  if (!r) return null;
  const way = key === "buy" ? (r.vendor ? "vendor" : "auction") : key === "grind" ? r.keys.grind : key;
  if (PICK_KEY[r.pick] === key && (key !== "grind" || r.pick === way)) return null;
  return postJson("/api/shared/pick", { key: t.key, item: r.item, way }).then((got) => {
    if (!got?.set) return showToast(word("page.craft.pick.failed"));
    startEpic({ key: t.key, name: t.name, label: t.label, replan: true });
  }, (e) => askFailed(word("page.craft.pick.failed"), e));
}
function startSettings(d) {
  const run = app.tracks.epic, same = d.replan && run?.key === d.key;
  const levels = same && !d.fresh ? run.questLevels : d.questLevels;
  const colours = same && !d.fresh ? run.questColours : d.questColours;
  const out = d.dungeonsOut ?? (same ? run.dungeonsOut : null);
  return { way: epicWay(run?.way), questLevels: levels?.length ? levels : null, questColours: colours?.length ? colours : null,
           dungeonsOut: out?.length ? out : null };
}
const tickedLevels = (key) => ((key || "").startsWith("zone:") ? zoneLevels() : null);
const tickedColours = (key) => ((key || "").startsWith("zone:") ? zoneTicked() : null);

function heldPlan(d) {
  if (d.replan || isProfEpic(d.key)) return null;
  const closed = keptEpic(d.key);
  if (closed) return { kind: "closed", rec: closed, left: closed.left };
  const run = app.tracks.epic;
  if (run?.key === d.key) {
    return { kind: "running", rec: app.plan?.key === d.key ? app.plan : { mode: run.way, questLevels: run.questLevels,
                                                                           questColours: run.questColours, dungeonsOut: run.dungeonsOut },
             progress: runProgress(d.key) };
  }
  const aside = asideEpic();
  return aside?.key === d.key ? { kind: "aside", rec: aside, left: aside.left } : null;
}
function runProgress(key) {
  const g = gameGuide(), lp = loadedPlan()?.epic;
  if (!g || lp?.key !== key) return null;
  const live = g.states ? g : null;
  const { steps, states, cur } = runOrder(lp.steps || [], live?.states || [], g.cur || 0, live?.moves, live?.chores);
  const { done, all } = planProgress(steps, states, cur, live, g, app.status?.nums?.epicBefore || 0, false);
  return { done, all };
}

const KEPT_WAY = { safe: () => word("both.kept.way.safe"), fight: () => word("both.kept.way.fight"), any: () => word("both.kept.way.any") };
const NOW_WAY = { safe: () => word("both.kept.now.safe"), fight: () => word("both.kept.now.fight"), any: () => word("both.kept.now.any") };
const keptLevels = (ranges) => (ranges?.length ? andList(ranges.map(([lo, hi]) => (hi == null ? word("both.kept.range.up", { lo })
  : lo === hi ? word("both.kept.range.one", { lo }) : word("both.kept.range", { lo, hi })))) : null);
function keptSettings(key, rec, now) {
  const way = epicWay(rec.mode);
  const lines = [{ text: KEPT_WAY[way](), differs: way !== now.way && NOW_WAY[now.way]() }];
  if ((key || "").startsWith("zone:")) {
    const was = keptLevels(rec.questLevels), is = keptLevels(now.questLevels);
    lines.push({ text: was ? word("both.kept.levels", { levels: was }) : word("both.kept.levels.all"),
                 differs: was !== is && (is ? word("both.kept.now.levels", { levels: is }) : word("both.kept.now.levels.all")) });
  }
  const out = (rec.dungeonsOut || []).map((k) => dungeon.byKey[k]?.name).filter(Boolean);
  if (out.length) lines.push({ text: word("page.epic.kept.out", { dungeon: andList(out) }) });
  return lines;
}
const SKIP_NAMES = { train: (s) => word("both.kept.skip.train", s), bind: (s) => word("both.kept.skip.bind", s),
  flightpath: (s) => word("both.kept.skip.flightpath", s), sell: () => word("both.kept.skip.sell"), repair: () => word("both.kept.skip.repair"),
  restock: (s) => ({ water: word("both.kept.skip.restock.water"), ammo: word("both.kept.skip.restock.ammo"),
    ankh: word("both.kept.skip.restock.ankh"), camp: word("both.kept.skip.restock.camp") })[s.thing] };
function keptSkips(key) {
  return getJson(`/api/epic/skips?key=${encodeURIComponent(key)}`, { key: null }).then((r) => {
    const names = (r?.skips || []).map((s) => SKIP_NAMES[s.what]?.(s)).filter(Boolean);
    return names.length ? [{ text: wordCount("both.kept.skips", names.length, { names: andList(names) }) }] : [];
  }, () => []);
}
async function askKept(d, label, held) {
  const epic = epicTitle({ key: d.key, name: d.name }), running = epicTitle(app.tracks.epic);
  const lines = [...keptSettings(d.key, held.rec, startSettings(d)), ...await keptSkips(d.key)];
  const count = held.progress ? word("both.kept.done.now", held.progress)
    : Number.isFinite(held.left) ? wordCount("both.kept.left", held.left) : "";
  const said = { closed: word("both.kept.closed", { epic }), running: word("both.kept.running", { epic }),
                 aside: word("both.kept.aside", { epic, running }) }[held.kind];
  const carry = { closed: () => reopenEpic(held.rec), running: () => {}, aside: () => backEpic() }[held.kind];
  const carryTip = { closed: word("both.kept.carry.closed", { epic }), running: word("both.kept.carry.running", { epic }),
                     aside: word("both.kept.carry.aside", { epic, running }) }[held.kind];
  return ask({ title: word("both.kept.title.start", { epic }), text: count ? `${said} ${count}` : said, lines,
               yes: word("both.kept.carry"), yesTip: carryTip, onYes: carry, no: word("both.kept.not-now"),
               also: { label: word("both.kept.fresh"), on: () => nestedFirst(d, label, true),
                       tip: held.kind === "aside" ? word("both.kept.fresh.aside", { epic, running }) : word("both.kept.fresh.tip", { epic }) } });
}

function beginEpic(d, label) {
  const me = playerWorld(), s = startSettings(d);
  app.tracks.epic = newEpic(d.key, me ? [me.inst, me.n, me.w] : null, s.way, d.name, s.questLevels, youIndoors(), s.dungeonsOut,
    s.questColours);
  app.tracks.epic.planReady = true;
  app.tracks.epic.startedAt = Date.now();
  app.tracks.epic.planBefore = app.plan?.version ?? null;
  app.tracks.epic.brokeBefore = app.plan?.broke?.at ?? null;
  if (d.keepParked?.length) app.tracks.epic.keepParked = d.keepParked;
  app.stoppedHere = null;
  saveTrack("epic");
  refreshEpic(true);
  showToast(d.replan && d.fresh ? word("page.epic.started.zero", { name: d.name })
    : d.replan ? (d.keepParked?.length ? word("page.epic.started.replan.parked", { name: d.name }) : word("page.epic.started.replan", { name: d.name }))
      : word("page.epic.started", { epic: `${label[0].toUpperCase()}${label.slice(1)}` }));
}

let epicSig = "", epicAgain = false;
const planWorked = (t) => app.plan?.progress?.key === t.key;
function refreshEpic(force) {
  const t = app.tracks.epic;
  if (!t) return;
  if (t.waiting && planWorked(t)) {
    t.waiting = null;
    askNow("epic");
  }
  const sig = JSON.stringify([t.key, app.character, app.quests?.log, app.quests?.done, app.state?.level, app.plan?.version]);
  const changed = !!force || sig !== epicSig;
  if (!changed && !epicAgain) return;
  const q = new URLSearchParams({ key: t.key });
  if (t.anchor) { q.set("inst", t.anchor[0]); q.set("n", t.anchor[1].toFixed(1)); q.set("w", t.anchor[2].toFixed(1)); }
  if (t.anchor && t.anchorIndoors != null) q.set("indoors", t.anchorIndoors ? "1" : "0");
  if (t.questLevels) q.set("levels", t.questLevels.map(([lo, hi]) => `${lo}-${hi ?? ""}`).join("."));
  if (t.questColours) q.set("colours", t.questColours.join("."));
  if (t.dungeonsOut) q.set("out", t.dungeonsOut.join("."));
  if (t.keepParked) q.set("parked", t.keepParked.join("."));
  const character = app.character;
  const asked = askFor("epic", async () => {
    const read = () => getJson(`/api/epic?${q}`, { key: null, accept: [409] });
    let data = await read();
    if (data.waiting && app.link?.ok === false && character && t.startedAt && app.tracks.epic === t && character === app.character) {
      t.waiting = data.waiting;
      renderTracks();
      q.set("waitFor", character);
      data = await read();
    }
    if (data.waiting) throw Object.assign(new Error("waiting for the game"), { waiting: data.waiting });
    return data;
  }, { force: changed });
  if (!asked) return;
  epicSig = sig;
  epicAgain = false;
  asked.then((data) => {
    if (app.tracks.epic !== t) return;
    t.waiting = null;
    if (data.speed && data.key && data.key !== t.key) {
      t.key = data.key;
      t.name = word("both.speed.name", { to: data.speed.to });
      saveTrack("epic");
    }
    setEpicData(t, data);
  }, (e) => {
    epicAgain = true;
    if (app.tracks.epic !== t) return;
    t.waiting = (!planWorked(t) && e.waiting) || null;
    renderTracks();
  });
}

const stepPlace = (s) => JSON.stringify([s?.inst, s?.at, s?.loop, s?.ways]);
const epicAllDone = (d) => !!d && !d.steps?.length && !!d.quests?.length && d.quests.every((q) => q.state === "done");
function setEpicData(t, data) {
  const cur = gameStep(t, data) || data.steps[0] || null, was = t.step || t.heldStep;
  t.data = data;
  t.name = data.name;
  askShared(t);
  const same = was && cur && was.kind === cur.kind && was.quest === cur.quest && was.text === cur.text;
  const back = same && !t.step;
  const fuller = same && !back && (!!cur.spawns?.length !== !!was.spawns?.length || !!cur.loop?.length !== !!was.loop?.length
    || stepPlace(cur) !== stepPlace(was));
  t.heldStep = !cur && !epicAllDone(data) ? was : null;
  if (same && !back && !fuller) t.step = cur;
  if (!same || back || fuller) {
    t.step = cur;
    t.stops = cur?.loop?.length ? cur.loop.map((p) => (p[2] != null ? [p[0], p[1], p[2]] : [p[0], p[1]])) : cur?.at ? [cur.at] : [];
    t.loop = !!cur?.loop?.length;
    t.inst = cur?.inst ?? null;
    t.at = 0; t.lap = 1; t.path = null; t.asked = null; t.route = null; t.routeAsked = null; t.routePending = false;
    if (was && cur && !back && !fuller && !writtenPlan(t)) showToast(word("page.epic.moved", { step: cur.text }));
    if (was && !cur && epicAllDone(data)) showToast(word("page.epic.all-done", { name: data.name }));
  }
  renderTracks();
}

app.shared = null;
let sharedAsked = "";
let sharedToast = false;
const SHARED_AGAIN_MS = 3000;
const sharedCode = (s) => s.k === "S" ? `S${s.what}:${s.npc}` : `${s.k}${s.ids.join(".")}`;
const planIsMine = (p) => !!p?.key && charSame(p.char, p.playing);
app.plan = null;
app.loadedPlan = null;
app.epicLive = null;
const loadedVersion = () => app.status?.nums?.sharedVersion || 0;
function loadedPlan() {
  const v = loadedVersion();
  if (!v) return null;
  if (app.shared?.version === v) return app.shared;
  if (app.loadedPlan?.version === v) return app.loadedPlan;
  const asked = app.loadedAsked !== v && getJson(`/api/shared?version=${v}`);
  if (asked) {
    app.loadedAsked = v;
    asked.then((sh) => { if (sh?.version === v) { app.loadedPlan = sh; renderTracks(); } }, () => { app.loadedAsked = 0; });
  }
  return null;
}
const planSteps = () => loadedPlan()?.epic?.steps || null;
function gameGuide() {
  const lp = loadedPlan(), live = app.epicLive, nums = app.status?.nums || {}, v = loadedVersion();
  if (!lp?.epic || !charSame(lp.epic.char, app.plan?.playing)) return null;
  if (live?.running && live.version === v) return live;
  if (live && !live.running && live.stopped) return null;
  return nums.epicStep != null ? { running: true, version: v, cur: nums.epicStep, done: nums.epicDone } : null;
}
function planInGame(t) {
  if (!t || t.kind !== "epic") return null;
  if (gameGuide() && loadedPlan().epic.key === t.key) return "running";
  const p = app.plan;
  if (p?.key !== t.key || !planIsMine(p)) return null;
  return loadedVersion() !== p.version ? "ready" : "loaded";
}
function writtenPlan(t) {
  const sh = app.shared;
  return composeMode(t) === "waiting" && sh?.version === app.plan.version && sh.epic?.key === t.key && sh.epic.steps?.length ? sh : null;
}
const STEP_WORDS = { noun: word("page.epic.step.noun"), first: word("page.epic.step.first") };
const writtenKey = (w) => `plan ${w.version}`;
function planLeg(plan, k) {
  const s = plan.steps[k];
  return { inst: s.inst, walks: s.lg || [], reds: s.red?.lg || [] };
}
const planStepSpans = (plan) => plan.steps.map((s, k) => ({ inst: s.inst, name: s.text, id: k, outOnly: true,
  pts: [...(s.lg?.length ? planLeg(plan, k).walks.flat() : [s.at]), ...(s.loop || [])].filter(Boolean).map((p) => [p[0], p[1]]) }));
const pickedStep = (t, w = writtenPlan(t)) => legIndex(planStepSpans(w.epic), "epic", writtenKey(w));
function lookedLeg(t) {
  const w = t?.kind === "epic" && writtenPlan(t);
  return w ? planLeg(w.epic, pickedStep(t, w)) : null;
}
function shownPlan(t) {
  const w = writtenPlan(t);
  if (w) return { p: w.epic, g: null, inspect: true };
  return planInGame(t) === "running" && planSteps() ? { p: loadedPlan().epic, g: gameGuide(), inspect: false } : null;
}
const stoppedHereOnly = () => [
  ...(app.plan?.key && app.plan.closed && (app.epicLive?.running || app.status?.nums?.epicStep != null) ? [app.plan] : []),
  ...myProfs().filter((p) => p.closed && sideLive(p))];
const closedEpic = () => (!app.tracks.epic && !dismissedClose(app.plan) ? keptEpic(app.plan?.key) : null);
const keptEpic = (key) => (!!key && app.plan?.key === key && app.plan.closed && planIsMine(app.plan) ? app.plan : null);
function closedEpicHtml(p) {
  const name = p.name || word("page.epic.the-quest-epic.start");
  const dismiss = p.closed.game ? `<button data-epic-dismiss title="${esc(word("page.epic.closed.dismiss.tip"))}">${esc(word("page.epic.closed.dismiss"))}</button>` : "";
  return panelHead(p.name || word("page.epic.title.quest.none"), trackStyle("epic", p).help,
    `${backKey()}<button data-epic-reopen title="${word("page.epic.reopen.tip")}">${word("page.epic.reopen")}</button>${dismiss}`,
    { track: true, glide: true }) + `<div class="guide-line muted">${esc(word("page.epic.closed.line", { name }))}</div>`;
}
function reopenEpic(p = closedEpic()) {
  if (!p) return;
  const closedInGame = !!p.closed.game;
  postJson("/api/shared/open", { key: p.key }).then((r) => {
    if (!r?.opened) return refreshShared();
    app.stoppedHere = null;
    app.tracks.epic = newEpic(p.key, p.anchor || null, p.mode, undefined, p.questLevels, p.anchorIndoors, p.dungeonsOut,
      p.questColours);
    saveTrack("epic");
    refreshEpic(true);
    setTimeout(refreshShared, 500);
    const name = p.name || word("page.epic.the-quest-epic.start");
    showToast(closedInGame ? word("page.epic.reopened.game", { name }) : word("page.epic.reopened", { name }));
  }, (e) => askFailed(word("page.epic.reopen.failed"), e));
}
function reopenedHere(t) {
  const p = app.plan, live = app.epicLive;
  return !!t && p?.key === t.key && !p.closed && !!p.opened?.game && planIsMine(p) && !live?.running ? p : null;
}
const newerPlan = (t) => {
  const p = app.plan;
  if (producing(t)) return null;
  if (p?.key !== t?.key || !planIsMine(p)) return null;
  return newerOf(p, p.version, loadedVersion(), p.advice);
};
function newerOf(p, version, loaded, advice) {
  if (!p || version === loaded) return null;
  if (p.fresh && p.start && loaded < p.start) return { ...p, rating: "start" };
  const a = advice?.loaded === loaded && advice?.version === version ? advice : null;
  if (a) return { ...p, rating: a.rating, reasons: a.reasons };
  return p.rating === "minor" || p.against === loaded ? p : { ...p, rating: "minor", reasons: [] };
}
const reloadAsksNewer = (p) => p.rating === "start" || (p.rating !== "minor" && directorAllows("reload", p.rating === "needed"));
function newerPlanHtml(p, runs = false) {
  if (reloadAsksNewer(p)) return "";
  const why = planReasons(p.reasons || []), fill = { why: esc(why.text) };
  const said = runs ? (why.text ? word("page.epic.newer.runs.why", fill) : word("page.epic.newer.runs"))
    : why.text ? word("page.epic.newer.why", fill) : word("page.epic.newer");
  return `<div class="guide-line plan-minor"${why.tip ? ` title="${esc(why.tip)}"` : ""}>${said}</div>`;
}
const startedHereSince = (t, at) => !!t?.startedAt && t.startedAt > (at || 0) * 1000;
function syncEpicWithGame() {
  const g = gameGuide(), t = app.tracks.epic, live = app.epicLive, lp = g && loadedPlan().epic;
  const sh = app.stoppedHere;
  if (sh && (sh.version !== loadedVersion() || (app.plan?.opened?.at || 0) * 1000 > (sh.at || 0))) app.stoppedHere = null;
  if (lp && (!t || t.key !== lp.key) && app.plan?.key === lp.key && !app.plan.closed && app.stoppedHere?.key !== lp.key
      && !startedHereSince(t, lp.written)) {
    app.tracks.epic = newEpic(lp.key, lp.anchor || null, app.plan.mode ?? lp.mode, undefined, app.plan.questLevels,
      lp.anchorIndoors, app.plan.dungeonsOut, app.plan.questColours);
    saveTrack("epic");
    refreshEpic(true);
    return showToast(word("page.epic.game.runs", { name: lp.name || word("page.epic.the-quest-epic") }));
  }
  const closed = t && app.plan?.key === t.key ? app.plan.closed : null;
  if (closed && !startedHereSince(t, closed.at)) {
    stopTrack("epic", true);
    if (closed.by === "game") showToast(word("page.epic.game.closed", { name: t.name || word("page.epic.the-quest-epic") }));
    return;
  }
  const p = app.plan;
  if (t && p?.playing && !planInGame(t) && p.working !== t.key && !startedHereSince(t, p.written)) {
    app.tracks.epic = null;
    return saveTrack("epic");
  }
  followLead(t, g);
}
function followLead(t, g = gameGuide()) {
  const w = writtenPlan(t);
  const at = w ? `${writtenKey(w)}:${pickedStep(t, w)}` : g && `${g.cur}:${g.handIn || ""}:${stopsOut(g.cur).join(",")}`;
  if (!t?.data || !at || at === t.gameCur) return false;
  t.gameCur = at;
  setEpicData(t, t.data);
  return true;
}
const PLAN_ICON = { P: "pickup", T: "turnin", O: "objective", D: "dungeon" };
const PLAN_OBJECTIVE = { kill: "objective", loot: "loot", grab: "grab", use: "use", talk: "talk", heal: "heal", event: "event",
                         explore: "explore", escort: "escort", buy: "vendor", pickpocket: "pickpocket" };
const PLAN_ERRAND = { train: "train", repair: "bank", sell: "bank", restock: "vendor", bind: "inn", flightpath: "flight",
                      learn: "train", supplies: "vendor", craft: "train", camp: "camp", wall: "warning",
                      drop: "incomplete" };
const planIcon = (name, words = "") => `<img class="ui-icon" src="/ui/${name}.png" alt="${esc(words)}">`;
function stepItemIcon(s) {
  if (s.k !== "O" || !s.it || (s.ic !== "grab" && s.ic !== "loot")) return null;
  const icon = app.itemInfo?.[s.it]?.icon;
  if (!icon) wantItemInfo([s.it], () => renderTracks());
  return icon ? `<img class="ui-icon" src="/icon/${esc(icon)}.jpg" alt="">` : null;
}
const stepIconName = (s) => s.k === "S" ? PLAN_ERRAND[s.what] || "vendor"
  : (s.k === "O" && PLAN_OBJECTIVE[s.ic]) || PLAN_ICON[s.k] || "objective";
const stepIcon = (s) => stepItemIcon(s) || planIcon(stepIconName(s));
const nextWords = (s) => s.text || s.name || "";
const REASON_WORDS = wordsOf("both.reason");
function reasonWords(s, now = null, st = null) {
  const noRoute = noRouteWords(s, st);
  if (noRoute) return noRoute;
  const [code, args] = Array.isArray(s?.rn) ? s.rn : [];
  return TRAVEL.has(code) ? (now ? reasonLine(code, now) : "") : reasonLine(code, args);
}
const NO_ROUTE_WORDS = wordsOf("both.no-route"), HEIGHT_WORDS = wordsOf("both.height");
function noRouteWords(s, st = null) {
  if (st === "done" || st === "skipped") return "";
  return (typeof s?.nr === "string" && NO_ROUTE_WORDS[s.nr]) || (typeof s?.hg === "string" && HEIGHT_WORDS[s.hg]) || "";
}
function reasonLine(code, args) {
  const key = args?.key || code;
  const text = typeof key === "string" ? REASON_WORDS[key] : null, one = REASON_WORDS[`${key}.one`];
  if (!text) return "";
  const fill = args && typeof args === "object" ? args : {};
  const counted = !!one && [...text.matchAll(/\{(\w+)\}/g)].some(([, k]) => fill[k] === 1 && !one.includes(`{${k}}`));
  return fillWords(counted ? one : text, fill) || "";
}
const TRAVEL = new Set(["hearth", "bind"]);
function travelNow(s, state, leading, ride = null) {
  const [code, args] = Array.isArray(s?.rn) ? s.rn : [];
  if (!leading || !TRAVEL.has(code)) return null;
  if (code === "hearth") return hearthNow(s, ride);
  if (state === "done" || state === "skipped") return null;
  return { ...(args || {}), at: placeHere() === args?.town ? 1 : null };
}
function hearthNow(s, ride = null) {
  if (!s?.hearth || app.status?.nums?.epicItem !== HEARTH.item) return null;
  const town = s.hearth.t, here = placeHere();
  return { town, min: Math.max(1, Math.round(hearthSaves(s, playerWorld()) / 60)), stops: here && here !== town ? [here, town] : null, at: 1,
    ...(ride?.kind === "hearth" ? { key: "hearth-saves" } : {}) };
}
function placeHere() {
  const me = playerWorld();
  return (me && DirectorRules.town(app.shared?.towns, me.inst, me.n, me.w)) || app.state?.zone || null;
}
const OBJECTIVES_MOST = 4;
const logObjectives = (id) => (app.questlog?.entries || []).find((e) => e.id === id)?.objectives || [];
function shownObjectives(s) {
  if (!s || s.k === "P") return [];
  if (s.objs?.length) return s.objs.map((o, k) => ({ id: s.key, k, o }));
  return (s.ids || []).flatMap((id) => logObjectives(id).map((o, k) => ({ id, k, o })))
    .filter(({ id, o }) => !(s.k === "D" && carriedBy(s, id, o))).slice(0, OBJECTIVES_MOST);
}
function carriedBy(s, id, o) {
  const text = (o?.text || "").toLowerCase();
  return (s.cy || []).find((c) => c.q === id && c.n && text.includes(c.n.toLowerCase())) || null;
}
function stepObjective(x, objs) {
  if (!x.target || x.get || !objs?.length) return -1;
  const want = x.target.toLowerCase(), has = (ob) => (ob.text || "").includes(x.target);
  const exact = objs.findIndex((ob) => has(ob) && objThing(ob.text).toLowerCase() === want);
  return exact >= 0 ? exact : objs.findIndex(has);
}
function rowKeys(steps, id, k, o) {
  const t = steps.find((x) => x.k === "O" && x.ids?.[0] === id && x.mobs?.length && stepObjective(x, logObjectives(id)) === k);
  return t ? t.mobs : [objThing(o.text)];
}
const mobColours = { kept: {} };
function rowColours(s, steps, along) {
  const keys = [], at = [];
  const add = (id, k, o) => { keys.push(rowKeys(steps, id, k, o)); at.push(`${id}:${k}`); };
  for (const { id, k, o } of shownObjectives(s)) add(id, k, o);
  for (const x of along) {
    const a = alongObjective(x);
    if (a) add(a.id, a.k, a.o);
  }
  const got = DirectorRules.colours(keys, mobColours.kept);
  mobColours.kept = got.kept;
  return Object.fromEntries(at.map((w, n) => [w, DirectorRules.table.badges.mobs[got.rows[n] - 1]]));
}
function objThing(text) {
  const t = String(text ?? "").replace(/\d+\s*\/\s*\d+/g, "").replace(/^\s*:\s*/, "").replace(/\s*:\s*$/, "")
    .replace(/\s+slain\s*$/, "").trim();
  return t || String(text ?? "");
}
function objCounts(o) {
  const m = /(\d+)\s*\/\s*(\d+)/.exec(o.text || "");
  return { done: o.done ?? (m ? +m[1] : 0), need: o.need ?? (m ? +m[2] : 0) };
}
const objLeft = (o, c) => (o.finished ? "" : c.need - c.done > 0 ? word("page.epic.obj.left", { n: c.need - c.done }) : word("page.epic.obj.wanted"));
const objTitle = (o, c) => (c.need >= 1 ? `${Math.min(c.done, c.need)}/${c.need} ${objThing(o.text)}`
  : objThing(o.text));
function objectivesHtml(s, colours, levels = false) {
  const shown = shownObjectives(s);
  return shown.map(({ id, k: n, o }) => {
    const c = objCounts(o), p = o.finished ? 100 : c.need > 0 ? Math.round(Math.min(c.done, c.need) / c.need * 100) : 0;
    const title = objTitle(o, c), left = objLeft(o, c);
    const k = levels && s.lv ? (s.mobs || []).findIndex((x) => (o.text || "").includes(x)) : -1;
    const lv = k >= 0 ? ` <small>${mobLevelHtml(stepMobLevels(s, k))}</small>` : "";
    return `<div class="guide-line plan-obj${o.finished ? " done" : ""}" style="--p:${p}%;--c:${o.finished ? "var(--card-green)" : colours[`${id}:${n}`]}"><span class="obj-title">${
      itemNamed(title, o.item, o.itemName)}${lv}</span>${left ? `<span class="obj-left">${left}</span>` : ""}</div>`;
  }).join("") + bagSlotsHtml(s, shown.map((r) => r.o));
}
function bagSlotsHtml(s, objectives) {
  const free = app.status?.nums?.bagFree;
  if (s?.k !== "O" || typeof free !== "number") return "";
  const want = DirectorRules.slots((objectives || []).map((o) => {
    const c = objCounts(o);
    return { item: o.type === "item", have: c.done, need: c.need, finished: !!o.finished };
  }), free);
  if (!want) return "";
  const title = DirectorRules.line("heads", want === 1 ? "bag_slot" : "bag_slots", { n: want });
  return `<div class="guide-line plan-obj bag-short" style="--p:${Math.round(free / want * 100)}%;--c:var(--error)"><span class="obj-title">${
    esc(title)}</span><span class="obj-left">${word("page.epic.obj.left", { n: want - free })}</span></div>`;
}
const stepMobLevels = (s, k) => (s.lv?.[k]?.length ? s.lv[k] : null);
function nextChainsHtml(p) {
  const nx = p?.key?.startsWith("log:") ? p.next || [] : [];
  return nx.length ? `<div class="guide-line">${word("page.epic.chains", { names: esc(nx.map((q) => q.name).join(", ")) })}</div>
    <button class="key small" data-epic-next="${nx.map((q) => q.id).join(".")}">${word("page.epic.chains.start")}</button>` : "";
}
function handInStep(p, steps, g, cur) {
  const id = g?.handIn, at = cur ? steps?.[cur - 1] : null;
  if (!id || ((at?.k === "T" || at?.k === "P") && at.ids?.[0] === id)) return null;
  const you = playerWorld(true);
  const gap = (e) => you && e.i === you.inst ? Math.hypot(e.at[0] - you.n, e.at[1] - you.w) : Infinity;
  const e = (p?.ends || []).filter((x) => x.q === id && x.at).sort((a, b) => gap(a) - gap(b))[0];
  const name = (app.questlog?.entries || []).find((x) => x.id === id)?.title || word("page.epic.quest.id", { id });
  return { k: "T", ids: [id], name, npc: e?.npc, inst: e?.i, at: e?.at, extra: true,
           text: e?.npc ? word("page.epic.turnin.npc", { name, npc: e.npc }) : word("page.epic.turnin", { name }) };
}
const stepQuest = (x) => x?.name || x?.text || "";
function leadLine(g, steps, at, s, plan = null) {
  const r = g?.reason;
  if (!r) {
    if (!s || !g?.handIn) return "";
    const key = s.k === "P" ? (s.npc ? "pickup" : "pickup_here") : (s.npc ? "handin" : "handin_here");
    return DirectorRules.quiet(key) ? "" : DirectorRules.say(key, { won: stepQuest(s), wonNpc: s.npc }) || "";
  }
  if (DirectorRules.quiet(r.key)) return "";
  const k = r.other ? (at || []).indexOf(r.other) : -1;
  const other = k >= 0 ? steps[k] : r.otherQuest ? handInStep(loadedPlan().epic, steps, { handIn: r.otherQuest }, 0) : null;
  const why = k >= 0 && plan ? stepWhy(other, plan.states[k], plan.live, plan)?.text : undefined;
  return DirectorRules.say(r.key, { won: stepQuest(s), wonNpc: s?.npc, lost: stepQuest(other), lostNpc: other?.npc, n: r.n,
                                    thing: s?.target, things: s?.things, place: placeName(s), nearer: placeName(other), why })
    || "";
}
function placeName(x) {
  const names = loadedPlan()?.epic?.places;
  return x?.pl && Array.isArray(names) ? names[x.pl - 1] : undefined;
}
function gameStep(t, data) {
  const w = writtenPlan(t);
  if (w) {
    const k = pickedStep(t, w), ps = w.epic.steps[k];
    return planPlace(pageStep(data, ps) || w.epic.pages?.[k] || null, ps, [], null, w.epic.steps);
  }
  const g = gameGuide(), steps = planSteps();
  const mine = steps && loadedPlan().epic.key === t.key;
  const x = mine ? handInStep(loadedPlan().epic, steps, g, g?.cur) : null;
  if (x) return { kind: "turnin", quest: x.ids[0], questName: x.name, text: x.text, inst: x.inst, at: x.at };
  const ps = g?.cur && mine ? steps[g.cur - 1] : null;
  if (!ps) return null;
  return planPlace(pageStep(data, ps) || loadedPlan().epic.pages?.[g.cur - 1] || null, ps, stopsOut(g.cur), g.cur);
}
function stopsOut(p) {
  const d = app.loopStops;
  return d && d.version === loadedVersion() ? d.steps?.[String(p)] || [] : [];
}
function loopLeft(loop, out) {
  const gone = new Set(out || []);
  if (!loop?.length || !gone.size) return loop;
  const left = loop.filter((_, k) => !gone.has(k + 1));
  return left.length ? left : loop.slice(0, 1);
}
function planPlace(step, ps, out, p, steps = planSteps()) {
  if (!ps?.at || !planHasWays(steps)) return step;
  const flat = (pts) => JSON.stringify((pts || []).map((q) => [q[0], q[1]]));
  const loop = ps.loop?.length ? loopLeft(flat(ps.loop) === flat(step.loop) ? step.loop : ps.loop, out) : null;
  return { ...step, inst: ps.inst, at: ps.at, loop, ways: entryWays(ps), reds: entryReds(ps), marks: entryMarks(ps),
    falls: entryFalls(ps), planStep: p, ground: ps.ground || null };
}
const entryFalls = (x) => ({ way: x.jf || null, alt: x.ajf || null, dw: x.djf || null });
const entryWays = (x) => ({ way: x.way || null, alt: x.alt || null, ez: x.ez || null,
  hw: x.hearth?.w?.length ? [x.hearth.at, ...x.hearth.w] : null, dw: x.dw || null });
const entryReds = (x) => ({ way: x.way ? x.red?.lg?.[0] || null : null, alt: x.red?.alt || null, ez: x.red?.ez || null,
  hw: x.red?.hw || null, dw: x.red?.dw || null });
const entryMarks = (x) => ({ way: { cov: x.cov || null, sd: x.sd || null }, alt: { cov: x.acov || null, sd: x.asd || null } });
function gameWayName(ways, p) {
  if (!ways) return null;
  const n = app.status?.nums || {}, said = p != null && n.epicStep === p ? DirectorRules.table.guide.ways[n.epicWay - 1] : null;
  return [said, "way", "alt"].find((name) => name && ways[name]) || null;
}
const gameWay = (ways, p) => ways?.[gameWayName(ways, p)] || null;
const planHasWays = (steps = planSteps()) => (steps || []).some((s) => s.way || s.loop || s.walk);
function pageStep(data, ps) {
  const code = sharedCode(ps), mine = (data?.steps || []).filter((s) => epicCode(s) === code);
  return mine.find((s) => s.text === ps.text) || (ps.target && mine.find((s) => s.target === ps.target)) || mine[0] || null;
}
function partyLine() {
  const grp = app.group, members = grp?.members || [];
  if (grp?.of == null || !members.length) return "";
  const chips = members.map((m) => `<b style="color:${CLASS_COLORS[m.className] || tint("class-other")}">${esc(m.name)}</b> ${m.on ?? 0}/${grp.of}`);
  const away = members.filter((m) => m.away).map((m) => m.name);
  return `<div class="guide-line">${word("page.epic.party", { chips: chips.join(" | ") })}</div>${
    away.length ? `<div class="guide-line plan-door">${word("page.epic.door", { names: esc(away.join(", ")) })}</div>` : ""}`;
}

const levelHeld = (s) => (s?.k === "P" || s?.k === "S" ? s.min || 0 : 0);
function grindPoint(steps, states = [], cur = 0, level = app.state?.level || 0, live = null) {
  let at = -1, before = 0;
  for (let k = 0; k < steps.length && at < 0; k++) {
    const st = states[k] || "todo";
    if (st !== "done" && st !== "skipped" && steps[k].grind > level) at = k;
    else if (st === "todo" || st === "wait") before++;
  }
  const plan = { steps, states, live };
  const wall = cur || !states.length ? -1 : states.findIndex((st, k) => st === "wait" && steps[k]?.k !== "S"
    && !(steps[k]?.k === "P" && waitsOn(steps[k], plan)) && (levelHeld(steps[k]) > level || skillShort(steps[k])));
  const w = steps[wall], first = !(at >= 0 && at <= wall);
  if (levelHeld(w) > level && first) return { level: w.min, before: 0, at: wall };
  const skill = w && first ? skillShort(w) : null;
  if (skill) return { skill, before: 0, at: wall };
  return at >= 0 && DirectorRules.said("reckoned", before, live?.play) ? { level: steps[at].grind, before, at } : null;
}
const WALL = wordsOf("both.wall");
function grindWords(steps, states, cur, live = null) {
  const w = live?.instead ? (steps || [])[live.instead - 1] : null;
  const short = w && ((w.min || 0) > (app.state?.level || 0) ? { level: w.min } : skillShort(w));
  if (short) return fillWords(short.level ? WALL.questing : WALL["questing.skill"], short) || "";
  const g = grindPoint(steps || [], states, cur, undefined, live);
  if (!g) return "";
  const step = steps[g.at], then = step.text ? ` ${word("page.epic.then", { step: step.text })}` : "";
  if (g.skill) return `${fillWords(WALL.skill, g.skill) || ""}${then}`;
  const when = g.before === 0 ? word("page.epic.grind.now") : wordCount("page.epic.grind.after", g.before);
  const camp = step.gc?.name && step.gc.zone ? step.gc : null;
  return `${camp ? word("page.epic.grind.at", { level: g.level, when, name: camp.name, place: camp.zone })
    : word("page.epic.grind", { level: g.level, when })}${then}`;
}
const grindLine = (words) => (words ? `<div class="guide-line plan-grind">${esc(words)}</div>` : "");

window.HOVERS = window.HOVERS || {};
let missingNow = [];
const errandNotesLine = (notes, hidden) => ((notes?.length || hidden?.length) ? foldHtml("epic:notes", word("page.epic.notes"), [
  ...(notes || []).map((n) => `<div class="guide-line muted">${word("page.epic.notes.not", { note: esc(n) })}</div>`),
  ...(hidden || []).map((n) => `<div class="guide-line plan-hidden">${word("page.epic.notes.hidden", { note: esc(n) })}</div>`)]) : "");
const LATER_OFFERS = {
  level: [["grind", word("page.layers.key.grind"), word("page.epic.later.grind.tip")],
          ["zones", word("page.epic.later.zones"), word("page.epic.later.zones.tip")]],
  ...Object.fromEntries(["mining", "herbalism", "fishing", "skinning"].map((l) => [l, [[l, word("page.epic.later.layer"),
    word("page.epic.later.layer.tip", { layer: l, key: l === "skinning" ? word("page.layers.key.skin") : word("page.layers.key.gather") })]]])),
};
const LATER_BACK = (e) => (e.back ? ` <button class="key small" data-later-back="${esc(e.back)}" title="${esc(word("page.epic.later.back.tip"))}">${
  esc(word("page.epic.later.back"))}</button>` : "");
const skippedTitle = (list) => word("page.epic.skipped", { count: list.length });
function laterHtml(list, speed = false) {
  if (!list?.length) return "";
  if (speed) return `<button class="key small" data-skipped>${esc(skippedTitle(list))}</button>`;
  const rows = list.map((e) => `<div class="guide-line">${esc(e.text)}${(LATER_OFFERS[e.offer] || []).map(([what, words, tip]) =>
    ` <button class="key small" data-epic-offer="${what}" title="${esc(tip)}">${words}</button>`).join("")}${LATER_BACK(e)}${
    emit("laterLine", e).join("")}</div>`);
  return foldHtml("epic:later", word("page.epic.later"), rows);
}
let skippedPlan = null;
function closeSkipped() {
  skippedPlan = null;
  $("skipped-quests").hidden = true;
  $("skipped-list").innerHTML = "";
}
function openSkipped() {
  const t = app.tracks.epic, p = t && shownPlan(t)?.p;
  if (!p?.speed || !p.later?.length) return;
  skippedPlan = { key: t.key, list: p.later };
  $("skipped-title").textContent = skippedTitle(p.later);
  const list = $("skipped-list");
  list.innerHTML = p.later.map((e) => `<div class="guide-line"><span>${esc(e.text)}</span>${LATER_BACK(e)}</div>`).join("");
  list.scrollTop = 0;
  $("skipped-quests").hidden = false;
  $("skipped-close").focus();
}
function checkSkipped() {
  if (!skippedPlan) return;
  const t = app.tracks.epic, list = t && shownPlan(t)?.p?.later;
  const old = skippedPlan.list;
  if (!list || t.key !== skippedPlan.key || list.length !== old.length ||
      (list !== old && list.some((e, i) => e.back !== old[i].back || e.text !== old[i].text))) closeSkipped();
  else skippedPlan.list = list;
}
on("start", () => {
  $("skipped-close").addEventListener("click", closeSkipped);
  $("skipped-list").addEventListener("click", (e) => {
    const back = e.target.closest("button[data-later-back]");
    if (!back) return;
    checkSkipped();
    if (!skippedPlan) return;
    closeSkipped();
    takeBack(back.dataset.laterBack);
  });
  closable(LAYER.journal, () => !!skippedPlan, closeSkipped);
});
function takeBack(key) {
  const t = app.tracks.epic;
  if (!t || !key) return;
  startEpic({ key, name: t.name, label: t.label, replan: true, keepParked: replanParked(t).map((q) => q.id) });
}
const speedUpTo = (p) => p.speed.upTo || p.speed.to;
function speedEtaHtml(p) {
  if (!p?.speed?.eta || (app.state?.level || 0) >= speedUpTo(p)) return "";
  return `<div class="guide-line">${esc(word("both.speed.eta", { time: roughSpan(p.speed.eta), to: speedUpTo(p) }))}</div>`;
}
function speedStartHtml(p) {
  const s = p?.speed?.start;
  if (!s || s.map == null) return "";
  return `<div class="guide-line">${esc(word("both.speed.start", { zone: mapName(s.map), time: roughSpan(s.sec || 0) }))}</div>`;
}
function speedWaysHtml(p, t) {
  const w = p?.speed?.ways;
  if (!w || !w.grind || !w.quests) return "";
  const [base, back = ""] = (t?.key || "").split("+");
  const ids = [...new Set([...back.split(".").filter(Boolean), ...(w.ids || []).map(String)])].join(".");
  const take = w.kept === "grind" && ids && base ? ` <button class="key small" data-later-back="${esc(`${base}+${ids}`)}" title="${
    esc(word("page.epic.speed.ways.take.tip"))}">${word("page.epic.speed.ways.take")}</button>` : "";
  const line = w.kept === "quests" && w.dull && w.grind < w.quests ? "page.epic.speed.ways.dull" : "page.epic.speed.ways";
  return `<div class="guide-line">${esc(word(line, { to: (app.state?.level || 0) + 1,
    quests: roughSpan(w.quests), grind: roughSpan(w.grind) }))}${take}</div>`;
}
function speedAreasHtml(p) {
  const rows = (p?.shares || []).flatMap((s) => s.areas || []).filter((a, k, all) => !k || a[0] !== all[k - 1][0])
    .map(([zone, level, low, high]) => `<div class="guide-line">${esc(low == null ? word("page.epic.speed.area.plain", {
      zone: mapName(zone), level }) : word("page.epic.speed.area", { zone: mapName(zone), level, low, high }))}</div>`);
  return p?.speed && rows.length ? foldHtml("epic:areas", word("page.epic.speed.areas"), rows) : "";
}
function speedGrindHtml(p) {
  const g = p?.speed?.grind;
  if (!g || (app.state?.level || 0) >= speedUpTo(p)) return "";
  const camp = g.name ? ` ${word("both.speed.grind.camp", { name: g.name, zone: g.zone || mapName(g.map), mobs: andList(g.mobs || []), rate: num(g.perHour) })}` : "";
  return `<div class="guide-line plan-grind">${esc(word("both.speed.grind", { xp: num(g.xp), to: speedUpTo(p) }) + camp)}${
    g.map != null ? ` <button class="key small" data-speed-grind="${g.map}" title="${esc(word("page.epic.speed.grind.tip", { place: g.zone || mapName(g.map) }))}">${
      word("page.layers.key.grind")}</button>` : ""}</div>`;
}
function speedNextHtml(p) {
  if (!p?.speed?.to || (app.state?.level || 0) < p.speed.to) return "";
  refreshSpeed();
  const o = questsUi.speed?.speed, names = (o?.gains || []).map((g) => g.name);
  const next = o ? (names.length ? word("page.epic.speed.next", { level: o.to, names: andList(names) }) : word("page.epic.speed.next.plain", { level: o.to })) : "";
  return `<div class="guide-line"><b>${esc(word("page.epic.speed.reached", { level: p.speed.to }))}</b>${next ? ` ${esc(next)}` : ""}</div>${
    o ? `<div class="guide-line">${speedKey()}</div>` : ""}`;
}
const foldsOpen = new Set(keptOr("cc.folds", []));
const LIST_TIP = word("page.epic.fold.list.tip");
const foldHtml = (key, label, rows) => plusFoldHtml(key, "guide-line plan-list", "", `${label}: ${rows.length}`, rows.join(""), LIST_TIP);
function toggleFold(key, box) {
  const open = !foldsOpen.has(key);
  if (open) foldsOpen.add(key); else foldsOpen.delete(key);
  keepIn("cc.folds", [...foldsOpen].filter((k) => !k.startsWith("row:")));
  const fold = box?.closest(".fold"), btn = fold?.querySelector("[data-fold-key]");
  if (!fold) return open;
  fold.classList.toggle("open", open);
  btn.setAttribute("aria-expanded", String(open));
  return open;
}
function laterOffer(what) {
  if (what === "grind") return startGrindLoop();
  if (what === "zones") {
    questsUi.view = "zones";
    keepQuestsView();
    return toggleQuestMenu(true);
  }
  showGatherLayer(what);
}
function plusFoldHtml(key, cls, restAttrs, label, rest, tip = word("page.epic.fold.note.tip")) {
  const open = foldsOpen.has(key);
  return `<div class="${[cls, "fold", "plus-fold", open && "open"].filter(Boolean).join(" ")}" data-fold="${esc(key)}"><button class="fold-plus" data-fold-key="${esc(key)}" aria-expanded="${
    open}" title="${tip}">${label}</button><div class="fold-more"${restAttrs}>${rest}</div></div>`;
}
function missingLine(list) {
  missingNow = list || [];
  const n = missingNow.length, way = missingNow.filter((x) => x.onWay).length;
  if (!n) return "";
  const names = missingNow.map((x) => `<li>${esc(x.name)}${x.onWay ? ` <span class="epic-missing-way">${word("page.epic.missing.way")}</span>` : ""}</li>`).join("");
  const leaves = way ? word("page.epic.missing.leaves.rest") : wordCount("page.epic.missing.leaves", n);
  return plusFoldHtml("epic:missing", "guide-line epic-missing", "",
    `<span class="data-missing">${word("page.epic.missing.tag")}</span> ${wordCount("page.epic.missing.count", n)}`,
    `${wordCount("page.epic.missing.what", n)} ${way ? `${wordCount("page.epic.missing.picks", way)} ` : ""}${leaves}<ul class="epic-missing-list">${names}</ul>`);
}

const parkedIds = (live) => new Set(live?.parked || []);
function needsFirst(ps, plan) {
  if (ps.k !== "P") return [];
  const parked = parkedIds(plan.live);
  const handedIn = (id) => {
    const k = plan.steps.findIndex((s) => s.k === "T" && s.ids?.[0] === id);
    return k < 0 ? null : !parked.has(id) && plan.states[k] === "done";
  };
  const open = (ps.any || []).some((p) => handedIn(p) === true);
  return [...(ps.pre || []), ...(open ? [] : ps.any || [])].filter((p) => handedIn(p) === false);
}
function waitsOn(ps, plan) {
  const needs = needsFirst(ps, plan), parked = parkedIds(plan.live);
  const id = needs.find((p) => parked.has(p)) ?? needs[0];
  if (id == null) return null;
  const t = plan.steps.find((s) => s.k === "T" && s.ids?.[0] === id);
  return { id, name: t.name || t.text || STEP_WHY["quest-before"], parked: parked.has(id) };
}
const STEP_WHY = wordsOf("both.step-why");
const whySaid = (key, fill) => ({ key, text: fillWords(STEP_WHY[key], fill) || "" });
const afterWords = (w) => whySaid(w.parked ? "after.parked" : "after", { quest: w.name });
const leadsLine = (x) => (x?.lt ? whySaid("leads-to", { quest: x.lt }).text : "");
const nestedLines = (x) => (x?.k === "D" && x.ns?.quest ? {
  short: whySaid("nested.short", { quest: x.ns.quest }).text,
  long: whySaid(x.ns.before ? "nested.long" : "nested.long.any",
                { quest: x.ns.quest, dungeon: x.name || "", opener: x.ns.opener || "", epic: x.ns.before || "" }).text } : null);
const NESTED_MARK = (cls, x) => `<img class="ui-icon ${cls}" src="/ui/warning.png" alt="" title="${
  esc(whySaid("nested.tip", { quest: x.ns.quest }).text)}">`;
function holdsBack(id, plan) {
  const held = new Set([id]);
  for (let more = true; more;) {
    more = false;
    plan.steps.forEach((s, k) => {
      if (s.k !== "P" || plan.states[k] === "done" || held.has(s.ids?.[0])) return;
      if (needsFirst(s, plan).some((p) => held.has(p))) { held.add(s.ids[0]); more = true; }
    });
  }
  return plan.steps.filter((s) => s.k === "P" && s.ids?.[0] !== id && held.has(s.ids?.[0])).map((s) => s.name || s.text);
}
function parkedQuests(plan) {
  const parked = parkedIds(plan.live), seen = new Set(), out = [];
  for (const s of plan.steps) {
    const id = s.ids?.[0];
    if (s.k === "D" || s.k === "S" || !parked.has(id) || seen.has(id)) continue;
    seen.add(id);
    out.push({ id, name: s.name || s.text, holds: holdsBack(id, plan) });
  }
  return out;
}
function parkedHtml(plan) {
  const parkedNow = parkedQuests(plan);
  if (!parkedNow.length) return "";
  const older = (app.status?.nums?.lineFormat || 0) < UNPARK_FORMAT;
  const title = older ? word("page.epic.older.unpark.tip") : word("page.epic.unpark.tip");
  const keys = parkedNow.map((q) => `<button class="key small" data-epic-unpark="${q.id}" data-name="${esc(q.name)}"${
    older ? " disabled" : ""} title="${title}">${word("page.epic.unpark", { name: esc(q.name) })}</button>`).join("");
  const held = parkedNow.filter((q) => q.holds.length)
    .map((q) => `<div class="guide-line plan-held-back">${word("page.epic.parked.held", { name: esc(q.name), list: esc(andList(q.holds)) })}</div>`).join("");
  return plusFoldHtml("epic:parked", "guide-line plan-list plan-parked", "", `${word("page.epic.parked")}: ${parkedNow.length}`,
    `${held}<div class="guide-cmd">${keys}</div>`, LIST_TIP);
}

const SKIP_FOR_GOOD = new Set(["train", "bind", "flightpath", "sell"]);
const skipsForGood = (x) => SKIP_FOR_GOOD.has(x.what) || (x.what === "supplies" && String(x.key || "").includes(":sell"));
const CHORE_CODES = { train: 1, sell: 4, repair: 5, restock: 6 };
const putBackLine = (line) => `/ioa guide putback ${line}`;
const putBackOf = (x, k, at) => (x.own ? (CHORE_CODES[x.what] ? `chore ${CHORE_CODES[x.what]} ${x.npcId || 0}` : "")
  : at[k] ? `step ${at[k]}` : "");
const bgSkill = (steps, id) => steps.find((t) => t.ids?.[0] === id && t.sk?.[2])?.sk[2] || word("page.epic.skill");
function putAwayRows(plan, at) {
  const { steps, states } = plan, out = [], gone = (k) => ["done", "skipped"].includes(states[k]);
  const head = (key, fill = {}) => out.push({ head: DirectorRules.line("heads", key, fill) });
  const byHead = new Map();
  steps.forEach((x, k) => {
    if (!plan.putOff.has(x) || gone(k)) return;
    const text = DirectorRules.back("heads", "drawer_later", putOffWhere(x));
    if (!byHead.has(text)) byHead.set(text, []);
    byHead.get(text).push({ text: x.text, back: { kind: "later", steps: [x], spot: x, thing: x.text, line: putBackOf(x, k, at) } });
  });
  for (const [text, rows] of byHead) out.push({ head: text }, ...rows);
  const bg = app.director?.background || [], bgIds = new Set(bg.map((b) => b.quest));
  const questSteps = (id) => steps.filter((t, j) => t.k !== "D" && t.k !== "S" && t.ids?.[0] === id && states[j] === "parked");
  const parked = parkedQuests(plan).filter((q) => !bgIds.has(q.id));
  if (parked.length) head("drawer_parked");
  for (const q of parked) out.push({ text: q.name, back: { kind: "parked", steps: questSteps(q.id), thing: q.name, line: `quest ${q.id}` } });
  if (bg.length) head("drawer_background");
  for (const b of bg) {
    const name = steps.find((t) => t.ids?.[0] === b.quest && t.k !== "S")?.name || word("page.epic.quest.id", { id: b.quest });
    out.push({ text: DirectorRules.line("heads", "drawer_row_background", { quest: name, skill: bgSkill(steps, b.quest), have: b.have, need: b.need }),
               back: { kind: "background", steps: questSteps(b.quest), thing: name, line: `quest ${b.quest}` } });
  }
  const inLog = (id) => (app.quests?.log || []).some((q) => q.id === id);
  const short = (plan.skillShort || []).map((q) => ({ ...q, have: yourSkills().find((s) => s.name === q.skill)?.rank || 0 }))
    .filter((q) => !bgIds.has(q.id) && inLog(q.id) && q.have < (q.need || 1));
  if (short.length) head("drawer_short");
  for (const q of short) {
    out.push({ text: DirectorRules.line("heads", "drawer_row_background", { quest: q.name, skill: q.skill || word("page.epic.skill"), have: q.have, need: q.need }) });
  }
  const skipped = (good) => steps.map((x, k) => [x, k]).filter(([x, k]) => x.k === "S" && states[k] === "skipped" && skipsForGood(x) === good)
    .map(([x, k]) => ({ text: x.text, back: { kind: "skipped", steps: [x], thing: x.text, line: putBackOf(x, k, at) } }));
  for (const [good, key] of [[true, "drawer_skipped"], [false, "drawer_skipped_level"]]) {
    const rows = skipped(good);
    if (rows.length) { head(key); out.push(...rows); }
  }
  return out;
}
function putOffWhere(x, spot = x) {
  const at = spot?.at ? spot : x;
  return { town: DirectorRules.town(app.shared?.towns, at?.inst, at?.at?.[0], at?.at?.[1]), npc: at?.npc || x?.npc || null,
           place: placeName(x) || placeName(at) || null };
}
function putBackHow(b, plan, me = playerWorld()) {
  const { steps, states } = plan, moving = new Set(b.steps), run = stretchRun(steps, states);
  const spot = b.spot || b.steps.find((x) => x.at);
  const yards = (x) => (x?.at && spot?.at && x.inst === spot.inst ? Math.hypot(x.at[0] - spot.at[0], x.at[1] - spot.at[1]) : Infinity);
  const npc = spot?.npc || null;
  if (me && spot?.at && spot.inst === me.inst && Math.hypot(spot.at[0] - me.n, spot.at[1] - me.w) <= DirectorRules.reach("back", run)) {
    return { how: "here", npc };
  }
  const leads = (x) => x.k !== "S" || (x.trip != null && !plan.putOff.has(x));
  const n = steps.findIndex((x, k) => states[k] === "todo" && !moving.has(x) && leads(x));
  const move = n >= 0 && b.steps.some((x) => steps.indexOf(x) < n);
  const visit = move ? steps.find((t, k) => k > n && !moving.has(t) && t.k !== "S" && ["todo", "wait"].includes(states[k])
    && yards(t) <= DirectorRules.reach("walked_away", run)) : null;
  return { how: b.kind === "later" || move ? "visit" : "place",
           where: { ...putOffWhere(b.steps[0] || spot, spot), npc: npc || visit?.npc || null } };
}
const PUTBACK_ARROW = `<svg class="putback-arrow" viewBox="0 0 10 10" aria-hidden="true"><path d="M5 1 9.5 6H6.5v3h-3V6H.5z"/></svg>`;
function putAwayHtml(plan, at) {
  const rows = putAwayRows(plan, at);
  if (!rows.length) return "";
  const older = (app.status?.nums?.lineFormat || 0) < PUTBACK_FORMAT, me = playerWorld();
  const html = rows.map((r) => {
    if (r.head) return `<div class="guide-line putaway-head">${esc(r.head)}</div>`;
    if (!r.back) return `<div class="guide-line putaway-row"><span>${esc(r.text)}</span></div>`;
    const w = putBackHow(r.back, plan, me), off = older || !r.back.line;
    const tip = older ? word("page.epic.older.key.tip")
      : DirectorRules.back("buttons", `putback_${w.how}_tip`, w.where, { thing: r.back.thing });
    return `<div class="guide-line putaway-row"><button class="key small putback" data-epic-putback="${esc(r.back.line)}" data-name="${
      esc(r.back.thing)}" data-how="${w.how}"${off ? " disabled" : ""} title="${esc(tip)}">${PUTBACK_ARROW}</button><span>${esc(r.text)}</span></div>`;
  }).join("");
  return plusFoldHtml("epic:putaway", "guide-line plan-list", "", `${word("page.epic.putaway")}: ${rows.filter((r) => !r.head).length}`,
    `<div class="plan-putaway">${html}</div>`, LIST_TIP);
}

const timerFull = {};
function timersHtml(steps) {
  const limits = {}, mine = new Set();
  for (const s of steps || []) for (const id of s.ids || []) { mine.add(id); if (s.limit) limits[id] = s.limit; }
  const now = Date.now() / 1000;
  return (app.questlog?.entries || []).filter((e) => e.ends && !e.failed)
    .map((e) => ({ e, left: Math.max(0, e.ends - now) }))
    .sort((a, b) => (mine.has(b.e.id) - mine.has(a.e.id)) || a.left - b.left)
    .map(({ e, left }) => {
      const full = timerFull[e.id] = Math.max(timerFull[e.id] || 0, left, limits[e.id] || 0);
      return `<div class="guide-line plan-timer${left < full / 5 ? " late" : ""}" style="--p:${full ? Math.round(left / full * 100) : 0}%">${
        esc(e.title)}: ${questClock(left)}</div>`;
    }).join("");
}

function levelInText(steps, cur, states, pace, play) {
  const s = app.state;
  if (!s?.xpMax || !cur || s.xpMax <= s.xp || (app.maxLevel != null && s.level >= app.maxLevel)) return "";
  let xp = 0, sec = 0, before = 0;
  for (let k = cur - 1; k < steps.length; k++) {
    if (!["todo", "wait"].includes(states[k] || "todo")) continue;
    xp += steps[k].xp || 0; sec += steps[k].sec || 0;
    if (steps[k].xp && xp >= s.xpMax - s.xp) {
      if (!DirectorRules.said("reckoned", before, play)) return "";
      const m = Math.round(sec * (pace || 1) / 60);
      const level = s.level + 1;
      return m < 1 ? word("page.epic.level.under", { level }) : m < 60 ? word("page.epic.level.min", { level, m })
        : word("page.epic.level.hours", { level, h: Math.floor(m / 60), m: m % 60 });
    }
    before++;
  }
  return "";
}

const planNext = (steps, states) => steps.findIndex((x, k) => x.k !== "S" && states[k] === "todo") + 1;
function stretchRun(steps, states) {
  const lengths = [], from = Math.max(1, planNext(steps, states)), most = DirectorRules.table.run.steps + 1;
  let prev = null, n = 0;
  for (let k = from - 1; k < steps.length && n < most; k++) {
    const x = steps[k];
    if (x.own) continue;
    n++;
    if (!x.at) continue;
    if (prev && prev.inst === x.inst) lengths.push(Math.hypot(x.at[0] - prev.at[0], x.at[1] - prev.at[1]));
    prev = x;
  }
  return DirectorRules.run(lengths);
}
function alongYards(x, me) {
  if (!me || !x.at || x.inst !== me.inst) return Infinity;
  const p = [me.n, me.w], ring = x.loop || x.walk;
  let d = Math.hypot(x.at[0] - p[0], x.at[1] - p[1]);
  if (ring?.length > 1) [...ring, ring[0]].forEach((b, k, r) => { if (k) d = Math.min(d, segDist(p, r[k - 1], b)); });
  return d;
}
function alongSteps(steps, from, states, me = playerWorld(), at = steps.map((_, k) => k + 1)) {
  const key = (x) => `${x.ids?.[0] ?? ""}\n${x.target || x.text}`, shown = steps[from - 1], out = [];
  if (!shown?.at || !me || shown.inst !== me.inst) return out;
  const seen = new Set(), leg = new Set(shown.al || []);
  const giver = DirectorRules.reach("giver", stretchRun(steps, states));
  steps.forEach((x, k) => {
    if (k === from - 1 || states[k] !== "todo" || seen.has(key(x)) || !x.at || x.inst !== me.inst) return;
    if (x.k === "P" && !(shown.k === "P" && x.npc && x.npc === shown.npc)
        && (leg.has(at[k]) || alongYards(x,me) <= giver)
        && !x.maybe && !x.group && !x.ac) {
      seen.add(key(x));
      out.push({ x, d:alongYards(x,me), k });
    }
    if (x.k !== "O") return;
    if (DirectorRules.onCard(shown.k, shown.ids, x.k, x.ids?.[0])) return;
    if (leg.has(at[k]) || DirectorRules.spawnedNear(x.sp, me.n, me.w)) {
      seen.add(key(x));
      out.push({ x, d: alongYards(x, me), k });
    }
  });
  for (const row of shown.passing || []) {
    const x = { k:"O", ids:[row.q], target:row.target, text:row.target, sp:row.sp, inst:shown.inst,
      mobs:[row.target], at:row.sp[0], passingKill:true };
    const objectives=logObjectives(row.q), index=stepObjective(x,objectives);
    if (index < 0 || objectives[index].finished || seen.has(key(x)) || !x.at) continue;
    seen.add(key(x));
    out.push({ x, d:Math.min(...row.sp.map(p=>Math.hypot(p[0]-me.n,p[1]-me.w))), k:steps.length });
  }
  return out.sort((a, b) => a.d - b.d || a.k - b.k).map((c) => c.x);
}
function alongHtml(steps, from, states, at) {
  const all = alongSteps(steps, from, states, playerWorld(), at);
  const previews = all.filter(x=>x.k==="P" || x.passingKill).map(x=>{
    const label = x.passingKill ? alongObjective(x)?.o?.text : x.text;
    return `<div class="guide-line plan-along">${stepIcon(x)} ${esc(word("page.epic.along.label",{text:label || x.text}))}</div>`;
  }).join("");
  const rows = all.filter(x=>x.k!=="P" && !x.passingKill).map((x) => {
      const left = alongObjective(x)?.o;
      return `<div class="guide-line plan-along">${stepIcon(x)} ${
        left ? itemNamed(left.text, left.item, left.itemName) : esc(x.text)}</div>`;
    });
  return previews + (rows.length ? plusFoldHtml("epic:along", "guide-line plan-list plan-along", "", `${word("page.epic.along")}: ${rows.length}`,
    `<div class="plan-along-list">${rows.join("")}</div>`, LIST_TIP) : "");
}

function failedInLog(ps) {
  const id = ps.ids?.[0];
  return ["P", "O", "T"].includes(ps.k) && (app.questlog?.entries || []).some((e) => e.id === id && e.failed);
}
function failedState(ps, plan) {
  if (ps.k === "P") return "todo";
  return (plan?.steps || []).some((t) => t.k === "P" && t.ids?.[0] === ps.ids?.[0]) ? "wait" : "blocked";
}
function parkedWait(ps, live, plan = null) {
  const id = ps.ids?.[0];
  if (failedInLog(ps)) return failedState(ps, plan) === "wait" ? whySaid("failed") : null;
  if (ps.k === "P") {
    if (live?.notOffered?.includes(id)) return null;
    const w = plan && waitsOn(ps, plan);
    return w ? afterWords(w) : (ps.min || 0) > (app.state?.level || 0) ? whySaid("level", { level: ps.min }) : null;
  }
  const held = (app.quests?.log || []).find((q) => q.id === id);
  if (!held) return whySaid("pickup");
  const skill = skillShort(ps);
  if (skill) return whySaid("skill", skill);
  return ps.k === "T" && !held.complete ? whySaid("objectives") : null;
}
function skillShort(ps) {
  const id = ps.ids?.[0];
  if (!(ps.k === "T" || (ps.k === "O" && !ps.get)) || !(app.quests?.log || []).some((q) => q.id === id)) return null;
  const objs = logObjectives(id), own = ps.k === "O" ? stepObjective(ps, objs) : -1;
  for (const o of own >= 0 ? [objs[own]] : objs) {
    const text = (o.text || "").toLowerCase();
    const sk = !o.finished && yourSkills().find((s) => s.name && text.includes(`${s.name.toLowerCase()} skill`));
    const need = sk && rankAsked(text, sk.name);
    if (need && sk.rank < need) return { skill: sk.name, rank: need };
  }
  return null;
}
const yourSkills = () => [...(app.professions || []), ...(app.state?.skills || [])];
function rankAsked(text, name) {
  const lower = (text || "").toLowerCase(), at = name ? lower.indexOf(`${name.toLowerCase()} skill`) : -1;
  const m = at >= 0 && /^\D*(\d+)/.exec(lower.slice(at + name.length + 6));
  return m ? +m[1] : null;
}
function canBackground(ps, plan) {
  const id = ps.ids?.[0], [, rank, name] = ps.sk || [];
  if (!id || !name || ps.k === "D" || ps.k === "S") return false;
  if ((app.director?.background || []).some((b) => b.quest === id) || parkedIds(plan?.live).has(id)) return false;
  if ((app.quests?.log || []).some((q) => q.id === id && q.complete)) return false;
  const asked = logObjectives(id).map((o) => rankAsked(o.text, name)).find(Boolean);
  return (yourSkills().find((s) => s.name === name)?.rank || 0) < (asked || rank || 1);
}
const backgroundLine = (id) => `/ioa guide background ${id}`;
function backgroundKey(x, st, plan) {
  if ((st !== "todo" && st !== "wait") || !canBackground(x, plan)) return "";
  const older = (app.status?.nums?.lineFormat || 0) < BACKGROUND_FORMAT;
  const tip = older ? word("page.epic.older.key.tip") : DirectorRules.line("buttons", "background_copy_tip");
  return `<div class="guide-cmd"><button class="key small" data-epic-background="${x.ids[0]}" data-name="${esc(x.name || x.text)}"${
    older ? " disabled" : ""} title="${esc(tip)}">${esc(DirectorRules.line("buttons", "background"))}</button></div>`;
}
const GROUP_TAG = ` <span class="plan-group">${word("page.epic.group.tag")}</span>`;
const parkLine = (id) => `/ioa guide park ${id}`;
function groupHtml(s, state) {
  if (app.group?.members?.length || state === "parked") return `<div class="guide-line plan-group">${word("page.epic.group")}</div>`;
  if ((app.status?.nums?.lineFormat || 0) < PARK_FORMAT) {
    return `<div class="guide-line plan-group">${word("page.epic.group.solo.card")}</div>`;
  }
  return `<div class="guide-line plan-group">${word("page.epic.group.solo")}</div>
    <button class="key small" data-epic-park="${s.ids[0]}" data-name="${esc(s.name || s.text)}"
      title="${word("page.epic.group.park.tip")}">${word("page.epic.group.park")}</button>`;
}
function takesFrom(s, t) {
  if (s.k !== "S" || t.k !== "S" || !s.takes || typeof s.takes !== "object" || !t.need || typeof t.need !== "object") return false;
  const got = { items: new Set((t.need.items || []).filter((row) => row?.length).map((row) => String(row[0]))),
                recipes: new Set((t.need.recipes || []).map(String)),
                skills: new Set((t.need.skills || []).filter((row) => row?.[1] === 1).map((row) => String(row[0]))) };
  return Object.entries(got).some(([kind, have]) => (s.takes[kind] || []).some((v) => have.has(String(v))));
}
function stepWhy(ps, state, live, plan = null) {
  if (state === "parked") {
    const wait = parkedWait(ps, live, plan);
    return wait?.text ? whySaid("parked.waiting", { why: wait.text }) : whySaid("parked");
  }
  if (state === "skipped") return whySaid("skipped");
  if (state === "blocked") {
    if (ps.k === "S") return whySaid("sold");
    return ps.k !== "P" ? whySaid("failed") : ps.npc ? whySaid("not-offered", { npc: ps.npc }) : whySaid("not-offered.giver");
  }
  if (plan?.putOff?.has(ps)) return { key: null, text: DirectorRules.back("words", "put_off", putOffWhere(ps)) || "" };
  if ((state === "todo" || state === "wait") && failedInLog(ps)) return whySaid("failed");
  if (state !== "wait") return null;
  if (ps.k === "P") {
    const w = plan && waitsOn(ps, plan);
    return w ? afterWords(w) : ps.min ? whySaid("level", { level: ps.min }) : null;
  }
  if (ps.k === "D") return whySaid("run");
  if (ps.k === "S") {
    const from = plan?.steps?.find((t, k) => t !== ps && ["todo", "wait"].includes(plan.states[k]) && takesFrom(ps, t));
    if (from) return whySaid("takes", { step: from.text });
    const tied = ps.by ? (plan?.steps || []).findIndex((t, k) => t !== ps && t.k === ps.by[0] && t.ids?.[0] === ps.by[1]
      && plan.states[k] === "wait") : -1;
    if (tied >= 0) {
      const t = plan.steps[tied];
      return tied < plan.steps.indexOf(ps) ? whySaid("takes", { step: t.text }) : stepWhy(t, "wait", live, plan);
    }
    const pay = ps.need?.pay;
    if (ps.min && !(pay && (app.state?.level || 0) >= ps.min)) return whySaid("level", { level: ps.min });
    const [skill, rank] = ps.need?.taught || [];
    if (skill && (yourSkills().find((s) => s.name === skill)?.rank || 0) < rank) return whySaid("skill", { skill, rank });
    return pay ? whySaid("money", { money: moneyText(pay) }) : null;
  }
  const held = (app.quests?.log || []).some((q) => q.id === ps.ids[0]);
  const skill = skillShort(ps);
  if (skill) return whySaid("skill", skill);
  return ps.k === "T" && held ? whySaid("objectives") : whySaid("pickup");
}
function whyLine(s, state, cur, live, plan = null) {
  const why = cur && state === "parked" ? DirectorRules.line("words", "back") : stepWhy(s, state, live, plan)?.text;
  if (!why) return "";
  const line = state === "wait" ? whySaid("waiting", { why }).text
    : state === "blocked" ? whySaid("blocked", { why }).text : why[0].toUpperCase() + why.slice(1);
  return `<div class="guide-line plan-why ${state}">${esc(line)}</div>`;
}
const onHold = (x, st) => st === "blocked" || st === "parked" || (st === "wait" && levelHeld(x) > (app.state?.level || 0));
function stepTag(x, st) {
  if (st === "blocked") return word("page.epic.tag.blocked");
  if (st === "parked") return word("page.epic.tag.parked");
  if (st === "skipped") return word("page.epic.tag.skipped");
  return onHold(x, st) ? word("page.epic.tag.level", { level: x.min }) : "";
}
const ORDER_WAITS = new Set(["pickup", "objectives", "run"]);
function stepDetail(x, st, why, plan = null) {
  const said = why?.text && st !== "skipped" && !(st === "wait" && ORDER_WAITS.has(why.key)) ? why.text : "";
  return [said && `<span class="plan-step-why">${esc(said[0].toUpperCase() + said.slice(1))}</span>`,
    leadsLine(x) && `<span class="plan-step-why">${esc(leadsLine(x))}</span>`,
    reasonWords(x, null, st) && `<span class="plan-step-why plan-step-reason">${esc(reasonWords(x, null, st))}</span>`, x.mv &&`<span class="plan-step-why">${esc(x.mv)}</span>`, blurbUnder(x), plan?.live && !plan.inspect && backgroundKey(x, st, plan)]
    .filter(Boolean).join("");
}
const unparkLine = (id) => `/ioa guide unpark ${id}`;
const blurbUnder = (x) => (x.k === "P" && x.bl ? `<span class="plan-blurb">${esc(x.bl)}</span>` : "");
const STEP_TICK = `<span class="step-mark tick" aria-label="${word("page.epic.step.done")}">✓</span>`;
const STEP_ARROW = `<span class="step-mark here" aria-hidden="true">▶</span>`;
const UNPARK_TIP = word("page.epic.step.unpark.tip");
const PICK_TIP = word("page.epic.step.pick.tip");
function stepRow(x, state, live, lit, plan = null, k = 0) {
  const st = state || "todo", detail = stepDetail(x, st, stepWhy(x, state, live, plan), plan);
  const key = `row:${x.k}:${x.ids?.[0] ?? ""}:${x.text}`, open = !!detail && foldsOpen.has(key);
  const cls = `st-${st}${onHold(x, st) ? " hold" : ""}${lit ? " cur" : ""}${detail ? ` fold${open ? " open" : ""}` : ""}`;
  const mark = lit ? STEP_ARROW : st === "done" ? STEP_TICK : `<span class="step-mark"></span>`;
  const tag = lit && !plan?.inspect ? `<span class="step-tag here">${word("page.epic.tag.here")}</span>` : stepTag(x, st) ? `<span class="step-tag">${stepTag(x, st)}</span>` : "";
  const more = detail ? `<button class="fold-plus step-more" data-fold-key="${esc(key)}" aria-expanded="${open}" title="${word("page.epic.step.more.tip")}"></button>` : "";
  const text = `${esc(x.text)}${x.grp ? GROUP_TAG : ""}`, unpark = st === "parked" && (app.status?.nums?.lineFormat || 0) >= UNPARK_FORMAT;
  const words = plan?.inspect ? `<button class="step-words" data-epic-pick="${k - 1}" title="${PICK_TIP}">${text}</button>`
    : unpark ? `<button class="step-words" data-epic-unpark="${x.ids[0]}" data-name="${esc(x.name || x.text)}" title="${UNPARK_TIP}">${text}</button>`
    : `<span class="step-words">${text}</span>`;
  const hover = st === "parked" && !unpark ? word("page.epic.step.parked.tip") : reasonWords(x, null, st) ? esc(reasonWords(x, null, st)) : "";
  const tip = hover ? ` title="${hover}"` : "";
  const nested = nestedLines(x) ? NESTED_MARK("nested-row", x) : "";
  return `<li class="${cls}"${detail ? ` data-fold="${esc(key)}"` : ""}${tip}><div class="step-line">${mark}${stepIcon(x)}${nested}${words}${classQuestTag(x)}${tag}${more}</div>${
    detail ? `<div class="fold-more">${detail}</div>` : ""}</li>`;
}
const STEPS_WORDS = {
  all: word("page.epic.steps.all"),
  allTip: word("page.epic.steps.all.tip"),
  held: word("page.epic.steps.held"),
  heldTip: word("page.epic.steps.held.tip"),
  foldTip: word("page.epic.steps.fold.tip"),
  none: word("page.epic.steps.none"),
};
const STEPS_LISTS = ["", "all", "held"];
let stepsShown = STEPS_LISTS.includes(keptOr("cc.epicSteps", "")) ? keptOr("cc.epicSteps", "") : "";
function showSteps(which) {
  stepsShown = which === stepsShown || !STEPS_LISTS.includes(which) ? "" : which;
  keepIn("cc.epicSteps", stepsShown);
  renderTracks();
}
function stepsHtml(steps, states, cur, shown, live, plan = { steps, states, live }) {
  const rows = steps.map((x, k) => [x, states[k], k + 1]), held = rows.filter(([x, st]) => onHold(x, st));
  const now = stepsShown === "held" && !held.length ? "" : stepsShown;
  const listed = (now === "all" ? rows : now === "held" ? held : []).map(([x, st, k]) => stepRow(x, st, live, k === cur, plan, k)).join("");
  const key = (which, label, tip, off = false) => `<button class="key small plan-steps-key" data-epic-steps="${which}" aria-pressed="${
    now === which}"${off ? " disabled" : ""} title="${off ? STEPS_WORDS.none : now === which ? STEPS_WORDS.foldTip : tip}">${label}</button>`;
  return `<div class="guide-cmd plan-steps-cmd">${key("all", STEPS_WORDS.all, STEPS_WORDS.allTip)}${
    key("held", STEPS_WORDS.held, STEPS_WORDS.heldTip, !held.length)}</div>
    ${listed ? `<ol class="track-next ${now === "all" ? "plan-steps" : "plan-held"}">${listed}</ol>` : ""}`;
}
function setStepsHtml(body, html) {
  const was = body.querySelector(".plan-steps")?.scrollTop;
  if (!setHtml(body, html)) return;
  const list = body.querySelector(".plan-steps"), cur = list?.querySelector("li.cur");
  if (list && was != null) list.scrollTop = was;
  else if (cur) list.scrollTop = Math.max(0, cur.offsetTop - 2 * cur.offsetHeight);
}
function planProgress(steps, states, cur, live, g, before, staged) {
  const done = before + (live ? states.filter((x) => x === "done").length : (g?.done ?? 0));
  const all = before + steps.length - states.filter((x) => x === "skipped").length;
  const run = steps.findIndex((x) => x.k === "D") + 1;
  const d = staged && run && states[run - 1] !== "parked" ? run : 0;
  const stage = !cur ? null : !d || cur < d ? "prep" : cur > d ? "turnin" : app.state?.flags?.instance ? "inside" : "travel";
  const share = (from, to) => {
    const ks = states.map((x, i) => [x, i + 1]).filter(([x, i]) => i >= from && i <= to && x !== "skipped");
    return ks.length ? ks.filter(([x]) => x === "done").length / ks.length : 0;
  };
  const fills = { prep: d ? share(1, d - 1) : share(1, steps.length), travel: stage === "inside" || stage === "turnin" ? 1 : 0,
                  inside: d && states[d - 1] === "done" ? 1 : 0, turnin: d ? share(d + 1, steps.length) : 0 };
  return { done, all, d, stage, fills };
}
function runOrder(steps, states, cur, moves = [], chores = []) {
  states = states.map((s) => (s === "held" ? "done" : s));
  const placed = new Map(), front = new Map(), at = [];
  for (const m of moves || []) if (m.step > 0 && m.step <= steps.length) placed.set(m.step, m);
  if (!placed.size) return ownChores({ steps, states, cur, at: steps.map((_, k) => k + 1) }, chores);
  for (const m of placed.values()) {
    const key = m.before && m.before <= steps.length && !placed.has(m.before) ? m.before : 0;
    front.set(key, [...(front.get(key) || []), m.step]);
  }
  steps.forEach((_, k) => { if (!placed.has(k + 1)) at.push(...(front.get(k + 1) || []), k + 1); });
  at.push(...(front.get(0) || []));
  return ownChores({ steps: at.map((n) => steps[n - 1]), states: at.map((n) => placed.get(n)?.state ?? states[n - 1]),
                     cur: cur ? at.indexOf(cur) + 1 : 0, at }, chores);
}
function ownChores(run, chores) {
  if (!chores?.length) return run;
  const steps = [...run.steps], states = [...run.states], at = [...run.at];
  let lead = run.cur ? steps[run.cur - 1] : null;
  for (const c of chores) {
    if (!c.step) continue;
    const k = c.before ? at.indexOf(c.before) : -1;
    const i = k < 0 ? steps.length : k;
    const step = c.putOff || c.npc ? { ...c.step, ...(c.putOff ? { putOff: true } : {}), ...(c.npc ? { npcId: c.npc } : {}) } : c.step;
    steps.splice(i, 0, step);
    states.splice(i, 0, c.state || "todo");
    at.splice(i, 0, 0);
    if (c.lead) lead = step;
  }
  return { steps, states, at, cur: lead ? steps.indexOf(lead) + 1 : 0 };
}
const shownStep = (states, cur) => cur || states.findIndex((x) => x === "wait" || x === "blocked") + 1
  || states.findIndex((x) => x === "parked") + 1;
const USE_ARROWS = {
  1: { line: "M84 34Q45-6 6 30", head: "M13.7 28L6 30 8.5 22.4" },
  2: { line: "M6 30Q45-6 84 34", head: "M81.8 26.3L84 34 76.4 31.6" },
};
const HEARTH = { item: 6948, cast: 20, detour: 1.25, run: 7, far: 600 };
function hearthSaves(s, me) {
  const h = s.hearth, at = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]) * HEARTH.detour / HEARTH.run;
  const inn = h.i === s.inst ? at(h.at, s.at) : HEARTH.far;
  const you = me && me.inst === s.inst ? at([me.n, me.w], s.at) : HEARTH.far;
  return Math.min(you, HEARTH.far) - Math.min(inn, HEARTH.far) - HEARTH.cast;
}
function classIconHtml() {
  const cls = CLASS_ICONS[app.status?.classId];
  return cls ? `<img class="ui-icon class-icon" src="/icon/classicon_${cls}.jpg" alt="">` : "";
}
function classQuestTag(x) {
  if (!x?.cq) return "";
  const col = CLASS_COLORS[app.status?.className];
  return `<span class="step-tag class-quest"${col ? ` style="color:${esc(col)}"` : ""}>${classIconHtml()}${esc(DirectorRules.line("heads", "class_quest"))}</span>`;
}
function tripHtml(s) {
  return s?.cq ? `<div class="guide-line plan-trip plan-class">${classIconHtml()} ${esc(DirectorRules.line("heads", "class_quest"))}</div>` : "";
}
function tripWhys(s, leading, ride = null) {
  const out = [[leadsLine(s), false], [s?.why || "", false]];
  const hearth = leading && hearthNow(s, ride);
  if (hearth) out.push([reasonLine("hearth", hearth), true]);
  return out.filter(([line]) => line);
}
function routeHtml(args) {
  const stops = Array.isArray(args?.stops) ? args.stops.filter((x) => typeof x === "string" && x) : [];
  if (stops.length < 2) return "";
  return `<div class="plan-route">${stops.map((name, k) => `${k ? `<i class="route-rule"></i>` : ""}<span class="route-stop${
    k + 1 === args.at ? " here" : ""}"><i class="route-ring"></i><span class="route-name">${esc(name)}</span></span>`).join("")}</div>`;
}
function tunedHtml(s) {
  if (!["P", "O", "D"].includes(s?.k)) return "";
  const me = app.state?.level || 0;
  const held = (app.quests?.log || []).find((q) => q.id === s.ids?.[0]);
  let tuned = held?.level || s.tl || 0, byMobs = false;
  const mobs = Math.min(...(s.lv || []).map((l) => l?.[0]).filter((v) => v > 0));
  if (Number.isFinite(mobs) && mobs > tuned) [tuned, byMobs] = [mobs, true];
  if (!me || !tuned || !["red", "orange"].includes(questTier(tuned, me))) return "";
  const fill = { tuned, level: me };
  const line = byMobs ? word("both.tuned.mobs", fill) : word("both.tuned.quest", fill);
  return `<div class="guide-line plan-tuned" style="color:${questColor(tuned, me)}">${esc(line)}</div>`;
}
function deadHtml(s) {
  const npc = s?.dd && (s.npc || s.target);
  return npc ? `<div class="guide-line plan-dead">${esc(word("both.dead.npc", { npc }))}</div>` : "";
}
function whyHtml(s, state, cur, live, plan, said, ahead, leading, ride = null) {
  const line = (text, thread = "") => `${thread}<div class="guide-line plan-reason">${esc(text)}</div>`;
  const noRoute = noRouteWords(s, state);
  if (noRoute) return line(noRoute);
  if (said) return line(said);
  const own = ahead ? "" : whyLine(s, state, cur, live, plan);
  if (own) return own;
  const trips = tripWhys(s, leading, ride);
  const thread = s?.rn?.[0] === "hearth" ? routeHtml(hearthNow(s, ride)) : "";
  if (trips.length) return trips.map(([trip, hearth]) => line(trip, hearth ? thread : "")).join("");
  const now = travelNow(s, state, leading, ride);
  const reason = reasonWords(s, now, state);
  return reason ? line(reason, routeHtml(now)) : "";
}
function doorHtml(s, steps, states, live) {
  const given = new Set(s.wi || []), log = new Set((app.quests?.log || []).map((q) => q.id)), dungeon = s.name;
  const ids = (s.ids || []).filter((id) => !given.has(id) || log.has(id));
  const later = (s.ids || []).length - ids.length;
  const carry = doorCarry(s, log);
  const inside = (later ? " " + wordCount("page.epic.doorcheck.inside", later) : "") + (carry ? " " + carry.text : "");
  const short = carry?.short ? " short" : "";
  if (!ids.length) return inside ? `<div class="guide-line plan-door${short}">${esc(inside.trim())}</div>` : "";
  const missing = ids.filter((id) => !log.has(id));
  if (!missing.length) return `<div class="guide-line plan-door${short}">${esc((wordCount("page.epic.doorcheck.ready", ids.length, { dungeon }) || "") + inside)}</div>`;
  const named = (id) => steps.find((x) => x.ids?.[0] === id && x.name)?.name || questEntry(id)?.title || word("page.epic.doorcheck.unnamed");
  const parked = parkedIds(live);
  const why = missing.map((id) => {
    const k = steps.findIndex((x) => x.k === "P" && x.ids?.[0] === id), quest = named(id);
    return parked.has(id) ? word("page.epic.doorcheck.parked", { quest })
      : k >= 0 && states[k] === "blocked" && steps[k].npc ? word("page.epic.doorcheck.offered", { quest, npc: steps[k].npc })
      : word("page.epic.doorcheck.missing", { quest });
  });
  return `<div class="guide-line plan-door short">${esc([word("page.epic.doorcheck.short", { n: ids.length - missing.length, of: ids.length, dungeon }),
    ...why].filter(Boolean).join(" ") + inside)}</div>`;
}
function doorCarry(s, log) {
  const bags = alts.data?.chars?.[app.character]?.bags?.items;
  const have = [], gets = [];
  for (const c of s.cy || []) {
    if (!c.n || !log.has(c.q)) continue;
    const named = logObjectives(c.q).find((o) => (o.text || "").toLowerCase().includes(c.n.toLowerCase()));
    const held = named ? Boolean(named.finished) : c.i && bags ? (bags[c.i] || 0) > 0 : null;
    if (held === null) continue;
    if (held) have.push(c.n);
    else gets.push(c.w && c.b ? word("page.epic.doorcheck.getnpc", { item: c.n, npc: c.b, place: c.w })
      : c.w ? word("page.epic.doorcheck.get", { item: c.n, place: c.w }) : word("page.epic.doorcheck.lacking", { item: c.n }));
  }
  if (!have.length && !gets.length) return null;
  return { text: [...(have.length ? [word("page.epic.doorcheck.have", { items: andList(have) })] : []), ...gets].join(" "),
           short: gets.length > 0 };
}
function useItemHtml() {
  const n = app.status?.nums || {}, id = n.epicItem;
  if (!id) return "";
  wantItemInfo([id], () => renderTracks());
  const it = app.itemInfo?.[id], use = USE_ARROWS[n.epicUse] ? n.epicUse : 0;
  const a = USE_ARROWS[use];
  const arrow = a ? `<svg class="use-arrow seen-only" viewBox="0 0 90 40" aria-hidden="true"><path id="use-words" d="${USE_ARROWS[2].line}" fill="none"/>`
    + `<path class="use-line" pathLength="100" d="${a.line}"/><path class="use-head" d="${a.head}"/><text dy="-5">`
    + `<textPath href="#use-words" startOffset="50%" text-anchor="middle">${word("page.epic.use")}</textPath></text></svg>` : "";
  return `<span class="plan-useitem${use === 2 ? " lit" : ""}" data-tip="${esc(id)}">${arrow}<img src="/icon/${
    esc(it?.icon || "inv_misc_questionmark")}.jpg" alt="${esc(it?.n || "")}"></span>`;
}
const QT_ICON = "inv_misc_note_01";
const epicTexts = {}, epicTextsAsked = new Set();
let epicTextOpen = null;
const textQuest = (s) => (["P", "O", "T"].includes(s?.k) ? s.ids?.[0] ?? null : null);
function epicText(id) {
  if (id == null) return null;
  if (!(id in epicTexts) && !epicTextsAsked.has(id)) {
    const asked = getJson(`/api/questtext?ids=${id}`);
    if (asked) {
      epicTextsAsked.add(id);
      asked.then((d) => { epicTexts[id] = d?.[id] || null; renderTracks(); }, () => epicTextsAsked.delete(id));
    }
  }
  return epicTexts[id];
}
function questTextIcon(s) {
  const id = textQuest(s), t = epicText(id);
  if (!t || !(t.todo || t.text)) return "";
  const open = epicTextOpen?.id === id;
  return `<button class="plan-qt" data-epic-text="${id}" data-name="${esc(s.name || s.text)}" aria-expanded="${open}" title="${
    open ? word("page.epic.qt.tip.open") : word("page.epic.qt.tip")}"><img src="/icon/${QT_ICON}.jpg" alt="${word("page.epic.qt")}"></button>`;
}
function toggleEpicText(id, name) {
  epicTextOpen = epicTextOpen?.id === id || id == null ? null : { id, name };
  renderTracks();
}
function drawQuestText() {
  const panel = $("track-epic"), o = epicTextOpen, t = o && epicTexts[o.id];
  let box = $("epic-qt");
  if (!o || !t || !panel || panel.hidden) {
    if (box) box.hidden = true;
    return;
  }
  if (!box) {
    box = document.createElement("div");
    box.id = "epic-qt";
    box.className = "epic-qt";
    box.addEventListener("pointerdown", (e) => { if (e.button === 0 && e.target.closest("[data-epic-text-close]")) toggleEpicText(null); });
    document.body.appendChild(box);
  }
  const rows = t.game ? (questEntry(o.id)?.objectives || []).map((x) => x.text).filter(Boolean) : [];
  const html = `<div class="epic-qt-head"><span class="epic-qt-title">${esc(o.name)}${t.game ? "" : ` <span class="epic-qt-not">${word("page.epic.qt.not")}</span>`}</span>
    <button class="epic-qt-x" data-epic-text-close title="${word("page.epic.qt.close")}">x</button></div>
    <div class="epic-qt-body${t.game ? "" : " dimmed"}">${t.todo ? `<div class="epic-qt-label">${word("page.epic.qt.objectives")}</div><p>${esc(t.todo)}</p>` : ""}${
      rows.length ? `<p>${rows.map(esc).join("<br>")}</p>` : ""}${t.text ? `<div class="epic-qt-label">${word("page.epic.qt.description")}</div><p>${esc(t.text)}</p>` : ""}
    <p class="epic-qt-src">${t.game ? word("page.epic.qt.game") : word("page.epic.qt.ours")}</p></div>`;
  if (box.dataset.html !== html) { box.innerHTML = html; box.dataset.html = html; }
  box.hidden = false;
  const at = slidePlace(panel.getBoundingClientRect(), box.offsetWidth, box.offsetHeight);
  box.style.top = `${Math.round(at.y)}px`;
  box.style.left = `${Math.round(at.x)}px`;
}
document.addEventListener?.("keydown", (e) => { if (e.key === "Escape" && epicTextOpen) toggleEpicText(null); });
const NOW_FRAME_MS = 3000;
const nowFrame = { key: null, at: 0 };
function frameNow(now = Date.now()) {
  const block = $("track-epic")?.querySelector?.(".plan-now");
  if (!block) return;
  const key = block.dataset.now;
  if (key !== nowFrame.key) Object.assign(nowFrame, { at: nowFrame.key === null ? 0 : now, key });
  const gone = now - nowFrame.at;
  if (!nowFrame.at || gone >= NOW_FRAME_MS || block.classList.contains("changed")) return;
  block.style.animationDelay = `${-gone}ms`;
  block.classList.add("changed");
}
function stepMoreHtml(s) {
  return s.bl ? plusFoldHtml("epic:step-more", "guide-line plan-step-more", "", word("page.epic.details"),
    `<div class="guide-line plan-blurb">${esc(s.bl)}</div>`) : "";
}
function stepShownTag(s, state, lit) {
  if (lit && state !== "parked" && state !== "blocked") return "";
  const tag = stepTag(s, state) || (state === "wait" ? word("page.epic.tag.waiting") : "");
  return tag ? ` <span class="step-tag ${state}${onHold(s, state) ? " hold" : ""}">${tag}</span>` : "";
}
const coinsHtml = (copper) => `<span class="plan-coins">${money(copper)}</span>`;
const wordCoins = (key, copper) => esc(word(key, { coins: "\u0001" }) || "").replace("\u0001", coinsHtml(copper));
function choreMoneyHtml(cost, have) {
  const costLine = wordCoins("both.chore.cost", cost);
  if (have == null) return costLine;
  const haveLine = `<span class="${have < cost ? "have-short" : "have-enough"}">${wordCoins("both.chore.have", have)}</span>`;
  return esc(word("both.chore.money", { cost: "\u0001", have: "\u0002" }) || "").replace("\u0001", costLine).replace("\u0002", haveLine);
}
function carefulLines(s) {
  const lines = (s?.careful || "").split("; ").filter(Boolean);
  if (s?.cl) lines.push(word("both.careful.close"));
  return lines;
}
function epicPlanHtml(t, head, where, way = "", src = shownPlan(t), legRow = "") {
  const { p, g, inspect } = src, live = g?.states ? g : null;
  const { steps, states, cur, at } = runOrder(p.steps, live?.states || [], g?.cur || 0, live?.moves, live?.chores);
  const plan = { steps, states, live, inspect, skillShort: p.skillShort,
                 putOff: new Set(steps.filter((x, k) => x.k === "S" && (x.putOff || (live?.putOff || []).includes(at[k])))) };
  const newer = newerPlan(t);
  const { done, all, d, stage, fills } = planProgress(steps, states, cur, live, g, inspect ? 0 : app.status?.nums?.epicBefore || 0, !!dungeon.byKey[p.key]);
  const order = [["prep", word("page.epic.stage.prep")], ["travel", word("page.epic.stage.travel")], ["inside", word("page.epic.stage.inside")],
    ["turnin", word("page.epic.stage.turnin")]], on = order.findIndex(([k]) => k === stage);
  const stages = order.map(([k, name], n) => `${n ? `<i class="stage-rule"></i>` : ""}<span class="${k === stage ? "on" : on > n ? "past" : ""}" style="--p:${
    Math.round((fills[k] || 0) * 100)}%">${on > n ? `<b class="stage-tick">✓</b>` : ""}${name}</span>`).join("");
  const i = inspect ? pickedStep(t) + 1 : shownStep(states, cur);
  const extra = handInStep(p, steps, g, cur);
  const handing = g?.handIn && (extra || steps[cur - 1]?.ids?.[0] === g.handIn);
  const back = handing && !extra ? states.findIndex((x) => x === "todo") : -1;
  const s = extra || (i ? steps[i - 1] : null), state = extra ? "todo" : s ? states[i - 1] : null;
  const said = s && (extra || (cur && i === cur)) ? leadLine(g, steps, at, s, plan) : "";
  if (epicTextOpen && textQuest(s) !== epicTextOpen.id) epicTextOpen = null;
  let who = !s ? "" : s.k === "P" || s.k === "T" ? esc(s.npc || "") : s.k === "D" ? wordCount("page.epic.inside.quests", s.ids.length)
    : (s.mobs || []).map((n, k) => esc(n) + (s.lv ? ` ${mobLevelHtml(stepMobLevels(s, k))}` : "")).join(", ") || esc(s.target || "");
  const along = s ? alongSteps(steps, i, states, playerWorld(), at) : [], colours = rowColours(s, steps, along);
  let objs = objectivesHtml(s, colours);
  const named = s?.k === "O" && (s.mobs?.length ? s.mobs : [s.target]).filter(Boolean);
  if (named?.length && objs && named.every((n) => objs.includes(esc(n)))) [who, objs] = ["", objectivesHtml(s, colours, true)];
  const have = app.status?.nums?.money;
  const cost = s?.k === "S" && s.cost ? choreMoneyHtml(s.cost, have) : "";
  const run = app.run, same = run?.inside && (run.key === p.key
    || (dungeon.byKey[p.key]?.instance != null && dungeon.byKey[p.key].instance === dungeon.byKey[run.key]?.instance));
  const det = same ? dungeonDetail(p.key) : null;
  let bosses = "", bossWhere = "", nextBoss = "";
  if (s?.k === "D" && s.bosses && det) {
    const index = Object.fromEntries(det.bosses.map((b, n) => [b.name, n + 1])), kills = runKills(p.key);
    let found = false, down = 0;
    bosses = s.bosses.map((b) => {
      const isDown = kills.includes(index[b.n]), now = !isDown && !found;
      if (now) nextBoss = b.n;
      found ||= !isDown; down += isDown ? 1 : 0;
      const lv = index[b.n] ? ` <small>${mobLevelHtml(det.bosses[index[b.n] - 1].levels)}</small>` : "";
      return `<li class="${isDown ? "down" : now ? "now" : ""}">${esc(b.n)}${lv}${b.q ? `<span>${esc(b.q.join(", "))}</span>` : ""}</li>`;
    }).join("");
    bossWhere = word("page.epic.inside.bosses", { n: down, of: s.bosses.length });
  }
  const next = [], nextLine = (st) => `<div class="guide-line plan-then"><span class="then-words">${stepIcon(st)} ${esc(nextWords(st))}${
    st.grp ? GROUP_TAG : ""}</span><span class="then-place">${esc(placeName(st) || st.zone || "")}</span></div>`;
  const alongNow = new Set(along);
  const onCard = (st) => alongNow.has(st) || Boolean(s && DirectorRules.onCard(s.k, s.ids, st.k, st.ids?.[0]));
  const thenAt = g?.then && (extra || (cur && i === cur)) ? at.indexOf(g.then) : -1;
  if (thenAt >= 0 && (extra || thenAt !== i - 1) && !onCard(steps[thenAt])) next.push(nextLine(steps[thenAt]));
  for (let k = extra ? Math.max(0, i - 1) : back >= 0 && back < i - 1 ? back : i; k < steps.length && next.length < 2; k++) {
    if (k === thenAt || (!extra && k === i - 1) || (states.length && !["todo", "wait"].includes(states[k])) || onCard(steps[k])) continue;
    next.push(nextLine(steps[k]));
  }
  const level = levelInText(steps, cur, states, live?.pace, live?.play);
  const over = !s && done >= all && !(p?.speed?.grind && (app.state?.level || 0) < speedUpTo(p));
  const leading = !!cur && i === cur;
  const tag = s && !extra ? stepShownTag(s, state, leading) : "";
  const before = stage === "prep" && d ? states.slice(0, d - 1).filter((x) => x !== "done" && x !== "skipped").length : 0;
  const sentence = !s ? "" : s.k === "D" && same && nextBoss ? word("page.epic.now.boss", { boss: nextBoss }) : nextWords(s);
  const under = !s ? "" : s.k === "D" ? who : s.fq ? esc(word("page.epic.for", { quest: s.fq }) || "") : "";
  const whoWhere = !s ? "" : [s.k === "D" ? "" : who, esc([bossWhere || (cur && s.at ? where : ""), bossWhere ? "" : s.zone].filter(Boolean)
    .join(" | "))].filter(Boolean).join(" | ");
  return `${head}<div class="guide-name plan-caption"><span class="plan-caption-name">${esc(p.name || t.name)}</span><span class="plan-count">${
    word("page.epic.count", { n: done, of: all })}</span>${before ? `<span>${esc(wordCount("page.epic.before", before))}</span>` : ""}${
    level ? `<span>${level}</span>` : ""}${tag}</div>${reachesLine(p)}${walksLine(p)}${epicWorking(t)}
    ${live?.cardHidden ? `<div class="guide-line muted">${word("page.epic.card.hidden")}</div>` : ""}
    ${newer ? newerPlanHtml(newer, !inspect) : ""}
    ${inspect ? "" : directorLeftHtml()}
    ${waysLine(t)}${unbuiltLine(t)}
    ${d ? `<div class="plan-stages">${stages}</div>` : ""}
    ${legRow}
    ${s ? `<div class="plan-now" data-now="${esc(`${i}:${s.k}:${s.ids?.join(".") ?? ""}:${sentence}`)}">
      <div class="plan-sentence">${leading ? useItemHtml() : ""}${stepIcon(s)}${questTextIcon(s)}<b>${esc(sentence)}</b>${
        nestedLines(s) ? NESTED_MARK("nested-mark", s) : ""}</div>
      ${nestedLines(s) ? `<div class="guide-line plan-nested"><b>${esc(nestedLines(s).short)}</b></div>
      <div class="guide-line plan-nested-long">${esc(nestedLines(s).long)}</div>` : ""}
      ${under ? `<div class="guide-line plan-for">${under}</div>` : ""}
      ${s.grp ? groupHtml(s, states[i - 1]) : ""}
      ${whoWhere ? `<div class="guide-line">${whoWhere}</div>` : ""}</div>
      ${s.k === "D" && !same ? doorHtml(s, steps, states, live) : whyHtml(s, state, cur, live, plan, said, Boolean(handing), leading, leading ? rideShown(t) : null)}
      ${tunedHtml(s)}
      ${deadHtml(s)}
      ${cost ? `<div class="guide-line plan-money">${cost}</div>` : ""}
      ${cur && s.at && !bossWhere ? way : ""}
      ${s.mv ? `<div class="guide-line plan-moves">${esc(s.mv)}</div>` : ""}
      ${carefulLines(s).map((m) => `<div class="guide-line plan-careful">${
        planIcon("warning", word("page.epic.careful"))} ${esc(m)}</div>`).join("")}
      ${bosses ? `<ol class="plan-bosses">${bosses}</ol>` : ""}
      ${tripHtml(s)}
      ${objs}
      ${stepMoreHtml(s)}`
      : over ? `<div class="guide-line"><b>${word("page.epic.all-done.line")}</b></div>${nextChainsHtml(p)}`
      : p?.speed?.grind ? ""
      : `<div class="guide-line muted">${word("page.epic.nothing")}</div>`}
    ${timersHtml(steps)}
    ${s ? alongHtml(steps, i, states, at) : ""}
    ${inspect ? "" : partyLine()}
    ${next.length ? `<div class="plan-next"><span class="plan-next-label">${word("page.epic.next")}</span><div>${next.join("")}</div></div>` : ""}
    ${over ? "" : `${grindLine(grindWords(steps, states, cur, live))}
    ${missingLine(p.missing)}
    ${errandNotesLine(p.notes, p.hidden)}`}
    ${speedEtaHtml(p)}${speedStartHtml(p)}${speedWaysHtml(p, t)}${speedAreasHtml(p)}${speedGrindHtml(p)}${speedNextHtml(p)}
    ${laterHtml(p.later, p.speed)}
    ${materialsHtml(t)}
    ${live ? parkedHtml(plan) : ""}
    ${live ? putAwayHtml(plan, at) : ""}
    ${live || inspect ? stepsHtml(steps, states, inspect ? i : cur, i, live, plan) : ""}`;
}
const tableMark = (t) => t ? [t.version || "", ...(t.profs || []).map((s) => `${s.key}:${s.written || ""}:${s.closed ? 1 : 0}`)].join("|") : "";
function refreshShared() {
  const asked = getJson("/api/shared");
  if (!asked) {
    if (!askWait("/api/shared")) setTimeout(refreshShared, 500);
    return;
  }
  asked.then((sh) => {
    const was = app.shared?.version;
    app.shared = sh;
    if (app.tracks?.epic?.data) askShared(app.tracks.epic);
    if (sh.working) return setTimeout(refreshShared, 2000);
    if (sh.version && was !== sh.version && sharedToast && sh.epic) {
      sharedToast = false;
      showToast(word("page.epic.ready", { name: sh.epic.name || word("page.epic.the-quest-epic") }));
    }
  }, () => setTimeout(refreshShared, askWait("/api/shared")));
}
function askShared(t) {
  const steps = (t.data?.steps || []).filter((s) => s.at && epicCode(s)), sh = app.shared;
  if (!t.startedAt || t.planAsked || planWritten(t) || !sh || !steps.length) return;
  const sig = `${t.key}|${t.startedAt || ""}|${steps.map((s) => epicCode(s)).join(";")}`;
  if (sharedAsked === sig) return;
  const mode = trackMode(t);
  const asked = postJson("/api/shared/epic", { key: t.key, anchor: t.anchor, indoors: t.anchor ? t.anchorIndoors ?? null : null,
    mode, questLevels: t.questLevels || [], questColours: t.questColours || [], dungeonsOut: t.dungeonsOut || [],
    parked: t.keepParked || [], built: t.data?.built ?? null,
    character: app.character, wait: !!t.waiting, click: t.startedAt, again: !!t.startSent }, { key: "shared-epic" });
  if (!asked) return;
  t.startSent = true;
  sharedAsked = sig;
  asked.then((r) => {
    if (app.tracks.epic !== t || r?.changed) return;
    if (!r?.started) {
      if (r?.waiting) t.waiting = r.waiting;
      if (sharedAsked === sig) sharedAsked = "";
      setTimeout(() => { if (app.tracks.epic === t) askShared(t); }, SHARED_AGAIN_MS);
      return;
    }
    t.waiting = null;
    t.planAsked = true; sharedToast = true; setTimeout(refreshShared, 1500);
    if (trackMode(t) !== mode) askEpicMode(t, true);
  }, () => {
    if (sharedAsked === sig) sharedAsked = "";
    renderTracks();
  });
}
const planAsks = () => (app.shared ? ["shared-epic"] : ["shared-epic", "/api/shared"]);
const planAskFailed = () => planAsks().some((k) => askState(k)?.error);
function planNote(t) {
  const broke = planBroke(t);
  if (!t.startedAt || planWritten(t) || !(broke || planAskFailed())) return "";
  return `<div class="guide-line">${askNote(planAsks(), { what: word("page.epic.plan.what"),
    why: broke ? word("page.epic.plan.broke") : null,
    again: () => {
      if (broke) { t.brokeBefore = app.plan.broke.at; t.planAsked = false; sharedAsked = ""; }
      refreshShared(); askShared(t); renderTracks();
    } })}</div>`;
}

const WAY_WORDS = wordsOf("page.epic.way");
function askEpicMode(t, quiet = false) {
  const mode = trackMode(t), way = { way: WAY_WORDS[mode] }, say = (words) => quiet || showToast(words);
  const none = word("page.epic.mode.none", way);
  if (t.startedAt && !t.planAsked) return say(word("page.epic.mode.writing", way));
  if (!t.planAsked && !(app.plan?.key === t.key && planIsMine(app.plan))) return say(none);
  postJson("/api/shared/mode", { key: t.key, mode }).then(({ asked }) => {
    const lp = loadedPlan()?.epic;
    say(!asked ? none : lp?.key === t.key && (lp.mode || "any") === mode ? word("page.epic.mode.same", way) : word("page.epic.mode.reload", way));
  }, (e) => quiet || askFailed(word("page.epic.mode.failed"), e));
}
function makingLine(t) {
  const p = app.plan, g = p?.progress;
  if (!g || g.key !== t.key || !g.of) return "";
  const none = g.unbuilt ? `. ${wordCount("page.epic.making.unbuilt", g.unbuilt, { n: num(g.unbuilt) })}` : "";
  const at = Math.min(g.done + 1, g.of);
  return `<div class="guide-line muted plan-making">${word("page.epic.making", { n: num(at), of: num(g.of) })}${none}</div>${planBarHtml(g.key, at, g.done, g.of)}`;
}

const PLAN_BAR = { digit: 7, pad: 5, gap: 4, room: 6, width: 330, ease: 600 };
const planBar = { key: null, from: 0, to: 0, w: PLAN_BAR.width, timer: 0 };
function planBarPlaces(at, done, of, w = planBar.w) {
  const fill = Math.min(1, Math.max(0, done / of)), edge = fill * w;
  const atW = num(at).length * PLAN_BAR.digit, ofW = num(of).length * PLAN_BAR.digit;
  if (done >= of) return { fill: 1, place: "behind", total: false };
  const behind = edge - PLAN_BAR.gap - atW >= PLAN_BAR.pad;
  const right = behind ? edge - PLAN_BAR.gap : edge + PLAN_BAR.gap + atW;
  return { fill, place: behind ? "behind" : "ahead", total: right <= w - PLAN_BAR.pad - ofW - PLAN_BAR.room };
}
function planBarHtml(key, at, done, of) {
  const p = planBarPlaces(at, done, of), pct = (f) => `${(f * 100).toFixed(2)}%`;
  if (planBar.key !== key) Object.assign(planBar, { key, from: 0, to: 0 });
  if (p.fill !== planBar.to) {
    planBar.from = planBar.to;
    planBar.to = p.fill;
    clearTimeout(planBar.timer);
    planBar.timer = setTimeout(() => { planBar.from = planBar.to; }, PLAN_BAR.ease + 100);
  }
  return `<div class="plan-bar" role="progressbar" aria-label="${word("page.epic.making.bar")}" aria-valuemin="0" aria-valuemax="${of}" aria-valuenow="${Math.min(done, of)}" style="--fill: ${
    pct(planBar.from)}" data-fill="${pct(p.fill)}"><div class="plan-bar-fill"></div><span class="plan-bar-of${p.total ? "" : " gone"}">${num(of)}</span><span class="plan-bar-at ${
    p.place}">${num(at)}</span></div>`;
}
function growPlanBar(box) {
  const bar = box.querySelector(".plan-bar[data-fill]");
  if (!bar) return;
  if (bar.clientWidth) planBar.w = bar.clientWidth;
  const to = bar.dataset.fill;
  if (bar.style.getPropertyValue("--fill").trim() === to) return;
  void bar.offsetWidth;
  bar.style.setProperty("--fill", to);
}
const epicWorking = (t) => (producing(t) && makingLine(t)) || workingHtml("epic");
function unbuiltLine(t) {
  const p = app.plan, n = p?.unbuilt;
  if (!n || p.key !== t.key || !planIsMine(p) || app.navfill?.state === "done") return "";
  const pct = app.navfill?.pct;
  const fill = { n: num(n), pct: pct != null ? Math.min(99.9, Math.floor(pct * 10) / 10) : null };
  return `<div class="guide-line muted plan-unbuilt">${pct != null ? wordCount("page.epic.unbuilt.mapped", n, fill) : wordCount("page.epic.unbuilt", n, fill)}</div>`;
}
function reachesLine(p) {
  const r = p?.reaches, now = app.shared?.epic;
  if (!r || !(r.to < r.end) || now?.key !== p.key || !now.reaches) return "";
  return `<div class="guide-line plan-reaches">${esc(word("both.stretch.reaches", { to: r.to }))}</div>`;
}
function walksLine(p) {
  const where = p?.walks?.where;
  if (!where) return "";
  return `<div class="guide-line plan-walks">${esc(`${word("both.flights.walks", { where })} ${word("both.flights.how", { where })}`)}</div>`;
}
function restOfPlan() {
  const t = app.tracks?.epic, p = app.plan, st = p?.stretching;
  return t && st && st.key === t.key && p.key === t.key && planIsMine(p) && st.to < st.end ? st : null;
}
function renderPlanRest() {
  const box = $("plan-rest"), st = restOfPlan();
  if (!box) return;
  box.hidden = !st;
  if (!st) return setHtml(box, "");
  const at = st.at ?? st.to + 1, from = Math.min(app.state?.level || st.to, st.to), notches = [];
  for (let l = from + 1; l <= st.end; l++) notches.push(`<i class="${l <= st.to ? "on" : l === at ? "now" : ""}"></i>`);
  const line = word("both.stretch.rest", { at, end: st.end });
  setHtml(box, `<div class="plan-rest-line">${esc(line)}</div><div class="plan-rest-bar" role="progressbar" aria-label="${esc(line)}" aria-valuemin="${
    from}" aria-valuemax="${st.end}" aria-valuenow="${st.to}">${notches.join("")}</div>`);
}
function waysLine(t) {
  const p = app.plan;
  if (p?.key !== t.key || !planIsMine(p) || (p.mode || "any") === trackMode(t)) return "";
  return `<div class="guide-line muted">${p.working ? word("page.epic.ways.writing")
    : word("page.epic.ways.still", { way: WAY_WORDS[p.mode || "any"] })}</div>`;
}
function sharedStepIndex(t) {
  const sh = app.shared, loaded = app.status?.nums?.sharedVersion;
  if (t.kind !== "epic" || !t.step || !sh?.version || !loaded || loaded !== sh.version || sh.epic?.key !== t.key) return -1;
  return sh.epic.steps.findIndex((s) => sharedCode(s) === epicCode(t.step) && s.text === t.step.text);
}
on("start", refreshShared);

const EPIC_QUEUE_WAYS = 6;
const stepWayMode = (t, step) => withWant(trackMode(t), step?.mobs);
function stepWayPairs(t) {
  const steps = (t.data?.steps || []).slice(0, EPIC_QUEUE_WAYS + 1), out = [];
  for (let k = 1; k < steps.length; k++) {
    const a = steps[k - 1], b = steps[k];
    const apart = a.at && b.at ? Math.hypot(a.at[0] - b.at[0], a.at[1] - b.at[1]) : 0;
    if (!a.at || !b.at || a.inst !== b.inst || apart < 8 || apart >= ROUTE_NEAR) continue;
    out.push({ inst: b.inst, a: a.at, b: b.at, key: epicKey(b), mode: stepWayMode(t, b) });
  }
  return out;
}
function fetchStepWays(t) {
  for (const p of stepWayPairs(t)) askWay(p.inst, p.a, p.b, p.mode);
}

const EPIC_TARGET = { color: tint("objective-sky"), hot: tint("objective-sky-hot") };
function drawEpicTargets(t, s, size, scale) {
  const st = t.step;
  if (st?.walker && st.patrols?.length) return drawTalkWalk(st, s, size, scale);
  if (st?.kind !== "objective" || !st.spawns?.length) return;
  const screen = screenIn(st.inst, size, scale);
  if (!st.spawns.some((p) => screen(p))) return;
  const label = st.who?.length && !st.who.includes(st.target) ? `${st.target}: ${st.who.join(", ")}` : st.target;
  noteOverlay(label, EPIC_TARGET.color, EPIC_TARGET.hot);
  drawLit(label, EPIC_TARGET.color, () => {
    const pts = st.spawns.map(screen).filter(Boolean);
    renderHeat(pts.map(([x, y]) => [x, y, 1]), heatRadius(s.map, size, scale), heatRamp(EPIC_TARGET.color, EPIC_TARGET.hot));
    if (st.alone) for (const route of st.patrols || []) drawPatrol(route.map(screen).filter(Boolean), EPIC_TARGET.color);
    if (pts.length === 1) drawRingMarker(pts[0][0], pts[0][1], { r: 4, fill: EPIC_TARGET.color, ring: tint("black"), width: 1.5 });
  }, [st.quest]);
}

function drawTalkWalk(st, s, size, scale) {
  const screen = screenIn(st.inst, size, scale);
  const pts = st.patrols[0].map(screen).filter(Boolean);
  if (!pts.length) return;
  const label = word("page.epic.walks", { npc: st.npc || st.target || word("page.epic.walks.npc") });
  noteOverlay(label, EPIC_TARGET.color, EPIC_TARGET.hot);
  drawLit(label, EPIC_TARGET.color, () => {
    if (st.walker === "off") renderHeat(pts.map(([x, y]) => [x, y, 1]), heatRadius(s.map, size, scale), heatRamp(EPIC_TARGET.color, EPIC_TARGET.hot));
    drawPatrol(pts, EPIC_TARGET.color);
  }, [st.quest]);
}

const ALONG_TARGETS = [{ color: tint("objective-mint"), hot: tint("objective-mint-hot") },
  { color: tint("objective-lemon"), hot: tint("white") }];
function alongTargets(t) {
  const g = gameGuide();
  if (!g?.states || loadedPlan().epic.key !== t.key || !t.data?.steps) return [];
  const { steps, states, cur, at } = runOrder(planSteps(), g.states, g.cur || 0, g.moves, g.chores);
  const i = shownStep(states, cur);
  if (!i) return [];
  const out = [];
  for (const x of alongSteps(steps, i, states, playerWorld(), at)) {
    if (x.k === "P") continue;
    const step = x.passingKill ? {inst:x.inst,spawns:x.sp} : pageStep(t.data, x);
    const label = alongLabel(x);
    if (step?.spawns?.length && label) out.push({ step, label, quests: x.ids || [] });
  }
  return out;
}
function alongObjective(x) {
  if (x.get) return null;
  const id = x.ids?.[0], own = x.k === "O" ? stepObjective(x, logObjectives(id)) : -1;
  if (own >= 0) {
    const o = logObjectives(id)[own];
    return o.finished ? null : { o, id, k: own };
  }
  return shownObjectives(x).find((r) => !r.o.finished && typeof r.o.text === "string") || null;
}
function alongLabel(x) {
  const log = app.questlog?.entries || [];
  if (!(x.ids || []).some((id) => log.some((e) => e.id === id))) return word("page.epic.along.label", { text: x.text });
  const o = alongObjective(x)?.o;
  if (!o) {
    const left = stepObjective(x, logObjectives(x.ids[0])) < 0 && shownObjectives(x).some((r) => !r.o.finished);
    return left ? word("page.epic.along.label", { text: x.text }) : "";
  }
  const m = /^(.*?):\s*(\d+\s*\/\s*\d+)$/.exec(o.text || "");
  return word("page.epic.along.label", { text: m ? `${m[2].replace(/\s/g, "")} ${m[1]}` : o.text || x.text });
}
function drawAlongTargets(t, s, size, scale) {
  alongTargets(t).forEach(({ step, label, quests }, n) => {
    const screen = screenIn(step.inst, size, scale);
    if (!step.spawns.some((p) => screen(p))) return;
    const { color, hot } = ALONG_TARGETS[n % ALONG_TARGETS.length];
    noteOverlay(label, color, hot);
    drawLit(label, color, () => {
      const pts = step.spawns.map(screen).filter(Boolean);
      renderHeat(pts.map(([x, y]) => [x, y, 1]), heatRadius(s.map, size, scale), heatRamp(color, hot));
      if (step.alone) for (const route of step.patrols || []) drawPatrol(route.map(screen).filter(Boolean), color);
    }, quests);
  });
}

const replanFresh = (t) => ({ key: t.key, replan: true, fresh: true, questLevels: tickedLevels(t.key),
                              questColours: tickedColours(t.key) });
REPLANS.epic = {
  title: () => word("page.epic.replan.tip"),
  question() {
    const t = app.tracks.epic;
    if (!t) return null;
    const parked = replanParked(t), now = startSettings(replanFresh(t)), kept = startSettings({ key: t.key, replan: true });
    const levels = t.key.startsWith("zone:") && keptLevels(kept.questLevels) !== keptLevels(now.questLevels);
    if (!parked.length && !levels) return null;
    const epic = epicTitle(t), rec = app.plan?.key === t.key ? app.plan
      : { mode: t.way, questLevels: t.questLevels, questColours: t.questColours, dungeonsOut: t.dungeonsOut };
    const parts = [...(parked.length ? [wordCount("both.kept.parts.parked", parked.length, { names: andList(parked.map((q) => q.name)) })] : []),
      ...(levels ? [word("both.kept.parts.levels")] : [])];
    const carryTip = parked.length && levels ? word("both.kept.carry.replan", { epic })
      : parked.length ? word("both.kept.carry.replan.parked", { epic }) : word("both.kept.carry.replan.levels", { epic });
    return keptSkips(t.key).then((skips) => ({ title: word("both.kept.title.replan", { epic }), text: word("both.kept.parts", { epic }), list: parts,
      lines: [...keptSettings(t.key, rec, now), ...skips], yes: word("both.kept.carry"), yesTip: carryTip,
      no: word("both.kept.not-now"), also: { label: word("both.kept.fresh"), tip: word("both.kept.fresh.tip", { epic }) } }));
  },
  start(done, { answer } = {}) {
    const t = app.tracks.epic;
    if (t && answer !== false) {
      startEpic(answer === true ? { key: t.key, name: t.name, replan: true, keepParked: replanParked(t).map((q) => q.id) }
        : { ...replanFresh(t), name: t.name });
    }
    done();
  },
};
function replanParked(t) {
  const g = gameGuide(), lp = loadedPlan()?.epic;
  if (!t || !g?.parked?.length || lp?.key !== t.key) return [];
  const { steps, states } = g.states ? runOrder(planSteps(), g.states, g.cur || 0, g.moves, g.chores)
    : { steps: planSteps(), states: [] };
  const out = parkedQuests({ steps, states, live: g }), named = new Set(out.map((q) => q.id));
  const later = app.plan?.key === t.key ? app.plan.later || [] : [];
  for (const id of g.parked) {
    if (named.has(id)) continue;
    named.add(id);
    out.push({ id, name: later.find((e) => e.id === id)?.quest || `quest ${id}` });
  }
  return out;
}


function drawPlanWays(steps, size, scale, alpha = 1, upTo = steps.length, colour = "forever-blue") {
  const whole = Math.floor(upTo), shown = steps.slice(0, Math.ceil(upTo)), strength = (s) => alpha * (s.a ?? 1);
  let tip = null, tipAlpha = alpha;
  ctx.save();
  ctx.lineWidth = 2; ctx.setLineDash([7, 5]);
  shown.forEach((s, k) => {
    let pts = (s.way || []).map(([n, w]) => worldOnScreen(s.i, n, w, size, scale)).filter(Boolean);
    if (pts.length < 2) return;
    if (k === whole) {
      const cum = lengths(pts);
      pts = stretch(pts, cum, 0, (upTo - whole) * cum[cum.length - 1]);
      tip = pts[pts.length - 1];
      tipAlpha = strength(s);
    }
    ctx.strokeStyle = tint(colour, 0.75 * strength(s));
    ctx.beginPath();
    pts.forEach(([x, y], j) => (j ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
    ctx.stroke();
  });
  ctx.setLineDash([]);
  for (const s of steps.slice(0, whole)) {
    const p = worldOnScreen(s.i, s.at[0], s.at[1], size, scale);
    if (!p) continue;
    ctx.beginPath(); ctx.arc(p[0], p[1], 4, 0, Math.PI * 2);
    ctx.fillStyle = tint(colour, 0.9 * strength(s)); ctx.fill();
    ctx.lineWidth = 1; ctx.strokeStyle = tint("black", strength(s)); ctx.stroke();
  }
  if (tip) {
    ctx.beginPath(); ctx.arc(tip[0], tip[1], 5, 0, Math.PI * 2);
    ctx.fillStyle = tint(colour, tipAlpha); ctx.fill();
    ctx.beginPath(); ctx.arc(tip[0], tip[1], 2, 0, Math.PI * 2);
    ctx.fillStyle = tint("white", Math.min(1, 2 * tipAlpha)); ctx.fill();
  }
  ctx.restore();
}
