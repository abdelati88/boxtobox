#!/usr/bin/env python3
"""The factory's engine on the Mac. It keeps running in the background (see install.sh).

It asks n8n for new messages, serves the recording page on this Mac only, builds episodes, and sends them for approval.
Nothing is ever published without a button that the owner presses in Telegram.
"""
import contextlib
import datetime
import fcntl
import glob
import json
import os
import re
import subprocess
import sys
import threading
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bot
from analysts import Analysts
import update
import voice
from common import ROOT, Stop, load, save
from weekly import Weekly

JOBS, OUT = os.path.join(ROOT, 'jobs'), os.path.join(ROOT, 'out')
MADE = os.path.join(JOBS, 'made')                    # episodes that this Mac made by itself (tools/auto/supply.py)
WAIT = 20                                            # seconds between two looks at n8n
CAIRO = bot.CAIRO
MAX_TRIES = 2
FRESH = dict(match=6, topic=12)                      # days that an episode about a match or a topic goes before the plays
LOOK = 2 * 3600                                      # how often the Mac looks for a new match
ID = re.compile(r'^[a-z0-9-]{3,60}$')
SHORT = ('match', 'topic', 'play')                   # a goal of a match, a topic of the football pages, a play of the library. The other kinds are `week`, the long video, and `part`, one of its recordings
NEWS = ('match', 'topic')                            # these are about something that people talk about now


def path_of(i):
    """The file of an episode: made here, or from the repository."""
    mine = os.path.join(MADE, i + '.json')
    return mine if os.path.exists(mine) else os.path.join(ROOT, 'episodes', i + '.json')


def episodes():
    """All ready episodes: fresh matches and topics first, then plays in the order of episodes/order.txt, the old ones last."""
    packs, order = {}, os.path.join(ROOT, 'episodes', 'order.txt')
    for f in sorted(glob.glob(os.path.join(ROOT, 'episodes', '*.json')) + glob.glob(os.path.join(MADE, '*-*.json'))):
        try:
            p = load(f)
            check_pack(p)
            packs[p['id']] = p
        except (ValueError, KeyError, TypeError) as e:
            print('skipping', os.path.basename(f), e)
    names = []
    if os.path.exists(order):
        with open(order, encoding='utf-8') as f:
            names = f.read().split()
    rank, today = {n: i for i, n in enumerate(names)}, datetime.datetime.now(CAIRO).date()

    def place(kv):
        i, p = kv
        if p['kind'] not in SHORT:
            return (3, 0, i)
        if p['kind'] in NEWS:
            old = (today - datetime.date.fromisoformat(p['day'])).days if p.get('day') else 0
            return (0 if old <= FRESH[p['kind']] else 2, old, i)
        return (1, rank.get(i, 999), i)
    return dict(sorted(packs.items(), key=place))


def tail(path, n=40):
    """The last lines of a log, without secret addresses."""
    with contextlib.suppress(OSError):
        with open(path, encoding='utf-8', errors='replace') as f:
            return [re.sub(r'https?://\S*/webhook/\S*', '(n8n)', x.rstrip())[:400] for x in f.readlines()[-n:]]
    return []


def check_pack(p):
    if not ID.match(p['id']) or p['kind'] not in (*SHORT, 'week', 'part'):
        raise ValueError('bad id or kind')
    if p['kind'] == 'week':
        if not (len(p['parts']) == len(p['names']) == len(p['chapters']) >= 3 and all(ID.match(i) for i in p['parts'])):
            raise ValueError('bad parts')
        for k in ('title', 'why', 'theme', 'thumb', 'description', 'hashtags', 'looks', 'day'):
            p[k]
        return
    if p['kind'] == 'part':
        if not 3 <= len(p['lines']) <= 22:
            raise ValueError('bad lines')
        for k in ('week', 'title', 'sets', 'shots', 'show', 'credit', 'drop', 'pace'):
            p[k]
        return
    if not 3 <= len(p['lines']) <= 14 or not all(x['text'].strip() for x in p['lines']):
        raise ValueError('bad lines')
    for k in ('title', 'why', 'description', 'hashtags', 'drop', 'scene', 'shots', 'show', 'kits', 'credit'):
        p[k]


