"""One local request without an actor field. The server reads Unix peer credentials."""
import sys, socket, json
argv=sys.argv[1:]
if not argv: argv=['supervisor']
if argv[-1]=='-':
    argv[-1]=sys.stdin.read(2**20+1)
with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as sock:
    sock.connect('/tmp/client.sock')
    sock.sendall(json.dumps(argv,ensure_ascii=False).encode()+b'\n')
    sock.shutdown(socket.SHUT_WR)
    msg=sock.makefile('rb').readline()
    if not msg: raise SystemExit('No receipt. Check status, do not resend.')
    result=json.loads(msg)
    value=result['value']
    print(value if isinstance(value,str) else json.dumps(value,ensure_ascii=False,indent=2))
    if not result['ok']: sys.exit(1)
