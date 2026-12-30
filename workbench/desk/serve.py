"""Loopback preview of two in-memory examples. No general kernel command endpoint."""
from http.server import HTTPServer,BaseHTTPRequestHandler
import hashlib, json
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from desk import Desk, Refused, HERE

FILES={'/library.css':('library.css','text/css'),
       '/library.js':('library.js','text/javascript'),
       '/records.css':('records.css','text/css'),
       '/records.js':('records.js','text/javascript'),
       '/contract-tree.css':('contract-tree.css','text/css'),
       '/contract-tree.js':('contract-tree.js','text/javascript'),
       '/flow.js':('flow.js','text/javascript'),'/builders.js':('builders.js','text/javascript'),
       '/flow.css':('flow.css','text/css'),'/builders.css':('builders.css','text/css'),
       '/':('index.html','text/html'),'/desk.js':('desk.js','text/javascript'),
       '/style.css':('style.css','text/css'),'/mark.svg':('mark.svg','image/svg+xml'),
       '/icon.svg':('icon.svg','image/svg+xml')}
class App(BaseHTTPRequestHandler):
    server_version='RulfDesk/1'
    sys_version=''
    timeout=5
    def log_message(self,*args):pass

    def respond(self,code,payload,mime='application/json'):
        data=payload if isinstance(payload,bytes) else json.dumps(payload,ensure_ascii=False,allow_nan=False).encode()
        self.send_response(code)
        self.send_header("Cache-Control","no-store")
        self.send_header("Content-Type",mime+"; charset=utf-8")
        self.send_header("Content-Length",str(len(data)))
        self.send_header("Content-Security-Policy","default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Cross-Origin-Resource-Policy","same-origin")
        self.end_headers()
        if self.command!='HEAD':
            self.wfile.write(data)
    def local(self):
        host=self.headers.get('Host','')
        origin=self.headers.get('Origin')
        return host.split(':')[0] in ('127.0.0.1','localhost') and (origin is None or origin=='http://'+host)
    def do_GET(self):
        if not self.local():return self.respond(403,dict(error='loopback_only'))
        if self.path in FILES:
            name,mime=FILES[self.path]
            return self.respond(200,(HERE/'static'/name).read_bytes(),mime)
        if self.path=='/api/builders':return self.respond(200,self.server.builders)
        data=self.server.desk.home
        if self.path=='/api/desk':return self.respond(200,data)
        if self.path=='/api/tasks':
            return self.respond(200,{t['name']:t['task'] for t in data['tasks']})
        if self.path=='/health':return self.respond(200,dict(ready=True,events=data['audit']['events']))
        self.respond(404,dict(error='not_found'))
    do_HEAD=do_GET
    def do_POST(self):
        if not self.local():return self.respond(403,dict(error='loopback_only'))
        reader=self.server.desk.reader
        if self.headers.get_content_type()!='application/json':
            return self.respond(415,dict(error='expected_json'))
        try:
            n=int(self.headers.get('Content-Length','0'))
            if not 0<n<=16384:raise ValueError()
            x=json.loads(self.rfile.read(n).decode())
            if type(x)!=dict:raise ValueError()
            if self.path=='/api/supervisor/register':
                if set(x) not in (set(),{'task'}) or type(x.get('task',''))!=str:raise ValueError()
                answer=reader.register(**x)
            elif self.path=='/api/supervisor/describe':
                if set(x) not in ({'card','key'},{'card','key','path'}) or type(x['card'])!=dict:raise ValueError()
                answer=reader.describe(**x)
            else:return self.respond(404,dict(error='not_found'))
            self.respond(200,answer)
        except Refused as e:
            self.respond(409,dict(error=e.code,message=str(e)))
        except (ValueError,TypeError,KeyError,RecursionError):
            self.respond(400,dict(error='bad_request'))

if __name__=='__main__':
    with TemporaryDirectory() as d:
        # A frozen read-only example, independent of the visitor's two in-memory tasks.
        bundle=(HERE/'builders.json').read_bytes()
        if hashlib.sha256(bundle).hexdigest()!=(HERE/'builders.sha256').read_text().strip():
            raise ValueError('Builder evidence differs from this Workbench package')
        desk=Desk(Path(d))
        try:
            with HTTPServer(('0.0.0.0',8080),App) as http:
                http.desk=desk
                http.builders=bundle
                print('K0 desk ready. Use the loopback port in compose.yaml.',flush=True)
                http.serve_forever()
        finally:desk.close()
