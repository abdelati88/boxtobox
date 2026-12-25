"""His face: reads the raw video, finds how late the picture runs behind the sound, and cuts the face clip."""
import functools
import subprocess

import av
import cv2
import numpy as np
from scipy.ndimage import gaussian_filter1d

from common import FPS, Stop, model

SIDE = 480                      # the face clip is a 480 px square; the board shows it 400 px wide
BIG = 660                       # in the long video his face is big sometimes
WIDER = 1.64                    # crop size compared with the face height
LAGS = np.arange(-.24, .92, .02)


def frames(path):
    """Every picture of the video with its own time, the right way up."""
    with av.open(path) as box:
        s = box.streams.video[0]
        s.thread_type = 'AUTO'
        for f in box.decode(s):
            if f.time is None:
                continue
            im = f.to_ndarray(format='bgr24')
            turn = int(round(getattr(f, 'rotation', 0) or 0)) % 360
            if turn:
                im = cv2.rotate(im, {90: cv2.ROTATE_90_COUNTERCLOCKWISE, 180: cv2.ROTATE_180, 270: cv2.ROTATE_90_CLOCKWISE}[turn])
            yield float(f.time), im


def track(path):
    """One row per picture: time, lip gap, nose x, nose y, face height, brightness of the face."""
    import mediapipe as mp
    from mediapipe.tasks.python import BaseOptions, vision
    eye = vision.FaceLandmarker.create_from_options(vision.FaceLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=model('face.task')), running_mode=vision.RunningMode.VIDEO, num_faces=1))
    rows, last, size = [], -1.0, None
    for t, im in frames(path):
        size = im.shape[1], im.shape[0]
        row = [t] + [np.nan] * 5
        if t - last > .024:                          # 30 pictures a second are enough to follow lips
            k = 720 / max(im.shape[:2])
            small = cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) if k < 1 else im
            r = eye.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(small, cv2.COLOR_BGR2RGB)), int(t * 1000) + 1)
            last = t
            if r.face_landmarks:
                p = np.array([(q.x * im.shape[1], q.y * im.shape[0]) for q in r.face_landmarks[0]])
                h = np.linalg.norm(p[10] - p[152])
                x, y, d = int(p[1][0]), int(p[1][1]), int(h * .28)
                box = im[max(0, y - d):y + d, max(0, x - d):x + d]
                row = [t, np.linalg.norm(p[13] - p[14]) / h, p[1][0], p[1][1], h, cv2.cvtColor(box, cv2.COLOR_BGR2GRAY).mean() if box.size else np.nan]
        rows.append(row)
    eye.close()
    a = np.array(rows)
    seen = ~np.isnan(a[:, 1])
    if seen.sum() < .3 * len(a):
        raise Stop('وشك مش باين كويس في التسجيل. خلّي الكاميرا قدامك، والنور قدامك مش وراك.')
    return a, size


def delays(tr, phrases):
    """How late the picture is in every phrase. On M, B and P the lips must be shut, so we slide the picture until they are."""
    ok = ~np.isnan(tr[:, 1])
    lo, hi = np.percentile(tr[ok, 1], [5, 95])
    gap = lambda t: np.clip((np.interp(t, tr[ok, 0], tr[ok, 1]) - lo) / (hi - lo + 1e-9), 0, 1)
    cost, count = np.zeros((len(phrases), len(LAGS))), 0
    for i, p in enumerate(phrases):
        for m in (m for w in p['words'] for m in w['shut']):
            count += 1
            cost[i] += np.minimum((gap(m + LAGS - .02) + gap(m + LAGS) + gap(m + LAGS + .02)) / 3, .5)
    if count < 5:
        return [.04] * len(phrases), dict(events=count, sure=False)
    cost += .05 * np.abs(LAGS)                       # no evidence: stay near zero
    jump = np.minimum(.6 * np.abs(LAGS[:, None] - LAGS[None]) / .06, .9)     # the delay rarely changes in the middle
    total, back = cost[0], []
    for c in cost[1:]:
        k = np.argmin(total[:, None] + jump, 0)
        back.append(k)
        total = (total[:, None] + jump).min(0) + c
    k = [int(np.argmin(total))]
    for b in back[::-1]:
        k.append(int(b[k[-1]]))
    k = k[::-1]
    shut = [float(gap(m + LAGS[j])) for p, j in zip(phrases, k) for w in p['words'] for m in w['shut']]
    good = sum(x < .35 for x in shut)
    return [round(float(LAGS[j]) + .012, 3) for j in k], dict(events=count, closed_on_time=good, sure=good >= .7 * count)


