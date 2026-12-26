#!/usr/bin/env python3
"""Checks the real photos (tools/photos.py) without the internet: who gets one, which pictures we may use, and that a missing one stops nothing."""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import time
import unittest

import numpy as np

os.environ['B2B_CHECK'] = '1'
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, 'tools'), os.path.join(ROOT, 'tools', 'auto'), os.path.join(ROOT, 'tools', 'plays')]
import bot
import direct
import photos
import speak
import wiki
from common import load, save

EPISODE = os.path.join(ROOT, 'episodes', 'topic-rodri-fills-the-hole.json')
P = lambda no, full, article=None, shown=None: (no, 'MF', full, shown or full, article or full)
SQUADS = {'FC Barcelona': [P('16', 'Rodri', 'Rodri (footballer, born 1996)'), P('2', 'João Cancelo'), P('11', 'Raphinha'), P('24', 'Eric Garcia', 'Eric Garcia (footballer, born 2001)'), P('1', 'Joan Garcia'), P('5', 'Pau Cubarsí'), P('8', 'Pedri'), P('23', 'Jules Koundé')],
          'Manchester City F.C.': [P('9', 'Erling Haaland'), P('17', 'Enzo Fernández')], 'Hull City A.F.C.': [P('9', 'Oli McBurnie')],
          'Liverpool F.C.': [P('18', 'Cody Gakpo'), P('7', 'Florian Wirtz')]}
BOSSES = {'FC Barcelona': ('Hansi Flick', 'Hansi Flick'), 'Manchester City F.C.': ('Enzo Maresca', 'Enzo Maresca')}
INFO = lambda code='cc-by-sa-4.0', name='CC BY-SA 4.0', by='<a href="x">Ann &amp; Bob</a>': dict(extmetadata=dict(License=dict(value=code), LicenseShortName=dict(value=name), LicenseUrl=dict(value='https://cc.org/x'), Artist=dict(value=by)))


