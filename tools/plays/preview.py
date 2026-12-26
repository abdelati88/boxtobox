#!/usr/bin/env python3
"""A quick look at an episode before he records it: one contact sheet, no face, no sound.
  python3 tools/plays/preview.py episodes/play-x.json out.jpg [seconds,seconds,...]"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, '..')]
import photos
import speak
from common import ROOT, load, run, save


def preview(episode, out, at=None, columns=8, width=300):
    pack = episode if isinstance(episode, dict) else load(episode)
    if pack.get('wide'):
        columns, width = 4, 480
    tl = speak.pretend(pack)
    job = os.path.join(ROOT, 'jobs', 'preview-' + pack['id'])
    props, info, _ = photos.picture(pack, tl, job, None if isinstance(episode, dict) else episode)
    save(os.path.join(job, 'props.json'), props, compact=True)
    if not at:                                       # two looks at every line, plus the key moment
        at = [t for i in range(len(pack['lines'])) for ws in [[w for w in tl['words'] if w['scene'] == i]] for t in (ws[0]['start'] + .35, ws[-1]['end'] - .05)] + ([tl['drop'] + .1] if tl['drop'] else []) + [tl['dur'] - .2]
    frames = sorted({int(t * 30) for t in at})
    run('node', os.path.join(ROOT, 'tools', 'render.mjs'), job, ','.join(map(str, frames)), str(width))
    files = [os.path.join(job, 'stills', f'{f:04d}.jpeg') for f in frames]
    rows = -(-len(files) // columns)
    with open(os.path.join(job, 'list.txt'), 'w') as f:
        f.writelines(f"file '{x}'\nduration 1\n" for x in files + files[-1:])      # ffmpeg drops the last one
    run('ffmpeg', '-nostdin', '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', os.path.join(job, 'list.txt'), '-vf', f'fps=1,tile={columns}x{rows}:padding=4', '-frames:v', '1', out)
    print(pack['id'], f"{tl['dur']:.1f} s, key moment {tl['drop'] or 0:.1f} s,", len(tl['words']), 'words, fastest', info['fastest'], '| out of picture:', info['out_of_picture'])


if __name__ == '__main__':
    preview(sys.argv[1], sys.argv[2], [float(x) for x in sys.argv[3].split(',')] if len(sys.argv) > 3 else None)
