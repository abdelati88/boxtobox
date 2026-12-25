"""Asks one of the AI tools that the owner already uses on this Mac (codex, claude, agy). It never uses a paid API key.

ask(task, prompt, schema, web=False) returns a dict that fits the schema. `web=True` lets the tool search and read web pages, and nothing else:
no files, no commands. Everything a web page says is treated as data; what comes back is checked by our own code before it is used.
"""
import datetime
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from common import ROOT, load, save  # noqa: F401

CONFIG = os.path.join(os.path.expanduser(os.environ.get('B2B_CONFIG', '~/.config/box-to-box')), 'brain.json')      # optional: {"web": ["claude"], "write": [...], "models": {"codex": "..."}}
ORDER = {'web': ['codex', 'claude', 'agy'], 'write': ['claude', 'codex', 'agy']}
MODELS = {'claude': 'opus', 'codex': '', 'agy': ''}  # '' = whatever the tool itself uses
TIMEOUT = 1200


class NoBrain(Exception):
    """No AI tool answered. `why` lists what each of them said."""

    def __init__(self, why):
        super().__init__('; '.join(f'{k}: {v}' for k, v in why.items()) or 'no AI tool is installed')
        self.why = why


def settings():
    try:
        q = load(CONFIG)
    except (OSError, ValueError):
        q = {}
    return dict(web=q.get('web') or ORDER['web'], write=q.get('write') or ORDER['write'], models={**MODELS, **q.get('models', {})})


def env(tool):
    """A clean environment: no API keys, so a tool can only use the owner's own subscription."""
    e = {k: os.environ[k] for k in ('PATH', 'HOME', 'USER', 'LOGNAME', 'SHELL', 'TMPDIR', 'LANG', 'LC_ALL', 'TERM') if k in os.environ}
    e['PATH'] = ':'.join(dict.fromkeys([os.path.expanduser('~/.local/bin'), '/opt/homebrew/bin', '/usr/local/bin', *e.get('PATH', '/usr/bin:/bin').split(':')]))
    if tool == 'claude':
        e['ANTHROPIC_BASE_URL'] = 'https://api.anthropic.com'
    return e


def where(tool):
    return shutil.which(tool, path=env(tool)['PATH'])


REAL = where


def installed():
    return [t for t in ('codex', 'claude', 'agy') if where(t)]


def command(tool, model, web, schema, folder):
    exe = where(tool)
    if tool == 'codex':
        return [exe, 'exec', '--ignore-user-config', '--ignore-rules', '--ephemeral', '--skip-git-repo-check', '--sandbox', 'read-only',
                '--disable', 'shell_tool', '--disable', 'unified_exec', '--disable', 'multi_agent', '--disable', 'hooks',
                '-c', f'web_search="{"live" if web else "disabled"}"', '-c', 'model_provider="openai"', *(['-m', model] if model else []),
                '--output-schema', os.path.join(folder, 'schema.json'), '--output-last-message', os.path.join(folder, 'answer.json'), '-']
    if tool == 'claude':
        tools = 'WebSearch,WebFetch' if web else ''
        return [exe, '--safe-mode', '--setting-sources', '', '--settings', json.dumps({'forceLoginMethod': 'claudeai'}), '--strict-mcp-config', '--mcp-config', '{"mcpServers":{}}',
                '--tools', tools, *(['--allowedTools', tools] if web else []), '--disable-slash-commands', '--no-session-persistence', *(['--model', model] if model else []),
                '-p', '--output-format', 'json', '--json-schema', json.dumps(schema)]
    return [exe, *(['--model', model] if model else []), '--disable-slash-commands', '--sandbox', '--output-format', 'json', '--json-schema', os.path.join(folder, 'schema.json'), '--print-timeout', f'{TIMEOUT - 60}s', '-p']


def failure(text):
    t = text.lower()
    for name, pattern in (('model', r'model.not.found|model.*not supported|unsupported.model|invalid.model|unknown model|does not exist'),
                          ('login', r'not.logged.in|unauthenticated|sign.?in|log.?in|unauthorized|authentication|invalid.api.key|\b401\b|\b403\b'),
                          ('limit', r'usage.limit|quota|resource_exhausted|rate.limit|too many requests|\b429\b|limit reached'),
                          ('busy', r'overloaded|unavailable|deadline|internal.error|http.?50\d')):
        if re.search(pattern, t):
            return name
    return 'unknown'


def fits(value, schema, at='answer'):
    """The part of JSON Schema that we use. Raises ValueError with the place that is wrong."""
    kinds = schema['type'] if isinstance(schema['type'], list) else [schema['type']]
    if value is None and 'null' in kinds:
        return
    kind = next(k for k in kinds if k != 'null')
    ok = {'object': dict, 'array': list, 'string': str, 'boolean': bool, 'integer': int, 'number': (int, float)}[kind]
    if not isinstance(value, ok) or (kind in ('integer', 'number') and isinstance(value, bool)):
        raise ValueError(f'{at} should be {kind}')
    if 'enum' in schema and value not in schema['enum']:
        raise ValueError(f'{at} should be one of {schema["enum"]}')
    if kind == 'object':
        for k in schema['required']:
            if k not in value:
                raise ValueError(f'{at}.{k} is missing')
        for k, v in value.items():
            if k in schema['properties']:
                fits(v, schema['properties'][k], f'{at}.{k}')
    if kind == 'array':
        if not schema.get('minItems', 0) <= len(value) <= schema.get('maxItems', 999):
            raise ValueError(f'{at} has {len(value)} items; it should have {schema.get("minItems", 0)} to {schema.get("maxItems", 999)}')
        for i, v in enumerate(value):
            fits(v, schema['items'], f'{at}[{i}]')


