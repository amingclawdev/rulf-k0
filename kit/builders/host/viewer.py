"""Self-contained, read-only viewer of the author's exported K0 records."""

import base64
import hashlib
from rf_kernel import canonical


def render(data: dict) -> str:
    """Render a portable report. Playback only selects recorded events."""
    # Preserve integer precision and the difference between 1 and 1.0 in the
    # payloads shown to a reader. JS only extracts secondary labels from them.
    def rows(name, field):
        return [
            {**row, field: (None if row.get(field) is None else
                            canonical.text(row[field], ensure_ascii=False, indent=2,
                                       ))}
            for row in data.get(name, [])
        ]

    model = dict(data, events=rows("events", "body"), tasks=rows("tasks", "outputs"))
    raw = canonical.text(model, ensure_ascii=True,  separators=(",", ":"))
    # Script data is a raw-text context, including for application/json.
    raw = raw.replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")
    sha = base64.b64encode(hashlib.sha256(_SCRIPT.encode()).digest()).decode()
    return (_HTML.replace("@SCRIPT_HASH@", sha) + raw +
            '</script>\n<script>' + _SCRIPT + '</script>\n</body></html>\n')


_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'sha256-@SCRIPT_HASH@'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Event replay · Rulf K0 Authoring Studio</title>
<style>
:root{--ink:#172333;--muted:#506174;--blue:#224ed5;--line:#dce1e8;--wash:#edf3ff;--paper:#f5f7fa;--green:#087153;--rust:#944713;--mono:ui-monospace,"SFMono-Regular",Menlo,Consolas,monospace}
*{box-sizing:border-box}
body{margin:0;color:var(--ink);background:var(--paper);font:15px/1.54 -apple-system,BlinkMacSystemFont,"Segoe UI",Arial,sans-serif}
.wrap{width:min(1180px,calc(100% - 88px));margin:auto}
h1,h2,h3,p,dl,dd,blockquote,pre{margin:0}
h1,h2,h3{line-height:1.2;font-weight:640;letter-spacing:-.033em}
h1{font-size:clamp(31px,3vw,38px)}
h2{font-size:26px}
h3{margin:20px 0 10px;font-size:17px;letter-spacing:-.015em}
small,footer,.muted,dt{color:var(--muted);font-size:13px}
code,pre,.number{font:13px/1.55 var(--mono)}
a{color:var(--blue);text-decoration:none;font-weight:570}
a:hover{text-decoration:underline}
button,select,input{color:inherit;font:inherit;min-width:0}
button,select,input[type=search]{border:1px solid #c9d1df;border-radius:8px;background:white;padding:8px 10px;font-size:14px;height:39px}
button,select,summary,input[type=range]{cursor:pointer}
button{font-weight:570}
button:not(:disabled):hover{background:var(--wash);border-color:#adc1fa}
button:disabled,input:disabled{opacity:.45;cursor:default}
:focus-visible{outline:3px solid #7196ff;outline-offset:2px}
.row,header .wrap,.brand,nav,.offline,footer,.intro,.pager,.meter,.tools,.strip,.metric,.links{display:flex;align-items:center;gap:12px}
.row,.intro,.strip,footer,header .wrap{justify-content:space-between}
.row,.links,footer{flex-wrap:wrap}
header{background:#fff;border-bottom:1px solid var(--line)}
header .wrap{height:74px}
.brand{color:var(--ink);gap:11px}
.brand svg{width:94px;height:28px}
.brand b{color:white;background:var(--ink);font:600 12px var(--mono);padding:4px 6px;border-radius:4px}
nav{height:100%;gap:26px;overflow:auto;scrollbar-width:thin}
nav a{display:flex;align-items:center;white-space:nowrap;color:#536074;border-bottom:3px solid transparent;height:100%;padding-top:4px;font-size:14px}
nav a[aria-current]{color:var(--blue);border-color:currentColor}
nav a:hover,.brand:hover{text-decoration:none}
.offline{font-size:13px;color:var(--muted);gap:7px;white-space:nowrap}
svg{width:17px;height:17px;flex:none}
main{padding:32px 0}
.intro{margin-bottom:22px}
.intro p{color:var(--muted);margin-top:6px;max-width:75ch}
.card,aside{border:1px solid var(--line);background:white;border-radius:15px;box-shadow:0 2px 4px #1f305205;overflow-wrap:anywhere;min-width:0}
article.card{padding:24px 28px}
.label,.metric span{font:600 11px/1.4 var(--mono);letter-spacing:.085em;text-transform:uppercase;color:var(--muted)}
.label{margin-bottom:6px}
.tag{display:inline-flex;gap:7px;align-items:center;background:#eef1f5;color:#475b72;font:600 12px/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",Arial,sans-serif;border-radius:22px;padding:4px 10px;max-width:100%}
.tag.good{color:var(--green);background:#e3f7ee}
.tag.warn,.warning{color:var(--rust);background:#fff0db}
.tag.info{color:var(--blue);background:var(--wash)}
.intro .tag{padding:7px 12px;white-space:nowrap}
.deck{padding:16px 20px;margin-bottom:18px}
.strip{gap:20px}
.pager{gap:7px}
.pager button{display:flex;justify-content:center;align-items:center;gap:7px;width:38px;padding:0}
.pager .primary{min-width:96px;background:var(--blue);border-color:var(--blue);color:white}
.pager .primary:enabled:hover{background:#173eb2}
.meter{flex:1;min-width:0}
input[type=range]{margin:0;flex:1;height:22px;accent-color:var(--blue)}
#position{font:12px var(--mono);min-width:83px;text-align:right;white-space:nowrap}
#rate{width:73px}
.tools{margin-top:14px;padding-top:14px;border-top:1px solid var(--line);gap:9px}
.tools select{flex:1;max-width:23%}
.tools select:first-child{max-width:170px}
.tools input{flex:1.4}
.link{padding:0 5px;border:0;color:var(--blue);background:transparent}
.grid{display:grid;grid-template-columns:minmax(302px,32%) minmax(0,1fr);align-items:start;gap:19px}
aside{padding:9px}
aside .row{padding:9px 10px 11px}
aside .label{margin:0}
.list{max-height:clamp(380px,62vh,820px);overflow:auto;scrollbar-width:thin;overscroll-behavior:contain}
.item{display:grid;grid-template-columns:auto minmax(0,1fr) auto;width:100%;border:0;padding:12px 10px;height:auto;gap:11px;text-align:left;align-items:center}
.item:focus-visible{outline-offset:-3px}
.item .number{color:var(--muted);min-width:42px;font-size:12px}
.item strong,.item small{display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.item strong{font-size:14px;font-weight:590}
.item small{margin-top:2px;font-weight:430;font-size:12px}
.item[aria-current]{background:var(--wash);color:var(--blue)}
.item[aria-current] .number{color:inherit}
.item[aria-current]::after{content:"";width:7px;height:7px;border-radius:50%;background:currentColor}
.item:not([aria-current]):hover{background:var(--paper)}
#detail{min-width:0}
.path{margin-top:6px;color:var(--muted);font:12px/1.6 var(--mono)}
dl{display:grid;grid-template-columns:minmax(95px,auto) minmax(0,1fr);align-items:baseline;gap:8px 20px;font-size:14px;margin:17px 0}
dt{font-weight:500}
.links{margin:15px 0;font-size:14px;flex-wrap:wrap}
pre{max-height:440px;overflow:auto;background:#162336;color:#e0edff;border-radius:9px;padding:15px 18px;white-space:pre-wrap;overflow-wrap:anywhere;tab-size:2;unicode-bidi:plaintext}
.note,.warning,blockquote{white-space:pre-wrap;unicode-bidi:plaintext;border-left:3px solid #d48827;border-radius:0 9px 9px 0;padding:13px 16px;margin:16px 0;font-size:14px}
.note,blockquote{color:#243e69;border-color:var(--blue);background:#f1f5fc}
blockquote{padding:18px 20px;color:var(--ink);font:21px/1.56 Georgia,serif}
details{border-top:1px solid var(--line);margin-top:16px;padding-top:13px}
summary{font-size:14px;font-weight:590}
summary::marker{color:var(--blue)}
details[open]>summary{margin-bottom:10px}
.empty{color:var(--muted);padding:26px 12px;text-align:center;font-size:14px}
.metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(135px,1fr));gap:10px;margin:17px 0}
.metric{align-items:start;flex-direction:column;gap:4px;border-radius:9px;background:var(--paper);padding:14px 17px}
.metric strong{font-weight:610;letter-spacing:-.02em;font-size:23px}
.line{display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:baseline;gap:12px;border-top:1px solid var(--line);padding:9px 0}
.section{margin-top:20px}
footer{font-size:12px;border-top:1px solid var(--line);padding:17px 0 29px}
@media(max-width:1020px){
 .wrap{width:calc(100% - 42px)}nav{gap:16px}.offline{font-size:12px}
 .grid{grid-template-columns:290px minmax(0,1fr);gap:14px}
 article.card{padding:20px}.tools select:first-child{max-width:143px}
}
@media(max-width:870px){
 header .wrap{height:auto;padding-top:15px;flex-wrap:wrap;gap:7px}
 nav{order:3;width:100%;height:45px;justify-content:space-between}
 main{padding:23px 0}.intro{flex-wrap:wrap;margin-bottom:17px}.intro p{font-size:14px}
 .grid{grid-template-columns:1fr}.list{max-height:196px}
 .item{padding:9px 11px}.strip{gap:12px}.tools{display:grid;grid-template-columns:1fr 1fr}
 .tools select,.tools select:first-child{max-width:none;width:100%}.tools input{grid-column:1 / -1}
 .deck{padding:13px 15px}
}
@media(max-width:600px){
 .wrap{width:calc(100% - 28px)}nav a{font-size:13px}
 .strip{flex-wrap:wrap}.meter{flex-basis:100%;order:3}.pager .primary{min-width:84px}
 .tools{gap:7px}.tools select,.tools input{font-size:13px;padding:7px}
 article.card{padding:17px}h2{font-size:23px}
 dl{grid-template-columns:1fr;gap:4px}dt:not(:first-child){margin-top:7px}
 code,pre{font-size:12px}pre{padding:12px}.metric{padding:11px}.list{max-height:170px}
 footer{gap:7px}blockquote{font-size:19px}
}
</style>
</head>
<body>
<header><div class="wrap">
<a class="brand" href="#events" aria-label="Rulf K0 event replay">
<svg viewBox="0 0 708.78 208" fill="#15171c" aria-hidden="true">
<g transform="scale(4) translate(-6 -6)">
<rect x="6" y="6" width="24" height="52" rx="2.5"/><rect x="6" y="6" width="52" height="24" rx="2.5"/>
<rect x="34" y="34" width="10" height="24" rx="2.5"/><rect x="34" y="34" width="24" height="10" rx="2.5"/>
<rect x="48" y="48" width="10" height="10" rx="2.5" fill="#3d63f5"/></g>
<g transform="translate(282.88 -39.62) scale(2.48)">
<rect y="42" width="16" height="58" rx="2.5"/><rect y="42" width="37" height="16" rx="2.5"/>
<rect x="45" y="42" width="16" height="58" rx="2.5"/><rect x="45" y="84" width="48" height="16" rx="2.5"/>
<rect x="77" y="42" width="16" height="58" rx="2.5"/><rect x="104" y="16" width="16" height="84" rx="2.5"/>
<rect x="140" y="16" width="16" height="84" rx="2.5"/><rect x="140" y="16" width="32" height="16" rx="2.5"/>
<rect x="130" y="42" width="38" height="16" rx="2.5"/></g></svg><b>K0</b></a>
<nav aria-label="Report">
<a href="#events">Events</a><a href="#tasks">Tasks</a><a href="#words">Original words</a>
<a href="#commands">Commands</a><a href="#verification">Verification</a><a href="#audit">Audit</a>
</nav>
<span class="offline"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><rect x="5" y="10" width="14" height="11" rx="2.5"/><path d="M8 10V7a4 4 0 0 1 8 0v3"/></svg>Offline · Read only</span>
</div></header>
<main class="wrap" id="main"><noscript>Enable JavaScript in your browser to browse these embedded records offline.</noscript></main>
<footer class="wrap"><span>Rulf K0 · Authoring Studio</span><span id="total"></span><a href="#audit">View audit report →</a></footer>
<script type="application/json" id="records">"""


_SCRIPT = r"""
'use strict';
const byId = id => document.getElementById(id);
const main = byId('main');
const {installation:install={}, audit={}, events, tasks, words=[], commands=[], qualifications=[]}
  = JSON.parse(byId('records').textContent);
events.sort((a,b) => a.seq-b.seq);
tasks.sort((a,b) => a.created_seq-b.created_seq);
const eventBySeq = new Map(events.map(e => [e.seq,e]));
const taskIndex = new Map(tasks.map((t,i) => [t.id,i]));
const isSetup = e => install.last_seq != null ? e.seq <= install.last_seq : e.body == null;
const inCommand = (c,e) => c.start==null ? c.seq===e.seq : c.start<e.seq && e.seq<=c.seq;
const fmt = n => typeof n === 'number' ? n.toLocaleString('en-US') : '—';
const count = (n,label) => fmt(n)+' '+label+(n === 1 ? '' : 's');
const short = x => typeof x==='string' && x.length>18 ? x.slice(0,10)+'…'+x.slice(-6) : x;
const title = s => String(s ?? '').replaceAll('_',' ').replace(/^./,c=>c.toUpperCase());
const show = v => v == null ? '—' : typeof v === 'object' ? JSON.stringify(v) : String(v);
const differences = Array.isArray(audit.differences) ? audit.differences : null;
const failed = audit.ok === false || differences?.length > 0;
const passed = !failed && audit.ok === true && differences?.length === 0;
const verdict = failed ? 'Audit failed' : passed ? 'Audit passed' : 'Audit inconclusive';
const tone = failed ? 'warn' : passed ? 'good' : '';
byId('total').textContent = count(events.length,'event')+' · '+count(tasks.length,'task');

// Values from the export only enter text nodes and form values. All route
// targets are fixed names with optional numeric indexes or event sequences.
function el(name,style,...children) {
  const node=document.createElement(name);
  if (style) node.className=style;
  for (const child of children.flat()) {
    if (child != null) node.append(child instanceof Node ? child : show(child));
  }
  return node;
}
const box=(style,...children)=>el('div',style,...children);
const code=x=>el('code','',show(x));
const badge=(s,c='')=>el('span','tag '+c,s);
const json=v=>el('pre','',JSON.stringify(v,null,2));
const fold=(s,...parts)=>el('details','',el('summary','',s),...parts);
const head=(label,name,chip)=>box('row',box('',box('label',label),el('h2','',name)),chip);
const facts=rows=>el('dl','',rows.filter(r=>r[1]!=null).flatMap(([k,v])=>[el('dt','',k),el('dd','',v)]));
const metrics=rows=>box('metrics',rows.map(([label,n])=>box('metric',el('span','',label),el('strong','',fmt(n)))));
function link(target,...text) {
  const a=el('a','',...text); a.href='#'+target; return a;
}
function jump(seq,label) {
  if (seq == null) return null;
  return eventBySeq.has(seq) ? link('events/'+seq,label || '#'+seq) : code('#'+seq);
}
function intro(name,subtitle) {
  document.title=name+' · Rulf K0 Authoring Studio';
  main.append(box('intro',box('',el('h1','',name),el('p','',subtitle)),
    link('audit',badge(verdict+(differences ? ' · '+count(differences.length,'difference') : ''),tone))));
}
function button(label,action,style='') {
  const b=el('button',style,label); b.type='button'; b.onclick=action; return b;
}
function menu(label,options) {
  const select=el('select');
  select.setAttribute('aria-label',label); select.title=label;
  for (const [value,text] of options) select.add(new Option(text,value));
  return select;
}
function collection(name,items,describe,content,index=0,onSelect=null) {
  const list=box('list'), detail=el('article','card');
  detail.id='detail';
  const aside=el('aside','',box('row',box('label',name),el('small','',fmt(items.length))),list);
  const grid=box('grid',aside,detail);
  let selected=null;
  function choose(i) {
    const b=list.children[i];
    if (!b) return;
    selected?.removeAttribute('aria-current');
    selected=b; b.setAttribute('aria-current','true');
    const pos=b.getBoundingClientRect(), area=list.getBoundingClientRect();
    if (pos.top<area.top) list.scrollTop+=pos.top-area.top;
    else if(pos.bottom>area.bottom) list.scrollTop+=pos.bottom-area.bottom;
    detail.replaceChildren(...content(items[i],i).filter(x=>x!=null));
  }
  if (!items.length) {
    return {grid:box('card empty',name==='Timeline' ? 'No matching events. Clear the filters to see the full timeline.' : 'No records in this export.'),choose};
  }
  items.forEach((item,i)=>{
    const [seq,primary,secondary]=describe(item,i);
    const b=button(null,()=>onSelect ? onSelect(i) : choose(i),'item');
    b.title=show(primary)+' · '+show(secondary);
    b.append(el('span','number',seq == null ? '·' : '#'+seq),
      box('',el('strong','',primary),el('small','',secondary)));
    list.append(b);
  });
  choose(items[index] ? index : 0);
  return {grid,choose};
}

function inspect(e) {
  const b=e.body==null ? null : JSON.parse(e.body);
  const task=taskIndex.get(e.task_id), word=e.kind==='words_recorded' ? words.findIndex(w=>w.id===b?.id) : -1;
  const fields=[
    ['Actor',code(e.actor)],
    [task!=null ? 'Task' : 'Subject', task!=null ? link('tasks/'+task,code(e.task_id)) : e.task_id ? code(e.task_id) : null],
    ['Step',e.step ? code(e.step) : null],['Process',b?.process],['Path',b?.path],
    ['Checkpoint',b?.checkpoint ? code(b.checkpoint) : null],
    ['Exit',b?.exit],['Decision',b?.outputs?.decision],
    ['Cases',Array.isArray(b?.results) ? fmt(b.results.filter(r=>r?.passed===true).length)+' passed of '+fmt(b.results.length) : null],
    ['Event hash',code(e.hash)]
  ];
  const related=commands.flatMap((c,i)=>inCommand(c,e) ? [link('commands/'+i,'Command · '+c.action+' →')] : []);
  if(word>=0) related.push(link('words/'+word,'Read original words →'));
  const q=qualifications.findIndex(item=>item.record_seq===e.seq || item.seq===e.seq);
  if(q>=0) related.push(link('verification/'+q,'Verification history →'));
  const {body,...envelope}=e;
  return [
    head('Event #'+e.seq,title(e.kind),badge(isSetup(e) ? 'Installation' : 'Workspace','info')),
    facts(fields),related.length ? box('links',related) : null,
    b?.reason ? box('note',b.reason) : null,
    e.body==null ? box('note',isSetup(e) ? 'This installation event has a summary only. The verification page lists the installed members and their case counts.' : 'No body was exported for this event.')
      : box('',el('h3','','Event body'),el('pre','',e.body)),
    fold('Event metadata',json(envelope))
  ];
}

let pause=()=>{}, keys=()=>{};
function timeline(target,filter) {
  intro('Event replay','Step through the exported events in order. Playback never runs commands or repeats the audit.');
  const scope=menu('Event scope',[['work','Workspace'],['setup','Installation'],['all','All events']]);
  const kinds=[...new Set(events.map(e=>e.kind))].sort();
  const kind=menu('Event kind',[['','All kinds'],...kinds.map(s=>[s,title(s)])]);
  const ids=[...new Set(events.map(e=>e.task_id).filter(id=>id!=null))];
  const task=menu('Task or subject',[['','All tasks'],...ids.map((id,i)=>{
    const t=tasks[taskIndex.get(id)];
    return [String(i),t?.process ? t.process+' · '+short(id) : short(id)];
  })]);
  const search=el('input'); search.type='search'; search.placeholder='Sequence, actor or text';
  search.setAttribute('aria-label','Search events by sequence, actor or text');
  const slider=el('input'); slider.type='range'; slider.min='0'; slider.step='1';
  slider.setAttribute('aria-label','Position in filtered events');
  const position=el('output'); position.id='position';
  const rate=menu('Playback speed',[[0.5,'0.5×'],[1,'1×'],[2,'2×'],[4,'4×']]);
  rate.id='rate'; rate.value='1';
  const prev=button('‹',()=>move(i-1)), next=button('›',()=>move(i+1));
  prev.title='Previous event (←)'; next.title='Next event (→)';
  for(const b of [prev,next]) {
    b.setAttribute('aria-label',b.title);
    const ns='http://www.w3.org/2000/svg';
    const svg=document.createElementNS(ns,'svg'), path=document.createElementNS(ns,'path');
    svg.setAttribute('viewBox','0 0 20 20'); svg.setAttribute('aria-hidden','true');
    path.setAttribute('d',b===prev ? 'M13 4L7 10L13 16' : 'M7 4L13 10L7 16');
    path.setAttribute('fill','none'); path.setAttribute('stroke','currentColor'); path.setAttribute('stroke-width','2');
    svg.append(path); b.replaceChildren(svg);
  }
  const play=button('▶  Play',toggle,'primary');
  play.title='Play or pause (Space)';
  const clear=button('Clear',()=>{scope.value='all';kind.value=task.value=search.value='';refresh();},'link');
  const stage=box('');
  main.append(box('card deck',
    box('strip',box('pager',prev,play,next),box('meter',slider,position),rate),
    box('tools',scope,kind,task,search,clear)),stage);
  let rows=[],i=0,timer=null,choose;
  pause=()=>{
    clearInterval(timer); timer=null;
    play.textContent=rows.length>1 && i===rows.length-1 ? '↺  Replay' : '▶  Play';
  };
  function move(to,automatic=false) {
    if(!rows.length) return;
    i=Math.max(0,Math.min(rows.length-1,to));
    if(!automatic || i===rows.length-1) pause();
    slider.value=String(i); slider.setAttribute('aria-valuetext','Event #'+rows[i].seq);
    position.textContent=fmt(i+1)+' / '+fmt(rows.length);
    prev.disabled=i===0; next.disabled=i===rows.length-1;
    choose(i);
  }
  function toggle() {
    if(timer!=null) {pause();return;}
    if(rows.length<2) return;
    if(i===rows.length-1) move(0);
    play.textContent='Ⅱ  Pause';
    timer=setInterval(()=>move(i+1,true),1000/Number(rate.value));
  }
  function refresh(preferred) {
    pause();
    const query=search.value.trim().toLowerCase();
    rows=events.filter(e=>{
      if(scope.value!=='all' && isSetup(e)!==(scope.value==='setup')) return false;
      if(kind.value && e.kind!==kind.value) return false;
      if(task.value && e.task_id!==ids[Number(task.value)]) return false;
      if(/^#?\d+$/.test(query)) return e.seq===Number(query.replace('#',''));
      return !query || [e.actor,e.kind,title(e.kind),e.task_id,e.step,e.hash,e.body]
        .some(value=>value!=null && String(value).toLowerCase().includes(query));
    });
    i=Math.max(0,rows.findIndex(e=>e.seq===preferred));
    const view=collection('Timeline',rows,e=>[e.seq,title(e.kind),[e.actor,e.step || short(e.task_id)].filter(Boolean).join(' · ')],inspect,i,move);
    choose=view.choose; stage.replaceChildren(view.grid);
    slider.max=String(Math.max(0,rows.length-1));
    slider.disabled=play.disabled=rows.length<2;
    prev.disabled=next.disabled=true;
    position.textContent='0 / 0'; slider.value='0'; slider.removeAttribute('aria-valuetext');
    pause();
    if(rows.length) move(i);
  }
  for (const s of [scope,kind,task]) s.onchange=()=>refresh();
  search.oninput=()=>refresh();
  slider.oninput=()=>move(Number(slider.value));
  rate.onchange=()=>{ if(timer!=null){ pause();toggle(); } };
  keys=e=>{
    if(e.altKey || e.ctrlKey || e.metaKey || e.shiftKey || e.target.closest('input,select,button,a,summary')) return;
    if(e.key==='ArrowLeft') move(i-1);
    else if(e.key==='ArrowRight') move(i+1);
    else if(e.key===' ') toggle();
    else return;
    e.preventDefault();
  };
  const requested=eventBySeq.get(target);
  scope.value=requested ? isSetup(requested) ? 'setup' : 'work' : events.some(e=>!isSetup(e)) ? 'work' : 'all';
  if(filter!=null && tasks[filter]) {
    const idx=ids.indexOf(tasks[filter].id);
    if(idx>=0) task.value=String(idx);
    scope.value='all';
  }
  refresh(target);
}

function taskLink(id) {
  return taskIndex.has(id) ? link('tasks/'+taskIndex.get(id),code(id)) : code(id);
}
function taskPage(index) {
  intro('Tasks','Inspect the state, open checkpoint and outputs recorded at export. Choose a task to follow its events.');
  const view=collection('Tasks',tasks,t=>[t.created_seq,t.process || 'Carrier',t.state+' · '+short(t.id)],(t,i)=>{
    const word=words.findIndex(w=>w.id===t.word);
    const seqs=events.filter(e=>e.task_id===t.id);
    const {outputs,...metadata}=t;
    return [
      head('Created at #'+t.created_seq,t.process || 'Carrier',badge(t.state,t.checkpoint ? 'warn' : '')),
      box('path',t.id),
      facts([['Exit',t.exit],['Original words',word>=0 ? link('words/'+word,t.word) : t.word],
             ['Carrier',t.carrier ? taskLink(t.carrier) : null],['Publication',t.publication ? code(t.publication) : null],
             ['Base',t.base ? code(t.base) : null],['Head',t.head ? code(t.head) : null]]),
      box('links',jump(t.created_seq,'Task creation →'),seqs.length ? link('events/task/'+i,'Browse '+count(seqs.length,'event')+' →') : null),
      t.checkpoint ? box('',el('h3','','Open checkpoint'),facts([
        ['Issued',jump(t.checkpoint.issued_seq)],['Step',code(t.checkpoint.step)],
        ['Holder',t.checkpoint.holder],['Checkpoint',code(t.checkpoint.id)]])) : null,
      t.process || outputs!=null ? el('h3','','Run outputs') : null,
      outputs!=null ? el('pre','',outputs) : t.process ? box('muted','No outputs were exported for this run.') : null,
      fold('Task metadata',json(metadata))
    ];
  },index);
  main.append(view.grid);
}
function wordPage(index) {
  intro('Original words','Read the recorded text and see which runs cite it.');
  main.append(collection('Word records',words,w=>[w.seq,w.id,w.speaker],w=>{
    const uses=tasks.flatMap((t,i)=>t.word===w.id ? [box('line',link('tasks/'+i,t.process || t.id),jump(t.created_seq))] : []);
    return [
      head('Original words',w.id,w.status ? badge(w.status) : null),el('blockquote','',w.text),
      facts([['Event',jump(w.seq)],['Speaker',w.speaker],['Recorded by',w.recorder],
             ['Source',w.source],['Said at',w.said_at],['Text SHA-256',w.digest ? code(w.digest) : null]]),
      el('h3','','Cited by'),box('',uses.length ? uses : box('muted','No run in this export cites this record.')),
      fold('Word record',json(w))
    ];
  },index).grid);
}
function receiptPage(index) {
  intro('Commands','Read the host receipts and the reasons supplied at handback. A command can finish without adding an event.');
  main.append(collection('Receipts',commands,(c,i)=>[i+1,title(c.action),c.actor+(c.ok===false ? ' · Failed' : '')],(c,i)=>{
    const changes=events.filter(e=>inCommand(c,e));
    return [
      head('Receipt '+(i+1),title(c.action),c.ok==null ? null : badge(c.ok ? 'Succeeded' : 'Failed',c.ok ? 'good' : 'warn')),
      facts([['Actor',c.actor],['Started',c.at],['Finished',c.finished],
             ['Task',c.task ? taskLink(c.task) : null],['Checkpoint',c.checkpoint ? code(c.checkpoint) : null],
             ['Path',c.path],['Tip before',jump(c.start)],['Tip after',jump(c.seq)]]),
      c.reason ? box('',el('h3','','Reason'),box('note',c.reason)) : null,
      el('h3','','Recorded events'),
      changes.length ? box('',changes.map(e=>box('line',jump(e.seq,'#'+e.seq+' · '+title(e.kind)),el('small','',e.actor))))
        : box('muted',c.start===c.seq ? 'No new events.' : 'No matching events in this export.'),
      fold('Command receipt',json(c))
    ];
  },index).grid);
}
function verificationPage(index) {
  intro('Verification','Follow a member across publications. Each observation shows whether its verification counted at that point.');
  const byPath=new Map();
  for(const q of qualifications) {
    if(!byPath.has(q.path)) byPath.set(q.path,[]);
    byPath.get(q.path).push(q);
  }
  const paths=Array.from(byPath.keys()).reverse(), focus=qualifications[index];
  const history=p=>byPath.get(p);
  const latest=p=>history(p).at(-1);
  if(paths.length) {
    const tab=collection('Members',paths,p=>{
      const q=latest(p);
      return [q.seq,p.split('/').at(-1),q.state+' · '+p];
    },p=>{
      const q=latest(p);
      const body=[head('Verification history',p,badge(count(history(p).length,'observation')))];
      for(const item of [...history(p)].reverse()) {
        const label='At #'+item.seq+' · '+item.state;
        const detail=fold(label,
          badge(item.counts===true ? 'Counts' : item.counts===false ? 'Does not count' : 'Unknown',
                item.counts===true ? 'good' : item.counts===false ? 'warn' : ''),
          item.reason ? box('note',item.reason) : null,
          facts([['Publication',code(item.publication)],['Observed at',jump(item.seq)],
                 ['Verification event',jump(item.record_seq) || 'None recorded']]));
        detail.open=focus?.path===p ? item===focus : item===q;
        body.push(detail);
      }
      return body;
    },paths.indexOf(focus?.path));
    main.append(tab.grid);
  } else main.append(box('card empty','No verification history was exported.'));
  const members=Object.entries(install.verified || {}), snapshots=Object.entries(install.snapshots || {});
  main.append(el('article','card section',
    head('Initial publication','Installation'),
    metrics([['Members verified',members.length],['Cases',install.cases],['Snapshots',snapshots.length]]),
    facts([['Publication',code(install.publication)],['Last event',jump(install.last_seq)],['Interpreter',install.interpreter]]),
    fold('Installed members and case counts',members.map(([p,n])=>box('line',code(p),el('span','number',fmt(n))))),
    fold('Assembled snapshots',json(install.snapshots || {})),fold('Installation record',json(install))));
}
function auditPage() {
  intro('Integrity audit','K0 supplied this report at export. It covers the recorded log, regardless of the timeline filters or playhead.');
  main.append(el('article','card',
    head('Recorded by K0',verdict),
    metrics([['Events in audit',audit.events],['Replayed by K0',audit.replayed],['Differences',differences?.length],['Events in file',events.length]]),
    failed ? box('warning','Review the recorded differences and the audit record below.') : null,
    audit.events!=null && audit.events!==events.length ? box('warning','The number of exported events differs from the count in the audit.') : null,
    el('h3','','Differences'),
    differences?.length ? json(differences) : box('muted',differences ? 'K0 listed no differences.' : 'No differences list was supplied.'),
    el('h3','','Audit record'),json(audit),
    box('note','This offline viewer displays the exported report. It cannot verify subsequent edits to this file.')));
}
function route() {
  pause(); keys=()=>{}; main.replaceChildren();
  const [key,arg,last]=location.hash.slice(1).split('/');
  const page=['tasks','words','commands','verification','audit'].includes(key) ? key : 'events';
  const index=/^\d+$/.test(arg) ? Number(arg) : null;
  for (const a of document.querySelectorAll('nav a')) {
    if(a.hash==='#'+page) a.setAttribute('aria-current','page');
    else a.removeAttribute('aria-current');
  }
  switch(page) {
    case 'tasks': taskPage(index); break;
    case 'words': wordPage(index); break;
    case 'commands': receiptPage(index); break;
    case 'verification': verificationPage(index); break;
    case 'audit': auditPage(); break;
    default: timeline(index,arg==='task' && /^\d+$/.test(last) ? Number(last) : null);
  }
  window.scrollTo(0,0);
}
window.addEventListener('hashchange',route);
window.addEventListener('keydown',e=>keys(e));
document.addEventListener('visibilitychange',()=>{if(document.hidden) pause();});
route();
"""
