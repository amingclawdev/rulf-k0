"""Local example owner. One trusted thread owns one fresh in-memory K0 station."""
import datetime as dt
import hashlib
import inspect
import json
from pathlib import Path
import runpy
import secrets
import shutil
import sys
HERE=Path(__file__).resolve().parent
ROOT=Path('/opt/rulf')
MANIFEST='eb8cd17a7a0278ad0535a7825502c7c01bdeb5ebc8b4d79c209529457b398fb3'
if hashlib.sha256((ROOT/'SHA256SUMS').read_bytes()).hexdigest()!=MANIFEST:
    raise ValueError('Expected the K0 Developer Preview 1 package manifest')
runpy.run_path(str(ROOT/'rulf'))['integrity']()
sys.path[:0]=[str(ROOT/'kernel/src'),str(ROOT/'tools')]
from rf_kernel import service, library
from rf_kernel.kernel import Kernel
from rf_kernel.model_access import ModelHub, Peer
from rf_kernel.supervisor import Access
from rf_kernel.projections import Refused
from station import Station, require

def now():
    return dt.datetime.now(dt.timezone.utc).isoformat()

def sha(data):
    return hashlib.sha256(data).hexdigest()

def install(folder):
    files={}
    target=folder/'example'
    for name in ('hello-rulf','incremental-verification'):
        source=ROOT/'examples'/name
        for part in ('definitions','methods','cases'):
            for src in (source/part).rglob('*'):
                if not src.is_file(): continue
                out=target/src.relative_to(source)
                require(not out.exists(), 'Duplicate member')
                out.parent.mkdir(parents=True,exist_ok=True)
                shutil.copyfile(src,out)
                if part=='definitions':
                    files[str(src.relative_to(source/part))]=json.loads(src.read_bytes())
    return target,files

def refused(fn,expected):
    try:fn()
    except Refused as e:
        require(e.code==expected, f'Unexpected refusal {e.code}')
        return e.code
    raise ValueError('Expected '+expected)

def changed_fields(before,after,prefix=""):
    if before==after:return []
    if type(before) is type(after) is dict:
        result=[]
        for key in sorted(before.keys()|after.keys()):
            child=prefix+"/"+key
            result.extend(changed_fields(before[key],after[key],child) if key in before and key in after else [child])
        return result
    return [prefix]

