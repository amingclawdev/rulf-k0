"""One clean, local K0 installation. No stored approvals or tasks in the image."""
from pathlib import Path
import hashlib, json, os, shutil, sys, time
HOME = Path(__file__).resolve().parent.parent
ROOT = Path('/opt/rulf') if HOME == Path('/opt/builders') else HOME.parent/'package'
CAT = HOME/'catalog' if ROOT.is_absolute() and ROOT==Path('/opt/rulf') else HOME/'catalog/out'
sys.path[:0] = [str(HOME/'host'), str(ROOT/'kernel/src')]
from rf_kernel import install_access, runner, appointments, canonical
from rf_kernel.kernel import Kernel
from rf_kernel.store import Event, FORMAT
from rf_kernel.loader import load_files
import profile as cfg

INSTALLER = 'agent:installer'
def require(value, why):
    if not value:
        raise ValueError(str(why))

def digest(raw):
    return hashlib.sha256(raw).hexdigest()

def encode(x):
    return canonical.text(x,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()

def save(path,obj):
    raw=encode(obj)+b'\n'
    with path.open('xb') as f:
        f.write(raw)

def manifest():
    card=HOME/'manifest.sha256'
    if not card.exists():
        require(ROOT!=Path('/opt/rulf'),'Incomplete installation')
        return 'source checkout'
    found={}
    for line in card.read_text().splitlines():
        h,p=line.split('  ',1)
        require(p not in found and not p.startswith('/') and '..' not in p.split('/'),p)
        found[p]=h
    got={p.relative_to(HOME).as_posix():digest(p.read_bytes()) for p in HOME.rglob('*')
         if p.is_file() and p!=card}
    require(found==got,'Local installation differs from manifest')
    return digest(card.read_bytes())

def catalog():
    raw=CAT/'definitions'
    files=cfg.provision({f.relative_to(raw).as_posix():f.read_bytes()
                         for f in sorted(raw.rglob('*.json'))})
    tree=load_files(files,strict=True)
    require(files and not tree.errors,tree.errors[:12])
    return files,tree

def indexed(folder,tree):
    # Process cases bind the exact installed declaration. An interface never certifies an outcome.
    index=json.loads((folder/'index.json').read_bytes())
    entries={}
    for e in index['entries']:
        p=e.get('rule') or e['process']
        require(p not in entries,p)
        entries[p]=e
        for key in ('cases','method'):
            if key not in e: continue
            location=folder/e[key]['location']
            require(location.resolve().is_relative_to(folder.resolve()),p)
            require(digest(location.read_bytes())==e[key]['digest'],p)
        if 'rule' in e:
            require(e['interface_digest']==tree.rules[p].interface_digest,p)
            runner.check((folder/e['method']['location']).read_text())
            e['method']['interpreter']=runner.INTERPRETER
        else:
            e['subtree_digest']=tree.subtree[p]
    (folder/'index.json').write_bytes(encode(index))
    return entries

def order(tree,entries):
    seen=set()
    def visit(p):
        if p in seen: return
        seen.add(p)
        for step in tree.processes[p].steps:
            call=tree.steps[step].data.get('call')
            if call: yield from visit(call)
        if p in entries: yield p
    yield from sorted(p for p in entries if p in tree.rules)
    yield from sorted(p for p in tree.steps if tree.steps[p].data.get('rule') in entries)
    for p in sorted(tree.processes): yield from visit(p)

def prepare(work):
    started=time.monotonic()
    stamp=manifest()
    files,tree=catalog()
    project=work/'project'
    shutil.copytree(CAT/'project',project)
    entries=indexed(project,tree)
    k=Kernel(':memory:',host_dir=project,owner=True,permission_contracts=True,upgrade_writers=cfg.WRITERS)
    k.store.append(Event('bootstrap','bootstrap',None,{'format':FORMAT}))
    sign=digest(encode([stamp,{p:digest(v) for p,v in files.items()},entries,cfg.WRITERS,cfg.PRESETS]))
    def begin(label,pub=None):
        t=k.start(label,publication=pub,actor=INSTALLER).task
        seq,h=k.db.execute("SELECT seq,hash FROM event WHERE task_id=? AND kind='task_created'",(t,)).fetchone()
        return t,dict(id=t,created_seq=seq,hash=h)
    def grant(act,targets,**intent):
        return install_access.permit(k,purpose='initial',mandate=sign,task=ticket,
                      actor=INSTALLER,act=act,targets=targets,intent=intent)
    def head(): return k.candidate_head(t)[0]
    def publish(keys):
        args=dict(head=head(),base=k.candidate_base(t))
        with grant('publish',sorted({appointments.package_of(p) for p in keys}),**args):
            k.publish(t,actor=INSTALLER,**args)
    t,ticket=begin('Install public contracts and local appointments')
    for p,b in sorted(files.items()):
        h=head()
        with grant('write',[p],head=h,text=digest(b),**{'for':None}):
            k.write(t,p,b.decode(),actor=INSTALLER,head=h)
    publish(files)
    t,ticket=begin('Verify this installation',k.published()['commit_oid'])
    nodes=list(order(tree,entries))
    counts={}
    for i,p in enumerate(nodes):
        if p in entries:
            e=entries[p]
            h=head()
            with grant('attach',[p],head=h,cases=e['cases']['digest'],method=e.get('method',{}).get('digest')):
                k.attach(t,p,actor=INSTALLER,head=h)
        h=head()
        with grant('verify',[p],head=h):
            ev=k.verify(t,p,actor=INSTALLER,head=h)
        s=k.verification(t,p)
        results=ev['body']['results']
        counts[p]=len(results)
        print(f'{i+1}/{len(nodes)} {p} {len(results)} {s["state"]}',flush=True)
        require(s['counts'],[p,s['reason'],str([x for x in results if not x['passed']])[:500]])
    publish(nodes)
    for p in nodes:
        require(k.verification(None,p)['counts'],'Not verified after publication: '+p)
    pub=k.published()['commit_oid']
    presets={p:k.assemble(p,parameters=params,publication=pub,actor='person:owner')
              for p,params in cfg.PRESETS.items()}
    report=dict(manifest=stamp,mandate=sign,publication=pub,verified=counts,
                cases=sum(counts.values()),snapshots=presets,interpreter=runner.INTERPRETER,
                elapsed_s=round(time.monotonic()-started,3))
    save(work/'installation.json',report)
    print('Assembled',len(presets),'snapshots in',report['elapsed_s'],'seconds',flush=True)
    return k,report
