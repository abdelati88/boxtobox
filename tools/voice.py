#!/usr/bin/env python3
"""Reads a script aloud before he records it, so he hears the tone, the pace and how the names sound.
It runs on this Mac with an open voice model (Kokoro), so it costs nothing and sends nothing away. The voice is never used in a video.

  python3 tools/voice.py <episode.json>    -> jobs/voice/<episode>-<version>/all.m4a, 1.m4a, 2.m4a ...
"""
import hashlib
import os
import shutil
import sys

import numpy as np

from common import ROOT, load, model, run

FOLDER = os.path.join(ROOT, 'jobs', 'voice')
VOICE, LANG, RATE = 'am_fenrir', 'en-us', 24000
KEEP = 25                                            # scripts whose voice stays on the disk


def plan(pack):
    """(text, speed, loudness, pause after it) of every line: a strong start, calm in the middle, slow before the goal, loud at the goal."""
    out, goal = [], pack['drop']['before']
    for i, x in enumerate(pack['lines']):
        text = x.get('say') or x['text']
        if i == goal:
            out.append((text.replace('.', '!'), .96, .95, .6))
        else:
            out.append((text, 1.0 if i == 0 else .86 if i == goal - 1 else .92, .95 if i == 0 else .8, .35 if i == goal - 1 else .6))
    return out


def folder(pack):
    version = hashlib.sha256(repr((VOICE, plan(pack))).encode()).hexdigest()[:8]
    return os.path.join(FOLDER, f'{pack["id"]}-{version}')


def file(pack, part='all'):
    return os.path.join(folder(pack), f'{part}.m4a')


def ready(pack):
    return os.path.exists(file(pack))


def write(y, out):
    import soundfile as sf
    sf.write(out + '.wav', y, RATE)
    run('ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', out + '.wav', '-af', 'loudnorm=I=-16:TP=-1.5:LRA=11', '-ar', '44100', '-c:a', 'aac', '-b:a', '96k', '-movflags', '+faststart', out)
    os.remove(out + '.wav')


def make(pack):
    """All sound files of a script. The folder appears only when everything in it is finished."""
    if ready(pack):
        return folder(pack)
    from kokoro_onnx import Kokoro
    speaker, tmp, whole = Kokoro(model('voice.onnx'), model('voices.bin')), folder(pack) + '.part', []
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    for n, (text, speed, loud, pause) in enumerate(plan(pack), 1):
        y, rate = speaker.create(text, voice=VOICE, speed=speed, lang=LANG)
        if rate != RATE or len(y) < .15 * RATE or not np.isfinite(y).all():
            raise RuntimeError(f'line {n} has no usable voice')
        y = y / np.abs(y).max() * loud
        write(np.r_[y, np.zeros(int(.15 * RATE), y.dtype)], os.path.join(tmp, f'{n}.m4a'))
        whole += [y, np.zeros(int(pause * RATE), y.dtype)]
    write(np.concatenate(whole), os.path.join(tmp, 'all.m4a'))
    shutil.rmtree(folder(pack), ignore_errors=True)
    os.replace(tmp, folder(pack))
    old = sorted((os.path.join(FOLDER, d) for d in os.listdir(FOLDER)), key=os.path.getmtime, reverse=True)[KEEP:]
    for d in old:
        shutil.rmtree(d, ignore_errors=True)
    return folder(pack)


if __name__ == '__main__':
    print(make(load(sys.argv[1])))
