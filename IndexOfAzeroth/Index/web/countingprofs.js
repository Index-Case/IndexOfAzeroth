// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
"use strict";

const CPF_W = wordsOf("page.counting.professions");
const cpfW = (key, fill) => fillWords(CPF_W[key], fill) ?? "";
const cpfHtml = (key, fill) => fillWords(esc(CPF_W[key] ?? ""), fill) ?? "";
const cpfCount = (key, n, fill) => (n === 1 && CPF_W[`${key}.one`] != null ? cpfW(`${key}.one`, fill) : cpfW(key, fill));
const CPF_PANEL = "cpf-profs";
const CPF_ICON = "trade_blacksmithing";
const CPF_TABLES = { easiest: ["easiest"], best: ["best"], heading: ["learn", "earner"] };
const CPF_WHY_NONE = ["loss", "floor", "gold", "thin", "price", "steps", "unsure", "cast", "far", "nospot", "trips"];
const cpfVerb = (prof) => CPF_W[`verb.${String(prof).toLowerCase()}`] ?? CPF_W.verb;
const cpfDoing = (prof) => CPF_W[`doing.${String(prof).toLowerCase()}`] ?? CPF_W.doing;
const cpf = { data: null, asked: null, kept: null, stamp: null, failed: false, prof: ckStored("prof") || null,
  effort: ckStored("effort") || null, rest: null };


function cpfLoad(force = false) {
  if (!cth.data) return;
  const asked = `house=${encodeURIComponent(cth.data.house || "")}${cpf.prof ? `&prof=${encodeURIComponent(cpf.prof)}` : ""}${
    cpf.effort ? `&effort=${encodeURIComponent(cpf.effort)}` : ""}`;
  const kept = `hours=${keptOr("cc.sessionHours", 1)}`;
  if (!cthAsks(cpf, asked, force, kept)) return;
  clearTimeout(cpf.again);
  const again = () => {
    if (cthAnswered(cpf, asked, kept)) cpf.again = setTimeout(() => { if (cth.open) cpfLoad(true); else cpf.asked = null; }, CCR_AGAIN_MS);
  };
  getJson(`/api/counting/professions?${asked}&${kept}`, { key: "/api/counting/professions", force: true })?.then((d) => {
    if (!cthAnswered(cpf, asked, kept)) return;
    cpf.data = d;
    cpf.failed = false;
    if (d.working) again();
    renderCounting();
  }, () => { cpf.failed = true; again(); renderCounting(); });
}


function cpfItem(d, key) {
  const it = d.items?.[String(key)] || {};
  return ckItemHtml({ key: String(key), name: it.n, q: it.q, icon: it.icon });
}
const cpfSpan = (hours) => esc(roughSpan(hours * 3600));
const cpfLine = (html, cls = "") => `<p class="cpf-line${cls}">${html}</p>`;
const cpfSpike = (r, d) => ccrSpikeMark(r.sale?.why === "raised" ? "spike" : r.sale?.why, r.sale?.since, r.sale?.price, d.now);
function cpfWhy(r) {
  if (r.kind === "gather") return cpfW(`why.gather.${r.capBy}`, { minutes: num(Math.round(r.minutes)), doing: cpfDoing(r.profession) });
  const fill = { crafts: num(r.crafts), n: num(r.made), secs: Math.round(r.cast * 10) / 10, minutes: num(Math.round(r.crafts * r.cast / 60) || 1) };
  return cpfCount(`why.${r.capBy}`, r.crafts, fill);
}
const cpfSteps = (r) => (r.steps.length ? cpfCount("steps", r.steps.length, { n: r.steps.length }) : cpfW("steps.ready"));
const cpfSellsIn = (r) => {
  const of = r.kind === "gather" ? "sells.gather" : "sells";
  return r.sale?.days == null ? "" : r.sale.days * 24 < 1 ? cpfW(`${of}.hour`) : cpfW(`${of}.in`, { span: roughSpan(r.sale.days * 86400) });
};
const cpfSellsCell = (r) => (r.sale?.days == null ? "" : r.sale.days * 24 < 1 ? cpfW("cell.hour") : roughSpan(r.sale.days * 86400));

