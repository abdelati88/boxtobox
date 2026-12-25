"""The recording page, served on this Mac only (http://localhost:8799). It hands his recording straight to the factory, so there is no size limit."""
import http.server
import json
import os
import threading
import urllib.parse

from common import ROOT

PORT = 8799
HOSTS = {f'localhost:{PORT}', f'127.0.0.1:{PORT}'}
LIMIT = 600 * 1024 * 1024
KINDS = {'video/mp4': 'mp4', 'video/webm': 'webm', 'video/quicktime': 'mov'}
_wake = threading.Event()


def wait(seconds):
    _wake.wait(seconds)
    _wake.clear()


def handler(factory):
    class Page(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def reply(self, code, body, kind='application/json; charset=utf-8'):
            data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header('Content-Type', kind)
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Frame-Options', 'DENY')
            self.end_headers()
            self.wfile.write(data)

        def trusted(self):                           # another web page must not be able to talk to this server
            origin = self.headers.get('Origin')
            return self.headers.get('Host') in HOSTS and (origin is None or origin.removeprefix('http://') in HOSTS)

        def do_GET(self):
            if not self.trusted():
                return self.reply(403, dict(error='local only'))
            url = urllib.parse.urlparse(self.path)
            if url.path == '/':
                with open(os.path.join(ROOT, 'tools', 'recorder.html'), 'rb') as f:
                    return self.reply(200, f.read(), 'text/html; charset=utf-8')
            if url.path == '/font.woff2':
                with open(os.path.join(ROOT, 'public', 'cairo-latin.woff2'), 'rb') as f:
                    return self.reply(200, f.read(), 'font/woff2')
            if url.path == '/api/now':
                return self.reply(200, self.now())
            self.reply(404, dict(error='not found'))

        def now(self):
            with factory.lock:
                j = factory.current()
                if not j:
                    return dict(status='none')
                p = factory.packs[j['id']]
                wanted = j.get('wanted') if j['status'] == 'retake' else None
                return dict(id=j['id'], status=j['status'], title=p['title'], redo=j['status'] == 'retake' and not wanted and bool(j['videos']),
                            lines=[dict(n=i, text=x['text']) for i, x in enumerate(p['lines'], 1) if not wanted or i in wanted])

        def do_POST(self):
            url = urllib.parse.urlparse(self.path)
            if not self.trusted() or self.headers.get('Origin') is None or url.path != '/api/record':
                return self.reply(403, dict(error='local only'))
            i = urllib.parse.parse_qs(url.query).get('id', [''])[0]
            size, kind = int(self.headers.get('Content-Length') or 0), (self.headers.get('Content-Type') or '').split(';')[0]
            j = factory.waiting()
            if not j or j['id'] != i:
                return self.reply(409, dict(error='الحلقة دي مش مستنية تسجيل دلوقتي. حدّث الصفحة.'))
            if kind not in KINDS or not 20_000 < size < LIMIT:
                return self.reply(400, dict(error='التسجيل طلع فاضي. جرّب تاني.'))
            folder = os.path.join(factory.home, i)
            os.makedirs(folder, exist_ok=True)
            path = os.path.join(folder, f'rec_{len(j["videos"]) + 1}.{KINDS[kind]}')
            left = size
            with open(path + '.part', 'wb') as f:
                while left > 0:
                    chunk = self.rfile.read(min(1 << 20, left))
                    if not chunk:
                        break
                    f.write(chunk)
                    left -= len(chunk)
            if left:
                os.remove(path + '.part')
                return self.reply(400, dict(error='التسجيل موصلش كامل. دوس ابعت تاني.'))
            os.replace(path + '.part', path)
            factory.add_video(i, path)
            _wake.set()
            self.reply(200, dict(ok=True))

    return Page


def serve(factory, port=PORT):
    s = http.server.ThreadingHTTPServer(('127.0.0.1', port), handler(factory))
    s.daemon_threads = True
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s
