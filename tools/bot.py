"""Everything the bot says, and the thin line to n8n. n8n only carries messages; all decisions are made on the Mac."""
import json
import os
import subprocess
import time
import urllib.error
import urllib.request
import zoneinfo

from common import Stop, load

CONFIG = os.path.expanduser(os.environ.get('B2B_CONFIG', '~/.config/box-to-box'))
PAGE = 'http://localhost:8799'
CAIRO = zoneinfo.ZoneInfo('Africa/Cairo')


def config():
    path = os.path.join(CONFIG, 'worker.json')
    if not os.path.exists(path):
        raise SystemExit(f'Missing {path}. Run install.sh first.')
    return load(path)


class Line:
    """Talks to the n8n workflow. Every request carries this Mac's own key, which the owner approved in Telegram."""

    def __init__(self, cfg):
        self.base, self.key = cfg['base'].rstrip('/'), cfg['key']

    def ask(self, path, data, raw=False, timeout=60):
        req = urllib.request.Request(f'{self.base}/{path}', data=json.dumps(data, ensure_ascii=False).encode(),
                                     headers={'Content-Type': 'application/json', 'x-worker-key': self.key, 'User-Agent': 'box-to-box'})
        for left in (2, 1, 0):
            try:
                with urllib.request.urlopen(req, timeout=timeout) as r:
                    body = r.read()
                return body if raw else json.loads(body or b'{}')
            except urllib.error.HTTPError as e:
                if e.code < 500 or not left:         # 4xx will not get better by asking again
                    raise
            except urllib.error.URLError:
                if not left:
                    raise
            time.sleep(3)

    def say(self, text, buttons=()):
        """buttons: rows of (label, data): none, or exactly two, because the n8n nodes have fixed places for them."""
        assert sum(map(len, buttons)) in (0, 2)
        return self.ask('send', dict(text=text, buttons=[[dict(text=t, data=d) for t, d in row] for row in buttons]))

    def video(self, path, caption, buttons, wide=False):
        """curl streams the file, so a 40 MB video does not sit in memory. The key goes in through stdin, not the command line.
        buttons: one row with one and one with two, because the n8n node has fixed places for them. Telegram believes the size that it is told."""
        assert [len(r) for r in buttons] == [1, 2]
        rows = json.dumps([[dict(text=t, data=d) for t, d in row] for row in buttons], ensure_ascii=False)
        self.upload('video', f'video=@{path};type=video/mp4', caption=caption, buttons=rows, width=1920 if wide else 1080, height=1080 if wide else 1920)

    def voice(self, path, caption, title):
        self.upload('voice', f'audio=@{path};type=audio/mp4;filename="script.m4a"', caption=caption, text=title)

    def upload(self, where, file, **words):
        said = [x for k, v in words.items() for x in ('--form-string', f'{k}={v}')]
        p = subprocess.run(['curl', '-sS', '-m', '600', '--fail-with-body', '-H', '@-', *said, '-F', file, f'{self.base}/{where}'], input=f'x-worker-key: {self.key}\n', capture_output=True, text=True)
        if p.returncode:
            raise RuntimeError(f'the {where} did not reach n8n: ' + (p.stdout or p.stderr)[-300:])

    def fetch(self, file_id, out):
        data = self.ask('file', dict(file_id=file_id), raw=True, timeout=300)
        if len(data) < 1000:
            raise Stop('الملف وصل ناقص. ابعته تاني.')
        with open(out, 'wb') as f:
            f.write(data)
        return out


