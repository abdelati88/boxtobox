"""From a finished match to an episode: the facts from match reports, checked page by page; then the drawing and the script."""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, '..'), os.path.join(HERE, '..', 'plays')]
import photos
import rebuild
import sources
import stage
import wiki
import writer
from brain import ask
from stage import Bad

CREDIT = 'Drawn from match reports. Positions are approximate'
SHORT = {'Manchester United': 'Man United', 'Manchester City': 'Man City', 'Tottenham Hotspur': 'Tottenham', 'Wolverhampton Wanderers': 'Wolves', 'Brighton & Hove Albion': 'Brighton', 'Newcastle United': 'Newcastle',
         'Nottingham Forest': "Nott'm Forest", 'West Ham United': 'West Ham', 'Leeds United': 'Leeds', 'Paris Saint-Germain': 'PSG', 'Bayern Munich': 'Bayern', 'Borussia Dortmund': 'Dortmund', 'Atlético Madrid': 'Atlético',
         'Bayer Leverkusen': 'Leverkusen', 'RB Leipzig': 'Leipzig', 'VfB Stuttgart': 'Stuttgart', 'Eintracht Frankfurt': 'Frankfurt', 'Athletic Bilbao': 'Athletic',
         'Leicester City': 'Leicester', 'Ipswich Town': 'Ipswich', 'Coventry City': 'Coventry', 'Hull City': 'Hull', 'Inter Milan': 'Inter', 'AC Milan': 'Milan'}
# shirt, shorts. Teams that are missing here play in white and dark blue.
SHIRTS = {'Arsenal F.C.': ('#d3202c', '#fff7ee'), 'Manchester City F.C.': ('#7cc4ee', '#fff7ee'), 'Liverpool F.C.': ('#c8102e', '#c8102e'), 'Manchester United F.C.': ('#d81f26', '#fff7ee'), 'Chelsea F.C.': ('#2347b0', '#2347b0'),
          'Tottenham Hotspur F.C.': ('#f3efe6', '#1a2747'), 'Newcastle United F.C.': ('#23262e', '#23262e'), 'Aston Villa F.C.': ('#7a1f3d', '#fff7ee'), 'Crystal Palace F.C.': ('#2a52c9', '#c4122e'), 'Everton F.C.': ('#2347b0', '#fff7ee'),
          'Brighton & Hove Albion F.C.': ('#2a6fd6', '#2a6fd6'), 'West Ham United F.C.': ('#7a263a', '#fff7ee'), 'Fulham F.C.': ('#f3efe6', '#1b2233'), 'Brentford F.C.': ('#d3202c', '#1b2233'), 'AFC Bournemouth': ('#c4122e', '#1b2233'),
          'Wolverhampton Wanderers F.C.': ('#f2a71b', '#1b2233'), 'Nottingham Forest F.C.': ('#c8102e', '#fff7ee'), 'Leeds United F.C.': ('#f3efe6', '#f3efe6'), 'Sunderland A.F.C.': ('#d3202c', '#1b2233'), 'Ipswich Town F.C.': ('#2347b0', '#fff7ee'),
          'Coventry City F.C.': ('#7cc4ee', '#7cc4ee'), 'Hull City A.F.C.': ('#f08a24', '#1b2233'), 'Leicester City F.C.': ('#2347b0', '#fff7ee'), 'Burnley F.C.': ('#7a263a', '#fff7ee'), 'Southampton F.C.': ('#d3202c', '#1b2233'),
          'Real Madrid CF': ('#f3efe6', '#f3efe6'), 'FC Barcelona': ('#8a1f4b', '#1f3f8f'), 'Atlético Madrid': ('#d3202c', '#2347b0'), 'FC Bayern Munich': ('#d3202c', '#d3202c'), 'Borussia Dortmund': ('#f4c430', '#1b2233'),
          'Paris Saint-Germain FC': ('#1f2a5c', '#1f2a5c'), 'Inter Milan': ('#1f57b8', '#1b2233'), 'AC Milan': ('#b5121b', '#fff7ee'), 'Juventus FC': ('#f3efe6', '#1b2233'), 'SSC Napoli': ('#2f9be0', '#fff7ee'),
          'Bayer 04 Leverkusen': ('#d3202c', '#1b2233'), 'RB Leipzig': ('#f3efe6', '#d3202c'), 'VfB Stuttgart': ('#f3efe6', '#f3efe6'), 'Eintracht Frankfurt': ('#23262e', '#23262e'), 'AS Roma': ('#8e1f2f', '#8e1f2f'),
          'Atalanta BC': ('#1f57b8', '#1b2233'), 'SS Lazio': ('#8fc7ee', '#fff7ee'), 'Como 1907': ('#2a62c9', '#2a62c9'), 'ACF Fiorentina': ('#5b2a86', '#5b2a86'), 'Bologna FC 1909': ('#a3202c', '#1f3f8f'),
          'Athletic Bilbao': ('#d3202c', '#1b2233'), 'Villarreal CF': ('#f4d430', '#f4d430'), 'Real Betis': ('#1f9a55', '#fff7ee'), 'Sevilla FC': ('#f3efe6', '#f3efe6'), 'Real Sociedad': ('#2a62c9', '#fff7ee')}


