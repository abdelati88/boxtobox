"""Real player positions for the position plays, from SkillCorner Open Data (MIT licence, credit required).

window(match, first frame, last frame, team) returns the scene the board can draw:
u = metres to the right of the middle of the pitch, w = metres from the goal that `team` attacks.
"""
import json
import os
import subprocess

import numpy as np
from scipy.interpolate import CubicSpline
from scipy.ndimage import gaussian_filter1d

CACHE = os.path.expanduser(os.environ.get('B2B_TRACKS', '~/.cache/box-to-box-tracks'))
SOURCE = 'https://media.githubusercontent.com/media/SkillCorner/opendata/master/data/matches/{0}/{0}_{1}'
CREDIT = 'Real tracking data: SkillCorner Open Data'
FPS = 15


def _match(mid):
    path = os.path.join(CACHE, f'{mid}_match.json')
    if not os.path.exists(path):
        os.makedirs(CACHE, exist_ok=True)
        url = 'https://raw.githubusercontent.com/SkillCorner/opendata/master/data/matches/{0}/{0}_match.json'.format(mid)
        subprocess.run(['curl', '-sSf', '-m', '60', '-o', path, url], check=True)
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def _frames(mid, a, b):
    path = os.path.join(CACHE, f'{mid}_{a}_{b}.json')
    if not os.path.exists(path):
        os.makedirs(CACHE, exist_ok=True)
        p = subprocess.Popen(['curl', '-s', '-m', '600', SOURCE.format(mid, 'tracking_extrapolated.jsonl')], stdout=subprocess.PIPE)
        rows = []
        for line in p.stdout:
            k = int(line[10:line.index(b',')])
            if k > b:
                break
            if k >= a:
                rows.append(json.loads(line))
        p.kill()
        with open(path, 'w') as f:
            json.dump(rows, f)
    with open(path) as f:
        return json.load(f)


def window(mid, a, b, team):
    """team: a word from the attacking team's name."""
    info, rows = _match(mid), _frames(mid, a, b)
    sides = {info[k]['id']: info[k]['short_name'] for k in ('home_team', 'away_team')}
    att = next(i for i, n in sides.items() if team.lower() in n.lower())
    side = info['home_team_side'][rows[0]['period'] - 1]
    right = (side == 'left_to_right') == (att == info['home_team']['id'])          # does the attacking team play towards +x?
    s = -1 if right else 1
    kx, ky = 105 / info['pitch_length'], 68 / info['pitch_width']
    uw = lambda x, y: (s * y * ky, 52.5 + s * x * kx)
    t = np.array([(r['frame'] - a) / 10 for r in rows])
    out = np.arange(0, t[-1] + 1e-6, 1 / FPS)

    def smooth(xy, soft):
        v = np.array(xy, float)
        ok = ~np.isnan(v[:, 0])
        v = np.stack([np.interp(t, t[ok], v[ok, c]) for c in range(v.shape[1])], 1)
        v = np.stack([gaussian_filter1d(v[:, c], soft, mode='nearest') for c in range(v.shape[1])], 1)
        return CubicSpline(t, v)(out)

    people = {p['id']: p for p in info['players']}
    players = []
    for i in [p['player_id'] for p in rows[len(rows) // 2]['player_data']]:
        got = [next((q for q in r['player_data'] if q['player_id'] == i), None) for r in rows]
        xy = smooth([uw(q['x'], q['y']) if q else (np.nan, np.nan) for q in got], 1.1)
        d = np.r_[0, np.hypot(*np.diff(xy, axis=0).T)].cumsum()
        f = people[i]
        players.append(dict(id=('a' if f['team_id'] == att else 'd') + str(f['number']), n=str(f['number']), name=f['short_name'].split()[-1], role=f['player_role']['acronym'], team='att' if f['team_id'] == att else 'def', gk=f['player_role']['acronym'] == 'GK',
                            seen=round(sum(bool(q and q['is_detected']) for q in got) / len(got), 2), p=np.round(xy, 2).tolist(), d=np.round(d, 2).tolist()))
    ball = smooth([(*uw(r['ball_data']['x'], r['ball_data']['y']), min(6, max(0, r['ball_data']['z'] or 0))) if r['ball_data']['x'] is not None else (np.nan,) * 3 for r in rows], .7)
    ball[:, 2] = np.clip(ball[:, 2], 0, 6)
    return dict(t0=0.0, fps=FPS, players=players, ball=np.round(ball, 2).tolist()), dict(match=mid, home=info['home_team']['short_name'], away=info['away_team']['short_name'], attacking=sides[att], date=info['date_time'][:10], clock=rows[0]['timestamp'], first=a)


class Facts:
    """Measures the claims a script makes, so no number in an episode is a guess."""

    def __init__(self, scene):
        self.s, self.by = scene, {p['id']: p for p in scene['players']}

    def at(self, who, m):
        a = np.asarray(self.s['ball'] if who == 'ball' else self.by[who]['p'], float)
        x = np.clip((m - self.s['t0']) * self.s['fps'], 0, len(a) - 1)
        return np.array([np.interp(x, np.arange(len(a)), a[:, c]) for c in range(2)])

    def gap(self, a, b, m):
        return float(np.hypot(*(self.at(a, m) - self.at(b, m))))

    def run(self, who, m0, m1):
        d, k = np.asarray(self.by[who]['d']), self.s['fps']
        return float(np.interp(m1 * k, np.arange(len(d)), d) - np.interp(m0 * k, np.arange(len(d)), d))

    def top_speed(self, who, m0, m1, over=.5):
        return max(self.run(who, m, m + over) / over * 3.6 for m in np.arange(m0, m1 - over + .01, .1))

    def nearest(self, who, m, team='def', keeper=False):
        q = [(self.gap(who, p['id'], m), p['name'], p['n']) for p in self.s['players'] if p['team'] == team and p['id'] != self.by[who]['id'] and (keeper or not p['gk'])]
        return min(q)
