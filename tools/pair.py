#!/usr/bin/env python3
"""Connects this Mac to the bot. The Mac makes its own secret key; the owner approves it with one button in Telegram.
Usage: python3 tools/pair.py https://<n8n address>/webhook/<secret word>"""
import json
import os
import secrets
import socket
import subprocess
import sys
import time
import urllib.error

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bot

PATH = os.path.join(bot.CONFIG, 'worker.json')
BOT = 'https://t.me/boxtobox_factory_bot'


def works(cfg):
    try:
        bot.Line(cfg).ask('pull', dict(seen=0, next=None))
        return True
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            return False
        raise


def main():
    base = sys.argv[1].rstrip('/') if len(sys.argv) > 1 else ''
    if os.path.exists(PATH):
        cfg = bot.config()
        if base in ('', cfg['base']) and works(cfg):
            print('الماك مربوط بالبوت بالفعل ✓')
            return
        base = base or cfg['base']
    if not base.startswith('https://') and not base.startswith('http://127.0.0.1'):
        raise SystemExit('محتاج رابط n8n. انسخ الأمر كامل زي ما Claude كتبهولك.')
    # A bot may not write to someone who never pressed Start, so that comes first.
    print(f'\n   1. Open {BOT} and press Start.\n      افتح البوت ودوس Start.\n\n   2. Come back here and press Enter.\n      ارجع هنا ودوس Enter.', flush=True)
    if sys.platform == 'darwin':
        subprocess.run(['open', BOT])
    try:
        input()
    except EOFError:
        pass
    cfg = dict(base=base, key=secrets.token_urlsafe(32))
    code = bot.Line(cfg).ask('pair', dict(key=cfg['key'], name=socket.gethostname().removesuffix('.local')))['code']
    print(f'\n   Number: {code}\n   لو نفس الرقم وصلك في البوت، دوس "أيوه".\n', flush=True)
    for _ in range(200):
        time.sleep(3)
        if works(cfg):
            break
    else:
        raise SystemExit('عدّت 10 دقايق ومحدش وافق. شغّل نفس الأمر تاني.')
    os.makedirs(bot.CONFIG, mode=0o700, exist_ok=True)
    os.chmod(bot.CONFIG, 0o700)
    fd = os.open(PATH + '.tmp', os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as f:
        json.dump(cfg, f)
    os.replace(PATH + '.tmp', PATH)
    print('الماك اتربط ✓')


if __name__ == '__main__':
    main()
