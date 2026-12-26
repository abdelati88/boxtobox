"""The recording page, served on this Mac only (http://localhost:8799). It hands his recording straight to the factory, so there is no size limit.
/youtube links the channel once: it sends him to Google's own page and takes the answer. /status shows how the factory is doing and /status/<id> how one episode is doing, /status/<id>/look what it looks like, /status/refused the last answers of the AI that our checks did not take, for whoever repairs it."""
import html
import http.server
import json
import os
import threading
import urllib.parse

import analysts
import voice
import weekly
import youtube_auth
from common import ROOT, Stop, load

PORT = 8799
HOSTS = {f'localhost:{PORT}', f'127.0.0.1:{PORT}'}
LIMIT = 600 * 1024 * 1024
BACK = f'http://127.0.0.1:{PORT}/youtube/back'
KINDS = {'video/mp4': 'mp4', 'video/webm': 'webm', 'video/quicktime': 'mov'}
_wake = threading.Event()


def wait(seconds):
    _wake.wait(seconds)
    _wake.clear()


def handler(factory):
    link = {}                                        # the sign-in that is open right now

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
                return self.reply(200, self.now(urllib.parse.parse_qs(url.query).get('id', [''])[0]))
            if url.path == '/status':
                return self.reply(200, factory.health())
            if url.path == '/status/refused':        # answers of the AI that our checks did not take
                path = factory.made_here('refused.json')
                return self.reply(200, load(path) if os.path.exists(path) else [])
            if url.path.startswith('/voice/'):
                return self.read_aloud(*url.path.split('/')[2:4])
            i, _, part = url.path.removeprefix('/status/').partition('/')
            if url.path.startswith('/status/') and i in factory.packs and part in ('', 'look'):
                if not part:
                    return self.reply(200, factory.about(i))
                sheet = factory.look(i)
                if not sheet:
                    return self.reply(202, dict(drawing='ask again in half a minute'))
                with open(sheet, 'rb') as f:
                    return self.reply(200, f.read(), 'image/jpeg')
            if url.path == '/x':
                return self.reply(200, analysts.X_PAGE.encode(), 'text/html; charset=utf-8')
            if url.path == '/youtube':
                return self.to_google()
            if url.path == '/youtube/back':
                return self.from_google({k: v[0] for k, v in urllib.parse.parse_qs(url.query).items()})
            self.reply(404, dict(error='not found'))

        def read_aloud(self, i='', part=''):
            """One line of the script, or all of it, in the voice that shows him the tone."""
            path = voice.file(factory.packs[i], part) if i in factory.packs and (part == 'all' or part.isdecimal()) else ''
            if not os.path.exists(path):
                return self.reply(404, dict(error='no voice yet'))
            with open(path, 'rb') as f:
                self.reply(200, f.read(), 'audio/mp4')

        def tell(self, text):
            self.reply(200, f'<!doctype html><html lang="ar" dir="rtl"><meta charset="utf-8"><title>Box to Box</title><body style="font:600 26px/1.7 system-ui;background:#141b2c;color:#fff2df;display:grid;place-items:center;min-height:90vh;text-align:center;padding:0 24px"><p>{html.escape(text)}</p>'.encode(), 'text/html; charset=utf-8')

        def to_google(self):
            if os.path.exists(youtube_auth.TOKEN):
                return self.tell('قناة يوتيوب مربوطة بالفعل ✓')
            try:
                url, keep = youtube_auth.begin(BACK)
            except Stop as e:
                return self.tell(str(e))
            link.clear()
            link.update(keep)
            self.send_response(302)
            self.send_header('Location', url)
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Length', '0')
            self.end_headers()

        def from_google(self, q):
            keep = dict(link)
            link.clear()                             # one answer per sign-in
            try:
                name = youtube_auth.finish(keep, q.get('state', ''), q.get('code', ''), q.get('error', ''))
            except Stop as e:
                return self.tell(str(e))
            self.tell(f'قناة {name} اتربطت ✓ تقدر تقفل الصفحة.')
            try:
                factory.line.say(f'📺 قناة {name} اتربطت ✓\nمن دلوقتي، بعد ما توافق على أي حلقة هيظهرلك زرار النشر هنا.')
            except Exception as e:                   # the link itself is saved; only the message did not go out
                print('youtube link message:', e, flush=True)

        def now(self, want=''):
            """What he can record now. `want`: "short" for the episode of the day, or one part of the long video; without it, whatever is waiting."""
            with factory.lock:
                j, w = factory.current(), factory.week_state()
                parts = {p['id']: p for p in w['parts']} if w and w['status'] in weekly.WAITING else {}
                rest = dict(week=w, short=dict(title=factory.packs[j['id']]['title'], status=j['status'], seconds=weekly.talk(factory.packs[j['id']])) if j else None)
                if want in parts:
                    j = factory.job(want)
                elif want != 'short' and parts and (not j or j['status'] not in ('sent', 'retake')):
                    j = factory.job(next((i for i, p in parts.items() if p['status'] in ('open', 'again')), next(iter(parts))))
                if not j:
                    return dict(rest, status='none')
                p, part = factory.packs[j['id']], parts.get(j['id'])
                status = dict(open='sent', again='retake', done='retake').get(j['status'], j['status']) if part else j['status']
                wanted = j.get('wanted') if j['status'] in ('retake', 'again') else None
                return dict(rest, id=j['id'], status=status, title=part['name'] if part else p['title'], part=part, voice=voice.ready(p), redo=status == 'retake' and not wanted and bool(j['videos']),
                            lines=[dict(n=i, text=x['text']) for i, x in enumerate(p['lines'], 1) if not wanted or i in wanted])

        def x_key(self):
            size = int(self.headers.get('Content-Length') or 0)
            try:
                factory.keep_x_key(urllib.parse.parse_qs(self.rfile.read(size).decode('ascii', 'replace')).get('token', [''])[0].strip() if size < 4000 else '')
            except Stop as e:
                return self.tell(str(e))
            self.tell('المفتاح اتحفظ على الماك ✓ هبعتلك على تليجرام أول ما أقرا أول بوستات.')

        def do_POST(self):
            url = urllib.parse.urlparse(self.path)
            if not self.trusted() or self.headers.get('Origin') is None or url.path not in ('/api/record', '/x'):
                return self.reply(403, dict(error='local only'))
            if url.path == '/x':
                return self.x_key()
            i = urllib.parse.parse_qs(url.query).get('id', [''])[0]
            size, kind = int(self.headers.get('Content-Length') or 0), (self.headers.get('Content-Type') or '').split(';')[0]
            j = factory.job(i)
            week = factory.job(factory.packs[i]['week']) if i in factory.packs and factory.packs[i]['kind'] == 'part' else None
            if not j or i not in factory.packs or j['status'] not in (('open', 'again', 'done') if week and week['status'] in weekly.WAITING else ('sent', 'retake', 'later')):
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
