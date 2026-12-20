// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
"use strict";

const gear = { data: null, more: new Set(), why: new Set(), worn: {}, wornAsked: new Set(), ups: {} };
keptOr("cc.gearMore", []).forEach((key) => { if (typeof key === "string") gear.more.add(key); });
const MIN_GAIN = 0.5;
const SLIGHT = 0.05;
const CLEAR_MIN = 2;
const CLEAR_OF = 0.1;
const CHASE_SHARE = 0.5;
const CLEAR_LOSS = 0.5;
const CHASE_OF = 0.4;
const OURS_OF = 0.15;
const OTHERS_SHARE = 0.4;
const WEAPON_OWN = 1;
const EVERYONE = new Set(["sta", "armor", "hp5", "resist", "resfire", "resfrost", "resarcane", "resshadow", "resnature"]);
const PAIR = { hit: "spellhit", spellhit: "hit", crit: "spellcrit", spellcrit: "crit", haste: "spellhaste", spellhaste: "haste" };
const KIND_RANK = { clear: 0, weak: 1, debatable: 2 };
const RUNNERS_UP = 2;

const statWeights = { data: null, sig: null };
const youSig = (snap) => JSON.stringify([app.character, app.status?.classId || 0, setOf(app.state?.level),
  [1, 2, 3].map((t) => app.status?.nums?.[`tree${t}Points`] || 0), myRole(), snap.versions?.talents ?? 0]);
on("snapshot", (snap) => {
  const sig = youSig(snap), moved = statWeights.sig !== null && sig !== statWeights.sig;
  statWeights.sig = sig;
  if (moved && statWeights.data) loadStatWeights(true);
});
function loadStatWeights(again) {
  if (statWeights.data && !again) return;
  getJson(`/api/statweights${again ? `?v=${Date.now()}` : ""}`, { key: "statweights", force: !!again })?.then((j) => {
    statWeights.data = j;
    renderJournal();
    renderRolls(true);
    if (app.drawer === "alts") renderDrawer();
    if (market.view === "upgrades") renderMarketFound();
  }, () => renderJournal());
}
const LEVELING_TREE = { 1: 1, 2: 3, 3: 1, 4: 2, 5: 3, 7: 2, 8: 3, 9: 1, 11: 2 };
const CLASS_NAMES = { 1: "Warrior", 2: "Paladin", 3: "Hunter", 4: "Rogue", 5: "Priest", 7: "Shaman", 8: "Mage", 9: "Warlock", 11: "Druid" };
const STAT_WORDS = wordsOf("page.stats.short");
const PERCENT_STATS = new Set(["hit", "crit", "spellhit", "spellcrit", "haste", "spellhaste", "expertise", "dodge", "parry", "block"]);
const WEAPON_DAMAGE = new Set(["dps", "ohdps", "rdps", "wdps"]);
const weaponStat = (k) => WEAPON_DAMAGE.has(k) || WEAPON_TRAITS.test(k);
const traitHand = (k) => { const m = WEAPON_TRAITS.exec(k); return m ? (m[1] || "") + "dps" : null; };
const NO_PLUS = new Set([...WEAPON_DAMAGE, "armor"]);

function statWords(k, v, change, bare) {
  const n = +(+v).toFixed(2), sign = !bare && n > 0 && (change || !NO_PLUS.has(k) && !PERCENT_STATS.has(k)) ? "+" : "";
  return PERCENT_STATS.has(k) ? `${sign}${n}${STAT_WORDS[k]}` : `${sign}${n} ${STAT_WORDS[k] || k}`;
}
const GEAR_SLOTS = [[1, "Head"], [2, "Neck"], [3, "Shoulder"], [15, "Back"], [5, "Chest"], [9, "Wrist"], [10, "Hands"],
  [6, "Waist"], [7, "Legs"], [8, "Feet"], [11, "Finger"], [12, "Finger"], [13, "Trinket"], [14, "Trinket"],
  [16, "Main hand"], [17, "Off hand"], [18, "Ranged"]];
const PAIRED = new Set([12, 14]);

