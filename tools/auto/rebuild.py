"""Draws a goal that nobody tracked, from a list of what happened. Everything here is approximate, and the video says so.

The ball follows the steps. The people who matter stand and run where the description says. Everybody else stands where real teams stand
for that ball position (shape.json, learned from 20 tracked matches), keeps a natural distance, and nobody runs faster than a footballer can.

Places are [side, out] in metres, seen by the attacking team: side = left (-34) to right (+34) of the middle of the goal, out = distance from the goal line.
Step i is one player's action. Moment s<i> = the ball reaches him (or he starts), e<i> = he lets it go. Then: shot, goal.
"""
import json
import os
import sys

import numpy as np
from scipy.interpolate import RegularGridInterpolator
from scipy.ndimage import gaussian_filter1d

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from stage import Bad

FPS, HZ = 15, 60                                     # stored rate, working rate
TOP = 8.9                                            # metres a second: a fast player at full speed
# what a player can do with the ball: (speed of the ball in m/s, does it fly, height at the end)
PASS = {'pass': (15, 0, .1), 'through ball': (14.5, 0, .1), 'cutback': (15.5, 0, .1), 'low cross': (18, 0, .15), 'cross': (17.5, 1, 1.9), 'long ball': (19, 1, .3), 'chip': (13, 1, .3),
        'flick': (10, 0, .3), 'header pass': (11, 1, .6), 'corner': (18, 1, 1.9), 'free kick': (18, 1, 1.9), 'rebound': (9, 0, .2), 'throw-in': (11, 1, .8), 'tackle': (8, 0, .1)}
SHOT = {'shot': 24, 'volley': 23, 'header': 14, 'tap-in': 13, 'chip shot': 12}
CARRY = {'carry': 5.6, 'dribble': 5.0, 'sprint with the ball': 7.0}
END = {'left': -2.9, 'right': 2.9, 'middle': 0.3, 'low': .3, 'high': 2.05, 'mid': 1.1}
POS = {'4': ['LB', 'LCB', 'RCB', 'RB', 'LDM', 'RDM', 'LW', 'AM', 'RW', 'CF'], '3': ['LWB', 'LCB', 'CB', 'RCB', 'RWB', 'LDM', 'RDM', 'LF', 'RF', 'CF']}
LIKE = {'LB': ['LWB'], 'RB': ['RWB'], 'LWB': ['LB'], 'RWB': ['RB'], 'CB': ['LCB', 'RCB'], 'LCB': ['CB'], 'RCB': ['CB'], 'DM': ['LDM', 'RDM'], 'CM': ['RDM', 'LDM', 'AM'], 'LCM': ['LDM'], 'RCM': ['RDM'], 'LM': ['LW', 'LF'], 'RM': ['RW', 'RF'],
        'LW': ['LF'], 'RW': ['RF'], 'AM': ['RF', 'LF', 'LDM'], 'ST': ['CF'], 'CF': ['ST'], 'SS': ['AM', 'LF']}


class Shape:
    def __init__(self):
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'shape.json'), encoding='utf-8') as f:
            d = json.load(f)
        self.axes, self.grid = (np.array(d['w']), np.array(d['u'])), d['grid']

    def __call__(self, side, line, phase, role, ball):
        g = self.grid[f'{side}gk'] if role == 'GK' else self.grid[f'{side}{line}{phase}'][role]
        q = np.c_[np.clip(ball[:, 1], 0, 95), np.clip(ball[:, 0], -34, 34)]
        return RegularGridInterpolator(self.axes, np.array(g, float))(q)


def spot(p, what):
    try:
        u, w = float(p[0]), float(p[1])
    except (TypeError, ValueError, IndexError):
        raise Bad(f'{what}: a place is [side, out], two numbers in metres')
    if not (-34 <= u <= 34 and 0 <= w <= 105):
        raise Bad(f'{what}: {p} is outside the pitch (side -34..34, out 0..105)')
    return np.array([u, w])


