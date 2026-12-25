#!/usr/bin/env python3
"""Builds library/goals.json.gz: real goals from the open data, ready to become position plays (everybody's position, the moments, the measured facts).
Only a developer runs this, once. The factory on the Mac just reads the files.

  python3 tools/plays/library.py <goals.json>     goals.json: list of {mid, team, touches:[[number, first frame, last frame, end, one_touch, header]], runs:[[number, kind, f0, f1]], first, last}
"""
import gzip
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, '..'), os.path.join(HERE, '..', 'auto')]
import facts
import tracks
from common import ROOT

LIBRARY = os.path.join(ROOT, 'library')


def finish(scene, shot):
    """The ball after the last touch goes into the net. Returns (moment it crosses the line, was that tracked?)."""
    ball, k = scene['ball'], scene['fps']
    a = round(shot * k)
    b = next((i for i in range(a + 2, min(len(ball), a + round(2.6 * k))) if ball[i][1] < .35 and abs(ball[i][0]) < 3.75), None)
    seen = b is not None and np.hypot(ball[b][0] - ball[b - 1][0], ball[b][1] - ball[b - 1][1]) * k > 5
    if not seen:                                     # the tracking lost the ball near the goal: a straight shot to where it was going
        s, n = np.array(ball[a][:2]), np.array(ball[min(len(ball) - 1, a + 4)][:2])
        d = n - s
        u = s[0] + d[0] / d[1] * -s[1] if d[1] < -.4 else (2.4 if s[0] < 0 else -2.4)
        b = a + max(4, round(np.hypot(*s) / 21 * k))
        u = float(np.clip(u, -3.1, 3.1))
        z0 = ball[a][2]
        while len(ball) <= b + round(1.6 * k):
            ball.append(list(ball[-1]))
            for p in scene['players']:
                p['p'].append(list(p['p'][-1])), p['d'].append(p['d'][-1])
        for i in range(a, b + 1):
            f = (i - a) / (b - a)
            ball[i] = [round(float(s[0] + (u - s[0]) * f), 2), round(float(s[1] * (1 - f)), 2), round(z0 + (.7 - z0) * f, 2)]
    last = ball[b]
    for i in range(b + 1, len(ball)):
        f = 1 - 2.718 ** (-(i - b) / k * 6)
        ball[i] = [round(max(-3.3, min(3.3, last[0])), 2), round(last[1] * (1 - f) - 1.3 * f, 2), round(last[2] * (1 - f) + .1 * f, 2)]
    return b / k, seen


def build(g):
    scene, info = tracks.window(g['mid'], g['first'], g['last'], g['team'])
    sec = lambda frame: round(max(0, (frame - g['first']) / 10), 2)
    touches = [(f'a{t[0]}', sec(t[1]), sec(t[2]), t[3], t[4], t[5]) for t in g['touches'] if t[2] > g['first']]
    ids = {p['id'] for p in scene['players']}
    if any(t[0] not in ids for t in touches):
        raise ValueError('a player of the move is not in the tracking')
    seen = min(p['seen'] for p in scene['players'] if p['id'] in {t[0] for t in touches})
    moments = dict(start=0.0)
    for i, t in enumerate(touches, 1):
        moments[f'r{i}'] = t[1]                      # he gets the ball
        if t[3] == 'pass':
            moments[f'p{i}'] = t[2]                  # his pass leaves
    moments['shot'] = touches[-1][2]
    moments['goal'], tracked = finish(scene, moments['shot'])
    moments['goal'] = round(moments['goal'], 2)
    acts = [dict(k='head' if t[5] else 'kick', who=t[0], m=t[2]) for t in touches if t[3] in ('pass', 'shot')]
    runs = [(f'a{r[0]}', r[1], sec(r[2]), sec(r[3])) for r in g['runs'] if f'a{r[0]}' in ids and r[3] > g['first']]
    text = facts.report(scene, touches, runs, moments)
    for p in scene['players']:
        p.pop('seen')
    roles = {p['id']: p.pop('role') for p in scene['players']}
    return dict(id=f'g{g["mid"]}-{g["touches"][-1][2]}', info=info, roles=roles, scene=scene, moments=moments, acts=acts, facts=text, quality=dict(seen=seen, goal_tracked=bool(tracked)), score=g['score'])


if __name__ == '__main__':
    os.makedirs(LIBRARY, exist_ok=True)
    with open(sys.argv[1]) as f:
        goals = json.load(f)
    out = {}
    for g in goals:
        try:
            d = build(g)
        except (ValueError, StopIteration, IndexError) as e:
            print('skipped', g['mid'], g['first'], type(e).__name__, e)
            continue
        if len(d['acts']) >= 2:                      # one touch from a corner teaches little
            out[d['id']] = d
    with gzip.open(os.path.join(LIBRARY, 'goals.json.gz'), 'wt', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, separators=(',', ':'))
    print(len(out), 'goals')
