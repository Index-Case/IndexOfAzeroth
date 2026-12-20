// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
"use strict";

const rotation = { key: "", data: null, error: false, index: 0, habit: 0, event: 0, anchor: null, pair: null };
const rrW = (key, values) => esc(mtW("rotation." + key, values));
const rrCasts = f => f.events.filter(e => !["late", "interrupt"].includes(e[2]));
const rrTime = n => Number(n).toFixed(1);
const rrOpen = f => rrCasts(f)[0]?.[1];
const rrFight = f => rrW("picked", { name: f.name || mtW("list.target.unknown"), date: pvWhen(f.t), duration: rrTime(f.len) });
const rrButton = (key, label, active = false) => `<button class="key small" data-review="${key}" aria-pressed="${active}">${label}</button>`;

function rrIcon(spell) {
  const icon = mt.icons[spell];
  return icon && !/^(temp|inv_misc_questionmark)$/i.test(icon) ? mtIcon(icon) : "";
}
const rrHoverKey = (spell,role="",key="") => esc(`rrspell:${encodeURIComponent(spell)}:${role}:${key}`);
const rrSkill = spell => `<span class="rr-skill" data-hover="${rrHoverKey(spell)}">${rrIcon(spell)}${esc(spell)}</span>`;

window.HOVERS = window.HOVERS || {};
HOVERS["rrspell:"] = (pinned, name) => {
  const [,encoded,role,key]=name.split(":");
  const spell=decodeURIComponent(encoded);
  const d=rotation.data?.guide ? rotation.data : rotation.saved?.overview;
  const id=d?.spellIds?.[spell];
  const head=spellTipHtml(id ? playerSpellTip(id) : null) || `<b class="q">${esc(spell)}</b>`;
  const use=key ? `<div class="sp-line sp-first"><b>${rrW("role."+role)}</b> &middot; ${rrW("step."+key)}</div>` : "";
  return `<div class="sp-tip">${head}${use}</div>`;
};

function rrEvidence(n) {
  const grade = n < 5 ? "few" : n < 15 ? "early" : n < 40 ? "growing" : "strong";
  return `<div class="rr-evidence"><meter min="0" max="40" value="${Math.min(n,40)}"></meter>
    <span>${rrW("evidence."+grade)} &middot; ${rrW("evidence.n",{n})}</span></div>`;
}

function rrFinding(m, i) {
  const [kind,spell,examples,total,old,recent,half]=m;
  const n=examples.length, change=half ? Math.round((old-recent)*100/half) : 0;
  const trend=half<5 ? rrW("insufficient") : rrW(Math.abs(change)<5?"steady":change>0?"better":"worse",
    {before:old,after:recent,count:half});
  return `<article class="rr-finding"><h4>${rrSkill(spell)}</h4>
    <strong>${rrW("issue."+kind,{n,total})}</strong>
    <p>${rrW(n?"fix."+kind:"maintain."+kind,{spell})}</p>
    <p class="rr-rate ${half>=5 && change>=5?"rr-good":""}">${trend}</p>
    ${rrEvidence(total)}
    ${n?rrButton("examples"+i,rrW("examples",{n})): ""}</article>`;
}

