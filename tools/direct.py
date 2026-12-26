"""Turns an episode file (what to show, tied to the words) and his real word times into the data for the board."""
import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.ndimage import gaussian_filter1d

from common import BPM, FPS
from timeline import when

MATCH_KEYS, CAM = ('m0', 'm1'), 5
# The two pictures we make, a Short and the long video: size, where the camera points, and where a marked player may stand. Board.tsx knows the same numbers.
TALL = dict(w=1080, h=1920, cx=540, cy=1130, seen=(45, 1035, 700, 1470))
WIDE = dict(w=1920, h=1080, cx=960, cy=590, seen=(30, 1890, 110, 930))


def _moment(pack, m):
    return pack['moments'][m] if isinstance(m, str) else float(m)


def _rising(ts, what):
    """His reading may squeeze two cues together. Small overlaps are repaired; a real mix-up stops the job."""
    for i in range(1, len(ts)):
        if ts[i] < ts[i - 1] + .04:
            if ts[i] < ts[i - 1] - .6:
                raise ValueError(f'{what}: cue {i + 1} comes {ts[i - 1] - ts[i]:.1f} s too early')
            ts[i] = ts[i - 1] + .04
    return ts


def at(track, scene, m):
    a = np.asarray(track, float)
    x = np.clip((m - scene['t0']) * scene['fps'], 0, len(a) - 1)
    return np.array([np.interp(x, np.arange(len(a)), a[:, c]) for c in range(a.shape[1])])


def _camera(shot, tl, nxt, t, match, scene):
    """Camera path of one shot: look-at point, distance, height angle, side angle.
    A key is [time, u, w, distance, height, side], or {at, on, D, el, az, du, dw} where `on` says whom to follow:
    {"a19": .6, "ball": .4} is a point between number 19 and the ball."""
    keys, tracks = shot['cam'], {p['id']: p['p'] for p in scene['players']} | {'ball': scene['ball']}
    x = _rising([when(tl, k['at'] if isinstance(k, dict) else k[0], nxt) for k in keys], 'camera')
    rows = []
    for k in keys:
        r = np.zeros((len(t), CAM))
        if isinstance(k, dict):
            on = k['on']
            if isinstance(on, dict):
                for who, share in on.items():
                    r[:, :2] += share / sum(on.values()) * _along(tracks[who], scene, match)
            else:
                r[:, :2] = on
            r[:, 0] += k.get('du', 0)
            r[:, 1] += k.get('dw', 0)
            r[:, 2:] = k['D'], k['el'], k['az']
        else:
            r[:] = k[1:]
        rows.append(r)
    out = rows[0].copy()
    for a, b, p, q in zip(x, x[1:], rows, rows[1:]):
        f = np.clip((t - a) / max(b - a, 1e-6), 0, 1)
        f = (f * f * (3 - 2 * f))[:, None]
        out = np.where((t >= a)[:, None], p * (1 - f) + q * f, out)
    return gaussian_filter1d(out, 9, axis=0, mode='nearest')


def _along(track, scene, m):
    a = np.asarray(track, float)
    x = np.clip((m - scene['t0']) * scene['fps'], 0, len(a) - 1)
    return np.stack([np.interp(x, np.arange(len(a)), a[:, c]) for c in (0, 1)], 1)


def project(cam, u, w, z=0.0, view=TALL):
    """Where a point of the pitch lands on the screen (the same maths as in Board.tsx)."""
    e, a, dist = np.radians(cam[3]), np.radians(cam[4]), cam[2]
    eye = np.array([cam[0] + dist * np.cos(e) * np.sin(a), cam[1] + dist * np.cos(e) * np.cos(a), dist * np.sin(e)])
    f = np.array([-np.cos(e) * np.sin(a), -np.cos(e) * np.cos(a), -np.sin(e)])
    r, up = np.array([np.cos(a), -np.sin(a), 0]), np.array([-np.sin(e) * np.sin(a), -np.sin(e) * np.cos(a), np.cos(e)])
    d = np.array([u, w, z]) - eye
    k = 2020 / max(1, d @ f)
    return view['cx'] + d @ r * k, view['cy'] - d @ up * k, k


def big(k):
    """How large a player is drawn when one metre is k pixels: from far away he shrinks much less than the pitch, or nobody would see him on a phone (the same as in Board.tsx)."""
    return 36 - (36 - k) * .4 if k < 36 else k