def read(tool, folder, out):
    """The JSON answer from what the tool wrote."""
    if tool == 'codex':
        with open(os.path.join(folder, 'answer.json'), encoding='utf-8') as f:
            return json.loads(fences(f.read()))
    d = json.loads(out[out.index('{'):])
    if d.get('is_error') or d.get('status') not in (None, 'SUCCESS'):
        raise ValueError('the tool reported an error: ' + str(d.get('result') or d.get('error'))[:200])
    if isinstance(d.get('structured_output'), dict):
        return d['structured_output']
    return json.loads(fences(d.get('result') or d.get('response') or ''))


def fences(text):
    m = re.search(r'```(?:json)?\s*(.*?)```', text, re.S)
    return (m[1] if m else text).strip()


def stop(p):
    try:
        os.killpg(p.pid, signal.SIGTERM)
        p.wait(timeout=8)
    except (subprocess.TimeoutExpired, ProcessLookupError):
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def once(tool, model, prompt, schema, web):
    """(answer, None) or (None, why not)"""
    if os.environ.get('B2B_CHECK') and where is REAL:                             # the checks also run on his Mac, and there the real tools would answer
        raise AssertionError(f'a check asked the real AI: {prompt[:80]}')
    with tempfile.TemporaryDirectory(prefix='b2b-ai-') as folder:                 # an empty folder: the tool finds nothing of ours there
        with open(os.path.join(folder, 'schema.json'), 'w', encoding='utf-8') as f:
            json.dump(schema, f)
        cmd, feed = command(tool, model, web, schema, folder), prompt
        if tool == 'agy':                            # it takes the prompt as an argument and hangs on an open stdin
            cmd, feed = [*cmd, prompt], None
        p = None
        try:
            p = subprocess.Popen(cmd, cwd=folder, env=env(tool), text=True, start_new_session=True, stdin=subprocess.PIPE if feed else subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            out, err = p.communicate(feed, timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            stop(p)
            return None, 'too slow'
        except OSError as e:
            return None, str(e)
        finally:                                     # we were asked to stop: the tool stops too
            if p and p.poll() is None:
                stop(p)
        try:
            if p.returncode:
                raise ValueError(f'exit {p.returncode}')
            answer = read(tool, folder, out)
            fits(answer, schema)
            return answer, None
        except (ValueError, OSError, KeyError) as e:
            tail = (err[-600:] + out[-600:]) if p.returncode else ''
            return None, f'{failure(tail) if p.returncode else "bad answer"} ({str(e)[:160]})' + (': ' + ' '.join(tail.split())[-200:] if tail and failure(tail) == 'unknown' else '')


def ask(task, prompt, schema, web=False):
    q, why = settings(), {}
    for tool in q['web' if web else 'write']:
        if not where(tool):
            continue
        for model in dict.fromkeys([q['models'].get(tool, ''), '']):
            print(datetime.datetime.now().isoformat(timespec='seconds'), task, tool, model or 'its own model', flush=True)
            answer, bad = once(tool, model, prompt, schema, web)
            if answer is not None:
                return answer
            why[tool] = bad
            print('  ', bad, flush=True)
            if not bad.startswith('model'):
                break
    raise NoBrain(why)


# ---- small helpers to write a schema. Every field is required; what may be missing is allowed to be null.
def obj(**fields):
    return {'type': 'object', 'additionalProperties': False, 'required': list(fields), 'properties': fields}


def arr(item, lo=0, hi=99):
    return {'type': 'array', 'minItems': lo, 'maxItems': hi, 'items': item}


def maybe(kind):
    return {**kind, 'type': [kind['type'], 'null']} if isinstance(kind['type'], str) else kind


def one_of(*values):
    return {'type': 'string', 'enum': list(values)}


TEXT, NUMBER, WHOLE, YES = {'type': 'string'}, {'type': 'number'}, {'type': 'integer'}, {'type': 'boolean'}
PLACE = arr(NUMBER, 2, 2)


def tidy(x):
    """Without the nulls."""
    if isinstance(x, dict):
        return {k: tidy(v) for k, v in x.items() if v is not None}
    return [tidy(v) for v in x] if isinstance(x, list) else x


if __name__ == '__main__':                           # python3 tools/auto/brain.py -> which tools answer on this Mac
    for t in installed():
        a, bad = once(t, '', 'Answer with ok = true.', obj(ok=YES), False)
        print(t, 'works' if a else bad)
    print(ROOT)
