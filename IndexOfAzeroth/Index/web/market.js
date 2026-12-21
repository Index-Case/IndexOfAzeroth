// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
"use strict";

const AH_LINES = ["A goblin auctioneer licks his pencil", "A gnome broker is reading the bids", "The auctioneer is counting coin",
  "A goblin is weighing the Linen Cloth", "A dwarf is haggling over the buyouts", "A goblin clerk is pricing every stack",
  "The auctioneer is checking his ledger", "A goblin reads the bids by candlelight", "A gnome is sorting the stacks by price",
  "A goblin is tallying what sold this week"];
const AH_TYPE_MS = 45;
const AH_HOLD_MS = 1100;
const AH_WAIT_MS = 80;
const MARKET_ICON = "inv_misc_coin_02";
const GLASS = "inv_professions_inscription_scribesmagnifyingglass_gold";
const SCAN_TODO = "auction:scan";
const MARKET_TICK_MS = 1000;

const market = {
  brief: null,
  seen: null,
  version: null,
  character: null,
  prices: {},
  asked: new Set(),
  looked: new Set(),
  iconsIn: new Set(),
  tick: 0,
  finder: { text: "", full: false, ask: 0, busy: false, failed: false, found: [], more: false, wait: 0,
            hunt: { line: -1, last: -1, shown: 0, held: false, timer: 0, lines: AH_LINES } },
  view: "search",
  up: { ask: 0, busy: false, waiting: false, failed: false, known: true, slots: [], apart: [], rows: [], open: new Set(), colours: true,
        picked: new Set(), goTo: false },
  givers: { ask: 0, busy: false, failed: false, find: null, list: null, from: "search", heat: null },
  latest: null,
  finds: null,
  popped: null,
};
const UP_LINES = Object.values(wordsOf("page.items.up.wait"));
const UP_ICON = "inv_chest_cloth_17";
const marketNow = () => Date.now() / 1000;


function loadMarket() {
  const asked = getJson("/api/auction/status", { key: "auction-status", share: true });
  return asked ? asked.then(takeStatus, () => null) : null;
}
function takeStatus(st) {
  const was = market.brief;
  market.brief = st;
  if (was?.house !== st.house || was?.version !== st.version) {
    market.prices = {};
    market.asked.clear();
  }
  briefChanged(was);
  return st;
}
function takeSnapshot(snap) {
  const brief = snap.auction ? JSON.stringify(snap.auction) : null;
  const v = snap.versions?.auction ?? null, who = snap.character ?? null;
  if (brief !== market.seen || v !== market.version || who !== market.character) {
    if (who !== market.character) {
      market.popped = null;
      market.latest = who ? keptOr(charStore("latestDeals", who), null) : null;
    }
    Object.assign(market, { seen: brief, version: v, character: who });
    loadMarket();
  }
  takeFinds(snap.upgradeFinds);
}
function briefChanged(was) {
  if (scanWhy(was) && !scanWhy(market.brief) && market.brief?.lastScanComplete) {
    showToast("The auction house scan is complete, so the Scan the auction house to-do is ticked off");
  }
  emit("auction", market.brief, was);
  if (!$("market-menu")?.hidden) paintScan();
}

function scanWhy(b) {
  if (!b || b.running) return "";
  if (b.lastScanComplete === false) return "the last scan was incomplete";
  if (!b.lastScan) return "your auction house has no scan yet";
  return b.stale ? "the last scan is over a day old" : "";
}

function scanTodo() {
  const why = scanWhy(market.brief);
  const b = market.brief;
  return ["Auction house", why ? [{ id: `${SCAN_TODO}:${b.lastScanId ?? "none"}`, text: "Scan the auction house",
    detail: `${why}. Open the auction house in game and press Scan on the tab named The Index of Azeroth`, once: true }] : []];
}

function ahNotice(b = market.brief) {
  if (!b) return "";
  if (b.lastScanComplete === false) return "Last scan incomplete";
  if (!b.lastScan) return "No scan yet";
  return b.stale ? "Last scan over a day old" : "";
}


function scanHtml(b = market.brief, t = marketNow()) {
  if (!b) return html`<div class="market-scan muted">The page is asking the Index about your auction house</div>`;
  const where = b.houseName || "";
  const lines = [];
  if (b.running && b.waiting) {
    lines.push(html`<span>${word("page.auction-scroll.caption.waiting")}</span>`);
  } else if (b.running) {
    lines.push(html`<span class="market-live">Scanning now${b.total ? `: ${num(b.read || 0)} of ${num(b.total)} read` : ""}</span>`);
  } else if (!b.lastScan) {
    lines.push(html`<span>Your auction house has not been scanned yet. Open the auction house in game and press Scan on the tab named The Index of Azeroth</span>`);
  } else {
    lines.push(html`<span>Scanned ${ago(b.lastScan, t)}</span>`);
  }
  if (!b.running && b.lastScanComplete === false) {
    lines.push(html`<span class="market-warn">Last scan incomplete<small>${b.lastComplete ? `the last complete scan was ${ago(b.lastComplete, t)}`
      : "there is no complete scan yet"}</small></span>`);
  }
  if (!b.running && b.lastScan && b.stale) lines.push(html`<span class="market-warn">The last scan is over a day old, so scan the auction house again</span>`);
  lines.push(nextHtml(b, t), servedHtml(b.served, t));
  return html`<div class="market-scan"><img src="/icon/${MARKET_ICON}.jpg" alt=""><div><b>${where || "Your auction house"}</b>${lines}</div></div>`;
}
function servedHtml(s, t) {
  if (!s) return "";
  if (!s.on) return html`<span class="muted">${word("page.market.served.off")}</span>`;
  if (!s.known) return s.house ? html`<span class="muted">${word(`page.market.served.why.${s.why || "scan"}`)}</span>` : "";
  const lines = [];
  if (s.modified) lines.push(html`<span class="market-served">${word("page.market.served.age", { ago: ago(s.modified, t) })}</span>`);
  if (s.error) lines.push(html`<span class="market-warn">${word(s.modified ? "page.market.served.lost" : "page.market.served.none")}</span>`);
  if (s.modified) lines.push(html`<small class="muted">${word("page.market.served.credit")}</small>`);
  return lines;
}
function nextHtml(b, t) {
  if (b.noAnswer) return html`<span class="market-warn">The auction house didn't answer the last scan, though 15 minutes had passed</span>`;
  const left = (b.nextScanAt || 0) - t;
  return left > 0 ? html`<span class="market-next">Next scan allowed in <b>${hms(left)}</b></span>` : "";
}
function paintScan() {
  const box = $("market-scan");
  if (box) setHtml(box, scanHtml());
}
function tickScan() {
  clearInterval(market.tick);
  market.tick = setInterval(() => {
    const open = !$("market-menu").hidden, left = (market.brief?.nextScanAt || 0) - marketNow();
    paintScan();
    if (!open || left <= 0) clearInterval(market.tick);
  }, MARKET_TICK_MS);
}