def out_of_picture(q):
    """Marked players that would be cut off or hidden behind his face. Returns [(item, who, second)]."""
    view, bad = WIDE if q['wide'] else TALL, []
    l, r, top, low = view['seen']
    tracks = [{p['id']: p['p'] for p in m['scene']['players']} for m in q['sets']]
    for s in q['show']:
        if s['k'] in ('card', 'list', 'poster', 'me', 'hero', 'words', 'man'):
            continue
        for who in {s.get('who'), s.get('a'), s.get('b')} - {None, 'ball'}:
            for f in (.2, .5, .8):
                t = min(s['from'] + f * (min(s['to'], q['dur']) - s['from']), q['dur'] - .05)
                i = int(t * FPS)
                k = q['set'][i] if q['set'] else 0
                x, y, _ = project(q['cam'][i], *at(tracks[k][who], q['sets'][k]['scene'], q['match'][i])[:2], view=view)
                if not (l < x < r and top < y < low):
                    bad.append((s['k'], who, round(t, 1), int(x), int(y)))
                    break
    return bad


def wake(match, k, scene, seconds, still):
    """The first line often waits at one moment. Under big words that looks dead, so the move comes running into this moment. `still`: a picture that nobody explains may simply go on."""
    here = np.flatnonzero(k)
    n = min(int(seconds * FPS), len(here) - 1)
    end = match[here[n]]
    begin = max(scene['t0'], end - .85 * n / FPS)
    if end - match[here[0]] < .5 * n / FPS and end - begin > .2:
        match[here[:n]] = np.linspace(begin, end, n, endpoint=False)
    elif still and np.ptp(match[here]) < .01:
        last = scene['t0'] + (len(scene['ball']) - 1) / scene['fps']
        match[here] = np.minimum(end + np.arange(len(here)) / FPS * .8, last)


def props(pack, tl, face=None, audio=None, lively=0):
    """pack['sets'] holds several moves when the long video cuts between them; a shot says which one it shows (`set`). A Short is one move.
    lively: so many seconds at the start the small players really run, because big words stand over them (tools/photos.py)."""
    sets, n = pack.get('sets') or [pack], int(round(tl['dur'] * FPS))
    t = np.arange(n) / FPS
    begins = [when(tl, s['from']) for s in pack['shots']] + [tl['dur']]
    match, cam, speed, which = np.zeros(n), np.zeros((n, CAM)), [], np.zeros(n, int)
    for s, a, b in zip(pack['shots'], begins, begins[1:]):
        k = (t >= a - 1e-6) & (t < b - 1e-6) if b < tl['dur'] else t >= a - 1e-6
        x = _rising([when(tl, e, b) for e, _ in s['play']], 'play')
        y = [_moment(pack, m) for _, m in s['play']]
        match[k] = PchipInterpolator(x, y, extrapolate=False)(np.clip(t[k], x[0], x[-1])) if len(x) > 1 else y[0]
        if lively and s is pack['shots'][0]:
            wake(match, k, sets[s.get('set', 0)]['scene'], lively, still=bool(pack.get('wide')))
        speed.append(max((abs(q - p) / (d - c) for p, q, c, d in zip(y, y[1:], x, x[1:])), default=0))
        cam[k] = _camera(s, tl, b, t[k], match[k], sets[s.get('set', 0)]['scene'])
        which[k] = s.get('set', 0)
    show = []
    for item in pack['show']:
        q = dict(item)
        q['from'] = when(tl, item.get('from', 'start'))
        nxt = next((b for b in begins[1:] if b > q['from'] + .02), tl['dur'])
        q['to'] = when(tl, item.get('to', 'next'), nxt)
        if 'items' in q:
            q['items'] = [dict(text=x['text'], at=round(when(tl, x['at']), 3)) for x in q['items']]
        for key in MATCH_KEYS:
            if key in q:
                q[key] = _moment(pack, q[key])
        if q['to'] - q['from'] < .25:
            q['to'] = q['from'] + .25
        show.append({k: round(v, 3) if isinstance(v, float) else v for k, v in q.items()})
    drop, cta = pack.get('drop') or {}, pack.get('cta')

    def move(q):
        goal = q.get('goal_at', drop.get('m') if drop.get('goal') else None)
        goal = _moment(pack, goal) if goal is not None else None
        return dict(scene=q['scene'], kits=q['kits'], acts=[dict(a, m=_moment(pack, a['m'])) for a in q.get('acts', [])], score=q.get('score'), goalM=goal if goal is not None else 1e6,
                    goalAt=round(float(at(q['scene']['ball'], q['scene'], goal)[0]), 2) if goal is not None else 0.0)
    out = dict(frames=n, dur=tl['dur'], bpm=BPM, drop=tl['drop'], goal=bool(drop.get('goal')), words=tl['words'], face=face, audio=audio, wide=bool(pack.get('wide')), tag=pack.get('tag'),
               sets=[move(q) for q in sets], set=which.tolist() if len(sets) > 1 else None, match=np.round(match, 4).tolist(), cam=np.round(cam, 3).tolist(), cuts=[round(b, 3) for b in begins[1:-1]], show=show, credit=pack['credit'],
               cta=dict(text=cta['text'], **{'from': when(tl, cta['from'])}) if cta else None)
    return out, dict(fastest=round(max(speed), 2), out_of_picture=out_of_picture(out))
