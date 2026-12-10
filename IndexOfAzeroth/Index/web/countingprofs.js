// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
"use strict";

const CPF_W = wordsOf("page.counting.professions");
const cpfW = (key, fill) => fillWords(CPF_W[key], fill) ?? "";
const cpfHtml = (key, fill) => fillWords(esc(CPF_W[key] ?? ""), fill) ?? "";
const cpfCount = (key, n, fill) => (n === 1 && CPF_W[`${key}.one`] != null ? cpfW(`${key}.one`, fill) : cpfW(key, fill));
const CPF_PANEL = "cpf-profs";
const CPF_ICON = "trade_blacksmithing";
const CPF_TABLES = { easiest: ["easiest"], best: ["best"], heading: ["learn", "earner"] };
const cpf = { data: null, asked: null, kept: null, stamp: null, failed: false, prof: ckStored("prof") || null, rest: null };


function cpfLoad(force = false) {
  if (!cth.data) return;
  const asked = `house=${encodeURIComponent(cth.data.house || "")}${cpf.prof ? `&prof=${encodeURIComponent(cpf.prof)}` : ""}`;
  const kept = `hours=${keptOr("cc.sessionHours", 1)}`;
  if (!cthAsks(cpf, asked, force, kept)) return;
  getJson(`/api/counting/professions?${asked}&${kept}`, { key: "/api/counting/professions", force: true })?.then((d) => {
    if (!cthAnswered(cpf, asked, kept)) return;
    cpf.data = d;
    cpf.failed = false;
    renderCounting();
  }, () => { cpf.failed = true; renderCounting(); });
}


function cpfItem(d, key) {
  const it = d.items?.[String(key)] || {};
  return ckItemHtml({ key: String(key), name: it.n, q: it.q, icon: it.icon });
}
const cpfSpan = (hours) => esc(roughSpan(hours * 3600));
const cpfSpike = (r, d) => ccrSpikeMark(r.worth?.why, r.worth?.since, r.worth?.price, d.now);
function cpfWhy(r, d) {
  if (r.capBy === "time") {
    const span = wordCount("page.counting.professions.session.hours", d.hours, { n: d.hours });
    return cpfW(r.assumed ? "why.time.assumed" : "why.time", { span, crafts: num(r.crafts), secs: Math.round(r.cast * 10) / 10 });
  }
  if (r.capBy === "reagents") return cpfCount("why.reagents", r.crafts, { crafts: num(r.crafts) });
  return cpfCount("why.market", r.crafts, { n: num(r.market), span: roughSpan(d.hold[0] * d.hold[1] * 3600), crafts: num(r.crafts) });
}
const cpfSteps = (r) => (r.steps.length ? cpfCount("steps", r.steps.length, { n: r.steps.length }) : cpfW("steps.ready"));
const cpfToBuy = (r) => r.reagents.reduce((s, g) => s + (g.buy ? g.buy.price * (g.need - g.held) : 0), 0);

function cpfReagentsHtml(r, d) {
  const rows = r.reagents.map((g) => {
    const from = g.from.map((f) => esc(f.who ? cpfW("from.alt", { n: num(f.units), name: f.who }) : cpfW(`from.${f.where}`, { n: num(f.units) })));
    const short = g.need - g.held, buy = g.buy;
    if (short > 0 && buy) {
      from.push(cpfHtml(buy.way === "vendor" ? "missing.vendor" : "missing.auction", { n: num(short), coins: ckGold(buy.price * short) }));
      if (!buy.deep) from.push(esc(cpfW("missing.thin", { n: num(buy.units) })));
    }
    return `<li>${num(g.need)} × ${cpfItem(d, g.item)}<small class="cpf-from">${from.join("<br>")}</small></li>`;
  }).join("");
  return `<h5 class="cpf-sub">${esc(cpfW("reagents"))}</h5><ul class="cpf-reagents">${rows}</ul>`;
}

function cpfGoldHtml(r) {
  return `<p class="cpf-gold">${cpfHtml("per-hour", { coins: ckGold(r.perHour) })} <small>${cpfHtml("session-gold", { coins: ckGold(r.net) })}</small></p>`;
}

function cpfCraftHtml(r, d) {
  const sells = r.worth?.unit != null ? `<p class="cpf-line">${cpfHtml(r.worth.way === "vendor" ? "sells.vendor" : "sells", { coins: ckGold(r.worth.unit) })}</p>` : "";
  return `${cpfGoldHtml(r)}<p class="cpf-make">${esc(cpfW("make", { n: num(r.crafts * r.makes) }))} ${cpfItem(d, r.item)}${cpfSpike(r, d)}</p>
    <p class="cpf-line muted">${esc(cpfWhy(r, d))}</p><p class="cpf-steps${r.steps.length ? "" : " ready"}">${esc(cpfSteps(r))}</p>
    ${cpfReagentsHtml(r, d)}${sells}`;
}