function wantPrice(id, done) {
  if (id in market.prices || market.asked.has(id) || !market.brief?.lastScan) return market.prices[id];
  const asked = getJson(`/api/auction/prices?ids=${id}`, { key: `auction-price:${id}`, quiet: true });
  if (!asked) return undefined;
  market.asked.add(id);
  asked.then((j) => {
    market.asked.delete(id);
    if (j.house !== market.brief?.house) return;
    const p = j.items?.[id];
    market.prices[id] = p && (p.listed || p.sales) ? p : null;
    done?.();
  }, () => market.asked.delete(id));
  return undefined;
}

const inCoins = (n) => raw(money(n));
function ahLineHtml(id, t = marketNow()) {
  const p = market.prices[id], b = market.brief;
  if (!b?.lastScan || p === undefined) return "";
  const note = ahNotice(b);
  const tail = note ? html`<small class="tip-ah-note">${note}</small>` : "";
  if (!p?.value) {
    const bid = p?.listed?.lowestBid;
    return html`<div class="tip-ah"><span>Auction house</span> ${bid ? html`bid only, from ${inCoins(bid)}` : html`<span class="muted">none listed</span>`}${tail}</div>`;
  }
  const from = p.from === "sales" ? "what sold lately" : `listed${p.scanned ? ` ${ago(p.scanned, t)}` : ""}`;
  return html`<div class="tip-ah"><span>Auction house</span> ${inCoins(p.value)} each <small>${from}</small>${tail}</div>`;
}

function ahBlockHtml(id, t = marketNow()) {
  const p = market.prices[id], b = market.brief;
  if (!b?.lastScan || p === undefined) return "";
  const note = ahNotice(b);
  const head = html`<div class="tip-ah-head">Auction house<small>${b.houseName}${note ? html`, <span class="tip-ah-note">${note}</span>` : ""}</small></div>`;
  const l = p?.listed;
  if (!l && !p?.sales) return html`<div class="tip-ah-block">${head}<div class="muted">Nobody has listed or sold this item since the scans began</div></div>`;
  const parts = [];
  if (l?.top) {
    const all = [...new Set([...l.top, ...l.bottom])].sort((x, y) => y - x);
    const low = all.slice(-Math.min(3, all.length)), high = all.slice(0, all.length - low.length);
    const row = (v, i, list) => {
      const label = list === high && i === 0 ? "Highest price" : list === low && i === list.length - 1 ? "Lowest price" : "";
      return html`<div class="ah-price">${label ? html`<span>${label}</span>` : ""}${inCoins(v)}</div>`;
    };
    parts.push(html`<div class="ah-count">${num(l.quantity)} listed in ${num(l.auctions)} auction${l.auctions === 1 ? "" : "s"}${p.scanned ? `, ${ago(p.scanned, t)}` : ""}</div>`);
    if (high.length) parts.push(html`<div class="ah-high">${high.map(row)}</div><div class="ah-fade"></div>`);
    parts.push(html`<div class="ah-avg"><span>Average price</span>${inCoins(l.average)}</div>`, html`<div class="ah-low">${low.map(row)}</div>`);
  } else if (l) {
    parts.push(html`<div class="ah-count">${num(l.auctions)} auction${l.auctions === 1 ? "" : "s"} for bids only${l.lowestBid ? html`, from ${inCoins(l.lowestBid)}` : ""}</div>`);
  } else {
    parts.push(html`<div class="ah-count muted">None listed now</div>`);
  }
  parts.push(soldHtml(p.sales, t));
  return html`<div class="tip-ah-block">${head}${parts}</div>`;
}
function soldHtml(s, t) {
  if (!s) return html`<div class="ah-sold muted">No sales seen yet</div>`;
  const recent = s.recentSold ? html`${num(s.recentSold)} sold in the last 14 days, mostly at ${inCoins(s.recentMedian)}` : html`None sold lately`;
  const newest = (s.newest || []).slice(0, 3).map((n) => html`<div class="ah-sale">${inCoins(n.unit)}${n.count > 1 ? ` x${n.count}` : ""}<small>${ago(n.at, t)}</small></div>`);
  return html`<div class="ah-sold"><div>${recent}</div>${newest}</div>`;
}

function ahTipHtml(id, full, again) {
  wantPrice(id, again);
  return String(full ? ahBlockHtml(id) : ahLineHtml(id));
}


const marketFinderHtml = () => html`<div class="npc-find"><div class="npc-box"><form class="npc-form" id="market-form">${raw(searchBox("market-find",
  "Find an item by name", market.finder.text))}</form><button type="button" class="key small up-key" id="market-up" title="${word("page.items.up.hover")}"
  style="--icon:url(/icon/${UP_ICON}.jpg)">${word("page.items.up.key")}</button></div><div class="npc-hunt" aria-live="polite"><img
  class="npc-glass" id="market-glass" src="/icon/${GLASS}.jpg" alt="" title="This is the full search. It also finds names that are a letter or two off" hidden><span
  class="npc-line" id="market-line"></span></div></div>`;

function marketHuntText() {
  const f = market.finder, h = f.hunt;
  if (h.line >= 0) return h.lines[h.line].slice(0, h.shown);
  if (market.view === "upgrades") return market.up.failed ? word("page.items.up.failed") : "";
  if (market.view === "givers") return market.givers.failed ? word("page.items.givers.failed") : "";
  if (!f.text.trim() || f.busy) return "";
  if (f.failed) return "The ledger is shut. The search didn't go through";
  const n = f.found.length, further = f.more ? ". Press Enter to search further" : "";
  return n ? `${num(n)} found${further}` : `No item goes by that name${further}`;
}
function marketPaintHunt() {
  const line = $("market-line");
  line.textContent = marketHuntText();
  line.classList.toggle("typing", market.finder.hunt.line >= 0);
  $("market-glass").hidden = market.view !== "search" || !market.finder.full || !market.finder.text.trim();
}
const marketNextLine = (not, n = AH_LINES.length) => { const k = Math.floor(Math.random() * (n - 1)); return k >= not && not >= 0 ? k + 1 : k; };
const marketHuntBusy = () => (market.view === "upgrades" ? market.up.busy : market.view === "givers" ? market.givers.busy : market.finder.busy);
function marketHuntStart(lines = AH_LINES) {
  const h = market.finder.hunt;
  if (h.line >= 0 && h.lines === lines) return;
  if (h.lines !== lines) Object.assign(h, { lines, last: -1 });
  clearTimeout(h.timer);
  h.line = h.last = marketNextLine(h.last, lines.length);
  h.shown = 0;
  h.held = false;
  h.timer = setTimeout(marketHuntTick, AH_TYPE_MS);
}
function marketHuntStop() {
  clearTimeout(market.finder.hunt.timer);
  market.finder.hunt.line = -1;
}
function marketHuntTick() {
  const h = market.finder.hunt;
  if (h.shown < h.lines[h.line].length) {
    h.shown++;
    h.timer = setTimeout(marketHuntTick, AH_TYPE_MS);
  } else if (!h.held) {
    h.held = true;
    h.timer = setTimeout(marketHuntTick, AH_HOLD_MS);
  } else if (marketHuntBusy()) {
    h.line = h.last = marketNextLine(h.line, h.lines.length);
    h.shown = 0;
    h.held = false;
    h.timer = setTimeout(marketHuntTick, AH_TYPE_MS);
  } else {
    h.line = -1;
  }
  marketPaintHunt();
}