def on_time(path, moments):
    """The last check, on the finished face clip: at how many M, B and P sounds are his lips really shut?"""
    tr, _ = track(path)
    ok = ~np.isnan(tr[:, 1])
    lo, hi = np.percentile(tr[ok, 1], [5, 95])
    gap = [min((np.interp(m + d, tr[ok, 0], tr[ok, 1]) - lo) / (hi - lo + 1e-9) for d in (-.033, 0, .033)) for m in moments]
    return int(sum(g < .35 for g in gap)), len(gap)


def _warp(im, flow, k):
    h, w = im.shape[:2]
    x, y = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    return cv2.remap(im, (x - k * flow[..., 0]).astype(np.float32), (y - k * flow[..., 1]).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def _look(tr, size):
    """Where to crop, and how much to lift the light, for one recording."""
    ok = ~np.isnan(tr[:, 1])
    t, (w, h) = tr[:, 0], size
    c = int(min(w, h, max(260, WIDER * float(np.nanmedian(tr[:, 4])))))
    rate = ok.sum() / (t[ok][-1] - t[ok][0])
    cx, cy = (np.interp(t, t[ok], gaussian_filter1d(tr[ok, k], .4 * rate)) for k in (2, 3))
    lum = np.nanmedian(tr[:, 5]) / 255               # lift a dark face towards the same brightness every day
    gamma = float(np.clip(np.log(.53) / np.log(np.clip(lum, .12, .9)), .70, 1.08))
    x = np.arange(256) / 255
    base = np.clip((255 * x ** gamma - 110) * 1.08 + 113, 0, 255)
    lut = np.stack([np.clip(base + k * (1 - x) ** 9, 0, 255) for k in (32, 19, 13)], 1).astype(np.uint8).reshape(1, 256, 3)
    x0 = np.clip(cx - c / 2, 0, w - c).round().astype(int)
    y0 = np.clip(cy - .672 * c, 0, h - c).round().astype(int)
    return dict(t=t, c=c, x0=x0, y0=y0, lut=lut, gamma=round(gamma, 2))


def cut(sources, when, out, side=SIDE):
    """sources: [(video path, track, size)]. when: for every picture of the episode, (source, moment of that raw video)."""
    looks = [_look(tr, size) for _, tr, size in sources]
    plan, need = [], [set() for _ in sources]
    for s, m in when:
        t = looks[s]['t']
        m = float(np.clip(m, t[0], t[-1]))
        j = int(np.clip(np.searchsorted(t, m, 'right') - 1, 0, len(t) - 2))
        need[s] |= {j, j + 1}
        plan.append((s, m, j))
    pics = {}
    # a part of the long video has 2000 big pictures: packed, they take a tenth of the memory
    pack = (lambda im: cv2.imencode('.jpg', im, [cv2.IMWRITE_JPEG_QUALITY, 97])[1]) if side > SIDE else (lambda im: im)
    get = functools.lru_cache(8)(lambda s, j: cv2.imdecode(pics[s, j], cv2.IMREAD_COLOR)) if side > SIDE else (lambda s, j: pics[s, j])
    for s, (path, _, _) in enumerate(sources):
        k = looks[s]
        for j, (_, im) in enumerate(frames(path)):
            if j in need[s]:
                im = im[k['y0'][j]:k['y0'][j] + k['c'], k['x0'][j]:k['x0'][j] + k['c']]
                pics[s, j] = pack(cv2.resize(im, (side, side), interpolation=cv2.INTER_AREA if k['c'] > side else cv2.INTER_CUBIC))
    dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    p = subprocess.Popen(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', f'{side}x{side}', '-r', str(FPS), '-i', '-',
                          '-c:v', 'libx264', '-crf', '13', '-preset', 'medium', '-pix_fmt', 'yuv420p', '-g', '15', out], stdin=subprocess.PIPE)
    filled = 0
    for s, m, j in plan:
        t = looks[s]['t']
        d, a, b = t[j + 1] - t[j], get(s, j), get(s, j + 1)
        if .05 < d < .6:                             # the camera skipped pictures here: draw the missing motion
            k = float((m - t[j]) / d)
            ga, gb = cv2.cvtColor(a, cv2.COLOR_BGR2GRAY), cv2.cvtColor(b, cv2.COLOR_BGR2GRAY)
            im = cv2.addWeighted(_warp(a, dis.calc(ga, gb, None), k), 1 - k, _warp(b, dis.calc(gb, ga, None), 1 - k), k, 0)
            filled += 1
        else:
            im = a if m - t[j] < d / 2 else b
        p.stdin.write(cv2.LUT(im, looks[s]['lut']).tobytes())
    p.stdin.close()
    if p.wait():
        raise RuntimeError('ffmpeg could not write the face clip')
    return dict(frames=len(plan), drawn_frames=filled, gamma=[k['gamma'] for k in looks])