function cpfReagentsHtml(r, d) {
  const doing = cpfDoing(r.gather?.profession);
  const rows = r.reagents.map((g) => {
    const from = g.from.map((f) => esc(f.who ? cpfW("from.alt", { n: num(f.units), name: f.who }) : cpfW(`from.${f.where}`, { n: num(f.units), doing })));
    const short = g.need - g.held, buy = g.buy;
    if (short > 0 && buy) {
      from.push(cpfHtml(buy.way === "vendor" ? "missing.vendor" : "missing.auction", { n: num(buy.units ?? short), coins: ckGold(buy.cost ?? buy.price * short) }));
      if (g.spare > 0) from.push(esc(cpfW("missing.spare", { n: num(g.spare) })));
    }
    return `<li>${num(g.need)} × ${cpfItem(d, g.item)}<small class="cpf-from">${from.join("<br>")}</small></li>`;
  }).join("");
  return `<h5 class="cpf-sub">${esc(cpfW("reagents"))}</h5><ul class="cpf-reagents">${rows}</ul>`;
}

const cpfMinuteHtml = (r) => (r.perMinute == null ? "" : cpfLine(cpfHtml("minute", { coins: ckGold(r.perMinute), minutes: num(Math.round(r.jobMinutes)) })));

function cpfGainHtml(r) {
  const sells = cpfSellsIn(r);
  return `<p class="cpf-gold">${cpfHtml("gain", { coins: ckGold(r.net) })}${sells ? ` <small>${esc(sells)}</small>` : ""}</p>`;
}

function cpfUpHtml(r, d) {
  const s = r.sale;
  if (!s?.why || s.cheapest == null) return "";
  return cpfLine(cpfHtml(`up.${s.why}`, { span: s.since ? esc(roughSpan(d.now - s.since)) : "", now: ckGold(s.cheapest), before: ckGold(s.price),
    coins: ckGold(r.made * s.cheapest * (1 - d.cut)) }));
}

function cpfCraftHtml(r, d) {
  const s = r.sale || {};
  const cost = (r.spend ? cpfHtml("cost.buy", { coins: ckGold(r.spend) }) : "") + (r.spend && r.heldGold ? " " : "")
    + (r.heldGold ? cpfHtml("cost.held", { coins: ckGold(r.heldGold) }) : "");
  const back = s.way === "vendor" ? cpfHtml("back.vendor", { coins: ckGold(r.back), n: num(r.made) })
    : cpfHtml("back", { n: num(r.made), each: ckGold(s.price), coins: ckGold(r.back) });
  const bad = r.bad > 0 ? cpfHtml("risk.bad.gain", { coins: ckGold(r.bad) }) : cpfHtml("risk.bad.loss", { coins: ckGold(-r.bad) });
  const risk = s.way === "vendor" ? "" : `${cpfHtml("risk", { n: num(s.post), span: esc(roughSpan(s.hold[0] * s.hold[1] * 3600)), p: Math.round(s.sells * 100) })} ${bad}${
    s.word ? ` ${esc(cpfW(`word.${s.word}`))}` : ""}`;
  return `<p class="cpf-make">${esc(cpfW("make", { n: num(r.made) }))} ${cpfItem(d, r.item)}${cpfSpike(r, d)}</p>${cpfGainHtml(r)}
    ${cpfMinuteHtml(r)}${cost ? cpfLine(cost) : ""}${cpfLine(back)}${risk ? cpfLine(risk) : ""}${cpfUpHtml(r, d)}${cpfLine(esc(cpfWhy(r)), " muted")}
    <p class="cpf-steps${r.steps.length ? "" : " ready"}">${esc(cpfSteps(r))}</p>${cpfReagentsHtml(r, d)}`;
}

function cpfChainHtml(r, d) {
  const g = r.gather, s = g.spot;
  const where = cpfW("chain.gather", { verb: cpfVerb(g.profession), names: s.names.join(", "), zone: s.zone || "", minutes: num(Math.round(g.minutes)) });
  const sells = cpfSellsIn(r);
  return `<p class="cpf-make">${esc(cpfW("make", { n: num(r.made) }))} ${cpfItem(d, r.item)}${cpfSpike(r, d)}</p>
    <p class="cpf-gold">${cpfHtml("chain.gain", { coins: ckGold(r.net), doing: esc(cpfDoing(g.profession)) })}${sells ? ` <small>${esc(sells)}</small>` : ""}</p>
    ${cpfMinuteHtml(r)}${cpfLine(esc([where, cpfTripLine(s)].filter(Boolean).join(" ")))}${cpfYieldsHtml(g, d)}
    ${cpfLine(cpfHtml("chain.adds", { coins: ckGold(g.net), n: num(r.made), item: cpfItem(d, r.item), more: ckGold(r.net - g.net) }))}
    ${cpfLine(esc(cpfWhy(r)), " muted")}${cpfLine(esc(cpfW("gather.model")), " muted")}
    <p class="cpf-steps${r.steps.length ? "" : " ready"}">${esc(cpfSteps(r))}</p>${cpfReagentsHtml(r, d)}`;
}