function marketTyped(text) {
  const f = market.finder;
  f.text = text;
  showSearch();
  clearTimeout(f.wait);
  f.full = false;
  if (!text.trim()) {
    f.ask++;
    Object.assign(f, { busy: false, failed: false, found: [], more: false });
    marketHuntStop();
  } else {
    f.busy = true;
    marketHuntStart();
    f.wait = setTimeout(() => askMarket(false), AH_WAIT_MS);
  }
  renderMarketFound();
  marketPaintHunt();
}
function marketEntered() {
  clearTimeout(market.finder.wait);
  if (market.finder.text.trim()) askMarket(true);
}
function askMarket(full) {
  const f = market.finder, mine = ++f.ask;
  Object.assign(f, { full, busy: true, failed: false });
  marketHuntStart();
  marketPaintHunt();
  const q = new URLSearchParams({ q: f.text.trim() });
  if (full) q.set("full", "1");
  return getJson(`/api/market/search?${q}`, { key: null }).then((j) => {
    if (mine !== f.ask) return;
    Object.assign(f, { busy: false, found: j.items, more: j.more });
    renderMarketFound();
    marketPaintHunt();
  }, (e) => {
    if (mine !== f.ask) return;
    Object.assign(f, { busy: false, failed: true });
    marketPaintHunt();
    askFailed("No search", e);
  });
}

function findLine(e) {
  const a = e.ah;
  if (!a) return market.brief?.lastScan ? "none in the auction house" : "";
  const listed = a.auctions ? `${num(a.quantity)} listed` : "none listed now";
  return a.sold ? `${listed}, ${num(a.sold)} sold` : listed;
}
function findPrice(a) {
  if (a?.value) return html`${inCoins(a.value)}<small>${word("page.items.price.now", { when: ago(a.scanned) })}</small>`;
  if (!a?.last) return "";
  return html`<span class="market-older">${inCoins(a.last.price)}</span><small>${word("page.items.price.older", { when: ago(a.last.at) })}</small>`;
}
function findRow(e, i, line = findLine(e), source = null) {
  const src = e.iconStored ? `${e.icon}.jpg` : market.iconsIn.has(e.item) ? `${e.icon}.jpg?in=1` : "inv_misc_questionmark.jpg";
  const price = findPrice(e.ah);
  const behind = source ? html`<span class="up-src-name" aria-hidden="true">${word(`page.items.up.source.${source}`)}</span>` : "";
  return html`<div class="market-row${source ? " up-src" : ""}"${source ? raw(` data-src="${source}"`) : ""} data-find="${i}">${behind}${e.way && e.slot ? upSlotDiagram(e.slot, upSlotName(e.slot)) : ""}<span class="market-item" data-tip="${e.item}" data-tip-ah="full"><img class="market-ic q${e.q}"
    src="/icon/${src}" alt=""><span class="market-name q${e.q}">${e.name}${raw(copyKeyHtml(e.name))}<small>${line}</small></span><span class="market-price">${price}</span></span><span
    class="market-keys">${ITEM_KEYS.map((k) => itemKeyHtml(e, i, k))}</span></div>`;
}


const UP_TAG = { clear: "up", weak: "gold", debatable: "debatable" };
function upTime(w) {
  if (w.abroad) return word("page.items.up.time.far");
  if (w.unplaced) return word("page.items.up.time.unplaced");
  return w.away == null ? "" : wordCount("page.items.up.time", Math.max(1, Math.round(w.away)));
}
const UP_WAYS = {
  quest: (w) => (w.before ? wordCount("page.items.up.way.chain", w.before, { quest: w.quest }) : word("page.items.up.way.quest", { quest: w.quest })),
  vendor: (w) => word(w.pvp ? "page.items.up.way.vendor.pvp" : "page.items.up.way.vendor", { vendor: w.vendor }),
  auction: () => word("page.items.up.way.auction"),
  drop: (w) => word("page.items.up.way.drop", { mob: w.mob, kills: num(w.kills) }),
  once: (w) => wordCount("page.items.up.way.once", w.respawn, { mob: w.mob, kills: num(w.kills) }),
  craft: (w) => {
    const what = { what: w.skill ? `${w.profession} ${w.skill}` : w.profession };
    return w.takeUp ? word("page.items.up.way.craft.new", what) : word("page.items.up.way.craft", what);
  },
  gather: (w) => word("page.items.up.way.gather", { node: w.node }),
  run: (w) => {
    if (w.quest) return UP_WAYS.quest(w);
    const from = w.boss || word("page.items.up.way.trash");
    return w.chance ? wordCount("page.items.up.way.run", w.runs, { from }) : word("page.items.up.way.run.any", { from });
  },
};
const UP_SOURCES = { quest: "quest", vendor: "vendor", auction: "auction", drop: "grind", once: "named", run: "dungeon",
  craft: "profession", gather: "gathering" };
