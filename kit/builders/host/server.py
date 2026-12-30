"""Local authenticated ports into K0. One command per request. No model or workflow driver."""
import sys, os, socket, struct, secrets, traceback
from pathlib import Path
from datetime import datetime, timezone
sys.path.insert(0,str(Path(__file__).resolve().parent))
from install import prepare, require, cfg, encode, save, digest, HOME, runner, json, time
from rf_kernel import canonical, projections, service, library
from rf_kernel.model_access import ModelHub, Peer
from rf_kernel.supervisor import Access
from viewer import render

ROLES=dict(enumerate(('person:owner','agent:author','agent:reviewer','agent:analyst',
                      'agent:cases','agent:scribe','person:publisher'),10100))
OWNER,AUTHOR,REVIEWER,ANALYST,CASES,SCRIBE,PUBLISHER=ROLES.values()
MANUAL={'guide':'START.md','format':'FORMAT.md','appointments':'APPOINTMENTS.md'}

def now(): return datetime.now(timezone.utc).isoformat()
def unpack(text):
    return canonical.loads(text)
def compact(row):
    if not row: return None
    return {key:row.get(key) for key in ('path','state','counts','record_seq','reason')}

class Studio:
    def __init__(self,work):
        self.work=work
        self.k, self.seed=prepare(work)
        self.seed['last_seq']=self.k.tip()[0]
        self.words={}
        self.runs={}
        self.staged={}
        self.log=[]
        self.history=[]
        self.books=set()
        self.project=work/'project'
        self.peers={a:Peer(a,'local-operator-port','1',a.split(':')[1],secrets.token_hex(12))
                    for a in ROLES.values() if a.startswith('agent:')}
        self.hub=ModelHub(self.k,list(self.peers.values()),
             grant=lambda p:Access(p.actor,True,frozenset(self.runs)) if p is self.peers.get(p.actor) else None)
        self.user=cfg._targets()
        self.nodes=list(self.user['verify'])
        self.remember()
    def pub(self): return self.k.published()['commit_oid']
    def remember(self):
        for p in list(self.seed['verified'])+self.nodes:
            v=compact(self.k.verification(None,p))
            if v['state'] is not None:
                self.history.append(dict(v,publication=self.pub(),seq=self.k.tip()[0]))
    def book(self,c):
        require(c in self.books,'Unknown local carrier')
        return dict(task=c,head=self.k.candidate_head(c)[0],base=self.k.candidate_base(c))
    def cp(self,t):
        require(t in self.runs,'Unknown local run')
        return service.read(self.k,'checkpoint',{'task_id':t})['data']
    def task(self,t):
        require(t in self.runs or t in self.books,'Unknown local task')
        row=dict(self.k.task(t))
        cp=self.k.checkpoint(t) if t in self.runs else None
        return {**{n:row[n] for n in ('id','process','state','exit','created_seq')},
                'checkpoint':{n:cp.get(n) for n in ('step','id','holder','issued_seq')} if cp else None,
                'outputs':self.k.outputs(t)['outputs'] if row['state']=='ended' and row['process'] else None,
                **(self.book(t) if t in self.books else self.runs[t])}
    def supervisor(self,actor,args):
        require(actor in self.peers,'Model port only')
        key=args[0] if args else None
        if key in MANUAL: return (HOME/'manual'/MANUAL[key]).read_text()
        if key=='words': return list(self.words.values())
        if key=='snapshots': return self.seed['snapshots']
        if key=='tasks' and actor!=CASES: return [self.task(t) for t in sorted(self.runs|{c:{} for c in self.books})]
        if key=='catalog':
            return {'workspace':cfg.NAMESPACE,'configured_slots':cfg._cfg['targets'],
                    'entry':cfg.ENTRY,'revision':cfg.REVISE,'targets':self.user,
                    'processes':sorted(self.k.tree(self.k.published()['tree']).processes)}
        if key=='read':
            projections.check_path(args[1])
            if len(args)>2:
                self.book(args[2])
                data=self.k.read_candidate(args[2],args[1])[0]
            else:
                with self.k.store.snapshot():
                    db=self.k.db
                    oid=library.tree_at(db,library.current(db)['tree'],args[1])
                    data=None if oid is None else library.read_file(db,oid)
            return None if data is None else unpack(data)
        if key=='check':
            c=args[1] if len(args)>1 else None
            if c:self.book(c)
            return [compact(self.k.verification(c,p)) for p in self.nodes]
        if key=='result':
            require(actor!=CASES and args[1] in self.runs,'Not assigned')
            return self.k.outputs(args[1])
        if key=='issued':
            require(actor!=CASES,'Not assigned')
            return self.cp(args[1])
        reader=self.hub.reader(self.peers[actor])
        task=args[1] if len(args)>1 else None
        card=reader.register(task=task)
        if not key or key=='register':
            return {'native':card,'local_keys':list(MANUAL)+['words','snapshots','tasks','catalog',
                   'read PATH [CARRIER]','check [CARRIER]','issued TASK','result TASK'],
                   'instruction':'Read supervisor guide first. Use supervisor KEY [TASK [PATH]]. '
                       'Consult supervisor words for confirmed requests. The local keys and transport '
                       'commands are owner-provided additions to the five native preparation keys.'}
        return reader.describe(card,key,**({'path':args[2]} if len(args)>2 else {}))['value']
    def submit(self,actor,kind,p,data):
        require(p in self.user['attach'],'No workspace grant at this path')
        raw=data.encode()
        if kind=='method':
            require(actor==AUTHOR and p.endswith('.rule.json'),'Method author required')
            runner.check(data)
        else:
            require(actor==CASES,'Independent case author required')
            require(unpack(data)['cases'],'Empty suite')
        pub=self.pub()
        d=digest(raw)
        target='submitted/'+d+('.py' if kind=='method' else '.json')
        f=self.project/target
        f.parent.mkdir(exist_ok=True)
        if not f.exists(): f.write_bytes(raw)
        require(digest(f.read_bytes())==d,'Content mismatch')
        self.staged[pub,p,kind]=dict(location=target,digest=d)
        return dict(publication=pub,actor=actor,path=p,kind=kind,digest=d)
    def index(self,c,p):
        pub=self.pub()
        require(self.book(c)['base']==pub and p in self.user['attach'],'Stale or out of scope')
        tree=self.k.tree(self.k.candidate_head(c)[1])
        def get(kind):
            item=self.staged.get((pub,p,kind))
            require(item,'Missing '+kind+' under this publication')
            return item
        if p in tree.rules:
            e=dict(rule=p,interface_digest=tree.rules[p].interface_digest,
                   method=dict(get('method'),language='python',entry='run',interpreter=runner.INTERPRETER))
        else:
            e=dict(process=p,subtree_digest=tree.subtree[p])
        e['cases']=get('cases')
        path=self.project/'index.json'
        index=unpack(path.read_bytes())
        index['entries']=[a for a in index['entries'] if (a.get('rule') or a.get('process'))!=p]+[e]
        tmp=path.with_suffix('.new')
        tmp.write_bytes(encode(index))
        tmp.replace(path)
    def call(self,actor,cmd,a):
        k=self.k
        if cmd=='supervisor': return self.supervisor(actor,a)
        if actor==CASES:
            require(cmd in ('inspect','cases','attach') and (cmd!='inspect' or a[0] in self.books),
                    'Case role is limited to reference material and attachment carriers')
        if cmd=='status': return dict(publication=self.pub(),tip=k.tip(),tasks=[self.task(t) for t in self.runs])
        if cmd=='inspect': return self.task(*a)
        if cmd=='installation': return self.seed
        if cmd=='receipt':
            require(actor in (OWNER,PUBLISHER,ANALYST,REVIEWER,AUTHOR),'Outside your role')
            return self.log
        if cmd=='record':
            require(actor==OWNER,'Owner required')
            wid,text=a
            record=dict(id=wid,text=text,source='Local authoring exercise',speaker=actor,said_at=now(),question=None)
            k.record_words(record,actor=actor,owner=actor)
            self.words[wid]=k.word(wid)
            return self.words[wid]
        if cmd=='carrier':
            require(actor==AUTHOR,'Author required')
            label,=a
            t=k.start(label,actor=actor,publication=self.pub()).task
            self.books.add(t)
            return self.book(t)
        if cmd=='run':
            require(actor==AUTHOR,'Author required')
            p,wid,c,payload=a
            words=self.words[wid]
            require(words['status']=='active','Not active')
            req=dict(requirement=words['text'],cited_words=[words['text']],acceptance=[words['text']],
                confirmation=dict(words='Owner supplied this exercise for local use.',at=words['said_at']),
                word_refs=[dict(id=wid,digest=words['digest'])])
            pub=self.pub()
            inputs=unpack(payload)
            if c=='none':
                require(p in self.user['attach'] and p.endswith('.process.json') and
                        k.verification(None,p)['counts'],'Need a published Verified workspace process')
                carrier=None
            else:
                require(p in (cfg.ENTRY,cfg.REVISE),'Use the commissioned authoring entries')
                carrier={key:v for key,v in self.book(c).items() if key!='base'}
                require(self.book(c)['base']==pub,'Candidate is based on an older publication')
                if p==cfg.REVISE:
                    require(inputs['change']['path'] in self.user['attach'],'Only authorized workspace members may change')
                else:
                    require(inputs['request']['parent']==cfg.NAMESPACE,'Wrong workspace')
            snap=k.assemble(p,parameters=cfg.PRESETS.get(p),publication=pub,actor=actor)
            if pub==self.seed['publication']:
                require(self.seed['snapshots'].get(p)==snap,'Preset changed')
            plan=self.hub.plan(snap,primary=self.peers[actor],readers=tuple(
                peer for person,peer in self.peers.items() if person!=actor and person!=CASES))
            start=k.start(snapshot=snap,inputs=inputs,publication=pub,actor=actor,requirement=req,carrier=carrier)
            t=start.task
            self.runs[t]=dict(snapshot=snap,word=wid,carrier=c,publication=pub)
            self.hub.bind(plan,task=t)
            return self.task(t)
        if cmd=='write':
            require(actor==SCRIBE,'Appointed scribe required')
            t,cpid,n,h=a
            cp=self.cp(t)
            require(cp and cp['id']==cpid,'Not the current checkpoint')
            records=[x['writes'] for x in cp['inputs'].values() if type(x)==dict and type(x.get('writes'))==list]
            require(len(records)==1 and 0<=int(n)<len(records[0]),'No such proposed item')
            item=records[0][int(n)]
            c=self.runs[t]['carrier']
            path=item['path']
            content=item['content']
            text=canonical.canonical_bytes(content).decode() if content is not None else None
            ev=k.write(c,path,text,actor=actor,head=h,for_={'task':t,'checkpoint':cpid})
            raw,updated=k.read_candidate(c,path)
            require(raw== (None if text is None else text.encode()), 'Committed bytes differ. Stop.')
            return dict(self.book(c),seq=ev['seq'],path=path,content_digest=digest(raw) if raw else None)
        if cmd=='hand':
            t,cpid,reason,payload=a
            require(actor in (REVIEWER,ANALYST,SCRIBE,AUTHOR) and reason.strip(),'Need appointed role and reason')
            require(self.cp(t)['id']==cpid,'Stale checkpoint')
            k.hand_back(t,cpid,unpack(payload),actor=actor)
            return self.task(t)
        if cmd in ('method','cases'): return self.submit(actor,cmd,*a)
        if cmd in ('attach','verify'):
            c,p,h=a
            require(h==self.book(c)['head'],'Wrong candidate head')
            if cmd=='attach':
                require(actor==CASES,'Case custodian required')
                self.index(c,p)
                ev=k.attach(c,p,actor=actor,head=h)
            else:
                require(actor==ANALYST,'Analyst required')
                ev=k.verify(c,p,actor=actor,head=h)
            reply=dict(self.book(c),seq=ev['seq'],verification=compact(k.verification(c,p)))
            if cmd=='verify': reply['results']=ev['body']['results']
            return reply
        if cmd=='publish':
            c,h=a
            require(actor==PUBLISHER and self.book(c)['head']==h,'Need publisher and exact reviewed head')
            paths=[r[0] for r in k.db.execute('SELECT address FROM candidate_attach WHERE task=?',(c,))]
            if paths and not k.db.execute("SELECT 1 FROM event WHERE task_id=? AND kind='node_written'",(c,)).fetchone():
                for p in self.nodes:
                    if k.verification(c,p)['kind'] is not None:
                        require(k.verification(c,p)['counts'],'Evidence publication lacks verification of '+p)
            k.publish(c,actor=actor,head=h,base=k.candidate_base(c))
            self.remember()
            return dict(publication=self.pub(),nodes=[compact(k.verification(None,p)) for p in self.nodes])
        if cmd=='audit':
            require(actor!=CASES,'Not assigned')
            return k.audit()
        if cmd=='export':
            require(actor==OWNER,'Only owner exports')
            return self.export()
        raise ValueError('Unknown operation')
    def export(self):
        k=self.k
        audit=k.audit()
        require(audit['ok'] and not audit['differences'],'Replay differs, keep station for inspection')
        events=[]
        for row in k.db.execute('select seq,kind,task_id,actor,hash,body from event order by seq'):
            e=dict(row)
            e['body']=unpack(e['body']) if e['seq']>self.seed['last_seq'] else None
            events.append(e)
        data=dict(installation=self.seed,audit=audit,events=events,words=list(self.words.values()),
            tasks=[self.task(t) for t in [*self.books,*self.runs]],commands=self.log,qualifications=self.history)
        dest=self.work/('view-'+secrets.token_hex(5))
        dest.mkdir()
        save(dest/'evidence.json',data)
        (dest/'index.html').write_text(render(data))
        return dict(folder=str(dest),events=len(events),audit=audit)
    def serve(self,stream,actor):
        args=unpack(stream.makefile('rb').readline(2**20+1))
        require(type(args)==list and all(type(x)==str for x in args),'Expected text arguments')
        cmd,*a=args
        info=dict(actor=actor,action=cmd,at=now(),request=digest(encode(args)),start=self.k.tip()[0])
        if cmd=='hand' and len(a)==4:info.update(reason=a[2],task=a[0],checkpoint=a[1])
        try:
            value=self.call(actor,cmd,a)
            reply=dict(ok=True,value=value)
            if cmd in ('method','cases'): info.update(value)
        except Exception as exc:
            reply=dict(ok=False,value=dict(error=type(exc).__name__,message=str(exc),code=getattr(exc,'code',None),
                   path=getattr(exc,'path',None),tip=self.k.tip(),warning='Check receipts before any further action.'))
            traceback.print_exc()
        info.update(ok=reply['ok'],seq=self.k.tip()[0],finished=now())
        if cmd not in ('supervisor','status','inspect','receipt','installation'):
            self.log.append(info)
            with (self.work/'receipts.jsonl').open('ab') as f:f.write(encode(info)+b'\n')
        stream.sendall(encode(reply)+b'\n')

def main():
    os.umask(0o077)
    work=Path('/tmp/records')
    work.mkdir(mode=0o700)
    studio=Studio(work)
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as server:
        server.bind('/tmp/client.sock')
        os.chmod('/tmp/client.sock',0o660)
        server.listen(8)
        Path('/tmp/ready').touch()
        print('Ready for local requests',flush=True)
        while True:
            stream,_=server.accept()
            with stream:
                try:
                    stream.settimeout(60)
                    uid=struct.unpack('3i',stream.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))[1]
                    studio.serve(stream,ROLES[uid])
                except Exception:
                    traceback.print_exc()
if __name__=='__main__': main()
