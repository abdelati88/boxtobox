#!/usr/bin/env python3
"""Checks how he records the long video part by part, without Telegram, n8n or a camera: python3 tests/test_week.py"""
import json
import os
import shutil
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
from datetime import datetime

os.environ['B2B_CHECK'] = '1'                      # no check may ask the real AI
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, 'tests'), os.path.join(ROOT, 'tools'), os.path.join(ROOT, 'tools', 'auto'), os.path.join(ROOT, 'tools', 'plays')]
import bot
import page
import test_long
import voice
import weekly
import worker
import youtube_upload
from common import save


class Line:
    """Telegram, as far as these checks need it."""

    def __init__(self):
        self.sent, self.videos, self.voices = [], [], []

    def say(self, text, buttons=()):
        self.sent.append((text, [d for r in buttons for _, d in r]))

    def ask(self, path, data, **q):
        self.sent.append((data.get('text', ''), []))
        return {}

    def video(self, path, caption, buttons, wide=False):
        assert os.path.exists(path) and wide and [len(r) for r in buttons] == [1, 2]                      # n8n has places for three buttons
        self.videos.append((os.path.basename(path), caption, [d for r in buttons for _, d in r]))

    def voice(self, path, caption, title):
        self.voices.append((path, title))


class Clock(datetime):
    at = datetime(2026, 12, 28, 10, 0)

    @classmethod
    def now(cls, tz=None):
        return cls.at.replace(tzinfo=tz)


