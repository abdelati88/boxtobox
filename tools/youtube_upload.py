#!/usr/bin/env python3
"""Upload ONE approved video to YouTube using its local upload package. Never uploads twice.

Usage: python3 tools/youtube_upload.py <job> <rev> [private|unlisted|public]   (default: private)
Reads  out/<job>_v<rev>.mp4 + out/<job>_v<rev>.upload.json
Writes out/<job>_v<rev>.youtube.json (receipt). If a receipt exists, it refuses to upload again.
When out/<job>_v<rev>.jpg exists it becomes the preview picture; YouTube allows that only to channels with a confirmed phone number.
"""
import http.client, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from youtube_auth import access_token  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CATEGORY = '17'  # Sports


def clean(s, n):
    return re.sub(r'[<>]', '', str(s or '')).strip()[:n]  # YouTube rejects < and >


def build_body(pkg, privacy):
    lang = 'en' if pkg.get('language') == 'en' else 'ar'
    desc = clean(pkg.get('description', ''), 4900)
    if pkg.get('short', True) and '#shorts' not in desc.lower():      # the long video of the week is no Short
        desc = (desc + '\n#Shorts').strip()
    tags = [t.lstrip('#') for t in pkg.get('hashtags', []) if t.lstrip('#')][:10]
    return {'snippet': {'title': clean(pkg['title'], 100), 'description': desc, 'tags': tags, 'categoryId': CATEGORY,
                        'defaultLanguage': lang, 'defaultAudioLanguage': lang},
            'status': {'privacyStatus': privacy, 'selfDeclaredMadeForKids': False}}


CHUNK = 4 * 1024 * 1024  # must be a multiple of 256 KiB
RETRIES = 6
RETRY_WAIT = 2


def _put(location, body, headers, timeout=120):
    u = urllib.parse.urlsplit(location)
    conn = (http.client.HTTPSConnection if u.scheme == 'https' else http.client.HTTPConnection)(u.netloc, timeout=timeout)
    try:
        conn.request('PUT', u.path + ('?' + u.query if u.query else ''), body=body, headers=headers)
        r = conn.getresponse()
        return r.status, {k.lower(): v for k, v in r.getheaders()}, r.read()
    finally:
        conn.close()


def _next_offset(headers):
    m = re.fullmatch(r'bytes=0-(\d+)', headers.get('range', ''))
    return int(m.group(1)) + 1 if m else 0


def query_offset(location, size):
    """Ask YouTube how many bytes it already has. Returns an int offset, or the finished video dict."""
    st, h, data = _put(location, b'', {'Content-Length': '0', 'Content-Range': f'bytes */{size}'}, timeout=60)
    if st in (200, 201):
        return json.loads(data)
    if st == 308:
        return _next_offset(h)
    raise SystemExit(f'YouTube upload session is gone (HTTP {st}); check YouTube Studio before uploading again')


def send_file(location, video, size, offset):
    """Send the file in chunks; on a dropped connection ask YouTube where it stopped and continue from there."""
    if isinstance(offset, dict):
        return offset
    failures = 0
    with open(video, 'rb') as f:
        while True:
            f.seek(offset)
            data = f.read(CHUNK)
            try:
                st, h, body = _put(location, data, {'Content-Type': 'video/mp4', 'Content-Length': str(len(data)),
                                                    'Content-Range': f'bytes {offset}-{offset + len(data) - 1}/{size}'})
                if st in (200, 201):
                    return json.loads(body)
                if st == 308:
                    offset, failures = _next_offset(h), 0
                    print(f'  sent {offset * 100 // size}%')
                    continue
                if st < 500:
                    raise SystemExit(f'YouTube refused the upload (HTTP {st}): {body[:300]!r}')
            except (OSError, http.client.HTTPException) as e:  # broken pipe, reset, timeout ...
                print('  connection problem:', e)
            failures += 1
            if failures > RETRIES:
                raise SystemExit('The internet kept dropping during the upload. Run the same upload again later: it resumes.')
            time.sleep(min(60, RETRY_WAIT ** failures))
            try:
                offset = query_offset(location, size)
            except (OSError, http.client.HTTPException):
                continue
            if isinstance(offset, dict):
                return offset


