"""Finds every script line in a raw recording, however often it was repeated, and times each word.

It listens for the letters of the line (CTC keyword spotting on a wav2vec2 model), so a line may be read
in any order, twice, or with talking in between. The clearest take wins; between equal takes the later one wins.
"""
import numpy as np
from scipy.ndimage import uniform_filter1d
from scipy.signal import butter, resample_poly, sosfiltfilt

from common import SR, Stop, model, spoken_words

VOCAB = {c: i for i, c in enumerate("<pad> <s> </s> <unk> | E T A O N I H S R D L U M W C F G Y P B V K ' X J Q Z".split())}
PAUSE = .30              # a longer silence inside a line is cut out
STEP = 0.02              # the model hears 50 frames a second
CLEAR, POOR = 1.3, 2.6   # average cost per letter: below CLEAR is a clean read, above POOR is not this line
HOLD = (.10, .012)       # cost per frame of silence inside a word, and between words
_session = None


def letters(y):
    """Letter probabilities for every 20 ms of the recording, relative to the best letter at that moment."""
    global _session
    if _session is None:
        import onnxruntime as ort
        o = ort.SessionOptions()
        o.log_severity_level = 3
        _session = ort.InferenceSession(model('listen.onnx'), o, providers=['CPUExecutionProvider'])
    x = resample_poly(y, 1, 3).astype(np.float32)
    n, step, side = len(x), 16000 * 20, 16000 * 2
    out = []
    for a in range(0, n, step):                      # 20 s windows with 2 s of context on both sides
        p, q = max(0, a - side), min(n, a + step + side)
        w = x[p:q]
        w = (w - w.mean()) / (w.std() + 1e-7)
        if len(w) < 800:
            break
        g = _session.run(None, {_session.get_inputs()[0].name: w[None]})[0][0]
        g = g - g.max(1, keepdims=True)
        lead, want = round((a - p) / 320), round(min(step, n - a) / 320)
        out.append(g[lead:lead + want])
    return np.maximum(np.concatenate(out), -14)


def _states(words):
    s, own = [0], [-1]
    for i, w in enumerate(words):
        for c in (['|'] if i else []) + list(w):
            s += [VOCAB['|' if c == '-' else c], 0]
            own += [-1 if c == '|' else i, -1]
    return np.array(s), np.array(own)


def _search(g, s, free):
    """Best path through the states. free=True lets the line start and end anywhere."""
    n, m = len(g), len(s)
    skip = np.zeros(m, bool)
    skip[2:] = (s[2:] != 0) & (s[2:] != s[:-2])       # a letter may follow another letter without a gap
    v = np.full(m, -1e9)
    v[0] = 0
    if not free:
        v[1] = g[0, s[1]]
    hold = np.where(s == 0, HOLD[0], 0.0)             # a word is not allowed to stretch into the next sentence
    bar = np.flatnonzero(s == VOCAB['|'])
    hold[np.r_[bar - 1, bar + 1]], hold[[0, -1]] = HOLD[1], 0
    begin, back, ends, starts = np.zeros(m, int), np.zeros((n, m), np.int8), np.zeros(n), np.zeros(n, int)
    for i in range(n):
        a = np.r_[-1e9, v[:-1]]
        b = np.where(skip, np.r_[-1e9, -1e9, v[:-2]], -1e9)
        k = np.argmax([v - hold, a, b], 0)
        v = np.choose(k, [v - hold, a, b]) + g[i, s]
        idx = np.arange(m) - k
        begin = begin[idx]
        back[i] = k
        if free:
            v[0], begin[0] = 0, i + 1
        ends[i], starts[i] = max((v[-1], begin[-1]), (v[-2], begin[-2]))
    return v, back, ends, starts


def find(g, words, keep=6):
    """All places where the line was said: [(cost per letter, first frame, last frame)], best first."""
    s, _ = _states(words)
    count = sum(map(len, words))
    _, _, ends, starts = _search(g, s, True)
    cost, found = -ends / count, []
    for e in np.argsort(cost):
        if cost[e] > POOR or len(found) == keep:
            break
        a = starts[e]
        if all(e <= x or a >= y for _, x, y in found):
            found.append((float(cost[e]), int(a), int(e)))
    return found


