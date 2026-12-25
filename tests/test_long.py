#!/usr/bin/env python3
"""Checks the long video of the week with a pretend AI: python3 tests/test_long.py"""
import contextlib
import copy
import datetime
import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest

os.environ['B2B_CHECK'] = '1'                      # no check may ask the real AI
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, 'tools'), os.path.join(ROOT, 'tools', 'auto'), os.path.join(ROOT, 'tools', 'plays'), os.path.join(ROOT, 'tests')]
import bot
import brain
import direct
import long
import match
import sources
import speak
import stage
import topic
import watch
import wide
import wiki
import writer
from common import BAR, save
from test_auto import example, nulls

DAY = datetime.date(2026, 12, 25)


def talk(text, goal=None, poster=None, a=None, b=None, view='tv', marks=(), say=None):
    return dict(text=text, say=say, view=view, ball=True, sync=[], marks=[dict(m) for m in marks], goal=goal, poster=poster, **{'from': a}, to=b)


# An opening and an end as a good answer of the AI looks like. The pretend goals are all the same move with other scorers.
OPENING = [talk('Five goals this week. And every time, somebody moves before the pass.', poster='Five goals.|One secret.'),
           talk('Here the whole defence looks at the ball.', 0, a='e1', b='e1', view='top', marks=[dict(do='rival', who='d_lcb d_cb d_rcb')]),
           talk('Here nobody sees the right back.', 1, a='e1', b='e2', marks=[dict(do='star', who='white'), {'do': 'run', 'who': 'white', 'from': 's1', 'to': 's3'}]),
           talk('And this one looks lucky. It is not.', 2, a='e2', b='s3', view='right', marks=[{'do': 'ball', 'from': 'e2', 'to': 's3'}]),
           talk('Watch all five, and you will see the run before it happens.', poster='See it|before it|happens')]
END = [talk('So, what did we learn this week?', poster='What did|we learn?'),
       *(talk(f'{n}. {t}', k, a='e1', b='e2+0.3', view='top' if k % 2 else 'tv', marks=[dict(do='star', who='white')]) for k, (n, t) in enumerate(
           [('One', 'When they sit deep, go over them.'), ('Two', 'Run before the pass, not after it.'), ('Three', 'Look at the man without the ball.'), ('Four', 'The last pass goes back across goal.'), ('Five', 'The goalkeeper follows the ball, so move it.')])),
       talk('It is always the same secret. The ball is fast, but a good idea is faster.', poster='The idea|is faster'),
       talk('Which goal was the best one for you? Tell me. The next goal comes tomorrow.', poster='Which one|was the best?')]


OPENING_T = [talk('This goalkeeper has the ball, and he does nothing. Why?', poster='He waits.|Why?'),
             talk('Here a striker runs at him, all alone.', 0, a='s1+1.2', b='e1', marks=[dict(do='rival', who='striker', name=True)]),
             talk('Here nobody sees the midfielder behind that striker.', 1, a='e1', b='s4', view='top', marks=[dict(do='star', who='six')]),
             talk('And here one touch beats the whole press.', 2, a='s4', b='key', view='right', marks=[{'do': 'ball', 'from': 'last', 'to': 'key'}]),
             talk('Watch five steps, and you will never be afraid of a press again.', poster='Five steps|to beat|a press')]
END_T = [talk('So, what can you copy from this team?', poster='What can|you copy?'),
         *(talk(f'{n}. {t}', k, a='e2', b='s4', view='top' if k % 2 else 'tv', marks=[dict(do='star', who='six')]) for k, (n, t) in enumerate(
             [('One', 'Wait until they run at you.'), ('Two', 'Stand wide, so one man cannot guard two.'), ('Three', 'Come short behind the presser.'), ('Four', 'Play forward with the first touch.'), ('Five', 'Drop into the space that he left.')])),
         talk('The press is not your enemy. It opens the door for you.', poster='The press|opens the door'),
         talk('Which team waits best right now? Tell me. The next idea comes tomorrow.', poster='Who waits|best?')]


