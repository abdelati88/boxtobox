#!/usr/bin/env python3
"""Draws one picture of every episode, to be sure that this computer can render. python3 tests/test_render.py"""
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, 'tools'), os.path.join(ROOT, 'tools', 'plays')]
import cv2
import direct
import numpy as np
import speak
import worker
from common import run, save

n = 0
for i, pack in worker.episodes().items():
    tl = speak.pretend(pack)
    job = os.path.join(ROOT, 'jobs', 'test-' + i)
    props, info = direct.props(pack, tl)
    if n == 0:                                       # one with a photo: any picture will do
        os.makedirs(job, exist_ok=True)
        cv2.imwrite(os.path.join(job, 'photo_x.jpg'), np.full((90, 90, 3), 200, np.uint8))
        src = f'job-test-{i}/photo_x.jpg'
        props['photos'] = ['photo_x.jpg']
        props['show'] += [{'k': 'hero', 'from': 0, 'to': 99, 'photo': src, 'text': 'A. Name', 'sub': '1–0'}, {'k': 'man', 'from': 0, 'to': 99, 'photo': src, 'text': 'Name'}]
    assert info['fastest'] < 2.6, (i, info)
    assert 20 < tl['dur'] < 60, (i, tl['dur'])
    save(os.path.join(job, 'props.json'), props, compact=True)
    if n == 0 or '--all' in sys.argv:
        run('node', os.path.join(ROOT, 'tools', 'render.mjs'), job, str(int(tl['drop'] * 30) + 2), '270')
        assert os.path.getsize(os.path.join(job, 'stills', f'{int(tl["drop"] * 30) + 2:04d}.jpeg')) > 3000
    shutil.rmtree(job)
    n += 1
print(f'OK: {n} episodes checked')