function loadGear() {
  loadStatWeights();
  if (!gear.data) getJson("/api/gear")?.then((j) => { gear.data = j; renderJournal(); }, () => renderJournal());
}
const upsSig = (kind) => JSON.stringify([kind, app.character, kind === "dungeon" ? [app.quests?.done, app.quests?.log?.map(q => [q.id, q.complete])] : null, app.state?.level || 0, app.status?.classId || 0,
  [1, 2, 3].map((t) => app.status?.nums?.[`tree${t}Points`] || 0), app.equipped || null,
  statWeights.data?.you?.name || "", statWeights.data?.you?.row || []]);
function loadUps() {
  const kind = jr.kind, sig = upsSig(kind);
  if (gear.ups[kind]?.sig === sig) return;
  getJson(`/api/nextupgrades?kind=${kind}`, { key: `nextupgrades:${kind}` })?.then((j) => {
    if (sig !== upsSig(kind)) return;
    gear.ups[kind] = { sig, data: j };
    renderJournal();
  }, () => renderJournal());
}
function gearAgain() {
  loadGear();
  loadUps();
  renderJournal();
}

const SPEC_AFTER = 5;
function spec() {
  const n = app.status?.nums || {}, trees = [n.tree1Points || 0, n.tree2Points || 0, n.tree3Points || 0];
  const most = Math.max(...trees);
  return most >= SPEC_AFTER ? trees.indexOf(most) + 1 : 0;
}
function specsFor(cls, tree, role) {
  const specs = statWeights.data?.classes?.[cls]?.specs || [];
  if (tree) {
    const inTree = specs.filter((s) => s.tree === tree);
    const asRole = inTree.filter((s) => s.role === (role === "tank" ? "tank" : "damage"));
    return (asRole.length ? asRole : inTree).slice(0, 1);
  }
  const asRole = role ? specs.filter((s) => s.role === role) : [];
  return asRole.length ? asRole : specs;
}
function myRole() {
  return (app.group?.members || []).find((m) => m.me)?.role || null;
}
function specInfo() {
  const cls = app.status?.classId, you = statWeights.data?.you;
  if (you?.picked && you.cls === cls) return { name: you.name, w: you.w, leveling: false, set: setOf(app.state?.level), picked: you.played };
  const s = specsFor(cls, spec() || LEVELING_TREE[cls], myRole())[0];
  const w = s && you && you.cls === cls && you.name === s.name ? you.w : specSet(s, app.state?.level).w;
  return { name: s?.name || "", w: w || {}, leveling: !spec(), set: setOf(app.state?.level) };
}
const SET_60 = 60;
const setOf = (level) => ((level || 0) >= SET_60 ? "60" : "leveling");
function specSet(s, level) {
  return setOf(level) === "60" ? s || {} : s?.leveling || s || {};
}
const weights = () => specInfo().w;
const specLabel = () => [specInfo().name, CLASS_NAMES[app.status?.classId]].filter(Boolean).join(" ") || word("page.gear.verdicts.you");
const PRIO_WORDS = wordsOf("page.stats.long");
const PER_BUDGET = { ap: 2, rap: 2.5, fap: 2.5, sp: 1.17, heal: 2.2, spfire: 1.4, spfrost: 1.4, sparcane: 1.4, spshadow: 1.4,
  spnature: 1.4, spholy: 1.4, hit: 0.1, spellhit: 0.1, crit: 0.071, spellcrit: 0.071, haste: 0.1, spellhaste: 0.1, expertise: 0.1, dodge: 0.083, parry: 0.05, block: 0.2,
  def: 0.83, blockvalue: 1.5, mp5: 0.4, hp5: 0.33, armor: 10, resist: 0.25, dps: 0.2, ohdps: 0.2, rdps: 0.2, wdps: 0.2 };
const statRow = (w) => Object.keys(w).filter((k) => !weaponStat(k))
  .sort((a, b) => perBudget(w, b) - perBudget(w, a) || (a < b ? -1 : a > b ? 1 : 0));