function rrDiagram(d) {
  const [mode,steps]=d.guide[rotation.mode];
  const columns=new Map(), reacts=[];
  for(const [phase,role,spell,key] of steps) {
    const card=`<div class="rr-choice" data-role="${esc(role)}" data-hover="${rrHoverKey(spell,role,key)}" tabindex="0">
      <small>${rrW("role."+role)}</small>
      <span class="rr-skill">${rrIcon(spell)}${esc(spell)}</span>
      <span class="rr-when">${rrW("step."+key)}</span></div>`;
    if(phase==="react") reacts.push(card);
    else {
      if(!columns.has(phase)) columns.set(phase,[]);
      columns.get(phase).push(card);
    }
  }
  const main=[...columns].map(([phase,cards],i)=>`<div class="rr-phase">
    <strong><b>${i+1}</b>${rrW("stage."+phase)}</strong>${cards.join("")}</div>`).join("");
  return `<section class="rr-guide"><h3>${rrW("guide")}</h3>
    <div class="rr-modes">${d.guide.map(([key],i)=>rrButton("mode"+i,rrW("mode."+key),i===rotation.mode)).join("")}</div>
    ${main?`<p>${rrW("path.help")}</p><div tabindex="0" role="region" aria-label="${rrW("mode."+mode)}" class="rr-path" data-mode="${mode}">${main}</div>`:""}
    ${reacts.length?`<p><strong>${rrW("stage.react")}</strong> &middot; ${rrW("reaction")}</p>
      <div tabindex="0" role="region" aria-label="${rrW("stage.react")}" class="rr-react" data-mode="${mode}">${reacts.join("")}</div>`:""}
    ${steps.length?"":`<p>${rrW("partial")}</p>`}</section>`;
}

function rrRecords(d) {
  const skill=d.skills[rotation.skill], example=d.metrics[rotation.examples];
  const ids=(example?example[2]:skill?skill[1]:d.fights.map((_,i)=>i));
  const page=rotation.page, offset=page*12, shown=ids.slice().reverse().slice(offset,offset+12);
  return `<section class="rr-records"><h3>${rrW("details")}</h3>
    <div class="rr-modes">${rrButton("every",rrW("every"),!skill&&!example)}
    <label>${rrW("ability")} <select id="rr-ability"><option value="">${rrW("any")}</option>
    ${d.skills.map(([s,hits],i)=>`<option value="${i}" ${rotation.skill===i?"selected":""}>${esc(s)} (${hits.length})</option>`).join("")}</select></label></div>
    <div class="rr-shortcuts">${d.skills.slice(0,8).map(([s],i)=>rrButton("skill"+i,rrSkill(s),rotation.skill===i)).join("")}</div>
    ${skill?`<p>${rrSkill(skill[0])} ${rrW("ability.count",{n:skill[1].length,total:d.logged,first:skill[2],last:skill[3]})}</p>`:""}
    ${example?`<p>${rrSkill(example[1])} ${rrW("examples",{n:ids.length})}</p>`:""}
    <div class="rr-fights">${shown.map(i=>{
      const [t,name,len,mode,lvl,has]=d.fights[i];
      return `<button data-review="record${i}"><strong>${i===d.fights.length-1?rrW("latest")+" &middot; ":""}${esc(name||mtW("list.target.unknown"))}</strong>
        <span>${rrW("mode."+mode)} ${lvl?rrW("level",{level:lvl}):""}</span><span>${esc(pvWhen(t))} &middot; ${rrW("step",{time:rrTime(len)})}</span>
        ${has?"":`<small>${rrW("skip.casts")}</small>`}</button>`;
    }).join("")}</div>
    <div class="rr-pages">${page?rrButton("newer",rrW("newer")):""}
    ${ids.length?rrW("pages",{first:offset+1,last:offset+shown.length,total:ids.length}):rrW("empty")}
    ${offset+shown.length<ids.length?rrButton("older",rrW("older")):""}</div></section>`;
}