const UP_SOURCES_APART = { run: { raid: "raid" }, vendor: { pvp: "pvpvendor" } };
const upSource = (w) => Object.entries(UP_SOURCES_APART[w.kind] || {}).find(([flag]) => w[flag])?.[1] || UP_SOURCES[w.kind] || null;
const upWhere = (w) => (w.zone ? word("page.items.up.where", { zone: w.zone }) : "");
function rareMark(way) {
  if (!way.rare) return "";
  return way.up && way.kind === "run" ? wordCount("page.gear.upgrades.rare.up", Math.round(1 / way.up)) : word("page.gear.upgrades.rare");
}
function chanceText(share) {
  const pct = share * 100;
  return `${pct >= 1 ? Math.round(pct) : Math.max(0.1, Math.round(pct * 10) / 10)}%`;
}
function dropChance(way) {
  if (!way.drop) return "";
  return word("page.gear.upgrades.drop", { chance: chanceText(way.drop) });
}
const upWay = (w) => [[UP_WAYS[w.kind](w), dropChance(w), upWhere(w), upTime(w)].filter(Boolean).join(", "), rareMark(w)].filter(Boolean).join(". ");
function upPurse(w, f) {
  const silver = Math.ceil((w.short || 0) / 100);
  const short = silver >= 100 ? wordCount("page.items.up.short", Math.ceil(silver / 100))
    : silver ? wordCount("page.items.up.short.silver", silver) : "";
  const fair = (key, copper) => raw(lineHtml(wordMoney(key, { price: Math.round(copper / 100) * 100 })));
  const good = f ? f.good && f.fair : w.good && w.typical;
  return html`${short ? html`. <span class="fit red">${short}</span>` : ""}${w.dear
    ? html`. <span class="fit yellow">${fair("page.items.up.dear", w.typical)}</span>` : ""}${good
    ? html`. <span class="fit green">${fair("page.items.up.good", good)}</span>` : ""}`;
}
function upLine(e, i) {
  const f = e.find;
  const mark = f?.new ? html`<span class="up-new" title="${word("page.items.up.find.new")}">!</span>` : "";
  const w = e.way;
  const place = w.kind === "run" && (w.dungeon || w.zone);
  const category = word("page.items.up.source." + upSource(w));
  const title = place || w.mob || w.quest || w.vendor || w.auctioneer || w.node || w.profession || category;
  const open = (place && w.key) || w.at;
  const heading = open ? html`<button type="button" class="up-place" data-up-way="${i}">${title}</button>` : title;
  const detail = place ? UP_WAYS.run(w) : w.kind === "auction" ? "" :
    ["drop", "once"].includes(w.kind) ? [wordCount("page.items.up.kills", w.kills, { kills: num(w.kills) }),
      w.respawn && wordCount("page.items.up.respawn", w.respawn)].filter(Boolean).join(" · ") :
    (w.kind === "quest" && !w.before || w.kind === "vendor" && !w.pvp || w.kind === "gather") ? "" : UP_WAYS[w.kind](w);
  const facts = [detail, dropChance(w), !place && w.zone, upTime(w), rareMark(w)].filter(Boolean);
  const replaces = e.hand ? upHandText(e) : e.moves?.name ? word("page.items.up.moves", { item: e.over?.name, moved: e.moves.name })
    : e.over?.name ? word("page.items.up.replaces", { item: e.over.name }) : f ? word("page.items.up.vacant") : "";
  const changes = [...(e.gains || []), ...(e.losses || [])];
  return html`${mark}${raw(levelUpMark(e.up, e.from))}<span class="j-tag ${UP_TAG[e.kind] || "gold"}">${e.tag}</span>
    <span class="up-route">${title !== category ? html`<span class="up-category">${category}</span>` : ""}
    <strong class="${place ? "drop-dungeon" : "up-origin"}">${heading}</strong></span>
    <span class="drop-details">${facts.join(" · ")}${upPurse(w, f)}</span>
    ${replaces ? html`<span class="up-over">${replaces}</span>` : ""}
    ${changes.length ? upgradeDeltas(changes, statWords) : ""}
    ${f ? html`<button type="button" class="mob-go up-dismiss" data-up-dismiss="${i}" title="${word("page.items.up.find.dismiss.tip")}">${word("page.items.up.find.dismiss")}</button>` : ""}`;
}
const upHandText = (e) => (e.hand ? handLine({ slot: e.slot, over: e.over?.name || "", moved: e.moves?.name || "", also: e.hand.also }) : "");
const upHand = (e) => (e.hand ? html`. <span class="up-hand">${upHandText(e)}</span>` : "");
const upSlotName = (slot) => (GEAR_SLOTS.find(([s]) => s === slot) || [slot, ""])[1];
const upPicked = (e) => market.up.picked.has(String(e.item));
function upSlotHtml(s, fold) {
  const u = market.up, open = u.open.has(fold), more = s.items.length > 1;
  const rows = (open ? s.items : s.items.slice(0, 1)).map((e) => {
    const row = findRow(e, u.rows.indexOf(e), upLine(e, u.rows.indexOf(e)), u.colours ? upSource(e.way) : null);
    return upPicked(e) ? html`<div class="up-picked">${row}</div>` : row;
  });
  const hidden = !open && s.items.slice(1).some((e) => e.find?.new);
  const name = html`${hidden ? html`<span class="up-new" title="${word("page.items.up.find.new")}">!</span>` : ""}<span>${upSlotName(s.slot)}</span><small>${num(s.items.length)}</small>`;
  const head = more ? html`<button type="button" class="up-slot-head fold-plus" data-up-slot="${fold}" aria-expanded="${String(open)}">${name}</button>`
    : html`<div class="up-slot-head">${name}</div>`;
  return html`<div class="up-slot${open ? " open" : ""}">${head}${rows}</div>`;
}
function upgradesHtml() {
  const u = market.up;
  const prio = statWeights.data ? prioLine() : "";
  const colours = html`<label class="ql-close up-colours${u.colours ? "" : " off"}" title="${word("page.items.up.colours.tip")}"><input type="checkbox"
    id="market-up-colours"${u.colours ? raw(" checked") : ""}> ${word("page.items.up.colours")}</label>`;
  const head = html`<div class="up-head"><button type="button" class="qz-back" id="market-up-back">${word("page.items.up.back")}</button><b>${word("page.items.up.key")}</b>${colours}${raw(helpButton("upgrades"))}</div>
    <div class="up-weigh">${prio ? html`<p class="g-prio">${prio}</p>` : ""}${raw(statOrderKeyHtml())}</div>`;
  if (u.waiting) return html`${head}<div class="up-empty">${word("page.items.up.ready")}</div>`;
  if (u.busy || u.failed) return head;
  if (!u.known) return html`${head}<div class="up-empty">${word("page.items.up.unknown")}</div>`;
  const apart = u.apart.length ? html`<div class="up-apart">${word("page.items.up.apart")}</div>${u.apart.map((s) => upSlotHtml(s, `a${s.slot}`))}` : "";
  if (!u.slots.length && !apart) return html`${head}<div class="up-empty">${word("page.items.up.empty")}<small>${word("page.items.up.empty.quip")}</small></div>`;
  return html`${head}${u.slots.map((s) => upSlotHtml(s, String(s.slot)))}${apart}`;
}
function upColoursShown(on) {
  market.up.colours = on;
  if (market.view === "upgrades" && $("market-found")) renderMarketFound();
}
function askUpgrades(again = false) {
  const u = market.up, mine = ++u.ask;
  market.view = "upgrades";
  loadStatWeights();
  if (!again || u.waiting) {
    Object.assign(u, { busy: true, failed: false });
    marketHuntStart(UP_LINES);
    renderMarketFound();
    marketPaintHunt();
  }
  const asked = getJson("/api/nextupgrades", { key: null });
  if (!asked) {
    u.busy = false;
    return null;
  }
  return asked.then((j) => {
    if (mine !== u.ask) return;
    if (j.ready === false) {
      u.waiting = true;
      return renderMarketFound();
    }
    Object.assign(u, { busy: false, waiting: false, known: j.known !== false, slots: j.slots || [], apart: j.apart || [],
                       open: again ? u.open : new Set() });
    u.rows = [...u.slots, ...u.apart].flatMap((s) => s.items);
    for (const [s, fold] of [...u.slots.map((s) => [s, String(s.slot)]), ...u.apart.map((s) => [s, `a${s.slot}`])]) {
      if (s.items.slice(1).some(upPicked)) u.open.add(fold);
    }
    renderMarketFound();
    marketPaintHunt();
    upGoTo();
    findsSeen();
  }, (e) => {
    if (mine !== u.ask) return;
    Object.assign(u, { busy: false, failed: true });
    renderMarketFound();
    marketPaintHunt();
    askFailed("No upgrades", e);
  });
}
function takeFinds(f) {
  if (!f) return;
  const was = market.finds;
  market.finds = f;
  const looking = market.view === "upgrades" && !$("market-menu")?.hidden;
  $("btn-market")?.classList.toggle("finds-blink", f.new > 0 && !looking);
  if (market.view === "upgrades" && (market.up.waiting || looking && was && was.version !== f.version)) askUpgrades(true);
  if (f.big && f.big.scan !== market.popped) {
    if (market.latest?.scan !== f.big.scan) {
      market.latest = f.big;
      if (market.character) keepIn(charStore("latestDeals", market.character), f.big);
    }
    if (keptOr("cc.upgradePopup", true) !== false) popFinds(f.big);
  }
}
function findsSeen() {
  const seen = market.up.rows.filter((e) => e.find?.new).map((e) => [e.find.key, e.find.level]);
  $("btn-market")?.classList.toggle("finds-blink", false);
  if (seen.length) postJson("/api/upgradefinds", { seen }, { quiet: true });
}
function dealHeat(price, fair) {
  return Math.min(1, Math.max(0, (1 - price / fair) * 1.5));
}