class Photos(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.old = [(m, k, getattr(m, k)) for m, k in ((wiki, 'squad'), (wiki, 'manager'), (photos, 'HOME'), (photos, 'photo'), (photos, 'main_picture'), (photos, 'ask'), (photos, 'fetch'), (photos, 'cut'))]
        wiki.squad, wiki.manager, photos.HOME = lambda c: SQUADS.get(c, []), BOSSES.get, os.path.join(self.dir, 'photos')
        self.pack = load(EPISODE)
        self.quiet = contextlib.redirect_stdout(io.StringIO())
        self.quiet.__enter__()

    def tearDown(self):
        self.quiet.__exit__(None, None, None)
        for m, k, v in self.old:
            setattr(m, k, v)
        shutil.rmtree(self.dir)

    def some(self):
        """Every photo works."""
        for name in ('big', 'small'):
            with open(os.path.join(self.dir, name), 'wb') as f:
                f.write(b'x')
        photos.photo = lambda p: dict(big=os.path.join(self.dir, 'big'), small=os.path.join(self.dir, 'small'), credit=dict(name=photos.full(p), by='Ann', licence='CC BY 4.0', licence_url='https://cc.org/by', link='https://commons.wikimedia.org/?curid=' + str(len(p['article']))))

    def topic(self, **q):
        self.pack['researched'].update(q)
        c = photos.cast(self.pack)
        return c['hero'] is not None and c['people'][c['hero']]['article']

    def test_who_it_is_about(self):
        self.assertEqual(self.topic(), 'Rodri (footballer, born 1996)')                                   # the whole link of the squad list
        self.assertEqual(self.topic(label='Flick’s high line'), 'Hansi Flick')
        self.assertEqual(self.topic(label='Barcelona: build-up', subject='How Barcelona build up from the back'), 'Hansi Flick')      # a team: its manager
        self.assertEqual(self.topic(label='Inverted full-back', club=None, facts=['A full-back can move inside.', 'At Barcelona João Cancelo does it.']), 'João Cancelo')
        self.assertFalse(self.topic(facts=['A full-back can move inside.']))                                # nobody is named: big words

    def test_the_wrong_man_is_worse_than_none(self):
        squad = SQUADS['FC Barcelona']
        self.assertIsNone(photos.in_squad(squad, 'Garcia'))                                               # two of them
        self.assertEqual(photos.in_squad(squad, 'García', '24')[4], 'Eric Garcia (footballer, born 2001)')
        self.assertIsNone(photos.in_squad(squad, 'Rodri', '6'))                                           # another number: another man, or an old list
        self.assertIsNone(photos.in_squad([('16', 'MF', 'Rodri', 'Rodri')], 'Rodri'))                      # no link, no article
        self.assertEqual(photos.spoken('White', 'The white line. White’s run'.split()), [(3, 3)])
        self.assertEqual(photos.spoken('Mac Allister', 'Look, Mac Allister wins it'.split()), [(1, 2)])

    def test_an_old_episode_with_a_new_manager(self):
        self.pack['researched'].update(label='Barcelona: build-up', subject='How Barcelona build up')
        self.assertIsNotNone(photos.cast_of(self.pack)['hero'])                                          # the facts name Flick
        wiki.manager = lambda c: ('Somebody New', 'Somebody New')
        self.assertIsNone(photos.cast_of(self.pack)['hero'])
        self.pack['cast'] = dict(people=[], hero=None, sub='kept')                                       # what the writer kept goes first
        self.assertEqual(photos.cast_of(self.pack)['sub'], 'kept')

    def goal(self, **q):
        p = json.loads(json.dumps(load(os.path.join(ROOT, 'episodes', 'match-1220-arsenal-manunited-havertz49.json'))))
        players = p['scene']['players']
        next(x for x in players if x['name'] == 'Havertz').update(name='Haaland', n='9')
        p.update(score=dict(minute="76'", before='Man City 1–0 Hull', after='Man City 2–0 Hull'), description="Lesson.\n\nMan City 2–0 Hull, 76' Erling Haaland. The board is drawn")
        return dict(p, **q)

    def test_a_goal_shows_the_scorer_and_the_score(self):
        c = photos.cast_of(self.goal())                                                                   # written before we kept the research
        self.assertEqual((c['people'][c['hero']]['article'], c['sub']), ('Erling Haaland', "Man City 2–0 Hull, 76'"))
        self.assertEqual(photos.big_words(self.goal()), 'HAALAND|2–0')

    def test_parts_of_the_long_video(self):
        one = dict(self.pack, kind='part', week='week-0101', id='week-0101-1', wide=True, sets=[dict(scene=self.pack['scene'], score=None)])
        found = one.pop('researched')
        save(os.path.join(self.dir, 'week-0101.json'), dict(id='week-0101', topic=found['subject']))
        save(os.path.join(self.dir, 'week-notes', 'week-0101-topic', 'topic.json'), dict(found=found))
        c = photos.cast_of(one, self.dir)
        self.assertEqual(c['people'][c['hero']]['name'], 'Rodri')
        self.assertIn([0, 'rodri'], c['people'][c['hero']]['on'])
        self.assertEqual(photos.cast_of(dict(one, week='week-0202'), self.dir)['hero'], None)              # nothing is known: no photo, no crash

    def test_manager_from_the_club_article(self):
        box = '{{Infobox football club\n| clubname = X\n| manager = %s\n}}'
        self.assertEqual(wiki.manager_in(box % '[[Rubén Baraja|Baraja]]<ref>[[a]]</ref>'), ('Rubén Baraja', 'Baraja'))
        for nobody in ('Vacant', '', '[[A B]] and [[C D]]'):
            self.assertIsNone(wiki.manager_in(box % nobody))

    def test_licences(self):
        self.assertEqual(photos.licence(INFO())['by'], 'Ann & Bob')
        for code, name in (('cc0', 'CC0'), ('pd', 'Public domain'), ('pd-usgov', 'Public domain'), ('cc-by-2.0', 'CC BY 2.0'), ('cc-by-sa-3.0-migrated', 'CC BY-SA 3.0'), ('cc-by-3.0-br', 'CC BY 3.0 br')):
            photos.licence(INFO(code, name))
        for code, name in (('cc-by-nc-4.0', 'CC BY-NC 4.0'), ('cc-by-nd-2.0', 'CC BY-ND 2.0'), ('cc-by-nc-sa-2.0', 'x'), ('gfdl', 'GFDL'), ('', ''), ('attribution', 'Attribution'), ('fair use', 'Fair use')):
            with self.assertRaises(photos.NoPhoto, msg=code):
                photos.licence(INFO(code, name))
        with self.assertRaises(photos.NoPhoto):
            photos.licence(INFO(by=''))                                                                  # nobody to thank

    def article(self, text, picture='Rodri_2026.jpg', **q):
        photos.ask = lambda host, **a: dict(pages=[dict(title='Rodri', pageimage=picture, revisions=[dict(slots=dict(main=dict(content=text)))], **q)])
        return photos.main_picture('Rodri')

    def test_the_article_and_its_main_picture(self):
        good = '{{Infobox football biography\n| name = Rodri\n| image = Rodri 2026.jpg\n}}'
        self.assertEqual(self.article(good), 'Rodri_2026.jpg')
        for text, more in ((good, dict(pageprops=dict(disambiguation=''))), ('{{Infobox officeholder\n| image = Rodri 2026.jpg\n}}', {}), (good.replace('Rodri 2026', 'Other'), {}), ('{{Infobox football biography\n| name = Rodri\n}}', {})):
            with self.assertRaises(photos.NoPhoto):
                self.article(text, **more)

    def test_kept_and_refused(self):
        who, asked = dict(article='Rodri'), []
        photos.main_picture = lambda a: asked.append(a) or 'Rodri.jpg'
        photos.ask = lambda host, **q: dict(pages=[dict(pageid=7, imageinfo=[dict(INFO(), mime='image/jpeg', url='https://upload.wikimedia.org/x.jpg')])])
        photos.fetch, photos.cut = lambda url: b'x', lambda *a: None
        self.assertEqual(photos.photo(who)['credit']['link'], 'https://commons.wikimedia.org/?curid=7')
        photos.photo(who)
        self.assertEqual(asked, ['Rodri'])                                                                # once a month is enough
        note = os.path.join(photos.HOME, 'rodri', 'info.json')
        save(note, dict(load(note), at=time.time() - 2 * photos.KEPT))
        photos.main_picture = lambda a: (_ for _ in ()).throw(OSError('no internet'))
        self.assertTrue(photos.photo(who)['big'])                                                        # an old photo is better than none
        photos.ask = lambda host, **q: dict(pages=[dict(missing=True)])
        photos.main_picture = lambda a: 'Local.jpg'
        with self.assertRaises(photos.NoPhoto):
            photos.photo(dict(article='Somebody'))
        with self.assertRaises(photos.NoPhoto):
            self.old[6][2]('https://example.com/a.jpg')                                                  # only from Wikimedia

    def test_two_men(self):
        self.assertFalse(photos.two_men([(500, 400, 300)], 1000, 1000))
        self.assertFalse(photos.two_men([(500, 400, 300), (900, 500, 100)], 1000, 1000))                   # somebody far behind him
        self.assertFalse(photos.two_men([(500, 400, 300), (850, 60, 200)], 1000, 1000))                    # cut off by the edge
        self.assertTrue(photos.two_men([(300, 400, 300), (700, 400, 200)], 1000, 1000))

    def test_photos_on_the_board(self):
        self.some()
        tl, job = speak.pretend(self.pack), os.path.join(self.dir, 'job')
        q, _, thanks = photos.picture(self.pack, tl, job, EPISODE)
        by = lambda k: [s for s in q['show'] if s['k'] == k]
        self.assertEqual([(s['from'], s['to'], s['text']) for s in by('hero')], [(0.0, photos.OPEN, 'Rodri')])
        self.assertFalse(by('words'))
        said = [w['start'] for w in tl['words'] if w['text'].startswith('Cancelo')]
        signs = [x for s in by('label') if s['who'] == 'cancelo' for x in s['pics']]
        self.assertTrue(signs and all(any(x['from'] - .1 <= t <= x['to'] for t in said) for x in signs))
        self.assertFalse(by('man'))                                                                      # everybody who is named stands on the board
        eleven = [s for s in by('label') if s['who'] == 'raphinha']                                      # the script has no sign for him, so he gets one, with a ring, and he is bright
        self.assertEqual([(s['text'], len(s['pics'])) for s in eleven], [('Raphinha', 1)])
        a, b = eleven[0]['from'], eleven[0]['to']
        self.assertTrue(any(s['who'] == 'raphinha' and s['from'] <= a and s['to'] >= b for s in by('ring')))
        self.assertTrue(any('raphinha' in s['ids'] and s['from'] <= a and s['to'] >= b for s in by('focus')))
        self.assertTrue(all(x['from'] >= photos.OPEN for x in [*signs, *eleven[0]['pics']]))
        self.assertTrue(q['photos'] and all(os.path.exists(os.path.join(job, f)) for f in q['photos']))
        self.assertEqual({t['name'] for t in thanks}, {'Rodri', 'João Cancelo', 'Raphinha'})

    def test_a_manager_stands_near_the_words(self):
        self.some()
        self.pack['lines'][1] = dict(text='It is Rodri. Flick lost a man against Real Sociedad.')
        q, _, _ = photos.picture(self.pack, speak.pretend(self.pack), os.path.join(self.dir, 'job'), EPISODE)
        self.assertEqual([s['text'] for s in q['show'] if s['k'] == 'man'], ['Flick'])                 # only who is not on the board

    def test_a_photo_never_touches_the_edge(self):
        """Wherever a man stands: the photo is whole, with some space, and it changes the side when there is no room."""
        self.some()
        q, _, _ = photos.picture(self.pack, speak.pretend(self.pack), os.path.join(self.dir, 'job'), EPISODE)
        for wide, size in ((False, 1080), (True, 1920)):
            q['wide'], sides = wide, set()
            for u in range(-34, 35, 2):
                s = dict(k='label', who='cancelo', text='Cancelo', size=42, **{'from': 20.0, 'to': 22.0})
                keep, photos.spot = photos.spot, lambda q, i, who, u=u: (size / 2 + u * size / 60, 900 if not wide else 500, 20, None) if who == 'cancelo' else (-999, -999, 20, None)
                try:
                    side = photos.side_of(q, s, 20.0, 22.0)[1]
                    chip = photos.chip_of(q, photos.box_of(q, s, 620, side), side)
                finally:
                    photos.spot = keep
                sides.add(side)
                self.assertTrue(photos.EDGE <= chip[0] and chip[2] <= size - photos.EDGE, (wide, u, side, chip))
            self.assertEqual(sides, {'left', 'right'})

    def test_somebody_outside_the_picture(self):
        """He plays, but the camera does not show him now: near the words. And never two signs at one man."""
        self.some()
        tl = speak.pretend(self.pack)
        for p in self.pack['scene']['players']:
            if p['id'] == 'raphinha':
                p['p'] = [[200.0, 200.0, *x[2:]] for x in p['p']]
        q, _, _ = photos.picture(self.pack, tl, os.path.join(self.dir, 'job'), EPISODE)
        self.assertEqual([s['text'] for s in q['show'] if s['k'] == 'man'], ['Raphinha'])
        signs = [s for s in q['show'] if s['k'] == 'label']
        self.assertFalse([1 for a in signs for b in signs if a is not b and a['who'] == b['who'] and a['from'] < b['to'] - .3 and b['from'] < a['to'] - .3])

    def test_nothing_stops_an_episode(self):
        """No internet, no photo, a strange answer: big words, and the board moves under them."""
        def broken(*a, **k):
            raise ValueError('strange')
        for change in ((photos, 'photo', broken), (wiki, 'squad', broken), (photos, 'cast_of', broken), (photos, 'mentions', broken)):
            old = getattr(*change[:2])
            setattr(*change)
            try:
                q, _, thanks = photos.picture(self.pack, speak.pretend(self.pack), os.path.join(self.dir, 'job'), EPISODE)
            finally:
                setattr(*change[:2], old)
            if change[1] != 'mentions':              # then even the words are not certain, but there is a picture
                self.assertEqual([s['text'] for s in q['show'] if s['k'] == 'words'], ['RODRI FILLS|THE HOLE'], change[1])
            self.assertEqual((thanks, q.get('photos') or []), ([], []))

    def test_big_words_for_everybody(self):
        third = load(os.path.join(ROOT, 'episodes', 'play-third-man.json'))
        self.assertEqual(photos.big_words(third), 'THE|THIRD MAN')
        for f in sorted(os.listdir(os.path.join(ROOT, 'episodes'))):
            if f.startswith(('play-', 'topic-')):
                ws = photos.big_words(load(os.path.join(ROOT, 'episodes', f))).replace('|', ' ').split()
                self.assertTrue(2 <= len(ws) <= 4, (f, ws))
        tl = speak.pretend(third)
        q, _, _ = photos.picture(third, tl, os.path.join(self.dir, 'job'))
        plain = direct.props(third, tl)[0]
        self.assertGreater(q['match'][58] - q['match'][0], 1.2)                                          # the players run
        self.assertTrue(np.allclose(q['match'][61:], plain['match'][61:]))                               # and after it everything is as before

    def test_the_text_under_the_video(self):
        thanks = [dict(name=f'Player {i}', by='Ann / Wiki', licence='CC BY-SA 4.0', licence_url='https://cc.org/by-sa', link=f'https://commons.wikimedia.org/?curid={i}') for i in range(20)]
        d = bot.package(self.pack, photos=[*thanks, thanks[0]])['description']
        self.assertIn('cropped', d)
        self.assertEqual(d.count('Player 0:'), 1)
        self.assertEqual(d.count('https://cc.org/by-sa'), 1)
        long = bot.package(dict(self.pack, description='é ' * 3000), photos=thanks)['description']
        self.assertLessEqual(len(long.encode()), 4810)
        self.assertIn('Player 19: Ann / Wiki, CC BY-SA 4.0, https://commons.wikimedia.org/?curid=19', long)
        self.assertEqual(bot.package(self.pack)['description'].count('Photos'), 0)


if __name__ == '__main__':
    unittest.main()