class Long(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.old = [(m, k, getattr(m, k)) for m, k in ((match, 'ask'), (writer, 'ask'), (long, 'ask'), (sources, 'verify'), (wiki, 'squad'), (watch, 'HOME'), (writer, 'REFUSED'))]
        writer.REFUSED = os.path.join(self.dir, 'refused.json')
        watch.HOME, sources.verify, wiki.squad = os.path.join(self.dir, 'watch'), lambda s: [(i, None) for i in range(len(s))], lambda a: []
        with open(os.path.join(ROOT, 'tests', 'data', 'season.txt'), encoding='utf-8') as f:
            self.games = wiki.matches(None, 'Arsenal F.C.', f.read())
        self.quiet = contextlib.redirect_stdout(io.StringIO())
        self.quiet.__enter__()
        self.asked, self.stop_at = [], None
        self.chapter, text = example('example_chapter.json', '{"phase"')
        self.facts = text.split('ANSWER')[0].split('\n- ')[1:]
        match.ask = writer.ask = long.ask = self.ask

    def tearDown(self):
        self.quiet.__exit__(None, None, None)
        for m, k, v in self.old:
            setattr(m, k, v)
        shutil.rmtree(self.dir)

    def ask(self, task, prompt, schema, web=False):
        if self.stop_at and self.stop_at in task:
            raise brain.NoBrain(dict(claude='limit'))
        self.asked.append((task, web))
        if 'research' in task:
            row = re.findall(r'- minute (\S+): (.+?) for ', prompt)[0]
            a = dict(goal=dict(minute=row[0], scorer=row[1]), idea=None, facts=[dict(text=x, sources=[0, 1]) for x in self.facts], sources=[dict(url='https://a.com/1', site='The Analyst', quote='x'), dict(url='https://b.com/1', site='GOAL', quote='x')], back_line_home=5, back_line_away=5, unsure=[], lesson='x')
        elif 'plan' in task:
            a = dict(theme='Every goal starts with somebody who moves before the pass.', title='Nobody saw this run', why='الفكرة إن حد بيتحرك قبل الباصة.', thumb=['NOBODY', 'SEES HIM'], hashtags=['#tactics'], goals=[dict(goal=k, angle='x', note=f'Lesson {k}') for k in (2, 0, 1, 4, 3)])
        elif 'check' in task:
            a = dict(problems=[])
        elif 'chapter' in task:
            k, who = int(task.split()[1]), re.search(r'scorer (.+?)\. ', prompt)[1].split()[-1]
            a = json.loads(json.dumps(self.chapter, ensure_ascii=False).replace('Number one', 'Number ' + long.NUMBER[k - 1]).replace('Havertz', who).replace('Hahverts', who))
            a = nulls(a, schema)
        else:
            a = dict(opening=copy.deepcopy(OPENING), end=copy.deepcopy(END))
            for x in a['opening'] + a['end']:
                x['marks'] = [nulls(m, writer.MARK) for m in x['marks']]
        brain.fits(a, schema)
        return a

    def write(self):
        return long.write(DAY, self.games, [], [], self.dir)

    def test_a_whole_video(self):
        video, *parts = self.write()
        self.assertEqual((video['id'], video['parts']), ('week-1221', [f'week-1221-{n}' for n in range(1, 8)]))
        self.assertEqual([p['id'] for p in parts], video['parts'])
        self.assertEqual(len({n for n in video['names']}), 7)
        self.assertEqual({t for t, w in self.asked if w}, {'research 1'})                                 # only the research may use the web
        for rate in (1.0, 1.15):                     # longer than six minutes, also when he reads fast
            self.assertGreater(sum(speak.pretend(p, rate)['dur'] for p in parts), 368)
        for p in parts:
            tl = speak.pretend(p)
            q, info = direct.props(p, tl)
            self.assertEqual((q['wide'], len(q['cam']), info['out_of_picture']), (True, q['frames'], []), p['id'])
            self.assertLess(abs(q['frames'] / 30 / BAR - round(q['frames'] / 30 / BAR)), .02)              # whole bars, so the music goes on
        first, last = parts[0], parts[-1]
        self.assertIsNone(first['drop'])
        self.assertEqual([x['set'] for x in first['shots']], [0, 0, 1, 2, 0])
        self.assertEqual([x['text'] for x in next(s for s in last['show'] if s['k'] == 'list')['items']], ['Go over them'] * 5)
        self.assertEqual([s['a'] for s in parts[3]['show'] if s['k'] == 'card'], ['3'])

    def test_a_chapter_may_say_its_own_number(self):
        """The facts of the fourth goal do not have to contain a four."""
        plain = lambda t: t.replace('changed to five at the back', 'changed to a deeper defence').replace('came four minutes after', 'came soon after').replace('four minutes after half time', 'very soon after half time').replace(
            'Now it is five at the back', 'Now they defend very deep').replace('over five men', 'over everybody').replace('through five defenders', 'through the defenders').replace('in front of the five', 'in front of them')
        self.facts, self.chapter = [plain(f) for f in self.facts], json.loads(plain(json.dumps(self.chapter, ensure_ascii=False)))
        _, *parts = self.write()
        self.assertEqual([p['lines'][0]['text'].split('.')[0] for p in parts[1:6]], ['Number one', 'Number two', 'Number three', 'Number four', 'Number five'])
        self.assertFalse(os.path.exists(writer.REFUSED))

    def test_a_topic_in_five_parts(self):
        """The long video about something that the pages talk about: a manager, a way of playing."""
        part, text = example('example_part.json', '{"phase"')
        facts = [x.strip() for x in text.split('ANSWER')[0].split('\n- ')[1:]]
        names, asked = ['The bait', 'Two wide men', 'Behind his back', 'One touch', 'The free man'], []

        def ask(task, prompt, schema, web=False):
            asked.append((task, prompt, web))
            if self.stop_at and self.stop_at in task:
                raise brain.NoBrain(dict(claude='limit'))
            if 'research' in task:
                rich = 'seven minutes' in prompt
                a = dict(subject='How Chelsea wait for the press', label='Chelsea: build-up', club='Chelsea F.C.', opponent=None, facts=[dict(text=x, sources=[0, 1, 2]) for x in (facts * 3)[:18 if rich and 'thin' not in prompt else 4]],
                         sources=[dict(url=f'https://{x}.com/1', site=x, quote='x') for x in ('Guardian', 'Voice', 'Posts')], back_line=4, unsure=[], lesson='x')
            elif 'plan' in task:
                a = dict(theme='They wait until the press comes, and then they play behind it.', title='Why Chelsea wait with the ball', why='تشيلسي بيستنى الضغط بمزاجه.', thumb=['WHY THEY', 'WAIT'], hashtags=['#tactics'],
                         parts=[dict(name=n, angle='x', note=f'Lesson {i}', facts=[0, i + 1]) for i, n in enumerate(names)])
            elif 'check' in task:
                a = dict(problems=[])
            elif 'chapter' in task:
                a = nulls(part, schema)
            else:
                a = dict(opening=copy.deepcopy(OPENING_T), end=copy.deepcopy(END_T))
                for x in a['opening'] + a['end']:
                    x['marks'] = [nulls(m, writer.MARK) for m in x['marks']]
            brain.fits(a, schema)
            return a
        old, topic.ask = topic.ask, ask
        writer.ask = long.ask = ask
        lead = lambda i, idea: dict(id=i, idea=idea, ar='فكرة', kind='team', rich=True, strength=4, match=None, row=None, items=[dict(name='Tactic Lab', kind='youtube', title='Why Chelsea wait', url='https://y.com/1', day='2026-12-25')])
        try:
            self.stop_at = 'chapter 3'
            with self.assertRaises(brain.NoBrain):
                topic.long_video('week-1221', DAY, [lead('a', 'a thin topic'), lead('b', 'how Chelsea wait')], self.dir)
            self.assertEqual(sum('research' in t for t, _, _ in asked), 4)                                # three times for the thin one, then the next topic
            self.stop_at, asked[:] = None, []
            video, *parts = topic.long_video('week-1221', DAY, [], self.dir)                             # it knows its topic, also when the pages talk about something else by now
            self.assertEqual([t for t, _, _ in asked if 'research' in t or 'plan' in t or 'chapter 1' in t], [])
            with self.assertRaises(stage.Bad):
                topic.long_video('week-1228', DAY, [lead('a', 'a thin topic')], self.dir)
        finally:
            topic.ask = old
        self.assertEqual((video['id'], video['parts'], video['topic']), ('week-1221', [f'week-1221-{n}' for n in range(1, 8)], 'How Chelsea wait for the press'))
        self.assertEqual((video['names'][1], video['chapters'][1], video['looks'], video['talk']), ('جزء 1: The bait', 'The bait', [], [dict(name='Tactic Lab', url='https://y.com/1')]))
        self.assertIn('Why Chelsea wait with the ball', bot.week_card(video))
        self.assertIn('👀 الصفحات اللي اتكلمت عن الموضوع:\nTactic Lab: https://y.com/1', bot.week_card(video))
        self.assertNotIn('الأجوال', bot.week_card(video))
        self.assertGreater(sum(speak.pretend(p, 1.15)['dur'] for p in parts), 368)
        for p in parts:
            tl = speak.pretend(p)
            q, info = direct.props(p, tl)
            self.assertEqual((q['wide'], q['goal'], len(q['cam']), info['out_of_picture']), (True, False, q['frames'], []), p['id'])
            self.assertIn('example', p['credit'])
        self.assertEqual([(s['a'], s['text'], s['sub']) for s in parts[3]['show'] if s['k'] == 'card'], [('3', 'Behind his back', 'Chelsea: build-up')])
        self.assertEqual([x['text'] for x in next(s for s in parts[-1]['show'] if s['k'] == 'list')['items']], ['Wait for the press'] * 5)
        checks = [p for t, p, _ in asked if 'check' in t]
        self.assertEqual([len(checks), sum('ONE EXAMPLE' in p for p in checks)], [5, 5])                 # parts 3, 4 and 5 after the pause, the opening and the end
        first = next(p for t, p, _ in asked if 'opening' in t)
        self.assertIn('PART 0 (chapter 1): The bait. Lesson: "Wait for the press"', first)
        self.assertNotIn('GOAL 0', first)

    def test_the_whole_pitch_from_above(self):
        """A part about a full-back who runs from one box to the other: the look back shows the whole way, and the camera stands still while arrows are drawn."""
        with open(os.path.join(ROOT, 'tests', 'data', 'topic_rodri_part.json'), encoding='utf-8') as f:
            q = nulls(json.load(f), topic.CHAPTER)
        brain.fits(q, topic.CHAPTER)
        t = topic.Topic(dict(facts=['Barcelona have ten men, Rodri stands between García and Cubarsí, 10 of 11 long balls arrive, and Cancelo, Koundé, Pedri and Raphinha play'], pages=[], label='Rodri at Barcelona', club=None, opponent=None))
        story = writer.story(q, True)
        self.assertEqual(long.check_chapter(0, False)(story) + writer.check_numbers(story['lines'], t.allowed) + t.check_people(story), [])
        m = t.move(story)
        p = wide.make('goal', story, [m], dict(id='week-x-2', kind='part', credit='x', sounds={}), card=dict(number='1', text='The empty place', sub='x'), note=q['note'], tag='1 / 5', least=long.LEAST['goal'])
        self.assertEqual(wide.audit(p, wide.SECONDS['goal']), [])
        self.assertTrue(all(isinstance(k, list) for k in p['shots'][-1]['cam']))

    def test_a_pause_loses_nothing(self):
        self.stop_at = 'chapter 3'
        with self.assertRaises(brain.NoBrain):
            self.write()
        done = [t for t, _ in self.asked]
        self.assertEqual(sum('research' in t for t in done), 5)
        self.stop_at, self.asked = None, []
        self.assertEqual(len(self.write()), 8)
        self.assertEqual([t for t, _ in self.asked if 'research' in t or 'plan' in t or 'chapter 1' in t or 'chapter 2' in t], [])

    def test_what_the_program_refuses(self):
        good = nulls(self.chapter, long.CHAPTER)
        shape = lambda **q: long.check_chapter(0)(writer.story(dict(good, **q)))
        self.assertEqual(shape(), [])
        self.assertIn('line 1 should start with "Number two."', long.check_chapter(1)(writer.story(good)))
        self.assertTrue(any('words' in b for b in shape(lines=good['lines'][:13])))
        plan = self.ask('plan', '', long.PLAN)
        self.assertEqual(long.check_plan(plan), [])
        self.assertEqual(len(long.check_plan(dict(plan, thumb=['MUCH TOO LONG ROW', 'X'], goals=plan['goals'][:4] + plan['goals'][:1]))), 3)
        with self.assertRaises(stage.Bad):           # one match is not a week
            long.write(DAY, self.games[:1], [], [], self.dir)


if __name__ == '__main__':
    if sys.argv[1:2] == ['--keep']:                  # python3 tests/test_long.py --keep <folder>: the pretend video as files, to look at it
        t = Long()
        t.setUp()
        packs = t.write()
        t.tearDown()
        for p in packs:
            save(os.path.join(sys.argv[2], p['id'] + '.json'), p, compact=True)
        print([(p['id'], round(speak.pretend(p)['dur']), sum(len(x['text'].split()) for x in p['lines'])) for p in packs[1:]])
    else:
        unittest.main()