function dealFire(canvas, heat) {
  const g = canvas.getContext("2d"), w = canvas.width, h = canvas.height;
  const frame = g.createImageData(w, h), seed = Math.random() * 256;
  const noise = new Float32Array(256 * 256).map(() => Math.random());
  function sample(x, y) {
    const ix = Math.floor(x), iy = Math.floor(y);
    const a = ix & 255, b = (ix + 1) & 255, c = (iy & 255) << 8, d = ((iy + 1) & 255) << 8;
    const u = x - ix, v = y - iy;
    return (noise[c+a] * (1-u) + noise[c+b] * u) * (1-v) + (noise[d+a] * (1-u) + noise[d+b] * u) * v;
  }
  const ramp = ["gold-band-1", "fire-end", "gold-band-4", "gold-band-6", "fire-core", "white"].map(tintRgb);
  const reach = 2.5 + 29 * heat ** 4;
  const heights = new Float32Array(w);
  const glow = heat ** 5;
  const light = g.createLinearGradient(0, h, 0, h * (1 - .5 * heat - .5 * glow));
  light.addColorStop(0, tint("gold-band-4", .18 * heat + .71 * glow));
  light.addColorStop(.43, tint("fire-end", .47 * glow));
  light.addColorStop(1, tint("orange", 0));
  return (t) => {
    const time = seed + t;
    for (let x = 0; x < w; x++) {
      const patch = .65 * sample(x / 32, time * .6) + .35 * sample(x / 8, time * .82);
      heights[x] = 1 - (1 - heat ** 12) * Math.max(0, Math.min(.86, 1.24 - 1.75 * patch));
    }
    for (let y = Math.floor(h - reach); y < h; y++) {
      const level = (h - y - .5) / reach;
      for (let x = 0; x < w; x++) {
        const p = (y * w + x) * 4, z = level / heights[x];
        if (z > 1) { frame.data[p+3] = 0; continue; }
        const drift = sample(x / 22, y / 12 + time * 1.6);
        const u = x + 16 * z * (drift - .5);
        const plume = .3 * sample(u / 26, time) + .46 * sample(u / 6, y / 22 + time * 2)
                    + .24 * sample(u / 2.5, y / 9 + time * 3);
        const fire = Math.max(0, .78 - z * 1.12 + (plume - .5) * (1.3 + z * 2.45)) * Math.min(1, (1-z)*3.3);
        const value = Math.min(4.99, fire * heat * (1 + 4.65 * heat));
        const i = Math.floor(value), f = value - i;
        for (let k = 0; k < 3; k++) frame.data[p+k] = ramp[i][k] * (1-f) + ramp[i+1][k] * f;
        const edge = 1.7 + 24 * drift ** 2;
        frame.data[p+3] = 255 * Math.min(1, fire * edge, (1-z) * edge) * (.53 + .47 * heat);
      }
    }
    g.putImageData(frame, 0, 0);
    g.globalCompositeOperation = "destination-over";
    g.globalAlpha = .85 + .15 * Math.sin(time * 3);
    g.fillStyle = light;
    g.fillRect(0, 0, w, h);
    g.globalCompositeOperation = "source-over";
    g.fillStyle = tint("fire-core");
    for (let i = 0; i < 16; i++) {
      const age = (time * .72 + i * .618) % 1;
      g.globalAlpha = (1 - age) * heat;
      g.fillRect((i * 73 + 5 * Math.sin(time + i)) % w, h - age * (reach + 5), 1.4, 1.4);
    }
  };
}

function showDealCards(box, items) {
  const list = box.querySelector(".ask-items");
  list.classList.add("deal-cards");
  const fires = [];
  for (const [i, row] of Array.from(list.children).entries()) {
    const { price, fair } = items[i];
    if (!(fair > 0 && price > 0)) continue;
    const heat = dealHeat(price, fair);
    const label = document.createElement("span");
    label.className = "deal-value";
    label.innerHTML = html`<b>${Math.round(100 * price / fair)}%</b>${word("page.items.up.pop.fair")}`;
    const canvas = document.createElement("canvas");
    canvas.setAttribute("aria-hidden", "true");
    canvas.width = Math.max(1, row.clientWidth - 2);
    canvas.height = 64;
    row.append(label, canvas);
    fires.push(dealFire(canvas, heat));
  }
  const motion = matchMedia("(prefers-reduced-motion: reduce)");
  function draw() {
    if (box.hidden || !list.isConnected) return;
    if (!document.hidden || motion.matches) {
      const t = performance.now() / 1000;
      for (const paint of fires) paint(t);
    }
    if (!motion.matches) setTimeout(draw, 65);
  }
  draw();
}

function popFinds(big, replay = false) {
  if (!replay) {
    market.popped = big.scan;
    postJson("/api/upgradefinds", { popped: big.scan }, { quiet: true });
  }
  const items = big.items.map((b) => {
    const hand = upHandText(b);
    return { key: b.item, name: b.name, q: b.q, icon: b.icon,
             line: [...wordMoney("page.items.up.pop.item", { price: b.price, fair: b.fair }), ...(hand ? [` ${hand}`] : [])] };
  });
  const more = big.items.length > 1;
  ask({ key: `upgrade-finds:${big.scan}`, title: more ? word("page.items.up.pop.title.more") : word("page.items.up.pop.title"),
        text: replay ? word("page.items.up.latest.text") : more ? word("page.items.up.pop.text.more") : word("page.items.up.pop.text"),
        items, onShow: (box) => showDealCards(box, big.items),
        yes: word("page.items.up.pop.yes"), no: word("page.items.up.pop.no"), onYes: () => showFinds(big.items.map((b) => b.item)) });
}
function showFinds(items) {
  Object.assign(market.up, { picked: new Set(items.map(String)), goTo: true });
  market.view = "upgrades";
  market.toggle(true);
}
function upGoTo() {
  if (!market.up.goTo) return;
  const row = $("market-found").querySelector(".up-picked"), box = row?.closest(".mob-scroll");
  if (!box) return;
  market.up.goTo = false;
  box.scrollTop += row.getBoundingClientRect().top - box.getBoundingClientRect().top - (box.clientHeight - row.offsetHeight) / 2;
}
function dismissFind(e) {
  if (!e?.find) return;
  postJson("/api/upgradefinds", { dismiss: [e.find.key, e.find.level] }, { quiet: true });
  const u = market.up;
  for (const s of [...u.slots, ...u.apart]) s.items = s.items.filter((x) => x !== e);
  u.slots = u.slots.filter((s) => s.items.length);
  u.apart = u.apart.filter((s) => s.items.length);
  u.rows = [...u.slots, ...u.apart].flatMap((s) => s.items);
  renderMarketFound();
}
function showSearch() {
  if (market.view === "search") return;
  market.view = "search";
  Object.assign(market.up, { busy: false, waiting: false, picked: new Set(), goTo: false });
  market.up.ask++;
  market.givers.ask++;
  leaveGivers();
  if (market.finder.hunt.lines === UP_LINES) marketHuntStop();
  renderMarketFound();
  marketPaintHunt();
}