function prioLine() {
  const { name, w, leveling, picked } = specInfo(), you = statWeights.data?.you;
  if (!name) return "";
  const row = (you?.name === name && you.row) || statRow(w);
  const who = { who: specLabel(), order: row.slice(0, 6).map((k) => PRIO_WORDS[k] || k).join(" > "), after: SPEC_AFTER, played: picked };
  return picked ? word("page.gear.verdicts.prio.picked", who) : leveling ? word("page.gear.verdicts.prio.leveling", who) : word("page.gear.verdicts.prio", who);
}
function priorityText() {
  const { name, set } = specInfo(), line = prioLine(), you = statWeights.data?.you;
  if (!line) return "";
  const w = (you?.name === name && you.base) || specInfo().w;
  const cls = String(app.status?.classId), pawn = new Map();
  for (const f of statWeights.data.fixes || []) if (f.class === cls && f.spec === name && f.set === set && !pawn.has(f.stat)) pawn.set(f.stat, f.pawn);
  const fixed = [...pawn].filter(([k, was]) => (w[k] ?? 0) !== was)
    .map(([k, was]) => word("page.gear.verdicts.prio.fix", { stat: PRIO_WORDS[k] || k, ours: w[k] ?? 0, pawn: was }));
  const source = { source: statWeights.data.source || "Pawn", fixes: fixed.join(", ") };
  return [line, fixed.length ? word("page.gear.verdicts.prio.source.fixed", source) : word("page.gear.verdicts.prio.source", source)].join(" ");
}

function gearScore(it, w = weights()) {
  return Object.entries(it.st || {}).reduce((sum, [k, v]) => sum + (w[k] || 0) * (v || 0), 0);
}

const perBudget = (w, k) => (w[k] || 0) * (PER_BUDGET[k] ?? 1);
const bestPerBudget = (w) => Math.max(0, ...Object.keys(w).filter((k) => !weaponStat(k)).map((k) => perBudget(w, k)));
const foughtWith = (w) => Object.keys(w).filter((k) => weaponStat(k) && (w[k] || 0) > 0 && (w[traitHand(k) || k] || 0) >= WEAPON_OWN);
const chaseCache = new WeakMap();
function chaseStats(w) {
  if (chaseCache.has(w)) return chaseCache.get(w);
  const best = bestPerBudget(w);
  const chase = new Set([...Object.keys(w).filter((k) => !weaponStat(k) && perBudget(w, k) >= best * CHASE_OF), ...foughtWith(w)]);
  chaseCache.set(w, chase);
  return chase;
}
const KIN_OF = 0.075;
function kinOf(cls) {
  const all = statWeights.data?.classes || {};
  return [Object.values(all), cls ? all[cls] : undefined];
}
function othersStats(st, w, cls) {
  const [classes, kin] = kinOf(cls);
  const best = bestPerBudget(w), specs = classes.filter((c) => c !== kin).flatMap((c) => c.specs);
  const own = (k) => perBudget(w, k) >= best * OURS_OF || (PAIR[k] && st[PAIR[k]] === st[k] && perBudget(w, PAIR[k]) >= best * OURS_OF)
    || (perBudget(w, k) >= best * KIN_OF && (kin?.specs || []).some((s) => chaseStats(s.w).has(k)));
  return Object.keys(st).filter((k) => st[k] > 0 && !EVERYONE.has(k) && !weaponStat(k) && !own(k)
    && specs.some((s) => chaseStats(s.w).has(k)));
}
function classWeaponBudget(st, w, cls) {
  const [classes, kin] = kinOf(cls);
  const k = [...WEAPON_DAMAGE].find((d) => st[d] > 0 && chaseStats(w).has(d)
    && !classes.some((c) => c !== kin && c.specs.some((s) => chaseStats(s.w).has(d))));
  return k ? st[k] / PER_BUDGET[k] : 0;
}
function budgetOf(st, keys) {
  return keys.filter((k) => st[k] > 0 && k !== "armor" && !weaponStat(k) && !(k.startsWith("spell") && PAIR[k] && st[PAIR[k]] === st[k]))
    .reduce((sum, k) => sum + st[k] / (PER_BUDGET[k] ?? 1), 0);
}

const ownCache = new WeakMap();
function ownStats(w) {
  if (ownCache.has(w)) return ownCache.get(w);
  const best = bestPerBudget(w);
  const own = new Set([...Object.keys(w).filter((k) => !weaponStat(k) && perBudget(w, k) >= best * OURS_OF), ...foughtWith(w)]);
  ownCache.set(w, own);
  return own;
}

