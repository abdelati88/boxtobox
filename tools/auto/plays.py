"""Position plays: a real goal from library/ plus a story = an episode file."""
import gzip
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, '..'), os.path.join(HERE, '..', 'plays')]
import stage
from common import ROOT

LIBRARY = os.path.join(ROOT, 'library')
CREDIT = 'Real tracking data: SkillCorner Open Data'


def kit(shirt, shorts=None, text='#fff7ee', line='#1b2233', sleeve=None, sock=None):
    return dict(shirt=shirt, sleeve=sleeve or shirt, shorts=shorts or shirt, sock=sock or shirt, line=line, text=text)


KEEPER, KEEPER2 = kit('#e9d84a', '#cdbb2f', '#141b2c', '#7d7118'), kit('#3fae6a', '#2f8f55', '#fff7ee', '#1c5a35')
YELLOW, NAVY = kit('#f4c430', '#182033', '#182033', '#a97f0c'), kit('#24345c', '#1a2747', '#fff2df', '#0f1a33')
BLUE, GREEN = kit('#2a6fd6', '#0f1a33', '#fff7ee', '#12305f'), kit('#2f9e5b', '#10231a', '#fff7ee', '#14502d')
PURPLE, ORANGE = kit('#7a3fb5', '#f08a24', '#fff7ee', '#43206a'), kit('#f08a24', '#7a1f2b', '#fff7ee', '#8a4408')
SKY, RED = kit('#7cc4ee', '#1b2f5c', '#142042', '#2f6c94'), kit('#d3202c', '#d3202c', '#fff7ee', '#7d0f18')
WHITE, BLACK = kit('#f3efe6', '#1b2233', '#1b2233', '#8a8577'), kit('#20242e', '#c9a24a', '#fff2df', '#0a0c11')
# first and second choice of every team in the open data, so that two teams never look alike
SHIRTS = {'Wellington': (YELLOW, WHITE), 'Melbourne V': (NAVY, WHITE), 'Auckland': (BLUE, WHITE), 'Western Sydney': (RED, WHITE), 'Perth': (PURPLE, WHITE), 'Brisbane': (ORANGE, WHITE),
          'Adelaide': (RED, WHITE), 'Sydney': (SKY, WHITE), 'Macarthur': (BLACK, WHITE), 'Melbourne City': (SKY, WHITE), 'CC Mariners': (YELLOW, NAVY), 'Western United': (GREEN, WHITE)}
ALIKE = [{'BLUE', 'NAVY'}, {'RED', 'ORANGE'}, {'YELLOW', 'ORANGE'}, {'NAVY', 'BLACK'}, {'BLUE', 'PURPLE'}, {'NAVY', 'PURPLE'}, {'SKY', 'WHITE'}]
NAMES = {id(v): k for k, v in list(globals().items()) if isinstance(v, dict) and 'shirt' in v}


def shirts(attack, defence):
    find = lambda t: next(v for k, v in sorted(SHIRTS.items(), key=lambda x: -len(x[0])) if t.startswith(k))
    a, d = find(attack), find(defence)
    pair = lambda x, y: x is y or {NAMES[id(x)], NAMES[id(y)]} in ALIKE
    mine = a[0]
    other = next((x for x in d if not pair(mine, x)), d[1])
    return mine, other


_goals = {}


def goals():
    if not _goals:
        with gzip.open(os.path.join(LIBRARY, 'goals.json.gz'), 'rt', encoding='utf-8') as f:
            _goals.update(json.load(f))
    return _goals


def load(name):
    return json.loads(json.dumps(goals()[name]))     # a copy: filming a goal changes nothing in the library


def names():
    return sorted(goals())


def head(entry, story):
    i, s = entry['info'], entry['score']
    other = i['away'] if i['attacking'] == i['home'] else i['home']
    att, de = shirts(i['attacking'], other)
    mine_home, a, b = i['attacking'] == i['home'], s['team'], s['opp']
    row = lambda a, b: f'{s["home"]} {a if mine_home else b}–{b if mine_home else a} {s["away"]}'.replace(' FC', '').replace('Wellington P', 'Wellington').replace('Melbourne V ', 'Melbourne V. ')
    return dict(id=f'play-{story["slug"]}', kind='play', title=story['title'], why=story['why'],
                description=f'{story["lesson"]}\n\n{i["home"]} vs {i["away"]}, {i["date"]}. Positions come from real tracking data.\n{CREDIT} (MIT).',
                hashtags=['#football', '#soccer', '#tactics', *story.get('hashtags', [])[:2], '#shorts'], kits=dict(att=att, **{'def': de}, gkAtt=KEEPER2, gkDef=KEEPER),
                score=dict(minute=s['minute'], before=row(a, b), after=row(a + 1, b)), credit=CREDIT, big=story['slug'].replace('-', ' '), source=entry['id'])


def episode(entry, story):
    return stage.make(story, entry['scene'], entry['moments'], entry['acts'], head(entry, story))
