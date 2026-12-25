#!/usr/bin/env python3
"""Reads a script aloud before he records it, so he hears the tone, the pace and how the names sound.
It runs on this Mac with an open voice model (Kokoro), so it costs nothing and sends nothing away. The voice is never used in a video.

  python3 tools/voice.py <episode.json>    -> jobs/voice/<episode>-<version>/all.m4a, 1.m4a, 2.m4a ...
"""
import hashlib
import os
import re
import shutil
import sys
import unicodedata

import numpy as np

from common import ROOT, load, model, run

FOLDER = os.path.join(ROOT, 'jobs', 'voice')
VOICE, LANG, RATE = 'am_fenrir', 'en-us', 24000
KEEP = 40                                            # scripts whose voice stays on the disk

# Names that their spelling hides, the way English commentators say them. An episode can bring more in pack['sounds'].
SAID = dict(line.split() for line in '''
guimaraes ɡˌɪməɹˈaɪʃ        havertz hˈɑːvɜːts           odegaard ˈɜːdəɡˌɑːɹd       eze ˈɛzeɪ                 gyokeres jˈɜːkəɹɛʃ       hincapie ˌɪŋkəpiˈeɪ
tzolis tsˈoʊlɪs             trossard tɹˈɒsɑːɹd          calafiori kˌæləfiˈɔːɹi     zubimendi zˌuːbɪmˈɛndi    raya ɹˈaɪə               cherki ʃɛɹkˈiː
gvardiol ɡvˈɑːɹdiˌɔːl       reijnders ɹˈaɪndɚz          donnarumma dˌɒnəɹˈuːmə     ndiaye ˈɛndʒaɪ            marmoush mɑːɹmˈuːʃ       savinho sævˈiːnjoʊ
cunha kˈuːnjə               amad ˈæmæd                  maguire məɡwˈaɪɚ           salah sˈælɑː              wirtz vˈɪɹts             isak ˈiːsæk
ekitike ˌɛkɪtˈiːkeɪ         gravenberch ɡɹˈævənbɜːk     szoboszlai sˈoʊboʊslˌaɪ    caicedo kaɪsˈeɪdoʊ        cucurella kˌuːkəɹˈɛlə    joao ʒuːˈaʊ
neto nˈɛtoʊ                 mbappe əmbˈæpeɪ             vinicius vɪnˈiːsiəs        valverde vælvˈɛɹdeɪ       courtois kʊɹtwˈɑː        yamal jæmˈɑːl
raphinha ɹɑːfˈiːnjə         lewandowski lˌɛvəndˈɒfski   dembele dɛmbˈɛleɪ          kvaratskhelia kvˌɑːɹətskˈɛliə   vitinha vɪtˈiːnjə   doue duːˈeɪ
musiala mˌuːsiˈɑːlə         olise oʊlˈiːseɪ             kimmich kˈɪmɪk             upamecano ˌuːpəmɛkˈɑːnoʊ  dijk dˈaɪk               bruyne bɹˈɔɪnə
'''.replace('  ', '\n').split('\n') if line.strip())
STAND_IN = {'Bob': 'bˈɑːb', 'Meg': 'mˈɛɡ', 'Ted': 'tˈɛd', 'Kit': 'kˈɪt'}      # plain words that hold a name's place while the rest of the line is read


def plain(name):
    return re.sub(r'[^a-z]', '', re.sub(r"['’]s$", '', unicodedata.normalize('NFKD', name.replace('Ø', 'O').replace('ø', 'o').strip('.,!?:;')).encode('ascii', 'ignore').decode().lower()))


def names(pack):
    """{plain name: sounds} for the names in this script."""
    known = {**{plain(k): v for k, v in (pack.get('sounds') or {}).items()}, **SAID}
    return {n: known[n] for x in pack['lines'] for n in map(plain, x['text'].split()) if n in known}