function compareGear(item, worn, w = weights(), who = specLabel(), cls = app.status?.classId) {
  if (!statWeights.data) return null;
  const a = item?.st || {}, b = worn?.st || {}, gains = [], losses = [];
  for (const k of new Set([...Object.keys(a), ...Object.keys(b)])) {
    const d = (a[k] || 0) - (b[k] || 0), v = (w[k] || 0) * d;
    if (v > 0.001) gains.push([k, d, v]); else if (v < -0.001) losses.push([k, d, -v]);
  }
  const gain = gains.reduce((s, g) => s + g[2], 0), loss = losses.reduce((s, l) => s + l[2], 0), net = gain - loss;
  const chase = chaseStats(w), chased = gains.filter((g) => chase.has(g[0])).reduce((s, g) => s + g[2], 0);
  const own = ownStats(w), owned = gains.filter((g) => own.has(g[0])).reduce((s, g) => s + g[2], 0)
    - losses.filter((l) => own.has(l[0])).reduce((s, l) => s + l[2], 0);
  const others = othersStats(a, w, cls), othersShare = budgetOf(a, others) / ((budgetOf(a, Object.keys(a)) + classWeaponBudget(a, w, cls)) || 1);
  const base = Math.max(0, gearScore(worn || {}, w)), real = Math.max(MIN_GAIN, base * SLIGHT);
  let kind = null, why = null;
  if (net >= real && owned >= 0) {
    const holder = gains.filter((g) => !own.has(g[0])).sort((x, y) => y[2] - x[2])[0]?.[0];
    if (othersShare >= OTHERS_SHARE) [kind, why] = ["debatable", "others"];
    else if (owned < real) [kind, why] = ["debatable", holder && weaponStat(holder) ? "holder" : "barely"];
    else if (owned >= Math.max(CLEAR_MIN, base * CLEAR_OF) && chased >= gain * CHASE_SHARE && loss <= gain * CLEAR_LOSS) kind = "clear";
    else [kind, why] = ["weak", chased < gain * CHASE_SHARE ? "offstats" : loss > gain * CLEAR_LOSS ? "trade" : "small"];
  }
  const byWorth = (l) => oneHit(l).sort((x, y) => y[2] - x[2]);
  return { kind, why, others, gain, loss, net, gains: byWorth(gains), losses: byWorth(losses), who };
}
function oneHit(list) {
  for (const [melee, spell] of Object.entries(PAIR).filter(([k]) => !k.startsWith("spell"))) {
    const a = list.find((e) => e[0] === melee), b = list.find((e) => e[0] === spell);
    if (a && b && Math.abs(a[1] - b[1]) < 0.01) { a[2] += b[2]; list.splice(list.indexOf(b), 1); }
  }
  for (const e of list.filter((x) => /^(oh|r)?dmg\d+$/.test(x[0]))) {
    const key = e[0].replace(/\d+$/, ""), a = list.find((x) => x[0] === key);
    if (a) a[2] += e[2]; else list.push([key, e[1], e[2]]);
    list.splice(list.indexOf(e), 1);
  }
  return list;
}
function weaponRules(name = specInfo().name, cls = app.status?.classId) {
  const s = (statWeights.data?.classes?.[cls]?.specs || []).find((x) => x.name === name || x.profiles?.some(p => p.name === name));
  return specSet(s, cls === app.status?.classId ? app.state?.level : 0).weapon || [];
}
const TRAIT_HAND = { "": "main", oh: "off", r: "ranged" };
function weaponWords(cmp, rules) {
  const moved = [...cmp.gains.map((g) => [g, "up"]), ...cmp.losses.map((l) => [l, "down"])]
    .filter(([[k]]) => WEAPON_TRAITS.test(k)).sort((x, y) => y[0][2] - x[0][2]);
  for (const [[k], way] of moved) {
    const [, hand, what] = WEAPON_TRAITS.exec(k), trait = what === "swing" ? "procs" : "hits";
    const rule = rules.find((r) => r.hand === TRAIT_HAND[hand || ""] && r.trait === trait);
    if (rule) return word(`page.gear.verdicts.weapon.${trait}.${way}`, { ability: rule.ability });
  }
  return "";
}
function compareWords(cmp) {
  return [statsWords(cmp), weaponWords(cmp, weaponRules()), cmp.hand].filter(Boolean).join(". ");
}
function statsWords(cmp) {
  const gains = cmp.gains.slice(0, 4).map(([k, d]) => statWords(k, d, true)).join(", ");
  const losses = cmp.losses.slice(0, 4).map(([k, d]) => statWords(k, -d, false, true)).join(", ");
  const verdict = { clear: word("both.upgrades.clear"), weak: word("both.upgrades.weak"), debatable: word("both.upgrades.debatable") };
  const fill = { verdict: verdict[cmp.kind] || verdict.weak, who: cmp.who, gains, losses };
  const also = losses ? [word("page.gear.verdicts.gives-up", fill)] : [];
  const said = (head, ...more) => [head, ...more].join(". ");
  if (cmp.kind === "clear") {
    return said(word("page.gear.verdicts.head", fill), ...(losses ? [word("page.gear.verdicts.gives-up-only", fill)] : []));
  }
  if (cmp.kind === "debatable" && cmp.why === "holder") {
    return said(word("page.gear.verdicts.head", fill), ...also, word("page.gear.verdicts.holder", fill));
  }
  if (cmp.kind === "debatable" && cmp.why === "barely") {
    return said(word("page.gear.verdicts.head", fill), ...also, word("page.gear.verdicts.barely", fill));
  }
  if (cmp.kind === "debatable") {
    const lines = cmp.others.filter((k) => !(k.startsWith("spell") && PAIR[k] && cmp.others.includes(PAIR[k])));
    const stats = lines.map((k) => PRIO_WORDS[k] || k).join(" and ");
    return said(word("page.gear.verdicts.head", fill), ...also, wordCount("page.gear.verdicts.others", lines.length, { stats }));
  }
  if (cmp.why === "trade") return word("page.gear.verdicts.weak.trade", fill);
  return said(cmp.why === "offstats" ? word("page.gear.verdicts.weak.offstats", fill) : word("page.gear.verdicts.weak.slight", fill), ...also);
}

