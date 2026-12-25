"""The director of the long video. One part of it is a chapter about one goal (told once, then looked at again from other sides), the opening, or the end.

A line is the same as in stage.py, with three more fields:
  goal   which move of the video it shows (only the opening and the end jump between moves)
  view   "tv" from the side where the ball comes from, "top" from high above like a tactics board, "left" and "right" from a touchline
  poster big words next to his big face, instead of the board: "Nobody looks|behind him"
Until the goal, time only goes forward. After it every line may show any moment again; two lines that go on from each other stay one shot.
"""
import json
import os
import re
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, '..'), os.path.join(HERE, '..', 'plays')]
import direct
import speak
import stage
from stage import Bad

VIEWS = dict(tv=dict(side=None, flat=None, least=40), top=dict(side=0.0, flat=70, least=44), left=dict(side=-46.0, flat=29, least=36), right=dict(side=46.0, flat=29, least=36))
SAFE = dict(top=(300, 1660, 200, 840))               # seen from above everything is small, so it may use more of the picture
CARD = 2.3                                           # seconds that the number of the goal stands on the screen
SECONDS = dict(goal=(58, 112), opening=(16, 48), end=(20, 62))


class Part(stage.Stage):
    view, safe, aim = direct.WIDE, (300, 1660, 330, 830), (985, 610)
    pill = (34, 1886, 170, 846)
    busy = [(420, 905, 1500, 1080), (0, 720, 350, 1080), (0, 0, 1920, 130)]       # captions, his face, the score and the lesson

    def __init__(self, story, moves):
        self.moves, self.st, self.lines, self.n = moves, story, story['lines'], len(story['lines'])
        self.g = story.get('goal_after')             # None: a part that tells no goal of its own
        self.show, self.shots, self.fresh, self.on = [], [], set(), None
        if story.get('list'):
            self.busy = [*self.busy, (1010, 130, 1920, 900)]
        self.use(0)

    def of(self, k):
        i = self.lines[k].get('goal') or 0
        if not 0 <= i < len(self.moves):
            raise Bad(f'line {k + 1}: there is no goal {i}')
        return i

    def use(self, k):
        i = self.of(k)
        if i != self.on:
            q = self.moves[i]
            self.on, self.scene, self.m, self.acts = i, q['scene'], dict(q['moments']), q['acts']
            self.by = {p['id']: p for p in self.scene['players']}
            self.last = self.scene['t0'] + (len(self.scene['ball']) - 1) / self.scene['fps']

    def same(self, a, b):
        return self.of(a['line']) == self.of(b['line'])

    def seen(self, k):
        return self.lines[k].get('view') or 'tv'

    def free(self, k):
        """A line that may show any moment."""
        return self.g is None or k > self.g

    looks_back = free

    def check(self):
        self.mend()
        g, n = self.g, self.n
        if g is not None and not (6 <= g <= 13 and 4 <= n - 1 - g <= 11):
            raise Bad(f'a chapter has 7 to 12 lines before the {self.called}, one short line at it, and 5 to 10 lines that look at it again')
        for k, x in enumerate(self.lines):
            self.use(k)
            say, where = (x.get('say') or x['text']).split(), f'line {k + 1}'
            if len(say) != len(x['text'].split()):
                raise Bad(f'{where}: "say" needs the same number of words as "text"')
            if any(re.search(r'\d', w) for w in say):
                raise Bad(f'{where}: write numbers as words in "say", for example 67 -> sixty-seven')
            if len(say) > 17:
                raise Bad(f'{where} is too long to say in one breath ({len(say)} words, at most 17)')
            if self.seen(k) not in VIEWS:
                raise Bad(f'{where}: "view" is one of {", ".join(VIEWS)}')
            if self.at(x['to']) < self.at(x['from']) - 1e-6:
                raise Bad(f'{where}: "to" is before "from"')
            for q in x.get('marks', []):
                if q.get('do') not in stage.MARKS - {'meter'}:
                    raise Bad(f'{where}: unknown mark "{q.get("do")}"')
                if q['do'] == 'arrow' and not self.free(k):
                    raise Bad(f'{where}: arrows belong to the lines after the goal. Use "run" or "ball" here')
            if k and not self.free(k) and k != g:
                if self.at(x['from']) < self.at(self.lines[k - 1]['to']) - .05 and k > 1:
                    raise Bad(f'{where} goes back in time: it starts before line {k} ends. Before the goal only line 1 may jump')

    # ---- which moment is seen at which word
    def plan(self):
        for k, x in enumerate(self.lines):
            self.use(k)
            if k == self.g:
                shot, goal = self.at(self.touch), self.at(self.peak)
                keys, flight = self.shots[-1]['play'], min(max(goal - shot, .25), .8)
                if keys[-1][1] > shot + 1e-6:
                    raise Bad(f'line {k} must end before the last touch (moment "{self.touch}")')
                keys += [[f'drop-{flight:.2f}', shot], ['drop', goal], [f'{k + 2}:start-0.17', min(self.last, goal + 1.25)]]
                self.shots[-1]['lines'].append(k)
                continue
            old = self.shots[-1] if self.shots else None
            goes_on = old and old['lines'][-1] != self.g and old['set'] == self.of(k) and old['view'] == self.seen(k) and -.05 <= self.at(x['from']) - old['play'][-1][1] <= .35 and not x.get('poster') and not self.lines[k - 1].get('poster')
            if goes_on:
                old['play'] += self.keys(k, f'{k + 1}:start')
                old['lines'].append(k)
            else:
                begin = 'start' if k == 0 else f'{k + 1}:start-0.17'
                if old and old['lines'][-1] != self.g:
                    old['play'][-1][0] = 'next'
                self.fresh |= {k} if k else set()
                self.shots.append(dict({'from': begin}, set=self.of(k), view=self.seen(k), play=self.keys(k, begin), cam=[], lines=[k]))
        self.shots[-1]['play'][-1][0] = 'end'

    # ---- marks
    def span(self, k):
        start = ('start' if not self.card else f'start+{CARD - .1:.1f}') if k == 0 else f'{k + 1}:start{"-0.12" if k in self.fresh else "-0.05"}'
        return start, 'end+1' if k == self.n - 1 else 'drop-0.05' if k + 1 == self.g else f'{k + 2}:start{"-0.17" if k + 1 in self.fresh else "+0.15"}'

    def with_ball(self, k):
        return self.lines[k].get('ball', True)

    # ---- camera
    def frame(self, pts, view='tv', **how):
        """fit(), and then the picture moves up until there is not more stand than needed behind the goal."""
        l, r, t, b = SAFE.get(view, self.safe)
        if self.st.get('list'):                      # the list stands on the right
            r = 960
        look, D, el = self.fit(pts, safe=(l, r, t, b), aim=((l + r) / 2, 530 if view in SAFE else self.aim[1]), **how)
        cam = (look[0], look[1], D, el, how.get('side', 0.0))
        end, high = direct.project(cam, look[0], -6, view=self.view)[1], min(direct.project(cam, *p, view=self.view)[1] for p in pts)
        up = max(0.0, min(end - 230, high - 300))
        a = np.radians(how.get('side', 0.0))
        return look + up / np.sin(np.radians(el)) * D / 2020 * np.array([np.sin(a), np.cos(a)]), D, el

    def film(self, tl):
        before = None
        for shot in self.shots:
            how, keys = VIEWS[shot['view']], []
            before = None if shot['lines'][0] in self.fresh else before
            for k in shot['lines']:
                if k == self.g:
                    continue
                self.use(k)
                a, b = self.at(self.lines[k]['from']), self.at(self.lines[k]['to'])
                spots = [(f'{k + 1}:start', a), (f'{k + 1}:end', b)]
                if b - a > 3.2:
                    spots.insert(1, (self.half(k), (a + b) / 2))
                still = any(q['do'] == 'arrow' for q in self.lines[k].get('marks', []))
                all_ = np.vstack([self.points(k, m)[1] for _, m in spots]) if still else None
                for when, m in spots:
                    who, pts = self.points(k, m)
                    pts = all_ if still else pts          # arrows are read like a map: the camera does not follow anybody
                    side = how['side'] if how['side'] is not None else float(np.clip(-pts[:, 0].mean() * .18, -5, 5))
                    look, D, el = self.frame(pts, shot['view'], least=how['least'], most=215 if self.free(k) else 130, side=side, flat=how['flat'])      # a look back may show the whole pitch
                    if before and abs(D - before) < 6:                    # small zooms only make the picture nervous
                        D = max(D, before)
                    before = D
                    if when.endswith(':end') and (b - a < .3 or still):   # the move or the camera stands still: a slow step closer keeps the picture alive
                        D = D * (.97 if still else .95)
                    if still:
                        keys.append([when, round(float(look[0]), 2), round(float(look[1]), 2), round(float(D), 1), round(el, 1), round(side, 1)])
                        continue
                    follow = [w for w in who if w != 'ball'][:3] or ['ball']
                    here = np.mean([direct.at(self.scene['ball'] if w == 'ball' else self.by[w]['p'], self.scene, m)[:2] for w in follow], 0)
                    keys.append(dict(at=when, on={w: 1 for w in follow}, D=round(float(D), 1), el=round(el, 1), az=round(side, 1), du=round(float(look[0] - here[0]), 2), dw=round(float(look[1] - here[1]), 2)))
            keys[0] = dict(keys[0], at=shot['from']) if isinstance(keys[0], dict) else [shot['from'], *keys[0][1:]]
            if self.g in shot['lines']:              # from the last touch on: the goal
                self.use(self.g)
                pts, side, near = self.finale()
                look, D, el = self.frame(pts, least=36 if near is not None else 42, most=90 if near is not None else 110, side=side, flat=31 if near else None)
                keys += [['drop-0.45', *np.round(look, 2).tolist(), round(D, 1), round(el, 1), round(side, 1)], [f'{self.g + 2}:start-0.17', *np.round(look, 2).tolist(), round(D * 1.04, 1), round(el, 1), round(side, 1)]]
            shot['cam'] = keys

    # ---- all together
    def pack(self, head, card=None, note=None, tag=None, least=0):
        self.card = card
        self.check()
        self.plan()
        for k in range(self.n):
            self.mark_line(k)
        self.join()
        extra = []
        if card:
            extra.append(dict(k='card', a=card['number'], text=card['text'], sub=card['sub'], **{'from': 'start', 'to': f'start+{CARD}'}))
        if note:
            extra.append(dict(k='big', text=note, **{'from': f'{self.n}:start', 'to': 'end+1'}))
        for k, x in enumerate(self.lines):
            if x.get('poster'):
                a, b = 'start' if k == 0 else f'{k + 1}:start-0.15', 'end+1' if k == self.n - 1 else f'{k + 2}:start-0.1'
                extra.append(dict(k='poster', text=x['poster'], **{'from': a, 'to': b}))
                before = next((q for q in extra if q['k'] == 'me' and q['to'] == f'{k + 1}:start-0.1'), None)
                if before:                           # his face stays big from one of these lines to the next
                    before['to'] = b
                else:
                    extra.append(dict(k='me', **{'from': a, 'to': b}))
        if self.st.get('list'):                      # what we learned, one after the other
            items = [dict(text=x['text'], at=f'{x["line"]}:start') for x in self.st['list']]
            extra.append(dict(k='list', items=items, **{'from': items[0]['at'] + '-0.1', 'to': self.st.get('list_to', 'end+1')}))
        out = dict(head, wide=True, lines=[{k: x[k] for k in ('text', 'say') if x.get(k)} for x in self.lines], moments={}, tag=tag, pace=dict(lead=CARD - .7 if card else .35, gap=.34, least=least), sets=self.moves,
                   drop=dict(before=self.g, m=self.at(self.peak), after=.45, hold=self.hold(), goal=self.peak == 'goal') if self.g is not None and self.use(self.g) is None else None)
        tl = speak.pretend(out)
        self.film(tl)
        clean = lambda rows, drop: [{k: v for k, v in r.items() if k not in drop} for r in rows]
        out['shots'] = clean(self.shots, ('lines', 'view'))
        out['show'] = clean(self.show, ('line', 'line_set'))
        self.lay_out(direct.props(out, tl)[0])
        out['show'] = clean(self.show, ('line', 'line_set')) + extra
        return out


def audit(pack, seconds):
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
            out += stage.too_fast(pack, tl)
            if not seconds[0] < tl['dur'] < seconds[1]:
                out.append(f'this part is {tl["dur"]:.0f} seconds; it should be {seconds[0]} to {seconds[1]}. Say {"more" if tl["dur"] < seconds[0] else "less"}')
        out += stage.outside(tl, info)
    return list(dict.fromkeys(out))


def make(kind, story, moves, head, **more):
    """One part of the long video, or Bad with what the writer has to change. kind: goal, opening or end."""
    story = json.loads(json.dumps(story))
    for _ in range(4):
        s = Part(story, moves)
        pack = s.pack(dict(head, music=kind), **more)
        if not s.trim(pack) and not s.soften(pack):
            break
    bad = audit(pack, SECONDS[kind]) + ([f'texts lie on top of each other: {sorted(set(s.crowded))}. Use fewer or shorter texts there'] if s.crowded else [])
    if bad:
        raise Bad('; '.join(bad))
    return pack