def thumbnail(video_id, picture):
    """None when YouTube took the picture, otherwise why not. The video is there in any case."""
    with open(picture, 'rb') as f:
        data = f.read()
    try:
        req = urllib.request.Request('https://www.googleapis.com/upload/youtube/v3/thumbnails/set?uploadType=media&videoId=' + urllib.parse.quote(video_id), data=data,
                                     headers={'Authorization': 'Bearer ' + access_token(), 'Content-Type': 'image/jpeg'})
        urllib.request.urlopen(req, timeout=120).close()
    except urllib.error.HTTPError as e:
        return f'HTTP {e.code}: ' + e.read().decode(errors='replace')[:200]
    except (OSError, SystemExit) as e:
        return str(e)[:200]


def upload(job, rev, privacy='private'):
    if not re.fullmatch(r'[a-z0-9-]{1,60}', job) or not str(rev).isdigit():
        raise SystemExit('bad job/rev')
    if privacy not in ('private', 'unlisted', 'public'):
        raise SystemExit('privacy must be private, unlisted or public')
    base = os.path.join(ROOT, 'out', f'{job}_v{rev}')
    video, pkg_path, receipt = base + '.mp4', base + '.upload.json', base + '.youtube.json'
    for p in (video, pkg_path):
        if not os.path.exists(p):
            raise SystemExit('missing ' + p)
    size = os.path.getsize(video)
    if os.path.exists(receipt):
        with open(receipt) as f:
            r = json.load(f)
        if r.get('videoId'):
            print(json.dumps({'already_uploaded': True, **r}, ensure_ascii=False)); return r
        if not r.get('session'):
            raise SystemExit('A previous upload of this video did not finish cleanly. Check YouTube Studio before retrying; '
                             'then move ' + receipt + ' aside only if the video is not there.')
        location, privacy = r['session'], r.get('privacy', privacy)  # resume the SAME YouTube video, never a new one
        print('resuming the unfinished upload of', job, 'v' + str(rev))
        res = send_file(location, video, size, query_offset(location, size))
    else:
        with open(pkg_path) as f:
            pkg = json.load(f)
        body = json.dumps(build_body(pkg, privacy)).encode()
        token = access_token()
        # Mark as started BEFORE sending, so a crash can never lead to a silent duplicate upload.
        started = {'job': job, 'revision': int(rev), 'state': 'started', 'privacy': privacy}
        with open(receipt, 'x') as f:
            json.dump(started, f)
        req = urllib.request.Request(
            'https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status', data=body,
            headers={'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json; charset=UTF-8',
                     'X-Upload-Content-Type': 'video/mp4', 'X-Upload-Content-Length': str(size)})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                location = r.headers['Location']
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors='replace')[:500]
            if e.code < 500:
                os.remove(receipt)  # rejected before any upload started: safe to retry later
            raise SystemExit(f'YouTube refused the upload (HTTP {e.code}): {detail}')
        with open(receipt, 'w') as f:  # keep the session so a broken connection can resume instead of duplicating
            json.dump({**started, 'session': location}, f)
        res = send_file(location, video, size, 0)
    out = {'job': job, 'revision': int(rev), 'state': 'uploaded', 'videoId': res['id'], 'privacy': privacy,
           'url': 'https://youtu.be/' + res['id'], 'title': res['snippet']['title']}
    if os.path.exists(base + '.jpg'):
        out['thumbnail'] = thumbnail(res['id'], base + '.jpg') or 'ok'
    with open(receipt, 'w') as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(json.dumps(out, ensure_ascii=False))
    return out


if __name__ == '__main__':
    a = sys.argv[1:]
    if len(a) < 2:
        raise SystemExit(__doc__)
    upload(a[0], a[1], a[2] if len(a) > 2 else 'private')
