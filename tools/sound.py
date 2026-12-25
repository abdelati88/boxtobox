"""The sound of an episode: his cleaned voice over the signature music. The music has its own length for every episode."""
import os

import numpy as np
import pyloudnorm as pyln
import soundfile as sf
from scipy.ndimage import gaussian_filter1d, maximum_filter1d, uniform_filter1d
from scipy.signal import butter, sosfilt, sosfiltfilt

from common import BAR, ROOT, SR, load

MUSIC = os.path.join(ROOT, 'music')
METER = pyln.Meter(SR)


def db(x):
    return 10 ** (np.asarray(x, float) / 20)


def rms(x):
    return 20 * np.log10(np.sqrt((np.asarray(x) ** 2).mean()) + 1e-9)


def _band(x, lo, hi):
    return sosfiltfilt(butter(1, [lo, hi], 'bp', fs=SR, output='sos'), x, axis=0)


def _high(x, f, order):
    return sosfilt(butter(order, f, 'hp', fs=SR, output='sos'), x, axis=0)


def _slow(x, sigma):
    """A soft curve (Gaussian, sigma in seconds). It changes so slowly that 1000 values a second are enough; with 48000 it takes minutes."""
    step = SR // 1000
    y = gaussian_filter1d(x[::step], sigma * 1000)
    return np.interp(np.arange(len(x)), np.arange(len(y)) * step, y)


def voice(sounds, tl):
    """Cut the phrases out of the raw recordings, clean them, and bring all of them to the same loudness."""
    n = int(round(tl['dur'] * SR))
    v, level = np.zeros(n + SR), np.full(n, np.nan)
    for o, e, p in zip(tl['on'], tl['end'], tl['phrases']):
        a, b = max(0, int((p['a'] - .045) * SR)), int((p['b'] + .10) * SR)
        x = sounds[p['src']][a:b].copy()
        f, g = int(.012 * SR), int(.06 * SR)
        x[:f] *= np.linspace(0, 1, f) ** 2
        x[-g:] *= np.linspace(1, 0, g) ** 1.5
        i = int(round((o - (p['a'] - a / SR)) * SR))
        x, i = x[max(0, -i):], max(0, i)
        v[i:i + len(x)] += x[:len(v) - i]
    v = _high(v[:n], 85, 3)
    v = v - .22 * _band(v, 190, 420) + .62 * _band(v, 2300, 5200) + .22 * _band(v, 6500, 12000)      # less boxy, clearer consonants
    e = np.sqrt(uniform_filter1d(v ** 2, int(.025 * SR)) + 1e-12)
    e /= np.percentile(e[e > 1e-3 * e.max()], 90)
    v *= uniform_filter1d(np.minimum(1, (.55 / np.maximum(e, 1e-6)) ** .5), int(.02 * SR))            # a gentle compressor
    for o, f in zip(tl['on'], tl['end']):
        i, j = max(0, int((o - .05) * SR)), min(n, int((f + .1) * SR))
        x = v[i:j]
        level[i:j] = np.clip(-20 - rms(x[np.abs(x) > .02 * np.abs(x).max()]), -30, 40)
    k = np.flatnonzero(~np.isnan(level))
    v *= db(_slow(np.interp(np.arange(n), k, level[k]), .04))
    return v * db(-15.5 - METER.integrated_loudness(v))