EMPTY = set('f c fc cf afc a ac as s ss ssc sc sv vfb rb bc 04 1907 1909 club de football'.split())


def short(name):
    return SHORT.get(name, re.sub(r'\s+(F\.?C\.?|A\.?F\.?C\.?|CF)$', '', name))


def article(name):
    """The name that we use for a club, for any way to write it: "Chelsea FC" -> "Chelsea F.C."."""
    core = lambda n: ' '.join(w for w in wiki.plain(n).split() if w not in EMPTY)
    return next((c for c in SHIRTS if core(c) == core(name)), name) if name else None


def rgb(c):
    return [int(c[i:i + 2], 16) for i in (1, 3, 5)]


def kit(shirt, shorts):
    light = sum(a * b for a, b in zip(rgb(shirt), (.3, .59, .11)))
    return dict(shirt=shirt, sleeve=shirt, shorts=shorts, sock=shirt, line='#%02x%02x%02x' % tuple(int(v * .55) for v in rgb(shirt)), text='#1b2233' if light > 150 else '#fff7ee')


def kits(attack, defence):
    apart = lambda a, b: sum(abs(x - y) * w for x, y, w in zip(rgb(a), rgb(b), (1, 1.4, .8)))
    a = SHIRTS.get(attack, ('#f3efe6', '#1a2747'))
    choice = [SHIRTS.get(defence, ('#24345c', '#24345c')), ('#f3efe6', '#1a2747'), ('#24345c', '#24345c'), ('#f4c430', '#1b2233')]
    d = next(x for x in choice if apart(a[0], x[0]) > 190)
    return dict(att=kit(*a), **{'def': kit(*d)}, gkAtt=kit('#3fae6a', '#2f8f55'), gkDef=kit('#e9d84a', '#cdbb2f') if d[0] != '#f4c430' and a[0] != '#f4c430' else kit('#b96ad9', '#8d45aa'))


def pick(goals, answer):
    m = re.sub(r'[^\d+]', '', answer['minute'])
    same = [g for g in goals if g['minute'] == m] or [g for g in goals if m and abs(wiki.order(g['minute']) - wiki.order(m)) <= 1.01]
    last = lambda n: wiki.plain(n).split()[-1]
    return next((g for g in same if last(g['full']) in wiki.plain(answer['scorer']) or last(g['name']) in wiki.plain(answer['scorer'])), None)


