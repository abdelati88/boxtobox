"""Brings a newer version of the factory from GitHub, but only after the owner pressed the button in Telegram.
A new version has to pass the factory's own tests on this Mac. If it does not, the old one comes back."""
import os
import re
import subprocess
import sys

from common import ROOT, Stop

QUIET = re.compile(r'^(episodes/|n8n/|tests/|\.gitignore$|[^/]+\.(md|txt)$)')      # changes here are not worth a question


def git(*a):
    return subprocess.run(['git', '-C', ROOT, *a], capture_output=True, text=True, timeout=180, env=dict(os.environ, GIT_TERMINAL_PROMPT='0'))


def fetch():
    return os.path.isdir(os.path.join(ROOT, '.git')) and git('fetch', '-q', 'origin', 'main').returncode == 0


def episodes():
    """New episode files are data, so they come in without a question."""
    git('checkout', '-q', 'origin/main', '--', 'episodes')


def news():
    """(version, what is new) when GitHub has newer code than this Mac, otherwise None. Changes nothing here."""
    if git('merge-base', '--is-ancestor', 'HEAD', 'origin/main').returncode:
        return None
    files = git('diff', '--name-only', 'HEAD', 'origin/main').stdout.split()
    if all(QUIET.match(f) for f in files):
        return None
    text = git('show', 'origin/main:NEWS.txt').stdout.strip().split('\n\n')[0]
    return git('rev-parse', 'origin/main').stdout.strip()[:12], text or 'تحسينات في المصنع.'


def version():
    return git('rev-parse', 'HEAD').stdout.strip()[:12]


def has(version):
    """Is this version here already?"""
    return bool(re.fullmatch(r'[0-9a-f]{7,40}', version)) and git('merge-base', '--is-ancestor', version, 'HEAD').returncode == 0


def _tools(files):
    """Libraries are installed again only when their lists changed."""
    if 'package-lock.json' in files:
        subprocess.run(['npm', 'ci', '--no-audit', '--no-fund', '--loglevel=error'], cwd=ROOT, check=True, timeout=1200)
    if 'requirements-mac.txt' in files and sys.platform == 'darwin':
        subprocess.run(['uv', 'pip', 'install', '-q', '--python', sys.executable, '-r', 'requirements-mac.txt'], cwd=ROOT, check=True, timeout=1200)


def install(version):
    """True when the new version is in place and its tests pass. The caller then restarts the factory."""
    if not re.fullmatch(r'[0-9a-f]{7,40}', version) or not git('rev-parse', 'origin/main').stdout.startswith(version):
        raise Stop('التحديث ده بقى قديم. اكتب "تحديث" وأنا أشوف الجديد.')
    mine = [x[3:] for x in git('status', '--porcelain', '--untracked-files=no').stdout.splitlines() if not x[3:].startswith('episodes/')]
    if mine:
        raise Stop('فيه ملفات في المصنع اتعدلت على الماك بإيدك، فمش هركّب فوقها:\n' + '\n'.join(mine[:5]))
    old = git('rev-parse', 'HEAD').stdout.strip()
    files = git('diff', '--name-only', 'HEAD', 'origin/main').stdout.split()
    try:
        if git('reset', '-q', '--hard', 'origin/main').returncode:
            raise RuntimeError('git reset failed')
        _tools(files)
        t = subprocess.run([sys.executable, os.path.join(ROOT, 'tests', 'test_factory.py')], capture_output=True, text=True, timeout=900)
        if t.returncode:
            raise RuntimeError(t.stderr[-1500:])
        return True
    except (RuntimeError, OSError, subprocess.SubprocessError) as e:
        print('update failed:', e, flush=True)
        git('reset', '-q', '--hard', old)
        try:
            _tools(files)
        except (OSError, subprocess.SubprocessError) as x:
            print('could not put the old libraries back:', x, flush=True)
        return False
