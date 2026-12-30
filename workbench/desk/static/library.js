// Resolve only paths present in one of the two deliberately separate inventories.
(() => {
  'use strict';
  const esc=v=>String(v??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
  const link=(path,name)=>'<a href="#contracts/'+esc(path)+'">'+esc(name)+'</a>';
  const detail=(name,value)=>'<details><summary>'+esc(name)+'</summary><pre>'+esc(JSON.stringify(value,null,2))+'</pre></details>';
  const folder=p=>p.slice(0,p.lastIndexOf('/'));
  const protocol=p=>folder(p)+'/protocol.json';
  const id=p=>p.split('/').pop().split('.')[0];
  const area=p=>({kernel:'Kernel contracts',workshop:'External contracts',dispatch:'External contracts',user:'Workspace'}[p.split('/')[0]]||'Demo examples');
  function trail(p){
    let path='';
    return '<div class="lib-trail"><span>'+esc(area(p))+'</span>'+folder(p).split('/').map(n=>{
      path+=n+'/';
      return '<span>›</span>'+link(path+'protocol.json',n);
    }).join('')+'</div>';
  }
  function outline(source,path,all){
    const base=folder(path)+'/';
    const sections=[['Protocols','protocols','/protocol.json'],['Processes','processes','.process.json'],['Rules','rules','.rule.json']];
    const groups=sections.map(([title,key,ending])=>{
      const ids=source[key]||[];
      if(!ids.length)return '';
      return '<h3>'+title+' <small>· '+ids.length+'</small></h3>'+ids.map(name=>{
        const child=base+name+ending;
        const obj=all(child);
        return '<div class="lib-row"><div>'+link(child,name)+'<small>'+esc(obj.definition?.name||obj.name)+'</small></div><span class="tag">'+((source.public||[]).includes(name)?'Public':'Private')+'</span></div>';
      }).join('');
    }).join('');
    const needed=Object.keys(source.requires||{});
    return '<article class="card lib-outline">'+trail(path)+'<h2>'+esc(source.name)+'</h2><div class="path">'+esc(path)+'</div><p>'+esc(source.meaning)+'</p>'+
      (base==='user/'?'<p class="notice info">These entries came with Studio. This demo has no connection to your personal station.</p><h3>Where is my contract?</h3><p>From your own Studio kit directory, use your assigned role and replace PATH with the member address. Add your candidate ID after the path to read a draft.</p><pre>sh rulf author supervisor read PATH</pre><p>For a visual record, follow “Save records before stopping” in the Studio guide and open the exported view locally.</p>':'')+
      '<p class="faint">Public and private describe visibility in this protocol. Appointments control who may act.</p>'+groups+
      (needed.length?'<h3>Required interfaces</h3><div class="lib-required">'+needed.map(k=>link(k,k)).join('')+'</div>'+detail('Required digests',source.requires):'')+
      detail('Protocol declaration',source)+'</article>';
  }
  function demoFlow(main,path,source,step){
    const box=main.querySelector('.lib-chart');
    const graph=window.RulfFlow.draw(source);
    box.appendChild(graph);
    window.RulfFlow.select(graph,step.id);
    const jump=e=>{
      const node=e.target.closest('[data-step]');
      if(!node||e.type==='keydown'&&!['Enter',' '].includes(e.key))return;
      e.preventDefault();
      location.hash='contracts/'+path+'/'+node.dataset.step;
    };
    graph.addEventListener('click',jump);
    graph.addEventListener('keydown',jump);
    const node=graph.querySelector('[aria-pressed=true]');
    if(node){
      const rect=node.getBoundingClientRect(),view=box.getBoundingClientRect();
      box.scrollLeft+=rect.left-view.left+(rect.width-view.width)/2;
      if(rect.bottom>view.bottom)box.scrollTop+=rect.top-view.top+(rect.height-view.height)/2;
    }
  }
  function open(root,hash,b,demo,rules){
    const all=p=>b.members[p]?.source||demo.library[p]?.source||demo.protocols[p];
    try{
      const [url,q]=hash.split('?'),[category,...crumbs]=url.split('/');
      const dest=crumbs.join('/');
      if(category==='builders'||hash==='contracts'||hash==='contracts/' ){
        window.RulfBuilders.show(root,category==='builders'?hash:'builders',demo);
        return;
      }
      const match=dest.match(/^([a-z0-9_./-]+\.json)(?:\/([a-z0-9_-]+))?$/);
      const path=hash==='rules'?'hello/greet.rule.json':match?.[1];
      const source=path&&all(path);
      if(!source||!['rules','contracts'].includes(category))throw Error();
      const stepId=match?.[2], step=source.steps?.find(s=>s.id===(stepId||source.definition.entry));
      if(stepId&&!step)throw Error();
      const record=b.members[path],kind=source.kind;
      if(record&&kind==='process'){
        return window.RulfBuilders.show(root,'builders/'+id(path)+'/'+step.id+(q?'?'+q:''),demo);
      }
      let main;
      if(kind==='protocol')main=outline(source,path,all);
      else if(record){
        const consumers=[];
        for(const [member,m] of Object.entries(b.members))for(const s of m.source.steps||[]){
          if(s.rule===path)consumers.push(link(member+'/'+s.id,id(member)+' / '+s.id));
        }
        const rule=window.RulfBuilders.standalone(path,new URLSearchParams(q).get('view'));
        main='<article class="lib-rule">'+trail(path)+
          (consumers.length?'<div class="lib-used"><small>Bound by</small>'+consumers.join('')+'</div>':'')+rule+'</article>';
      }else{
        let chart='';
        if(step){
          chart='<div class="lib-demo"><div class="lib-chart" aria-label="Demo process"></div><section><div class="label">Selected step</div><h3>'+esc(step.id)+'</h3><p>'+esc(step.meaning)+'</p>'+
            (step.rule?link(step.rule,'Open '+id(step.rule)+' →'):'')+detail('Step declaration',step)+'</section></div>';
        }
        main='<article class="card lib-demo-card">'+trail(path)+rules(path)+chart+'</article>';
      }
      root.innerHTML='<div class="b-hero"><div><h1>Contracts</h1><p>Open a protocol, follow a call or inspect a bound rule.</p></div><div class="b-stamp"><i></i>'+(record?'Recorded Studio installation':'Local demo library')+'</div></div>'+
        '<div class="lib-layout"><aside class="b-index" aria-label="Contract tree"></aside>'+main+'</div>';
      window.RulfTree.mount(root.querySelector('.b-index'),b,demo,path,step?.id);
      if(!record)document.body.classList.add('demo-library');
      if(step)demoFlow(root,path,source,step);
      if(record&&kind==='rule')window.RulfBuilders.filterCases();
      if(stepId && step) root.querySelector('.lib-demo').scrollIntoView({block:'center'});
      else window.scrollTo(0,0);
    }catch(error){
      root.innerHTML='<p>This address is outside the preview. <a href="#contracts">Open Contracts</a></p>';
    }
  }
  window.RulfLibrary={open};
})();
