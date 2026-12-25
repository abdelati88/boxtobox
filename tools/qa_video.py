#!/usr/bin/env python3
"""Delivery gate for a rendered ad. Usage: python3 qa_video.py video.mp4 [--expect-duration S] [--aspect 9:16]
FAIL = do not deliver. Checks: format, audio presence/level/clipping, glitch frames, keyframe spacing, audio/video length match."""
import json, subprocess, sys
import numpy as np

F = sys.argv[1]
args = sys.argv[2:]
exp_dur = float(args[args.index('--expect-duration') + 1]) if '--expect-duration' in args else None
aspect = args[args.index('--aspect') + 1] if '--aspect' in args else '9:16'
res = []
def chk(name, ok, detail=''):
    res.append((name, ok, detail)); print(('PASS ' if ok else 'FAIL ') + name + (f'  [{detail}]' if detail else ''))
def run(*a): return subprocess.run(a, capture_output=True, text=True).stdout
info = json.loads(run('ffprobe', '-v', 'error', '-show_entries', 'stream=codec_type,codec_name,width,height,r_frame_rate,duration,profile,pix_fmt', '-of', 'json', F))['streams']
v = next(s for s in info if s['codec_type'] == 'video'); a = next((s for s in info if s['codec_type'] == 'audio'), None)
w, h = int(v['width']), int(v['height']); aw, ah = map(int, aspect.split(':'))
chk('resolution/aspect', abs(w / h - aw / ah) < 0.01 and min(w, h) >= 1080, f'{w}x{h}')
chk('codec h264 + yuv420p', v['codec_name'] == 'h264' and v['pix_fmt'] == 'yuv420p', f"{v['codec_name']} {v['pix_fmt']}")
fr = v['r_frame_rate'].split('/'); fps = int(fr[0]) / int(fr[1]); chk('fps 30', abs(fps - 30) < 0.5, f'{fps:.2f}')
vd = float(v['duration'])
if exp_dur: chk('duration matches plan', abs(vd - exp_dur) < 0.2, f'{vd:.2f}s vs {exp_dur}s')
chk('audio stream present', a is not None)
if a is not None:
    ad = float(a['duration']); chk('audio/video length match (<0.2s)', abs(ad - vd) < 0.2, f'a={ad:.2f} v={vd:.2f}')
    raw = subprocess.run(['ffmpeg', '-loglevel', 'error', '-i', F, '-ac', '1', '-ar', '16000', '-f', 's16le', '-'], capture_output=True).stdout
    x = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
    peak = 20 * np.log10(np.abs(x).max() + 1e-9); rms = 20 * np.log10(np.sqrt((x ** 2).mean()) + 1e-9)
    chk('no clipping (peak <= -1 dB)', peak <= -1.0, f'peak {peak:.1f} dB')
    chk('loudness reasonable (rms -26..-14 dB)', -26 <= rms <= -14, f'rms {rms:.1f} dB')
    win = 16000; e = np.sqrt(np.convolve(x ** 2, np.ones(win) / win, 'same')[::win]); sil = 0; mx = 0
    for q in e:
        sil = sil + 1 if q < 0.003 else 0; mx = max(mx, sil)
    chk('no dead-air > 2.5 s', mx <= 2.5, f'longest {mx}s')
# glitch frames
W, H = (135, 240) if ah > aw else (240, 135)
raw = subprocess.run(['ffmpeg', '-loglevel', 'error', '-i', F, '-vf', f'scale={W}:{H}:flags=area,format=gray', '-f', 'rawvideo', '-'], capture_output=True).stdout
fr_ = np.frombuffer(raw, np.uint8).reshape(-1, H, W).astype(np.float32)
d = np.abs(fr_[1:] - fr_[:-1]).mean(axis=(1, 2)); bad = []
for i in range(1, len(fr_) - 1):
    p_, n_ = d[i - 1], d[i]; nb = np.abs(fr_[i + 1] - fr_[i - 1]).mean()
    if p_ > 6 and n_ > 6 and nb < 0.45 * min(p_, n_): bad.append(round(i / fps, 2))
chk('0 glitch frames (render with official headless shell)', len(bad) == 0, f'{len(bad)} at {bad[:6]}')
# frozen stretches (nothing moves > 2.5 s) — reels need constant life
still = 0; mx = 0
for q in d:
    still = still + 1 if q < 0.05 else 0; mx = max(mx, still)
chk('no frozen stretch > 2.5 s', mx / fps <= 2.5, f'longest {mx / fps:.1f}s')
fj = json.loads(run('ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'frame=pts_time,key_frame', '-of', 'json', F))['frames']
kf = [float(x['pts_time']) for x in fj if x.get('key_frame') == 1 and 'pts_time' in x]
chk('keyframe every <= 2 s (re-encode with -g 30)', len(kf) > 1 and max(b - a_ for a_, b in zip(kf, kf[1:])) <= 2.0, f'max gap {max([b - a_ for a_, b in zip(kf, kf[1:])] or [0]):.1f}s')
print('\nRESULT:', 'OK to deliver' if all(r[1] for r in res) else 'DO NOT DELIVER — fix FAIL items')
sys.exit(0 if all(r[1] for r in res) else 1)
