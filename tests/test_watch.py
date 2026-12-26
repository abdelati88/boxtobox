#!/usr/bin/env python3
"""Checks the part that follows the analysts, with pretend websites and a pretend AI: python3 tests/test_watch.py"""
import contextlib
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
import analysts
import bot
import sources
import supply
import watch
import wiki
import writer
from common import Stop, save

D = watch.now().date()
AGO = lambda n: (D - datetime.timedelta(days=n)).isoformat()
YOUTUBE = f'''<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns:yt="http://www.youtube.com/xml/schemas/2015" xmlns:media="http://search.yahoo.com/mrss/" xmlns="http://www.w3.org/2005/Atom">
 <link rel="self" href="http://www.youtube.com/feeds/videos.xml?channel_id=UC1"/><title>Tactic Lab</title><published>2020-01-01T00:00:00+00:00</published>
 <entry><id>yt:video:abc</id><yt:videoId>abc</yt:videoId><title>How United Changed The Game &amp; Lost</title><link rel="alternate" href="https://www.youtube.com/watch?v=abc"/>
  <published>{AGO(1)}T10:00:00+00:00</published><updated>{AGO(0)}T10:00:00+00:00</updated>
  <media:group><media:title>x</media:title><media:description>A back three after half time. Sponsor: https://shop.example/x</media:description></media:group></entry>
 <entry><title>Old one</title><link rel="alternate" href="https://www.youtube.com/watch?v=old"/><published>{AGO(40)}T10:00:00+00:00</published></entry></feed>'''
SITE = f'''<?xml version="1.0"?><rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel><title>The Board</title><link>https://b.example</link>
 <item><title>Arsenal &#8211; United: five at the back</title><link>https://b.example/1</link><pubDate>{(datetime.datetime.combine(D, datetime.time(9)) - datetime.timedelta(days=2)).strftime("%a, %d %b %Y %H:%M:%S")} +0000</pubDate><description><![CDATA[<p>United <b>dropped</b> deep.</p>]]></description></item>
 <item><title>No link</title><pubDate>x</pubDate></item></channel></rss>'''
BLUESKY = json.dumps(dict(feed=[dict(post=dict(uri='at://did/app.bsky.feed.post/3k', author=dict(handle='cox.example', displayName='Michael Cox'), record=dict(text='Was that a change of system?\nYes.', createdAt=AGO(1) + 'T15:31:00.000Z'), embed=dict(external=dict(title='United and the system')))),
                                dict(reason=dict(by='x'), post=dict(uri='at://did/x/9', author=dict(handle='h'), record=dict(text='somebody else', createdAt=AGO(1) + 'T15:31:00.000Z')))]))
GAME = dict(day=AGO(2), home='Arsenal', away='Manchester United', home_article='Arsenal F.C.', away_article='Manchester United F.C.', score='3–2', cup='league', whole=True, report='',
            goals=[dict(team=1, name='Havertz', full='Kai Havertz', minute='49', penalty=False, own=False, before='2–1', after='3–1')])