function replaced(inv, st = null) {
  const off = wornIn(17), dual = inv === 13 && !!off?.st?.ohdps;
  const slots = inv === 13 && !dual ? [16] : SLOTS_FOR[inv] || [];
  const have = slots.map((s) => ({ slot: s, w: wornIn(s) }));
  if (!have.length || have.some((p) => p.w === undefined)) return { known: false, against: null };
  const main = dual ? have[0].w : null;
  if (main && main.inv === 13) have.splice(1, 0, { slot: 16, w: { ...main, st: handsGivenUp(main.st || {}, off.st || {}), moves: true } });
  const gain = (p) => (p.w ? gearScore({ st: inSlot(st, p.slot) }) - gearScore(p.w) : Infinity);
  const ways = have.map((p) => ({ ...p, gain: gain(p) })).sort((x, y) => (y.gain > x.gain) - (y.gain < x.gain)), best = ways[0];
  return { known: true, against: best.w, againstId: best.w ? app.equipped[best.slot - 1] : null, slot: best.slot, ways, inv };
}
function alsoIn(r, st) {
  if (r.inv !== 13 || !r.ways) return null;
  const other = r.ways.slice(1).find((p) => p.slot !== r.slot && compareGear({ st: inSlot(st, p.slot) }, p.w)?.kind);
  return other ? other.slot : null;
}
const ONE_HANDERS = new Set([13, 21, 22]);
function handWords(r, st) {
  if (!r?.known || ![16, 17].includes(r.slot) || !ONE_HANDERS.has(r.inv)) return "";
  const named = (slot) => gear.worn[app.equipped?.[slot - 1]]?.n || "";
  const moves = !!r.against?.moves;
  return handLine({ slot: r.slot, over: r.against ? named(moves ? 17 : r.slot) : "", moved: moves ? named(16) : "", also: alsoIn(r, st) });
}
function handLine({ slot, over, moved, also }) {
  const hand = word(slot === 16 ? "page.gear.verdicts.hand.main" : "page.gear.verdicts.hand.off");
  const line = moved ? word("page.gear.verdicts.hand.moves", { moved, item: over })
    : over ? word("page.gear.verdicts.hand.replaces", { hand, item: over })
    : word("page.gear.verdicts.hand.empty", { hand });
  const lower = (s) => word(s === 16 ? "page.gear.verdicts.hand.main.lower" : "page.gear.verdicts.hand.off.lower");
  return also ? `${line}. ${word("page.gear.verdicts.hand.both", { other: lower(also), hand: lower(slot) })}` : line;
}
function handsGivenUp(main, off) {
  const moved = inSlot(main, 17), out = {};
  for (const k of new Set([...Object.keys(main), ...Object.keys(off), ...Object.keys(moved)])) {
    const v = (main[k] || 0) + (off[k] || 0) - (moved[k] || 0);
    if (v) out[k] = v;
  }
  return out;
}
function inSlot(st, slot) {
  return slot === 18 ? asRanged(st) : slot === 17 ? damageAs(st, "ohdps") : st;
}