function cpfRestKey(which) {
  const open = cpf.rest === which;
  return `<button type="button" class="key small" data-cpf-rest="${which}" aria-pressed="${open}" title="${esc(cpfW("rest.tip"))}">${
    esc(cpfW(open ? "rest.hide" : "rest"))}</button>`;
}

function cpfHeadingHtml(d) {
  const { learn, earner } = d.leads;
  const price = (r) => (r.cost == null ? esc(cpfW("learn.price.none"))
    : r.learn.how === "vendor" ? cpfHtml("learn.vendor", { pattern: esc(d.items?.[String(r.learn.pattern)]?.n || ""), coins: ckGold(r.cost) })
      : cpfHtml("learn.trainer", { coins: ckGold(r.cost) }));
  const learnHtml = learn ? `<p class="cpf-make">${cpfItem(d, learn.item)}</p>${cpfGoldHtml(learn)}<p class="cpf-line">${price(learn)} ${
    cpfHtml("learn.payback", { span: cpfSpan(learn.payback) })}</p>` : `<p class="cpf-line muted">${esc(cpfW("learn.none"))}</p>`;
  const earnerHtml = earner ? `<p class="cpf-make">${cpfItem(d, earner.item)}</p>${cpfGoldHtml(earner)}<p class="cpf-line">${
    esc(earner.short ? cpfW("earner.skill", { skill: earner.skill, rank: earner.skill - earner.short }) : cpfW("earner.now"))}</p>`
    : `<p class="cpf-line muted">${esc(cpfW("earner.none"))}</p>`;
  return `<h5 class="cpf-sub">${esc(cpfW("learn"))}</h5>${learnHtml}<h5 class="cpf-sub">${esc(cpfW("earner"))}</h5>${earnerHtml}`;
}

function cpfCardHtml(which, d) {
  const lead = which === "heading" ? (d.leads.learn || d.leads.earner) : d.leads[which];
  const body = which === "heading" ? cpfHeadingHtml(d) : lead ? cpfCraftHtml(lead, d) : `<p class="cpf-line muted">${esc(cpfW("lead.none"))}</p>`;
  return `<div class="cpf-card"><h4 class="cpf-head" title="${esc(cpfW(`lead.${which}.tip`))}">${esc(cpfW(`lead.${which}`))}</h4>${body}${
    lead ? cpfRestKey(which) : ""}</div>`;
}

function cpfTableHtml(which, d) {
  const rows = d.tables[which] || [];
  if (!rows.length) return "";
  const cap = (r) => `<small class="ctm-under">${esc(cpfW(`cap.${r.capBy}${r.capBy === "time" && r.assumed ? ".assumed" : ""}`))}</small>`;
  const cols = [
    { key: "recipe", label: cpfW("col.recipe"), value: (r) => r.name.toLowerCase(), cell: (r) => `${cpfItem(d, r.item)}${cpfSpike(r, d)}` },
    { key: "prof", label: cpfW("col.prof"), value: (r) => r.profession, cell: (r) => esc(r.profession) },
    { key: "hour", label: cpfW("col.hour"), num: true, value: (r) => r.perHour, cell: (r) => ckGold(r.perHour) },
    { key: "session", label: cpfW("col.session"), num: true, value: (r) => r.net, cell: (r) => ckGold(r.net) },
    { key: "crafts", label: cpfW("col.crafts"), tip: cpfW("col.crafts.tip"), num: true, value: (r) => r.crafts, cell: (r) => `${num(r.crafts)}${cap(r)}` },
    { key: "steps", label: cpfW("col.steps"), tip: cpfW("col.steps.tip"), num: true, value: (r) => r.steps.length, cell: (r) => esc(cpfSteps(r)) },
    { key: "buy", label: cpfW("col.missing"), tip: cpfW("col.missing.tip"), num: true, value: cpfToBuy,
      cell: (r) => (cpfToBuy(r) ? ckGold(cpfToBuy(r)) : `<span class="muted">${esc(cpfW("cell.none"))}</span>`) },
  ];
  if (which === "learn" || which === "earner") {
    cols.push({ key: "cost", label: cpfW("col.cost"), num: true, value: (r) => r.cost, cell: (r) => (r.cost == null ? "" : ckGold(r.cost)) });
    cols.push(which === "learn" ? { key: "payback", label: cpfW("col.payback"), num: true, value: (r) => r.payback, cell: (r) => cpfSpan(r.payback) }
      : { key: "skill", label: cpfW("col.skill"), num: true, value: (r) => r.skill, cell: (r) => num(r.skill) });
  }
  return `<h4 class="cth-sub">${esc(cpfW(`table.${which}`))}</h4><div class="ctm-table">${ckTable({ id: `cpf-${which}`, columns: cols, rows, key: (r) => r.spell, sort: null })}</div>`;
}

