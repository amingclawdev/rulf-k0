// Read only the installation packaged with this preview. Never issue a task or a Studio command.
(() => {
  'use strict';
  let dataset, pending, paths, root, info, svg, zoom=1, display, previous, demo;
  const $ = id=>document.getElementById(id);
  const esc = x=>String(x??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
  const mono = x=>'<code>'+esc(x)+'</code>';
  const pretty = obj=>'<pre>'+esc(typeof obj==='string'?obj:JSON.stringify(obj,null,2))+'</pre>';
  const fold = (label,body)=>'<details><summary>'+esc(label)+'</summary>'+body+'</details>';
  const member = path=>dataset.members[path];
  const short = path=>path.split('/').pop().split('.')[0];
  const nav = (href,text,cls='',extra='')=>'<a class="'+cls+'" href="'+esc(href)+'" '+extra+'>'+esc(text)+'</a>';
  const tick = '<svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true"><path d="m2 7 3 3 7-7" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>';
  const isGood = v=>v?.state==='Verified' && v.counts===true && Number.isInteger(v.record_seq) && v.results.length>0 && v.results.every(r=>r.passed===true);
  const chip = v=>isGood(v)?'<span class="b-ok">'+tick+' Verified</span>':'<span class="b-neutral">'+esc(v?.state||'No separate record')+'</span>';
  const line=(k,v)=>'<div class="b-line"><span>'+esc(k)+'</span><div>'+v+'</div></div>';
  const meta={grow:'Develop a layer and its descendants',expand:'Add one new layer',update:'Revise a member',merge:'Consolidate new members',launch:'Read the current head and expand',create:'Grow first, then evaluate a merge',entry:'Add a layer in the user workspace',revise:'Change a workspace member',independent_review:'Review a proposal independently',person_review:'Request a person’s decision'};
  function validate(data) {
    if(data.format!=='rulf-builders/1'||!data.members||!data.installation)throw Error('Unknown builder archive');
    const index=new Map();
    for(const [path,m] of Object.entries(data.members))if(path.endsWith('.process.json')){
      const id=short(path);
      if(index.has(id) || !m.source?.steps?.length || !m.source.definition)throw Error('Invalid process identity');
      index.set(id,path);
      for(const s of m.source.steps)for(const target of [s.rule,s.call,...gates(s).map(g=>g.process)])if(target&&!data.members[target])throw Error('Missing dependency');
    }

    paths=index;
    return data;
  }
  function gates(s){
    return ['before','after'].flatMap(when=>(s[when]||[]).map(g=>({...g,when})));
  }
  // Paths store every caller so the same process can appear twice, with different selections.
  function readRoute(key){
    const [addr,query]=key.split('?'),bits=addr.split('/').slice(1);
    const trail=[];
    if(!bits.length)bits.push('grow','draw');
    while(bits.length){
      const name=bits.shift(), path=paths.get(name);
      if(!path)throw Error('Unknown contract');
      const m=member(path),id=bits.shift()||m.source.definition.entry;
      const step=m.source.steps.find(s=>s.id===id);
      if(!step)throw Error('Unknown step');
      const last=trail.at(-1)?.step;
      if(last && last.call!==path && !gates(last).some(g=>g.process===path))throw Error('Unknown call path');
      trail.push({name,path,m,id,step});
    }
    const t=trail.at(-1), opt=new URLSearchParams(query), view=opt.get('view')||'step';
    const prefix='#builders/'+trail.slice(0,-1).map(x=>x.name+'/'+x.id+'/').join('');
    const base=prefix+t.name+'/'+t.id;
    return {...t,trail,prefix,base,view};
  }
  const section=(n)=>info.base+'?view='+n;
  const switchStep=(id)=>info.prefix+info.name+'/'+id;
  const child=p=>info.base+'/'+short(p)+'/'+member(p).source.definition.entry;
  function choose(path){
    if(location.hash===path)return;
    else location.hash=path;
  }
  function mount(){
    root.innerHTML='<section class="b-hero"><div><h1>Contracts</h1><p>Open a protocol, follow a call or inspect a bound rule.</p></div>'+
      '<div class="b-stamp"><i></i>Recorded Studio installation</div></section>'+
      '<section class="b-work"><aside class="b-index" aria-label="Contract tree"></aside>'+
      '<section class="b-middle" aria-label="Process graph"><div id="b-trail" class="b-trail"></div><div class="b-toolbar">'+
      '<label for="b-steps">Step</label><select id="b-steps"></select>'+
      '<div class="b-tools"><button id="b-minus" aria-label="Zoom out">−</button><button id="b-scale" aria-label="Reset zoom and center step">100%</button><button id="b-plus" aria-label="Zoom in">+</button></div></div>'+
      '<div id="b-map" aria-label="Flow diagram"></div><div class="b-key"><span>Call</span><span>Rule</span><span>Agent / person</span><small>Double-click a call or rule to open</small></div></section>'+
      '<article class="b-panel" aria-label="Selected contract details"><div id="b-tabs"></div><div id="b-detail"></div></article></section>'+
      '<div class="b-foot"><span>K0 · Contracts preview</span><span id="b-caption"></span><span>Read only · No live Studio connection</span></div>';
    $('b-steps').onchange=e=>choose(switchStep(e.target.value));
    $('b-minus').onclick=()=>resize(zoom-.1);
    $('b-plus').onclick=()=>resize(zoom+.1);
    $('b-scale').onclick=()=>resize(1);
    display=null; previous=null;
  }
  function resize(n){
    zoom=Math.max(.6,Math.min(1.6,Math.round(n*10)/10));
    svg.style.width=(Number(svg.getAttribute('width'))*zoom)+'px';
    svg.style.height=(Number(svg.getAttribute('height'))*zoom)+'px';
    $('b-scale').textContent=Math.round(zoom*100)+'%';
    $('b-minus').disabled=zoom<=.6;$('b-plus').disabled=zoom>=1.6;
    focusStep();
  }
  function focusStep(){
    const viewport=$('b-map');
    if(!viewport||!svg)return;
    const node=[...svg.querySelectorAll('[data-step]')].find(n=>n.dataset.step===info.id);
    if(!node)return;
    const a=node.getBoundingClientRect(),b=viewport.getBoundingClientRect();
    viewport.scrollTop+=a.top-b.top+(a.height-b.height)*.5;
    if(viewport.scrollTop<110*zoom && a.bottom-b.top+viewport.scrollTop<b.height-8)viewport.scrollTop=0;
    viewport.scrollLeft+=a.left-b.left+(a.width-b.width)*.5;
  }
  function graph(){
    const {trail,name,m,id,path}=info;
    const redraw=display!==path || previous?.prefix!==info.prefix;
    const bar=$('b-trail'), more=trail.length>3?'<span>…</span>':'';
    let addr='#builders';
    bar.innerHTML=more+trail.map(({name:n,id:s},i)=>{
      addr+='/'+n+'/'+s;
      return i===trail.length-1?'<strong>'+esc(n)+'</strong>':i<trail.length-3?'':nav(addr,n+' / '+s)+'<span>›</span>';
    }).join('')+'<small>'+m.source.steps.length+(m.source.steps.length===1?' step':' steps')+'</small>';
    if(redraw){
      display=path;
      const holder=$('b-map');
      svg=window.RulfFlow.draw(m.source);
      holder.replaceChildren(svg);
      $('b-steps').replaceChildren(...m.source.steps.map(s=>new Option(s.id,s.id)));
      function activate(event){
        const el=event.target.closest('[data-step]');if(!el)return;
        const key=el.dataset.step, selected=info.id===key;
        if(event.type==='keydown'){
          if(event.key!=='Enter'&&event.key!==' ')return;
          event.preventDefault();
        }
        if(event.type==='dblclick'||(event.type==='keydown'&&selected&&event.key==='Enter')){
          const s=m.source.steps.find(t=>t.id===key);
          if(!selected){choose(switchStep(key));return}
          if(s.call){choose(child(s.call));return}
          if(s.rule){choose(section('rule'));return}
        }
        choose(switchStep(key));
      }
      for(const type of ['click','dblclick','keydown'])svg.addEventListener(type,activate);
    }
    $('b-steps').value=id;
    window.RulfFlow.select(svg,id);
    if(redraw)resize(!previous&&matchMedia('(max-width:550px)').matches?Math.max(.6,Math.floor($('b-map').clientWidth/50.8)/10):zoom);
    else if(previous.id!==id){
      const el=svg.querySelector('[data-step="'+id+'"]'),v=$('b-map').getBoundingClientRect(),r=el?.getBoundingClientRect();
      if(!r||r.top<v.top||r.bottom>v.bottom||r.left<v.left||r.right>v.right)focusStep();
    }
    window.RulfTree.mount(root.querySelector('.b-index'),dataset,demo,path,id);
  }
  function processIntro(){
    return '<div class="b-top"><div class="b-eyebrow">Process</div>'+chip(info.m.verification)+'</div><h2>'+esc(info.name)+'</h2>'+
      '<div class="b-address">'+esc(info.path)+'</div><p>'+esc(meta[info.name])+'</p>';
  }
  function recordLink(m,where){
    const v=m.verification;
    return nav(section(where),isGood(v)?'Event #'+v.record_seq+' · '+v.results.length+' cases passed →':'View evidence scope →','b-evidence-link');
  }
  function ports(s){
    return ['inputs','outputs'].map(group=>{
      const list=s[group]||[];
      return list.length?fold((group==='inputs'?'Inputs':'Outputs')+' · '+list.length,
        list.map(p=>'<div class="b-port">'+mono(p.name)+' <small>'+esc(p.type)+'</small><p>'+esc(p.meaning)+'</p></div>').join('')):'';
    }).join('');
  }
  function detailContract(){
    const {path,m}=info, d=m.source.definition;
    return processIntro()+recordLink(m,'evidence')+
      line('Entry',nav(switchStep(d.entry),d.entry))+line('Exits',esc((d.exits||[]).join(' · ')||'—'))+
      line('Origin',esc(({modified:'Adjusted at install',generated:'Created at install',catalog:'Catalog'})[m.origin]||m.origin))+
      fold('Complete meaning',esc(d.meaning))+ports(d)+fold('Installed declaration',pretty(m.source))+
      (m.raw?fold('Original catalog declaration',pretty(m.raw)):'')+
      (dataset.installation.snapshots[path]?fold('Initial snapshot',mono(dataset.installation.snapshots[path])+'<p>A snapshot fixes members and parameters. It grants no permission to edit.</p>'):'');
  }
  function detailStep(){
    const {step:s,m,id,path}=info, action=dataset.appointments||{};
    const holder=Object.values(action).map(a=>a.hand_back?.[path+'#'+id]).find(Boolean);
    const type=s.call?'Call':s.rule?'Rule':s.role==='agent'?'Agent':'Person';
    const target=s.call?nav(child(s.call),(s.call===path?'Enter recursive call':'Open '+short(s.call))+' →','b-open'):
      s.rule?nav(section('rule'),'Open '+short(s.rule)+' →','b-open'):'';
    const review=gates(s).map(g=>{
      const actor=Object.values(action).map(a=>a.hand_back?.[path+'#'+id+'@'+g.when+':'+g.wrapper]).find(Boolean);
      return line(g.when==='after'?'After':'Before',nav(child(g.process),g.wrapper.replaceAll('_',' ')+' →')+(actor?'<br>'+mono(actor):''));
    }).join('');
    const full=s.meaning||s.name||'', breakAt=full.indexOf('. ');
    const description=full.length>275 && breakAt>0 && breakAt<250
      ? '<p class="b-describe">'+esc(full.slice(0,breakAt+1))+' …</p>'+fold('Full step meaning','<p>'+esc(full)+'</p>')
      : full.length>275 ? fold('Full step meaning','<p>'+esc(full)+'</p>') : '<p class="b-describe">'+esc(full)+'</p>';
    const edges=m.source.definition.routes.filter(e=>e.from===id).map(r=>{
      const step=m.source.steps.find(i=>i.id===r.to);
      return '<div class="b-route">'+mono(r.value??'always')+'<span>→</span>'+(step?nav(switchStep(step.id),step.id):mono(r.to))+'</div>';
    }).join('');
    const st=m.steps?.[id];
    return '<div class="b-top"><div class="b-eyebrow">Step · '+esc(s.role)+'</div><span class="b-label b-'+type.toLowerCase()+'">'+type+'</span></div>'+
      '<h2>'+esc(id)+'</h2>'+description+
      (target?'<div class="b-target"><div class="b-eyebrow">'+(s.call?'Calls process':'Binds rule')+'</div><div class="b-address">'+esc(s.call||s.rule)+'</div>'+target+'</div>':'')+
      (holder?line('Hand-back',mono(holder)):'')+review+
      (edges?'<div class="b-eyebrow b-gap">Routes</div>'+edges:'')+
      '<div class="b-context"><div class="b-eyebrow">'+esc(info.name)+' · Process evidence</div>'+recordLink(m,'evidence')+'</div>'+
      (st?nav(section('step-proof'),'Step evidence · #'+st.record_seq+' →','b-evidence-link'):'<div class="b-muted">No separate verification for this step.</div>')+
      ports(s)+fold('Installed step',pretty(s));
  }
  function detailRule(){
    const path=info.step.rule, m=member(path),d=m.source.definition;
    return '<div class="b-top"><div class="b-eyebrow">Bound rule</div>'+chip(m.verification)+'</div><h2>'+esc(d.name||d.id)+'</h2>'+
      '<div class="b-address">'+esc(path)+'</div>'+recordLink(m,'rule-proof')+'<p class="b-describe">'+esc(d.meaning)+'</p>'+
      (m.method?fold('Method · Python',pretty(m.method)):'')+ports(d)+fold('Installed rule',pretty(m.source));
  }
  function evidence(){
    const rule=info.view==='rule-proof',single=info.view==='step-proof',m=rule?member(info.step.rule):info.m;
    const v=single?m.steps[info.id]:m.verification;
    const addr=rule?info.step.rule:info.path+(single?'#'+info.id:'');
    const source=single?member(info.step.rule):m;

    const scopes=info.standalone?[]:[['evidence','Process'],...(info.m.steps?.[info.id]?[['step-proof','Step']]:[]),...(info.step.rule?[['rule-proof','Rule']]:[])];
    const picker=scopes.length>1?'<div class="b-scopes" aria-label="Verification target">'+scopes.map(([n,t])=>nav(section(n),t,'',info.view===n?'aria-current="page"':'')).join('')+'</div>':'';
    let html=picker+'<div class="b-top"><div class="b-eyebrow">'+(rule?'Rule':single?'Step':'Process')+' evidence</div>'+chip(v)+'</div>'+
      '<h2>'+esc(short(addr.split('#')[0]))+(single?' / '+esc(info.id):'')+'</h2><div class="b-address">'+esc(addr)+'</div>';
    if(!v&&rule)return html+'<p>No separate verification for this rule was recorded at installation.</p>';
    if(!v)return html+'<p>This installation has no separate verification record for this member. Follow the called process to see its own evidence.</p>';
    const cases=source?.cases||[];
    const table=new Map(cases.map(c=>[c.id,c]));
    const passed=v.results.filter(c=>c.passed===true).length;
    const fields=['digest','interface_digest','method_digest','cases_digest'].filter(k=>v[k]!=null).map(k=>'<div class="b-digest"><small>'+esc(k)+'</small>'+mono(v[k])+'</div>').join('');
    const stamp=dataset.installation;
    html+='<div class="b-verdict"><strong>'+passed+' / '+v.results.length+' passed</strong><span>Event #'+esc(v.record_seq)+'</span></div>'+
      '<p class="b-muted">Recorded at installation. These cases cover the named '+(rule?'rule':single?'step':'process')+' and its attachments.</p>'+
      fold('Verification record',fields+pretty(v))+
      fold('Installation & source',pretty({publication:stamp.publication,interpreter:stamp.interpreter,builder_manifest:stamp.manifest,package_manifest:stamp.package_manifest,process:info.path,process_snapshot:stamp.snapshots[info.path]}))+
      '<h3>Cases</h3><label for="b-find" class="b-sr">Filter cases by ID</label><input id="b-find" type="search" autocomplete="off" placeholder="Filter case IDs">'+
      '<div id="b-list">'+v.results.map(c=>'<details data-id="'+esc(c.id)+'"><summary><span class="b-case '+(c.passed===true?'b-passed':'')+'">'+(c.passed===true?tick:'×')+esc(c.id)+'</span></summary>'+
      '<p>Recorded result · '+(c.passed===true?'passed':'failed')+'</p>'+(table.has(c.id)?pretty(source.numeric_text?.[c.id]??table.get(c.id)):'<p>Case text unavailable.</p>')+'</details>').join('')+'</div><small id="b-none" hidden>No matching case ID.</small>';
    return html;
  }
  function panel(){
    const {view,step:s}=info, proof=['evidence','step-proof','rule-proof'].includes(view);
    const tabs=[['step','Step'],['contract','Process'],...(s.rule?[['rule','Rule']]:[]),['evidence','Evidence']];
    $('b-tabs').innerHTML=tabs.map(([key,name])=>nav(section(key),name,'',((proof?'evidence':view)===key?'aria-current="page"':''))).join('');
    const body=$('b-detail');
    body.innerHTML=proof?evidence():view==='rule'?detailRule():view==='contract'?detailContract():detailStep();
    body.scrollTop=0;
    filterCases();
  }
  function filterCases(){
    if($('b-find'))$('b-find').oninput=e=>{
      const val=e.target.value.toLowerCase().trim();let count=0;
      for(const d of $('b-list').children){d.hidden=!d.dataset.id.toLowerCase().includes(val);if(!d.hidden)count++}
      $('b-none').hidden=count!==0;
    };

  }
  async function archive(){
    if(!dataset){
      if(!pending)pending=fetch('/api/builders').then(res=>{if(!res.ok)throw Error('Builder archive unavailable');return res.json()}).then(validate);
      try{dataset=await pending}catch(err){pending=null;throw err}
    }
    return dataset;
  }
  function standalone(path,view){
    info={standalone:true,base:'#contracts/'+path,step:{rule:path},name:short(path)};
    info.view=view==='rule-proof'?'rule-proof':'rule';
    const tabs='<div id="b-tabs">'+nav(section('rule'),'Rule','',info.view==='rule'?'aria-current="page"':'')+
      nav(section('rule-proof'),'Evidence','',info.view==='rule-proof'?'aria-current="page"':'')+'</div>';
    return tabs+'<div id="b-detail">'+(info.view==='rule-proof'?evidence():detailRule())+'</div>';
  }
  function show(target,key,station){
    root=target;demo=station;
    try{
      info=readRoute(key);
      if(!['step','contract','rule','evidence','step-proof','rule-proof'].includes(info.view)||
          (['rule','rule-proof'].includes(info.view)&&!info.step.rule)||
          (info.view==='step-proof'&&!info.m.steps?.[info.id]))throw Error('Unknown view');
    }catch(e){root.innerHTML='This path is outside the builder catalog. <a href="#builders">Open Grow</a>';return}
    const fresh=!root.querySelector('.b-middle #b-map');
    if(fresh)mount();
    graph();panel();
    $('b-caption').textContent=dataset.installation.verifiedCount+' verified targets · '+dataset.installation.cases.toLocaleString('en-US')+' checks · '+Object.keys(dataset.installation.snapshots).length+' initial snapshots';
    if(fresh)window.scrollTo(0,0);
    else if(previous?.prefix!==info.prefix && matchMedia('(max-width:850px)').matches)$('b-trail').scrollIntoView({block:'start'});
    previous=info;
  }
  window.RulfBuilders={archive,show,standalone,filterCases};
})();
