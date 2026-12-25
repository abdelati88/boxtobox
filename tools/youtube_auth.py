#!/usr/bin/env python3
"""One-time YouTube sign-in. The user signs in and clicks Allow in their own browser.

Needs ~/.config/box-to-box/youtube_client.json (OAuth client of type "Desktop app", downloaded by the user).
Saves only the refresh token to ~/.config/box-to-box/youtube_token.json (chmod 600), then prints the channel name.
"""
import base64, hashlib, http.server, json, os, secrets, sys, urllib.parse, urllib.request, webbrowser

CFG = os.path.expanduser(os.environ.get('B2B_CONFIG', '~/.config/box-to-box'))
CHANNEL = 'Box to Box'           # nothing is ever uploaded to another channel by mistake
CLIENT = os.path.join(CFG, 'youtube_client.json')
TOKEN = os.path.join(CFG, 'youtube_token.json')
SCOPES = 'https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly'


def client():
    if not os.path.exists(CLIENT):
        raise SystemExit('Missing ' + CLIENT + ' (download the Desktop OAuth client JSON and save it there).')
    with open(CLIENT) as f:
        d = json.load(f)
    c = d.get('installed') or d.get('web')
    if not c or not c.get('client_id'):
        raise SystemExit('The client file is not an OAuth client JSON.')
    return c


def post(url, data):
    req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode(),
                                 headers={'Content-Type': 'application/x-www-form-urlencoded'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def access_token():
    """Fresh access token from the saved refresh token (used by youtube_upload.py)."""
    c = client()
    with open(TOKEN) as f:
        t = json.load(f)
    return post(c.get('token_uri', 'https://oauth2.googleapis.com/token'),
                {'client_id': c['client_id'], 'client_secret': c.get('client_secret', ''),
                 'refresh_token': t['refresh_token'], 'grant_type': 'refresh_token'})['access_token']


def channel_name(token):
    req = urllib.request.Request('https://www.googleapis.com/youtube/v3/channels?part=snippet&mine=true',
                                 headers={'Authorization': 'Bearer ' + token})
    with urllib.request.urlopen(req, timeout=60) as r:
        items = json.load(r).get('items', [])
    return items[0]['snippet']['title'] if items else None


def main():
    c = client()
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
    state = secrets.token_urlsafe(24)
    got = {}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if q.get('state', [''])[0] == state and ('code' in q or 'error' in q):
                got.update({k: v[0] for k, v in q.items()})
                msg = 'تمام، ارجع للتيرمينال / Done, you can close this tab.'
            else:
                msg = 'Ignored.'
            self.send_response(200); self.send_header('Content-Type', 'text/plain; charset=utf-8'); self.end_headers()
            self.wfile.write(msg.encode())

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(('127.0.0.1', 0), H)
    redirect = f'http://127.0.0.1:{srv.server_port}/'
    url = c.get('auth_uri', 'https://accounts.google.com/o/oauth2/auth') + '?' + urllib.parse.urlencode({
        'client_id': c['client_id'], 'redirect_uri': redirect, 'response_type': 'code', 'scope': SCOPES,
        'access_type': 'offline', 'prompt': 'consent', 'state': state,
        'code_challenge': challenge, 'code_challenge_method': 'S256'})
    print('Opening Google sign-in in your browser. Choose the YouTube channel account and click Allow.', flush=True)
    print('If no tab opened, open this link:', url, flush=True)
    if '--no-browser' not in sys.argv:
        webbrowser.open(url)
    srv.timeout = 300
    while not got:
        srv.handle_request()
    srv.server_close()
    if 'error' in got:
        raise SystemExit('Sign-in cancelled: ' + got['error'])
    t = post(c.get('token_uri', 'https://oauth2.googleapis.com/token'),
             {'code': got['code'], 'client_id': c['client_id'], 'client_secret': c.get('client_secret', ''),
              'redirect_uri': redirect, 'grant_type': 'authorization_code', 'code_verifier': verifier})
    if not t.get('refresh_token'):
        raise SystemExit('Google did not return a refresh token; run again.')
    name = channel_name(t['access_token'])
    if name != CHANNEL:
        raise SystemExit(f'You signed in to "{name}". Run this again and choose "{CHANNEL}". Nothing was saved.')
    fd = os.open(TOKEN + '.tmp', os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as f:
        json.dump({'refresh_token': t['refresh_token'], 'scope': t.get('scope', SCOPES)}, f)
    os.replace(TOKEN + '.tmp', TOKEN)
    print('Connected to channel:', name)


if __name__ == '__main__':
    main()
