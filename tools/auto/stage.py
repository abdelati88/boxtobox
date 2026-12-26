"""The director. It gets a story (what he says, and what every line points at) and a scene (where everybody is), and makes the episode file:
when the move plays or waits, where the camera stands, and where every name and number goes, so that nothing leaves the picture or covers something else.

A line of a story:
  {"text": "...", "say": "...", "from": <moment>, "to": <moment>, "sync": [["pass", <moment>], ...], "marks": [...]}
`from` and `to` say which part of the move this line shows. `sync` ties a word to a moment (the ball leaves exactly when he says "pass").
A moment is a name from `moments` or a number of seconds, and may carry "+0.5" or "-0.5".

Marks: star (ring and name), rival (red ring, "name": true adds the name), run, ball, gap (a line between two players, with a text), space (free ground),
tag (a short text next to a player), meter (metres and seconds, real tracking only), arrow (only in the last line). `word` makes a mark wait for a word.
"""
import itertools
import json
import os
import re
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, '..'), os.path.join(HERE, '..', 'plays')]
import direct
import speak
from common import FPS
from timeline import when

SAFE = (120, 960, 850, 1330)                         # where the feet of marked players may be: left, right, top, bottom
MARKS = {'star', 'rival', 'run', 'ball', 'gap', 'space', 'tag', 'meter', 'arrow'}
FASTEST = 2.2                                        # the move may never play faster than this


class Bad(Exception):
    """The story cannot be filmed like this. The message says what to change, in English, for whoever wrote it."""


def words(line):
    return [re.sub(r"[^a-z0-9']", '', w.lower()) for w in line['text'].split()]