const cpfTripMinutes = (secs) => Math.max(1, Math.round(secs / 60));

const cpfTripLine = (s) => (s.trip == null ? "" : s.trip <= 60 ? cpfW("gather.trip.here")
  : cpfCount("gather.trip", cpfTripMinutes(s.trip), { n: cpfTripMinutes(s.trip) }));

function cpfWhereLine(r) {
  const s = r.spot;
  return [cpfW("gather.where", { verb: cpfVerb(r.profession), names: s.names.join(", "), zone: s.zone || "" }), cpfTripLine(s)].filter(Boolean).join(" ");
}

function cpfYieldsHtml(r, d) {
  const verb = esc(cpfVerb(r.profession));
  const lines = r.yields.map((y) => {
    const s = y.sale || {}, fill = { verb, n: num(y.made), item: cpfItem(d, y.item) };
    if (y.gold == null) return cpfLine(cpfHtml("gather.each.none", fill));
    if (s.way === "vendor") return cpfLine(cpfHtml("gather.each.vendor", { ...fill, coins: ckGold(y.gold) }));
    if (y.takes < y.made) {
      return cpfLine(cpfHtml("gather.each.takes", { ...fill, takes: num(y.takes), each: ckGold(s.price), coins: ckGold(y.gold),
        span: esc(roughSpan(s.hold[0] * s.hold[1] * 3600)) }));
    }
    return cpfLine(cpfHtml("gather.each", { ...fill, each: ckGold(s.price), coins: ckGold(y.gold) }));
  }).join("");
  const hourly = r.yields.filter((y) => y.gold != null).map((y) => cpfHtml("gather.hour.item", { n: num(Math.round(y.perHour)), item: cpfItem(d, y.item) }));
  const hour = r.hour?.gold == null || !hourly.length ? "" : cpfLine(cpfHtml("gather.hour", { list: andList(hourly), coins: ckGold(r.hour.gold) }));
  return lines + hour;
}

function cpfGatherHtml(r, d) {
  const s = r.sale || {};
  const bad = r.bad > 0 ? cpfHtml("risk.bad.gain", { coins: ckGold(r.bad) }) : "";
  const risk = s.way !== "house" ? "" : `${cpfHtml("risk", { n: num(s.post), span: esc(roughSpan(s.hold[0] * s.hold[1] * 3600)), p: Math.round(s.sells * 100) })} ${bad}${
    s.word ? ` ${esc(cpfW(`word.${s.word}`))}` : ""}`;
  const sells = cpfSellsIn(r);
  return `<p class="cpf-make">${esc(cpfW("gather", { verb: cpfVerb(r.profession), n: num(r.made) }))} ${cpfItem(d, r.item)}${cpfSpike(r, d)}</p>
    <p class="cpf-gold">${cpfHtml("gain.gather", { coins: ckGold(r.net), minutes: num(Math.round(r.minutes)), doing: esc(cpfDoing(r.profession)) })}${sells ? ` <small>${esc(sells)}</small>` : ""}</p>
    ${cpfMinuteHtml(r)}${cpfLine(esc(cpfWhereLine(r)))}${cpfYieldsHtml(r, d)}${risk ? cpfLine(risk) : ""}${cpfUpHtml(r, d)}${cpfLine(esc(cpfWhy(r)), " muted")}
    ${cpfLine(esc(cpfW("gather.model")), " muted")}<p class="cpf-steps${r.steps.length ? "" : " ready"}">${esc(cpfSteps(r))}</p>`;
}

function cpfNoneHtml(why, d) {
  const said = [cpfW(why?.gathers && !why?.known ? "lead.none.gather" : why?.gathers ? "lead.none.both" : "lead.none")];
  if (why?.known) said.push(cpfCount("lead.none.known", why.known, { n: num(why.known) }));
  if (why?.gathers) said.push(cpfCount("lead.none.gathers", why.gathers, { n: num(why.gathers) }));
  if (why?.known || why?.gathers) {
    for (const k of CPF_WHY_NONE) if (why[k]) said.push(cpfCount(`lead.none.${k}`, why[k], { n: num(why[k]), floor: moneyText(d.floor ?? 0) }));
  }
  return cpfLine(esc(said.join(" ")), " muted");
}

