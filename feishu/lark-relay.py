#!/usr/bin/env python3
# Lark bridge HTTP relay (stdlib only) - runs on VPS next to feishu/daemon.py
# Lets Muse (elsewhere) poll inbox and post outbox without SSH.
# GET  /health  -> {"ok": true}
# GET  /inbox   -> [{"message_id":..., "mtime":...}]
# GET  /inbox/<id>.json -> inbox file
# POST /outbox  {"reply_to":..., "kind":"text", "text":..., "chat_id":...} -> writes outbox/<reply_to>.json
# GET  /sent/<id>.json -> sent file if present
# GET  /logs    -> last 50 lines of logs/daemon.log
# Auth: header X-Relay-Token: <TOKEN> or ?token=<TOKEN>. Change TOKEN below before running.
# Run: TOKEN=<your-token> nohup python3 lark-relay.py >> lark-relay.log 2>&1 &
# Port: 8765, bind 0.0.0.0. Open it in VPS firewall / security group.
import json, os, re, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
ROOT = os.path.expanduser('~/lark/feishu')
TOKEN = os.environ.get('RELAY_TOKEN', 'caonima')
PORT = int(os.environ.get('RELAY_PORT', '8765'))
def ok(h, obj, code=200):
    b = json.dumps(obj, ensure_ascii=False).encode()
    h.send_response(code); h.send_header('Content-Type','application/json'); h.send_header('Content-Length',str(len(b))); h.end_headers(); h.wfile.write(b)
def err(h, code, msg):
    ok(h, {'ok': False, 'error': msg}, code)
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _auth(self):
        q = parse_qs(urlparse(self.path).query)
        t = self.headers.get('X-Relay-Token') or (q.get('token',[None])[0])
        return t == TOKEN
    def _read(self, d, name):
        p = os.path.join(ROOT, d, name)
        if not os.path.isfile(p): return None
        with open(p, encoding='utf-8') as f: return json.load(f)
    def do_GET(self):
        if not self._auth(): return err(self, 401, 'bad token')
        u = urlparse(self.path); parts = [x for x in u.path.split('/') if x]
        if parts == ['health']: return ok(self, {'ok': True})
        if parts == ['inbox']:
            d = os.path.join(ROOT, 'inbox')
            out = []
            if os.path.isdir(d):
                for n in sorted(os.listdir(d)):
                    if n.endswith('.json'): out.append({'message_id': n[:-5], 'mtime': int(os.path.getmtime(os.path.join(d,n)))})
            return ok(self, {'ok': True, 'inbox': out})
        if len(parts)==2 and parts[0]=='inbox' and re.fullmatch(r'[A-Za-z0-9_.\-]+', parts[1]):
            o = self._read('inbox', parts[1])
            return ok(self, o) if o is not None else err(self, 404, 'not found')
        if len(parts)==2 and parts[0]=='sent' and re.fullmatch(r'[A-Za-z0-9_.\-]+', parts[1]):
            o = self._read('sent', parts[1])
            return ok(self, o) if o is not None else err(self, 404, 'not found')
        if parts == ['logs']:
            p = os.path.join(ROOT, 'logs', 'daemon.log')
            lines = open(p, encoding='utf-8', errors='replace').read().splitlines()[-50:] if os.path.isfile(p) else []
            return ok(self, {'ok': True, 'lines': lines})
        return err(self, 404, 'unknown')
    def do_POST(self):
        if not self._auth(): return err(self, 401, 'bad token')
        u = urlparse(self.path); parts = [x for x in u.path.split('/') if x]
        if parts != ['outbox']: return err(self, 404, 'unknown')
        try: body = json.loads(self.rfile.read(int(self.headers.get('Content-Length','0') or 0)).decode())
        except Exception as e: return err(self, 400, str(e))
        rid = str(body.get('reply_to') or '')
        if not re.fullmatch(r'[A-Za-z0-9_.\-]+', rid): return err(self, 400, 'bad reply_to')
        if not isinstance(body.get('text'), str) or not body.get('text'): return err(self, 400, 'empty text')
        os.makedirs(os.path.join(ROOT,'outbox'), exist_ok=True)
        tmp = os.path.join(ROOT,'outbox', rid+'.json.tmp')
        dst = os.path.join(ROOT,'outbox', rid+'.json')
        with open(tmp,'w',encoding='utf-8') as f: json.dump({'reply_to':rid,'kind':body.get('kind') or 'text','text':body['text'],'chat_id':body.get('chat_id')}, f, ensure_ascii=False)
        os.replace(tmp, dst)
        return ok(self, {'ok': True, 'written': rid+'.json'})
if __name__ == '__main__':
    if TOKEN == 'CHANGE-ME-RELAY-TOKEN':
        print('Set RELAY_TOKEN env before running', file=sys.stderr); sys.exit(2)
    ThreadingHTTPServer(('0.0.0.0', PORT), H).serve_forever()
