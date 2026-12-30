"""An example of the two read-only tools a host might expose to an appointed model."""
import json
from urllib.request import Request,build_opener,ProxyHandler
from urllib.error import HTTPError
opener=build_opener(ProxyHandler({}))
def request(url,body=None):
    data=None if body is None else json.dumps(body).encode()
    req=Request('http://127.0.0.1:8080'+url,data,{'Content-Type':'application/json'})
    try:
        with opener.open(req,timeout=10) as r:return json.load(r)
    except HTTPError as e:
        if e.code!=409:raise
        return json.load(e)

def register(**selection):
    return request('/api/supervisor/register',selection)

def describe(card,key,**args):
    value=request('/api/supervisor/describe',dict(card=card,key=key,**args))
    if 'error' in value:raise RuntimeError(value['error'])
    if value['key']!=key or value['binding']!=card['binding']:raise ValueError('Wrong binding')
    return value['value']

if __name__=='__main__':
    prep=register()
    print(prep['instruction'])
    for key in prep['keys']:
        print(key,json.dumps(describe(prep,key)))
    for example,task in request('/api/tasks').items():
        reg=register(task=task)
        print(example,task,reg['instruction'])
        for key in ('task.checkpoint','task.requirement'):
            print(key,json.dumps(describe(reg,key)))
        paths=describe(reg,'task.members')
        print('task.members',paths)
        for path in paths:
            try:
                member=describe(reg,'task.member',path=path)
                print(path,member['digest'])
            except RuntimeError as exc:
                if str(exc)!='snapshot_mismatch':raise
                print(path,'REFUSED',str(exc))