function cpfRestKey(which) {
  const open = cpf.rest === which;
  return `<button type="button" class="key small" data-cpf-rest="${which}" aria-pressed="${open}" title="${esc(cpfW("rest.tip"))}">${
    esc(cpfW(open ? "rest.hide" : "rest"))}</button>`;
}

function cpfLearnLine(r, d) {
  if (r.learnCost == null) return esc(cpfW("learn.price.none"));
  return r.learn.how === "vendor" ? cpfHtml("learn.vendor", { pattern: esc(d.items?.[String(r.learn.pattern)]?.n || ""), coins: ckGold(r.learnCost) })
    : cpfHtml("learn.trainer", { coins: ckGold(r.learnCost) });
}

function cpfTrainLine(r) {
  const t = r.train;
  if (!t) return "";
  const fill = { name: esc(t.name), rank: num(t.skill ?? 0), prof: esc(r.profession) };
  return cpfLine(t.cost != null ? cpfHtml("earner.train.cost", { ...fill, coins: ckGold(t.cost) }) : cpfHtml("earner.train", fill));
}

function cpfHeadingHtml(d) {
  const { learn, earner } = d.leads;
  const made = (r) => (r.kind === "gather" ? `<p class="cpf-make">${esc(cpfW("gather", { verb: cpfVerb(r.profession), n: num(r.made) }))} ${cpfItem(d, r.item)}</p><p class="cpf-gold">${
    cpfHtml("gain.gather", { coins: ckGold(r.net), minutes: num(Math.round(r.minutes)), doing: esc(cpfDoing(r.profession)) })}</p>${cpfMinuteHtml(r)}${cpfLine(esc(cpfWhereLine(r)))}`
    : `<p class="cpf-make">${esc(cpfW("make", { n: num(r.made) }))} ${cpfItem(d, r.item)}${cpfSpike(r, d)}</p>${cpfGainHtml(r)}${cpfMinuteHtml(r)}`);
  const learnHtml = learn ? `${made(learn)}${cpfLine(`${cpfLearnLine(learn, d)} ${esc(cpfCount("learn.batches", learn.batches, { n: num(learn.batches) }))}`)}`
    : cpfLine(esc(cpfW("learn.none")), " muted");
  const skill = (r) => (r.kind === "gather" ? cpfW("earner.gather.skill", { skill: r.skill, rank: r.skill - r.short })
    : r.short ? cpfW("earner.skill", { skill: r.skill, rank: r.skill - r.short }) : cpfW("earner.now"));
  const earnerHtml = earner ? `${made(earner)}${cpfLine(esc(skill(earner)))}${cpfTrainLine(earner)}${earner.kind === "gather" ? "" : cpfLine(cpfLearnLine(earner, d))}`
    : cpfLine(esc(cpfW("earner.none")), " muted");
  return `<h5 class="cpf-sub">${esc(cpfW("learn"))}</h5>${learnHtml}<h5 class="cpf-sub">${esc(cpfW("earner"))}</h5>${earnerHtml}`;
}

function cpfCardHtml(which, d) {
  const lead = which === "heading" ? (d.leads.learn || d.leads.earner) : d.leads[which];
  const body = which === "heading" ? cpfHeadingHtml(d) : !lead ? cpfNoneHtml(d.none?.[which], d)
    : lead.kind === "gather" ? cpfGatherHtml(lead, d) : lead.kind === "chain" ? cpfChainHtml(lead, d) : cpfCraftHtml(lead, d);
  const tip = cpfW(`lead.${which}.tip`, { floor: moneyText(d.floor ?? 0), step: num(d.stepMinutes ?? 0) });
  return `<div class="cpf-card"><h4 class="cpf-head" title="${esc(tip)}">${esc(cpfW(`lead.${which}`))}</h4>${body}${
    lead ? cpfRestKey(which) : ""}</div>`;
}