const GIVER_KINDS = [["mobs", "mob"], ["nodes", "node"], ["waters", "water"]];
function askGivers(find) {
  const g = market.givers, mine = ++g.ask;
  if (market.view !== "givers") g.from = market.view;
  leaveGivers();
  market.view = "givers";
  Object.assign(g, { busy: true, failed: false, find, list: null });
  delete ckSorts[GIVERS_TABLE];
  marketHuntStart();
  renderMarketFound();
  marketPaintHunt();
  const asked = getJson(`/api/itemgivers?item=${find.item}`, { key: null });
  if (!asked) {
    g.busy = false;
    return null;
  }
  return asked.then((j) => {
    if (mine !== g.ask) return;
    Object.assign(g, { busy: false, list: j });
    renderMarketFound();
    marketPaintHunt();
  }, (e) => {
    if (mine !== g.ask) return;
    Object.assign(g, { busy: false, failed: true });
    renderMarketFound();
    marketPaintHunt();
    askFailed(word("page.items.givers.failed"), e);
  });
}
function giversBack() {
  if (market.givers.from !== "upgrades") return showSearch();
  market.givers.ask++;
  leaveGivers();
  market.view = "upgrades";
  renderMarketFound();
  marketPaintHunt();
}
function leaveGivers() {
  if (!market.givers.heat) return;
  market.givers.heat = null;
  redraw();
}
function giverZone(r) {
  if (!r.zone) return word("page.items.giver.zone.none");
  return r.more ? wordCount("page.items.giver.zone.more", r.more, { zone: r.zone }) : r.zone;
}
const GIVER_ROWS = {
  mob: {
    sub: (r) => [word("page.items.giver.kind.mob"), r.rank].filter(Boolean).join(", "),
    level: (r) => mobLevelHtml(r.levels, { id: r.id, name: r.name, where: "items" }),
    low: (r) => (typeof r.levels?.[0] === "number" ? r.levels[0] : null),
    chance: (r) => [r.kill && word("page.items.giver.kill", { chance: chanceText(r.kill) }),
                    r.skin && word("page.items.giver.skin", { chance: chanceText(r.skin) })].filter(Boolean),
    likely: (r) => (r.kill || 0) + (r.skin || 0),
    key: "page.items.key.grind", hover: "page.items.giver.grind", none: "page.items.giver.grind.none",
    unplaced: "page.items.giver.grind.unplaced", can: (r) => r.farm, fill: (r) => ({ mob: r.name }),
  },
  node: {
    sub: (r) => `${r.layer === "mining" ? word("page.items.giver.kind.mining") : word("page.items.giver.kind.herbalism")}, ${word("page.items.giver.skill", { layer: LAYER_DOTS[r.layer]?.title || r.layer, skill: r.skill })}`,
    level: () => "",
    low: () => null,
    chance: (r) => [r.chance >= 1 ? word("page.items.giver.gather.many", { n: Math.round(r.chance * 10) / 10 })
      : word("page.items.giver.gather", { chance: chanceText(r.chance) })],
    likely: (r) => r.chance,
    key: "page.items.key.farm", hover: "page.items.giver.farm.node", none: "page.items.giver.farm.node.none",
    can: (r) => r.farm, fill: (r) => ({ node: r.name, layer: LAYER_DOTS[r.layer]?.title || r.layer, skill: r.skill }),
  },
  water: {
    sub: () => word("page.items.giver.kind.water"),
    level: () => "",
    low: () => null,
    chance: () => [],
    likely: () => null,
    key: "page.items.key.farm", hover: "page.items.giver.farm.water", none: "page.items.giver.farm.water.none",
    can: (r) => !!r.near, fill: (r) => ({ water: r.name }),
  },
};
const GIVERS_TABLE = "item-givers";
function giverRows(list) {
  const order = (list.parts || GIVER_KINDS.map(([part]) => part)).map((part) => GIVER_KINDS.find(([p]) => p === part)).filter(Boolean);
  return order.flatMap(([part, kind]) => (list[part] || []).map((r, i) => ({ kind, i, r })));
}
function giverKey({ kind, i, r }) {
  const k = GIVER_ROWS[kind], fill = { name: market.givers.find.name, ...k.fill(r) };
  return k.can(r) ? html`<button type="button" class="mob-go" data-giver-farm="${kind}:${i}" title="${word(k.hover, fill)}">${word(k.key)}</button>`
    : html`<button type="button" class="mob-go" disabled title="${word(!r.spawns && k.unplaced || k.none, fill)}">${word(k.key)}</button>`;
}
const GIVER_COLUMNS = [
  { key: "source", label: () => word("page.items.givers.col.source"), up: true, value: (g) => g.r.name,
    cell: (g) => html`<span class="giver-name">${g.r.name}</span><small>${GIVER_ROWS[g.kind].sub(g.r)}</small>` },
  { key: "zone", label: () => word("page.items.givers.col.zone"), up: true, value: (g) => g.r.zone || null, cell: (g) => html`${giverZone(g.r)}` },
  { key: "level", label: () => word("page.items.givers.col.level"), up: true, num: true, value: (g) => GIVER_ROWS[g.kind].low(g.r),
    cell: (g) => html`${GIVER_ROWS[g.kind].level(g.r)}` },
  { key: "chance", label: () => word("page.items.givers.col.chance"), num: true, value: (g) => GIVER_ROWS[g.kind].likely(g.r),
    cell: (g) => html`${GIVER_ROWS[g.kind].chance(g.r).map((c) => html`<span>${c}</span>`)}` },
  { key: "spawns", label: () => word("page.items.givers.col.spawns"), num: true, value: (g) => g.r.spawns || 0,
    cell: (g) => html`${g.r.spawns ? num(g.r.spawns) : word("page.items.giver.spawns.none")}` },
  { key: "farm", label: () => "", cell: giverKey },
];
function giverRowAttrs({ kind, i, r }) {
  const shown = market.givers.heat?.kind === kind && market.givers.heat.row === i ? " shown" : "";
  const show = r.spawns ? html` data-giver="${kind}:${i}" title="${word("page.items.giver.show", { name: r.name })}"` : "";
  return String(html`class="giver-row${shown}${r.spawns ? "" : " unplaced"}"${show}`);
}
function giversHtml() {
  const g = market.givers, f = g.find;
  const head = html`<div class="up-head"><button type="button" class="qz-back" id="market-givers-back">${word("page.items.givers.back")}</button><b>${word("page.items.givers.title", { name: f.name })}</b></div><div class="givers-item">${findRow(f, 0, findLine(f))}</div>`;
  if (g.busy || g.failed || !g.list) return head;
  const rows = giverRows(g.list);
  if (!rows.length) return html`${head}<div class="up-empty">${word("page.items.givers.none", { name: f.name })}</div>`;
  const columns = GIVER_COLUMNS.map((c) => ({ ...c, label: c.label() }));
  return html`${head}<div class="givers-table">${raw(ckTable({ id: GIVERS_TABLE, columns, rows, sort: null, locks: true, row: giverRowAttrs }))}</div>`;
}
function giverAt(at) {
  const [kind, i] = at.split(":"), part = GIVER_KINDS.find(([, k]) => k === kind)?.[0];
  const r = part && market.givers.list?.[part]?.[+i];
  return r ? { kind, i: +i, r } : null;
}
function showGiver(kind, i, r) {
  const key = kind === "mob" ? r.id : kind === "node" ? r.name : r.area, mine = market.givers.ask;
  const asked = getJson(`/api/giverspots?${new URLSearchParams({ kind, key })}`, { key: null });
  return asked?.then((j) => {
    if (mine !== market.givers.ask || market.view !== "givers") return;
    if (!j.spots?.length) return showToast(word("page.items.giver.nowhere", { name: r.name }));
    market.givers.heat = { kind, row: i, name: r.name, layer: r.layer, spots: j.spots };
    market.toggle(false);
    fitSpots(j.spots);
    renderMarketFound();
    redraw();
  }, (e) => askFailed(word("page.items.giver.failed"), e));
}
function farmGiver(kind, r) {
  const f = market.givers.find, item = { id: f.item, name: f.name };
  market.toggle(false);
  if (kind === "mob") return searchCamp(false, [], false, null, { ...item, mobs: [r.id] });
  if (kind === "node") return gatherFor(item, r.name);
  const [inst, n, w] = r.near;
  guideTo({ todoId: null, name: r.name, sub: word("page.items.giver.fish", { name: f.name }), cat: "gameguide", zone: r.zone,
            instance: inst, wx: n, wy: w });
}
function giversClicked(e) {
  if (ckSortClick(e)) {
    renderMarketFound();
    return true;
  }
  if (e.target.closest?.("#market-givers-back")) {
    giversBack();
    return true;
  }
  const b =e.target.closest?.("button[data-giver-farm]");
  if (b) {
    const g = !b.disabled && giverAt(b.dataset.giverFarm);
    if (g) farmGiver(g.kind, g.r);
    return true;
  }
  const row = e.target.closest?.("[data-giver]"), g = row && giverAt(row.dataset.giver);
  if (!g) return false;
  showGiver(g.kind, g.i, g.r);
  return true;
}
function giverLook(h) {
  const layer = LAYER_DOTS[h.kind === "node" ? h.layer : "fishing"];
  return h.kind === "mob" ? { color: tint("kill-crimson"), hot: tint("bone-white") } : { color: layer.color, hot: layer.hot };
}
function drawGiverHeat(s, size, scale) {
  const h = market.givers.heat;
  if (h) drawSpawnHeat(h.name, giverLook(h), h.spots, s, size, scale);
}