def short_rows(text, most=5):
    """Rows of a few words, so his eyes do not travel while he reads. tools/recorder.html does the same."""
    clauses, rows, out = [[]], [], []
    for w in text.split():
        clauses[-1].append(w)
        if w[-1] in '.?!,:;':
            clauses.append([])
    for c in filter(None, clauses):
        parts, i = -(-len(c) // most), 0
        for k in range(parts):
            n = -(-(len(c) - i) // (parts - k))
            rows.append(c[i:i + n])
            i += n
    for r in rows:
        if out and 1 in (len(out[-1]), len(r)) and len(out[-1]) + len(r) <= most:
            out[-1] = out[-1] + r                    # no word stands alone
        else:
            out.append(r)
    return [' '.join(r) for r in out]


def script(pack, only=None):
    return '\n\n'.join(f'{i}. ' + '\n'.join(short_rows(x['text'])) for i, x in enumerate(pack['lines'], 1) if only is None or i in only)


def card(pack, again=False):
    """Today's episode, ready to read."""
    head = '⏳ لسه مستنية تسجيلك' if again else dict(match='⚽️ حلقة ماتش', topic='🧠 حلقة النهارده').get(pack['kind'], '☀️ حلقة النهارده')
    look = ''
    if pack.get('look'):                             # written from match reports: he sees the goal once before he says it
        sites = '، '.join(dict.fromkeys(p['site'] for p in pack.get('pages', [])))
        look = f'👀 الأول شوف الجول نص دقيقة واتأكد إن الكلام مظبوط:\n{pack["look"]}\n(كتبتها من {sites}. أماكن اللاعيبة تقريبية)\n\n'
    elif pack['kind'] == 'topic':
        look = f'📚 المعلومات من {"، ".join(dict.fromkeys(p["site"] for p in pack.get("pages", [])))}. والرسم مثال للفكرة، مش لقطة من ماتش.\n\n'
    if (pack.get('idea') or {}).get('items'):
        look = f'💡 الموضوع ده بيتكلم عنه: {"، ".join(list(dict.fromkeys(x["name"] for x in pack["idea"]["items"]))[:4])}\n\n{look}'
    text = (f'{head}: {pack["title"]}\n{pack["why"]}\n\n{look}📖 اقرا السطور دي بصوتك:\n\n{script(pack)}\n\n'
            f'🎙 التسجيل من الماك: {PAGE}\n(الكلام بيظهر تحت الكاميرا سطر سطر)\nأو صوّر بالموبايل وابعت الفيديو هنا.')
    return dict(id=pack['id'], text=text, buttons=[[dict(text='🔁 حلقة تانية', data=f'next:{pack["id"]}'), dict(text='⏭ مش النهارده', data=f'skip:{pack["id"]}')]])


def retake(pack, lines, unclear=()):
    text = f'محتاج منك تسجيل قصير كمان. السطور دي مسمعتهاش:\n\n{script(pack, set(lines))}'
    if unclear:
        text += f'\n\nودي مش واضحة قوي، عيدها بالمرة:\n\n{script(pack, set(unclear))}'
    return text + f'\n\nسجّل السطور دي بس، من {PAGE} أو ابعت فيديو هنا.'


def review(pack, r):
    text = f'🎬 {pack["title"]}\n{r["seconds"]:.0f} ثانية، والفحص عدّى.'
    if r.get('unclear'):
        text += '\n\n👂 السطر ده مش واضح قوي:\n' + script(pack, set(r['unclear'])) + '\nلو مش عاجبك دوس "أعيد سطر".'
    if 'lips' in r.get('notes', []):
        text += '\n\n👄 مش متأكد إن الشفايف مظبوطة مع الصوت. بص عليها قبل ما توافق.'
    return text


def credits(rows):
    """Who took the photos: photographer, licence and link, every photo once."""
    rows = list({r['link']: r for r in rows or ()}.values())
    if not rows:
        return ''
    more = {r['licence']: r['licence_url'] for r in rows if r['licence_url']}
    return 'Photos from Wikimedia Commons, all cropped:\n' + '\n'.join(f'{r["name"]}: {r["by"]}, {r["licence"]}, {r["link"]}' for r in rows) + ('\nLicences: ' + ', '.join(f'{k} {v}' for k, v in more.items()) if more else '')


def package(pack, chapters=None, photos=()):
    """Title and description for YouTube. `chapters` are there for the long video: YouTube makes a list out of them. `photos` are the credits from photos.picture().
    YouTube takes 5000 bytes. If that is too little, our own text gets shorter, never the credits: the photographers have a right to them."""
    tags = ' '.join(pack['hashtags'])
    text = pack['description'] if not chapters else '\n\n'.join([pack['theme'], '\n'.join(chapters), pack['description'].removeprefix(pack['theme']).strip()])
    thanks = credits(photos)
    room, size = 4800 - len(f'\n\n{thanks}\n\n{tags}'.encode()), lambda t: len(t.encode())
    if size(text) > room:
        text = text.encode()[:max(0, room - 4)].decode(errors='ignore').rsplit(' ', 1)[0] + ' …'
    if thanks:
        text += '\n\n' + thanks
    return dict(title=pack['title'], description=f'{text}\n\n{tags}', hashtags=pack['hashtags'], language='en', short=not chapters)


def week_card(pack, parts=None):
    """The long video: what it is about and how he records it. `parts` are his jobs, once he has begun."""
    sign = dict(open='○', recorded='⏳', again='❗️', done='✅')
    rows = '\n'.join(f'{sign[p["status"]] + " " if parts else ""}{k}. {n}' for k, (n, p) in enumerate(zip(pack['names'], parts or pack['names']), 1))
    left = sum(p['status'] in ('open', 'again') for p in parts) if parts else 0
    how = (f'فاضل {left} من {len(parts)}.' if left else 'كل الأجزاء اتسجلت.') if parts else f'حوالي 7 دقايق، وهتسجّله على {len(pack["parts"])} أجزاء صغيرين، كل جزء حوالي دقيقة. سجّل جزء أو اتنين في اليوم، مش لازم مرة واحدة.'
    rest = [('👀 شوف الأجوال الأول', pack['looks']), ('👀 الصفحات اللي اتكلمت عن الموضوع', pack.get('talk', []))]
    look = '' if parts else ''.join(f'\n\n{head}:\n' + '\n'.join(f'{x["name"]}: {x["url"]}' for x in some) for head, some in rest if some)
    return (f'🎬 الفيديو الطويل بتاع الأسبوع: {pack["title"]}\n{pack["why"]}\n\n{how}\n\n{rows}{look}\n\n🎙 التسجيل من الماك: {PAGE}\nدوس "الفيديو الطويل" فوق. كل جزء بيتركّب لوحده، ولما يخلصوا بجمّعهم وأبعتلك الفيديو توافق عليه.')


def week_review(pack, r, weak=()):
    """The caption under the finished long video. Telegram has room for 1024 letters there."""
    text = f'🎬 {pack["title"]}\n{int(r["seconds"]) // 60}:{int(r["seconds"]) % 60:02d} دقيقة، والفحص عدّى. دي نسخة صغيرة للمشاهدة، واللي هيترفع على يوتيوب بالجودة الكاملة.'
    rows = '\n\n' + '\n'.join(r['chapters'])
    text += rows if len(text + rows) < 1000 else ''
    for k, x in enumerate(weak):
        x = ('\n\nبص على دول، ولو مش عاجبينك دوس "أعيد سطر":' if not k else '') + '\n' + x
        text += x if len(text + x) < 1000 else ''
    return text


HELP = ('اللي أقدر أعمله:\n• كل يوم الساعة 9 ببعتلك سكريبت: أقوى موضوع الصفحات بتتكلم عنه، أو جول من ماتش كبير.\n• شفت بوست أو فيديو عجبك؟ ابعتلي اللينك وأنا أعمله بطريقتنا. أو اكتب "موضوع" وبعدها الفكرة.\n• كل يوم اتنين: فيديو طويل، 7 دقايق، بتسجّله على أجزاء صغيرة. "طويل" بيوريك وصلت فيه لفين.\n• ابعتلي فيديو وانت بتقراه، وأنا بركّب الحلقة.\n• اكتب "جديد" لو عايز حلقة دلوقتي.\n'
        '• اكتب "ماتش أرسنال" أو أي فريق كبير، وأنا أكتب حلقة عن آخر ماتش ليه.\n• اكتب "أفكار" وشوف الصفحات بتتكلم عن إيه. "فكرة 2" أكتبها حلقة، و"طويل 2" أكتبها فيديو طويل.\n• اكتب "مصادر" وشوف بتابع مين، وضيف أو شيل.\n• اكتب "حالة" عشان تعرف وصلت لفين.')
