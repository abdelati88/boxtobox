#!/usr/bin/env python3
"""Puts the finished parts of the long video together. Nothing is encoded twice: the pictures are only lined up, the sound is written once.

  python3 tools/join.py <week.json> <jobs folder> <out: path without ending>

Writes <out>.mp4 (for YouTube), <out>.preview.mp4 (small enough for Telegram), <out>.jpg (the preview picture) and <out>.json with
status "ready" or "problem", the length, and when every chapter begins.
"""
import json
import os
import subprocess
import sys

import cv2
import numpy as np
import soundfile as sf

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, 'auto'), os.path.join(HERE, 'plays')]
import direct
import face
import speak
import wide
from common import FPS, ROOT, SR, load, run, save

SMALL = 44e6                                         # Telegram takes at most 50 MB from a bot


def probe(path, stream='v:0'):
    q = json.loads(run('ffprobe', '-v', 'error', '-select_streams', stream, '-show_entries', 'stream=codec_name,width,height,duration,nb_frames,avg_frame_rate', '-of', 'json', path))['streams']
    return q[0] if q else None


def clock(seconds):
    return f'{int(seconds) // 60}:{int(seconds) % 60:02d}'


def sound(folders, frames, out):
    """The mixes after each other. Each one starts exactly with its own picture."""
    with sf.SoundFile(out, 'w', SR, 2, 'PCM_24') as f:
        for folder, n in zip(folders, frames):
            x, _ = sf.read(os.path.join(folder, 'mix.wav'), always_2d=True)
            want = n * SR // FPS
            x = np.pad(x, ((0, max(0, want - len(x))), (0, 0)))[:want]
            k = int(.004 * SR)                       # no click where two parts meet
            x[:k] *= np.linspace(0, 1, k)[:, None]
            x[-k:] *= np.linspace(1, 0, k)[:, None]
            f.write(x)


def portrait(clip, out):
    """A picture of him with his mouth shut and his eyes open."""
    rows, _ = face.track(clip)
    gap = np.where(np.isnan(rows[:, 1]), 9, rows[:, 1])
    quiet = np.flatnonzero(gap <= np.percentile(gap, 20))[::3]
    box, best = cv2.VideoCapture(clip), (-1, None)
    for i in quiet[:80]:
        box.set(cv2.CAP_PROP_POS_FRAMES, int(i))
        ok, im = box.read()
        if ok:
            h, w = im.shape[:2]
            eyes = cv2.cvtColor(im[int(.36 * h):int(.56 * h), int(.2 * w):int(.8 * w)], cv2.COLOR_BGR2GRAY)
            sharp = cv2.Laplacian(eyes, cv2.CV_64F).var()          # open eyes have more edges than shut ones
            if sharp > best[0]:
                best = (sharp, im)
    if best[1] is None:
        raise RuntimeError('no picture of him')
    cv2.imwrite(out, best[1], [cv2.IMWRITE_JPEG_QUALITY, 95])


def moment(pack):
    """The run that the first chapter is about: the last metres of it, close to the camera, below the big words."""
    q, _ = direct.props(pack, speak.pretend(pack))
    runs = [s for s in q['show'] if s['k'] in ('arrow', 'run') and s['who'] != 'ball']
    s = next((s for s in reversed(runs) if s['k'] == 'arrow'), runs[-1])
    scene = q['sets'][0]['scene']
    track = next(p['p'] for p in scene['players'] if p['id'] == s['who'])
    ms = np.linspace(s['m0'], s['m1'], 60)
    way = np.array([direct.at(track, scene, m)[:2] for m in ms])
    left = np.r_[np.hypot(*np.diff(way, axis=0).T)[::-1].cumsum()[::-1], 0]
    k = int(np.argmax(left <= 9))                    # nine metres before he arrives
    pts = np.r_[way[k:], way[-1:] + (0, 1.5)]
    look, D, el = wide.Part.fit(pts, least=22, most=70, flat=33, safe=(230, 1010, 690, 985), aim=(620, 850))
    show = [{'k': 'ring', 'who': s['who'], 'from': -9, 'to': 99, 'solid': True}, {'k': 'arrow', 'who': s['who'], 'm0': float(ms[k]), 'm1': float(s['m1']), 'width': 26, 'from': -9, 'to': 99}]
    return dict(q, frames=1, cam=[[float(look[0]), float(look[1]), float(D), float(el), 0.0]], match=[float(ms[k])], set=None, cuts=[], drop=None, words=[], show=show, cta=None, tag=None)