const shownFinds = () => (market.view === "upgrades" ? market.up.rows : market.view === "givers" ? [market.givers.find] : market.finder.found);
function marketClicked(e) {
  const way = e.target.closest?.("button[data-up-way]");
  if (way) {
    const w = market.up.rows[+way.dataset.upWay]?.way;
    if (w?.kind === "run" && w.key) {
      market.toggle(false);
      openUpgradeDungeon(w.key, w);
    } else if (w?.at) {
      market.toggle(false);
      showPlace({ at: w.at });
    }
    return true;
  }
  if (itemKeyClicked(e)) return true;
  const gone = e.target.closest?.("button[data-up-dismiss]");
  if (gone) {
    dismissFind(market.up.rows[+gone.dataset.upDismiss]);
    return true;
  }
  if (market.view === "givers" && giversClicked(e)) return true;
  const item = market.view !== "givers" && e.target.closest?.(".market-row[data-find] .market-item");
  if (item) {
    const find = shownFinds()[+item.closest(".market-row").dataset.find];
    if (find) askGivers(find);
    return true;
  }
  const b = e.target.closest?.("#market-up, #market-up-back, #market-counting, #market-deals, button[data-up-slot]");
  if (!b) return false;
  if (b.id === "market-deals") {
    if (!market.latest?.items?.length) showToast(word("page.items.up.latest.empty"));
    else {
      market.toggle(false);
      popFinds(market.latest, true);
    }
  } else if (b.id === "market-counting") {
    market.toggle(false);
    emit("counting");
  } else if (b.id === "market-up") askUpgrades();
  else if (b.id === "market-up-back") showSearch();
  else {
    const slot = b.dataset.upSlot, open = market.up.open;
    if (open.has(slot)) open.delete(slot); else open.add(slot);
    renderMarketFound();
  }
  return true;
}


const KEYS_OFF = "hide";
const ITEM_KEYS = [{ key: "grind", does: farmForIt }, { key: "quest", does: questForIt }, { key: "craft", does: craftIt }, { key: "buy", does: buyItem }];
const keyHas = (spec, keys) => keys?.[spec.key] || (spec.key === "buy" ? keys?.auction : null);
function keyKind(spec, keys) {
  if (spec.key === "grind" && keys?.grind === "gather") return "gather";
  return spec.key === "buy" && !keys?.buy && keys?.auction ? "auction" : spec.key;
}
const KEY_WORDS = {
  grind: { label: () => word("page.items.key.grind"), hover: (f) => word("page.items.grind", f), none: (f) => word("page.items.grind.none", f),
           pick: (f) => word("page.craft.pick.grind", f) },
  gather: { label: () => word("page.items.key.gather"), hover: (f) => word("page.items.gather", f), none: (f) => word("page.items.grind.none", f),
            pick: (f) => word("page.craft.pick.gather", f) },
  quest: { label: () => word("page.items.key.quest"), hover: (f) => word("page.items.quest", f), none: (f) => word("page.items.quest.none", f),
           pick: (f) => word("page.craft.pick.quest", f) },
  craft: { label: () => word("page.items.key.craft"), hover: (f) => word("page.items.craft", f), none: (f) => word("page.items.craft.none", f),
           pick: (f) => word("page.craft.pick.craft", f) },
  buy: { label: () => word("page.items.key.buy"), hover: (f) => word("page.items.buy", f), none: (f) => word("page.items.buy.none", f),
         pick: (f) => word("page.craft.pick.buy", f) },
  auction: { label: () => word("page.items.key.buy"), hover: (f) => word("page.items.buy.auction", f), none: (f) => word("page.items.buy.none", f),
             pick: (f) => word("page.craft.pick.auction", f) },
};
const OFF_KEYS = { hide: () => "", grey: (says, fill) => html`<button type="button" class="mob-go" disabled title="${says.none(fill)}">${says.label()}</button>` };
function itemKeyHtml(e, i, spec, how = {}) {
  const have = keyHas(spec, e.keys), says = KEY_WORDS[keyKind(spec, e.keys)];
  const fill = { name: e.name, quest: e.keys?.quest, vendor: e.keys?.buy, auctioneer: e.keys?.auction,
                 count: e.short != null ? num(e.short) : "" };
  const pressed = how.on === spec.key ? ' aria-pressed="true"' : "";
  const key = have ? html`<button type="button" class="mob-go" data-item-key="${i}:${spec.key}"${raw(pressed)} title="${says[how.hover || "hover"](fill)}">${says.label()}</button>`
    : OFF_KEYS[KEYS_OFF](says, fill);
  return html`<span class="mk-${spec.key}">${key}</span>`;
}
function itemKeyClicked(e) {
  const b = e.target.closest?.("button[data-item-key]");
  if (!b || b.disabled) return false;
  const [i, key] = b.dataset.itemKey.split(":");
  const find = shownFinds()[+i], spec = ITEM_KEYS.find((k) => k.key === key);
  if (find && spec?.does) spec.does(find);
  return true;
}
function farmForIt(find) {
  if (!app.state) return null;
  market.toggle(false);
  const item = { id: find.item, name: find.name };
  if (find.keys.grind === "grind") return searchCamp(false, [], false, null, item);
  return gatherFor(item);
}
function gatherFor(item, node = null) {
  if (!app.state) return null;
  const s = app.state, n = app.status?.nums || {}, me = playerWorld(true);
  const q = new URLSearchParams({ item: item.id, level: s.level || 1, faction: app.status?.strs?.faction || "",
                                  mining: n.miningSkill || 0, herbalism: n.herbalismSkill || 0 });
  if (node) q.set("node", node);
  if (me) { q.set("i", me.inst); q.set("n", me.n); q.set("w", me.w); }
  return getJson(`/api/gatherspot?${q}`, { key: null })?.then((spot) => {
    if (!spot?.names?.length) return showToast(`The Index found no place where you can gather ${node || item.name}`);
    if (app.tracks.loop) stopTrack("loop", true);
    searchGather(spot.kind, spot.names, [spot.map]);
  }, (e) => askFailed("No gathering loop", e));
}
function questForIt(find) {
  market.toggle(false);
  startEpic({ key: `item:${find.item}`, name: find.name });
}
function startCraftEpic(item, name) {
  const label = word("page.craft.label", { item: name });
  const mine = craftEpicOf(item);
  if (mine) return startEpic({ key: mine, name, label });
  const way = (w) => ({ label: LEVEL_WAYS[w].label(), tip: LEVEL_WAYS[w].tip(), on: () => startEpic({ key: `craft:${item}:${w}`, name, label }) });
  const [cheap, ...rest] = Object.keys(LEVEL_WAYS).map(way);
  return ask({ title: word("page.craft.way.title", { item: name }), text: word("page.craft.way.ask", { item: name }),
               yes: cheap.label, yesTip: cheap.tip, onYes: cheap.on, also: rest, no: word("page.craft.way.no") });
}
function craftEpicOf(item) {
  const its = (key) => key === `craft:${item}` || (key || "").startsWith(`craft:${item}:`);
  const kept = app.plan && its(app.plan.key) && planIsMine(app.plan) ? app.plan.key : null;
  return [app.tracks.epic?.key, kept, ...myProfs().map((p) => p.key)].find(its) || null;
}
function craftIt(find) {
  market.toggle(false);
  startCraftEpic(find.item, find.name);
}
function buyItem(find) {
  market.toggle(false);
  if (find.keys.buy) guideNearest({ cats: ["vendor"], more: { goods: find.item }, what: find.keys.buy });
  else guideNearest({ cats: ["auction"], what: find.keys.auction });
}
function renderMarketFound() {
  const view = market.view;
  setHtml($("market-found"), view === "upgrades" ? upgradesHtml() : view === "givers" ? giversHtml()
    : html`${market.finder.found.map((e, i) => findRow(e, i))}`);
  shownFinds().filter((e) => !e.iconStored).forEach((e) => lookUp(e.item));
}

