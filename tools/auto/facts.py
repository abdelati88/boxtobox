"""Measures a tracked attack: who runs, how far, how fast, who is close, who is left free. A script may use only what is measured here."""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'plays'))
from tracks import Facts

SAY = {'overlap': 'overlap (outside the man with the ball)', 'underlap': 'underlap (inside the man with the ball)', 'behind': 'run behind the defence', 'cross_receiver': 'run into the box for the cross',
       'run_ahead_of_the_ball': 'run ahead of the ball', 'support': 'supporting run', 'coming_short': 'comes short', 'dropping_off': 'drops off', 'pulling_wide': 'pulls wide', 'pulling_half_space': 'pulls into the half space'}


def place(u, w):
    side = 'left wing' if u < -20 else 'left half space' if u < -8 else 'centre' if u <= 8 else 'right half space' if u <= 20 else 'right wing'
    return f'{side}, {w:.0f} m from goal' + (' (in the box)' if w < 16.5 and abs(u) < 20.2 else '')


def close(f, who, m):
    d = f.nearest(who, m)
    return f'nearest defender {d[0]:.1f} m (d{d[2]})'


def goal_side(f, m):
    """Defenders (without the keeper) between the ball and the goal, as words."""
    w = f.at('ball', m)[1]
    ids = [p['id'] for p in f.s['players'] if p['team'] == 'def' and not p['gk'] and f.at(p['id'], m)[1] < w - .5]
    return f'{len(ids)} defenders between the ball and the goal' + (f' ({", ".join(ids)})' if 0 < len(ids) < 9 else '')


def report(scene, touches, runs, moments):
    """touches: [(who, m_first, m_last, how it ends, one_touch, header)], runs: [(who, kind, m0, m1)]. Returns readable lines, each with a number that a script may quote."""
    f, out = Facts(scene), []
    say = out.append
    first, last = touches[0], touches[-1]
    say(f'The attack: {len([t for t in touches if t[3] == "pass"])} passes, {last[2] - first[1]:.1f} seconds from the first touch to the shot, {len({t[0] for t in touches})} players touch the ball.')
    for i, (who, a, b, end, one, head) in enumerate(touches, 1):
        u, w = f.at(who, a)
        text = f'touch {i}: {who} at {place(u, w)}, {close(f, who, a)}, {goal_side(f, a)}'
        if one:
            text += ', first time' + (' with his head' if head else '')
        elif b - a > .6:
            text += f', keeps the ball {b - a:.1f} s' + (f' and carries it {f.run(who, a, b):.0f} m' if f.run(who, a, b) > 4 else '')
        if end == 'pass' and i < len(touches):
            to = touches[i]
            text += f'. Pass p{i} to {to[0]}: {np.hypot(*(f.at(to[0], to[1]) - f.at(who, b))):.0f} m; at that moment {to[0]} has {close(f, to[0], b)}'
        elif end == 'shot':
            keeper = next((p['id'] for p in scene['players'] if p['team'] == 'def' and p['gk']), None)
            text += f'. SHOT from {np.hypot(*f.at("ball", b)):.0f} m, {close(f, who, b)}' + (f', keeper {f.at(keeper, b)[1]:.0f} m off his line' if keeper else '')
        say(text)
    for who, kind, a, b in runs:
        if b - a < .8 or f.run(who, a, b) < 7:
            continue
        d = [f.nearest(who, m)[0] for m in np.linspace(a, b, 9)]
        say(f'run: {who} {SAY.get(kind, kind)}, from m={a:.1f} to m={b:.1f}: {f.run(who, a, b):.0f} m in {b - a:.1f} s, top speed {f.top_speed(who, a, b):.0f} km/h; nearest defender {d[0]:.1f} m at the start, {d[-1]:.1f} m at the end (closest {min(d):.1f}); from {place(*f.at(who, a))} to {place(*f.at(who, b))}')
    scorer, t0 = last[0], max(scene['t0'], moments['shot'] - 7)
    say(f'the scorer {scorer} in the last {moments["shot"] - t0:.0f} s before the shot: {f.run(scorer, t0, moments["shot"]):.0f} m, top speed {f.top_speed(scorer, t0, moments["shot"]):.0f} km/h')
    return out