function cpfTableHtml(which, d) {
  const rows = d.tables[which] || [];
  if (!rows.length) return "";
  const cap = (r) => `<small class="ctm-under">${esc(cpfW(r.kind === "gather" ? `cap.gather.${r.capBy}` : `cap.${r.capBy}`))}</small>`;
  const cols = [
    { key: "recipe", label: cpfW("col.recipe"), value: (r) => (r.name || d.items?.[String(r.item)]?.n || "").toLowerCase(),
      cell: (r) => `${cpfItem(d, r.item)}${cpfSpike(r, d)}` },
    { key: "prof", label: cpfW("col.prof"), value: (r) => r.profession,
      cell: (r) => esc(r.kind === "chain" ? `${r.gather.profession}, ${r.profession}` : r.profession) },
    { key: "gain", label: cpfW("col.gain"), tip: cpfW("col.gain.tip"), num: true, value: (r) => r.net, cell: (r) => ckGold(r.net) },
    { key: "minute", label: cpfW("col.minute"), tip: cpfW("col.minute.tip"), num: true, value: (r) => r.perMinute ?? 0,
      cell: (r) => (r.perMinute == null ? "" : ckGold(r.perMinute)) },
    { key: "crafts", label: cpfW("col.crafts"), tip: cpfW("col.crafts.tip"), num: true, value: (r) => (r.kind === "gather" ? r.made : r.crafts),
      cell: (r) => (r.kind === "gather" ? `${esc(cpfW("gather", { verb: cpfVerb(r.profession), n: num(r.made) }))}${cap(r)}`
        : r.kind === "chain" ? `${esc(cpfW("gather", { verb: cpfVerb(r.gather.profession), n: num(r.gather.made) }))}, ${esc(cpfW("cell.chain", { n: num(r.crafts) }))}${cap(r)}`
          : `${num(r.crafts)}${cap(r)}`) },
    { key: "where", label: cpfW("col.where"), tip: cpfW("col.where.tip"), value: (r) => r.spot?.zone || "", cell: (r) => esc(r.spot?.zone || "") },
    { key: "trip", label: cpfW("col.trip"), tip: cpfW("col.trip.tip"), num: true, value: (r) => r.spot?.trip ?? -1,
      cell: (r) => (r.spot?.trip == null ? "" : esc(cpfW("cell.trip", { n: cpfTripMinutes(r.spot.trip) }))) },
    { key: "sells", label: cpfW("col.sells"), num: true, value: (r) => r.sale?.days ?? 0, cell: (r) => esc(cpfSellsCell(r)) },
    { key: "chance", label: cpfW("col.chance"), tip: cpfW("col.chance.tip"), num: true, value: (r) => r.sale?.sells ?? 1,
      cell: (r) => (r.sale?.sells == null ? "" : String(Math.round(r.sale.sells * 100))) },
    { key: "steps", label: cpfW("col.steps"), tip: cpfW("col.steps.tip"), num: true, value: (r) => r.steps.length, cell: (r) => esc(cpfSteps(r)) },
    { key: "buy", label: cpfW("col.missing"), tip: cpfW("col.missing.tip"), num: true, value: (r) => r.spend,
      cell: (r) => (r.spend ? ckGold(r.spend) : `<span class="muted">${esc(cpfW("cell.none"))}</span>`) },
  ];
  if (which === "learn" || which === "earner") {
    cols.push({ key: "cost", label: cpfW("col.cost"), num: true, value: (r) => r.learnCost, cell: (r) => (r.learnCost == null ? "" : ckGold(r.learnCost)) });
    cols.push(which === "learn" ? { key: "batches", label: cpfW("col.batches"), num: true, value: (r) => r.batches,
      cell: (r) => esc(cpfCount("cell.batches", r.batches, { n: num(r.batches) })) }
      : { key: "skill", label: cpfW("col.skill"), num: true, value: (r) => r.skill, cell: (r) => num(r.skill) });
  }
  return `<h4 class="cth-sub">${esc(cpfW(`table.${which}`))}</h4><div class="ctm-table">${ckTable({ id: `cpf-${which}`, columns: cols, rows, key: (r) => r.key, sort: null })}</div>`;
}

function cpfReadyHtml(d) {
  const rows = d.ready.map((r) => `<li>${cpfItem(d, r.item)} ${cpfHtml("ready.row", { coins: ckGold(r.net), span: cpfSpan(r.cooldown / 3600) })}</li>`).join("");
  const body = rows ? `<ul class="cpf-ready">${rows}</ul>${cpfLine(esc(cpfW("ready.when")), " muted")}` : cpfLine(esc(cpfW("ready.none")), " muted");
  return `<h4 class="cth-sub" title="${esc(cpfW("ready.tip"))}">${esc(cpfW("ready"))}</h4>${body}`;
}

function cpfPickerHtml(d) {
  const key = (name, label, on, tip) => `<button type="button" class="key small" data-cpf-prof="${esc(name)}" aria-pressed="${on}" title="${
    esc(tip)}">${esc(label)}</button>`;
  const keys = d.profs.map((p) => key(p.name, `${p.name} ${p.rank}/${p.max}`, cpf.prof === p.name,
    p.why ? cpfW(`gather.why.${p.why}`, { prof: p.name }) : cpfW(p.kind === "gather" ? "gather.tip" : "prof.tip", { prof: p.name })));
  return `<div class="cth-row cpf-picker">${key("", cpfW("all"), !cpf.prof, cpfW("all.tip"))}${keys.join("")}</div>`;
}