def sounds(tokenizer, text, shown, known):
    """The sounds of one line. `text` is what is read, `shown` the same words with the names spelled properly."""
    words, held = text.split(), []
    for k, w in enumerate(shown.split()):
        if plain(w) in known and len(held) < len(STAND_IN) and k < len(words):
            stand = list(STAND_IN)[len(held)]
            held.append((stand, known[plain(w)]))
            words[k] = stand + ("'s" if re.search(r"['’]s\W*$", w) else '') + ''.join(re.findall(r'[.,!?:;]+$', words[k]))
    out = tokenizer.phonemize(' '.join(words), LANG)
    for stand, said in held:
        if out.count(STAND_IN[stand]) != 1:          # something else sounds like it: better the plain spelling
            return tokenizer.phonemize(text, LANG)
        out = out.replace(STAND_IN[stand], said)
    return out


def plan(pack):
    """(text, speed, loudness, pause after it) of every line: a strong start, calm in the middle, slow before the goal, loud at the goal."""
    out, goal = [], (pack.get('drop') or {}).get('before', -9)
    for i, x in enumerate(pack['lines']):
        text = x.get('say') or x['text']
        if i == goal:
            out.append((text.replace('.', '!'), .96, .95, .6))
        else:
            out.append((text, 1.0 if i == 0 else .86 if i == goal - 1 else .92, .95 if i == 0 else .8, .35 if i == goal - 1 else .6))
    return out


def folder(pack):
    version = hashlib.sha256(repr((VOICE, plan(pack), sorted(names(pack).items()))).encode()).hexdigest()[:8]
    return os.path.join(FOLDER, f'{pack["id"]}-{version}')


def file(pack, part='all'):
    return os.path.join(folder(pack), f'{part}.m4a')


def ready(pack):
    return os.path.exists(file(pack))


def together(name, packs):
    """The scripts of all parts of the long video as one sound file."""
    out = os.path.join(FOLDER, name + '.m4a')
    with open(out + '.txt', 'w', encoding='utf-8') as f:
        f.writelines(f"file '{file(p)}'\n" for p in packs)
    run('ffmpeg', '-nostdin', '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', out + '.txt', '-c:a', 'aac', '-b:a', '80k', '-movflags', '+faststart', out)
    os.remove(out + '.txt')
    return out


def write(y, out):
    import soundfile as sf
    sf.write(out + '.wav', y, RATE)
    run('ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', out + '.wav', '-af', 'loudnorm=I=-16:TP=-1.5:LRA=11', '-ar', '44100', '-c:a', 'aac', '-b:a', '96k', '-movflags', '+faststart', out)
    os.remove(out + '.wav')


def make(pack):
    """All sound files of a script. The folder appears only when everything in it is finished."""
    if ready(pack):
        return folder(pack)
    from kokoro_onnx import Kokoro
    speaker, tmp, whole, known = Kokoro(model('voice.onnx'), model('voices.bin')), folder(pack) + '.part', [], names(pack)
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    for n, (text, speed, loud, pause) in enumerate(plan(pack), 1):
        y, rate = speaker.create(sounds(speaker.tokenizer, text, pack['lines'][n - 1]['text'], known), voice=VOICE, speed=speed, lang=LANG, is_phonemes=True)
        if rate != RATE or len(y) < .15 * RATE or not np.isfinite(y).all():
            raise RuntimeError(f'line {n} has no usable voice')
        y = y / np.abs(y).max() * loud
        write(np.r_[y, np.zeros(int(.15 * RATE), y.dtype)], os.path.join(tmp, f'{n}.m4a'))
        whole += [y, np.zeros(int(pause * RATE), y.dtype)]
    write(np.concatenate(whole), os.path.join(tmp, 'all.m4a'))
    shutil.rmtree(folder(pack), ignore_errors=True)
    os.replace(tmp, folder(pack))
    old = sorted((os.path.join(FOLDER, d) for d in os.listdir(FOLDER) if os.path.isdir(os.path.join(FOLDER, d))), key=os.path.getmtime, reverse=True)[KEEP:]
    for d in old:
        shutil.rmtree(d, ignore_errors=True)
    return folder(pack)


if __name__ == '__main__':
    print(make(load(sys.argv[1])))