function wornIn(slot) {
  if (app.equipped == null) return undefined;
  const id = app.equipped[slot - 1];
  if (!id) return null;
  if (!gear.worn[id] && !gear.wornAsked.has(id)) askWorn();
  const it = gear.worn[id];
  if (!it) return undefined;
  return slot === 17 || slot === 18 ? { ...it, st: inSlot(it.st, slot) } : it;
}
function askWorn() {
  const ids = (app.equipped || []).filter((id) => id && !gear.worn[id] && !gear.wornAsked.has(id));
  for (const id of ids) if (statCache[id]) gear.worn[id] = statCache[id];
  const rest = ids.filter((id) => !gear.worn[id]);
  const asked = rest.length ? loadStats(rest) : null;
  if (!asked) return;
  rest.forEach((id) => gear.wornAsked.add(id));
  asked.then(() => {
    const got = rest.filter((id) => statCache[id]);
    got.forEach((id) => { gear.worn[id] = statCache[id]; });
    rest.filter((id) => !statCache[id]).forEach((id) => gear.wornAsked.delete(id));
    if (got.length) renderJournal();
  });
}

function gainText(it, worn) {
  const c = compareGear(it, worn);
  return c ? [...c.gains.slice(0, 3), ...c.losses.slice(0, 2)].slice(0, 4).map(([k, d]) => statWords(k, d, true)).join(", ") : "";
}

function gearHtml() {
  loadGear();
  loadUps();
  const raid = jr.kind === "raid";
  const prio = statWeights.data ? esc(priorityText()) : askNote("statweights", { what: word("page.gear.upgrades.asked.weights"), again: gearAgain });
  const top = `<div class="j-top"><div><h2>${word("page.gear.upgrades.title")} ${helpButton("nextup")}</h2>
      <p class="muted">${raid ? word("page.gear.upgrades.about.raid") : word("page.gear.upgrades.about.dungeon")}</p>
      <div class="g-weigh">${prio ? `<p class="g-prio">${prio}</p>` : ""}${statOrderKeyHtml()}</div></div>
    <div class="j-tabs">${KIND_TABS.filter(([k]) => GEAR_KINDS.includes(k)).map(kindKey).join("")}</div></div>`;
  if (!gear.data) return `${top}<p class="muted">${askNote("/api/gear", { what: word("page.gear.upgrades.asked.gear"), again: gearAgain })}</p>`;
  const ups = gear.ups[jr.kind]?.data;
  if (!ups) return `${top}<p class="muted">${askNote(`nextupgrades:${jr.kind}`, { what: word("page.gear.upgrades.asked.list"), again: gearAgain })}</p>`;
  if (!statWeights.data) return top;
  if (!ups.known) return `${top}<p class="muted">${word("page.gear.upgrades.unknown")}</p>`;
  const number = new Map(ups.slots.map((s, i) => [s.slot, i + 1]));
  const empty = GEAR_SLOTS.filter(([slot]) => !PAIRED.has(slot) && !number.has(slot)).map(([slot]) => ({ slot, items: [] }));
  const rows = [...ups.slots, ...empty].map((s) => slotHtml(s, number.get(s.slot) || 0)).join("");
  const none = raid && !ups.slots.some((s) => s.items.some((r) => !r.beyond)) ? `<p class="muted">${word("page.gear.upgrades.no-raid")}</p>` : "";
  return `${top}${none}${planHtml(ups.runs, number)}<div class="g-list j-single">${rows}</div>`;
}