class Week(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        t = test_long.Long()
        t.setUp()
        try:
            cls.written = t.write()
        finally:
            t.tearDown()

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.old = worker.MADE, worker.OUT, bot.CONFIG, voice.FOLDER, worker.datetime.datetime, weekly.subprocess.run
        worker.MADE, worker.OUT, bot.CONFIG, voice.FOLDER = (os.path.join(self.dir, x) for x in ('made', 'out', 'config', 'voice'))
        worker.datetime.datetime = weekly.datetime.datetime = Clock
        os.makedirs(worker.OUT)
        for p in self.written:
            save(os.path.join(worker.MADE, p['id'] + '.json'), p)
        self.line = Line()
        self.f = worker.Factory(self.line, os.path.join(self.dir, 'jobs'))
        self.week, self.parts, self.seq = 'week-1221', self.written[0]['parts'], 0
        weekly.subprocess.run = self.joined
        self.joins = []

    def tearDown(self):
        worker.MADE, worker.OUT, bot.CONFIG, voice.FOLDER, worker.datetime.datetime, weekly.subprocess.run = self.old
        shutil.rmtree(self.dir)

    def joined(self, cmd, **q):                      # pretend that join.py ran
        out = cmd[-1]
        self.joins.append(os.path.basename(out))
        for end in ('.mp4', '.preview.mp4', '.jpg'):
            open(out + end, 'w').close()
        save(out + '.json', dict(status='ready', seconds=421.3, chapters=[f'{k}:00 {n}' for k, n in enumerate(self.written[0]['chapters'])]))

    def record(self, i, name='rec.mp4'):
        folder = os.path.join(self.f.home, i)
        os.makedirs(folder, exist_ok=True)
        self.f.add_video(i, os.path.join(folder, name))

    def built(self, i, **r):
        self.assertEqual(self.f.job(i)['status'], 'recorded')
        self.f.deliver(self.f.job(i), self.f.packs[i], dict(dict(status='ready', seconds=70, lines=[], unclear=[]), **r))

    def test_the_first_part_is_a_sample(self):
        self.f.offer_new_week()
        film = os.path.join(self.dir, 'episode.mp4')
        with open(film, 'w', encoding='utf-8') as f:
            f.write('x')
        self.record(self.parts[0])
        self.built(self.parts[0], video=film)
        name, caption, buttons = self.line.videos[-1]
        self.assertEqual((name, buttons), ('episode.mp4', [f'{x}:{self.parts[0]}' for x in ('go', 'again', 'left')]))
        self.assertLess(len(caption), 1024)
        for data, said in zip(buttons, ('فاضل 6 أجزاء', 'سجّله كله تاني', 'فاضل 6 من 7')):
            self.press(data)
            self.assertIn(said, self.line.sent[-1][0])
        self.record(self.parts[0])                   # the light was bad: he sees the new one too
        self.built(self.parts[0], video=film)
        self.assertEqual(len(self.line.videos), 2)
        self.record(self.parts[1])                   # after that only the whole video
        self.built(self.parts[1], video=film)
        self.assertEqual(len(self.line.videos), 2)

    def press(self, data):
        self.seq += 1
        self.f.handle(dict(seq=self.seq, type='button', data=data))

    def test_from_the_script_to_youtube(self):
        self.assertTrue(self.f.offer_new_week())
        text = self.line.sent[-1][0]
        self.assertIn('7 أجزاء', text)
        self.assertIn('شوف الأجوال الأول', text)
        self.assertLess(len(text), 4096)
        self.assertFalse(self.f.offer_new_week())    # once
        self.assertEqual({self.f.job(i)['status'] for i in self.parts}, {'open'})
        self.assertIsNone(self.f.waiting())          # the episode of the day is another matter
        self.assertNotIn(self.week, [p['id'] for p in [self.f.upcoming()]])
        self.assertFalse(self.f.build_one())
        self.record(self.parts[2])                   # any order
        self.built(self.parts[2], status='retake', lines=[4, 5], unclear=[])
        self.assertEqual((self.f.job(self.parts[2])['status'], self.f.job(self.parts[2])['wanted']), ('again', [4, 5]))
        self.assertIn('جول 2', self.line.sent[-1][0])
        n = len(self.line.sent)
        for i in self.parts:
            self.record(i)
            self.built(i)
        self.assertEqual(len(self.line.sent), n)     # no message for every part
        self.assertTrue(self.f.build_one())
        self.assertEqual(self.joins, [self.week + '_v1'])
        name, caption, buttons = self.line.videos[-1]
        self.assertEqual((name, buttons), (f'{self.week}_v1.preview.mp4', [f'ok:{self.week}:1', f'redo:{self.week}:1', f'drop:{self.week}:1']))
        self.assertIn('7:01', caption)
        self.assertNotIn('👂', caption)
        self.assertLess(len(caption), 1024)
        self.assertFalse(self.f.build_one())
        self.press(f'redo:{self.week}:1')            # one line again
        self.assertFalse(self.f.build_one())         # not before he has recorded it
        self.record(self.parts[1])
        self.assertFalse(self.f.join_week())
        for p in self.parts[:2]:                     # two parts have the same photo; the others were made before there were photos
            save(os.path.join(self.f.home, p, 'photos.json'), [dict(name='Bruno', by='Ann', licence='CC BY 4.0', licence_url='https://cc.org/by', link='https://commons.wikimedia.org/?curid=5')])
        self.built(self.parts[1], unclear=[2], notes=['lips'])
        self.assertTrue(self.f.build_one())
        self.assertIn('👂 جول 1: Camello، سطر 2: United are losing', self.line.videos[-1][1])
        self.assertIn('👄 جول 1', self.line.videos[-1][1])
        self.assertLess(len(self.line.videos[-1][1]), 1024)
        self.assertEqual(self.joins[-1], self.week + '_v2')
        self.press(f'ok:{self.week}:1')              # the button of the old version
        self.assertEqual(self.f.job(self.week)['status'], 'review')
        os.makedirs(bot.CONFIG)
        open(os.path.join(bot.CONFIG, 'youtube_token.json'), 'w').close()
        published, self.f.publish = [], lambda j, p, privacy: published.append((j['id'], privacy))
        self.press(f'pub:{self.week}:2')
        self.assertEqual(published, [])              # not without his approval
        self.press(f'ok:{self.week}:2')
        text, buttons = self.line.sent[-1]
        self.assertIn('0:00 Intro', text)
        self.assertEqual(buttons, [f'pub:{self.week}:2', f'priv:{self.week}:2'])
        self.press(f'pub:{self.week}:2')
        self.assertEqual(published, [(self.week, 'public')])
        with open(os.path.join(worker.OUT, self.week + '_v2.upload.json'), encoding='utf-8') as f:
            body = youtube_upload.build_body(json.load(f), 'public')['snippet']
        self.assertNotIn('#shorts', body['description'].lower())
        self.assertIn('6:00 What we learned', body['description'])
        self.assertEqual(body['description'].count('Bruno: Ann, CC BY 4.0, https://commons.wikimedia.org/?curid=5'), 1)

    def test_the_page_shows_both(self):
        self.f.offer_new_week()
        short = self.f.upcoming()['id']
        server, hosts = page.serve(self.f, 0), page.HOSTS
        here = f'127.0.0.1:{server.server_port}'
        page.HOSTS = {here}
        web = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        now = lambda q='': json.loads(web.open(f'http://{here}/api/now?id={q}').read())

        def post(i):
            try:
                return web.open(urllib.request.Request(f'http://{here}/api/record?id={i}', data=b'v' * 30_000, headers={'Origin': 'http://' + here, 'Content-Type': 'video/webm'})).status
            except urllib.error.HTTPError as e:
                return e.code
        try:
            self.assertEqual(json.loads(web.open(f'http://{here}/status/refused').read()), [])
            q = now()                                # nothing else is waiting: the first part
            self.assertEqual((q['id'], q['status'], q['title'], len(q['week']['parts'])), (self.parts[0], 'sent', 'البداية', 7))
            self.assertIsNone(q['short'])
            self.assertTrue(all(p['seconds'] >= 5 and p['seconds'] % 5 == 0 for p in q['week']['parts']))                      # the page says how long each part and the whole video are
            self.f.move(short, 'sent')
            self.assertEqual(now()['id'], short)     # the episode of the day goes first
            self.assertGreaterEqual(now()['short']['seconds'], 20)
            self.assertEqual(now(self.parts[3])['id'], self.parts[3])
            self.assertIn('youtube.com', now(self.parts[3])['part']['look'])
            self.assertEqual(post(self.parts[3]), 200)
            self.assertEqual((now(self.parts[3])['status'], post(self.parts[3])), ('recorded', 409))
            self.built(self.parts[3])
            q = now(self.parts[3])                   # finished, but he may still change a line
            self.assertEqual((q['status'], q['redo'], q['part']['status']), ('retake', True, 'done'))
            self.assertEqual(now('short')['id'], short)
            self.press(f'drop:{self.week}')
            self.assertEqual((now()['id'], now(self.parts[0])['id'], post(self.parts[0])), (short, short, 409))
        finally:
            server.shutdown()
            server.server_close()
            page.HOSTS = hosts

    def test_a_recording_finds_its_part(self):
        self.f.offer_new_week()
        self.seq += 1
        self.line.fetch = lambda file_id, out: open(out, 'w').close() or out
        self.f.handle(dict(seq=self.seq, type='video', file_id='x'))                                      # from his phone, and he read the third part
        self.assertEqual(self.f.job(self.parts[0])['status'], 'recorded')
        self.built(self.parts[0], status='other', id=self.parts[2])
        self.assertEqual([self.f.job(i)['status'] for i in self.parts[:3]], ['open', 'open', 'recorded'])
        self.assertIn('جول 2', self.line.sent[-1][0])

    def test_one_video_a_week(self):
        made = []
        self.f.make = lambda *what, asked=False: made.append(what) or True
        self.assertTrue(self.f.week_due())           # Monday: this week has none yet
        self.f.s['made_at'] = 9e9
        self.f.look_for_new()
        self.assertEqual(made, [('week',)])
        self.f.look_for_new()                        # and not again at once
        self.assertEqual(len(made), 1)
        for _ in range(weekly.TRIES):
            self.f.week_written(dict(kind='week', error='bad'), False)
        self.assertFalse(self.f.week_due())
        self.assertIn('الأسبوع الجاي', self.line.sent[-1][0])
        n = len(self.line.sent)
        self.f.week_written(dict(kind='week', error='no_ai'), False)                                      # the tool has reached its limit: he does not need to know
        self.assertEqual(len(self.line.sent), n)
        self.f.week_written(dict(kind='week', error='no_ai'), True)
        self.assertEqual(self.f.s['week_wanted'], 'week-1228')

    def test_a_new_version_goes_on_by_itself(self):
        made = []
        self.f.make = lambda *what, asked=False: made.append(what) or True
        self.f.after_update('one')
        self.assertNotIn('week_wanted', self.f.s)    # nothing was begun
        os.makedirs(self.f.made_here('week-notes/week-1228'))
        self.f.s.update(week_tries={'week-1228': weekly.TRIES}, week_at=9e9, made_at=9e9)
        self.f.after_update('one')                   # the same version: it knows that it cannot
        self.f.look_for_new()
        self.assertEqual(made, [])
        self.f.after_update('two')
        self.f.look_for_new()
        self.assertEqual(made, [('week',)])
        for _ in range(weekly.TRIES):                # and it does not try for ever
            self.assertEqual(self.f.s['week_wanted'], 'week-1228')
            self.f.week_written(dict(kind='week', error='bad', why='no good script'), False)
        self.assertNotIn('week_wanted', self.f.s)
        self.assertIn('معداش الفحص', self.line.sent[-1][0])

    def test_the_weekend_only_finishes(self):
        saturday = datetime(2027, 1, 2, 10, 0)
        self.assertFalse(self.f.week_due(saturday))  # nothing new at the weekend
        os.makedirs(self.f.made_here('week-notes/week-1228'))
        self.assertTrue(self.f.week_due(saturday))   # but what was begun goes on
        self.assertFalse(self.f.week_due(datetime(2027, 1, 2, 4, 0)))
        self.assertTrue(self.f.week_due(datetime(2027, 1, 4, 10, 0)))                                     # and Monday starts the next one

    def test_his_wish_comes_before_the_long_video(self):
        """Writing it takes an hour. When he asks for a match meanwhile, it stops, and goes on later."""
        started, popen = [], worker.subprocess.Popen

        def sleeper(cmd, **q):                       # never the real writer: these checks also run on his Mac
            started.append(popen([sys.executable, '-c', 'import time; time.sleep(60)'], start_new_session=True))
            return started[-1]
        worker.subprocess.Popen = sleeper
        try:
            self.assertTrue(self.f.make('week'))
            self.assertFalse(self.f.make('auto'))    # nobody asked
            self.assertTrue(self.f.make('match', 'Arsenal F.C.', asked=True))
            self.assertIsNotNone(started[0].poll())
            self.assertEqual((self.f.making, self.f.s['week_wanted']), ('match', 'week-1228'))
            self.assertFalse(self.f.pause_week())    # a match is never thrown away
        finally:
            worker.subprocess.Popen = popen
            for p in started:
                p.kill()
                p.wait()

    def test_a_begun_video_is_finished_first(self):
        self.f.offer_new_week()
        new = json.loads(json.dumps(self.written).replace('week-1221', 'week-1228'))
        new[0]['day'] = '2026-12-28'
        for p in new:
            save(os.path.join(worker.MADE, p['id'] + '.json'), p)
        self.record(self.parts[0])
        self.f.packs = worker.episodes()
        self.assertFalse(self.f.offer_new_week())
        self.assertEqual(self.f.week()['id'], self.week)
        self.f.move(self.parts[0], 'open', videos=[])
        self.assertTrue(self.f.offer_new_week())     # not begun: the new one takes its place
        self.assertEqual((self.f.week()['id'], self.f.job(self.week)['status']), ('week-1228', 'old'))
        self.assertTrue(self.f.week_said('طويل'))
        self.assertIn('فاضل 7 من 7', self.line.sent[-1][0])
        self.assertTrue(self.f.week_said('الغي الطويل'))
        self.assertIsNone(self.f.week())


if __name__ == '__main__':
    unittest.main()