function cpfEffortHtml(d) {
  const keys = d.efforts.map((e) => `<button type="button" class="key small" data-cpf-effort="${esc(e)}" aria-pressed="${d.effort === e}" title="${
    esc(cpfW(`effort.${e}.tip`))}">${esc(cpfW(`effort.${e}`))}</button>`).join("");
  const best = d.sizes.best, coins = d.budget == null ? "" : ckGold(d.budget);
  const says = d.budget == null ? esc(cpfW("effort.gold.none"))
    : cpfHtml(`effort.says.${d.effort}`, { n: num(d.sizes.easiest.crafts), crafts: num(best.crafts ?? 0), minutes: num(Math.round(best.minutes)), coins,
      span: esc(wordCount("page.counting.professions.session.hours", d.hours, { n: d.hours })) });
  const gathering = d.profs.some((p) => p.kind === "gather" && !p.why && (!cpf.prof || cpf.prof === p.name));
  const trip = (size) => (size.trip == null ? cpfW("effort.gather.anywhere") : cpfW("effort.gather.near", { span: roughSpan(size.trip) }));
  const gather = !gathering ? "" : ` ${esc(cpfW("effort.gather", { n: num(Math.round(d.sizes.easiest.gather)), near: trip(d.sizes.easiest),
    minutes: num(Math.round(d.sizes.best.gather)), far: trip(d.sizes.best) }))}${d.here ? "" : ` ${esc(cpfW("here.none"))}`}`;
  return `<div class="cth-row cpf-picker">${keys}</div>${cpfLine(`${says}${gather} ${esc(cpfW("alone"))}`, " muted")}`;
}


function cpfPanelHtml() {
  cpfLoad();
  const d = cpf.data;
  let body;
  if (!d) body = `<p class="muted">${esc(cpf.failed ? cthW("failed") : cpfW("loading"))}</p>`;
  else if (!d.playing) body = `<p class="cth-empty">${esc(cpfW("nobody"))}</p>`;
  else if (!d.made && d.working) body = `<p class="cth-empty">${esc(cpfW("working"))}</p>`;
  else if (!d.made) body = `<p class="cth-empty">${esc(cpfW("none"))}</p>`;
  else if (!d.profs.length) body = `<p class="cth-empty">${esc(cpfW("no-profs", { name: d.playing }))}</p>`;
  else {
    const unread = d.profs.filter((p) => p.kind === "craft" && !p.read && (!cpf.prof || cpf.prof === p.name))
      .map((p) => cpfLine(esc(cpfW("unread", { prof: p.name })))).join("")
      + d.profs.filter((p) => p.why && (!cpf.prof || cpf.prof === p.name)).map((p) => cpfLine(esc(cpfW(`gather.why.${p.why}`, { prof: p.name })), " muted")).join("");
    const left = (key, list) => (list.length ? cpfLine(esc(cpfCount(key, list.length, { n: list.length, names: list.map((u) => u.name).join(", ") })), " muted") : "");
    const open = cpf.rest ? (CPF_TABLES[cpf.rest] || []).map((t) => cpfTableHtml(t, d)).join("") : "";
    body = `${cpfPickerHtml(d)}${cpfEffortHtml(d)}${unread}
      <div class="cpf-cards">${Object.keys(CPF_TABLES).map((w) => cpfCardHtml(w, d)).join("")}</div>${open}${cpfReadyHtml(d)}${
      left("unpriced", d.unpriced)}${left("nocast", d.nocast)}`;
  }
  return ckPanelHtml({ id: CPF_PANEL, icon: CPF_ICON, title: cpfW("title"), views: [], view: null, extra: helpButton("professions"), body });
}

function cpfClick(e) {
  const prof = e.target.closest?.("button[data-cpf-prof]"), rest = e.target.closest?.("button[data-cpf-rest]");
  const effort = e.target.closest?.("button[data-cpf-effort]");
  if (prof || effort) {
    if (prof) {
      cpf.prof = prof.dataset.cpfProf || null;
      ckStore("prof", cpf.prof || "");
    } else {
      cpf.effort = effort.dataset.cpfEffort;
      ckStore("effort", cpf.effort);
    }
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