def thumbnail(week, parts, folders, out):
    """The preview picture for YouTube: big words, the run that nobody saw, and his face."""
    job = os.path.join(os.path.dirname(folders[0]), week['id'] + '-thumb')
    os.makedirs(job, exist_ok=True)
    portrait(os.path.join(folders[0], 'face.mp4'), os.path.join(job, 'face.jpg'))
    save(os.path.join(job, 'props.json'), dict(moment(parts[1]), thumb=week['thumb'], face=f'job-{week["id"]}/face.jpg'), compact=True)
    run('node', os.path.join(ROOT, 'tools', 'render.mjs'), job, '0', '1280')
    os.replace(os.path.join(job, 'stills', '0000.jpeg'), out)


def join(week_file, jobs, out):
    week = load(week_file)
    parts = [load(os.path.join(os.path.dirname(os.path.abspath(week_file)), i + '.json')) for i in week['parts']]
    folders = [os.path.join(jobs, i) for i in week['parts']]
    pictures = [os.path.join(f, 'picture.mp4') for f in folders]
    seen = [probe(p) for p in pictures]
    if len({(q['width'], q['height'], q['avg_frame_rate'], q['codec_name']) for q in seen}) != 1:
        raise RuntimeError('the parts were made in different sizes')
    frames = [int(q['nb_frames']) for q in seen]
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    rows, wav = out + '.txt', out + '.wav'
    with open(rows, 'w', encoding='utf-8') as f:
        f.writelines(f"file '{os.path.abspath(p)}'\nduration {n / FPS:.6f}\n" for p, n in zip(pictures, frames))
    sound(folders, frames, wav)
    run('ffmpeg', '-nostdin', '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', rows, '-i', wav, '-map', '0:v', '-map', '1:a', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '256k', '-movflags', '+faststart', out + '.mp4')
    dur = sum(frames) / FPS
    rate = int(min(1_300_000, SMALL * 8 / dur - 110_000))
    run('ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', out + '.mp4', '-vf', 'scale=960:-2', '-c:v', 'libx264', '-preset', 'veryfast', '-b:v', rate, '-maxrate', int(rate * 1.4), '-bufsize', rate * 3, '-c:a', 'aac', '-b:a', '96k', '-movflags', '+faststart', out + '.preview.mp4')
    thumbnail(week, parts, folders, out + '.jpg')
    os.remove(rows)
    os.remove(wav)
    v, a, bad = probe(out + '.mp4'), probe(out + '.mp4', 'a:0'), []
    if int(v['nb_frames']) != sum(frames) or abs(float(v['duration']) - dur) > .1:
        bad.append('pictures are missing')
    if not a or abs(float(a['duration']) - dur) > .2:
        bad.append('the sound has another length')
    errors = subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-i', out + '.preview.mp4', '-f', 'null', '-'], capture_output=True, text=True).stderr.strip()
    if errors:
        bad.append(errors[-200:])
    starts = [sum(frames[:i]) / FPS for i in range(len(frames))]
    return dict(status='problem' if bad else 'ready', problems=bad, seconds=round(dur, 1), megabytes=round(os.path.getsize(out + '.mp4') / 1e6), preview_megabytes=round(os.path.getsize(out + '.preview.mp4') / 1e6, 1),
                chapters=[f'{clock(t)} {name}' for t, name in zip(starts, week['chapters'])])


if __name__ == '__main__':
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    r = join(*sys.argv[1:])
    save(sys.argv[3] + '.json', r)
    print(r)
    sys.exit(0 if r['status'] == 'ready' else 2)