def song(bars, total):
    """Which blocks to play: the opening, the quiet middle, the build-up, the key moment, and what follows it."""
    middle = bars - 8
    order, i = ['A'], 0
    while middle >= 2:
        order.append(['B1', 'B2'][i % 2])
        middle, i = middle - 2, i + 1
    return order + (['X'] if middle else []) + ['C', 'D'] + ['E'] * -(-(total - bars - 4) // 4)


def middle(bars):
    """The quiet blocks, for as many bars as needed."""
    order = [['B1', 'B2'][i % 2] for i in range(bars // 2)]
    return order + ['X'] * (bars % 2)


def long_song(kind, bars, total):
    """The same music for the parts of the long video, but calm: [(block, with drums)]. The theme opens the video and closes it;
    in a chapter the drums come in on the way to the goal and rest while he explains."""
    if kind == 'opening':
        return [('A', True)] + [(b, True) for b in middle(total - 4)]
    if kind == 'end':
        return [(b, False) for b in middle(total - 4)] + [('A', True)]
    first, after = middle(bars - 4), middle(total - bars - 4)
    return [(b, i > 1) for i, b in enumerate(first)] + [('C', True), ('D', True)] + [(b, False) for b in after]


def _stem(name, order, info, n):
    y, at = np.zeros((n + 3 * SR, 2)), 0.0
    for p in order:
        p, on = p if isinstance(p, tuple) else (p, True)
        f = os.path.join(MUSIC, f'{name}_{p}.flac')
        if os.path.exists(f) and (on or name != 'kit'):
            x, _ = sf.read(f, always_2d=True)
            o = int(round((at - info['zero'][name]) * SR))
            x, o = x[max(0, -o):], max(0, o)
            x = x[:max(0, len(y) - o)]
            y[o:o + len(x)] += x
        at += info['bars'][p] * BAR
    y *= db(info['headroom_db'])
    f = int(.004 * SR)
    y[:f] *= np.linspace(0, 1, f)[:, None]
    tail, y = y[n:n + SR].copy(), y[:n]
    y[:SR] += tail * np.linspace(1, 0, SR)[:, None] ** 2       # the last notes ring over the start, so the Short loops cleanly
    return y


def music(tl, kind=None):
    """`kind` is only there for a part of the long video: opening, goal or end."""
    info, n = load(os.path.join(MUSIC, 'blocks.json')), int(round(tl['dur'] * SR))
    order = long_song(kind, tl['bars'], tl['total']) if kind else song(tl['bars'], tl['total'])
    s, k = _stem('strings', order, info, n), _stem('kit', order, info, n)
    f = int(.02 * SR)
    k[-f:] *= np.linspace(1, 0, f)[:, None]
    k = k + .5 * sosfiltfilt(butter(2, 350, 'hp', fs=SR, output='sos'), k, axis=0)                      # drums that a phone can play
    low = uniform_filter1d(np.abs(sosfilt(butter(2, 140, 'lp', fs=SR, output='sos'), k.mean(1))), int(.03 * SR))
    side = 1 - .30 * np.clip(low / (np.percentile(low, 98) + 1e-9), 0, 1)
    m = s * side[:, None] + k * db(-3)
    return m * db(-16 - METER.integrated_loudness(m)), order


def _duck(v, attack=.05, release=.28):
    on = maximum_filter1d((np.abs(v) > db(-38)).astype(float), int(.22 * SR))[::480]
    y, s = np.zeros_like(on), 0.0
    for i, x in enumerate(on):
        s += (x - s) * (1 - np.exp(-.01 / (attack if x > s else release)))
        y[i] = s
    return np.interp(np.arange(len(v)), np.arange(len(on)) * 480, y)


def _limit(x, top):
    peak = maximum_filter1d(np.abs(x).max(1), int(.004 * SR))
    g = np.minimum(1, top / np.maximum(peak, 1e-9))
    g = uniform_filter1d(np.minimum(g, uniform_filter1d(g, int(.03 * SR))), int(.004 * SR))
    return np.clip(x * g[:, None], -top, top)


LONG = dict(base=-7.5, depth=7.0, open_depth=5.0, swell=4.0)      # seven minutes: the music stays further behind his voice


def mix(tl, v, m, out, base=-3.0, depth=6.5, open_depth=2.6, swell=1.5):
    """The music steps back under his voice and swells at the key moment. Final loudness is -14 LUFS, as YouTube plays it."""
    n, drop = len(v), tl['drop'] if tl['drop'] is not None else -9.0
    t = np.arange(n) / SR
    e = _duck(v)
    dep = _slow(np.where(t < 2 * BAR, open_depth, depth).astype(float), .25)
    lift = np.interp(t, [drop - .45, drop - .02, drop, drop + .45, drop + .8, tl['dur']], [0, swell, swell + 1, swell + 1, 0, 0])
    mm = (m - _band(m, 700, 4200) * .62 * e[:, None]) * db(base - dep * e + lift)[:, None]
    x = mm + v[:, None] * .98
    g = db(-14 - METER.integrated_loudness(x))
    x = _limit(x * g, db(-1.3))
    sf.write(out, x, SR, subtype='PCM_24')
    talk = (e > .6) & (t >= 2 * BAR)
    a, b = _high(v * g, 350, 4), _high(mm * g, 350, 4)
    return dict(lufs=round(float(METER.integrated_loudness(x)), 1), peak=round(float(20 * np.log10(np.abs(x).max())), 2),
                voice_over_music=round(float(rms(v[talk]) - rms(mm[talk].mean(1))), 1), voice_over_music_phone=round(float(rms(a[talk]) - rms(b[talk].mean(1))), 1))
