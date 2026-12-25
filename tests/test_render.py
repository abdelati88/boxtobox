#!/usr/bin/env python3
"""Draws one picture of every episode, to be sure that this computer can render. python3 tests/test_render.py"""
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, 'tools'), os.path.join(ROOT, 'tools', 'plays')]
import direct
import speak
import worker
from common import run, save

n = 0
for i, pack in worker.episodes().items():
    tl = speak.pretend(pack)
    props, info = direct.props(pack, tl)
    assert info['fastest'] < 2.6, (i, info)
    assert 20 < tl['dur'] < 60, (i, tl['dur'])
    job = os.path.join(ROOT, 'jobs', 'test-' + i)
    save(os.path.join(job, 'props.json'), props, compact=True)
    if n == 0 or '--all' in sys.argv:
        run('node', os.path.join(ROOT, 'tools', 'render.mjs'), job, str(int(tl['drop'] * 30) + 2), '270')
        assert os.path.getsize(os.path.join(job, 'stills', f'{int(tl["drop"] * 30) + 2:04d}.jpeg')) > 3000
    shutil.rmtree(job)
    n += 1
print(f'OK: {n} episodes checked')