def research(match, leads=(), without=(), rich=False):
    """The goal, and facts that stand on at least two pages which our own program opened."""
    goals = [g for g in wiki.tellable(match) if ident(match, g) not in without]
    if not goals:
        raise Bad('no goal from play that Wikipedia knows completely')
    ask_for, bad = writer.find_prompt(match, goals, leads, rich), []
    for turn in range(3):
        a = ask(f'research {turn + 1}', ask_for, writer.FIND, web=True)
        goal, bad = pick(goals, a['goal']), []
        if not goal:
            bad.append(f'the goal {a["goal"]} is not in the list')
        checked = sources.verify(a['sources'])
        good = [i for i, why in checked if why is None]
        bad += [f'page {i} ({a["sources"][i]["url"]}): {why}' for i, why in checked if why]
        facts = [f['text'].strip() for f in a['facts'] if set(f['sources']) & set(good)]
        print(f'   pages that check out: {len(good)} of {len(checked)}, facts kept: {len(facts)} of {len(a["facts"])}', *bad, sep='\n    - ', flush=True)
        if goal and len(good) >= 2 and len(facts) >= (5 if rich else 3):
            return goal, facts, [dict(site=a['sources'][i]['site'], url=a['sources'][i]['url']) for i in good], a
        ask_for = writer.find_prompt(match, goals, leads, rich) + f'\n\nYOUR LAST ANSWER\n{json.dumps(a, ensure_ascii=False)}\n\nPROBLEMS\n- ' + '\n- '.join(bad or ['too few facts']) + '\n\nKeep the goal if the pages describe it well. Find other pages for the ones that failed, copy the quotes exactly, and return the whole answer again.'
    raise Bad('not enough readable match reports: ' + '; '.join(bad)[:400])


def prefix(match):
    """How the id of every episode about this match begins."""
    w = lambda t: re.sub(r'[^a-z0-9]', '', wiki.plain(short(t)))[:10]
    return f"match-{match['day'][5:].replace('-', '')}-{w(match['home'])}-{w(match['away'])}-"


def ident(match, goal):
    return prefix(match) + re.sub('[^a-z0-9]', '', wiki.plain(goal['name']))[:10] + re.sub('[^0-9]', '', goal['minute'])


class Goal:
    """A goal that was researched: the match, the facts that hold, the pages, and what follows from them. `d` can be saved as JSON."""

    def __init__(self, d):
        self.d, self.match, self.goal, self.facts, self.pages, self.back = d, d['match'], d['goal'], d['facts'], d['pages'], d['back']
        self.att, self.de = ('home', 'away') if self.goal['team'] == 1 else ('away', 'home')
        self.text = '\n'.join('- ' + f for f in self.facts)
        self.allowed = set(writer.numbers(' '.join(self.facts))) | {int(x) for x in re.findall(r'\d+', self.goal['after'] + ' ' + self.goal['minute'])}
        self.score = dict(minute=self.goal['minute'] + "'", before=self.row(self.goal['before']), after=self.row(self.goal['after']))
        self.lines = f'{self.match["home"]} {self.back["home"]}, {self.match["away"]} {self.back["away"]}'
        self.look = f'https://www.youtube.com/results?search_query={short(self.match["home"])}+{short(self.match["away"])}+{self.goal["name"]}+goal+highlights'.replace(' ', '+')
        self._squads = None

    @classmethod
    def find(cls, match, leads=(), without=(), rich=False):
        goal, facts, pages, a = research(match, leads, without, rich)
        line = lambda side: a.get(f'back_line_{side}') if a.get(f'back_line_{side}') in (3, 4, 5) else None
        about = [f'{match["home"]} {goal["after"]} {match["away"]} after this goal ({goal["before"]} before it), minute {goal["minute"]}, scorer {goal["full"]}', *facts]
        return cls(dict(match=match, goal=goal, facts=about, pages=pages, unsure=a.get('unsure', []), back={side: 3 if line(side) in (3, 5) else 4 for side in ('home', 'away')},
                        idea=leads[a['idea']] if a.get('idea') is not None and 0 <= a['idea'] < len(leads) else None))

    @property
    def id(self):
        return ident(self.match, self.goal)

    def row(self, s):
        return f'{short(self.match["home"])} {s} {short(self.match["away"])}'

    @property
    def squads(self):
        if self._squads is None:
            self._squads = {k: wiki.squad(self.match[k + '_article']) for k in ('home', 'away')}
        return self._squads

    def check_people(self, q):
        """Everybody plays for the team that he is in, and the last step is the finish of the scorer. Puts the shirt numbers in."""
        out = []
        for p in q['people']:
            mine, other = (self.squads[self.att], self.squads[self.de]) if p['team'] == 'att' else (self.squads[self.de], self.squads[self.att])
            p['number'] = wiki.number(mine, p['name'])
            known = lambda people: any(wiki.plain(p['name']).split()[-1] in (wiki.plain(x[2]) + ' ' + wiki.plain(x[3])).split() for x in people)
            if mine and not known(mine):
                out.append(f'{p["name"]} does not play for {self.match[self.att if p["team"] == "att" else self.de]}' + (f', but for {self.match[self.de if p["team"] == "att" else self.att]}' if known(other) else '. Remove him or correct the name'))
        last = next((p['name'] for p in q['people'] if p['id'] == q['steps'][-1]['who']), '')
        if wiki.plain(last).split()[-1:] not in (wiki.plain(self.goal['full']).split()[-1:], wiki.plain(self.goal['name']).split()[-1:]):
            out.append(f'the last step must be the finish of {self.goal["name"]}')
        return out

    def names_only(self, text):
        m = self.match
        return writer.names_only(text, [m['home'], m['away'], short(m['home']), short(m['away'])])

    def move(self, q):
        """The drawn move: {scene, moments, acts, kits, score, goal_at}."""
        q.update(back_line_att=self.back[self.att], back_line_def=self.back[self.de])
        scene, moments, acts = rebuild.rebuild(q)
        return dict(scene=scene, moments=moments, acts=acts, kits=kits(self.match[self.att + '_article'], self.match[self.de + '_article']), score=self.score, goal_at=moments['goal'])