class Factory(Analysts, Weekly):
    """The state of every episode, saved after each change."""

    def __init__(self, line, home=JOBS):
        self.line, self.home, self.lock = line, home, threading.RLock()
        self.file = os.path.join(home, 'state.json')
        self.s = load(self.file) if os.path.exists(self.file) else dict(seen=0, jobs={})
        self.packs, self.fails, self.restart = episodes(), {}, False
        self.maker, self.asked, self.making = None, False, ''              # the program that writes a new episode in the background
        self.reader, self.voiced = None, {}          # the program that reads a script aloud, and how often it tried each script
        self.painter = None                          # the program that draws a sheet of small pictures of an episode

    def keep(self):
        save(self.file, self.s)

    def job(self, i):
        return self.s['jobs'].get(i)

    def shorts(self):
        """The jobs without the long video and its parts."""
        return [j for j in self.s['jobs'].values() if j['id'] in self.packs and self.packs[j['id']]['kind'] in SHORT]

    def out(self):
        return OUT

    def made_here(self, name):
        return os.path.join(MADE, name)

    def path_of(self, i):
        return path_of(i)

    def current(self):
        """The one episode that is waiting for his recording or his decision."""
        live = [j for j in self.shorts() if j['status'] in ('sent', 'retake', 'recorded', 'built', 'review')]
        return max(live, key=lambda j: j['touched'], default=None)

    def waiting(self):
        """The newest episode that he has not recorded yet, or not completely."""
        return max((j for j in self.shorts() if j['status'] in ('sent', 'retake')), key=lambda j: j['touched'], default=None)

    def upcoming(self, without=()):
        """The next episode that he has not seen. Skipped ones come back at the end."""
        done = {i for i, j in self.s['jobs'].items() if j['status'] != 'later'}
        mine = {i: p for i, p in self.packs.items() if p['kind'] in SHORT and i not in without}
        fresh = [p for i, p in mine.items() if i not in self.s['jobs']]
        later = [p for i, p in mine.items() if i in self.s['jobs'] and i not in done]
        return (fresh + sorted(later, key=lambda p: self.s['jobs'][p['id']]['touched']) or [None])[0]

    def move(self, i, status, **more):
        with self.lock:
            j = self.s['jobs'].setdefault(i, dict(id=i, videos=[], rev=0, tries=0))
            j.update(status=status, touched=time.time(), **more)
            self.keep()
            return j

    def beats(self, pack, now):
        """Something new goes before a play or something older that he has not started to record. A match gets old, a play does not."""
        old = self.packs[now['id']]
        return pack['kind'] in NEWS and now['status'] == 'sent' and (old['kind'] == 'play' or old.get('day', '') < pack.get('day', ''))

    # ---- what n8n should send at nine o'clock, even if this Mac is asleep
    def morning(self):
        j, p = self.waiting(), self.upcoming()
        if j and not (p and p['id'] not in self.s['jobs'] and self.beats(p, j)):
            return bot.card(self.packs[j['id']], again=True)
        return bot.card(p) if p else None

    # ---- messages
    def handle(self, e):
        if e['seq'] <= self.s['seen']:
            return
        try:
            getattr(self, 'on_' + e['type'], self.on_other)(e)
        except Stop as x:
            self.line.say(str(x))
        except Exception:                            # try twice more, then tell him instead of going round in circles
            self.fails[e['seq']] = self.fails.get(e['seq'], 0) + 1
            if self.fails[e['seq']] < 3:
                raise
            traceback.print_exc()
            self.line.say('⚠️ معرفتش أنفّذ آخر حاجة بعتّها. جرّبها تاني، ولو اتكررت قول لـ Claude.')
        self.s['seen'] = max(self.s['seen'], e['seq'])
        self.keep()

    def on_other(self, e):
        pass

    def on_sent(self, e):                            # n8n sent the morning card by itself
        now = self.waiting()
        if e['id'] in self.packs and not (now and now['id'] == e['id']):
            if now and self.beats(self.packs[now['id']], dict(id=e['id'], status='sent')):
                return self.move(e['id'], 'later')   # something newer was ready in the same minute, and he has it already
            if now and now['status'] == 'sent':
                self.move(now['id'], 'later')
            self.move(e['id'], 'sent', voice=False)

    def bring_back(self):
        """The newest story that lost its place to an older one, although he never put it aside. He gets it once more, or as the next one."""
        now, lost = self.waiting(), [j for j in self.shorts() if j['status'] == 'later' and not j['videos'] and not j.get('his') and self.packs[j['id']]['kind'] in NEWS]
        best = max(lost, key=lambda j: self.packs[j['id']].get('day', ''), default=None)
        if now and best and self.beats(self.packs[best['id']], now):
            self.move(now['id'], 'later')
            self.offer(self.packs[best['id']])
        elif best and not now:                       # he has recorded the older one meanwhile
            del self.s['jobs'][best['id']]

    def on_text(self, e):
        t = e['text'].strip().lower()
        if t in ('جديد', 'حلقة', 'new', 'next', '/new'):
            j = self.waiting()
            self.offer(self.packs[j['id']] if j else self.upcoming(), again=bool(j))
        elif t in ('حالة', 'الحالة', 'status', '/status'):
            self.line.say(self.report())
        elif t.split()[:1] and t.split()[0] in ('ماتش', 'مباراة', 'match', '/match'):
            self.want_match(t)
        elif t in ('تحديث', 'update', '/update'):
            update.fetch()
            if not self.offer_update(asked=True):
                self.line.say('عندك آخر نسخة ✓')
        elif not self.analysts_said(e['text']) and not self.week_said(e['text']):
            self.line.say(bot.HELP)

    def offer(self, pack, again=False):
        if pack is None:
            if not self.make('play', asked=True):
                self.asked = True                    # one is being written already
            self.line.say('خلصت كل الحلقات الجاهزة 👏 بكتب واحدة جديدة، وهبعتهالك أول ما تخلص.')
            return
        c = bot.card(pack, again)
        self.line.ask('send', dict(text=c['text'], buttons=c['buttons']))
        if not again:
            self.move(pack['id'], 'sent', voice=False)

    def on_button(self, e):
        what, _, rest = e['data'].partition(':')
        if what == 'up':
            return self.update(rest)
        i, _, rev = rest.partition(':')
        j = self.job(i)
        if i not in self.packs or (rev and j and str(j['rev']) != rev):
            self.line.say('الزرار ده بتاع نسخة قديمة. استخدم آخر رسالة.')
            return
        pack = self.packs[i]
        if pack['kind'] == 'week':
            return self.week_button(what, j, pack) if j else None
        if pack['kind'] == 'part':
            return self.part_button(what, j, pack) if j else None
        if what == 'next':
            if j and j['status'] not in ('sent', 'retake'):
                return
            self.move(i, 'later', his=True)
            self.offer(self.upcoming(without={i}) or pack)
        elif what == 'skip':
            if j and j['status'] in ('sent', 'retake'):
                self.move(i, 'later', his=True)
            self.line.say('ماشي. هبعتلك غيرها بكرة الساعة 9.')
        elif what == 'redo' and j and j['status'] == 'review':
            self.move(i, 'retake', wanted=None)
            self.line.say(f'سجّل السطر اللي عايز تغيّره بس، وأنا هحطه مكان القديم:\n\n{bot.script(pack)}\n\nمن {bot.PAGE} أو ابعت فيديو هنا.')
        elif what == 'drop' and j:
            self.move(i, 'dropped')
            self.tidy(i)
            self.line.say('اتلغت.')
        elif what == 'ok' and j and j['status'] == 'review':
            self.approve(j, pack)
        elif what in ('pub', 'priv') and j and j['status'] == 'approved':
            self.publish(j, pack, 'public' if what == 'pub' else 'private')

    def on_video(self, e):
        j = self.waiting() or next(iter(self.open_parts(self.week())), None) or (self.current() if self.current() and self.current()['status'] == 'review' else None)
        if not j:
            self.line.say('مفيش حلقة مستنية تسجيل دلوقتي. اكتب "جديد" الأول، وأنا أبعتلك السكريبت.')
            return
        folder = os.path.join(self.home, j['id'])
        os.makedirs(folder, exist_ok=True)
        self.add_video(j['id'], self.line.fetch(e['file_id'], os.path.join(folder, f'rec_{len(j["videos"]) + 1}.mp4')))

    def on_document(self, e):
        """An episode file that Claude made on a match day."""
        path = self.line.fetch(e['file_id'], os.path.join(self.home, 'incoming.json'))
        try:
            p = load(path)
            check_pack(p)
        except (ValueError, KeyError, TypeError):
            raise Stop('الملف ده مش ملف حلقة. ابعت الملف اللي Claude عملهولك زي ما هو.')
        save(os.path.join(ROOT, 'episodes', p['id'] + '.json'), p, compact=True)
        self.packs = episodes()
        self.offer(self.packs[p['id']])

    # ---- new episodes, written on this Mac
    def make(self, *what, asked=False):
        """Starts the writer in the background. The bot keeps answering meanwhile."""
        if self.maker and not (asked and what[0] != 'week' and self.pause_week()):
            return False
        os.makedirs(MADE, exist_ok=True)
        with contextlib.suppress(FileNotFoundError):
            os.remove(os.path.join(MADE, 'last.json'))
        left = sum(1 for i, p in self.packs.items() if i not in self.s['jobs'] and p['kind'] == 'play')
        awake = ['caffeinate', '-i'] if sys.platform == 'darwin' else []
        with open(os.path.join(MADE, 'maker.log'), 'a', encoding='utf-8') as log:
            self.maker = subprocess.Popen([*awake, sys.executable, '-u', os.path.join(ROOT, 'tools', 'auto', 'supply.py'), *what, '--left', str(left), '--used', ','.join(i for i in self.s['jobs'] if i.startswith('match-'))], stdout=log, stderr=log, stdin=subprocess.DEVNULL, start_new_session=True)
        self.asked, self.making, self.s['made_at'] = asked, what[0], time.time()
        self.keep()
        return True

    def want_match(self, text):
        sys.path.insert(1, os.path.join(ROOT, 'tools', 'auto'))
        import wiki
        club = wiki.club_named(text)
        if len(text.split()) > 1 and not club:
            return self.line.say('معرفتش الفريق ده. اكتب مثلًا: ماتش أرسنال، ماتش السيتي، ماتش الريال.')
        if self.make('match', *([club] if club else []), asked=True):
            self.line.say('⚽️ بدوّر على آخر ماتش وبكتب حلقته. بياخد من 3 لـ 15 دقيقة، وهبعتهالك أول ما تخلص.')
        else:
            self.line.say('بكتب حلقة دلوقتي. أول ما تخلص اطلب اللي بعدها.')

    def about(self, i):
        """For http://localhost:8799/status/<id>: the episode, its state, and what the build said."""
        folder = os.path.join(self.home, i)
        result = os.path.join(folder, 'result.json')
        return dict(job=self.job(i), result=load(result) if os.path.exists(result) else None, build=tail(os.path.join(folder, 'build.log'), 60), pack=self.packs[i])

    def look(self, i):
        """A sheet of small pictures of an episode, for whoever checks the drawing before he records. The first call only starts it."""
        out = os.path.join(JOBS, 'look', i + '.jpg')
        if os.path.exists(out) and os.path.getmtime(out) > os.path.getmtime(path_of(i)):
            return out
        if not self.painter or self.painter.poll() is not None:
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with open(out[:-4] + '.log', 'w', encoding='utf-8') as log:
                self.painter = subprocess.Popen([sys.executable, os.path.join(ROOT, 'tools', 'plays', 'preview.py'), path_of(i), out], stdout=log, stderr=log, stdin=subprocess.DEVNULL)

    def health(self):
        """For http://localhost:8799/status, on this Mac only. No keys and no addresses."""
        last, has = os.path.join(MADE, 'last.json'), lambda name: os.path.exists(os.path.join(bot.CONFIG, name))
        sys.path.insert(1, os.path.join(ROOT, 'tools', 'auto'))
        import brain
        return dict(version=update.git('log', '-1', '--format=%h %cd %s').stdout.strip(), python=sys.version.split()[0], ai=brain.installed(), youtube=dict(key=has('youtube_client.json'), linked=has('youtube_token.json')),
                    writing=bool(self.maker), last=load(last) if os.path.exists(last) else None, jobs={i: j['status'] for i, j in self.s['jobs'].items()}, ready=[i for i, p in self.packs.items() if i not in self.s['jobs'] and p['kind'] in SHORT], analysts=self.analysts_health(), week=self.week_state(),
                    maker_log=tail(os.path.join(MADE, 'maker.log')), voice_log=tail(os.path.join(voice.FOLDER, 'voice.log'), 8), log=tail(os.path.expanduser('~/Library/Logs/box-to-box.log')))

    def look_for_new(self):
        """Every two hours from six in the morning: did a big match end? Are there enough plays?"""
        if self.maker:
            if self.maker.poll() is not None:
                self.maker = None
                self.made()
        elif datetime.datetime.now(CAIRO).hour >= 6 and time.time() - self.s.get('made_at', 0) > LOOK:
            self.make('auto')
        elif (self.week_due() or self.s.get('week_wanted') == self.week_id(datetime.datetime.now(CAIRO).date())) and time.time() - self.s.get('week_at', 0) > LOOK:
            self.s['week_at'] = time.time()          # after the episode of the day, never instead of it
            self.make('week', *([self.s['week_which']] if self.s.get('week_which') else []))

    def made(self):
        path, asked = os.path.join(MADE, 'last.json'), self.asked
        r = load(path) if os.path.exists(path) else dict(error='crash')
        self.packs = episodes()
        if r.get('kind') == 'ideas':
            return self.show_ideas(fresh=True) if asked else None
        if r.get('kind') == 'week':
            if r.get('id'):
                self.s.pop('week_wanted', None)
            return self.week_written(r, asked)
        pack = self.packs.get(r.get('id'))
        if pack:
            now = self.waiting()
            if now and self.beats(pack, now):
                self.move(now['id'], 'later')
                now = None
            if asked or (pack['kind'] in NEWS and not now and datetime.datetime.now(CAIRO).hour >= 9):
                self.offer(pack)
        elif asked:
            why = dict(stop=r.get('why', ''), nothing='مفيش حاجة جديدة أقدر أحكيها دلوقتي.', no_ai='أداة الذكاء الاصطناعي على الماك مردتش. جرّب كمان شوية.', offline='النت على الماك مش شغال.', bad='ملقيتش مقالات وتقارير كفاية أتأكد منها عن ده، فمكتبتش حاجة مش متأكد منها.')
            self.line.say('⚠️ ' + why.get(r.get('error'), 'حصلت مشكلة وأنا بكتب الحلقة. جرّب تاني.') + ('' if r.get('error') in ('nothing', 'stop') else '\nوعندك "جديد" لحلقة جاهزة دلوقتي.'))

    # ---- the script read aloud
    def read_aloud(self):
        """The voice of the script that he has now, and of the one that comes next. A script never waits for its voice."""
        j, busy = self.waiting(), self.reader and self.reader.poll() is None
        if j and not j.get('voice') and voice.ready(self.packs[j['id']]):
            pack, j['voice'] = self.packs[j['id']], True              # whatever happens now, he does not get it twice
            self.keep()
            try:
                self.line.voice(voice.file(pack), '🎧 السكريبت بصوت إنجليزي: اسمع منه النبرة والسرعة ونطق الأسماء، وبعدين قوله بطريقتك.', pack['title'])
            except Exception as e:                   # the page has the same voice, so this is no reason to stop
                print('voice message:', str(e)[:300], flush=True)
        if busy:
            return
        self.week_voice()
        parts = [self.packs[p['id']] for p in (self.parts(self.week()) if self.week() else []) if p['status'] != 'dropped']
        todo = [p for p in (j and self.packs[j['id']], *parts, self.upcoming()) if p and not voice.ready(p) and self.voiced.get(p['id'], 0) < 3]
        if todo:
            i = todo[0]['id']
            self.voiced[i] = self.voiced.get(i, 0) + 1
            os.makedirs(voice.FOLDER, exist_ok=True)
            with open(os.path.join(voice.FOLDER, 'voice.log'), 'a', encoding='utf-8') as log:
                self.reader = subprocess.Popen([sys.executable, os.path.join(ROOT, 'tools', 'voice.py'), path_of(i)], stdout=log, stderr=log, stdin=subprocess.DEVNULL)

    # ---- a new version of the factory
    def offer_update(self, asked=False):
        new = update.news()
        if not new or (self.s.get('offered') == new[0] and not asked):
            return False
        self.line.say(f'🆕 فيه تحديث للمصنع:\n{new[1]}\n\nأركّبه؟ بياخد حوالي دقيقة.', [[('✅ ركّبه', f'up:{new[0]}'), ('⏰ بعدين', 'up:later')]])
        self.s['offered'] = new[0]
        self.keep()
        return True

    def update(self, version):
        if version == 'later':
            return self.line.say('ماشي. اكتب "تحديث" في أي وقت.')
        if update.has(version):                      # he pressed the button twice
            return self.line.say('التحديث ده متركّب بالفعل ✓')
        if self.maker and self.maker.poll() is None and not self.pause_week():                    # a restart would throw away what it has written
            return self.line.say('⏳ بكتب حلقة دلوقتي. أول ما توصلك، دوس "ركّبه" تاني.')
        update.fetch()
        new = update.news()
        if new and new[0] != version:                # there is a newer one by now: he sees what it brings and presses once more
            return self.offer_update(asked=True)
        self.line.say('⏳ بركّب التحديث...')
        if update.install(version):
            self.line.say('✅ التحديث اتركّب.')
            self.restart = True                      # the background service starts the new version by itself
        else:
            self.line.say('⚠️ التحديث معداش الفحص، فرجّعت النسخة القديمة. كل حاجة شغالة زي ما كانت.')

    def daily(self):
        """Once a day, and at every start."""
        if update.fetch():
            update.episodes()
            with contextlib.suppress(Exception):
                self.offer_update()
        self.packs = episodes()
        if self.s.get('bring'):
            self.bring_back()
            self.s.pop('bring')
            self.keep()

    def youtube_reminder(self, after=2 * 3600):
        """The key is here but the channel was never linked: say it once."""
        has = lambda name: os.path.exists(os.path.join(bot.CONFIG, name))
        if has('youtube_token.json') or not has('youtube_client.json') or self.s.get('youtube_told'):
            return
        first = self.s.setdefault('youtube_since', time.time())
        if time.time() - first > after:
            self.line.say(f'📺 ناقص بس تربط قناة يوتيوب، مرة واحدة. من الماك افتح:\n{bot.PAGE}/youtube\n\nاختار حساب القناة، ووافق. وبعدها هتنشر بزرار من هنا.')
            self.s['youtube_told'] = True
            self.keep()

    def add_video(self, i, path):
        with self.lock:
            j = self.job(i)
            self.move(i, 'recorded', videos=j['videos'] + [os.path.basename(path)], tries=0)
            if self.packs[i]['kind'] == 'part':
                self.part_recorded(i)

    def report(self):
        names = dict(sent='مستنية تسجيلك', retake='محتاجة تسجيل قصير كمان', recorded='بتتعمل دلوقتي', built='في الطريق ليك', review='مستنية موافقتك', approved='جاهزة للنشر', published='اتنشرت')
        rows = [f'• {self.packs[j["id"]]["title"]}: {names[j["status"]]}' for j in sorted(self.shorts(), key=lambda j: -j['touched']) if j['status'] in names][:6]
        w = self.week()
        if w:
            done = sum(p['status'] == 'done' for p in self.parts(w))
            rows.append(f'🎬 الفيديو الطويل، {self.packs[w["id"]]["title"]}: ' + (f'{done} من {len(self.parts(w))} أجزاء جاهزين' if w['status'] == 'sent' else names[w['status']]))
        left = sum(1 for i, p in self.packs.items() if i not in self.s['jobs'] and p['kind'] in SHORT)
        return '\n'.join(rows or ['لسه مفيش حلقات بدأت.']) + f'\n\nحلقات جاهزة لسه مشفتهاش: {left}'

    # ---- building
    @contextlib.contextmanager
    def still_here(self):
        """A build takes minutes. Keep telling n8n that the Mac is awake; new messages wait there until the build ends."""
        done = threading.Event()

        def beat():
            while not done.wait(60):
                with contextlib.suppress(Exception):
                    self.line.ask('pull', dict(seen=self.s['seen'], next=self.morning()))
        threading.Thread(target=beat, daemon=True).start()
        try:
            yield
        finally:
            done.set()

    def build_one(self):
        """Build the oldest recorded episode. Runs in its own process, so a crash never stops the factory."""
        ready = next((j for j in self.s['jobs'].values() if j['status'] == 'built'), None)
        if ready:                                    # finished earlier, but the internet was down
            self.hand_in(ready)
            return True
        todo = [j for j in self.s['jobs'].values() if j['status'] == 'recorded' and j['id'] in self.packs]
        if not todo:
            return self.join_week()
        j = min(todo, key=lambda j: j['touched'])
        pack, folder = self.packs[j['id']], os.path.join(self.home, j['id'])
        videos = [os.path.join(folder, v) for v in j['videos']]
        result = os.path.join(folder, 'result.json')
        if os.path.exists(result):
            os.remove(result)
        seen = sorted((o for o in self.shorts() if o['status'] in ('sent', 'retake', 'later', 'review') and o is not j), key=lambda o: -o['touched'])[:8] + [o for o in self.open_parts(self.week()) if o is not j]
        others = ['--or', *(path_of(o['id']) for o in seen)] if seen else []      # he may have read one of these instead
        with open(os.path.join(folder, 'build.log'), 'a', encoding='utf-8') as log, self.still_here():
            try:
                awake = ['caffeinate', '-i'] if sys.platform == 'darwin' else []      # the Mac must not fall asleep in the middle
                subprocess.run([*awake, sys.executable, os.path.join(ROOT, 'tools', 'make_episode.py'), path_of(j['id']), folder, *videos, *others], stdout=log, stderr=log, timeout=3600)
            except subprocess.TimeoutExpired:
                pass
        if j['status'] != 'recorded' or len(self.job(j['id'])['videos']) != len(videos):
            return True                              # he cancelled, or sent another recording meanwhile
        r = load(result) if os.path.exists(result) else dict(status='crash')
        self.deliver(j, pack, r)
        return True

    def deliver(self, j, pack, r):
        i, part = j['id'], pack['kind'] == 'part'
        if part and r['status'] != 'other':
            self.deliver_part(j, pack, r)
        elif r['status'] == 'ready':
            rev = j['rev'] + 1
            os.makedirs(OUT, exist_ok=True)
            video = os.path.join(OUT, f'{i}_v{rev}.mp4')
            os.replace(r['video'], video)
            save(video[:-4] + '.upload.json', bot.package(pack, photos=r.get('photos')))
            self.hand_in(self.move(i, 'built', rev=rev, caption=bot.review(pack, r)))
        elif r['status'] == 'retake':
            self.move(i, 'retake', wanted=r['lines'] + r['unclear'])
            self.line.say(bot.retake(pack, r['lines'], r['unclear']))
        elif r['status'] == 'other':                 # the recording reads another script that he has: it moves there
            home, name = os.path.join(self.home, r['id']), f'rec_{len(self.job(r["id"])["videos"]) + 1}{os.path.splitext(j["videos"][-1])[1]}'
            os.makedirs(home, exist_ok=True)
            os.replace(os.path.join(self.home, i, j['videos'][-1]), os.path.join(home, name))
            self.move(i, ('again' if part else 'retake') if j['videos'][1:] else ('open' if part else 'sent'), videos=j['videos'][:-1])
            self.add_video(r['id'], os.path.join(home, name))
            other = self.packs[r['id']]
            self.line.say(f'🎬 التسجيل ده بتاع {self.part_name(r["id"]) + " في الفيديو الطويل" if other["kind"] == "part" else "حلقة " + chr(34) + other["title"] + chr(34)}، فبعمله هو.')
        elif r['status'] == 'problem':
            self.move(i, 'retake', wanted=None, videos=[])
            self.line.say(f'⚠️ {r["message"]}')
        elif j['tries'] + 1 < MAX_TRIES:
            self.move(i, 'recorded', tries=j['tries'] + 1)
        else:
            self.move(i, 'broken')
            self.line.say(f'⚠️ حلقة "{pack["title"]}" وقفت مني مرتين وأنا ببنيها. تسجيلك محفوظ. ابعت لـ Claude الملف ده من الماك:\n{os.path.join(self.home, i, "build.log")}')

    def hand_in(self, j):
        i, rev = j['id'], j['rev']
        small = os.path.join(OUT, f'{i}_v{rev}.preview.mp4')               # the long video itself is too big for Telegram
        self.line.video(small if os.path.exists(small) else os.path.join(OUT, f'{i}_v{rev}.mp4'), j['caption'], [[('✅ موافق', f'ok:{i}:{rev}')], [('🎙 أعيد سطر', f'redo:{i}:{rev}'), ('❌ إلغاء', f'drop:{i}:{rev}')]], wide=self.packs[i]['kind'] == 'week')
        self.move(i, 'review')

    # ---- after his approval
    def tidy(self, i):
        """Free the disk: the recordings and the finished videos stay, the work files go."""
        for pattern in ('raw_*.wav', 'mix.wav', 'face.mp4', 'picture.mp4', 'props.json', 'photo_*.jpg', *(('episode.mp4', 'look.mp4') if self.packs.get(i, {}).get('kind') == 'part' else ())):
            for f in glob.glob(os.path.join(self.home, i, pattern)):
                os.remove(f)

    def approve(self, j, pack):
        i, rev = j['id'], j['rev']
        self.move(i, 'approved')
        if pack['kind'] == 'week':
            self.tidy_week(j)
        else:
            self.tidy(i)
        made = os.path.join(OUT, f'{i}_v{rev}.upload.json')                 # what YouTube gets, with the names of the photographers
        p = load(made) if os.path.exists(made) else bot.package(pack)
        said = p['description'] if len(p['description']) < 3300 else p['description'][:3200].rsplit('\n', 1)[0] + f'\n…\n(الوصف كامل على الماك: {made})'       # Telegram takes 4096 letters
        text = f'✅ اتوافق عليها.\n\n📌 العنوان:\n{p["title"]}\n\n📝 الوصف:\n{said}'
        if os.path.exists(os.path.join(bot.CONFIG, 'youtube_token.json')):
            self.line.say(text, [[('🌍 انشر عام', f'pub:{i}:{rev}'), ('🔒 ارفع خاص', f'priv:{i}:{rev}')]])
        else:
            link = f'\n\nعايز زرار نشر هنا؟ اربط القناة مرة واحدة من الماك: {bot.PAGE}/youtube' if os.path.exists(os.path.join(bot.CONFIG, 'youtube_client.json')) else ''
            self.line.say(text + '\n\nنزّل الفيديو من الرسالة اللي فوق، وارفعه من تطبيق يوتيوب على قناة Box to Box.' + link)

    def publish(self, j, pack, privacy):
        if pack['kind'] == 'week':
            self.line.say('⏫ برفعه على يوتيوب بالجودة الكاملة. ممكن ياخد من 5 لـ 20 دقيقة حسب النت.')
        with self.still_here():
            p = subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'youtube_upload.py'), j['id'], str(j['rev']), privacy], capture_output=True, text=True, timeout=3600)
        link = re.search(r'https://youtu\.be/[\w-]+', p.stdout)
        if p.returncode or not link:
            print('youtube:', p.stdout[-500:], p.stderr[-500:])
            self.line.say('⚠️ يوتيوب مقبلش الفيديو. افتح YouTube Studio وشوف هو موجود ولا لأ، قبل ما تجرب تاني.')
            return
        self.move(j['id'], 'published', link=link.group(0))
        picture = re.search(r'"thumbnail": "(.*?)"', p.stdout)
        help_ = f'\n\n🖼 يوتيوب مقبلش صورة الفيديو. ده بيحصل لو القناة لسه متوثقتش برقم موبايل. وثّقها مرة واحدة من https://www.youtube.com/verify، والصورة على الماك هنا:\n{os.path.join(OUT, j["id"])}_v{j["rev"]}.jpg' if picture and picture[1] != 'ok' else ''
        self.line.say(('🌍 نزلت: ' if privacy == 'public' else '🔒 اترفعت خاص: ') + link.group(0) + help_)


