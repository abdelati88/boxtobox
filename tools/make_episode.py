#!/usr/bin/env python3
"""One command from his recording to the finished Short.

  python3 tools/make_episode.py <episode.json> <job folder> <recording> [another recording ...] [--or <other episode.json> ...]

A later recording may hold only the lines he repeated. Writes <job folder>/episode.mp4 and result.json.
result.json has status "ready", "retake" (some lines are missing or unclear), "problem" (with a message for him)
or "other" (the last recording reads the script of another episode, one of those after --or).
"""
import os
import sys
import time

import numpy as np
import soundfile as sf

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import face
import listen
import photos
import sound
import timeline
from common import FPS, ROOT, SR, Stop, load, run, save


def read_sound(path, out):
    run('ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', path, '-vn', '-ac', '1', '-ar', SR, '-af', 'aresample=async=1:first_pts=0', '-c:a', 'pcm_s16le', out)
    y, _ = sf.read(out)
    if len(y) < 2 * SR or np.abs(y).max() < .003:
        raise Stop('التسجيل من غير صوت. اتأكد إن المايك شغال وسجّل تاني.')
    return y


def choose(recordings, lines):
    """The best take of every line. A line in a later recording replaces the earlier one if it is clear."""
    best, g = {}, None
    for src, y in enumerate(recordings):
        g = listen.letters(y)
        for take in listen.listen(y, lines, g=g)['takes']:
            old = best.get(take['line'])
            if old is None or take['clear'] or take['cost'] < old['cost']:
                best[take['line']] = dict(take, src=src)
    missing = [i for i in range(len(lines)) if i not in best]
    return [best[i] for i in sorted(best)], missing, g


def make(episode, job, videos, others=(), log=print):
    t0, pack = time.time(), load(episode)
    wide = bool(pack.get('wide'))                    # a part of the long video
    os.makedirs(job, exist_ok=True)
    lines = pack['lines']
    sounds = [read_sound(v, os.path.join(job, f'raw_{i}.wav')) for i, v in enumerate(videos)]
    takes, missing, last = choose(sounds, lines)
    log(f'{len(takes)} of {len(lines)} lines found ({time.time() - t0:.0f} s)')
    if missing and others and listen.share(last, lines) < .3:
        fit, other = max((listen.share(last, load(o)['lines']), o) for o in others)
        if fit >= .5:
            return dict(status='other', id=load(other)['id'])
    unclear = [t['line'] for t in takes if not t['clear']]
    if missing:
        return dict(status='retake', lines=[i + 1 for i in missing], unclear=[i + 1 for i in unclear])
    phrases = [dict(p, src=t['src']) for t in takes for p in t['phrases']]
    # face, and how late the picture is in every recording
    used, tracks, sync = sorted({p['src'] for p in phrases}), {}, []
    for s in used:
        tracks[s] = face.track(videos[s])
        mine = [p for p in phrases if p['src'] == s]
        late, info = face.delays(tracks[s][0], sorted(mine, key=lambda p: p['a']))
        for p, d in zip(sorted(mine, key=lambda p: p['a']), late):
            p['late'] = d
        sync.append(info)
    log(f'face and lips read ({time.time() - t0:.0f} s): {sync}')
    tl = timeline.place(phrases, pack.get('drop'), pack.get('pace'))
    save(os.path.join(job, 'timeline.json'), tl)
    v = sound.voice(sounds, tl)
    m, order = sound.music(tl, pack.get('music') if wide else None)
    levels = sound.mix(tl, v, m, os.path.join(job, 'mix.wav'), **(sound.LONG if wide else {}))
    log(f'sound mixed ({time.time() - t0:.0f} s): {levels}')
    n = int(round(tl['dur'] * FPS))
    where = {s: i for i, s in enumerate(used)}
    when = [(where[s], x) for s, x in (timeline.raw_time(tl, i / FPS) for i in range(n))]
    picture = face.cut([(videos[s], *tracks[s]) for s in used], when, os.path.join(job, 'face.mp4'), **(dict(side=face.BIG) if wide else {}))
    shut = [o + x - p['a'] for o, p in zip(tl['on'], phrases) for w in p['words'] for x in w['shut']]
    good, total = face.on_time(os.path.join(job, 'face.mp4'), shut) if shut else (0, 0)
    picture['lips_on_time'] = f'{good}/{total}'
    name = os.path.basename(os.path.abspath(job))
    props, play, seen = photos.picture(pack, tl, job, episode, face=f'job-{name}/face.mp4')
    save(os.path.join(job, 'photos.json'), seen)     # who took the photos: the text under the video needs it
    save(os.path.join(job, 'props.json'), props, compact=True)
    log(f'drawing planned ({time.time() - t0:.0f} s): {picture} {play}')
    run('node', os.path.join(ROOT, 'tools', 'render.mjs'), job)
    out = os.path.join(job, 'episode.mp4')
    run('ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', os.path.join(job, 'picture.mp4'), '-i', os.path.join(job, 'mix.wav'), '-map', '0:v', '-map', '1:a', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k', '-shortest', '-movflags', '+faststart', out)
    qa = run_qa(out, tl['dur'], '16:9' if wide else '9:16')
    log(f'finished ({time.time() - t0:.0f} s)')
    size = os.path.getsize(out) / 1e6
    notes = []
    if good < .7 * total:
        notes.append('lips')
    if unclear:
        notes.append('unclear')
    if size > 49 and not wide:
        notes.append('large')
    return dict(status='ready' if qa['ok'] else 'problem', message=None if qa['ok'] else 'الفيديو طلع بس الفحص الأخير وقفه: ' + '، '.join(qa['failed']), video=out, seconds=round(tl['dur'], 1), megabytes=round(size, 1),
                unclear=[i + 1 for i in unclear], notes=notes, photos=seen, sync=sync, levels=levels, music=order, picture=picture, play=play, qa=qa, took=round(time.time() - t0))


def run_qa(video, dur, aspect='9:16'):
    import subprocess
    p = subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'qa_video.py'), video, '--expect-duration', f'{dur:.3f}', '--aspect', aspect], capture_output=True, text=True)
    failed = [x[5:].split('  [')[0] for x in p.stdout.splitlines() if x.startswith('FAIL ')]
    if p.returncode and not failed:
        failed = [p.stderr.strip()[-200:] or 'the check did not run']
    return dict(ok=not failed, failed=failed)


def main(argv):
    if len(argv) < 3:
        raise SystemExit(__doc__)
    cut = argv.index('--or') if '--or' in argv else len(argv)
    episode, job, videos, others = argv[0], argv[1], argv[2:cut], argv[cut + 1:]
    try:
        r = make(episode, job, videos, others)
    except Stop as e:
        r = dict(status='problem', message=str(e))
    save(os.path.join(job, 'result.json'), r)
    print({k: v for k, v in r.items() if k != 'qa'})
    return 0 if r['status'] == 'ready' else 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
