#!/usr/bin/env python3
"""Checks the whole conversation without Telegram, n8n or a camera: python3 tests/test_factory.py"""
import contextlib
import datetime
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request

os.environ['B2B_CHECK'] = '1'                      # no check may ask the real AI
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, 'tests'), os.path.join(ROOT, 'tools'), os.path.join(ROOT, 'tools', 'auto'), os.path.join(ROOT, 'tools', 'plays')]
import bot
import page
import update
import voice
import worker
import watch
import youtube_auth
from common import Stop, save


class FakeLine:
    def __init__(self):
        self.sent, self.videos, self.voices, self.file = [], [], [], b'v' * 5000

    def ask(self, path, data, raw=False, timeout=0):
        self.sent.append((data.get('text', ''), [b['data'] for r in data.get('buttons', []) for b in r]))
        return {}

    say = bot.Line.say

    def video(self, path, caption, buttons, wide=False):
        assert os.path.exists(path) and [len(r) for r in buttons] == [1, 2]                               # n8n has places for three buttons
        self.videos.append((os.path.basename(path), caption, [d for r in buttons for _, d in r]))

    def voice(self, path, caption, title):
        assert os.path.exists(path)
        self.voices.append(title)

    def fetch(self, file_id, out):
        with open(out, 'wb') as f:
            f.write(self.file)
        return out