class Stage:
    # the picture: where feet may be, where the middle of the action is, where a text may be, and what it must not cover
    view, safe, aim, pill, busy = direct.TALL, SAFE, (540, 1095), (34, 1046, 660, 1340), [(0, 0, 1080, 675)]

    def __init__(self, story, scene, moments, acts, room=(6, 9)):
        self.st, self.scene, self.m, self.acts, self.room = story, scene, dict(moments), acts, room
        self.by = {p['id']: p for p in scene['players']}
        self.last = scene['t0'] + (len(scene['ball']) - 1) / scene['fps']
        self.lines, self.g = story['lines'], story['goal_after']
        self.n = len(self.lines)
        self.show, self.shots, self.fresh = [], [], set()              # fresh = lines that start with a cut

    def use(self, k):
        """The move that line k shows. A Short has only one; tools/auto/wide.py has several."""

    # what everything leads to: a goal, or in a piece of play without a goal the moment when somebody gets the ball
    @property
    def peak(self):
        return 'goal' if 'goal' in self.m else 'key'

    @property
    def touch(self):
        """The last touch before it."""
        return 'shot' if 'goal' in self.m else 'last'

    @property
    def called(self):
        return 'goal' if 'goal' in self.m else 'key moment'

    # ---- reading the story
    def at(self, x):
        if isinstance(x, (int, float)):
            t = float(x)
        else:
            q = re.fullmatch(r'\s*([a-zA-Z_]\w*)\s*(?:([+-])\s*(\d+(?:\.\d+)?))?\s*', str(x))
            if not q or q[1] not in self.m:
                raise Bad(f'there is no moment called "{x}". Moments: {", ".join(self.m)}')
            t = self.m[q[1]] + (float(q[3]) * (1 if q[2] == '+' else -1) if q[3] else 0)
        return min(max(t, self.scene['t0']), self.last)

    def who(self, i, where):
        if i not in self.by:
            raise Bad(f'{where}: there is no player "{i}". Players: {", ".join(self.by)}')
        return i

    def word(self, k, w):
        """'3:pass' if line 3 really has that word."""
        key = re.sub(r"[^a-z0-9']", '', str(w).lower())
        if not key or not any(x.startswith(key) for x in words(self.lines[k])):
            raise Bad(f'line {k + 1} has no word "{w}"')
        return f'{k + 1}:{key}'

    def mend(self):
        """Mistakes of form that need no new answer from the writer. From his third answer on (`round`) also what costs only a mark."""
        late, need = self.st.get('round', 0) >= 2, dict(star=('who',), rival=('who',), run=('who', 'from', 'to'), meter=('who', 'from', 'to'), arrow=('who', 'from', 'to'), ball=('from', 'to'), gap=('a', 'b'), space=('who', 'at'), tag=('who', 'text'))
        for k, x in enumerate(self.lines):
            self.use(k)
            there = lambda w: bool(re.sub(r"[^a-z0-9']", '', str(w).lower())) and any(v.startswith(re.sub(r"[^a-z0-9']", '', str(w).lower())) for v in words(x))
            x['sync'] = [s for s in x.get('sync', []) if there(s[0])]
            if (k == 0 or self.looks_back(k)) and self.at(x['to']) < self.at(x['from']):                 # he named the two ends of the part the wrong way round
                x['from'], x['to'] = x['to'], x['from']
            marks = []
            for q in x.get('marks', []):
                who = re.split(r'[\s,]+', str(q.get('who') or '').strip())
                if q.get('do') == 'gap' and len(who) == 2 and not (q.get('a') and q.get('b')):
                    q['a'], q['b'] = who
                if q.get('do') == 'arrow' and not self.looks_back(k):                                    # the same way of a man or the ball, drawn while it happens
                    q['do'] = 'ball' if q.get('who') == 'ball' else 'run'
                if q.get('do') in ('run', 'meter', 'space', 'tag') and who == ['ball']:
                    q['do'] = 'ball'
                if q.get('word') and not there(q['word']):
                    q.pop('word')
                if any(not q.get(n) and q.get(n) != 0 for n in need.get(q.get('do'), ())):               # half a mark is no mark
                    continue
                if late and q['do'] in need:
                    if q['do'] in ('star', 'rival'):
                        q['who'] = ' '.join(w for w in who if w in self.by)
                    if not all(q[n] in self.by or (q['do'] == 'arrow' and q[n] == 'ball') or (q['do'] in ('star', 'rival') and q[n]) for n in need[q['do']] if n in ('who', 'a', 'b')):
                        continue
                marks.append(q)
            x['marks'] = marks
            if late and x.get('say') and len(x['say'].split()) != len(x['text'].split()) and not re.search(r'\d', x['text']):
                x.pop('say')
        for k in range(1, self.g if self.g is not None and late else 0):                                 # until the goal time only goes forward
            x, before = self.lines[k], self.lines[k - 1]
            a, b = self.at(x['from']), self.at(x['to'])
            c = max(a, self.at(before['to'])) if k > 1 else a
            d = min(max(b, c), self.at(self.touch))
            c = min(c, d)
            if abs(c - a) > 1e-6:
                x['from'] = c
            if abs(d - b) > 1e-6:
                x['to'] = d
        self.use(0)

    def check(self):
        self.mend()
        few, many = self.room
        if not few <= self.n <= many or not 4 <= self.g <= self.n - 2:
            raise Bad(f'a story has {few} to {many} lines: 4 to {many - 2} before the {self.called}, at least one right after it, and the lesson last')
        for k, x in enumerate(self.lines):
            say = (x.get('say') or x['text']).split()
            if len(say) != len(x['text'].split()):
                raise Bad(f'line {k + 1}: "say" needs the same number of words as "text"')
            if any(re.search(r'\d', w) for w in say):
                raise Bad(f'line {k + 1}: write numbers as words in "say", for example 67 -> sixty-seven')
            if len(say) > 17:
                raise Bad(f'line {k + 1} is too long to say in one breath ({len(say)} words, at most 17)')
            if self.at(x['to']) < self.at(x['from']) - 1e-6:
                raise Bad(f'line {k + 1}: "to" is before "from"')
            for q in x.get('marks', []):
                if q.get('do') not in MARKS:
                    raise Bad(f'line {k + 1}: unknown mark "{q.get("do")}"')
                if q['do'] == 'meter' and self.at(q['to']) > self.at(x['to']) + .35:
                    raise Bad(f'line {k + 1}: the meter still counts when the line ends. Show the whole run in this line, or leave the meter out')
                if q['do'] == 'arrow' and k != self.n - 1:
                    raise Bad(f'line {k + 1}: arrows belong to the last line only. Use "run" or "ball" here')
        body = range(1 if self.hook else 0, self.g)
        for a, b in zip(body, body[1:]):
            if self.at(self.lines[b]['from']) < self.at(self.lines[a]['to']) - .05:
                raise Bad(f'line {b + 1} goes back in time: it starts before line {a + 1} ends. Only line 1 and the last line may jump')

    @property
    def hook(self):
        """Line 1 may show a later moment as a teaser. Then the picture cuts back for line 2."""
        a, b = self.lines[0], self.lines[1]
        return abs(self.at(b['from']) - self.at(a['to'])) > .3

    # ---- time
    def keys(self, k, first=None):
        x = self.lines[k]
        out = [[first or f'{k + 1}:start', self.at(x['from'])]]
        for w, m in x.get('sync', []):
            spot = self.word(k, w)
            if words(self.lines[k])[0].startswith(spot.split(':')[1]):
                out[0][1] = self.at(m)               # the first word is the start of the line
            else:
                out.append([spot, self.at(m)])
        out.append([f'{k + 1}:end', self.at(x['to'])])
        for a, b in zip(out, out[1:]):
            if b[1] < a[1] - 1e-6:
                raise Bad(f'line {k + 1}: "sync" must keep the order of time and stay between "from" and "to"')
        return out

    def plan(self):
        """The shots: which moment of the move is seen at which word."""
        shot, goal, z = self.at(self.touch), self.at(self.peak), self.n
        self.fresh = ({1} if self.hook else set()) | {self.n - 1}
        flight = min(max(goal - shot, .25), .8)
        main = []
        if self.hook:
            x = self.lines[0]
            keys = self.keys(0, 'start')
            keys[-1][0] = 'next'
            self.shots.append(dict({'from': 'start'}, play=keys, cam=[], lines=[0]))
        begin = 1 if self.hook else 0
        for k in range(begin, self.g):
            main += self.keys(k, 'start' if k == 0 else f'{k + 1}:start{"-0.17" if k == begin else ""}')
        main += [[f'drop-{flight:.2f}', shot], ['drop', goal], [f'{z}:start-0.17', min(self.last, goal + 1.25)]]
        if main[-4][1] > shot + 1e-6:
            raise Bad(f'line {self.g} must end before the last touch (moment "{self.touch}")')
        self.shots.append(dict({'from': 'start' if begin == 0 else f'{begin + 1}:start-0.17'}, play=main, cam=[], lines=list(range(begin, z - 1))))
        end = self.keys(z - 1, f'{z}:start-0.17')
        end[-1][0] = 'end'
        self.shots.append(dict({'from': f'{z}:start-0.17'}, play=end, cam=[], lines=[z - 1]))

    # ---- marks
    def mark(self, line, begin, end, **q):
        self.show.append(dict({'from': begin, 'to': end, 'line': line, 'line_set': {line}}, **q))

    @property
    def eve(self):
        """The last line before the goal."""
        return self.g - 1 if self.g is not None else None

    def span(self, k):
        """From when to when the marks of a line are seen."""
        last = k == self.n - 1
        return ('start' if k == 0 else f'{k + 1}:start{"-0.12" if last or (k == 1 and self.hook) else "-0.05"}',
                'end+1' if last else 'next' if k == 0 and self.hook else 'drop-0.05' if k == self.g - 1 else f'{k + 2}:start{"-0.17" if k == self.n - 2 else "+0.15"}')

    def mark_line(self, k):
        self.use(k)
        x, last = self.lines[k], k == self.n - 1
        start, end = self.span(k)
        marked = []
        for q in x.get('marks', []):
            do = q['do']
            begin = f'{self.word(k, q["word"])}-0.05' if q.get('word') else start
            tone = {t: t for t in ('red', 'mint', 'peach', 'paper', 'ink')}.get(q.get('tone'))
            if do in ('star', 'rival'):
                several = re.split(r'[\s,]+', str(q.get('who') or '').strip())
                for w in several:
                    self.who(w, f'line {k + 1}')
                    marked.append(w)
                    self.mark(k, begin, end, k='ring', who=w, **(dict(tone='red', solid=True) if do == 'rival' else {}))
                    if len(several) == 1 and (do == 'star' or q.get('name')) and not q.get('quiet'):
                        self.mark(k, begin, end, k='label', who=w, text=q.get('text') or self.name(w), tone='red' if do == 'rival' else 'peach')
            elif do in ('run', 'meter'):
                w = self.who(q['who'], f'line {k + 1}')
                if do == 'run':
                    marked.append(w)
                self.mark(k, begin, end, k=do, who=w, m0=self.at(q['from']), m1=self.at(q['to']), **({'tone': tone} if tone and do == 'run' else {}))
            elif do == 'ball':
                self.mark(k, begin, end if k != self.eve else 'drop+0.8', k='ball', m0=self.at(q['from']), m1=self.at(q['to']))
            elif do == 'gap':
                a, b = self.who(q['a'], f'line {k + 1}'), self.who(q['b'], f'line {k + 1}')
                marked += [a, b]
                self.mark(k, begin, end, k='link', a=a, b=b)
                if q.get('text'):
                    self.mark(k, begin, end, k='pill', a=a, b=b, text=q['text'], tone=tone or 'paper', size=60)
            elif do == 'space':
                self.mark(k, begin, end, k='space', who=self.who(q['who'], f'line {k + 1}'), m0=self.at(q['at']), r=min(7, max(3, q.get('r', 5))))
            elif do == 'tag':
                w = self.who(q['who'], f'line {k + 1}')
                self.mark(k, begin, end, k='pill', who=w, text=q['text'], tone=tone or 'paper', size=52)
            elif do == 'arrow':
                w = q['who'] if q['who'] == 'ball' else self.who(q['who'], f'line {k + 1}')
                m0, m1 = self.at(q['from']), self.at(q['to'])
                if w != 'ball':
                    marked.append(w)
                    self.mark(k, start, end, k='ring', who=w)
                self.mark(k, begin, end, k='arrow', who=w, m0=m0, m1=m1, grow=.45 if w == 'ball' else .7, **({'tone': tone} if tone else {}))
                if q.get('text'):
                    self.mark(k, begin, end, k='pill', who=self.passer(m0) if w == 'ball' else w, text=q['text'], tone=tone or ('paper' if w == 'ball' else 'peach'), size=52)
        few = list(dict.fromkeys(marked))
        if 1 <= len(few) <= 4 and not last:
            self.mark(k, start, end if k != self.eve else 'drop-0.4', k='focus', ids=few, dim=.45)

    def passer(self, m):
        b = direct.at(self.scene['ball'], self.scene, m)[:2]
        return min((p['id'] for p in self.scene['players'] if p['team'] == 'att'), key=lambda i: np.hypot(*(direct.at(self.by[i]['p'], self.scene, m)[:2] - b)))

    def name(self, w):
        p = self.by[w]
        return p['name'] if self.st.get('names') else ('Goalkeeper' if p['gk'] else f'No. {p["n"]}')

    def join(self):
        """The same mark in two lines after each other is one mark that stays, so it does not blink."""
        out, loose = [], ('from', 'to', 'line', 'line_set', 'm1')
        for s in self.show:
            same = next((o for o in reversed(out) if o['line'] == s['line'] - 1 and s['k'] not in ('focus', 'arrow') and s['line'] not in self.fresh
                         and {k: v for k, v in o.items() if k not in loose} == {k: v for k, v in s.items() if k not in loose}), None)
            if same and s['from'].startswith(f'{s["line"] + 1}:start'):
                same.update(to=s['to'], line=s['line'], line_set=same['line_set'] | s['line_set'], **({'m1': max(same['m1'], s['m1'])} if 'm1' in s else {}))
            elif not any({k: v for k, v in o.items() if k != 'to'} == {k: v for k, v in s.items() if k != 'to'} for o in out):
                out.append(s)
        self.show = out

    # ---- camera
    def points(self, k, m, ahead=.35):
        """What must be seen around moment m of line k: marked players and the ball if the line shows it."""
        self.use(k)
        ids = [w for s in self.show if s['line_set'] & {k} and s['k'] != 'focus' for w in (s.get('who'), s.get('a'), s.get('b')) if w]
        if self.with_ball(k):
            ids.append('ball')
        out, who = [], list(dict.fromkeys(ids)) or ['ball']
        for w in who:
            track = self.scene['ball'] if w == 'ball' else self.by[w]['p']
            out += [direct.at(track, self.scene, min(self.last, m + d))[:2] for d in (0, ahead)]
        for s in self.show:
            if s['line_set'] & {k} and s['k'] == 'space':
                c = direct.at(self.by[s['who']]['p'], self.scene, s['m0'])[:2]
                out += [c + (s['r'], 0), c - (s['r'], 0)]
            if s['line_set'] & {k} and s['k'] == 'arrow':
                track = self.scene['ball'] if s['who'] == 'ball' else self.by[s['who']]['p']
                out += [direct.at(track, self.scene, x)[:2] for x in np.linspace(s['m0'], s['m1'], 5)]
        return who, np.array(out)

    def with_ball(self, k):
        return self.lines[k].get('ball', True) and k != self.n - 1 and not (k == 0 and self.hook)

    @classmethod
    def fit(cls, pts, least=40, most=130, side=0.0, flat=None, safe=None, aim=None):
        """The nearest camera that has all points in the safe part of the picture."""
        (l, r, t, b), aim = safe or cls.safe, aim or cls.aim
        a = np.radians(side)
        right, ahead = np.array([np.cos(a), -np.sin(a)]), np.array([np.sin(a), np.cos(a)])
        look = (pts.min(0) + pts.max(0)) / 2
        for D in np.arange(least, most, 2.0):
            el = flat or float(np.interp(D, [36, 50, 70, 100, 130], [38, 39, 45, 54, 57]))
            for _ in range(5):
                q = np.array([direct.project((look[0], look[1], D, el, side), *p, view=cls.view) for p in pts])
                off = np.array([(q[:, 0].min() + q[:, 0].max()) / 2 - aim[0], (q[:, 1].min() + q[:, 1].max()) / 2 - aim[1]])
                look = look + (off[0] * right + off[1] / np.sin(np.radians(el)) * ahead) * D / 2020
            if q[:, 0].min() >= l and q[:, 0].max() <= r and q[:, 1].min() >= t and q[:, 1].max() <= b:
                break
        return look, float(D), el

    def film(self, tl):
        """Camera keys at the start and the end of every line, following the people the line is about."""
        t = np.arange(int(tl['dur'] * FPS)) / FPS
        before = None
        for shot in self.shots:
            wide = shot['lines'] == [self.n - 1]
            keys = []
            for k in shot['lines']:
                if k >= self.g and not wide:         # the goal itself: stand in front of it and stay
                    continue
                a, b = self.at(self.lines[k]['from']), self.at(self.lines[k]['to'])
                spots = [(f'{k + 1}:start', a), (f'{k + 1}:end', b)]
                if b - a > 3.2 and not wide:
                    spots.insert(1, (self.half(k), (a + b) / 2))
                for when, m in spots:
                    who, pts = self.points(k, m)
                    side = float(np.clip(-pts[:, 0].mean() * .18, -5, 5)) if not wide else 0.0
                    look, D, el = self.fit(pts, least=50 if wide else 40, most=170 if wide else 130, side=side)      # the last picture may have to show the whole way from one box to the other
                    if before and abs(D - before) < 5 and not wide:       # small zooms only make the picture nervous
                        D = max(D, before)
                    before = D
                    follow = [w for w in who if w != 'ball'][:3] or ['ball']
                    here = np.mean([direct.at(self.scene['ball'] if w == 'ball' else self.by[w]['p'], self.scene, m)[:2] for w in follow], 0)
                    on = {w: 1 for w in follow}
                    keys.append(dict(at=when, on=on, D=round(D, 1), el=round(el, 1), az=round(side, 1), du=round(float(look[0] - here[0]), 2), dw=round(float(look[1] - here[1]), 2)) if not wide else [when, round(float(look[0]), 2), round(float(look[1]), 2), round(D, 1), round(el, 1), 0.0])
            if wide:
                keys = [keys[-1][:], keys[-1][:]]
                keys[0][0], keys[1][0], keys[1][3] = shot['from'], 'end', round(keys[1][3] * .96, 1)
            else:
                keys[0] = dict(keys[0], at=shot['from'])
                if shot['lines'][-1] >= self.g:      # from the last touch on: the goal
                    pts, side, near = self.finale()
                    look, D, el = self.fit(pts, least=38 if near is not None else 44, most=90 if near is not None else 110, side=side, flat=32 if near else None)
                    keys += [[f'drop-{.45:.2f}', *np.round(look, 2).tolist(), round(D, 1), round(el, 1), round(side, 1)], [f'{self.n}:start-0.17', *np.round(look, 2).tolist(), round(D * 1.04, 1), round(el, 1), round(side, 1)]]
            shot['cam'] = keys

    def finale(self):
        """What the camera shows from the last touch on: the points, the side it looks from, and whether the shot comes from near the goal (None without a goal)."""
        t0, t1 = self.at(self.touch), self.at(self.peak)
        s, x = direct.at(self.scene['ball'], self.scene, t0)[:2], direct.at(self.scene['ball'], self.scene, t1)[:2]
        if self.peak == 'goal':
            who = next((a['who'] for a in reversed(self.acts) if a['m'] <= t0 + .1), None)
            return np.array([s, (x[0], 0), (x[0] + 3, 0), (x[0] - 3, 0), direct.at(self.by[who]['p'], self.scene, t1)[:2] if who else s]), float(np.clip(s[0] * .4, -8, 8)), bool(s[1] < 20)
        there = {p['id']: direct.at(p['p'], self.scene, t1)[:2] for p in self.scene['players']}          # he who gets it, he who gave it, and the two opponents who are nearest
        order = sorted(there, key=lambda i: np.hypot(*(there[i] - x)))
        others = [there[i] for i in order[1:] if self.by[i]['team'] != self.by[order[0]]['team']][:2]
        pts = np.array([s, x, there[order[0]], *others])
        return pts, float(np.clip(-pts[:, 0].mean() * .18, -5, 5)), None

    def half(self, k):
        w = words(self.lines[k])
        seen = [x for x in w[:len(w) // 2 + 1] if x]
        mid = seen[-1]
        return f'{k + 1}:{mid}' if w.index(mid) >= len(w) // 3 else f'{k + 1}:start+0.8'

    # ---- places for names and numbers
    def boxes(self, s, cam, m, dx, dy, below=False):
        """(left, top, right, bottom) of a name or pill, with the same sums as Board.tsx."""
        pos = lambda w, x=m: direct.project(cam, *direct.at(self.scene['ball'] if w == 'ball' else self.by[w]['p'], self.scene, x)[:2], view=self.view)
        size = s.get('size', 42)
        if s['k'] == 'label':
            x, y, k = pos(s['who'])
            y = y + direct.big(k) * 1.25 if below else y - direct.big(k) * 3.3
        else:
            a = pos(s.get('a') or s['who'])
            b = pos(s['b']) if s.get('b') else a
            x, y = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        w, h = len(s['text']) * size * .55 + size * 1.1, size * 1.5
        raw = (x + dx, y + dy)
        l, r, top, low = self.pill
        px, py = min(max(raw[0], w / 2 + l), r - w / 2), min(max(raw[1], top), low)
        return (px - w / 2, py - h / 2, px + w / 2, py + h / 2), abs(px - raw[0]) + abs(py - raw[1])

    def lay_out(self, props):
        """Every text looks for the free place nearest to its player."""
        t_of = lambda s: [min(s['from'] + f * (min(s['to'], props['dur']) - s['from']), props['dur'] - .06) for f in (.12, .37, .63, .88)]
        over = lambda a, b, pad=8: max(0, min(a[2], b[2]) - max(a[0], b[0]) + pad) * max(0, min(a[3], b[3]) - max(a[1], b[1]) + pad)
        placed, texts = [], [(s, q) for s, q in zip(self.show, props['show']) if s['k'] in ('label', 'pill')]
        texts.sort(key=lambda x: (x[0]['k'] != 'label', x[0]['line']))
        for s, q in texts:
            best = None
            self.use(s['line'])
            ts = t_of(q)
            frames = [(t, props['cam'][int(t * FPS)], props['match'][int(t * FPS)]) for t in ts]
            size = s.get('size', 42)
            half = (len(s['text']) * size * .55 + size * 1.1) / 2
            if s['k'] == 'label':
                options = [(0, 0, False), (half * .7, 0, False), (-half * .7, 0, False), (0, 0, True), (half * .7, 0, True), (-half * .7, 0, True), (0, -56, False), (half + 40, 90, False), (-half - 40, 90, False)]
            else:
                far = half + 70
                options = [(dx, dy, False) for dx, dy in itertools.product((0, far, -far, far * .6, -far * .6), (-235, 92, -60, 30, 140, -300, 190))] if not s.get('b') else \
                          [(dx, dy, False) for dx, dy in itertools.product((0, half + 50, -half - 50), (66, -66, 110, -140, 150))]
            for dx, dy, below in options:
                cost = .12 * (abs(dx) + abs(dy)) + (18 if below else 0)
                for t, cam, m in frames:
                    box, moved = self.boxes(s, cam, m, dx, dy, below)
                    cost += moved * 6
                    for o, oq, odx, ody, obelow in placed:
                        if oq['from'] - .1 < t < oq['to'] + .1 and self.same(o, s):
                            cost += over(box, self.boxes(o, cam, m, odx, ody, obelow)[0], 14) * .5
                    for p in self.scene['players']:
                        x, y, k = direct.project(cam, *direct.at(p['p'], self.scene, m)[:2], view=self.view)
                        k = direct.big(k)
                        body = (x - .55 * k, y - 2.6 * k, x + .55 * k, y + .2 * k)
                        loud = p['id'] in {w for z in self.show if z['k'] == 'ring' and z['line'] == s['line'] for w in (z.get('who'),)}
                        cost += over(box, body, 0) * (.05 if loud else .004)
                    b = direct.at(self.scene['ball'], self.scene, m)
                    x, y, k = direct.project(cam, b[0], b[1], b[2], view=self.view)
                    cost += over(box, (x - 22, y - 22, x + 22, y + 22), 6) * .25
                    if any(z['k'] == 'meter' and o['from'] <= t < o['to'] for z, o in zip(self.show, props['show'])):
                        cost += over(box, (150, 1360, 950, 1470), 10) * .5
                    cost += sum(over(box, x, 0) for x in self.busy) * .5       # captions, his face, the score
                    if s['line'] == self.n - 1 and self.view is direct.TALL:
                        cost += over(box, (190, 1392, 890, 1480), 10) * .5     # the closing text
                if best is None or cost < best[0]:
                    best = (cost, dx, dy, below)
            _, dx, dy, below = best
            for k, v in (('dx', round(dx)), ('dy', round(dy))):
                if v:
                    s[k] = v
            if below:
                s['below'] = True
            placed.append((s, q, dx, dy, below))
        self.crowded = [s['text'] for (s, q) in texts for (o, oq) in texts if s is not o and self.same(o, s) and max(q['from'], oq['from']) + .3 < min(q['to'], oq['to']) and self.use(s['line']) is None
                        for t in [(max(q['from'], oq['from']) + min(q['to'], oq['to'])) / 2] for cam, m in [(props['cam'][int(min(t, props['dur'] - .06) * FPS)], props['match'][int(min(t, props['dur'] - .06) * FPS)])]
                        if over(self.boxes(s, cam, m, s.get('dx', 0), s.get('dy', 0), s.get('below', False))[0], self.boxes(o, cam, m, o.get('dx', 0), o.get('dy', 0), o.get('below', False))[0], -6) > 400]

    def same(self, a, b):
        """Do two marks belong to the same move?"""
        return True

    # ---- all together
    def pack(self, head):
        self.check()
        self.plan()
        for k in range(self.n):
            self.mark_line(k)
        self.join()
        out = dict(head, lines=[{k: x[k] for k in ('text', 'say') if x.get(k)} for x in self.lines], moments={}, scene=self.scene, acts=self.acts,
                   drop=dict(before=self.g, m=self.at(self.peak), after=.4, hold=self.hold(), goal=self.peak == 'goal'), cta=dict(text='Follow for the next ' + dict(match='goal', topic='idea').get(head.get('kind'), 'play'), **{'from': 'end-1.6'}))
        tl = speak.pretend(out)
        self.film(tl)
        clean = lambda rows, drop: [{k: v for k, v in r.items() if k not in drop} for r in rows]
        out['shots'] = clean(self.shots, ('lines',))
        out['show'] = clean(self.show, ('line', 'line_set'))
        self.lay_out(direct.props(out, tl)[0])
        out['show'] = clean(self.show, ('line', 'line_set'))
        return out

    @property
    def jumps(self):
        """Does the picture cut after line 1?"""
        a, b = self.lines[0], self.lines[1]
        self.use(0)
        return self.n > 1 and abs(self.at(b['from']) - self.at(a['to'])) > .35

    def looks_back(self, k):
        """A line that shows a part of the move again."""
        return k == self.n - 1

    def trim(self, pack):
        """A line that looks back may ask for more of the move than its words have time for. Then it starts a little later. True when a line changed."""
        done = set()
        for v, a, _ in speeds(pack, speak.pretend(pack)):
            k = int(a.split(':')[0]) - 1 if ':' in a else 0
            if v <= FASTEST or k in done or not (self.looks_back(k) or (k == 0 and self.jumps)):
                continue
            self.use(k)
            x = self.lines[k]
            end = self.at(x['to'])
            x['from'] = round(end - (end - self.at(x['from'])) * (FASTEST - .1) / v, 3)
            x['sync'] = [s for s in x.get('sync', []) if self.at(s[1]) >= x['from']]
            done.add(k)
        return bool(done)

    def soften(self, pack):
        """From the third answer on: a mark that does not fit goes, and the story stays. True when something went."""
        if self.st.get('round', 0) < 2:
            return False
        less = False
        for rate in (.88, 1.0, 1.15):
            tl = speak.pretend(pack, rate)
            for n, who in gone(tl, direct.props(pack, tl)[1]).items():
                for x in self.lines[max(0, n - 2):n + 1]:                                                # a mark that stays belongs to the line before too
                    keep = []
                    for q in x.get('marks', []):
                        if q['do'] in ('star', 'rival'):
                            q = dict(q, who=' '.join(w for w in re.split(r'[\s,]+', q['who'].strip()) if w not in who))
                        if (q.get('who') or 'ball') in who or q.get('a') in who or q.get('b') in who or q.get('who') == '':
                            continue
                        keep.append(q)
                    less |= keep != x.get('marks', [])
                    x['marks'] = keep
        for x in self.lines if not less else ():
            keep = [q for q in x.get('marks', []) if not (q['do'] in ('tag', 'gap', 'arrow') and q.get('text') in self.crowded)]
            less |= len(keep) != len(x.get('marks', []))
            x['marks'] = keep
        for x in self.lines if not less else ():     # names that lie on each other: the first one stays
            named = [q for q in x.get('marks', []) if q['do'] in ('star', 'rival') and not q.get('quiet') and q['who'] in self.by and (q.get('text') or self.name(q['who'])) in self.crowded]
            for q in named[1:]:
                q['quiet'] = less = True
        return less

    def hold(self):
        """Silence before the goal: long enough to see the last touch."""
        a, b = self.at(self.lines[self.g - 1]['to']), self.at(self.touch)
        return round(min(1.5, max(.55, min(b - a, 1.0) * .8 + min(self.at(self.peak) - b, .8))), 2)


def speeds(pack, tl):
    """How fast the move plays at every word it is tied to: [(times real life, from this word, to that word)]."""
    begins = [when(tl, x['from']) for x in pack['shots']] + [tl['dur']]
    out = []
    for x, b in zip(pack['shots'], begins[1:]):
        ks = [(when(tl, e, b), m, e) for e, m in x['play']]
        out += [((q[1] - p[1]) / max(q[0] - p[0], .04), p[2], q[2]) for p, q in zip(ks, ks[1:])]
    return out


def too_fast(pack, tl):
    return [f'between "{a}" and "{b}" the move would play {v:.1f} times faster than real life (at most {FASTEST}). Show a shorter part there, or say more words' for v, a, b in speeds(pack, tl) if v > FASTEST]


def gone(tl, info):
    """{number of the line: marked players who do not fit into its picture}"""
    rows = {}
    for _, who, t, _, _ in info['out_of_picture']:
        n = max((w['scene'] for w in tl['words'] if w['start'] <= t), default=0) + 1
        rows.setdefault(n, []).append(who)
    return rows


def outside(tl, info):
    """The same for the writer, so that he knows what to change."""
    return [f'line {n}: {", ".join(dict.fromkeys(who))} would be outside the picture. Mark only people who are near each other there, or show a shorter part of the move' for n, who in sorted(gone(tl, info).items())]


def audit(pack, seconds=(20, 40)):
    """Problems that a viewer would notice, tried at three reading speeds."""
    out = []
    for rate in (.88, 1.0, 1.15):
        try:
            tl = speak.pretend(pack, rate)
            props, info = direct.props(pack, tl)
        except ValueError as e:
            out.append(f'at reading speed {rate}: {e}')
            continue
        if rate == 1.0:
            out += too_fast(pack, tl)
        out += outside(tl, info)
        if not seconds[0] < tl['dur'] < seconds[1]:
            out.append(f'the episode is {tl["dur"]:.0f} seconds; it should be {seconds[0] + 4} to {seconds[1] - 4}')
    return list(dict.fromkeys(out))


def make(story, scene, moments, acts, head, room=(6, 9), seconds=(20, 40)):
    """The episode file, or Bad with what the writer has to change."""
    story = json.loads(json.dumps(story))
    for _ in range(4):
        s = Stage(story, scene, moments, acts, room)
        pack = s.pack(head)
        if not s.trim(pack) and not s.soften(pack):
            break
    bad = audit(pack, seconds) + ([f'texts lie on top of each other: {sorted(set(s.crowded))}. Use fewer or shorter texts there'] if s.crowded else [])
    if bad:
        raise Bad('; '.join(bad))
    return pack