function rrOverview(d) {
  const eligible=d.metrics.map((m,i)=>[m,i]).filter(([m])=>m[3]>=5);
  const picks=eligible.slice(0,3);
  const progress=eligible.find(([m])=>m[6]>=5 && m[4]-m[5]>=Math.max(2,m[6]*0.05));
  if(progress && !picks.includes(progress)) picks.splice(2,1,progress);
  const n=Math.max(0,...d.metrics.map(m=>m[3]));
  const known=d.guide.some(([,steps])=>steps.length);
  return `<div class="rr-wrap rr-overview">
    <div class="rr-toolbar"><h3>${esc(d.spec)||rrW("mixed")} &middot; ${d.level?rrW("level",{level:d.level}):rrW("no.level")}</h3>
    ${rrButton("meter",rrW("all"))}${rrButton("refresh",rrW("refresh"))}</div>
    <p>${rrW("coverage",{n:d.logged,total:d.fights.length})} ${d.building?rrW("building"):""}</p>
    <h3>${rrW("takeaways")}</h3>
    ${picks.length?`<div class="rr-findings">${picks.map(([m,i])=>rrFinding(m,i)).join("")}</div>`:
      `<section class="rr-focus">${rrEvidence(n)}<p>${rrW("few")}</p></section>`}
    <p class="muted">${rrW("evidence.note")}</p>
    ${known?rrDiagram(d):`<p>${rrW("unknown.guide")}</p>`}
    ${rrRecords(d)}<p class="muted">${rrW("limit")}</p></div>`;
}

function rrBrowse(skill=-1,examples=-1,page=0) {
  Object.assign(rotation,{skill,examples,page});
  renderMeter();
  $("meter").querySelector(".rr-records")?.scrollIntoView?.({block:"start"});
}

function rrShowRecord(index) {
  const overview=rotation.data;
  const selected=overview.fights[index];
  const focus=overview.skills[rotation.skill]?.[0] || overview.metrics[rotation.examples]?.[1];
  rotation.saved={overview,skill:rotation.skill,examples:rotation.examples,page:rotation.page,mode:rotation.mode};
  rrStart({t:selected[0]});
  rotation.focus=focus;
  renderMeter(null);
}

function rrStart(row = null) {
  if (!row) rotation.saved=null;
  Object.assign(rotation,{mode:0,skill:-1,examples:-1,page:0,focus:null});
  Object.assign(rotation, { key: "", data: null, error: false, anchor: row?.t ?? null, pair: null, other: false, event: 0, habit: 0 });
  Object.assign(mt, { view: "rotation", fight: null, shown: null });
}

function rrFetch() {
  const char=app.character, t=rotation.anchor;
  if (!char) return;
  const key=`/api/meter/rotation?char=${encodeURIComponent(char)}${t==null?"":"&t="+encodeURIComponent(t)}`;
  if (rotation.key && !(rotation.data?.building && !mt.data?.building && rotation.check !== mt.data)) return;
  rotation.check=mt.data;
  const token = {};
  Object.assign(rotation, { key, token, error: false });
  getJson(key, { force: true, share: true }).then(d => {
    if (rotation.token !== token || rotation.key !== key || char !== app.character || d.char !== char) return;
    const habit = Math.max(0, d.habits?.findIndex(h => h[0] === "late") ?? 0);
    const index = Math.max(0, d.fights?.length - 1 || 0);
    Object.assign(rotation, { data: d, index, habit, event: 0, pair: null, other: false });
    if(d.guide) {
      Object.assign(mt.icons, d.spellIcons || {});
      askMeterIcons(d.skills.map(([name])=>({name})).concat(d.guide.flatMap(([,steps])=>steps.map(([,,name])=>({name})))));
    } else if(d.fights?.length) {
      const current=d.fights[index];
      const focus=rotation.focus;
      if(focus && current.events.some(e=>e[1]===focus && e[2]==="late")) {
        const late=d.habits.findIndex(h=>h[0]==="late" && h[1]===focus && h[2].includes(index));
        if(late>=0) rrSelect(late);
      } else if(focus) {
        rotation.event=Math.max(0,rrCasts(current).findIndex(e=>e[1]===focus));
        rotation.habit=Math.max(0,d.habits.findIndex(h=>h[1]===focus && h[0]!=="open"));
      } else {
        const late=d.habits.findIndex(h=>h[0]==="late" && h[2].includes(index));
        if(late>=0) rrSelect(late);
      }
      askMeterIcons(d.fights.flatMap(f=>rrCasts(f).map(e=>({name:e[1]}))).concat(d.habits.map(h=>({name:h[1]}))));
    }
    if (mt.open && mt.view === "rotation") renderMeter();
  }, () => {
    if (rotation.token !== token || rotation.key !== key) return;
    rotation.error = true;
    if (mt.open && mt.view === "rotation") renderMeter();
  });
}

