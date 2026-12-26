#!/usr/bin/env python3
"""Checks the part that writes episodes by itself, with a pretend AI and no internet: python3 tests/test_auto.py"""
import contextlib
import copy
import datetime
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

os.environ['B2B_CHECK'] = '1'                      # no check may ask the real AI
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, 'tools'), os.path.join(ROOT, 'tools', 'auto'), os.path.join(ROOT, 'tools', 'plays')]
import brain
import match
import plays
import rebuild
import sources
import stage
import supply
import topic
import watch
import wiki
import worker
import writer

SQUADS = {'Arsenal F.C.': [('39', 'MF', 'Bruno Guimarães', 'Bruno Guimarães'), ('4', 'DF', 'Ben White', 'Ben White'), ('29', 'FW', 'Kai Havertz', 'Kai Havertz')], 'Manchester United F.C.': [('5', 'DF', 'Harry Maguire', 'Harry Maguire')]}


def example(name, start):
    text = writer.example(name)
    return json.loads(text[text.index(start):]), text


def nulls(x, s):
    """The AI tools must return every field; what is not used is null."""
    if 'object' in s['type']:
        return {k: nulls(x[k], v) if k in x else None for k, v in s['properties'].items()}
    return [nulls(i, s['items']) for i in x] if s['type'] == 'array' else x


def first():
    """The episode that comes first, without the matches and topics that the repository brings: they are news for some days only."""
    return next(i for i, p in worker.episodes().items() if p['kind'] == 'play' or os.path.exists(os.path.join(worker.MADE, i + '.json')))


