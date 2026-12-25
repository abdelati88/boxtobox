"""Rebuilds the signature music blocks. Run once: python3 music/build/make_blocks.py
Every block starts PRE seconds before its first beat and rings out after its last bar, so blocks can simply be added together."""
import json, os, sys
import numpy as np, pyloudnorm as pyln, soundfile as sf
from scipy.ndimage import gaussian_filter1d
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import kit, strings
SR = 48000; BAR = 240 / 126; OUT = os.path.dirname(HERE); HEAD = 6.0            # blocks are stored 6 dB down so that no stroke clips
db = lambda x: 10 ** (np.asarray(x, float) / 20)
# block: score bars, how strongly they are played, extra gain per bar in dB
S = {'A': ([1, 2, 3, 4], [.95, 1, .92, .95], [0, 0, 1.5, 0]), 'B1': ([5, 6], [.72, .70], [0, 0]), 'B2': ([7, 8], [.70, .70], [0, 0]),
     'C': ([72, 73, 74, 75], [.70, .84, .76, .88], [4.5, 4, 2, 0]), 'D': ([76, 77, 78, 79], [1, 1, .95, 1], [0, 0, 0, 1]), 'E': ([80, 81, 82, 83], [.80, .78, .78, .80], [0, 0, 0, 0])}
K = {'B1': [-3.5, -3.5], 'B2': [-3.5, -3.5], 'X': [-2.5], 'C': [-3.5, -3.5, -3.5, -2], 'D': [-1, -1.5, -1.5, -1.5], 'E': [-2.5, -2.5, -2.5, -2.5]}
BARS = {k: len(v) for k, v in K.items()} | {'A': 4}


def ride(x, gains, zero, soft):
    g = np.repeat(np.array(gains, float), int(round(BAR * SR))); g = np.r_[np.full(int(zero * SR), g[0]), g]
    g = np.pad(g, (0, max(0, len(x) - len(g))), 'edge')[:len(x)]; return x * db(gaussian_filter1d(g, int(soft * SR)))[:, None]


def join(parts, order, zero):
    n = int((sum(BARS[p] for p in order) * BAR + 3) * SR); y, at = np.zeros((n, 2)), 0
    for p in order:
        if p in parts:
            o = int(round((at - zero) * SR)); x = parts[p][max(0, -o):]; o = max(0, o); x = x[:n - o]; y[o:o + len(x)] += x
        at += BARS[p] * BAR
    return y


if __name__ == '__main__':
    M = pyln.Meter(SR); Z = strings.PRE + .034                                    # the bows speak 34 ms after the note starts
    st = {p: ride(strings.play(b, d), g, Z, .12) for p, (b, d, g) in S.items()}
    raw = {p: kit.play(p, seed=4 + i) for i, p in enumerate(K)}; peaks = {}
    for b in raw.values():
        for n, v in kit.process(b)[1].items(): peaks[n] = max(peaks.get(n, 0), v)
    kt = {p: ride(kit.process(b, peaks)[0], K[p], kit.PRE, .01) for p, b in raw.items()}
    song = ['A', 'B1', 'B2', 'C', 'D']; n = int(16 * BAR * SR)
    for name, parts, z in (('strings', st, Z), ('kit', kt, kit.PRE)):
        g = db(-16 - M.integrated_loudness(join(parts, song, z)[:n]) - HEAD)
        for p, x in parts.items():
            x = x * g; assert np.abs(x).max() < .99, (name, p, np.abs(x).max())
            q = int(.4 * SR); x[-q:] *= np.linspace(1, 0, q)[:, None]; sf.write(os.path.join(OUT, f'{name}_{p}.flac'), x, SR, subtype='PCM_24')
    json.dump(dict(bpm=126, headroom_db=HEAD, bars=BARS, zero=dict(strings=round(Z, 3), kit=kit.PRE)), open(os.path.join(OUT, 'blocks.json'), 'w'), indent=1)
    print('done', sorted(f for f in os.listdir(OUT) if f.endswith('.flac')))