class Talk(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.line, self.real = FakeLine(), worker.episodes
        # the match episodes of the repository get old, so the conversation is tested with the plays only
        worker.episodes = lambda: {i: p for i, p in self.real().items() if p['kind'] == 'play' or os.path.exists(os.path.join(worker.MADE, i + '.json'))}
        self.f = worker.Factory(self.line, self.home)
        self.old_out, worker.OUT = worker.OUT, os.path.join(self.home, 'out')
        self.old_cfg, bot.CONFIG = bot.CONFIG, os.path.join(self.home, 'config')
        self.old_made, worker.MADE = worker.MADE, os.path.join(self.home, 'made')
        self.old_voice, voice.FOLDER = voice.FOLDER, os.path.join(self.home, 'voice')
        self.f.packs = worker.episodes()
        self.seq, self.ids = 0, list(self.f.packs)

    def tearDown(self):
        worker.OUT, bot.CONFIG, worker.MADE, worker.episodes, voice.FOLDER = self.old_out, self.old_cfg, self.old_made, self.real, self.old_voice
        shutil.rmtree(self.home)

    def ev(self, type, **q):
        self.seq += 1
        self.f.handle(dict(seq=self.seq, type=type, **q))

    def press(self, data):
        self.ev('button', data=data)

    def built(self, **r):
        """Pretend that make_episode.py ran."""
        j = next(j for j in self.f.s['jobs'].values() if j['status'] == 'recorded')
        v = os.path.join(self.home, j['id'], 'episode.mp4')
        with open(v, 'w') as f:
            f.write('x')
        self.f.deliver(j, self.f.packs[j['id']], dict(dict(status='ready', video=v, seconds=28.6, unclear=[], notes=[]), **r))

    def test_all_episodes_are_valid(self):
        self.assertGreaterEqual(len(self.f.packs), 15)
        for p in self.real().values():
            self.assertLess(len(bot.card(p)['text']), 4096)
            self.assertLessEqual(len(p['title']), 100)
            for b in bot.card(p)['buttons'][0]:
                self.assertLessEqual(len(b['data'].encode()), 64)

    def test_happy_day(self):
        first = self.ids[0]
        self.assertEqual(self.f.morning()['id'], first)
        self.ev('sent', id=first)                    # n8n sent it at nine
        self.assertIn('لسه مستنية', self.f.morning()['text'])
        self.ev('video', file_id='a')
        self.assertEqual(self.f.job(first)['status'], 'recorded')
        self.assertEqual(self.f.morning()['id'], self.ids[1])
        self.built()
        name, caption, buttons = self.line.videos[-1]
        self.assertEqual(name, f'{first}_v1.mp4')
        self.assertEqual(buttons, [f'ok:{first}:1', f'redo:{first}:1', f'drop:{first}:1'])
        self.press(f'ok:{first}:1')
        self.assertEqual(self.f.job(first)['status'], 'approved')
        text, buttons = self.line.sent[-1]
        self.assertIn(self.f.packs[first]['title'], text)
        self.assertEqual(buttons, [])                # YouTube is not connected yet, so no upload button is offered

    def test_upload_needs_his_button(self):
        os.makedirs(bot.CONFIG)
        with open(os.path.join(bot.CONFIG, 'youtube_token.json'), 'w') as f:
            f.write('{}')
        first, calls = self.ids[0], []
        self.f.publish = lambda j, p, privacy: calls.append(privacy)
        self.ev('sent', id=first), self.ev('video', file_id='a'), self.built()
        self.press(f'pub:{first}:1')                 # not approved yet
        self.assertEqual(calls, [])
        self.press(f'ok:{first}:1')
        self.assertEqual(calls, [])
        self.assertEqual(self.line.sent[-1][1], [f'pub:{first}:1', f'priv:{first}:1'])
        self.press(f'pub:{first}:1')
        self.assertEqual(calls, ['public'])

    def test_one_line_again(self):
        first = self.ids[0]
        self.ev('sent', id=first), self.ev('video', file_id='a'), self.built()
        self.press(f'redo:{first}:1')
        self.ev('video', file_id='b')
        self.assertEqual(self.f.job(first)['videos'], ['rec_1.mp4', 'rec_2.mp4'])
        self.built()
        self.assertEqual(self.line.videos[-1][0], f'{first}_v2.mp4')
        n = len(self.line.sent)
        self.press(f'ok:{first}:1')                  # the button of the old version
        self.assertEqual(self.f.job(first)['status'], 'review')
        self.assertIn('نسخة قديمة', self.line.sent[n][0])

    def test_a_recording_finds_its_own_episode(self):
        a, b = self.ids[:2]
        self.ev('sent', id=a)
        self.press(f'next:{a}')                      # he has both scripts now, and b is the newest
        self.ev('video', file_id='a')                # but he read a
        self.assertEqual(self.f.job(b)['status'], 'recorded')
        self.built(status='other', id=a)
        self.assertEqual((self.f.job(b)['status'], self.f.job(b)['videos']), ('sent', []))
        self.assertEqual((self.f.job(a)['status'], self.f.job(a)['videos']), ('recorded', ['rec_1.mp4']))
        self.assertTrue(os.path.exists(os.path.join(self.home, a, 'rec_1.mp4')))
        self.assertIn(self.f.packs[a]['title'], self.line.sent[-1][0])
        self.built()
        self.assertEqual(self.line.videos[-1][0], f'{a}_v1.mp4')
        self.assertEqual(self.f.waiting()['id'], b)  # and b still waits for him

    def test_the_page_never_refuses_a_recording(self):
        a, hosts = self.ids[0], page.HOSTS
        self.ev('sent', id=a)
        server = page.serve(self.f, 0)
        here = f'127.0.0.1:{server.server_port}'
        page.HOSTS = {here}

        def post(i, origin='http://' + here):
            r = urllib.request.Request(f'http://{here}/api/record?id={i}', data=b'v' * 30_000, headers={'Origin': origin, 'Content-Type': 'video/webm'})
            try:
                return urllib.request.build_opener(urllib.request.ProxyHandler({})).open(r).status
            except urllib.error.HTTPError as e:
                return e.code
        try:
            self.press(f'skip:{a}')                  # a match arrived while he was reading, so the play went back
            self.assertEqual(post(a, 'http://example.com'), 403)
            self.assertEqual(post(self.ids[1]), 409) # he never got this one
            self.assertEqual(post(a), 200)
            self.assertEqual((self.f.job(a)['status'], self.f.job(a)['videos']), ('recorded', ['rec_1.webm']))
            get = lambda path: urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f'http://{here}{path}').read()
            self.assertEqual(json.loads(get(f'/status/{a}'))['pack']['id'], a)
            os.makedirs(voice.folder(self.f.packs[a]))
            with open(voice.file(self.f.packs[a], 3), 'w') as f:
                f.write('sound')
            self.assertEqual(get(f'/voice/{a}/3'), b'sound')
            drawn, self.f.look = [], lambda i: drawn.append(i) or (voice.file(self.f.packs[a], 3) if drawn[1:] else None)
            self.assertIn(b'half a minute', get(f'/status/{a}/look'))
            self.assertEqual(get(f'/status/{a}/look'), b'sound')
            for path in (f'/voice/{a}/4', f'/voice/{a}/..%2f3', f'/voice/{a}', '/voice/x/3', '/voice/', '/status/x', '/status/x/look', f'/status/{a}/x'):
                with self.assertRaises(urllib.error.HTTPError):
                    get(path)
        finally:
            server.shutdown()
            server.server_close()
            page.HOSTS = hosts

    def test_the_voice_comes_with_the_script(self):
        a, b = self.ids[:2]
        tries, works, popen = [], [True], worker.subprocess.Popen

        def reads(cmd, **q):                         # pretend that voice.py ran
            i = os.path.basename(cmd[-1])[:-5]
            tries.append(i)
            if works[0]:
                os.makedirs(voice.folder(self.f.packs[i]))
                open(voice.file(self.f.packs[i]), 'w').close()
            return type('P', (), dict(poll=lambda s: 0))()
        worker.subprocess.Popen = reads
        try:
            self.ev('sent', id=a)
            for _ in range(4):
                self.f.read_aloud()
            self.assertEqual(self.line.voices, [self.f.packs[a]['title']])             # once
            self.assertEqual(tries, [a, b])          # and the next one is ready before he asks for it
            self.press(f'next:{a}')
            self.f.read_aloud()
            self.assertEqual(self.line.voices[-1], self.f.packs[b]['title'])
            works[0], n = False, len(tries)
            self.press(f'next:{b}')
            for _ in range(9):
                self.f.read_aloud()
            self.assertEqual(tries[n:], [self.ids[3]] * 3)                             # a voice that does not work is not tried for ever
        finally:
            worker.subprocess.Popen = popen

    def test_how_the_voice_reads(self):
        p = self.f.packs[self.ids[0]]
        q = voice.plan(p)
        goal = p['drop']['before']
        self.assertEqual(len(q), len(p['lines']))
        self.assertTrue(q[goal][0].endswith('!'))
        self.assertLess(q[goal - 1][1], q[0][1])     # slower before the goal
        for text, *_ in q:
            self.assertNotRegex(text, r'\d')         # numbers are written the way they are said

    def test_the_voice_knows_the_names(self):
        read = lambda text, lang: text.replace("Bob's", 'bˈɑːbz').replace('Bob', 'bˈɑːb').replace('Meg', 'mˈɛɡ')       # pretend that this is eSpeak
        speaker = type('T', (), dict(phonemize=lambda s, text, lang: read(text, lang)))()
        pack = dict(lines=[dict(text="Guimarães, then Ødegaard's pass to Smith.")], sounds={'Smith': 'x', 'Guimarães': 'wrong'})
        known = voice.names(pack)
        self.assertEqual(known, {'guimaraes': voice.SAID['guimaraes'], 'odegaard': voice.SAID['odegaard'], 'smith': 'x'})     # our own list is stronger
        del known['smith']
        self.assertEqual(voice.sounds(speaker, "Gimaraesh, then Erdegard's pass to Smith.", pack['lines'][0]['text'], known), "ɡˌɪməɹˈaɪʃ, then ˈɜːdəɡˌɑːɹd's pass to Smith.")
        speaker.phonemize = lambda text, lang: 'something else'
        self.assertEqual(voice.sounds(speaker, 'Gimaraesh', 'Guimarães', known), 'something else')

    def test_missing_line(self):
        first = self.ids[0]
        self.ev('sent', id=first), self.ev('video', file_id='a')
        self.built(status='retake', lines=[3], unclear=[5])
        j = self.f.job(first)
        self.assertEqual((j['status'], j['wanted']), ('retake', [3, 5]))
        self.assertIn('3. ', self.line.sent[-1][0])
        self.assertNotIn('4. ', self.line.sent[-1][0])

    def test_other_episode_and_skip(self):
        a, b = self.ids[:2]
        self.ev('sent', id=a)
        self.press(f'next:{a}')
        self.assertEqual(self.f.job(b)['status'], 'sent')
        self.press(f'skip:{b}')
        self.assertEqual(self.f.morning()['id'], self.ids[2])

    def test_crash_twice_then_tells_him(self):
        first = self.ids[0]
        self.ev('sent', id=first), self.ev('video', file_id='a')
        self.built(status='crash')
        self.assertEqual(self.f.job(first)['status'], 'recorded')
        self.built(status='crash')
        self.assertEqual(self.f.job(first)['status'], 'broken')
        self.assertIn('محفوظ', self.line.sent[-1][0])

    def test_no_internet_after_the_build(self):
        first, works = self.ids[0], self.line.video
        self.ev('sent', id=first), self.ev('video', file_id='a')

        def down(*a, **q):
            raise OSError('no internet')
        self.line.video = down
        with self.assertRaises(OSError):
            self.built()
        self.assertEqual(self.f.job(first)['status'], 'built')
        self.line.video = works
        self.assertTrue(self.f.build_one())          # sent again, without building again
        self.assertEqual((self.f.job(first)['status'], self.line.videos[-1][0]), ('review', f'{first}_v1.mp4'))

    def test_a_message_that_always_fails(self):
        def broken(*a):
            raise OSError('gone')
        self.ev('sent', id=self.ids[0])
        self.line.fetch, e = broken, dict(seq=50, type='video', file_id='a')
        for _ in range(2):
            with self.assertRaises(OSError):
                self.f.handle(e)
        self.f.handle(e)
        self.assertIn('معرفتش', self.line.sent[-1][0])
        self.assertEqual(self.f.s['seen'], 50)

    def test_same_message_twice(self):
        self.ev('sent', id=self.ids[0])
        e = dict(seq=99, type='video', file_id='a')
        self.f.handle(e), self.f.handle(e)
        self.assertEqual(len(self.f.job(self.ids[0])['videos']), 1)

    def test_video_with_no_episode_open(self):
        self.ev('video', file_id='a')
        self.assertIn('مفيش حلقة', self.line.sent[-1][0])

    def test_wrong_file(self):
        self.line.file = json.dumps(dict(id='../x', kind='match')).encode() + b' ' * 1000
        self.ev('document', file_id='a')
        self.assertIn('مش ملف حلقة', self.line.sent[-1][0])

    def test_state_survives_restart(self):
        self.ev('sent', id=self.ids[0])
        again = worker.Factory(self.line, self.home)
        self.assertEqual(again.waiting()['id'], self.ids[0])

    def test_update_needs_his_button(self):
        old, done = (update.news, update.install, update.fetch), []
        update.news, update.install, update.fetch = lambda: ('abc1234def56', 'حلقات ماتشات'), lambda v: done.append(v) or True, lambda: True
        try:
            self.assertTrue(self.f.offer_update())
            text, buttons = self.line.sent[-1]
            self.assertIn('حلقات ماتشات', text)
            self.assertEqual(buttons, ['up:abc1234def56', 'up:later'])
            self.assertFalse(self.f.offer_update())  # asked once is enough
            self.press('up:later')
            self.assertEqual((done, self.f.restart), ([], False))
            self.f.maker = type('P', (), dict(poll=lambda s: None))()
            self.press('up:abc1234def56')            # not while an episode is being written
            self.assertEqual((done, self.f.restart), ([], False))
            self.f.maker = None
            self.press('up:999999999999')            # the button of an older message: he gets the newest one instead
            self.assertEqual((done, self.line.sent[-1][1]), ([], ['up:abc1234def56', 'up:later']))
            self.press('up:abc1234def56')
            self.assertEqual((done, self.f.restart), (['abc1234def56'], True))
            self.press('up:' + update.git('rev-parse', 'HEAD').stdout.strip()[:12])      # pressed again after it was installed
            self.assertEqual(len(done), 1)
            self.assertIn('بالفعل', self.line.sent[-1][0])
        finally:
            update.news, update.install, update.fetch = old

    # ---- episodes that the Mac writes by itself
    def wrote(self, asked=False, **result):
        """Pretend that supply.py ran and left this result."""
        os.makedirs(worker.MADE, exist_ok=True)
        with open(os.path.join(worker.MADE, 'last.json'), 'w') as f:
            json.dump(result, f)
        self.f.maker, self.f.asked = type('P', (), dict(poll=lambda s: 0))(), asked
        self.f.look_for_new()

    def match_file(self, i='match-1226-newcastle-mancity-haaland30', day=None, kind='match'):
        with open(os.path.join(ROOT, 'episodes', self.ids[0] + '.json'), encoding='utf-8') as f:
            p = json.load(f)
        p.update(id=i, kind=kind, title='A match', day=day or datetime.date.today().isoformat(), look='https://www.youtube.com/results?search_query=x', pages=[dict(site='BBC', url='https://bbc.co.uk')])
        os.makedirs(worker.MADE, exist_ok=True)
        with open(os.path.join(worker.MADE, i + '.json'), 'w', encoding='utf-8') as f:
            json.dump(p, f)
        return i

    def test_a_match_comes_first_and_the_play_waits(self):
        self.ev('sent', id=self.ids[0])
        i = self.match_file()
        self.wrote(kind='match', id=i)
        self.assertEqual(self.f.job(self.ids[0])['status'], 'later')
        if self.f.job(i):                            # after nine o'clock it is sent at once
            self.assertEqual(self.f.waiting()['id'], i)
            self.assertIn('شوف الجول', self.line.sent[-1][0])
            self.assertLess(len(self.line.sent[-1][0]), 4096)
        else:
            self.assertEqual(self.f.morning()['id'], i)

    def test_a_newer_match_goes_before_an_older_one(self):
        day = lambda back: (datetime.date.today() - datetime.timedelta(days=back)).isoformat()
        old, new = self.match_file('match-1219-mancity-hull-haaland76', day(3)), 'match-1226-newcastle-mancity-haaland30'
        self.f.packs = worker.episodes()
        self.ev('sent', id=old)
        self.assertEqual(self.f.morning()['id'], old)
        self.match_file(new, day(1))
        self.f.packs = worker.episodes()
        self.assertEqual(self.f.morning()['id'], new)                                  # it was written at night, so n8n sends it at nine
        self.ev('sent', id=new)
        self.assertEqual((self.f.waiting()['id'], self.f.job(old)['status']), (new, 'later'))
        self.ev('video', file_id='a')
        self.built(status='retake', lines=[2], unclear=[])
        third = self.match_file('match-1227-arsenal-chelsea-saka12', day(0))
        self.wrote(kind='match', id=third)
        self.assertEqual(self.f.waiting()['id'], new)                                  # he has recorded most of this one, so it stays
        self.assertEqual(self.f.morning()['id'], new)

    def test_two_cards_in_the_same_minute(self):
        """At nine n8n sends the match of last week, and just then the Mac finishes the topic of today: the topic stays in front."""
        day = lambda back: (datetime.date.today() - datetime.timedelta(days=back)).isoformat()
        old, new = self.match_file('match-1220-arsenal-manunited-havertz49', day(6)), self.match_file('topic-back-three-frees-dalot', day(0), kind='topic')
        self.f.packs = worker.episodes()
        self.f.offer(self.f.packs[new])
        self.ev('sent', id=old)
        self.assertEqual((self.f.waiting()['id'], self.f.job(old)['status']), (new, 'later'))
        self.f.move(old, 'sent'), self.f.move(new, 'later')                            # this is how an older version left it
        self.f.after_update('next')
        keep, update.fetch = update.fetch, lambda: False
        try:
            self.f.daily()
        finally:
            update.fetch = keep
        self.assertEqual((self.f.waiting()['id'], self.f.job(old)['status'], 'bring' in self.f.s), (new, 'later', False))
        self.f.move(old, 'recorded'), self.f.move(new, 'later')                        # or he recorded the older one before the update: then it is the next one
        self.f.bring_back()
        self.assertEqual((self.f.job(new), self.f.upcoming()['id']), (None, new))
        self.f.offer(self.f.packs[new])
        self.ev('button', data='skip:' + new)                                          # he does not want it: then nobody brings it back
        self.f.move(old, 'sent')
        self.f.bring_back()
        self.assertEqual(self.f.waiting()['id'], old)

    def test_an_old_match_goes_last(self):
        i = self.match_file(day=(datetime.date.today() - datetime.timedelta(days=30)).isoformat())
        self.assertEqual(list(worker.episodes())[-1], i)
        self.assertEqual(worker.path_of(i), os.path.join(worker.MADE, i + '.json'))

    def test_he_asks_for_a_match(self):
        asked = []
        self.f.make = lambda *what, asked=False, log=asked: log.append(what) or True
        self.ev('text', text='ماتش أرسنال')
        self.ev('text', text='ماتش')
        self.ev('text', text='ماتش الأهلي')
        self.assertEqual(asked, [('match', 'Arsenal F.C.'), ('match',)])
        self.assertIn('معرفتش الفريق', self.line.sent[-1][0])
        self.wrote(asked=True, error='bad', why='x')
        self.assertIn('مش متأكد منها', self.line.sent[-1][0])
        n = len(self.line.sent)
        self.wrote(error='no_ai', why='x')           # nobody asked, so nobody is bothered
        self.assertEqual(len(self.line.sent), n)

    def test_he_asks_what_the_analysts_say(self):
        made = []
        self.f.make = lambda *what, asked=False: made.append(what) or True
        old, watch.HOME, watch.KEY = (watch.HOME, watch.KEY), os.path.join(self.home, 'watch'), os.path.join(self.home, 'x.json')
        try:
            self.ev('text', text='أفكار')
            self.assertEqual(made, [('ideas',)])
            q = lambda i, m, kind: dict(id=i, idea='x', ar=f'فكرة {i}', kind=kind, strength=3, match=m, row=m and 'Arsenal 3–2 Man United', items=[dict(name='Tactic Lab', kind='site', title='t', url='u')])
            save(os.path.join(watch.HOME, 'ideas.json'), dict(at=time.time(), seen='', ideas=[q('aa', 'm1', 'goal'), q('bb', None, 'team'), q('cc', None, 'player')]))
            save(os.path.join(worker.MADE, 'last.json'), dict(kind='ideas'))
            self.f.asked = True
            self.f.made()
            self.assertIn('1. ⚽️ فكرة aa\n(Arsenal 3–2 Man United. من: Tactic Lab)\n\n2. 🧠 فكرة bb\n(من: Tactic Lab)\n\n3. 👤 فكرة cc', self.line.sent[-1][0])
            self.ev('text', text='فكرة ٢')
            self.assertEqual(made[-1], ('idea', 'bb'))
            self.ev('text', text='طويل ٣')           # the same topic as the long video
            self.assertEqual((made[-1], self.f.s['week_which']), (('week', 'cc'), 'cc'))
            self.ev('text', text='طويل إزاي نابولي بيضغطوا')
            self.assertEqual(made[-1], ('week', 'إزاي نابولي بيضغطوا'))
            self.ev('text', text='https://youtu.be/abc')                                                  # he saw something and sends only the link
            self.assertEqual(made[-1], ('topic', 'https://youtu.be/abc'))
            self.ev('text', text='موضوع إزاي ليفربول بيضغطوا https://x.com/a/status/7')
            self.assertEqual(made[-1], ('topic', 'إزاي ليفربول بيضغطوا https://x.com/a/status/7'))
            save(os.path.join(worker.MADE, 'last.json'), dict(error='stop', why='مقدرتش أقرا اللينك ده.'))
            self.f.asked = True
            self.f.made()
            self.assertEqual(self.line.sent[-1][0], '⚠️ مقدرتش أقرا اللينك ده.')
            self.ev('text', text='فكرة 5')
            self.assertIn('اختار رقم', self.line.sent[-1][0])
            self.ev('text', text='مصادر')
            self.assertIn('Football Made Simple', self.line.sent[-1][0])
            self.ev('text', text='شيل 1')
            self.assertIn('شلت Football Made Simple', self.line.sent[-1][0])
            self.ev('text', text='تويتر')
            self.assertIn('بفلوس', self.line.sent[-1][0])
            with self.assertRaises(Stop):
                self.f.keep_x_key('short')
        finally:
            watch.HOME, watch.KEY = old

    def test_health_shows_no_secrets(self):
        text = json.dumps(self.f.health(), ensure_ascii=False)
        self.assertNotIn('webhook', text)
        self.assertIn('version', text)

    def test_reminds_once_about_youtube(self):
        os.makedirs(bot.CONFIG)
        self.f.youtube_reminder(0)
        self.assertEqual(self.line.sent, [])         # there is no key yet, so there is nothing he could do
        open(os.path.join(bot.CONFIG, 'youtube_client.json'), 'w').close()
        for _ in range(3):
            self.f.youtube_reminder(-1)
        self.assertEqual(len(self.line.sent), 1)