class Auto(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.old = [(m, k, getattr(m, k)) for m, k in ((match, 'ask'), (writer, 'ask'), (sources, 'verify'), (wiki, 'squad'), (wiki, 'recent'), (supply, 'MADE'), (worker, 'MADE'), (supply, 'used_goals'), (supply, 'worth'), (watch, 'HOME'), (watch, 'calmly'), (watch, 'refresh'), (writer, 'REFUSED'), (topic, 'ask'))]
        writer.REFUSED = os.path.join(self.dir, 'refused.json')
        self.read = []
        watch.HOME, watch.calmly, watch.refresh = os.path.join(self.dir, 'watch'), lambda games, told=(), strict=False: watch.ideas(), lambda force=False: self.read.append(force)
        supply.MADE = worker.MADE = os.path.join(self.dir, 'made')
        with open(os.path.join(ROOT, 'tests', 'data', 'season.txt'), encoding='utf-8') as f:
            self.games = wiki.matches(None, 'Arsenal F.C.', f.read())
        self.asked, self.starts, self.quiet = [], [], contextlib.redirect_stdout(io.StringIO())
        self.quiet.__enter__()
        sources.verify, wiki.squad = lambda s: [(i, None) for i in range(len(s))], lambda a: SQUADS.get(a, [])
        self.good, text = example('example_match.json', '{"phase"')
        self.good = nulls(self.good, writer.MATCH_SCHEMA)
        self.found = dict(goal=dict(minute='49', scorer='Kai Havertz'), idea=None, facts=[dict(text=x, sources=[0, 1]) for x in text.split('ANSWER')[0].split('\n- ')[2:]],
                          sources=[dict(url='https://a.com/1', site='The Analyst', quote='x'), dict(url='https://b.com/1', site='GOAL', quote='x')], back_line_home=4, back_line_away=5, unsure=['who marked White'], lesson='x')

    def tearDown(self):
        self.quiet.__exit__(None, None, None)
        for m, k, v in self.old:
            setattr(m, k, v)
        shutil.rmtree(self.dir)

    def answers(self, *scripts, problems=()):
        scripts, problems, last = list(scripts), list(problems), []

        def ask(task, prompt, schema, web=False):
            self.asked.append((task, prompt, web))
            if 'research' in task:
                a = self.found
            elif 'check' in task:
                a = dict(problems=problems.pop(0) if problems else [])
            elif 'first line' in task:               # normally the line that is there already
                a = dict(options=['a', 'b', 'c', 'd'], line=self.starts.pop(0) if self.starts else last[-1]['lines'][0])
            else:
                a = scripts.pop(0)
                last.append(a)
            brain.fits(a, schema)
            return copy.deepcopy(a)
        match.ask = writer.ask = topic.ask = ask

    # ---- facts
    def test_results_from_wikipedia(self):
        united, madrid, rayo = self.games             # the match without a score yet is left out
        self.assertEqual((united['home'], united['score'], united['away'], united['day']), ('Arsenal', '3–2', 'Manchester United', '2026-12-20'))
        self.assertEqual([(g['name'], g['minute'], g['after']) for g in united['goals']], [('Tzolis', '7', '1–0'), ('Hincapié', '32', '2–0'), ('Fernandes', '45+4', '2–1'), ('Havertz', '49', '3–1'), ('Fernandes', '52', '3–2')])
        self.assertEqual([g['minute'] for g in wiki.tellable(united)], ['7', '32', '49', '52'])          # not the penalty
        self.assertEqual(madrid['cup'], 'Champions League')
        self.assertNotIn('51', [g['minute'] for g in wiki.tellable(rayo)])                                # not the own goal
        self.assertGreater(wiki.interest(madrid), wiki.interest(rayo))
        self.assertEqual(wiki.club_named('ماتش السيتي'), 'Manchester City F.C.')

    def test_shirt_numbers_are_never_guessed(self):
        s = [('6', 'DF', 'Gabriel Magalhães', 'Gabriel'), ('9', 'FW', 'Gabriel Jesus', 'Gabriel Jesus'), ('10', 'MF', 'A Silva', 'A Silva'), ('20', 'MF', 'B Silva', 'B Silva')]
        self.assertEqual([wiki.number(s, n) for n in ('Gabriel', 'Magalhaes', 'Silva', 'Rice')], ['6', '6', '', ''])

    def test_a_quote_must_be_on_the_page(self):
        page = '<p>Ben White <b>headed</b> the ball back across goal and Havertz&nbsp;stretched to turn it into the roof of the net.</p>'
        self.assertEqual(sources.said('headed the ball back across goal and Havertz stretched', page.replace('&nbsp;', ' ')), 1)
        self.assertLess(sources.said('Havertz dribbled past three defenders before he scored', page), .3)
        for url in ('http://bbc.co.uk/x', 'https://127.0.0.1/x', 'https://user@bbc.co.uk/', 'file:///etc/passwd'):
            with self.assertRaises((ValueError, OSError)):
                sources.public(url)

    # ---- the script
    def test_numbers_in_words(self):
        self.assertEqual(writer.numbers('He runs 67 metres in nine seconds, number twenty-six.'), [67, 9, 26])
        self.assertEqual(writer.check_numbers([dict(text='One touch, 30 metres')], {4}), ['line 1: the number 30 is in no fact. Remove it or use a number from the facts'])

    def test_match_becomes_an_episode(self):
        self.answers(self.good)
        p = match.episode(self.games[0])
        self.assertEqual((p['id'], p['kind'], p['day']), ('match-1220-arsenal-manunited-havertz49', 'match', '2026-12-20'))
        self.assertEqual(p['score'], dict(minute="49'", before='Arsenal 2–1 Man United', after='Arsenal 3–1 Man United'))
        self.assertEqual({q['name']: q['n'] for q in p['scene']['players'] if q['name']}, {'Guimarães': '39', 'White': '4', 'Havertz': '29'})
        self.assertIn('approximate', p['credit'])
        self.assertEqual(p['sounds'], {'Guimarães': 'ɡˌɪməɹˈaɪʃ', 'Havertz': 'hˈɑːvɜːts'})
        self.assertEqual(stage.audit(p), [])
        self.assertEqual([t for t, _, w in self.asked if w], ['research 1'])                               # only the research may use the web
        worker.check_pack(p)

    def test_an_idea_of_the_analysts(self):
        """The idea is a hint for the research and gets its credit. The same goal is never told twice."""
        idea = dict(id='abc', idea='Space over a deep back five', ar='x', strength=4, match='2026-12-20 Arsenal Manchester United', row='', items=[dict(name='Tactic Lab', kind='youtube', title='Five at the back', url='https://www.youtube.com/watch?v=abc')])
        self.found['idea'] = 0
        self.answers(self.good)
        p = match.episode(self.games[0], [idea])
        self.assertIn('Tactic Lab: "Five at the back"', self.asked[0][1])
        self.assertIn('Analysts who talk about this idea: Tactic Lab.', p['description'])
        self.assertEqual(p['idea']['items'], idea['items'])
        wiki.recent = lambda day, back, clubs=None: self.games[:1]
        brain.save(os.path.join(watch.HOME, 'ideas.json'), dict(at=0, seen='', ideas=[idea]))
        self.answers(self.good)
        with self.assertRaises(stage.Bad):           # episodes/ tells this goal already, and the pretend research finds no other one
            supply.run(['idea', 'abc'])
        with self.assertRaises(supply.Nothing):
            supply.run(['idea', 'gone'])

    def test_a_better_first_line(self):
        line = dict(self.good['lines'][0], text='Why does nobody follow number 4?', say='Why does nobody follow number four?')
        long = dict(line, text='Look at this man now because he is the one who makes this whole goal happen for Arsenal.', say=None)
        self.starts = [long, line]
        self.answers(self.good)
        self.assertEqual(match.episode(self.games[0])['lines'][0]['text'], line['text'])
        self.assertIn('line 1 should have 5 to 14 words', [p for t, p, _ in self.asked if t.endswith('first line 2')][0])
        self.starts = [dict(line, text='Watch number 27 here.', say='Watch number twenty-seven here.')] * 3                                     # a number from nowhere: the old line stays
        self.answers(self.good)
        self.assertEqual(match.episode(self.games[0])['lines'][0]['text'], self.good['lines'][0]['text'])
        teams = ['Manchester City', 'Hull City', 'Man City', 'Hull']
        self.assertEqual([writer.names_only(x, teams) for x in ('Man City, Hull. The ball goes right.', 'Hull City against Manchester City!', 'Hull defend with ten men. One pass is enough.')], [True, True, False])

    def test_mistakes_go_back_to_the_writer(self):
        wrong = copy.deepcopy(self.good)
        wrong['lines'][4]['text'] = wrong['lines'][4]['say'] = '30 metres over the defence. White gets there first.'
        wrong['lines'][4]['say'] = 'Thirty metres over the defence. White gets there first.'
        stranger = copy.deepcopy(self.good)
        stranger['people'][1]['name'] = 'Maguire'
        self.answers(wrong, stranger, self.good, self.good, problems=[[dict(line=5, claim='gets there first', why='no fact')]])
        match.episode(self.games[0])
        prompts = [p for t, p, _ in self.asked if 'script' in t]
        self.assertEqual(len(prompts), 4)
        self.assertIn('the number 30 is in no fact', prompts[1])
        self.assertIn('Maguire does not play for Arsenal, but for Manchester United', prompts[2])
        self.assertIn('"gets there first" is not supported', prompts[3])

    def test_bad_script_never_becomes_an_episode(self):
        wrong = copy.deepcopy(self.good)
        wrong['lines'][4]['from'] = 'e9'
        wrong['lines'][-1]['text'] = wrong['lines'][-1]['say'] = 'Go over them.'
        self.answers(*[wrong] * writer.ROUNDS)
        with self.assertRaises(stage.Bad):
            match.episode(self.games[0])
        kept = writer.load(writer.REFUSED)           # for whoever repairs the factory
        self.assertEqual((len(kept), kept[0]['task'], kept[0]['answer']['lines'][4]['from']), (writer.ROUNDS, f'match script {writer.ROUNDS}', 'e9'))
        for why in ('the last line should start with "So"', 'there is no moment called "e9"'):                # the AI hears everything at once
            self.assertTrue(any(why in b for b in kept[0]['problems']), kept[0]['problems'])

    def test_no_reports_no_episode(self):
        sources.verify = lambda s: [(0, None), (1, 'these words are not on the page')]
        self.answers()
        with self.assertRaises(stage.Bad):
            match.research(self.games[0])

    def test_play_from_the_library(self):
        a, _ = example('example_play.json', '{"slug"')
        p = plays.episode(plays.load('g1927964-36634'), writer.story(a))
        self.assertEqual((p['id'], p['kind'], stage.audit(p)), ('play-give-and-go', 'play', []))

    # ---- the drawing
    def test_the_board_keeps_to_the_laws(self):
        q = {k: v for k, v in writer.tidy(self.good).items()}
        scene, m, acts = rebuild.rebuild(q)
        f = plays.stage.direct
        self.assertEqual(len(scene['players']), 22)
        self.assertLess(m['shot'], m['goal'])
        for p in scene['players']:
            v = max(((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** .5 * scene['fps'] for a, b in zip(p['p'], p['p'][1:]))
            self.assertLess(v, 11, p['id'])
        white = next(p for p in scene['players'] if p['name'] == 'White')
        line = f.at(white['p'], scene, m['e2'])[1]    # onside when the chip leaves
        self.assertTrue(any(f.at(p['p'], scene, m['e2'])[1] <= line + .05 for p in scene['players'] if p['team'] == 'def' and not p['gk']) or line >= f.at(scene['ball'], scene, m['e2'])[1])
        self.assertLess(((white['p'][round(m['s3'] * 15)][0] - 10) ** 2 + (white['p'][round(m['s3'] * 15)][1] - 5) ** 2) ** .5, 1.6)
        for bad in (dict(steps=q['steps'][:-1]), dict(steps=[dict(q['steps'][0], at=[90, 3]), *q['steps'][1:]]), dict(people=q['people'][:2])):
            with self.assertRaises(stage.Bad):
                rebuild.rebuild(dict(q, **bad))

    def test_a_careless_guess_becomes_football(self):
        """Reports have no metres. A small mistake of the AI is repaired; a big one goes back with the numbers that would work, twice."""
        person = lambda i, team, pos: dict(id=i, name=i.title(), team=team, pos=pos)
        step = lambda who, do, at, **q: dict(dict(who=who, do=do, at=at, first_time=False, wait=0), **q)
        run = lambda who, a, b, start, end: {'who': who, 'from': a, 'to': b, 'start': start, 'end': end}
        q = dict(phase='settled', back_line_att=4, back_line_def=4, people=[person('egan', 'def', 'LCB'), person('foden', 'att', 'AM'), person('doku', 'att', 'LW'), person('haaland', 'att', 'CF')],
                 steps=[step('egan', 'header pass', [2, 14]), step('foden', 'pass', [-4, 26]), step('doku', 'cross', [-24, 14]), step('haaland', 'header', [3, 6], first_time=True, end='right low')],
                 runs=[run('haaland', [2, 24], [3, 6], 'e2-0.3', 's4')], guards=[dict(who='egan', of='haaland', at='s4', gap=1.2, side='behind')])

        def football(q):
            scene, m, _ = rebuild.rebuild(q)
            for p in scene['players']:
                self.assertLess(max(((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** .5 * scene['fps'] for a, b in zip(p['p'], p['p'][1:])), 11, p['id'])
            for i, s in enumerate(q['steps'], 1):    # everybody is where his ball is
                a, b = next(p for p in scene['players'] if p['id'] == s['who'])['p'][round(m[f's{i}'] * 15)], scene['ball'][round(m[f's{i}'] * 15)]
                self.assertLess(((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** .5, 2, s['who'])
            return m
        football(q)                                  # a defender who heads it away, and a moment with an offset
        far = dict(q, runs=[run('haaland', [2, 50], [3, 6], 'e3', 's4')])
        for turn in (0, 1):
            with self.assertRaises(stage.Bad) as e:
                rebuild.rebuild(dict(far, round=turn))
            self.assertRegex(str(e.exception), r'haaland would have to run 4\d m between e3 and s4.*Let him start \d\.\d seconds earlier, or at most \d+ m away')
        football(dict(far, round=2))
        there_and_back = dict(q, steps=[step('foden', 'pass', [8, 34]), step('haaland', 'flick', [2, 20], first_time=True), step('foden', 'shot', [5, 9], end='left low')], runs=[], guards=[])
        self.assertGreater(football(there_and_back)['s3'], football(dict(there_and_back, steps=[step('foden', 'pass', [8, 34]), step('haaland', 'flick', [2, 20], first_time=True), step('foden', 'shot', [7, 28], end='left low')]))['s3'])
        with self.assertRaises(stage.Bad) as e:      # everything that is wrong, at once
            rebuild.rebuild(dict(q, steps=[step('egan', 'carry', [2, 14], to=[2, 20]), step('nobody', 'pass', [-4, 26]), q['steps'][3]]))
        for why in ('egan defends', '"nobody" is not in people'):
            self.assertIn(why, str(e.exception))
        with self.assertRaises(stage.Bad) as e:
            rebuild.rebuild(dict(q, runs=[run('haaland', [2, 24], [3, 6], 'e7', 's4')], guards=[dict(q['guards'][0], of='somebody')], free=[dict(who='doku', at='later', gap=5)]))
        for why in ('no moment "e7"', '"somebody"', 'no moment "later"'):
            self.assertIn(why, str(e.exception))

    # ---- a topic of the pages
    def topic(self):
        a, text = example('example_topic.json', '{"phase"')
        self.good = nulls(a, topic.SCHEMA)
        self.found = dict(subject='How Chelsea wait for the press', label='Chelsea: build-up', club='Arsenal F.C.', opponent=None, facts=[dict(text=x.strip(), sources=[0, 1]) for x in text.split('ANSWER')[0].split('\n- ')[1:]],
                          sources=[dict(url='https://a.com/1', site='The Guardian', quote='x'), dict(url='https://b.com/1', site='Spielverlagerung', quote='x')], back_line=4, unsure=['how often'], lesson='x')
        return dict(id='abc', idea='Chelsea wait for the press.', ar='تشيلسي بيستنى الضغط.', kind='team', rich=True, strength=4, match=None, row=None, items=[dict(name='Tactic Lab', kind='youtube', title='Why Chelsea wait', url='https://y.com/1', day='2026-12-25')])

    def test_a_topic_becomes_an_episode(self):
        lead, stranger = self.topic(), copy.deepcopy(self.good)
        stranger['people'][3]['name'] = 'Maguire'    # he plays for somebody else
        stranger['people'][5]['name'] = 'Haaland'    # and nobody said who the opponents are
        self.answers(stranger, self.good)
        p = topic.episode(lead, datetime.date(2026, 12, 26), {'topic-wait-for-the-press'})
        self.assertEqual((p['id'], p['kind'], p['tag'], p['day'], p['score']), ('topic-wait-for-the-pressb', 'topic', 'Chelsea: build-up', '2026-12-26', None))
        self.assertEqual((p['drop']['goal'], p['cta']['text'], p['kits']['att']['shirt']), (False, 'Follow for the next idea', match.SHIRTS['Arsenal F.C.'][0]))
        self.assertIn('Sources: The Guardian, Spielverlagerung. It is also talked about by: Tactic Lab.', p['description'])
        worker.check_pack(p)
        self.assertEqual(stage.audit(p, topic.SECONDS), [])
        prompts = {t: q for t, q, _ in self.asked}
        self.assertEqual([t for t, _, web in self.asked if web], ['research 1'])
        self.assertIn('Tactic Lab: "Why Chelsea wait" https://y.com/1', prompts['research 1'])
        self.assertIn('Maguire does not play for Arsenal F.C. now', prompts['topic script 2'])
        self.assertIn('Haaland is in no fact', prompts['topic script 2'])
        checks = [q for t, q, _ in self.asked if t == 'topic fact check']
        self.assertTrue(checks and all('ONE EXAMPLE' in q for q in checks))        # the checker knows that nobody claims that this move happened
        with_goal = copy.deepcopy(self.good)         # an idea about scoring ends with a real shot
        q = dict(writer.story(with_goal, True), about='def')
        self.assertEqual(topic.Topic(p['researched']).move(q)['kits']['def']['shirt'], match.SHIRTS['Arsenal F.C.'][0])                    # a topic about pressing: the club is the other colour

    def test_ten_men(self):
        q = writer.tidy(self.topic() and self.good)
        ids = lambda **more: [p['id'] for p in rebuild.rebuild(dict(q, **more))[0]['players']]
        team = lambda rows, t, *said: [i for i in rows if i.startswith(t) or i in said]
        ours = ('keeper', 'lcb', 'rcb', 'six', 'ten')
        self.assertEqual([len(team(ids(), 'a_', *ours)), len(team(ids(), 'd_', 'striker'))], [11, 11])
        less = ids(men_att=10, men_def=9)
        self.assertEqual([len(team(less, 'a_', *ours)), len(team(less, 'd_', 'striker'))], [10, 9])
        self.assertTrue({'d_lb', 'd_lcb', 'd_rcb', 'd_rb', 'd_gk'} <= set(less))                                                  # they give up places in front, never at the back
        with self.assertRaises(stage.Bad) as e:
            crowd = [dict(id=f'x{i}', name='Player', team='att', pos='CM') for i in range(6)]
            rebuild.rebuild(dict(q, men_att=10, people=q['people'] + crowd))
        self.assertIn('more than 10 players', str(e.exception))

    def test_the_last_look_fits(self):
        """The last line shows the whole move again. When it is long, the picture gets wider and the move starts later, and nobody has to write it again."""
        with open(os.path.join(ROOT, 'tests', 'data', 'topic_rodri.json'), encoding='utf-8') as f:
            q = nulls(json.load(f), topic.SCHEMA)
        brain.fits(q, topic.SCHEMA)
        t = topic.Topic(dict(facts=['Barcelona have ten men, Rodri stands between García and Cubarsí, and Cancelo, Koundé, Pedri and Raphinha play'], pages=[], label='Rodri at Barcelona', club=None, opponent=None))
        story = dict(writer.story(q, True), round=0)
        self.assertEqual(topic.check_shape(story) + t.check_people(story) + writer.check_numbers(story['lines'], t.allowed), [])
        m, before = t.move(story), json.dumps(story, sort_keys=True)
        p = stage.make(story, m['scene'], m['moments'], m['acts'], dict(id='topic-x', kind='topic', kits=m['kits'], credit='x'), topic.ROOM, topic.SECONDS)
        self.assertEqual((stage.audit(p, topic.SECONDS), json.dumps(story, sort_keys=True)), ([], before))
        self.assertGreater(p['shots'][-1]['play'][0][1], 0)
        worse = copy.deepcopy(story)                 # two men who are seventy metres apart do not fit into one picture of the story
        worse['lines'][4]['marks'] = [dict(do='star', who='rodri'), dict(do='star', who='d_gk')]
        with self.assertRaises(stage.Bad) as e:
            stage.make(worse, m['scene'], m['moments'], m['acts'], dict(id='topic-x', kind='topic', kits=m['kits'], credit='x'), topic.ROOM, topic.SECONDS)
        self.assertRegex(str(e.exception), 'line 5: .*would be outside the picture')

    def test_small_mistakes_need_no_new_answer(self):
        self.topic()
        t = topic.Topic(dict(facts=['x'], pages=[], label='Press', club=None, opponent=None))

        def film(change, turn):
            q = copy.deepcopy(self.good)
            change(q)
            q = writer.story(q, True, turn)
            m = t.move(q)
            return stage.make(q, m['scene'], m['moments'], m['acts'], dict(id='topic-x', kind='topic', kits=m['kits'], credit='x'), topic.ROOM, topic.SECONDS), q
        mark = lambda do, **more: nulls(dict(do=do, **more), writer.MARK)

        def form(q):                                 # half a mark, an arrow in the middle, a word that is not there, and the key line counted wrong
            q['lines'][3]['marks'] += [mark('gap', who='lcb'), mark('arrow', who='striker', **{'from': 's1'}, to='e2', text='run'), mark('star', who='rcb', word='banana')]
            q['lines'][8].update({'from': 'key', 'to': 'e3'})
            q['goal_after'] = 5
        p, q = film(form, 0)
        self.assertEqual((q['goal_after'], p['drop']['before']), (6, 6))
        self.assertNotIn('link', {s['k'] for s in p['show']})

        def loose(q):                                # somebody who is nowhere, somebody far away, a text for a whole page, time that jumps back
            q['lines'][2]['marks'] += [mark('star', who='nobody')]
            q['lines'][4]['marks'] += [mark('star', who='d_gk'), mark('tag', who='six', text='a very long sentence here')]
            q['lines'][3]['from'] = 'start'
        with self.assertRaises(stage.Bad) as e:
            film(loose, 0)
        self.assertIn('line 4 goes back in time', str(e.exception))
        p, q = film(loose, 2)                        # the third time our program repairs it
        self.assertEqual(stage.audit(p, topic.SECONDS), [])
        self.assertNotIn('d_gk', {s.get('who') for s in p['show']})

    def test_signs(self):
        self.assertEqual([topic.sign(x) for x in ('Chelsea: build-up', "Chelsea's build-up under Xabi Alonso", ' Rodri  at Barcelona ')], ['Chelsea: build-up', "Chelsea's build-up", 'Rodri at Barcelona'])

    def test_numbers_of_a_topic(self):
        self.topic()
        t = topic.Topic(dict(facts=['He presses in 7 of 10 games'], pages=[], label='Press', club=None, opponent=None))
        say = lambda text: writer.check_numbers([dict(text=text)], t.allowed) + t.check_people(dict(people=[], lines=[dict(text=text)]))
        self.assertEqual([len(say(x)) for x in ('Two men guard the number ten.', 'He does it in 7 of 10 games.', 'Eight passes later he is free.', 'The number 8 runs 30 metres.')], [0, 0, 1, 1])
        self.assertEqual([topic.is_role(x) for x in ('Left midfielder', 'Number 10', 'Centre back 2', 'Far-side winger', 'Dalot', 'White')], [True, True, True, True, False, False])
        self.assertEqual([match.article(x) for x in ('Chelsea FC', 'FC Barcelona', 'Bayer Leverkusen', 'A.C. Milan', 'Inter Milan', 'Hansa Rostock', None)], ['Chelsea F.C.', 'FC Barcelona', 'Bayer 04 Leverkusen', 'AC Milan', 'Inter Milan', 'Hansa Rostock', None])

    def test_a_press_stands_high(self):
        q = writer.tidy(self.topic() and self.good)
        back = lambda block: min(p['p'][30][1] for p in rebuild.rebuild(dict(q, block=block))[0]['players'] if p['team'] == 'def' and not p['gk'])
        self.assertGreater(back('high'), back('mid') + 8)
        self.assertGreater(back('mid'), back('low') + 3)

    # ---- by itself, every day
    def test_the_strongest_thing_of_the_day(self):
        today, lead = datetime.datetime.now(supply.CAIRO).date(), self.topic()
        lead['items'][0]['day'] = today.isoformat()
        game = dict(self.games[0], day=today.isoformat())
        wiki.recent = lambda day, back, clubs=None: [game]
        watch.save(os.path.join(watch.HOME, 'ideas.json'), dict(at=0, seen='', ideas=[lead, dict(lead, id='weak', strength=1, idea='Something small.', items=lead['items']), dict(lead, id='g', kind='goal')]))
        best = supply.strongest(today, supply.journal(), None)
        self.assertEqual([(k, x.get('id')) for _, k, x in best], [('matches', None), ('topics', 'abc')])                # Arsenal against United is big, and a weak topic is nothing
        self.assertEqual([k for _, k, _ in supply.strongest(today, supply.journal(), 'topics')], ['matches', 'topics'])
        supply.ENOUGH, old = 99, supply.ENOUGH
        try:
            self.answers(self.good)
            r = supply.run(['auto', '--left', '9'])
            self.assertEqual((r['kind'], r['id']), ('topic', 'topic-wait-for-the-press'))
            self.assertEqual(first(), r['id'])
            self.assertEqual(supply.told_topics(), ['How Chelsea wait for the press'])
            with self.assertRaises(supply.Nothing):
                supply.run(['auto', '--left', '9'])  # one a day
            self.assertEqual(self.read, [False])     # but the pages are read all day long
            self.answers(self.good)
            self.assertEqual(supply.run(['topic', 'How Napoli press'])['id'], 'topic-wait-for-the-pressb')              # but he may always ask for more
            with self.assertRaises(supply.Nothing):
                supply.run(['idea', 'gone'])
        finally:
            supply.ENOUGH = old

    def test_the_supply(self):
        today = datetime.datetime.now(supply.CAIRO).date()
        game = dict(self.games[0], day=today.isoformat())
        wiki.recent = lambda day, back, clubs=None: [game]
        a, _ = example('example_play.json', '{"slug"')
        self.answers(self.good)
        r = supply.run(['auto', '--left', '9'])
        self.assertEqual(r['kind'], 'match')
        self.assertIn(r['id'], worker.episodes())
        self.assertEqual(first(), r['id'])           # and it comes first
        with self.assertRaises(supply.Nothing):      # the same match is not told twice, and there are enough plays
            supply.run(['auto', '--left', '9'])
        self.assertEqual(supply.run(['match', 'Arsenal F.C.'])['id'], r['id'])                            # he asks for it: here it is, without writing it again
        with self.assertRaises(supply.Nothing):      # and once he has seen it there is no other match
            supply.run(['match', 'Arsenal F.C.', '--used', 'match-x,' + r['id']])
        self.assertIn('g1927964-36634', supply.used_goals())                                              # it is one of the ready plays
        supply.used_goals, supply.worth = lambda: set(), lambda e: e['id'] == 'g1927964-36634'
        self.answers(nulls(dict(a, slug='one-two'), writer.PLAY_SCHEMA))
        r = supply.run(['auto', '--left', '2'])
        self.assertEqual((r['kind'], r['id']), ('play', 'play-one-two'))

    def test_the_long_video_of_the_week(self):
        """A topic first. Five goals only when no topic has enough facts, or when it failed twice."""
        lead, calls, long_ = self.topic(), [], supply.long
        wiki.recent = lambda day, back, clubs=None: []
        watch.save(os.path.join(watch.HOME, 'ideas.json'), dict(at=0, seen='', ideas=[dict(lead, id='thin', rich=False), lead, dict(lead, id='g', kind='goal')]))
        old, week = (topic.long_video, long_.write), long_.week_id(datetime.datetime.now(supply.CAIRO).date())
        packs = lambda i: [dict(id=i, kind='week', parts=[i + '-1']), dict(id=i + '-1', kind='part')]

        def by_topic(name, day, leads, made, folder):
            calls.append((name, [q['id'] for q in leads], os.path.basename(folder)))
            if self.bad:
                raise stage.Bad(self.bad.pop(0))
            return packs(name)
        topic.long_video, long_.write = by_topic, lambda *a: calls.append('goals') or packs(week)
        notes = long_.Notes(os.path.join(supply.MADE, 'week-notes', week + '-topic'))
        try:
            notes.put('plan', dict(title='x'))
            self.bad = ['one part is not good yet', 'still not']
            with self.assertRaises(stage.Bad):       # the next try goes on with this topic
                supply.run(['week'])
            self.assertEqual(calls, [(week, ['abc'], week + '-topic')])
            self.assertEqual(supply.run(['week'])['id'], week)
            self.assertEqual(calls[1:], [(week, ['abc'], week + '-topic'), 'goals'])
            self.assertEqual(supply.run(['week'])['id'], week)                                            # this week has one
            self.assertEqual(len(calls), 3)
            self.assertEqual(supply.run(['week', 'abc'])['id'], week + 'b')                               # but he may want another topic
            self.assertEqual(calls[-1], (week + 'b', ['abc'], week + '-abc'))
        finally:
            topic.long_video, long_.write = old

    # ---- the AI tools
    def test_the_tools_get_no_keys_and_no_power(self):
        os.environ['OPENAI_API_KEY'] = 'secret'
        try:
            for t in ('codex', 'claude', 'agy'):
                self.assertNotIn('OPENAI_API_KEY', brain.env(t))
        finally:
            del os.environ['OPENAI_API_KEY']
        old, brain.where = brain.where, lambda t: '/bin/' + t
        try:
            s = brain.obj(ok=brain.YES)
            for web in (True, False):
                codex, claude = brain.command('codex', '', web, s, '/tmp'), brain.command('claude', 'opus', web, s, '/tmp')
                self.assertIn('read-only', codex)
                self.assertIn('web_search="live"' if web else 'web_search="disabled"', codex)
                self.assertEqual(claude[claude.index('--tools') + 1], 'WebSearch,WebFetch' if web else '')
                self.assertNotIn('--dangerously-skip-permissions', claude)
        finally:
            brain.where = old

    def test_talking_to_the_tools(self):
        """Pretend programs that behave like codex, claude and agy."""
        old, code = brain.where, '''#!%s
import json, sys
a = sys.argv
prompt = sys.stdin.read() if "%s" != "agy" else a[-1]
if "limit" in prompt: sys.exit("You hit your usage limit")
answer = {"text": prompt[:5]} if "wrong" not in prompt else {"other": 1}
if "%s" == "codex": open(a[a.index("--output-last-message") + 1], "w").write(json.dumps(answer))
else: print(json.dumps({"status": "SUCCESS", "structured_output": answer} if "%s" == "agy" else {"is_error": False, "result": "", "structured_output": answer}))
'''
        for t in ('codex', 'claude', 'agy'):
            path = os.path.join(self.dir, t)
            with open(path, 'w') as f:
                f.write(code % (sys.executable, t, t, t))
            os.chmod(path, 0o755)
        brain.where = lambda t: os.path.join(self.dir, t)
        try:
            s = brain.obj(text=brain.TEXT)
            for t in ('codex', 'claude', 'agy'):
                self.assertEqual(brain.once(t, '', 'hello', s, True), ({'text': 'hello'}, None))
                self.assertIn('text is missing', brain.once(t, '', 'wrong', s, False)[1])
                self.assertTrue(brain.once(t, '', 'limit', s, False)[1].startswith('limit'))
            with self.assertRaises(brain.NoBrain) as e:
                brain.ask('test', 'limit', s)
            self.assertEqual(set(e.exception.why), {'codex', 'claude', 'agy'})
        finally:
            brain.where = old

    def test_answers_are_checked(self):
        s = brain.obj(a=brain.WHOLE, b=brain.maybe(brain.TEXT), c=brain.arr(brain.one_of('x', 'y'), 1, 2))
        brain.fits(dict(a=1, b=None, c=['x']), s)
        for bad in (dict(a='1', b=None, c=['x']), dict(b=None, c=['x']), dict(a=1, b=None, c=[]), dict(a=1, b=None, c=['z'])):
            with self.assertRaises(ValueError):
                brain.fits(bad, s)
        self.assertEqual(json.loads(brain.fences('Here:\n```json\n{"a": 1}\n```')), {'a': 1})


if __name__ == '__main__':
    unittest.main()
