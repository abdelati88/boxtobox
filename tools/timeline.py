"""Places his phrases on the music: the key moment always lands on the first beat of a bar."""
import math
import re

from common import BAR, DROP_LEAD_BARS

LINE_GAP, PHRASE_GAP = .15, .13      # shortest silence between two lines, and where a pause inside a line was cut
MORE = .26                           # the most that a pause may grow so that the music fits
FIRST_WORD = .16                     # he starts talking almost at once
INTRO_BARS, OUTRO_BARS = 4, 4


def place(phrases, drop, pace=None):
    """phrases: in script order, times in the raw recording. Returns the episode clock. `pace` gives the parts of the long video more air."""
    if pace:
        return roomy(phrases, drop, **pace)
    dur = [p['b'] - p['a'] for p in phrases]
    before = [i for i, p in enumerate(phrases) if p['line'] < drop['before']]
    after = [i for i in range(len(phrases)) if i not in before]
    gap = [0] + [PHRASE_GAP if phrases[i]['line'] == phrases[i - 1]['line'] else LINE_GAP for i in range(1, len(phrases))]
    for i in after[1:]:
        gap[i] += .08
    # where the last phrase before the key moment sits, measured back from that moment
    last = before[-1]
    hold = drop.get('hold', .35)
    if drop.get('word'):
        n, w = drop['word'].split(':')
        i, word = next((i, x) for i in before for x in phrases[i]['words'] if phrases[i]['line'] == int(n) - 1 and _key(x['text']).startswith(w))
        if i != last:
            raise ValueError('the word that meets the key moment must be in the last phrase before it')
        hold = -drop['wordAt'] - (phrases[i]['b'] - word['a'])
    talk = FIRST_WORD + sum(dur[i] for i in before) + sum(gap[i] for i in before) + hold
    bars = max(INTRO_BARS + DROP_LEAD_BARS, math.ceil(talk / BAR - 1e-6))
    spare = bars * BAR - talk                        # share the spare time between the pauses
    inner = [i for i in before[1:]]
    add = min(MORE, spare / max(1, len(inner)))
    for i in inner:
        gap[i] += add
    spare -= add * len(inner)
    start = FIRST_WORD + min(.25, spare)
    if not drop.get('word'):
        hold += spare - min(.25, spare)
    at = bars * BAR
    on = [0.0] * len(phrases)
    on[last] = at - hold - dur[last]
    for i in reversed(before[:-1]):
        on[i] = on[i + 1] - gap[i + 1] - dur[i]
    t = at + drop.get('after', .5)
    for i in after:
        t += 0 if i == after[0] else gap[i]
        on[i] = t
        t += dur[i]
    if on[0] < .05:
        raise ValueError(f'the talk before the key moment does not fit (starts at {on[0]:.2f}, wanted {start:.2f})')
    return clock(phrases, on, dur, bars, max(bars + OUTRO_BARS, math.ceil((t + .45) / BAR)), at)


def roomy(phrases, drop, lead=.3, gap=.34, least=0):
    """A part of the long video: the pauses between the lines grow until the part lasts `least` seconds, because the picture needs time too.
    The key moment, if there is one, still falls on the first beat of a bar."""
    dur = [p['b'] - p['a'] for p in phrases]
    while True:
        gaps = [0] + [min(gap, .22) if phrases[i]['line'] == phrases[i - 1]['line'] else gap for i in range(1, len(phrases))]
        on, t, at, bars, more = [], lead, None, 0, 0.0
        if drop:
            before = [i for i, p in enumerate(phrases) if p['line'] < drop['before']]
            talk = lead + sum(dur[i] + gaps[i] for i in before) + drop.get('hold', .6)
            bars = math.ceil(max(talk / BAR, DROP_LEAD_BARS + 4) - 1e-6)
            more, at = (bars * BAR - talk) / max(1, len(before) - 1), bars * BAR
        for i, d in enumerate(dur):
            if drop and i == len(before):
                t = at + drop.get('after', .5)
            else:
                t += gaps[i] + (more if drop and 0 < i < len(before) else 0)
            on.append(t)
            t += d
        total = math.ceil((t + .7) / BAR)
        if total * BAR >= least or gap > 1.5:
            return clock(phrases, on, dur, bars, total, at)
        gap += .04


def clock(phrases, on, dur, bars, total, at):
    words = [dict(text=w['text'], start=round(on[i] + w['a'] - p['a'], 3), end=round(min(on[i] + w['b'], on[i] + p['b']) - p['a'], 3), scene=p['line'])
             for i, p in enumerate(phrases) for w in p['words']]
    for w, n in zip(words, words[1:]):               # a word is shown at least until it has been said
        w['end'] = round(min(max(w['end'], w['start'] + .12), n['start']), 3)
    end = [o + d for o, d in zip(on, dur)]
    return dict(bars=bars, total=total, dur=total * BAR, drop=at, on=[round(x, 4) for x in on], end=[round(x, 4) for x in end],
                phrases=[dict(line=p['line'], src=p.get('src', 0), a=p['a'], b=p['b'], late=p.get('late', 0)) for p in phrases], words=words)


def raw_time(tl, t):
    """(recording, moment in it) to show at episode time t. The picture jumps in the silence between two phrases."""
    on, end, ph = tl['on'], tl['end'], tl['phrases']
    order = sorted(range(len(on)), key=lambda i: on[i])
    i = order[0]
    for a, b in zip(order, order[1:]):
        if t >= end[a] + .55 * (on[b] - end[a]):
            i = b
    return ph[i]['src'], t - on[i] + ph[i]['a'] + ph[i]['late']


def _key(text):
    return re.sub(r"[^a-z0-9']", '', text.lower())


EXPR = re.compile(r"^(start|end|drop|next|\d+:(?:start|end|[a-z0-9']+>?))\s*([+-]\s*\d+(?:\.\d+)?)?$")


def when(tl, expr, nxt=None):
    """'3:mainoo' = when he starts to say Mainoo in line 3. '3:mainoo>' = when he has said it.
    Also: start, end, drop, next, '3:start', '3:end', and any of them with +0.3 or -0.2 seconds."""
    if isinstance(expr, (int, float)):
        return float(expr)
    m = EXPR.match(expr.strip().lower())
    if not m:
        raise ValueError(f'cannot read the time "{expr}"')
    name, plus = m.group(1), float((m.group(2) or '0').replace(' ', ''))
    if name in ('start', 'end', 'drop', 'next'):
        base = dict(start=0.0, end=tl['dur'], drop=tl['drop'], next=nxt)[name]
        return base + plus
    n, w = name.split(':')
    ws = [x for x in tl['words'] if x['scene'] == int(n) - 1]
    if not ws:
        raise ValueError(f'"{expr}": there is no line {n}')
    if w == 'start':
        return ws[0]['start'] + plus
    if w == 'end':
        return ws[-1]['end'] + plus
    hit = next((x for x in ws if _key(x['text']).startswith(w.rstrip('>'))), None)
    if hit is None:
        raise ValueError(f'"{expr}": that word is not in line {n}')
    return hit['end' if w.endswith('>') else 'start'] + plus