def main():
    os.makedirs(JOBS, exist_ok=True)
    guard = open(os.path.join(JOBS, '.worker.lock'), 'w')
    try:
        fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        raise SystemExit('already running')
    line = bot.Line(bot.config())
    f = Factory(line)
    f.after_update(update.version())
    import page
    page.serve(f)
    day, quiet = None, 0
    while True:
        try:
            now = datetime.datetime.now(CAIRO)
            if day is None or (now.date() != day and now.hour >= 9):      # at the start, then every morning: nobody wants a message at midnight
                f.daily()
                day = now.date()
            f.youtube_reminder()
            f.look_for_new()
            f.offer_new_week()
            r = line.ask('pull', dict(seen=f.s['seen'], next=f.morning()))
            for e in sorted(r.get('events', []), key=lambda e: e['seq']):
                f.handle(e)
                if f.restart:
                    line.ask('pull', dict(seen=f.s['seen'], next=f.morning()))
                    return                           # launchd starts the new version within half a minute
            f.read_aloud()
            busy = f.build_one()
            quiet = 0
        except KeyboardInterrupt:
            return
        except Exception as e:                       # no internet, n8n restarting ...: say it once in the log and try again
            busy, quiet = False, quiet + 1
            if quiet in (1, 10, 100):
                print(datetime.datetime.now().isoformat(timespec='seconds'), type(e).__name__, str(e)[:300], flush=True)
                if not isinstance(e, OSError):
                    traceback.print_exc()
        if not busy:
            page.wait(WAIT if quiet < 5 else 60)     # a new recording on the page wakes the loop at once


if __name__ == '__main__':
    if sys.argv[1:] == ['--check']:
        print(len(episodes()), 'episodes ready;', 'config ok' if bot.config() else '')
    else:
        main()
