'use strict';
const $=x=>document.getElementById(x), root=$('app');
const esc=x=>String(x??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
const code=s=>'<code>'+esc(s)+'</code>';
const pre=x=>'<pre>'+esc(typeof x==='string'?x:JSON.stringify(x,null,2))+'</pre>';
const det=(s,b,open='')=>'<details '+open+'><summary>'+s+'</summary>'+b+'</details>';
const facts=rows=>'<div class="facts">'+rows.map(([k,v])=>'<div>'+k+'</div><div>'+v+'</div>').join('')+'</div>';
const link=(h,t)=>'<a href="#'+h+'">'+esc(t)+' →</a>';
const tag=(t,c='')=>'<span class="tag '+c+'">'+esc(t)+'</span>';
const note=(t,c='info')=>'<div class="notice '+c+'">'+t+'</div>';
const sel=(h,t,b,s='')=>'<a class="sel" '+(h===pick?'aria-current="page"':'')+' href="#'+h+'"><div class="row"><strong>'+esc(t)+'</strong>'+s+'</div>'+(b?'<small>'+esc(b)+'</small>':'')+'</a>';
const grid=(a,b)=>'<div class="grid"><aside>'+a+'</aside><article class="card">'+b+'</article></div>';
const head=(t,p,b='')=>'<div class="hero"><div><h1>'+t+'</h1><p>'+p+'</p></div><div class="tags">'+b+'</div></div>';
const entry=(k,h,s,c,status)=>'<div class="row"><div><div class="label">'+esc(k)+'</div><h2>'+esc(h)+'</h2></div>'+tag(s,c)+'</div><div class="path">'+esc(status)+'</div>';
const opts=(list,val)=>list.map(k=>'<option '+(val===k?'selected':'')+'>'+esc(k)+'</option>').join('');
const go=(...l)=>'<div class="actions">'+l.join('')+'</div>';
const title=t=>t.name==='clock'?'Clock review':'Welcome';
let data,pick,gen=0;
function rules(item){
  const lib=data.library,path=item,el=lib[path];
  const {kind,definition:d,steps}=el.source,task=data.tasks.find(t=>t.members.includes(path));
  pick='rules/'+path;
  const ports=(k,list)=>'<div><div class="label">'+k+'</div>'+(list.map(p=>'<code>'+esc(p.name)+' <small>'+esc(p.type)+'</small></code>').join('')||'—')+'</div>';
  const state=el.state==='Verified', status=task.readback[path];
  let body=entry(kind+' / '+path.split('/')[0],d.name,el.state,state?'ok':'',path);
  body+='<p class="desc">'+esc(d.meaning)+'</p>';
  if(d.inputs.length||d.outputs.length)body+='<div class="ports">'+ports('Inputs',d.inputs)+'<i>→</i>'+ports('Outputs',d.outputs)+'</div>';
  if(steps)body+='<h3>Declared steps</h3>'+facts(steps.map(s=>[code(s.id),s.rule?link('rules/'+s.rule,lib[s.rule].source.definition.name):esc(s.role)]));
  if(state)body+=facts([['Verification','Event '+code('#'+el.record_seq)+' · '+el.cases.length+' attached cases'],['Scope','This member and its current attachments in this station.']]);
  if(status.status!=='ok')body+=note('This is the library source. The task reader refused this member with '+code(status.status)+'. '+link('supervisor/'+task.name+'/task.member/'+path,'Inspect the refusal'),'');
  if(el.method)body+=det('Method · Python',pre(el.method),d.id==='greet'?'open':'');
  if(el.cases)body+=det('Cases · '+el.cases.length,el.cases.map(c=>det(esc(c.id),pre(el.case_text[c.id]))).join(''));
  body+=det('Source declaration',pre(el.source))+det('Evidence',pre({state:el.state,verification_event:el.record_seq,source_subtree:el.subtree,method:el.method_digest,cases:el.cases_digest}));
  return body+go(link('tasks/'+task.name,'Open task'),link('words/'+task.name,'Original words'));
}
function tasks(t,words){
  const view=words?'words':'tasks';
  pick=view+'/'+t.name;
  const menu='<h3>'+(words?'Source records':'Task runs')+'</h3>'+[...data.tasks].reverse().map(x=>sel(view+'/'+x.name,title(x),words?'#'+x.word.seq+' · '+x.word.speaker:x.task,words?tag(x.word.status,'ok'):tag(x.state,x.checkpoint?'wait':'ok'))).join('');
  if(words){
    const w=t.word,r=t.requirement.record;
    return head('Original words','Follow the exact text from the event log to the requirement used at task start.',tag('Synthetic records'))+grid(menu,
      entry('Event #'+w.seq,title(t),w.status,'ok',w.source)+'<blockquote class="quote">'+esc(w.text)+'</blockquote>'+
      facts([['Speaker',code(w.speaker)],['Recorded by',code(w.recorder)],['Said at',esc(w.said_at)],['Text SHA-256',code(w.digest)]])+
      '<h3>Confirmed requirement</h3><p>'+esc(r.requirement)+'</p>'+facts([['Acceptance',esc(r.acceptance.join(' '))],['Task reference',tag(t.requirement.word_ref_status,'ok')]])+
      det('Start record and word reference',pre(t.requirement))+det('Original event record',pre(w))+
      go(link('tasks/'+t.name,'Open task'),link('supervisor/'+t.name+'/task.requirement','Read as Supervisor')));
  }
  const steps=t.outputs.steps, cp=t.checkpoint;
  let body=entry('Task created · #'+t.seq,title(t),t.state,cp?'wait':'ok',t.task+'  /  '+t.process);
  body+=cp?note('The report passed its checks. Adoption is waiting at '+code(cp.step)+' for '+code(t.appointed)+'. This view cannot approve it.',''):note('The task returned '+code(t.outputs.outputs.greeting)+' and reached '+code(t.outputs.exit)+'.');
  body+=go(link('words/'+t.name,'View original words'),link('rules/'+t.process,'Process'),link('supervisor/'+t.name,'Supervisor'));
  body+='<h3>Execution history</h3><div class="trace label"><span>Issued</span><span>Step</span><span>Holder</span><span>State</span></div>';
  for(const s of steps){
    const url=data.library[t.process].source.steps.find(x=>x.id===s.step)?.rule;
    body+='<details class="trace"><summary><span class="number">#'+s.issued_seq+'</span><b>'+esc(s.step)+'</b><span>'+esc(s.holder)+'</span>'+tag(s.state,s.state==='open'?'wait':'ok')+'</summary>'+pre(s)+(url?link('rules/'+url,'Bound rule'):'')+'</details>';
  }
  body+=det('Task inputs and pinned snapshot',pre({inputs:t.inputs,snapshot:t.snapshot,publication:data.publication}))+det('Task outputs',pre(t.outputs));
  return head('Tasks','Open a step to see its outputs and the next destination recorded by K0.',tag('1 ended','ok')+tag('1 waiting','wait'))+grid(menu,body);
}
async function api(url,obj){
  const r=await fetch('/api/'+url,obj?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(obj)}:{});
  const a=await r.json();
  if(!r.ok&&r.status!==409)throw Error(a.error);
  return a;
}
async function supervisor(mode,key,path,version){
  const t=data.tasks.find(x=>x.name===mode);
  const card=await api('supervisor/register',t?{task:t.task}:{});
  if(gen!==version)return;
  if(card.error)throw Error(card.error);
  pick='supervisor/'+(t?.name||'prepare');
  const invalid=()=>{if(gen===version)root.innerHTML='<p>This key or member is outside this registration. <a href="#'+pick+'">Open registration</a></p>'};
  if((key&&!card.keys.includes(key))||(path&&key!=='task.member'))return invalid();
  key=key||card.keys[0];
  const menu='<h3>Registration</h3>'+sel('supervisor/prepare','Preparation','Current publication')+'<h3>Appointed tasks</h3>'+[...data.tasks].reverse().map(x=>sel('supervisor/'+x.name,title(x),x.task,tag(x.state,x.checkpoint?'wait':'ok'))).join('')+
    '<div class="asideNote">This local example uses a read-only model identity. No model provider is contacted.</div>';
  let body=entry('Model · '+card.model+' / '+card.version,card.mode==='prepare'?'Preparation':title(t),card.mode, 'ok',card.actor+'  /  '+card.keys.length+' keys');
  body+='<h3>Instruction from K0</h3><div class="notice info">'+esc(card.instruction)+'</div>';
  body+='<div class="split"><label>Key<select id="key">'+opts(card.keys,key)+'</select></label>';
  const arg={card,key};
  if(key==='task.member'){
    const paths=(await api('supervisor/describe',{card,key:'task.members'}));
    if(paths.binding!==card.binding||!Array.isArray(paths.value))throw Error('Cannot read this task’s members');
    if(gen!==version)return;
    if(path&&!paths.value.includes(path))return invalid();
    arg.path=path||paths.value[0];
    body+='<label>Member<select id="path">'+opts(paths.value,arg.path)+'</select></label>';
  }
  body+='<button id="read">Read again</button></div>';
  const reply=await api('supervisor/describe',arg);
  if(gen!==version)return;
  if(!reply.error&&reply.binding!==card.binding)throw Error('Wrong registration binding');
  body+='<h3>Supervisor response</h3>'+pre(reply);
  if(reply.error){
    const check=t?.readback[arg.path];
    body+=note('Workbench note · Stop this read. K0 refused the pinned definition. The library view cannot satisfy a task read.','');
    if(check)body+=det('Owner comparison · separate from the response',pre(check));
  }else if(!t){
    body+=note('Workbench note · These keys describe owner calls. The assembly guide omits the optional members parameter. The format guide lists v2 declarations. These examples also use rf-kernel/1.');
  }else if(key==='task.checkpoint'){
    body+=note(t.checkpoint?'Workbench note · The holder is a role. A separate appointment supplies the identity. This response omits the step inputs.':'Workbench note · This task has ended. There is no open checkpoint.');
  }
  body+=det('Registration card',pre(card))+det('Instruction checks by the workbench',pre(data.checks));
  if(t)body+=go(link('tasks/'+t.name,'Task history'),link('words/'+t.name,'Original words'));
  root.innerHTML=head('Supervisor','Register a read-only view, then query a key with the returned card.',tag('Local peer'))+grid(menu,body);
  $('key').onchange=()=>location.hash=pick+'/'+$('key').value;
  if($('path'))$('path').onchange=()=>location.hash=pick+'/'+key+'/'+$('path').value;
  $('read').onclick=route;
}
async function route(){
 const ver=++gen;
 const hash=location.hash.slice(1)||'contracts';
 const [input,name,key,...rest]=hash.split('?')[0].split('/');
 const section=['tasks','words','supervisor'].includes(input)?input:'contracts';
 const t=name?data.tasks.find(t=>t.name===name):data.tasks[1];
 document.querySelectorAll('nav a,.wb-super').forEach(a=>a.hash==='#'+section?a.setAttribute('aria-current','page'):a.removeAttribute('aria-current'));
 try{
  const archive=await window.RulfBuilders.archive();
  if(ver!==gen)return;
  document.body.classList.toggle('building',section==='contracts');
  document.body.classList.remove('demo-library');
  if(section==='contracts'){
    window.RulfLibrary.open(root,hash,archive,data,rules);
    return;
  }
  document.body.classList.toggle('initial-snapshot',section==='tasks'&&name==='snapshots'&&
    Object.keys(archive.installation.snapshots).some(path=>path.endsWith('/'+key+'.process.json')));
  if((section==='words'&&(!t||key))||(section==='supervisor'&&name&&name!=='prepare'&&!t)){
    root.innerHTML='<p>This record is outside the preview. <a href="#tasks">Open Tasks</a></p>';
    return;
  }
  if(section==='supervisor')await supervisor(name,key,rest.join('/'),ver);
  else if(section==='tasks')root.innerHTML=window.RulfRecords.render(data,archive,hash,tasks);
  else root.innerHTML=tasks(t,true);
  if(ver!==gen)return;
  const choice=document.querySelector('aside [aria-current]');
  if(choice)choice.parentNode.scrollLeft=choice.offsetLeft-choice.parentNode.offsetLeft-6;
  window.scrollTo(0,0);
 }catch(e){if(ver===gen)root.textContent='Could not read the station. Reload the page. '+e.message}
}
api('desk').then(x=>{
 data=x;
 $('footer').innerHTML='<span>K0 · Developer Preview 1 &nbsp; / &nbsp; Python '+esc(data.runtime)+'</span><span>Demo station · Replayed '+data.audit.replayed+' of '+data.audit.events+' events · '+data.audit.differences.length+' differences</span><span>In memory · Resets on restart</span>';
 window.addEventListener('hashchange',route);route();
}).catch(()=>root.textContent='Unable to load the demo. Check the container and reload.');