function lookUp(id) {
  if (market.looked.has(id)) return null;
  const asked = getJson(`/api/market/item/${id}`, { key: `market-item:${id}`, quiet: true });
  if (!asked) return null;
  market.looked.add(id);
  return asked.then((j) => {
    if (j.tooltip === "stored") tipAgain(id);
    if (j.icon) {
      market.iconsIn.add(id);
      renderMarketFound();
    }
  }, () => market.looked.delete(id));
}


const COUNTING_ICON = "inv_misc_coin_04";
const countingKeyHtml = () => html`<button type="button" class="key cth-key" id="market-counting" title="${word("page.counting.window.key.tip")}"
  style="--icon:url(/icon/${COUNTING_ICON}.jpg)">${word("page.counting.window.key")}</button>`;

function openMarket() {
  const list = $("market-list");
  if (!list.firstChild) list.innerHTML = String(html`<div class="market-top"><div class="market-actions">${countingKeyHtml()}
    <button type="button" class="key small" id="market-deals" title="${word("page.items.up.latest.tip")}">${word("page.items.up.latest")}</button></div><div id="market-scan"></div></div>${marketFinderHtml()}<div class="mob-scroll"><div id="market-found"></div></div>`);
  paintScan();
  renderMarketFound();
  marketPaintHunt();
  if (market.view === "upgrades") askUpgrades(true);
  tickScan();
  loadMarket();
  setTimeout(() => $("market-find")?.focus(), 0);
}
function startMarket() {
  const menu = $("market-menu");
  market.toggle = dropdown($("btn-market"), menu, "k", openMarket, { el: $("market-bar"), title: word("page.items.title"), help: "market" });
  menu.addEventListener("input", (e) => {
    if (e.target.id === "market-find") marketTyped(e.target.value);
    else if (e.target.id === "market-up-colours") options.set("upgradecolours", e.target.checked);
  });
  menu.addEventListener("click", marketClicked);
  menu.addEventListener("submit", (e) => {
    if (e.target.id !== "market-form") return;
    e.preventDefault();
    marketEntered();
  });
  menu.addEventListener("mouseover", (e) => {
    const item = e.target.closest?.(".market-item");
    if (item) lookUp(+item.dataset.tip);
  });
  on("snapshot", takeSnapshot);
  on("todoLists", scanTodo);
  loadMarket();
}

if (typeof module === "object") {
  module.exports = { AH_LINES, AH_TYPE_MS, AH_HOLD_MS, AH_WAIT_MS, MARKET_ICON, SCAN_TODO, MARKET_TICK_MS, market, loadMarket, takeStatus,
                     takeSnapshot, briefChanged, scanWhy, scanTodo, ahNotice, scanHtml, nextHtml, paintScan, tickScan,
                     wantPrice, ahLineHtml, ahBlockHtml, soldHtml, ahTipHtml, marketFinderHtml, marketHuntText, marketPaintHunt, marketNextLine, marketHuntStart,
                     marketHuntStop, marketHuntTick, marketTyped, marketEntered, askMarket, findLine, findRow, KEYS_OFF, ITEM_KEYS, keyKind, KEY_WORDS, OFF_KEYS,
                     itemKeyHtml, itemKeyClicked, farmForIt, gatherFor, questForIt, startCraftEpic, craftIt, buyItem, renderMarketFound, lookUp, openMarket, startMarket,
                     GIVER_KINDS, askGivers, giversBack, leaveGivers, giverZone, GIVER_ROWS, GIVERS_TABLE, giverRows, giverKey, GIVER_COLUMNS, giverRowAttrs, giversHtml, giverAt,
                     showGiver, farmGiver, giversClicked, giverLook, drawGiverHeat, chanceText,
                     UP_LINES, UP_ICON, UP_TAG, UP_WAYS, UP_SOURCES, UP_SOURCES_APART, upSource, upColoursShown, upTime, rareMark, dropChance, upWay, upLine, upHandText, upSlotName, upSlotHtml, upgradesHtml, askUpgrades, showSearch,
                     takeFinds, findsSeen, dealHeat, popFinds, showFinds, upGoTo, upPicked, dismissFind,
                     shownFinds, marketClicked, keyHas, marketHuntBusy, COUNTING_ICON, countingKeyHtml };
}
