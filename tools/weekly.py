"""The long video of the week in the bot: one video that he records in seven short parts, whenever he likes. Mixed into worker.Factory.

The video is a job like every other episode (sent, built, review, approved, published). Each part is a small job of its own:
open (not recorded), recorded (being built), again (some lines are missing), done.
"""
import contextlib
import datetime
import glob
import os
import re
import signal
import subprocess
import sys
import time

import bot
import voice
from common import ROOT, load, run, save

DIGITS = str.maketrans('٠١٢٣٤٥٦٧٨٩', '0123456789')
TRIES = 4                                            # how often the Mac tries to write the video of one week
WAITING = ('sent', 'review')                         # he may still record parts


def talk(pack):
    """How many seconds he talks, for the recording page."""
    return max(5, round(sum(len(x['text'].split()) for x in pack['lines']) / 2.3 / 5) * 5)


class Weekly:
    # ---- which video, which part
    def week(self):
        """The long video that he works on. One that he has begun goes before a newer one."""
        live = [j for j in self.s['jobs'].values() if j['status'] in ('sent', 'built', 'review') and j['id'] in self.packs and self.packs[j['id']]['kind'] == 'week']
        begun = [j for j in live if self.begun(j)]
        return min(begun, key=lambda j: j['touched']) if begun else max(live, key=lambda j: j['touched'], default=None)

    def parts(self, j):
        return [self.job(i) for i in self.packs[j['id']]['parts']]

    def begun(self, j):
        return any(p['videos'] for p in self.parts(j))

    def open_parts(self, j):
        return [p for p in self.parts(j) if p['status'] in ('open', 'again')] if j and j['status'] in WAITING else []

    def week_state(self):
        """For the recording page."""
        j = self.week()
        if not j:
            return None
        pack = self.packs[j['id']]
        look = {f'{pack["id"]}-{k}': x['url'] for k, x in enumerate(pack['looks'], 2)}
        return dict(id=j['id'], title=pack['title'], status=j['status'], parts=[dict(id=p['id'], name=n, status=p['status'], seconds=talk(self.packs[p['id']]), look=look.get(p['id'])) for p, n in zip(self.parts(j), pack['names'])])

    # ---- a new video
    def week_due(self, now=None):
        """Once a week, from Monday morning on. A limit of the AI tool only delays it. At the weekend only a video that was begun goes on."""
        now = now or datetime.datetime.now(bot.CAIRO)
        i = self.week_id(now.date())
        return (now.weekday() <= 4 or self.written_partly(i)) and now.hour >= 6 and i not in self.packs and i not in self.s['jobs'] and self.s.get('week_tries', {}).get(i, 0) < TRIES

    def written_partly(self, i):
        """Are there notes for this week, for a topic or for five goals?"""
        return bool(glob.glob(os.path.join(self.made_here('week-notes'), i + '*')))

    @staticmethod
    def week_id(day):
        return f'week-{day - datetime.timedelta(days=day.weekday()):%m%d}'

    def pause_week(self):
        """He wants something else now. The long video takes an hour to write; every finished step is saved, so it goes on later."""
        if self.making != 'week' or not self.maker:
            return False
        if self.maker.poll() is None:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(self.maker.pid, signal.SIGTERM)
            with contextlib.suppress(subprocess.TimeoutExpired):
                self.maker.wait(timeout=20)
        self.maker, self.making = None, ''
        self.s['week_wanted'], self.s['week_at'] = self.week_id(datetime.datetime.now(bot.CAIRO).date()), 0
        self.keep()
        return True

    def after_update(self, version):
        """What the old version could not finish, the new one tries at once. He does not have to ask for it."""
        if not version or self.s.get('version') == version:
            return
        i = self.week_id(datetime.datetime.now(bot.CAIRO).date())
        self.s['version'], self.s['bring'] = version, True              # worker.bring_back
        if self.written_partly(i) and i not in self.packs and i not in self.s['jobs']:
            self.s.setdefault('week_tries', {}).pop(i, None)
            self.s['week_wanted'], self.s['week_at'] = i, 0
        self.keep()

    def offer_new_week(self, asked=False):
        new = sorted((p for i, p in self.packs.items() if p['kind'] == 'week' and i not in self.s['jobs'] and all(x in self.packs for x in p['parts'])), key=lambda p: p['day'], reverse=True)
        now = self.week()
        if not new or (now and self.begun(now)) or (not asked and datetime.datetime.now(bot.CAIRO).hour < 9):
            return False
        for q in [*new[1:], *([self.packs[now['id']]] if now else [])]:
            self.move(q['id'], 'old')
        for i in new[0]['parts']:
            self.move(i, 'open')
        self.move(new[0]['id'], 'sent', voice=False)
        self.line.say(bot.week_card(new[0]))
        return True

    def week_said(self, text):
        """He wrote something about the long video."""
        t = text.strip()
        if t in ('الغي الطويل', 'الغاء الطويل', 'إلغاء الطويل'):
            j = self.week()
            if j:
                self.drop_week(j)
            self.line.say('ماشي، لغيته. اللي بعده بييجي يوم الاتنين.' if j else 'مفيش فيديو طويل مفتوح دلوقتي.')
        elif t in ('طويل', 'الطويل', 'فيديو طويل', 'الفيديو الطويل', 'long', '/long'):
            j = self.week()
            if j:
                self.line.say(bot.week_card(self.packs[j['id']], self.parts(j)))
            elif not self.offer_new_week(asked=True):
                self.write_week()
        elif re.match(r'(الفيديو |فيديو )?(ال)?طويل\s+\S', t):
            self.want_long(re.sub(r'^(الفيديو |فيديو )?(ال)?طويل\s+', '', t))
        else:
            return False
        return True

    def write_week(self, which=None):
        """`which` is a topic that he chose: its number in the list, or his own words."""
        if which:
            self.s['week_which'] = which
        if self.make('week', *([which] if which else []), asked=True):
            self.s['week_at'] = time.time()
            self.line.say('🎬 بكتب الفيديو الطويل: ' + ('الموضوع اللي اخترته' if which else 'موضوع واحد من اللي الصفحات بتتكلم عنه الأسبوع ده') + '، بالتفصيل على 5 أجزاء. بياخد حوالي ساعة، وهبعتهولك أول ما يخلص.')
        else:
            self.line.say('بكتب حاجة دلوقتي. أول ما تخلص ابعتها تاني.')

    def want_long(self, text):
        """"طويل 2": number two of the last list of topics. "طويل" and a few words or a link: his own topic."""
        n, known = text.translate(DIGITS), self.s.get('ideas', [])
        if n.isdigit() and not 1 <= int(n) <= len(known):
            return self.line.say('اكتب "أفكار" الأول، واختار رقم من القايمة.')
        j = self.week()
        if j and self.begun(j):
            return self.line.say('فيه فيديو طويل بدأت تسجّله. خلّصه الأول، أو اكتب "الغي الطويل" وابعتها تاني.')
        self.write_week(known[int(n) - 1] if n.isdigit() else text[:600])

    def week_written(self, r, asked):
        """The writer came back."""
        i = self.week_id(datetime.datetime.now(bot.CAIRO).date())
        if r.get('id'):
            self.s.pop('week_which', None)
            self.offer_new_week(asked=asked)
        elif r.get('error') == 'stop':               # nobody can read the link that he sent
            self.s.pop('week_which', None)
            self.s.pop('week_wanted', None)
            self.keep()
            self.line.say('⚠️ ' + r['why'])
        elif r.get('error') in ('bad', 'crash', 'nothing'):
            n = self.s.setdefault('week_tries', {})
            n[i] = n.get(i, 0) + 1
            if n[i] >= TRIES or self.s.get('week_which'):
                self.s.pop('week_wanted', None)
            mine = self.s.pop('week_which', None)    # his own topic is tried once; then he hears why it did not work
            self.keep()
            if asked or n[i] == TRIES:
                thin = any(x in r.get('why', '') for x in ('good reports', 'enough facts', 'readable pages')) or r['error'] == 'nothing'
                why = 'حصلت مشكلة وأنا بكتبه.' if r['error'] == 'crash' else 'ملقيتش مقالات كفاية أتأكد منها عن الموضوع.' if thin else 'فيه جزء منه معداش الفحص.'
                self.line.say(f'⚠️ معرفتش أكمل الفيديو الطويل: {why}' + (' جرّب موضوع تاني، أو ابعته تاني كمان شوية.' if mine else ' اللي اتكتب محفوظ، وهحاول تاني لوحدي.' if n[i] < TRIES else ' الأسبوع الجاي هيبقى فيه واحد.'))
        elif asked:
            self.line.say('⏸ أداة الذكاء الاصطناعي على الماك وصلت حدها دلوقتي، أو النت فصل. اللي اتكتب محفوظ، وهكمّل لوحدي بعد ساعتين.')
            self.s['week_wanted'] = i
            self.keep()

    # ---- his recordings
    def deliver_part(self, j, pack, r):
        i, name = j['id'], self.part_name(j['id'])
        if r['status'] == 'ready':
            self.move(i, 'done', wanted=None, tries=0, unclear=r.get('unclear', []), lips='lips' in r.get('notes', []))
            self.sample(i, name, r.get('video') or '')
        elif r['status'] == 'retake':
            self.move(i, 'again', wanted=r['lines'] + r['unclear'])
            self.line.say(f'🎬 الفيديو الطويل، {name}\n' + bot.retake(pack, r['lines'], r['unclear']))
        elif r['status'] == 'problem':
            self.move(i, 'again', wanted=None, videos=[])
            self.line.say(f'⚠️ الفيديو الطويل، {name}: {r["message"]}')
        elif j['tries'] + 1 < 2:
            self.move(i, 'recorded', tries=j['tries'] + 1)
        else:
            self.move(i, 'again', wanted=None, videos=[], tries=0)
            self.line.say(f'⚠️ {name} من الفيديو الطويل وقف مني مرتين. سجّله تاني من {bot.PAGE}، ولو اتكررت قول لـ Claude.')

    def sample(self, i, name, video):
        """The first finished part goes to him at once, so he sees his face, his voice and the board together before he records the rest."""
        parts = self.parts(self.s['jobs'][self.packs[i]['week']])
        left = sum(p['status'] != 'done' for p in parts)
        if left < len(parts) - 1 or not os.path.exists(video):
            return
        try:
            if os.path.getsize(video) > 44e6:        # Telegram takes at most 50 MB from a bot
                look = os.path.join(os.path.dirname(video), 'look.mp4')
                run('ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', video, '-vf', 'scale=1280:-2', '-c:v', 'libx264', '-preset', 'veryfast', '-b:v', '3M', '-maxrate', '4M', '-bufsize', '8M', '-c:a', 'aac', '-b:a', '128k', '-movflags', '+faststart', look)
                video = look
            self.line.video(video, f'🎬 {name}: أول جزء من الفيديو الطويل بعد التركيب، عشان تشوف شكله قبل ما تكمّل.\n\nبص على 3 حاجات:\n• وشك واضح ومنوّر؟\n• صوتك عالي ومن غير صدى؟\n• الكلام ماشي مع الرسم؟\n\n'
                                   'عجبك؟ كمّل الباقي من نفس المكان وبنفس اللبس.', [[('👍 عجبني، هكمّل', f'go:{i}')], [('🎙 هعيده', f'again:{i}'), ('📋 فاضل إيه؟', f'left:{i}')]], wide=True)
        except Exception as e:                       # the part itself is safe
            print('no sample:', str(e)[:200], flush=True)

    def part_button(self, what, j, pack):
        """Under that first part."""
        w = self.s['jobs'][pack['week']]
        left = sum(p['status'] != 'done' for p in self.parts(w))
        if what == 'go':
            self.line.say(f'تمام 👏 فاضل {left} أجزاء.\nافتح {bot.PAGE} ودوس "الفيديو الطويل"، وسجّلهم وقت ما تحب. أول ما يخلصوا بجمّعهم وأبعتلك الفيديو كله.' if left else 'كل الأجزاء اتسجلت 👏')
        elif what == 'again':
            self.line.say(f'افتح {bot.PAGE} ودوس "الفيديو الطويل"، واختار "{self.part_name(j["id"])}"، وسجّله كله تاني. الجديد هياخد مكان القديم، وهبعتهولك أول ما يخلص.')
        elif what == 'left':
            self.line.say(bot.week_card(self.packs[w['id']], self.parts(w)))

    def part_recorded(self, i):
        """A new recording of one part. A finished video goes back to work."""
        self.move(self.packs[i]['week'], 'sent', hold=False, stuck=0)

    def part_name(self, i):
        week = self.packs[self.packs[i]['week']]
        return week['names'][week['parts'].index(i)]

    # ---- all parts are there: put them together
    def join_week(self):
        """True when it did something."""
        j = self.week()
        if not j or j['status'] != 'sent' or any(p['status'] != 'done' for p in self.parts(j)) or j.get('hold') or j.get('stuck', 0) >= 2:
            return False
        pack, rev = self.packs[j['id']], j['rev'] + 1
        out = os.path.join(self.out(), f'{pack["id"]}_v{rev}')
        os.makedirs(self.out(), exist_ok=True)
        with contextlib.suppress(FileNotFoundError):
            os.remove(out + '.json')
        self.line.say('🎬 كل الأجزاء اتسجلت 👏 بجمّع الفيديو الطويل دلوقتي.')
        with open(os.path.join(self.home, pack['id'] + '.log'), 'a', encoding='utf-8') as log, self.still_here():
            with contextlib.suppress(subprocess.TimeoutExpired):
                awake = ['caffeinate', '-i'] if sys.platform == 'darwin' else []
                subprocess.run([*awake, sys.executable, os.path.join(ROOT, 'tools', 'join.py'), self.path_of(pack['id']), self.home, out], stdout=log, stderr=log, timeout=3600)
        r = load(out + '.json') if os.path.exists(out + '.json') else dict(status='crash')
        if r['status'] != 'ready':
            self.move(pack['id'], 'sent', stuck=j.get('stuck', 0) + 1)
            if j.get('stuck', 0) >= 2:
                self.line.say('⚠️ الأجزاء كلها سليمة بس وقفت وأنا بجمّعها. قول لـ Claude: "الفيديو الطويل وقف في التجميع".')
            return True
        save(out + '.upload.json', bot.package(pack, r['chapters'], self.photo_credits(j)))
        self.hand_in(self.move(pack['id'], 'built', rev=rev, stuck=0, caption=bot.week_review(pack, r, self.weak_spots(j))))
        return True

    def photo_credits(self, j):
        """Who took the photos in all the parts. A part from before there were photos has none."""
        files = [os.path.join(self.home, p['id'], 'photos.json') for p in self.parts(j)]
        return [x for f in files if os.path.exists(f) for x in load(f)]

    def weak_spots(self, j):
        """Lines that were hard to understand, and parts whose lips may be late, so he knows where to look."""
        out = []
        for p in self.parts(j):
            name, lines = self.part_name(p['id']), self.packs[p['id']]['lines']
            out += [f'👂 {name}، سطر {n}: {lines[n - 1]["text"]}' for n in p.get('unclear', []) if n <= len(lines)]
            out += [f'👄 {name}: بص على الشفايف مع الصوت'] if p.get('lips') else []
        return out[:6]

    # ---- his buttons under the finished video
    def week_button(self, what, j, pack):
        if what == 'redo' and j['status'] == 'review':
            self.move(pack['id'], 'sent', hold=True)       # nothing is joined again before he has recorded something
            self.line.say(f'افتح {bot.PAGE} ودوس "الفيديو الطويل"، واختار الجزء، وسجّل السطر اللي عايز تغيّره بس. وأنا هجمّعه تاني لوحدي.')
        elif what == 'drop':
            self.drop_week(j)
            self.line.say('اتلغى.')
        elif what == 'ok' and j['status'] == 'review':
            self.approve(j, pack)
        elif what in ('pub', 'priv') and j['status'] == 'approved':
            self.publish(j, pack, 'public' if what == 'pub' else 'private')

    def drop_week(self, j):
        self.move(j['id'], 'dropped')
        for p in self.parts(j):
            self.move(p['id'], 'dropped')
            self.tidy(p['id'])

    def tidy_week(self, j):
        for p in self.parts(j):
            self.tidy(p['id'])
        for f in glob.glob(os.path.join(self.home, j['id'] + '-thumb', '*')):
            if os.path.isfile(f):
                os.remove(f)

    # ---- the whole script read aloud, once
    def week_voice(self):
        j = self.week()
        if not j or j.get('voice') or j['status'] != 'sent':
            return
        packs = [self.packs[i] for i in self.packs[j['id']]['parts']]
        if all(map(voice.ready, packs)):
            j['voice'] = True
            self.keep()
            try:
                self.line.voice(voice.together(j['id'], packs), '🎧 الفيديو الطويل كله بصوت إنجليزي، عشان تسمع النبرة والأسماء. وفي صفحة التسجيل تقدر تسمع كل سطر لوحده.', self.packs[j['id']]['title'])
            except Exception as e:                   # the page has the same voice
                print('voice message:', str(e)[:300], flush=True)
