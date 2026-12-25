#!/usr/bin/env python3
"""Checks the whole conversation without Telegram, n8n or a camera: python3 tests/test_factory.py"""
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import bot
import worker


class FakeLine:
    def __init__(self):
        self.sent, self.videos, self.file = [], [], b'v' * 5000

    def ask(self, path, data, raw=False, timeout=0):
        self.sent.append((data.get('text', ''), [b['data'] for r in data.get('buttons', []) for b in r]))
        return {}

    say = bot.Line.say

    def video(self, path, caption, buttons):
        assert os.path.exists(path)
        self.videos.append((os.path.basename(path), caption, [d for r in buttons for _, d in r]))

    def fetch(self, file_id, out):
        with open(out, 'wb') as f:
            f.write(self.file)
        return out


class Talk(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.line = FakeLine()
        self.f = worker.Factory(self.line, self.home)
        self.old_out, worker.OUT = worker.OUT, os.path.join(self.home, 'out')
        self.old_cfg, bot.CONFIG = bot.CONFIG, os.path.join(self.home, 'config')
        self.seq, self.ids = 0, list(self.f.packs)

    def tearDown(self):
        worker.OUT, bot.CONFIG = self.old_out, self.old_cfg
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
        self.assertGreaterEqual(len(self.f.packs), 6)
        for p in self.f.packs.values():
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

        def down(*a):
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


if __name__ == '__main__':
    unittest.main()