class Update(unittest.TestCase):
    """A real git repository with a newer version on the other side."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.there, self.here, self.root = os.path.join(self.dir, 'there'), os.path.join(self.dir, 'here'), update.ROOT
        self.sh('git', 'init', '-q', '-b', 'main', self.there, cwd=self.dir)
        self.commit({'tools/a.py': 'old', 'episodes/x.json': '1', 'tests/test_factory.py': '', 'NEWS.txt': 'الأول'})
        self.sh('git', 'clone', '-q', self.there, self.here, cwd=self.dir)
        update.ROOT = self.here

    def tearDown(self):
        update.ROOT = self.root
        shutil.rmtree(self.dir)

    def sh(self, *a, cwd):
        subprocess.run(a, cwd=cwd, check=True, capture_output=True)

    def commit(self, files):
        for name, text in files.items():
            os.makedirs(os.path.dirname(os.path.join(self.there, name)), exist_ok=True)
            with open(os.path.join(self.there, name), 'w', encoding='utf-8') as f:
                f.write(text)
        self.sh('git', 'add', '-A', cwd=self.there)
        self.sh('git', '-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-qm', 'x', cwd=self.there)

    def read(self, name):
        with open(os.path.join(self.here, name), encoding='utf-8') as f:
            return f.read()

    def test_new_episodes_come_in_without_a_question(self):
        self.commit({'episodes/x.json': '2', 'README.md': 'x'})
        self.assertTrue(update.fetch())
        self.assertIsNone(update.news())
        update.episodes()
        self.assertEqual((self.read('episodes/x.json'), self.read('tools/a.py')), ('2', 'old'))
        self.commit({'tools/a.py': 'new', 'NEWS.txt': 'الجديد\n\nقديم'})        # and code may still follow later
        update.fetch()
        version, text = update.news()
        self.assertEqual(text, 'الجديد')
        self.assertTrue(update.install(version))
        self.assertEqual(self.read('tools/a.py'), 'new')
        self.assertIsNone(update.news())

    def test_a_bad_version_is_taken_back(self):
        self.commit({'tools/a.py': 'new', 'tests/test_factory.py': 'raise SystemExit(1)'})
        update.fetch()
        self.assertFalse(update.install(update.news()[0]))
        self.assertEqual(self.read('tools/a.py'), 'old')

    def test_never_writes_over_his_own_changes(self):
        self.commit({'tools/a.py': 'new'})
        update.fetch()
        with open(os.path.join(self.here, 'tools', 'a.py'), 'w') as f:
            f.write('mine')
        with self.assertRaises(Stop):
            update.install(update.news()[0])
        self.assertEqual(self.read('tools/a.py'), 'mine')
        with self.assertRaises(Stop):
            update.install('0' * 12)


class YouTube(unittest.TestCase):
    """The link page, with a pretend Google."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.keep = {k: getattr(youtube_auth, k) for k in ('CFG', 'CLIENT', 'TOKEN', '_exchange', 'channel_name')} | {'hosts': page.HOSTS}
        youtube_auth.CFG, youtube_auth.CLIENT, youtube_auth.TOKEN = self.dir, os.path.join(self.dir, 'youtube_client.json'), os.path.join(self.dir, 'youtube_token.json')
        self.name, self.line = 'Box to Box', FakeLine()
        youtube_auth._exchange = lambda c, **q: dict(access_token='t', refresh_token='r', scope=youtube_auth.SCOPES)
        youtube_auth.channel_name = lambda token: self.name
        self.server = page.serve(type('F', (), dict(line=self.line)), 0)
        self.port = self.server.server_port
        page.HOSTS = {f'127.0.0.1:{self.port}'}

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        page.HOSTS = self.keep.pop('hosts')
        for k, v in self.keep.items():
            setattr(youtube_auth, k, v)
        shutil.rmtree(self.dir)

    def get(self, path):
        class Stay(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a):
                return None
        try:
            r = urllib.request.build_opener(urllib.request.ProxyHandler({}), Stay).open(f'http://127.0.0.1:{self.port}{path}')
            return r.read().decode(), None
        except urllib.error.HTTPError as e:
            return '', e.headers.get('Location')

    def test_link(self):
        self.assertIn('مش موجود', self.get('/youtube')[0])
        down = os.path.join(self.dir, 'down')
        os.makedirs(down)
        for name, project in (('client_secret_1.json', 'another-app'), ('client_secret_2.json', 'box-to-box-5')):
            with open(os.path.join(down, name), 'w') as f:
                json.dump(dict(installed=dict(client_id=name, project_id=project)), f)
        with contextlib.redirect_stdout(io.StringIO()):
            youtube_auth.pick(down)
        self.assertEqual(os.listdir(down), ['client_secret_1.json'])
        self.assertEqual(youtube_auth.client()['client_id'], 'client_secret_2.json')
        self.assertEqual(os.stat(youtube_auth.CLIENT).st_mode & 0o777, 0o600)

        ask = lambda: urllib.parse.parse_qs(urllib.parse.urlparse(self.get('/youtube')[1]).query)
        q = ask()
        self.assertEqual(q['redirect_uri'], ['http://127.0.0.1:8799/youtube/back'])
        self.assertIn('قديمة', self.get('/youtube/back?state=wrong&code=c')[0])
        self.assertIn('قديمة', self.get('/youtube/back?code=c&state=' + q['state'][0])[0])      # one try per sign-in
        self.name = 'Another channel'
        self.assertIn('Another channel', self.get('/youtube/back?code=c&state=' + ask()['state'][0])[0])
        self.assertFalse(os.path.exists(youtube_auth.TOKEN))
        self.name = 'Box to Box'
        self.assertIn('اتربطت', self.get('/youtube/back?code=c&state=' + ask()['state'][0])[0])
        self.assertEqual(os.stat(youtube_auth.TOKEN).st_mode & 0o777, 0o600)
        self.assertIn('زرار النشر', self.line.sent[-1][0])
        self.assertIn('مربوطة بالفعل', self.get('/youtube')[0])


from test_auto import *  # noqa: the update button runs only this file, so it brings the other checks along
from test_watch import *  # noqa
from test_long import Long  # noqa
from test_week import Week  # noqa
from test_photos import Photos  # noqa

if __name__ == '__main__':
    unittest.main()