function rrSelect(n) {
  const [kind, spell, hits] = rotation.data.habits[n];
  const index = hits.at(-1), fight = rotation.data.fights[index];
  const event = Math.max(0, rrCasts(fight).findIndex(e => e[1] === spell));
  Object.assign(rotation, { habit: n, index, event, pair: null });
  if (kind === "late") rotation.event = Math.max(0, rrCasts(fight).findIndex(e =>
    e[1] === spell && fight.events.some(a => a[2] === "late" && a[1] === spell && Math.abs(a[0] - e[0]) < 1)));
}

function rrFocus(d) {
  const late = d.habits.find(h => h[0] === "late"), pair = d.pairs[0], opener = d.habits.find(h => h[0] === "open");
  if (late && (!pair || late[2].length > 1)) return `<strong>${rrW("late", { spell: late[1], n: late[2].length, total: late[3] })}</strong>
    <p>${rrW("late.try", { spell: late[1] })}</p>${rrButton("h"+d.habits.indexOf(late),rrW("open"))}`;
  if (pair) {
    const [a,b,x,y,n,m] = pair, f=d.fights[a], g=d.fights[b];
    return `<strong>${rrW("pair",{ name:f.name, spell:rrOpen(g), time:rrTime(x-y) })}</strong>
      <p>${rrW("pair.try",{spell:rrOpen(g),other:rrOpen(f)})}</p><div class="rr-tags">
      ${rrW("pair.line",{spell:rrOpen(f),time:rrTime(x),n})} &nbsp; / &nbsp; ${rrW("pair.line",{spell:rrOpen(g),time:rrTime(y),n:m})}
      ${rrButton("pair",rrW("pair.compare"))}</div>`;
  }
  if (!opener) return rrW("quiet");
  return `<strong>${rrW("watch",{spell:opener[1], n:opener[2].length, total:opener[3]})}</strong><p>${rrW(opener[3]<3?"watch.few":"watch.try")}</p>`;
}

function rrHabits(d) {
  const kinds = [["openers","open"],["attacks","core","alternative"],["effects","late","effect"],["tools","tool","unused"],["interrupt","interrupt"]];
  return kinds.map(([name,...roles]) => {
    const group = d.habits.filter(h => roles.includes(h[0]));
    if (!group.length && name !== "interrupt") return "";
    return `<section><h4>${rrW(name)}</h4>${group.map(h => {
      const [kind,spell,hits,total,delay] = h, n=d.habits.indexOf(h);
      const note = ["alternative","unused"].includes(kind) ? rrW("unused",{total}) : rrW("frequency",{n:hits.length,total});
      return `<button data-review="h${n}" aria-pressed="${n===rotation.habit}"><span>${rrSkill(spell)}${kind==="late"?" · "+rrW("late.mark"):""}</span>
        <span>${note}</span><i style="width:${["alternative","unused"].includes(kind)?0:100*hits.length/total}%"></i>
        ${delay!=null?`<small>${rrW("delay",{time:rrTime(delay)})}</small>`:""}</button>`;
    }).join("") || `<p>${rrW("no.interrupt")}</p>`}</section>`;
  }).join("");
}