def directed(move, make):
    """make(), and when the lines do not fit the move, the writer also hears when everything happens in it."""
    try:
        return make()
    except Bad as e:
        raise Bad(f'{e}. (In your move the moments are at these seconds: {", ".join(f"{k} {v:.1f}" for k, v in move["moments"].items())})')


def episode(match, leads=(), without=()):
    """`leads` are the ideas of the analysts about this match, `without` the episodes that tell one of its goals already."""
    g = Goal.find(match, leads, without)
    goal, idea = g.goal, g.d['idea']
    seen = ', '.join(dict.fromkeys(x['name'] for x in idea['items'])) if idea else ''

    def more(q):
        return (['line 1 starts with nothing but the names of the teams. Start with what is surprising'] if g.names_only(q['lines'][0]['text']) else []) + g.check_people(q)

    def build(q):
        m = g.move(q)
        sites = ', '.join(dict.fromkeys(p['site'] for p in g.pages))
        head = dict(id=g.id, kind='match', title=q['title'], why=q['why'],
                    description=f'{q["lesson"]}\n\n{g.score["after"]}, {goal["minute"]}\' {goal["full"]}. The board is drawn from match reports, so positions are approximate.\nReports: {sites}.' + (f' Analysts who talk about this idea: {seen}.' if seen else ''),
                    hashtags=['#football', '#soccer', '#tactics', *q['hashtags'][:2], '#shorts'], kits=m['kits'],
                    sounds={p['name']: p['ipa'][:40] for p in q['people'] if p.get('ipa')}, score=g.score, credit=CREDIT,
                    day=match['day'], pages=g.pages, researched=g.d, idea=dict(ar=idea['ar'], items=idea['items']) if idea else None, look=g.look)
        return directed(m, lambda: stage.make(q, m['scene'], m['moments'], m['acts'], head))

    pack, _ = writer.write('match', writer.match_prompt(match, goal, g.text, g.d['unsure'], g.lines), writer.MATCH_SCHEMA, build, g.text, g.allowed, names=True, more=more)
    return photos.remember(pack)