class Desk:
    def __init__(self,folder):
        self.src,self.files=install(folder)
        self.site=site=Station(folder)
        site.seed(self.src)
        self.k=k=site.kernel
        self.pub=k.published()['commit_oid']
        self.tasks={}
        self.peer=peer=Peer('agent:preview_reader','local-demo','1','desk',secrets.token_hex(8))
        def grant(p):
            if p is peer:return Access(p.actor,True,frozenset(self.tasks))
        self.hub=ModelHub(k,[peer],grant=grant)
        self.reader=self.hub.reader(peer)
        self.pcard=self.reader.register()
        require(self.pcard['publication']==self.pub,'Wrong preparation publication')
        self.proofs={}
        self.add('welcome','hello/welcome.process.json',{'name':'Rulf'},
            'Greet Rulf by name. Keep the name exactly as supplied.',
            'Return the welcome message for the supplied name.','The original name is unchanged in the greeting.')
        packets=json.loads((ROOT/'examples/incremental-verification/packets.json').read_bytes())
        inputs=dict(packets['plan'],rounds=1)
        task=self.add('clock','clock_review/track.process.json',inputs,
            'Check all three segments against a five-second limit. A duration exactly at the limit is allowed. Ask the custodian before adopting the report.',
            'Evaluate one batch of sample clock records and request a separate adoption decision.',
            'Report invalid and late segments. Require the current report ticket for adoption.')
        roles=self.files["clock_review/holders.rule.json"]["definition"]["governs"]["appointments"]["hand_back"]
        self.roles=roles
        opened=self.reader.register(task=task)
        cp=self.reader.describe(opened,'task.checkpoint')['value']
        require(cp['step']=='observe' and cp['holder']=='agent' and roles[self.tasks[task]['process']+'#observe']=='agent:meter','Expected the meter')
        k.hand_back(task,cp['id'],{'packet':packets['rounds'][0]['packet']},actor='agent:meter')
        self.proofs['old_card_after_progress']=refused(lambda:self.reader.describe(opened,'task.checkpoint'),'stale_registration')
        self.proofs['unknown_task']=refused(lambda:self.reader.register(task='unassigned'),'access_denied')
        self.proofs['wrong_mode']=refused(lambda:self.reader.describe(self.pcard,'task.members'),'unknown_key')
        self.home=self.describe_site()
        require(self.home['audit']['ok'] and not self.home['audit']['differences'],'Audit failed')

    def add(self,name,path,inputs,words,goal,criterion):
        k=self.k
        record={'id':name,'text':words,'source':'Synthetic example · K0 developer preview',
                'speaker':'person:owner','said_at':now(),'question':None}
        k.record_words(record,actor='person:owner',owner='person:owner')
        raw=k.word(name)
        require(raw['status']=='active' and raw['digest']==sha(words.encode()) and raw['text']==words,'Original words mismatch')
        requirement={'requirement':goal,'acceptance':[criterion],'cited_words':[words],
             'confirmation':{'words':'Confirmed for this isolated example.', 'at':now()},
             'word_refs':[{'id':name,'digest':raw['digest']}]}
        snapshot=k.assemble(path,publication=self.pub,actor='person:owner')
        plan=self.hub.plan(snapshot,primary=self.peer)
        task=k.start(publication=self.pub,snapshot=snapshot,inputs=inputs,
                     actor='person:owner',requirement=requirement).task
        appointment=self.hub.bind(plan,task=task)
        self.tasks[task]=dict(name=name,process=path,task=task,snapshot=snapshot,
                              word=raw,assignment=appointment)
        return task

    def describe_site(self):
        k=self.k
        docs={key:self.reader.describe(self.pcard,key)['value'] for key in self.pcard['keys']}
        guide=docs['assembly.create']
        signatures={}
        for fn,line in [(Kernel.assemble,guide['signature']), (Kernel.start,guide['start']),
                        (Kernel.record_words,docs['words.record']['signature'])]:
            actual=inspect.signature(fn)
            visible=list(actual.parameters.values())[1:]
            signatures[fn.__name__]=(line=='Kernel.'+fn.__name__+str(actual.replace(parameters=visible)))
        self.proofs['guide_signatures']=signatures
        self.proofs['guide_assembly_parameters']=list(guide['parameters'])
        self.proofs['guide_formats']=docs['schema.contract'].get('formats')
        inventory={}
        for task,item in self.tasks.items():
            reg=self.reader.register(task=task)
            require(reg['snapshot']==item['snapshot'] and reg['publication']==self.pub and
                    reg['assignment']==item['assignment'],'Mismatched assignment')
            for name in ('members','checkpoint','requirement'):
                item[name]=self.reader.describe(reg,'task.'+name)['value']
            r=item['requirement']
            require(r['word_ref_status']=='verified_at_start' and
                    r['record']['word_refs']==[dict(id=item['name'],digest=item['word']['digest'])],
                    'No matching confirmed reference')
            pinned=k.snapshot(item['snapshot'],task_id=task)['members']
            item['readback']={}
            for path in item['members']:
                # Owner-side comparison. Never replace the reader's result with a source.
                member=service.read(k,'member_detail',{'path':path})['data']
                source=self.files[path]
                entry={key:member.get(key) for key in ('state','counts','record_seq','digest','interface_digest','cases_digest')}
                entry['source']=source
                entry['subtree']=library.file_subtree(Path(path).name,(self.src/'definitions'/path).read_bytes())
                require(entry['subtree']==pinned[path]['digest'],'Original member digest changed')
                if member.get('method'):
                    entry['method_digest']=member['method']['digest']
                inventory[path]=entry
                try:
                    val=self.reader.describe(reg,'task.member',path=path)['value']
                    require(val['definition']==self.files[path],'Different original member')
                    item['readback'][path]=dict(status='ok',digest=val['digest'])
                except Refused as e:
                    if e.code!='snapshot_mismatch':raise
                    item['readback'][path]=dict(status=e.code,reason=str(e),
                        same_digest=entry['subtree']==pinned[path]['digest'],
                        changed_fields=changed_fields(source,pinned[path]['file']))
            item['outputs']=k.outputs(task)
            task_info=dict(k.task(task))
            item['state']=task_info['state']
            if item['checkpoint']:
                item['appointed']=self.roles[item['process']+'#'+item['checkpoint']['step']]
            item['seq']=task_info['created_seq']
            item['inputs']=json.loads(task_info['inputs'])
            if item['name']=='welcome':
                require(item['checkpoint'] is None and item['outputs']['outputs']=={'greeting':'Hello, Rulf!','exit':'done'},'Greeting failed')
            else:
                require(item['checkpoint']['holder']=='agent' and self.roles[item['process']+'#confirm']=='agent:custodian' and item['checkpoint']['step']=='confirm','Missing pending review')
        for name in ('hello-rulf','incremental-verification'):
            src=ROOT/'examples'/name
            for f in sorted((src/'cases').rglob('*.json')):
                path=str(f.relative_to(src/'cases'))
                if path in inventory:
                    item=inventory[path]
                    item['cases']=json.loads(f.read_bytes())['cases']
                    # Serve display text as well. JavaScript cannot represent all case integers.
                    item['case_text']={case['id']:json.dumps(case,ensure_ascii=False,indent=2)
                                       for case in item['cases']}
                    method=src/'methods'/(item['source']['definition']['id']+'.py')
                    if 'method_digest' in item and method.is_file():
                        item['method']=method.read_text(encoding='utf8')
        # Protocols describe the demo library. They are not additions to the task's pinned set.
        protocols={p:v for p,v in self.files.items() if p.endswith('/protocol.json')}
        return dict(publication=self.pub,library=inventory,protocols=protocols,tasks=list(self.tasks.values()),checks=self.proofs,
                    origin=json.loads((ROOT/'kernel/SOURCE.json').read_bytes())['upstream_manifest_sha256'],
                    runtime=sys.version.split()[0],audit=k.audit())

    def close(self):
        self.site.close()