function cpfReadyHtml(d) {
  const rows = d.ready.map((r) => `<li>${cpfItem(d, r.item)} ${cpfHtml("ready.row", { coins: ckGold(r.net), span: cpfSpan(r.cooldown / 3600) })}</li>`).join("");
  const body = rows ? `<ul class="cpf-ready">${rows}</ul><p class="cpf-line muted">${esc(cpfW("ready.when"))}</p>` : `<p class="cpf-line muted">${esc(cpfW("ready.none"))}</p>`;
  return `<h4 class="cth-sub" title="${esc(cpfW("ready.tip"))}">${esc(cpfW("ready"))}</h4>${body}`;
}

function cpfPickerHtml(d) {
  const key = (name, label, on, tip, off) => `<button type="button" class="key small" data-cpf-prof="${esc(name)}" aria-pressed="${on}"${
    off ? " disabled" : ""} title="${esc(tip)}">${esc(label)}</button>`;
  const keys = d.profs.map((p) => key(p.name, `${p.name} ${p.rank}/${p.max}`, cpf.prof === p.name,
    p.kind === "gather" ? cpfW("gather.tip") : cpfW("prof.tip", { prof: p.name }), p.kind === "gather"));
  return `<div class="cth-row cpf-picker">${key("", cpfW("all"), !cpf.prof, cpfW("all.tip"), false)}${keys.join("")}</div>`;
}


function cpfPanelHtml() {
  cpfLoad();
  const d = cpf.data;
  let body;
  if (!d) body = `<p class="muted">${esc(cpf.failed ? cthW("failed") : cpfW("loading"))}</p>`;
  else if (!d.playing) body = `<p class="cth-empty">${esc(cpfW("nobody"))}</p>`;
  else if (!d.made) body = `<p class="cth-empty">${esc(cpfW("none"))}</p>`;
  else if (!d.profs.some((p) => p.kind === "craft")) body = `${cpfPickerHtml(d)}<p class="cth-empty">${esc(cpfW("no-profs", { name: d.playing }))}</p>`;
  else {
    const unread = d.profs.filter((p) => p.kind === "craft" && !p.read && (!cpf.prof || cpf.prof === p.name))
      .map((p) => `<p class="cpf-line">${esc(cpfW("unread", { prof: p.name }))}</p>`).join("");
    const names = d.unpriced.map((u) => u.name).join(", ");
    const unpriced = d.unpriced.length ? `<p class="cpf-line muted">${esc(cpfCount("unpriced", d.unpriced.length, { n: d.unpriced.length, names }))}</p>` : "";
    const open = cpf.rest ? (CPF_TABLES[cpf.rest] || []).map((t) => cpfTableHtml(t, d)).join("") : "";
    body = `${cpfPickerHtml(d)}<p class="cpf-line muted">${esc(cpfW("session", { span: wordCount("page.counting.professions.session.hours", d.hours, { n: d.hours }) }))}</p>${unread}
      <div class="cpf-cards">${Object.keys(CPF_TABLES).map((w) => cpfCardHtml(w, d)).join("")}</div>${open}${cpfReadyHtml(d)}${unpriced}`;
  }
  return ckPanelHtml({ id: CPF_PANEL, icon: CPF_ICON, title: cpfW("title"), views: [], view: null, extra: helpButton("professions"), body });
}

function cpfClick(e) {
  const prof = e.target.closest?.("button[data-cpf-prof]"), rest = e.target.closest?.("button[data-cpf-rest]");
  if (prof) {
    cpf.prof = prof.dataset.cpfProf || null;
    ckStore("prof", cpf.prof || "");
    cpf.rest = null;
    cpfLoad();
    renderCounting();
    return true;
  }
  if (rest) {
    cpf.rest = cpf.rest === rest.dataset.cpfRest ? null : rest.dataset.cpfRest;
    renderCounting();
    return true;
  }
  return false;
}