def share(g, lines):
    """How much of a script was read in this recording, from 0 to 1."""
    return sum(bool(find(g, spoken_words(x)[1], 1)) for x in lines) / len(lines)


def align(g, words, a, b):
    """Word times inside frames a..b, a clarity cost per word, and when each M, B and P was said (lips closed)."""
    a, b = max(0, a - 6), min(len(g), b + 10)
    s, own = _states(words)
    x = g[a:b]
    v, back, _, _ = _search(x, s, False)
    m = len(s) - 1 if v[-1] >= v[-2] else len(s) - 2
    path = []
    for i in range(len(x) - 1, -1, -1):
        path.append(m)
        m -= int(back[i, m])
    path = np.array(path[::-1])
    out = []
    for i, w in enumerate(words):
        f = np.flatnonzero(own[path] == i)
        cost = -sum(x[j, s[path[j]]] for j in f) / len(w)
        first = {}
        for j in f:
            first.setdefault(int(path[j]), int(j))
        shut = [round((a + j + .5) * STEP, 3) for q, j in first.items() if s[q] in (VOCAB['M'], VOCAB['B'], VOCAB['P'])]
        out.append(((a + f[0]) * STEP, (a + f[-1] + 1) * STEP, float(cost), shut))
    return out


def loudness(y):
    """Speech energy in dB, 100 values a second."""
    v = sosfiltfilt(butter(2, [120, 7000], 'bp', fs=SR, output='sos'), y)
    e = 10 * np.log10(uniform_filter1d(v ** 2, int(.02 * SR)) + 1e-12)
    return e[::SR // 100]


def phrases(line, words, e, floor, top):
    """Split a line where he paused, and find where the sound of each phrase really starts and ends."""
    gate = max(floor + 9, top - 34)
    loud = e > gate
    groups = [[words[0]]]
    for p, q in zip(words, words[1:]):
        i, j = int(p['a'] * 100) + 4, int(q['a'] * 100)
        quiet = 0 if j <= i else max((len(r) for r in ''.join('.' if x else 'q' for x in loud[i:j]).split('.')), default=0) / 100
        if quiet > PAUSE:
            groups.append([])
        groups[-1].append(q)
    out = []
    for k, ws in enumerate(groups):
        lo = int((groups[k - 1][-1]['b'] if k else ws[0]['a'] - .35) * 100)
        hi = int((groups[k + 1][0]['a'] if k + 1 < len(groups) else ws[-1]['b'] + .75) * 100)
        i = max(0, int(ws[0]['a'] * 100) + 2)
        while i > max(0, lo) and loud[max(0, i - 6):i].any():
            i -= 1
        j = min(len(e) - 1, int(ws[-1]['b'] * 100))
        while j < min(len(e) - 1, hi) and loud[j:j + 9].any():
            j += 1
        out.append(dict(line=line, words=ws, a=round(float(min(i / 100, ws[0]['a'])), 3), b=round(float(max(j / 100, ws[-1]['b'])), 3)))
    return out


def listen(y, lines, only=None, g=None):
    """y: mono 48 kHz sound. lines: the script. g: letters(y), when it is known already. Returns the chosen take of every line, cut into phrases."""
    g, e = letters(y) if g is None else g, loudness(y)
    floor, top = np.percentile(e, 8), np.percentile(e, 97)
    if top - floor < 14:
        raise Stop('الصوت في التسجيل واطي جدًا أو حواليه دوشة. قرّب من المايك، وسجّل في مكان أهدى.')
    takes, missing = [], []
    for i, line in enumerate(lines):
        if only is not None and i not in only:
            continue
        shown, said = spoken_words(line)
        best = None
        for cost, a, b in find(g, said):
            w = align(g, said, a, b)
            worst = max(x[2] for x in w)
            score = cost + .12 * worst - .10 * (b * STEP) / (len(y) / SR)      # equal takes: the later one wins
            if best is None or score < best[0]:
                best = (score, cost, w)
        if best is None:
            missing.append(i)
            continue
        words = [dict(text=t, a=round(a, 3), b=round(b, 3), cost=round(c, 2), shut=m) for t, (a, b, c, m) in zip(shown, best[2])]
        takes.append(dict(line=i, cost=round(best[1], 2), clear=best[1] < CLEAR, phrases=phrases(i, words, e, floor, top)))
    return dict(takes=takes, missing=missing)