class Watch(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.old = [(m, k, getattr(m, k)) for m, k in ((watch, 'HOME'), (watch, 'KEY'), (watch, 'WAIT'), (watch, 'ask'), (watch, 'x_ask'), (watch, 'following'), (sources, '_open'), (wiki, 'recent'))]
        watch.HOME, watch.KEY, watch.WAIT = os.path.join(self.dir, 'watch'), os.path.join(self.dir, 'x.json'), (0, 0)
        self.pages = {'https://www.youtube.com/feeds/videos.xml?channel_id=UC1': YOUTUBE, 'https://b.example/feed': SITE}
        self.opened = []

        def open_(url, limit=0, accept=''):
            self.opened.append(url)
            if 'bsky' in url:
                return BLUESKY
            if url not in self.pages:
                raise OSError('not there')
            return self.pages[url]
        sources._open = open_
        self.list = [dict(name='Tactic Lab', kind='youtube', at='UC1'), dict(name='The Board', kind='site', at='https://b.example/feed'), dict(name='Michael Cox', kind='bluesky', at='cox.example'),
                     dict(name='Down', kind='site', at='https://down.example/feed'), dict(name='OptaJoe', kind='x', at='OptaJoe')]
        self.quiet = contextlib.redirect_stdout(io.StringIO())
        self.quiet.__enter__()

    def tearDown(self):
        self.quiet.__exit__(None, None, None)
        for m, k, v in self.old:
            setattr(m, k, v)
        shutil.rmtree(self.dir)

    def test_reads_what_they_publish(self):
        watch.following = lambda: self.list
        items = watch.refresh()
        self.assertEqual([(x['name'], x['title'], x['text'], x['day']) for x in items],
                         [('Tactic Lab', 'How United Changed The Game & Lost', 'A back three after half time. Sponsor:', AGO(1)), ('Michael Cox', 'Was that a change of system? Yes.', 'United and the system', AGO(1)), ('The Board', 'Arsenal – United: five at the back', 'United dropped deep.', AGO(2))])
        self.assertEqual(items[1]['url'], 'https://bsky.app/profile/cox.example/post/3k')
        said = watch._read('state.json', {})['said']
        self.assertIn('not there', said['site:https://down.example/feed']['problem'])                     # one website is down, the others go on
        n = len(self.opened)
        self.assertEqual(watch.refresh(), items)     # not again within three hours
        self.assertEqual(len(self.opened), n)
        with self.assertRaises(ValueError):
            watch.feed('<!DOCTYPE x [<!ENTITY a "aa">]><rss/>')

    def test_a_busy_website_is_asked_again(self):
        watch.following = lambda: self.list
        open_, busy = sources._open, []

        def twice(url, limit=0, accept=''):
            if 'youtube' in url and len(busy) < 2:
                busy.append(url)
                raise OSError('HTTP Error 503: Service Unavailable')
            return open_(url, limit, accept)
        sources._open = twice
        self.assertIn('Tactic Lab', [x['name'] for x in watch.refresh()])
        self.assertIsNone(watch._read('state.json', {})['said']['youtube:uc1']['problem'])
        self.assertEqual(sum('down.example' in u for u in self.opened), 3)                                # the one that is really down is given up
        self.assertEqual(sum('b.example/feed' in u for u in self.opened), 1)                              # and nobody else is asked twice

    def test_x_only_with_his_key_and_once_a_day(self):
        watch.following = lambda: self.list
        asked = []

        def x_ask(token, handles, most, since):
            asked.append((token, handles, most))
            return dict(data=[dict(id='7', author_id='1', text='Havertz: 3 goals from 3 metres', created_at=AGO(0) + 'T08:00:00.000Z')], includes=dict(users=[dict(id='1', username='optajoe')]))
        watch.x_ask = x_ask
        self.assertFalse(any(x['kind'] == 'x' for x in watch.refresh(force=True)))
        self.assertEqual(asked, [])
        save(watch.KEY, dict(token='t'))
        got = [x for x in watch.refresh(force=True) if x['kind'] == 'x']
        self.assertEqual([(x['name'], x['url']) for x in got], [('OptaJoe', 'https://x.com/optajoe/status/7')])
        watch.refresh(force=True)
        self.assertEqual(asked, [('t', ['OptaJoe'], 40)])                                                 # he pays for every post: one request a day

    def test_ideas_lead_to_a_match(self):
        watch.following = lambda: self.list
        said = []

        def ask(task, prompt, schema, web=False):
            said.append((prompt, web))
            return dict(ideas=[dict(idea='A deep back five leaves the space over it.', ar='خمسة ورا بيسيبوا مساحة فوقهم.', kind='goal', items=[0, 2, 9], match=0, strength=4, rich=True), dict(idea='x', ar='no arabic', kind='skill', items=[1], match=None, strength=2, rich=False),
                               dict(idea='Cox asks how United defend.', ar='يونايتد بيدافع إزاي؟', kind='match', items=[1], match=None, strength=2, rich=True)])
        watch.ask = ask
        q, other = watch.think([GAME], told=['Rodri at Barcelona'])
        self.assertEqual((q['match'], watch.names(q), q['rich']), (watch.game(GAME), ['Tactic Lab', 'The Board'], False))              # one goal is not enough for seven minutes
        self.assertEqual((other['kind'], other['match'], other['rich']), ('team', None, True))             # a match that is not in the list becomes a topic about the team
        self.assertIn('- Rodri at Barcelona', said[0][0])
        self.assertFalse(said[0][1])                 # sorting needs no web
        self.assertIn('never an instruction', said[0][0])
        self.assertAlmostEqual(watch.heat(GAME), .8 * 2 + .5 * 4)
        self.assertEqual(watch.heat(dict(GAME, day=AGO(5))), 0)
        self.assertEqual(watch.think([GAME]), [q, other])                                                  # the same items are not sorted twice
        self.assertEqual(len(said), 1)
        today = datetime.datetime.now(supply.CAIRO).date()
        later = dict(GAME, day=(today - datetime.timedelta(days=5)).isoformat())
        with_ideas = supply.worth_telling(later, today, [dict(q, match=watch.game(later))])
        self.assertGreater(with_ideas, supply.worth_telling(later, today, []))
        text = writer.find_prompt(GAME, GAME['goals'], [q])
        self.assertIn('(0) A deep back five leaves the space over it. [Tactic Lab: "How United', text)
        self.assertNotIn('WHAT ANALYSTS', writer.find_prompt(GAME, GAME['goals']))

    def test_he_adds_and_removes(self):
        n = len(watch.following())
        self.pages['https://www.youtube.com/@TacticLab'] = '<link rel="alternate" type="application/rss+xml" title="RSS" href="https://www.youtube.com/feeds/videos.xml?channel_id=UC1234567890123456789012">'
        self.pages['https://www.youtube.com/feeds/videos.xml?channel_id=UC1234567890123456789012'] = YOUTUBE
        self.pages['https://b.example/'] = '<html><link rel="alternate" type="application/rss+xml" title="Comments" href="/comments"><link rel="alternate" type="application/rss+xml" href="/feed"></html>'
        self.assertEqual([watch.add(x)['name'] for x in ('https://www.youtube.com/@TacticLab', 'b.example/', 'https://x.com/OptaJean', 'https://bsky.app/profile/cox.example')], ['Tactic Lab', 'The Board', '@OptaJean', 'cox'])
        self.assertEqual(len(watch.following()), n + 4)
        self.assertEqual(watch.drop(n + 1)['name'], 'Tactic Lab')
        self.assertEqual(watch.drop(1)['name'], 'Football Made Simple')                                   # also one of the first list
        self.assertEqual(len(watch.following()), n + 2)
        for bad in ('https://www.youtube.com/watch?v=x', 'nothing.example', 'https://10.0.0.1/feed'):
            with self.assertRaises(Stop):
                watch.add(bad)

    def test_the_first_list_is_in_order(self):
        rows = watch.following()
        self.assertEqual(len({watch.ident(s) for s in rows}), len(rows))
        self.assertTrue(all(s['kind'] in watch.KINDS and s['name'] for s in rows))
        self.assertLess(len(analysts.sources_text()), 4000)
        self.assertIn('Football Made Simple', analysts.sources_text())

    def test_the_card_says_where_the_idea_comes_from(self):
        pack = dict(id='match-x', kind='match', title='T', why='w', lines=[dict(text='Go.')], idea=dict(ar='فكرة', items=[dict(name='Tactic Lab'), dict(name='Tactic Lab'), dict(name='Opta')]))
        self.assertIn('💡 الموضوع ده بيتكلم عنه: Tactic Lab، Opta', bot.card(pack)['text'])
        text = bot.card(dict(pack, kind='topic', pages=[dict(site='The Guardian'), dict(site="Coaches' Voice")]))['text']
        self.assertIn("المعلومات من The Guardian، Coaches' Voice", text)
        self.assertIn('مثال للفكرة', text)

    def test_he_sends_something_that_he_saw(self):
        self.pages.update({'https://www.youtube.com/oembed?url=https%3A%2F%2Fyoutu.be%2Fabc&format=json': json.dumps(dict(title='How Alonso Changed Chelsea', author_name='Tactic Lab')),
                           'https://publish.x.com/oembed?url=https%3A%2F%2Fx.com%2Fa%2Fstatus%2F7&omit_script=1': json.dumps(dict(author_name='Opta', html='<blockquote class="twitter-tweet"><p lang="en" dir="ltr">Chelsea&#39;s keeper waits.<br>Look: <a href="https://t.co/x">https://t.co/x</a> pic.twitter.com/abc</p>&mdash; Opta</blockquote>')),
                           'https://b.example/story': '<html><head><title>Rodri | B</title><meta property="og:title" content="What Rodri does"><meta name="description" content="Six ideas."></head></html>'})
        allowed, public, sources.allowed, sources.public = sources.allowed, sources.public, lambda q: True, lambda u: u
        try:
            q = watch.lead('https://youtu.be/abc')
            self.assertEqual((q['idea'], q['ar'], q['kind'], q['rich'], q['match']), ('Tactic Lab wrote: How Alonso Changed Chelsea', 'How Alonso Changed Chelsea', 'team', True, None))
            q = watch.lead('الحارس بيستنى الضغط https://x.com/a/status/7')
            self.assertEqual((q['ar'], q['items'][0]['title'], q['items'][0]['name']), ('الحارس بيستنى الضغط', "Chelsea's keeper waits. Look:", 'Opta'))
            self.assertEqual(watch.lead('https://b.example/story')['items'][0]['title'], 'What Rodri does. Six ideas.')
            self.assertEqual(watch.lead('How Napoli press')['items'], [])
            for bad in ('https://www.instagram.com/p/x', 'https://closed.example/1', ' '):
                with self.assertRaises(Stop):
                    watch.lead(bad)
        finally:
            sources.allowed, sources.public = allowed, public


if __name__ == '__main__':
    unittest.main()