const LEVEL_UP_ARROW = `<svg viewBox="0 0 12 12" width="11" height="11" aria-hidden="true"><path fill="currentColor" d="M6 .5 11.5 6.5H8V11.5H4V6.5H.5Z"/></svg>`;
function levelUpMark(up, level) {
  if (!(up > 0)) return "";
  const tip = up > 1 ? word("page.items.up.need.more", { n: up }) : word("page.items.up.need.one", { level });
  return `<span class="level-up" title="${esc(tip)}" aria-label="${esc(tip)}">${LEVEL_UP_ARROW}${up > 1 ? `<b>${up}</b>` : ""}</span>`;
}
function slotHtml({ slot, items }, rank) {
  const label = GEAR_SLOTS.find(([s]) => s === slot)[1];
  const wornSlot = items[0]?.slot || slot;
  const item = wornIn(wornSlot), wornKey = app.equipped?.[wornSlot - 1];
  const key = `${jr.kind}:${slot}`, open = gear.more.has(key);
  const pieces = items.slice(0, open ? 1 + RUNNERS_UP : 1).map((r, n) => gearRow(r, n > 0, `${key}:${r.item}`)).join("");
  const more = items.length > 1 ? `<button class="g-more fold-plus" data-gear-more="${key}" aria-expanded="${open}">${open ? word("page.gear.upgrades.fewer") : word("page.gear.upgrades.more", { n: Math.min(RUNNERS_UP, items.length - 1) })}</button>` : "";
  const now = item ? `<small>${word("page.gear.upgrades.wearing", {
    item: `<span style="color:${QUALITY[item.q] || tint("white")}">${itemNamed(item.n, wornKey, item.n)}</span>` })}</small>`
    : item === null ? `<small>${word("page.gear.upgrades.wearing.nothing")}</small>` : "";
  return `<div class="g-slot"><div class="g-slot-name">${rank ? `<span class="g-rank">${rank}</span>` : ""}${label}${now}</div>
    <div class="g-slot-items">${pieces || `<p class="muted">${jr.kind === "raid" ? word("page.gear.upgrades.none.raid") : word("page.gear.upgrades.none.dungeon")}</p>`}${more}</div></div>`;
}
function planHtml(runs, number) {
  if (!runs?.length) return "";
  const rows = runs.filter((p) => dungeon.byKey[p.key]).map((p) => {
    const d = dungeon.byKey[p.key], [fitText, fitClass] = fit(d);
    const names = p.slots.map((s) => [number.get(s), GEAR_SLOTS.find(([g]) => g === s)[1]]).sort((a, b) => a[0] - b[0])
      .map(([n, label]) => `#${n} ${label}`);
    return `<div class="g-plan-row"><button class="key small" data-open="${p.key}">${esc(d.name)}</button>
      <span>${wordCount("page.gear.upgrades.plan.slots", p.slots.length, { slot: esc(names.join(", ")) })}</span>
      ${fitText ? `<span class="fit ${fitClass}">${fitText}</span>` : ""}</div>`;
  }).join("");
  return rows ? `<div class="g-plan"><div class="g-plan-title">${word("page.gear.upgrades.plan")}</div>${rows}</div>` : "";
}

