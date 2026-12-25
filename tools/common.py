"""Shared constants and small helpers for the Box to Box factory."""
import json, os, re, subprocess, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODELS = os.path.join(ROOT, 'models')
SR, FPS = 48000, 30
BPM = 126
BAR = 240 / BPM          # one bar of music, in seconds
DROP_LEAD_BARS = 4       # the build-up before the key moment is always the last 4 bars

MODEL_FILES = {
    # name: (url, size in bytes that we expect at least)
    'listen.onnx': ('https://huggingface.co/onnx-community/wav2vec2-base-960h-ONNX/resolve/729c1a6730fb549c20a1c73a3d3f96f11020225e/onnx/model.onnx', 370_000_000),
    'face.task': ('https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task', 3_000_000),
}


class Stop(Exception):
    """A problem the owner can fix. The message is shown to him in Telegram, so it is plain Arabic."""


def model(name):
    """Path of a model file; downloads it once."""
    path = os.path.join(MODELS, name)
    url, least = MODEL_FILES[name]
    if not (os.path.exists(path) and os.path.getsize(path) >= least):
        os.makedirs(MODELS, exist_ok=True)
        print('downloading', name)
        urllib.request.urlretrieve(url, path + '.part')
        if os.path.getsize(path + '.part') < least:
            raise RuntimeError(f'{name}: the download is incomplete')
        os.replace(path + '.part', path)
    return path


def run(*args, **kw):
    """Run a program and stop with its own error text if it fails."""
    p = subprocess.run([str(a) for a in args], capture_output=True, text=True, **kw)
    if p.returncode:
        raise RuntimeError(f'{os.path.basename(str(args[0]))} failed: {p.stderr.strip()[-700:]}')
    return p.stdout


def load(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def save(path, data, compact=False):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, **({'separators': (',', ':')} if compact else {'indent': 1}))
    os.replace(tmp, path)


def spoken_words(line):
    """The words as they are said. `say` spells numbers (sixty-seven) and hard names the way they sound."""
    shown = line['text'].split()
    said = (line.get('say') or line['text']).split()
    if len(said) != len(shown):
        raise ValueError(f'"say" and "text" need the same number of words: {line}')
    clean = [re.sub(r"[^A-Z'-]", '', w.upper()).strip('-') for w in said]
    if not all(clean):
        raise ValueError(f'write numbers as words in "say": {line}')
    return shown, clean