function rrTrend(d) {
  const h=d.habits[rotation.habit];
  if (!h) return "";
  const [kind,spell,hits]=h, absent=["unused","alternative"].includes(kind);
  const uses=d.habits.find(a=>a[0]==="effect" && a[1]===spell)?.[2] || [];
  const eligible=d.fights.map((f,i)=>i).filter(i=>rrOpen(d.fights[i]) && (kind==="late"?uses.includes(i):
    kind==="tool"?d.fights[i].tools.includes(spell):absent?hits.includes(i):true));
  const span=Math.floor(eligible.length/2), seen=i=>!absent && hits.includes(i);
  const title=kind==="late"?"trend.late":kind==="open"?"trend.open":"trend";
  const tip=span>=2 ? rrW("trend.count",{count:span,before:eligible.slice(0,span).filter(seen).length,after:eligible.slice(-span).filter(seen).length}):rrW("not.enough");
  return `<section class="rr-trend"><h3>${rrW(title,{spell})}</h3>
    <p>${absent?rrW("why.tool"):tip}</p><div class="rr-bars">${d.fights.map((f,i)=>{
      const state=!eligible.includes(i)?"skip":seen(i)?"yes":"no", label=rrFight(f)+" · "+rrW(state);
      return `<button data-review="f${i}" class="rr-${state}" aria-label="${label}" title="${label}" aria-pressed="${rotation.index===i}"></button>`;
    }).join("")}</div><div class="rr-axis"><span>${rrW("early")}</span><span>${rrW("trend.tip")}</span><span>${rrW("recent")}</span></div></section>`;
}

function rrFlow(f, compare=false) {
  const casts=rrCasts(f);
  return `<section class="rr-flow"><h3>${rrW(compare?"comparison":"flow")}</h3><div>${rrFight(f)}</div>
  <div class="rr-steps">${casts.map(([t,spell,kind],i)=>{
    const flag=f.events.find(e=>e[1]===spell && ["late","interrupt"].includes(e[2]) && Math.abs(e[0]-t)<1);
    const mark=flag?.[2] || kind;
    return `<button data-review="${compare?"c":"e"}${i}" class="rr-${mark}" aria-pressed="${rotation.event===i && compare===!!rotation.other}">
      <small>${rrW("step",{time:rrTime(t)})}</small>${rrSkill(spell)}<small>${rrW(mark==="late"?"late.mark":mark)}</small></button>`;
  }).join("")||rrW("quiet")}</div></section>`;
}

function rrDetail(f) {
  const casts=rrCasts(f), i=rotation.event, ev=casts[i];
  if (!ev) return "";
  const [t,spell,kind]=ev, prev=casts[i-1];
  const mark=f.events.find(e=>e[1]===spell && ["late","interrupt"].includes(e[2]) && Math.abs(e[0]-t)<1);
  const note=mark?.[2]==="late"?rrW("short",{spell,time:rrTime(mark[3])})+" "+rrW("short.try"):
    mark?.[2]==="interrupt"?(mark[3]!=null?rrW("timed",{time:rrTime(mark[3])}):rrW("success",{spell})):
    !prev?rrW("first"):rrW("gap",{time:rrTime(t-prev[0])});
  const alternate=mark?.[2]==="late"?casts.find(a=>a[0]<t && a[2]==="core"):null;
  const trial=alternate?`<p>${rrW("trial",{spell,other:alternate[1],time:rrTime(t-alternate[0])})}</p>`:"";
  return `<div class="rr-detail"><strong>${rrSkill(spell)} · ${rrW(kind)}</strong> ${note}${trial}
    ${f.core.length?`<p>${rrW("choices")} · ${esc(f.core.join(", "))}</p>`:""}</div>`;
}

function rrAdvice(d,f) {
  const alt=d.habits.find(h=>h[0]==="alternative" && h[2].includes(rotation.index));
  const eligible=f.core.filter(s=>rrCasts(f).some(e=>e[1]===s));
  const message=alt?rrW("option",{spell:alt[1],total:alt[3]}):eligible.length?rrW("used",{spell:eligible.join(", ")}):"";
  const tip=d.target==="players"?"pvp":d.multi?"several":f.spec?.toLowerCase().replaceAll(" ","-");
  const hint=tip && Object.hasOwn(Words,"page.meter.rotation.tip."+tip)?rrW("tip."+tip):"";
  if(!hint && !message) return "";
  return `<p class="rr-advice">${message} ${hint}</p>`;
}

