#!/usr/bin/env python3
"""Links the YouTube channel once. The owner signs in and presses Allow in the browser; nobody types a password here.

  http://localhost:8799/youtube          the normal way, served by the factory (see page.py)
  python3 tools/youtube_auth.py --pick   moves the key file that Google gave from Downloads to the private folder

Kept in ~/.config/box-to-box/ (only this user can read it): youtube_client.json (the key) and youtube_token.json (the link).
"""
import base64
import glob
import hashlib
import json
import os
import secrets
import shutil
import sys
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import Stop

CFG = os.path.expanduser(os.environ.get('B2B_CONFIG', '~/.config/box-to-box'))
CHANNEL = 'Box to Box'                               # nothing is ever uploaded to another channel by mistake
PROJECT = 'box-to-box'                               # the Google project that made the key
CLIENT = os.path.join(CFG, 'youtube_client.json')
TOKEN = os.path.join(CFG, 'youtube_token.json')
SCOPES = 'https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly'


def client():
    if not os.path.exists(CLIENT):
        raise Stop('مفتاح يوتيوب مش موجود على الماك.')
    with open(CLIENT) as f:
        c = json.load(f).get('installed')
    if not c or not c.get('client_id'):
        raise Stop('ملف مفتاح يوتيوب مش مظبوط.')
    return c


def private(path, data):
    os.makedirs(CFG, mode=0o700, exist_ok=True)
    fd = os.open(path + '.tmp', os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as f:
        json.dump(data, f)
    os.replace(path + '.tmp', path)


def post(url, data):
    req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode(), headers={'Content-Type': 'application/x-www-form-urlencoded'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def _exchange(c, **data):
    return post(c.get('token_uri', 'https://oauth2.googleapis.com/token'), dict(client_id=c['client_id'], client_secret=c.get('client_secret', ''), **data))


def access_token():
    """Fresh access token from the saved link (used by youtube_upload.py)."""
    with open(TOKEN) as f:
        t = json.load(f)
    return _exchange(client(), refresh_token=t['refresh_token'], grant_type='refresh_token')['access_token']


def channel_name(token):
    req = urllib.request.Request('https://www.googleapis.com/youtube/v3/channels?part=snippet&mine=true', headers={'Authorization': 'Bearer ' + token})
    with urllib.request.urlopen(req, timeout=60) as r:
        items = json.load(r).get('items', [])
    return items[0]['snippet']['title'] if items else None


def begin(redirect):
    """(Google's page, what finish() needs to know)"""
    c, keep = client(), dict(state=secrets.token_urlsafe(24), verifier=secrets.token_urlsafe(64), redirect=redirect)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(keep['verifier'].encode()).digest()).rstrip(b'=').decode()
    return c.get('auth_uri', 'https://accounts.google.com/o/oauth2/auth') + '?' + urllib.parse.urlencode(dict(
        client_id=c['client_id'], redirect_uri=redirect, response_type='code', scope=SCOPES, access_type='offline', prompt='select_account consent',
        state=keep['state'], code_challenge=challenge, code_challenge_method='S256')), keep


def finish(keep, state, code, error=''):
    """Google sent the owner back here. Saves the link only if it is the right channel."""
    if not keep or not secrets.compare_digest(keep['state'], state):
        raise Stop('الصفحة دي قديمة. افتح الرابط من الأول.')
    if error or not code:
        raise Stop('الربط اتلغى. لو عايز تعيده افتح نفس الرابط.')
    try:
        t = _exchange(client(), code=code, redirect_uri=keep['redirect'], grant_type='authorization_code', code_verifier=keep['verifier'])
        name = channel_name(t['access_token'])
    except urllib.error.HTTPError as e:
        print('youtube link:', e.code, e.read()[:300], flush=True)
        raise Stop('Google رفض الربط. لازم تعلّم على كل الموافقات في صفحته. جرّب تاني.')
    if not t.get('refresh_token') or 'youtube.upload' not in t.get('scope', ''):
        raise Stop('ناقص موافقة. افتح الرابط تاني وعلّم على كل الاختيارات.')
    if name != CHANNEL:
        raise Stop(f'انت اخترت قناة "{name or "من غير اسم"}". افتح الرابط تاني واختار قناة {CHANNEL}. محفظتش حاجة.')
    private(TOKEN, dict(refresh_token=t['refresh_token'], scope=t['scope']))
    return name


def pick(folder='~/Downloads'):
    """Google's key file lands in Downloads. The background service may not read that folder, so the installer moves the file."""
    if os.path.exists(CLIENT):
        return print('مفتاح يوتيوب موجود ✓')
    for path in sorted(glob.glob(os.path.join(os.path.expanduser(folder), 'client_secret*.json')), key=os.path.getmtime, reverse=True):
        try:
            with open(path) as f:
                ours = json.load(f).get('installed', {}).get('project_id', '').startswith(PROJECT)
        except (OSError, ValueError, AttributeError):
            continue
        if ours:
            os.makedirs(CFG, mode=0o700, exist_ok=True)
            shutil.move(path, CLIENT)
            os.chmod(CLIENT, 0o600)
            return print('مفتاح يوتيوب اتحط في مكانه ✓')
    print('مفتاح يوتيوب مش في Downloads. النشر من البوت هيستنى لحد ما نحطه، وكل الباقي شغال.')


if __name__ == '__main__':
    pick() if '--pick' in sys.argv else print('http://localhost:8799/youtube')