class Move:
    def __init__(self, q):
        self.q, self.steps = q, q['steps']
        self.phase = 'counter' if q.get('phase') == 'counter' else 'settled'
        self.line = {'att': str(q.get('back_line_att', 4)), 'def': str(q.get('back_line_def', 4))}
        self.people = {p['id']: p for p in q['people']}
        self.slow = {}                               # extra seconds given to a step, when somebody would have to run too fast
        self.check()

    def check(self):
        if not 2 <= len(self.steps) <= 9:
            raise Bad('use 2 to 9 steps, the last one is the finish')
        if len(self.people) != len(self.q['people']) or not all(p['team'] in ('att', 'def') for p in self.people.values()):
            raise Bad('every person needs his own id and team "att" or "def"')
        for i, s in enumerate(self.steps, 1):
            who, do = s.get('who'), s.get('do')
            if who not in self.people:
                raise Bad(f'step {i}: "{who}" is not in people')
            if self.people[who]['team'] != 'att' and do not in ('tackle', 'rebound'):
                raise Bad(f'step {i}: only attackers act, except "tackle" or "rebound"')
            last = i == len(self.steps)
            if (do in SHOT) != last or not (do in SHOT or do in PASS or do in CARRY):
                raise Bad(f'step {i}: "{do}" does not fit here. The last step is one of {list(SHOT)}; the others are one of {list(PASS) + list(CARRY)}')
            spot(s.get('at'), f'step {i} "at"')
            if do in CARRY:
                spot(s.get('to'), f'step {i} "to"')
                nxt = self.steps[i]
                if nxt['who'] != who or np.hypot(*(spot(nxt['at'], f'step {i + 1}') - spot(s['to'], ''))) > 1.5:
                    raise Bad(f'step {i}: after a "{do}" the same player acts next, at the place where the run ended')
            elif not last and self.steps[i]['who'] == who:
                raise Bad(f'step {i}: {who} passes to himself. Use "carry" when he keeps the ball')
        f = self.steps[-1]
        if len(str(f.get('end', '')).split()) != 2 or not all(x in END for x in f['end'].split()):
            raise Bad('the last step needs "end", for example "left low", "right high", "middle mid" (seen by the shooter)')
        d = np.hypot(*spot(f['at'], 'finish'))
        if d > 38:
            raise Bad(f'the finish is {d:.0f} m from goal; check "at" of the last step')

    # ---- the clock and the ball
    def clock(self):
        t, self.m, legs = 1.3, {'start': 0.0}, []
        z, first = .1, spot(self.steps[0]['at'], 'step 1')
        self.lead = np.array([0, min(2.6, 104 - first[1])]) if self.steps[0]['do'] not in ('corner', 'free kick', 'throw-in', 'tackle', 'rebound') else np.zeros(2)
        legs.append((0, t, first + self.lead, first, .1, .1, 'carry'))                # he already has the ball when the picture starts
        for i, s in enumerate(self.steps, 1):
            a = spot(s['at'], f'step {i}')
            do, last = s['do'], i == len(self.steps)
            self.m[f's{i}'] = t
            extra = self.slow.get(i, 0) + float(s.get('wait', 0) or 0)
            if do in CARRY:
                b = spot(s['to'], f'step {i}')
                d = max(.5, np.hypot(*(b - a)) / CARRY[do]) + extra
                legs.append((t, t + d, a, b, .1, .1, 'carry'))
                t += d
                self.m[f'e{i}'] = t
                continue
            before = self.steps[i - 2]['do'] if i > 1 else None
            hold = extra + (0 if s.get('first_time') or do in ('flick', 'header pass', 'tap-in', 'header', 'volley', 'rebound', 'tackle') else .15 if before in CARRY else .55 if i > 1 else .4)
            if hold:
                legs.append((t, t + hold, a, a, z, .1, 'hold'))
                z = .1
            t += hold
            self.m[f'e{i}'] = t
            if last:
                side, high = s['end'].split()
                g = np.array([END[side], 0.0])
                d = max(.22, np.hypot(*(g - a)) / SHOT[do])
                legs.append((t, t + d, a, g, z, END[high], 'shot'))
                self.m['shot'], self.m['goal'] = t, t + d
                self.end = t + d + 1.7
            else:
                v, fly, up = PASS[do]
                b = spot(self.steps[i]['at'], f'step {i + 1}')
                nxt = self.steps[i]['do']
                up = {'header': 1.95, 'header pass': 1.9, 'volley': .8, 'flick': up}.get(nxt, min(up, .3)) if fly else up
                d = max(.3, np.hypot(*(b - a)) / v)
                legs.append((t, t + d, a, b, z, up, 'air' if fly else 'pass'))
                t += d
                z = up
        self.m = {k: round(float(v), 3) for k, v in self.m.items()}
        self.t = np.arange(0, self.end, 1 / HZ)
        ball = np.zeros((len(self.t), 3))
        ball[:, :2], ball[:, 2] = legs[0][2], .1
        for t0, t1, a, b, z0, z1, how in legs:
            k = (self.t >= t0) & (self.t <= t1 + 1 / HZ)
            f = np.clip((self.t[k] - t0) / (t1 - t0), 0, 1)
            run = 1 - (1 - f) ** 1.25 if how in ('pass',) else f                    # a ball on the grass slows down a little
            ball[k, :2] = a + (b - a) * run[:, None]
            lift = 4.9 * (t1 - t0) ** 2 * f * (1 - f) if how == 'air' else (.25 * np.sin(np.pi * f) if how == 'shot' else 0)
            ball[k, 2] = z0 + (z1 - z0) * f + lift
        k = self.t > self.m['goal']
        f = 1 - np.exp(-(self.t[k] - self.m['goal']) * 6)
        g = legs[-1]
        ball[k] = np.c_[np.full(k.sum(), g[3][0]), -1.3 * f, g[5] * (1 - f) + .1 * f]
        self.ball = ball

    def when(self, name, what):
        if name not in self.m:
            raise Bad(f'{what}: there is no moment "{name}". Moments: {", ".join(self.m)}')
        return self.m[name]

    # ---- people
    def anchors(self):
        """Where the described people have to be, and when: {id: [(time, place)]}."""
        out = {i: [] for i in self.people}
        for i, s in enumerate(self.steps, 1):
            a = spot(s['at'], '')
            if i == 1 and self.lead.any():
                out[s['who']].append((0.0, a + self.lead + (-.45 if a[0] < 0 else .45, .55)))
            foot = np.array([-.45 if a[0] < 0 else .45, .55])                      # he stands next to the ball, not on it
            out[s['who']].append((self.m[f's{i}'], a + foot))
            if s['do'] in CARRY:
                out[s['who']].append((self.m[f'e{i}'], spot(s['to'], '') + foot))
            elif self.m[f'e{i}'] - self.m[f's{i}'] > .1:
                out[s['who']].append((self.m[f'e{i}'], a + foot))
        for r in self.q.get('runs', []):
            if r.get('who') not in self.people:
                raise Bad(f'runs: "{r.get("who")}" is not in people')
            t0, t1 = self.when(r['start'], 'runs'), self.when(r['end'], 'runs')
            if t1 - t0 < .3:
                raise Bad(f'runs: {r["who"]} has no time to run between {r["start"]} and {r["end"]}')
            out[r['who']] += [(t0, spot(r['from'], 'run')), (t1, spot(r['to'], 'run'))]
        return out

    def guards(self, path):
        """Defenders who are described by how they stand to an attacker."""
        out = {}
        for g in self.q.get('guards', []):
            who, of = g.get('who'), g.get('of')
            if who not in self.people or of not in self.people or self.people[who]['team'] != 'def':
                raise Bad(f'guards: "{who}" must be a defender in people and "{of}" somebody in people')
            t = self.when(g['at'], 'guards')
            k = min(len(self.t) - 1, int(t * HZ))
            p, back = path[of][k], path[of][max(0, k - HZ // 2)]
            goal = np.array([0, 0]) - p
            d = {'goal side': goal, 'behind': back - p if np.hypot(*(back - p)) > .3 else -goal, 'left': np.array([-1.0, 0]), 'right': np.array([1.0, 0]), 'in front': np.array([0, -1.0])}.get(g.get('side', 'goal side'))
            if d is None:
                raise Bad('guards: "side" is one of: goal side, behind, left, right, in front')
            gap = float(np.clip(g.get('gap', 1.5), .7, 15))
            out.setdefault(who, []).append((t, p + d / max(np.hypot(*d), 1e-6) * gap))
        return out

    def slots(self):
        """Which place of the team shape every described person fills."""
        self.role = {}
        for team in ('att', 'def'):
            free = list(POS[self.line[team]])
            mine = [p for p in self.people.values() if p['team'] == team]
            for exact in (True, False):
                for p in mine:
                    if p['id'] in self.role:
                        continue
                    pos = p.get('pos', '').upper()
                    if pos == 'GK':
                        self.role[p['id']] = 'GK'
                        continue
                    want = [pos] if exact else LIKE.get(pos, []) + ['AM', 'RDM', 'LDM', 'RW', 'LW', 'CF', 'LF', 'RF', 'RB', 'LB', 'LCB', 'RCB']
                    hit = next((x for x in want if x in free), None)
                    if hit:
                        free.remove(hit)
                        self.role[p['id']] = hit
            for x in free + ([] if any(self.role.get(p['id']) == 'GK' for p in mine) else ['GK']):
                i = ('a' if team == 'att' else 'd') + '_' + x.lower()
                self.people[i] = dict(id=i, name='', number='', team=team, pos=x, extra=True)
                self.role[i] = x

    def bend(self, base, points):
        """Moves a natural path so that it goes through the given points. Between two points of a described run he goes straight."""
        if not points:
            return base
        points = sorted(points, key=lambda x: x[0])
        keep = [points[0]]
        for p in points[1:]:
            if p[0] - keep[-1][0] > .08:
                keep.append(p)
        ts, xy = np.array([p[0] for p in keep]), np.array([p[1] for p in keep])
        k = lambda t: min(len(self.t) - 1, int(round(t * HZ)))
        first, last = xy[0] - base[k(ts[0])], xy[-1] - base[k(ts[-1])]
        out = base.copy()
        for side, off, t0 in ((self.t < ts[0], first, ts[0]), (self.t > ts[-1], last, ts[-1])):     # back to his natural place at an easy pace
            f = np.clip(1 - np.abs(self.t[side] - t0) / max(1.6, np.hypot(*off) / 3.2), 0, 1)
            out[side] += np.outer(f * f * (3 - 2 * f), off)
        inside = (self.t >= ts[0]) & (self.t <= ts[-1])
        out[inside] = np.stack([np.interp(self.t[inside], ts, xy[:, c]) for c in (0, 1)], 1)
        out = gaussian_filter1d(out, HZ * .22, axis=0, mode='nearest')
        for t, q in keep:                            # rounding the corners moved him a little: put him back where he meets the ball
            out += np.outer(np.exp(-((self.t - t) / .3) ** 2), q - out[k(t)])
        return out

    def natural(self, i):
        """Where a real player of that role would be, reacting a little late and never in a hurry."""
        p, role = self.people[i], self.role[i]
        side = 'a' if p['team'] == 'att' else 'd'
        want = self.shape(side, self.line[p['team']], self.phase, role, self.ball[:, :2])
        rng = np.random.default_rng(sum(map(ord, i)))
        want = want + rng.normal(0, .7, 2) + sum(np.outer(np.sin(self.t * f + rng.uniform(0, 6)), rng.normal(0, .35, 2)) for f in (.7, 1.3)) * (role != 'GK')
        late, top = (.75, 6.4) if side == 'd' else (.95, 5.6)
        out, v = np.empty_like(want), np.zeros(2)
        out[0] = want[0]
        for k in range(1, len(want)):
            d = (want[k] - out[k - 1]) / late        # walks when it is near, runs when it is far
            n = np.hypot(*d)
            d *= min(1, top / max(n, 1e-9))
            v += np.clip(d - v, -4.5 / HZ, 4.5 / HZ)
            out[k] = out[k - 1] + v / HZ
        return out

    def keeper(self, base):
        """Off his line towards the ball; a dive to the right side, but too late."""
        out, g = base.copy(), self.m['goal']
        b = self.ball[:, :2]
        far = np.hypot(b[:, 0], b[:, 1])
        step = np.clip(far * .13, .7, 4.2)
        out[:, 0], out[:, 1] = b[:, 0] / np.maximum(far, 1) * step, np.maximum(b[:, 1] / np.maximum(far, 1) * step, .4)
        k = self.t > self.m['shot'] + .12
        f = np.clip((self.t[k] - self.m['shot'] - .12) / max(.35, g - self.m['shot']), 0, 1)
        u, came = self.ball[int(g * HZ)][0], self.ball[int(self.m['shot'] * HZ)][0]
        target = np.array([np.clip(u * .62, -2.1, 2.1) if abs(u) > 1.2 else (-1.9 if came > 0 else 1.9), .5])      # a ball through the middle: he had already moved across
        at = out[max(0, int(self.m['shot'] * HZ))]
        out[k] = at + (target - at) * (f * f * (3 - 2 * f))[:, None]
        return gaussian_filter1d(out, HZ * .15, axis=0, mode='nearest')

    def spread(self, path):
        """Nobody stands on somebody else, and nobody unnamed gets in the way of the story."""
        ids = list(path)
        named = {i for i in ids if not self.people[i].get('extra')}
        free = {}                                    # who is free, when, by how much
        for f in self.q.get('free', []):
            if f.get('who') not in self.people:
                raise Bad(f'free: "{f.get("who")}" is not in people')
            t = self.when(f['at'], 'free')
            free.setdefault(f['who'], []).append((t, float(np.clip(f.get('gap', 4), 2, 14))))
        P = np.stack([path[i] for i in ids])
        fixed = np.array([i in named or self.role[i] == 'GK' for i in ids])
        team = np.array([self.people[i]['team'] == 'def' for i in ids])
        push = np.zeros_like(P)
        for _ in range(14):
            Q = P + push
            d = Q[:, None] - Q[None]                 # who, from whom, time, xy
            r = np.maximum(np.hypot(d[..., 0], d[..., 1]), .05)
            need = np.full(r.shape, 1.7)
            for j, i in enumerate(ids):
                if i in named and self.people[i]['team'] == 'att':
                    need[team, j] = 2.6
                    need[~team, j] = 4.5             # a teammate does not stand next to the man of the story
                    for t, gap in free.get(i, []):
                        near = np.exp(-((self.t - t) / 1.1) ** 2)
                        need[team, j] = np.maximum(need[team, j], 2.6 + (gap - 2.6) * near)
            f = np.clip(need - r, 0, None)
            f[np.arange(len(ids)), np.arange(len(ids))] = 0
            move = (d / r[..., None] * f[..., None] * .35).sum(1)
            b = Q - self.ball[None, :, :2]           # the ball needs room too
            rb = np.maximum(np.hypot(b[..., 0], b[..., 1]), .05)
            low = np.where(self.ball[:, 2] < 2.2, 1.5, 0)
            move += b / rb[..., None] * np.clip(low - rb, 0, None)[..., None] * .5
            move[fixed] = 0
            push += move
            push = gaussian_filter1d(push, HZ * .3, axis=1, mode='nearest')
        out = P + push
        out[..., 0] = np.clip(out[..., 0], -35.5, 35.5)
        return {i: out[j] for j, i in enumerate(ids)}

    def onside(self, path):
        """When a pass leaves, the receiver may not stand behind the defence, or everybody would shout offside."""
        defenders = [i for i in path if self.people[i]['team'] == 'def' and self.role[i] != 'GK']
        for i, s in enumerate(self.steps[:-1], 1):
            if s['do'] not in PASS or s['do'] in ('corner', 'throw-in', 'rebound', 'tackle'):
                continue
            to = self.steps[i]['who']
            k = min(len(self.t) - 1, int(self.m[f'e{i}'] * HZ))
            line = path[to][k][1]
            if line >= min(self.ball[k][1], 52.5) - .1 or any(path[d][k][1] <= line - .3 for d in defenders):
                continue
            extra = [d for d in defenders if self.people[d].get('extra')] or defenders
            d = min(extra, key=lambda d: path[d][k][1] + .25 * abs(path[d][k][0] - path[to][k][0]))
            bump = np.exp(-((self.t - self.t[k]) / 1.3) ** 2)
            path[d] = path[d] - np.c_[np.zeros(len(bump)), (path[d][k][1] - (line - .6)) * bump]
        return path

    def after(self, path):
        """The scorer runs on after the goal instead of stopping dead."""
        who, k = self.steps[-1]['who'], int(self.m['shot'] * HZ)
        a = path[who][k]
        v = path[who][k] - path[who][max(0, k - HZ // 3)]
        v = v / max(np.hypot(*v), 1e-6) * min(5.5, max(2.5, np.hypot(*v) * 3))
        t = np.clip(self.t[k:] - self.t[k], 0, None)
        path[who][k:] = a + np.outer(1.1 * (1 - np.exp(-t / 1.1)), v)
        path[who][k:, 1] = np.maximum(path[who][k:, 1], 1.0)
        path[who] = gaussian_filter1d(path[who], HZ * .1, axis=0, mode='nearest')
        return path

    def build(self):
        self.shape = Shape()
        self.slots()
        for _ in range(25):
            self.clock()
            base = {i: self.natural(i) for i in self.people}
            fixed = self.anchors()
            path = {i: self.bend(base[i], fixed.get(i)) for i in base}
            for i, pts in self.guards(path).items():
                path[i] = self.bend(base[i], pts + fixed.get(i, []))
            for i in path:
                if self.role[i] == 'GK' and self.people[i]['team'] == 'def' and not fixed.get(i):
                    path[i] = self.keeper(base[i])
            path = self.after(self.onside(self.spread(path)))
            fast = self.too_fast(path)
            if not fast:
                break
            for i in fast:
                self.slow[i] = self.slow.get(i, 0) + .15
        else:
            raise Bad(f'somebody would have to run faster than a footballer can, around step {fast}. Check the places of that step, the runs and the guards')
        return self.scene(path)

    def patient(self, n):
        s = self.steps[n - 1]
        return s['do'] in CARRY or (s['do'] in PASS and not s.get('first_time') and s['do'] not in ('flick', 'header pass', 'rebound', 'tackle'))

    def too_fast(self, path):
        """The steps where a described person is too fast. The man with the ball waits a little longer there."""
        out, n = set(), len(self.steps)
        for i, p in path.items():
            v = np.hypot(*np.gradient(gaussian_filter1d(p, HZ * .1, axis=0, mode='nearest'), 1 / HZ, axis=0).T)
            v = v[:int(self.m['goal'] * HZ)]
            k = int(np.argmax(v))
            if v[k] <= TOP:
                continue
            if self.people[i].get('extra'):          # an extra simply runs slower
                path[i][:] = self.jog(p)
                continue
            now = [j for j in range(1, n) if self.patient(j)]
            out.add(max([j for j in now if self.m[f's{j}'] <= self.t[k] + .05], default=now[0] if now else 1))
        return out

    def jog(self, p, top=7.6):
        out = p.copy()
        for k in range(1, len(p)):
            d = p[k] - out[k - 1]
            out[k] = out[k - 1] + d * min(1, top / HZ / max(np.hypot(*d), 1e-9))
        return gaussian_filter1d(out, HZ * .1, axis=0, mode='nearest')

    def scene(self, path):
        t = np.arange(0, self.end - 1e-6, 1 / FPS)
        take = lambda a: np.stack([np.interp(t, self.t, a[:, c]) for c in range(a.shape[1])], 1)
        players = []
        for i, p in path.items():
            q, xy = self.people[i], take(p)
            d = np.r_[0, np.hypot(*np.diff(xy, axis=0).T)].cumsum()
            players.append(dict(id=i, n=str(q.get('number') or ''), name=q['name'], team=q['team'], gk=self.role[i] == 'GK', p=np.round(xy, 2).tolist(), d=np.round(d, 2).tolist()))
        acts = []
        for i, s in enumerate(self.steps, 1):
            if s['do'] not in CARRY and s['do'] not in ('rebound',):
                acts.append(dict(k='head' if s['do'] in ('header', 'header pass') else 'kick', who=s['who'], m=self.m[f'e{i}']))
        return dict(t0=0.0, fps=FPS, players=players, ball=np.round(take(self.ball), 2).tolist()), self.m, acts


def rebuild(q):
    """(scene, moments, acts) for the stage."""
    return Move(json.loads(json.dumps(q))).build()