function rrHtml() {
  rrFetch();
  const d=rotation.data, f=d?.fights?.[rotation.index];
  if(d?.guide) return rrOverview(d);
  const controls=`<div class="rr-toolbar">${rotation.anchor!=null?rrButton("summary",rrW("summary")):""}
    ${rrButton("meter",rrW("all"))}${rrButton("refresh",rrW("refresh"))}</div>`;
  if(!f) return controls+`<p class="muted">${rrW(rotation.error?"failed":d?.unavailable?"missing":d&&!d.building?"empty":"loading")}</p>`;
  const other=d.fights[rotation.pair];
  const scope=[esc(f.spec)||rrW("mixed"),d.level?rrW("level",{level:d.level}):rrW("no.level"),rrW(d.group?"party":"solo"),rrW(d.multi?"multi":"single"),rrW(["mobs","players"].includes(d.target)?d.target:"unknown")];
  return `<div class="rr-wrap">${controls}<div class="rr-scope">${scope.join(" · ")}</div>
    <section class="rr-focus"><h3>${rrW("focus")}</h3>${rrFocus(d)}</section>
    ${rrAdvice(d,f)}${d.pairs.length && d.habits.some(h=>h[0]==="late" && h[2].length>1)?rrButton("pair",rrW("pair.compare")):""}<div class="rr-grid"><aside class="rr-habits"><h3>${rrW("habits")}</h3>${rrHabits(d)}</aside>
    <div class="rr-main">${rrTrend(d)}${rrFlow(f)}${other?rrFlow(other,true):""}
    ${rrDetail(rotation.other&&other?other:f)}<p class="muted">${rrW("choose")}</p></div></div>
    <p class="muted">${rrW("sample")} ${rrW("limit")}</p></div>`;
}

function rrAction(action) {
  const n=Number(action.slice(1)), d=rotation.data;
  rotation.other=false;
  if(action==="summary") {
    const saved=rotation.saved;
    rrStart();
    if(saved?.overview.char===app.character) {
      const {overview,skill,examples,page,mode}=saved;
      Object.assign(rotation,{data:overview,key:"cached",skill,examples,page,mode});
      return rrBrowse(skill,examples,page);
    }
    return renderMeter(null);
  }
  if(action==="every") return rrBrowse();
  if(action==="newer" || action==="older") return rrBrowse(rotation.skill,rotation.examples,rotation.page+(action==="older"?1:-1));
  if(action.startsWith("skill")) return rrBrowse(Number(action.slice(5)));
  if(action.startsWith("examples")) return rrBrowse(-1,Number(action.slice(8)));
  if(action.startsWith("record")) return rrShowRecord(Number(action.slice(6)));
  if(action.startsWith("mode")) {rotation.mode=Number(action.slice(4)); return renderMeter();}
  if (action==="meter") mt.view="list";
  else if (action==="refresh") {rrStart({t:rotation.anchor});mt.data=null;loadMeter();}
  else if (action==="pair") Object.assign(rotation,{index:d.pairs[0][0],pair:d.pairs[0][1],event:0});
  else if (action.startsWith("h")) rrSelect(n);
  else if (action.startsWith("f")) Object.assign(rotation,{index:n,pair:null,event:0});
  else if (action.startsWith("c") || action.startsWith("e")) Object.assign(rotation,{event:n,other:action.startsWith("c")});
  renderMeter();
  if (mt.open && mt.view==="rotation") $("meter").querySelector('.rr-steps [aria-pressed="true"]')?.scrollIntoView?.({block:"nearest"});
}

$("meter").addEventListener("change",e=>{
  if(e.target.id==="rr-ability") rrBrowse(e.target.value===""?-1:Number(e.target.value));
});
