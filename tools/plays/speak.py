"""A stand-in reader, so an episode can be checked before he records it: his usual speed (2.5 words a second), no sound."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import timeline


def pretend(pack, rate=1.0):
    t, phrases = .5, []
    for i, line in enumerate(pack['lines']):
        ws, start = [], t
        for shown, said in zip(line['text'].split(), (line.get('say') or line['text']).split()):
            d = (.13 + .052 * len(said.strip('.,?!'))) / rate
            ws.append(dict(text=shown, a=round(t, 3), b=round(t + d, 3), shut=[]))
            t += d + (.16 if shown[-1] in '.,?!:' else .02)
        phrases.append(dict(line=i, words=ws, a=round(start, 3), b=round(ws[-1]['b'], 3)))
        t += .6
    return timeline.place(phrases, pack.get('drop'), pack.get('pace'))