function gearRow(r, runnerUp, whyKey) {
  const id = r.item, it = gear.data.items[id] || { n: r.name, q: r.q, icon: r.icon, st: {} }, s = r.way;
  const d = dungeon.byKey[s.key] || { name: s.dungeon, levels: null };
  const worn = wornIn(r.slot), wornId = app.equipped?.[r.slot - 1];
  const name = s.boss ? esc(s.boss) : s.quest ? esc(word("page.gear.upgrades.quest", { quest: s.quest })) : word("page.gear.upgrades.trash");
  const where = [name, ...[dropChance(s), upTime(s), rareMark(s)].filter(Boolean).map(esc)].join(" · ");
  const others = r.also ? ` <small>${word("page.gear.upgrades.others", { n: r.also })}</small>` : "";
  const lvl = app.state?.level || 1, low = s.open > lvl, wearAt = r.from || 0;
  const [, fitClass] = fit(d), lo = d.levels?.[1] || 0;
  const from = low ? `<span class="fit red">${SKULL} ${word("page.gear.upgrades.from-level", { name: where, level: s.open })}</span>`
    : `${where}${fitClass === "yellow" ? ` <span class="fit yellow">${word("page.gear.upgrades.stretch", { level: lo })}</span>` : ""}`;
  const w = weights();
  const stats = oneHit(Object.entries(it.st || {}).filter(([k]) => w[k] && k !== "armor").map(([k, v]) => [k, v, 0]))
    .map(([k, v]) => statWords(k, v)).join(", ");
  const got = worn !== undefined ? compareGear({ ...it, st: inSlot(it.st, r.slot) }, worn) : null;
  const put = got && it.inv ? replaced(it.inv, it.st) : null;
  const cmp = got && { ...got, hand: put?.slot === r.slot ? handWords(put, it.st) : "" };
  const warn = wearAt ? `<span class="fit red">${levelUpMark(r.up, wearAt)} ${word("page.gear.upgrades.worn-from", { level: wearAt })}</span>` : "";
  const open = gear.why.has(whyKey);
  const over = worn && { gain: esc(gainText(it, worn)), item: itemNamed(worn.n, wornId, worn.n) };
  const details = `${esc(it.kind && it.kind !== it.slot ? `${it.slot}, ${it.kind}` : it.slot || "")}, ${word("page.gear.upgrades.item-level", { il: it.il })}${
    stats ? `<br>${esc(stats)}` : ""}${over ? `<br><small class="g-gain">${over.gain ? word("page.gear.upgrades.gain-over", over)
      : word("page.gear.upgrades.over", over)}</small>` : ""}`;
  const fold = `<button class="g-why fold-plus" data-gear-why="${esc(whyKey)}" aria-expanded="${open}">${word("page.gear.upgrades.details")}</button>`;
  const row = itemRowHtml({ id, icon: itemIcon(it), q: it.q, name: it.n,
    line: `${warn ? `${warn}<br>` : ""}${fold}${open ? `<br>${details}` : ""}`,
    after: cmp?.kind ? upgradeTag(it, { use: "yes" }, true, cmp) : "" });
  return `<div class="g-item${runnerUp ? " runner-up" : ""}${low || wearAt ? " later" : ""}">
    <div class="g-with-slot">${upSlotDiagram(r.slot, upSlotName(r.slot))}<div>${row}${cmp ? upgradeDeltas([...cmp.gains, ...cmp.losses], statWords) : ""}</div></div>
    <div class="g-source"><button class="key small drop-dungeon" data-go-item="${s.key}" data-pick="${esc(JSON.stringify(s.boss ? { boss: s.boss } : s.quest ? { quest: s.quest } : { trash: true }))}"
      title="${esc(s.boss ? word("page.gear.upgrades.boss.tip", { boss: s.boss, dungeon: d.name }) : s.quest
        ? word("page.gear.upgrades.quest.tip", { quest: s.quest }) : word("page.gear.upgrades.trash.tip", { dungeon: d.name }))}">${esc(d.name)}</button>
      <div class="g-from">${from}${others}</div>
    </div>
  </div>`;
}

const GEAR_KINDS = ["dungeon", "raid"];

function openGear() {
  pushView();
  jr.key = "@gear";
  if (!GEAR_KINDS.includes(jr.kind)) jr.kind = GEAR_KINDS[0];
  renderJournal();
}

function openUpgradeDungeon(key, source) {
  pushView();
  jr.pick = source.boss ? { boss: source.boss } : source.quest ? { quest: source.quest } : { trash: true };
  jr.tab = jr.pick.quest ? "quests" : "bosses";
  return openJournal(key);
}
function gearClicked(e) {
  const b = e.target.closest("button");
  if (!b) return;
  if (b.dataset.gear) return openGear();
  if (b.dataset.goItem) {
    return openUpgradeDungeon(b.dataset.goItem, JSON.parse(b.dataset.pick));
  }
  if (b.dataset.gearWhy) {
    if (gear.why.has(b.dataset.gearWhy)) gear.why.delete(b.dataset.gearWhy); else gear.why.add(b.dataset.gearWhy);
    return renderJournal();
  }
  if (b.dataset.gearMore) {
    if (gear.more.has(b.dataset.gearMore)) gear.more.delete(b.dataset.gearMore); else gear.more.add(b.dataset.gearMore);
    keepIn("cc.gearMore", [...gear.more]);
    renderJournal();
  }
}
$("journal").addEventListener("click", gearClicked);
