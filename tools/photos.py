"""Real photos of the people that an episode talks about: one big at the start, and a small round one whenever he says a name.

Who it is never comes from the AI. Players: the article that the squad list of their club links to. Managers: the club's article. The picture is the main
picture of that article, and only if it lies on Wikimedia Commons under CC0, public domain, CC BY or CC BY-SA. Whatever is not certain means no photo:
the wrong man is worse than none. Then big words stand there instead, so a missing photo or no internet never stops an episode.

The photos stay on this Mac, in jobs/photos/. The credits go into the text under the video (bot.package).
"""
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [p for p in (HERE, os.path.join(HERE, 'auto')) if p not in sys.path]
import direct
import wiki
from common import FPS, ROOT, load, run, save

HOME = os.path.join(ROOT, 'jobs', 'photos')
AGENT = 'football-board-photos/1.0'
OPEN = 2.0                                           # seconds that the big photo or the big words stand
STAYS = 1.9                                          # seconds that a small photo stays
KEPT = 30 * 86400                                    # so long a photo is not looked up again
LEAST = 420                                          # pixels: a smaller piece of a photo looks bad when it is big
BIG, SMALL = 900, 260                                # pixels of the two pictures that we cut
ROUND = dict(tall=72, wide=64)                       # radius of a small photo next to a name sign
EDGE = 44                                            # so far a small photo stays away from the edge of the picture
FREE = re.compile(r'^(cc0|cc-zero|pd|pd-.+|public domain|cc-by(-sa)?-\d\.\d(-(?!nc|nd)[a-z-]+)?)$', re.I)


class NoPhoto(Exception):
    """There is no photo of this person that we may use. The message says why."""


# ---- who the episode is about, and who is named in it
def key(text):
    return re.sub(r"['’]s?$", '', wiki.plain(text.replace('’', "'")))


def spoken(name, tokens):
    """Where a name is said in a row of words: [(first, last)]. Every word of the name must begin with the same big letter as in the name, so "white" is no player."""
    want = name.split()
    out = []
    for i in range(len(tokens) - len(want) + 1):
        part = [t.strip('.,?!:;"“”()') for t in tokens[i:i + len(want)]]
        if all(key(a) == key(b) and (a[:1].isupper() or not b[:1].isupper()) for a, b in zip(part, want)):
            out.append((i, i + len(want) - 1))
    return out


def full(person):
    return re.sub(r'\s*\(.*\)$', '', person['article'])


def in_squad(squad, name, number=''):
    """The one player of this squad with this name, or None. The shirt number has to fit too, when we know it."""
    exact = [p for p in squad if key(name) in (key(p[2]), key(p[3]))]
    hit = exact or [p for p in squad if any(key(q).endswith(' ' + key(name)) for q in p[2:4])]
    hit = [p for p in hit if not number or p[0] == number]
    return hit[0] if len(hit) == 1 and len(hit[0]) > 4 and hit[0][4] else None


def source(pack, folder):
    """What was researched for a part of the long video: it lies in the notes of its week."""
    week = os.path.join(folder, pack['week'] + '.json') if folder and pack.get('week') else ''
    if not os.path.exists(week):
        return {}
    video, notes = load(week), os.path.join(folder, 'week-notes')
    for name in sorted(os.listdir(notes)) if os.path.isdir(notes) else []:
        path = os.path.join(notes, name, 'topic.json')
        found = (load(path) or {}).get('found') if name.startswith(pack['week']) and os.path.exists(path) else None
        if found and video.get('topic') == found.get('subject'):
            return found
    return {}


def goal_of(pack):
    """The match and the scorer of a goal that was written before we kept the research: our own text under the video has them."""
    s = pack.get('score') or {}
    row = re.match(r'(.+?) (\d+)–(\d+) (.+)$', s.get('after', ''))
    who = re.search(re.escape(f'{s.get("after")}, {s.get("minute")} ') + r'(.+?)\. The board', pack.get('description', ''))
    if pack['kind'] != 'match' or not row or not who:
        return {}
    import match
    named = {match.short(re.sub(r'\s+(F\.?C\.?|A\.?F\.?C\.?|CF|FC)$', '', c)): c for c in match.SHIRTS}
    before = re.match(r'(.+?) (\d+)–', s['before'])
    return dict(match=dict(home_article=named.get(row[1]), away_article=named.get(row[4])), goal=dict(team=1 if row[2] != before[2] else 2, name=who[1].split()[-1], full=who[1], after=f'{row[2]}–{row[3]}'))


def named_first(text, people):
    """Who is named first in a text."""
    tokens, best = text.split(), None
    for p in people:
        for name in dict.fromkeys([full(p), p['name']]):
            for i, _ in spoken(name, tokens)[:1]:
                if best is None or i < best[0]:
                    best = (i, p)
    return best and best[1]


def cast(pack, found=None):
    """Who may get a photo: {people: [{name, article, manager, on: [[move, id]]}], hero: number in people or None, sub}. Asks Wikipedia.
    `found` is what was researched, like pack['researched'] of a Short. For the opening and the end of a video about five goals it is a list, one for every move."""
    sets = pack.get('sets') or [pack]
    many = isinstance(found, list)
    ds = found if many else [found or pack.get('researched') or {}] * len(sets)
    people, squads, clubs = {}, {}, []

    def squad(club):
        if club not in squads:
            squads[club] = wiki.squad(club)
        return squads[club]

    for k, (q, d) in enumerate(zip(sets, ds)):
        if d.get('match'):                           # a goal: we know which team has the ball
            home, away = d['match']['home_article'], d['match']['away_article']
            mine, sides = [c for c in (home, away) if c], dict(zip(('att', 'def'), (home, away) if d['goal']['team'] == 1 else (away, home)))
        else:
            mine, sides = [c for c in (d.get('club'), d.get('opponent')) if c], {}
        clubs += [c for c in mine or clubs_in(' '.join(d.get('facts', []))) if c not in clubs]
        for team in ('att', 'def'):
            named = [p for p in q['scene']['players'] if p.get('name') and p['team'] == team]
            club = sides.get(team)
            if named and mine and not club:          # which of the two clubs plays in this colour? The one that has these players
                score = sorted(((sum(bool(in_squad(squad(c), p['name'], p.get('n', ''))) for p in named), c) for c in mine), reverse=True)
                club = score[0][1] if score[0][0] and (len(score) == 1 or score[0][0] > score[1][0]) else None
            for p in named if club else ():
                hit = in_squad(squad(club), p['name'], p.get('n', ''))
                if hit:
                    people.setdefault(hit[4], dict(name=p['name'], article=hit[4], manager=False, on=[]))['on'].append([k, p['id']])
    bosses = {c: wiki.manager(c) for c in clubs}
    for article, shown in filter(None, bosses.values()):
        people.setdefault(article, dict(name=shown.split(' ', 1)[-1], article=article, manager=True, on=[]))
    d = {} if many else ds[0]
    skill = not many and not d.get('club') and not d.get('match')
    said = ' '.join([*(x['text'] for x in pack['lines']), d.get('label', ''), d.get('subject', ''), *(d.get('facts', []) if skill else [])]).split()
    for p in (p for c in clubs for p in squad(c)):   # somebody who is named, but does not stand on the board
        if len(p) > 4 and p[4] and p[4] not in people and ' ' in p[3] and spoken(p[3], said):
            people[p[4]] = dict(name=p[3].split(' ', 1)[-1], article=p[4], manager=False, on=[])
    rows = list(people.values())
    who, sub = hero(pack, d, rows, bosses.get(d.get('club')))
    return dict(people=rows, hero=rows.index(who) if who else None, sub=sub)


def clubs_in(text):
    """Known clubs that are named in the facts about a skill."""
    core = lambda n: [w for w in wiki.plain(n).split() if w not in ('f', 'c', 'fc', 'cf', 'ac', 'as', 'ss', 'ssc', 'vfb', 'rb', '04', '1907')]
    said = f' {wiki.plain(text)} '
    return [c for c in wiki.CLUBS if f' {" ".join(core(c))} ' in said][:4]


def hero(pack, d, people, boss):
    """(who gets the big photo, the line under his name). Nobody means big words. `boss` is the manager of the club."""
    if d.get('match'):
        q = d['goal']
        same = [p for p in people if not p['manager'] and key(full(p)) == key(q['full'])] or [p for p in people if not p['manager'] and key(p['name']) in (key(q['name']), key(q['name']).split()[-1])]
        score = pack.get('score') or next((m['score'] for m in pack.get('sets', []) if m.get('score')), None)
        return (same[0], f'{score["after"]}, {score["minute"]}') if len(same) == 1 and score else (None, '')
    if pack.get('week') and named_first(pack['lines'][0]['text'], people):
        return named_first(pack['lines'][0]['text'], people), ''
    if d.get('club'):                                # about a player or a manager when the topic names him, otherwise about the team
        who = named_first(d.get('label', ''), people) or named_first(d.get('subject', ''), people)
        return who or next((p for p in people if boss and p['article'] == boss[0]), None), ''
    facts = d.get('facts', [])                       # a skill: the man whom most facts name
    count = lambda p: sum(bool(spoken(full(p), f.split()) or spoken(p['name'], f.split())) for f in facts)
    best = max(people, key=count, default=None)
    return (best, '') if best and count(best) and spoken(full(best), ' '.join(facts).split()) else (None, '')


def remember(pack, found=None):
    """The writer keeps who is meant while the news is fresh: next month the club may have another manager."""
    try:
        pack['cast'] = cast(pack, found)
    except Exception as e:                           # then it is looked up when the video is built
        print('   no names for the photos yet:', type(e).__name__, str(e)[:200], flush=True)
    return pack


def cast_of(pack, folder=None):
    """What the writer kept, or for an older episode a look at Wikipedia now. A manager then has to be named in what we researched: he may be new."""
    if pack.get('cast'):
        return pack['cast']
    d = pack.get('researched') or source(pack, folder) or goal_of(pack)
    if not d:
        return dict(people=[], hero=None, sub='')
    c = cast(pack, d)
    known = json.dumps([d, [x['text'] for x in pack['lines']]], ensure_ascii=False).split()
    if c['hero'] is not None and c['people'][c['hero']]['manager'] and not spoken(c['people'][c['hero']]['name'], [re.sub(r'^\W+|\W+$', '', w) for w in known]):
        c['hero'] = None
    return c


# ---- the photo of one person
_last = [0.0]


def get(url, most=40_000_000, timeout=30):
    """One request after the other, at most one in a second. When Wikimedia says "later", we wait as long as it wants."""
    if os.environ.get('B2B_CHECK'):
        raise OSError('no internet in a check')
    for left in (3, 2, 1, 0):
        time.sleep(max(0.0, _last[0] + 1.0 - time.time()))
        _last[0] = time.time()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': AGENT}), timeout=timeout) as r:
                return r.read(most + 1)
        except urllib.error.HTTPError as e:
            if e.code not in (429, 503) or not left:
                raise
            wait = e.headers.get('Retry-After') or ''
            time.sleep(min(45, int(wait) + 1 if wait.isdigit() else 5 * (4 - left)))


def ask(host, **q):
    q = urllib.parse.urlencode(dict(action='query', format='json', formatversion=2, **q))
    return json.loads(get(f'https://{host}/w/api.php?{q}'))['query']


def fetch(url):
    if not re.match(r'https://(upload|thumb)\.wikimedia\.org/', url):
        raise NoPhoto('the picture is not on Wikimedia')
    data = get(url, timeout=60)
    if len(data) > 40_000_000:
        raise NoPhoto('the picture is too large')
    return data


def text_of(value):
    """Plain words from the little piece of HTML that Commons gives."""
    return ' '.join(html.unescape(re.sub(r'<[^>]+>', ' ', value or '')).replace('<', '').replace('>', '').split())


def licence(info):
    """{by, licence, licence_url} when we may use it, otherwise NoPhoto."""
    m = {k: text_of(str(v.get('value') or '')) for k, v in info.get('extmetadata', {}).items()}
    code, name = m.get('License', ''), m.get('LicenseShortName', '')
    if not FREE.match(code) or re.search(r'\b(NC|ND)\b', name):
        raise NoPhoto(f'the licence is "{name or code or "unknown"}"')
    by, free = m.get('Attribution') or m.get('Artist'), not code.lower().startswith('cc-by')
    if not by and not free:
        raise NoPhoto('the photographer is not named')
    return dict(by=(by or 'unknown')[:90], licence=name, licence_url='' if free and not m.get('LicenseUrl') else m.get('LicenseUrl', ''))


def main_picture(article):
    """(file name on Commons) of the main picture of a footballer's or manager's article."""
    pages = ask('en.wikipedia.org', prop='pageimages|pageprops|revisions', piprop='name', pilicense='any', rvprop='content', rvslots='main', redirects=1, titles=article)['pages']
    p = pages[0]
    text = p['revisions'][0]['slots']['main']['content'] if p.get('revisions') else ''
    box = re.search(r'\{\{\s*infobox (football|soccer) (biography|player|manager)', text, re.I)
    if 'disambiguation' in (p.get('pageprops') or {}) or not box:
        raise NoPhoto('this is not the article of a footballer or a manager')
    shown = re.sub(r'^\s*\[*\s*(file|image)\s*:|\|.*$|<!--.*?-->|\]\]\s*$', '', wiki.fields(wiki.braces(text, box.start())).get('image', ''), flags=re.I | re.S).strip()
    same = lambda n: n.replace('_', ' ').strip()[:1].upper() + n.replace('_', ' ').strip()[1:]
    if not p.get('pageimage') or not shown:
        raise NoPhoto('the article has no picture of him')
    if same(p['pageimage']) != same(html.unescape(shown)):
        raise NoPhoto('the main picture is not the one next to his name')
    return p['pageimage']


def slug(article):
    return re.sub(r'[^a-z0-9]+', '-', wiki.plain(article)).strip('-')[:70] or 'x'


def photo(person):
    """{big, small, credit} with the paths of the two pictures that we cut, or NoPhoto. Kept for a month."""
    folder = os.path.join(HOME, slug(person['article']))
    note = os.path.join(folder, 'info.json')
    old = load(note) if os.path.exists(note) else None
    if old and old.get('article') != person['article']:
        old = None
    if old and time.time() - old['at'] < (KEPT if not old.get('why') else 86400):
        if old.get('why'):
            raise NoPhoto(old['why'])
        return old
    try:
        name = main_picture(person['article'])
        page = ask('commons.wikimedia.org', prop='imageinfo', iiprop='url|extmetadata|mime|size', iiurlwidth=1920, titles='File:' + name)['pages'][0]
        if page.get('missing') or not page.get('imageinfo'):
            raise NoPhoto('the picture is not on Wikimedia Commons')
        info = page['imageinfo'][0]
        if info['mime'] not in ('image/jpeg', 'image/png', 'image/webp'):
            raise NoPhoto('this is no photo')
        rights = licence(info)
        os.makedirs(folder, exist_ok=True)
        raw = os.path.join(folder, 'original')
        with open(raw, 'wb') as f:
            f.write(fetch(info.get('thumburl') or info['url']))
        cut(raw, os.path.join(folder, 'big.jpg'), os.path.join(folder, 'small.jpg'))
        os.remove(raw)
    except NoPhoto as e:
        save(note, dict(article=person['article'], why=str(e), at=time.time()))
        raise
    except Exception:
        if old and not old.get('why'):               # no internet: what we have is still good
            return old
        raise
    out = dict(article=person['article'], big=os.path.join(folder, 'big.jpg'), small=os.path.join(folder, 'small.jpg'), at=time.time(),
               credit=dict(rights, name=full(person), link=f'https://commons.wikimedia.org/?curid={page["pageid"]}'))
    save(note, out)
    return out


# ---- cutting: his face in the right place
def faces(im):
    """[(x, y, height)] of the faces in a picture, the largest first."""
    import cv2
    import mediapipe as mp
    from mediapipe.tasks.python import BaseOptions, vision
    from common import model
    eye = vision.FaceLandmarker.create_from_options(vision.FaceLandmarkerOptions(base_options=BaseOptions(model_asset_path=model('face.task')), running_mode=vision.RunningMode.IMAGE, num_faces=4))
    h, w = im.shape[:2]
    out = []
    try:
        side = min(w, h)
        for x0, y0, x1, y1 in ((0, 0, w, h), (0, 0, w, side), (0, 0, w, max(1, int(h * .5))), (int(w * .2), 0, int(w * .8), max(1, int(h * .45)))):      # a face that is small in the whole picture is found in a piece of it
            part = np.ascontiguousarray(cv2.cvtColor(im[y0:y1, x0:x1], cv2.COLOR_BGR2RGB))
            r = eye.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=part))
            for f in r.face_landmarks or []:
                p = np.array([(q.x * (x1 - x0) + x0, q.y * (y1 - y0) + y0) for q in f])
                new = (float(p[:, 0].mean()), float(p[:, 1].mean()), float(np.linalg.norm(p[10] - p[152])))
                if all(np.hypot(new[0] - a, new[1] - b) > .5 * max(c, new[2]) for a, b, c in out):
                    out.append(new)
    finally:
        eye.close()
    return sorted(out, key=lambda f: -f[2])


def two_men(found, w, h):
    """Could somebody take the second face for the man? Not when it is small, or smaller and cut off by the edge behind him."""
    for x, y, f in found[1:]:
        part = f / found[0][2]
        cut_off = x - .55 * f < 0 or x + .55 * f > w or y - .6 * f < 0
        if part > .8 or part > .5 and not cut_off:
            return True
    return False


def cut(path, big, small):
    """Two square pieces around his face: head and chest, and the head alone. More than one man in the picture means no photo."""
    import cv2
    im = cv2.imread(path)
    if im is None:
        raise NoPhoto('the picture cannot be read')
    found = faces(im)
    if not found:
        raise NoPhoto('no face can be seen in the picture')
    h, w = im.shape[:2]
    if two_men(found, w, h):
        raise NoPhoto('there is more than one man in the picture')
    x, y, f = found[0]
    for out, times, low, size in ((big, 3.7 if len(found) == 1 else 2.8, .40, BIG), (small, 2.0, .47, SMALL)):
        side = int(min(w, h, max(f * times, LEAST if times > 3 else 0)))
        if times > 3 and side < LEAST * .8:
            raise NoPhoto('the picture is too small')
        a, b = int(min(max(0, x - side / 2), w - side)), int(min(max(0, y - side * low), h - side))
        piece = im[b:b + side, a:a + side]
        cv2.imwrite(out, cv2.resize(piece, (size, size), interpolation=cv2.INTER_AREA if side > size else cv2.INTER_CUBIC), [cv2.IMWRITE_JPEG_QUALITY, 92])


# ---- the words that stand there when there is no photo
def big_words(pack):
    """2 to 4 words in one or two rows, for example THE|THIRD MAN."""
    q = (pack.get('researched') or goal_of(pack)).get('goal')
    if q:
        rows = [q['name'].split()[-1] if len(q['name']) > 14 else q['name'], q['after']]
    else:
        ws = (pack.get('big') or re.sub(r'^(play|topic)-', '', pack['id'])).replace('-', ' ').split()[:4]
        if len(ws) == 1 or len(ws) == 2 and ws[0].lower() not in ('the', 'a', 'come', 'count', 'drop', 'go', 'pass', 'press', 'run', 'stay', 'wait'):
            ws = ['the', *ws]
        cuts = range(1, len(ws))                     # two rows of about the same length, and "THE" alone
        k = 1 if ws[0].lower() == 'the' else min(cuts, key=lambda i: (abs(len(' '.join(ws[:i])) - len(' '.join(ws[i:]))), -i))
        rows = [' '.join(ws[:k]), ' '.join(ws[k:])]
    return '|'.join(r.upper() for r in rows if r)


# ---- when he says a name
def mentions(people, tl):
    """[(from, to, number in people)], in the order in which he says them."""
    out, tokens = [], tl['words']
    for line in sorted({w['scene'] for w in tokens}):
        ws = [w for w in tokens if w['scene'] == line]
        texts = [w['text'] for w in ws]
        for k, p in enumerate(people):
            twins = [q for q in people if q is not p and key(q['name']) == key(p['name'])]
            hits = spoken(full(p), texts) if twins else spoken(p['name'], texts)
            out += [(ws[a]['start'] - .08, max(ws[a]['start'] - .08 + STAYS, ws[b]['end'] + .7), k) for a, b in hits]
    out.sort()
    joined = []
    for a, b, k in out:                              # the same name again within a moment: the photo just stays
        same = next((j for j in reversed(joined) if j[2] == k), None)
        if same and a < same[1] + .8:
            same[1] = max(same[1], b)
        else:
            joined.append([a, b, k])
    return joined


def gather(who, tl, job):
    """Loads the photos that this episode needs into its job folder: {number in people: {big, small, credit}}. What does not work is left out."""
    need = dict.fromkeys(([who['hero']] if who['hero'] is not None else []) + [k for a, b, k in mentions(who['people'], tl) ])
    out, stop = {}, time.time() + 240
    for k in need:
        p = who['people'][k]
        try:
            if time.time() > stop:
                raise OSError('this takes too long')
            got = photo(p)
            names = {}
            for size in ('big', 'small'):
                names[size] = f'photo_{slug(p["article"])}_{size}.jpg'
                with open(got[size], 'rb') as f, open(os.path.join(job, names[size]), 'wb') as g:
                    g.write(f.read())
            out[k] = dict(names, credit=got['credit'])
        except Exception as e:
            print(f'   no photo of {full(p)}: {type(e).__name__} {str(e)[:160]}', flush=True)
    return out


# ---- into the drawing
def spot(q, i, who):
    """(x, y, size of a metre) of a man, or of the ball, in picture i, and his move."""
    scene = q['sets'][q['set'][i] if q['set'] else 0]['scene']
    p = next((p for p in scene['players'] if p['id'] == who), None)
    if p is None and who != 'ball':
        return None
    return *direct.project(q['cam'][i], *direct.at(p['p'] if p else scene['ball'], scene, q['match'][i])[:2], view=direct.WIDE if q['wide'] else direct.TALL), p


def box_of(q, s, i, side=None):
    """(left, top, right, bottom) of a name sign or a pill in picture i, with the same sums as Board.tsx. `side`: a round photo stands there, and the sign makes room for it."""
    l, r, top, low = (34, 1886, 170, 846) if q['wide'] else (34, 1046, 660, 1340)
    one = spot(q, i, s.get('who') or s.get('a'))
    if one is None:
        return None
    x, y, k, p = one
    size, text = s.get('size', 42 if s['k'] == 'label' else 62), s.get('text') or (p or {}).get('name') or ''
    w, h, room = len(text) * size * .55 + size * 1.1, size * 1.5, 2 * ROUND['wide' if q['wide'] else 'tall'] - 6
    if s['k'] == 'label':
        y = y + direct.big(k) * 1.25 if s.get('below') else y - direct.big(k) * 3.3
    elif s.get('b') and spot(q, i, s['b']):
        x, y = (np.array([x, y]) + spot(q, i, s['b'])[:2]) / 2
    x = min(max(x + s.get('dx', 0), w / 2 + l + room * (side == 'left')), r - w / 2 - room * (side == 'right'))
    y = min(max(y + s.get('dy', 0), top), low)
    return x - w / 2, y - h / 2, x + w / 2, y + h / 2


def chip_of(q, box, side):
    """The square around the round photo at one end of a sign."""
    R = ROUND['wide' if q['wide'] else 'tall']
    x, y = box[0] - R + 6 if side == 'left' else box[2] + R - 6, (box[1] + box[3]) / 2
    return x - R, y - R, x + R, y + R


def side_of(q, s, a, b):
    """(cost, left or right of the sign): where the round photo covers less. It keeps its distance from the edge as long as the other side has room."""
    view, cost = direct.WIDE if q['wide'] else direct.TALL, dict(left=0.0, right=0.0)
    over = lambda u, v: max(0, min(u[2], v[2]) - max(u[0], v[0])) * max(0, min(u[3], v[3]) - max(u[1], v[1]))
    for f in np.linspace(.03, .97, 9):
        t = min(a + f * (b - a), q['dur'] - .05)
        i = int(t * FPS)
        free = box_of(q, s, i)
        if free is None:
            continue
        things = []                                  # (box, how bad it is to cover it)
        for o in q['show']:
            if o is not s and o['k'] in ('label', 'pill') and o['from'] <= t < o['to']:
                near = next((x['side'] for x in o.get('pics', []) if x['from'] <= t < x['to']), None)
                other = box_of(q, o, i, near)
                things += [(x, 5) for x in (other, near and other and chip_of(q, other, near)) if x]
        for p in q['sets'][q['set'][i] if q['set'] else 0]['scene']['players']:
            x, y, k, _ = spot(q, i, p['id'])
            k = direct.big(k)
            things.append(((x - .5 * k, y - 2.6 * k, x + .5 * k, y), 4 if p['id'] == s['who'] else 1))
        x, y, _, _ = spot(q, i, 'ball')
        things.append(((x - 24, y - 24, x + 24, y + 24), 4))
        for side in cost:
            wish = chip_of(q, free, side)
            box = box_of(q, s, i, side)
            chip = chip_of(q, box, side)
            cost[side] += 1e6 * (wish[0] < EDGE or wish[2] > view['w'] - EDGE) + sum((over(chip, o) + over(box, o)) * bad for o, bad in things)
    side = min(cost, key=cost.get)
    return cost[side], side


def seen_on(q, on, a, b):
    """The longest time between a and b in which he is really seen on the board: (from, to, his id), or None."""
    l, r, top, low = (direct.WIDE if q['wide'] else direct.TALL)['seen']
    runs, on = [], {tuple(x) for x in on}
    for i in range(int(a * FPS), min(int(b * FPS) + 1, q['frames'])):
        k, t = q['set'][i] if q['set'] else 0, i / FPS
        who = next((w for m, w in on if m == k), None)
        one = spot(q, i, who) if who and not any(s['k'] in ('card', 'poster', 'list', 'me') and s['from'] <= t < s['to'] for s in q['show']) else None
        if one and l < one[0] < r and top < one[1] < low:
            if runs and runs[-1][3] == i - 1 and runs[-1][2] == who:
                runs[-1][1], runs[-1][3] = t, i
            else:
                runs.append([max(a, t), t, who, i])
    best = max(runs, key=lambda x: x[1] - x[0], default=None)
    return tuple(best[:3]) if best and best[1] - best[0] >= .85 else None


def sign_of(q, who, name, a, b):
    """His name sign between a and b, and from when to when it can carry a photo. Without one he gets a new sign, where it covers least."""
    his = [s for s in q['show'] if s['k'] == 'label' and s['who'] == who and s['from'] < b and s['to'] > a]
    old = max(his, key=lambda s: min(b, s['to']) - max(a, s['from']), default=None)
    if old and min(b, old['to']) - max(a, old['from']) >= .85:
        return old, max(a, old['from']), min(b, old['to'])
    for s in his:                                    # never two signs at one man
        a, b = (a, s['from']) if s['from'] - a > b - s['to'] else (s['to'], b)
    if b - a < .85:
        return None
    half, best = len(name) * 42 * .275 + 23, None
    for dx, dy, below in ((0, 0, 0), (0, -56, 0), (half, 0, 0), (-half, 0, 0), (0, 0, 1), (half, 0, 1), (-half, 0, 1), (half + 60, 90, 0), (-half - 60, 90, 0)):
        s = {'k': 'label', 'who': who, 'text': name, 'tone': 'peach', 'from': round(a, 3), 'to': round(b, 3), 'dx': round(dx), 'dy': dy, 'below': bool(below)}
        cost = side_of(q, s, a, b)[0] + 9 * 20 * (abs(dx) + abs(dy) + 40 * below)
        if best is None or cost < best[0]:
            best = (cost, s)
    q['show'].append(best[1])
    return best[1], a, b


def light(q, who, a, b):
    """He is bright and has a ring, also when the others are dark."""
    if not any(s['k'] == 'ring' and s['who'] == who and s['from'] <= a + .1 and s['to'] >= b - .3 for s in q['show']):
        q['show'].append({'k': 'ring', 'who': who, 'from': round(a, 3), 'to': round(b, 3)})
    q['show'].append({'k': 'focus', 'ids': [who], 'dim': 0, 'from': round(a, 3), 'to': round(b, 3)})


def lit(q, tl, a, b):
    """He stays bright until the sentence with his name is over, or the picture shows another move."""
    line = next((w['scene'] for w in tl['words'] if w['end'] > a + .1), None)
    end = min(max([b, *(w['end'] + .35 for w in tl['words'] if w['scene'] == line)]), q['dur'])
    for i in range(int(a * FPS), min(int(end * FPS), q['frames'])) if q['set'] else ():
        if q['set'][i] != q['set'][int(a * FPS)]:
            return i / FPS
    return end


def dress(q, pack, who, pics, tl, prefix):
    """Puts the photos, or the big words, into the props `q` of the board. Returns the credits of the photos that are really seen."""
    people, seen, src = who['people'], [], lambda k, size: f'{prefix}/{pics[k][size]}'
    first, extra, card = who['hero'] if who['hero'] in pics else None, [], next((s['to'] for s in q['show'] if s['k'] == 'card'), None)
    till = card or (OPEN if not pack.get('wide') or first is not None else 0.0)
    if first is not None:
        extra.append({'k': 'hero', 'from': 0.0, 'to': till, 'photo': src(first, 'big'), 'text': full(people[first]), 'sub': '' if card else who.get('sub') or ''})
        seen.append(first)
        for s in q['show']:                          # the words next to his big face wait until the photo is gone
            if s['k'] == 'poster' and s['from'] < till:
                s['from'] = min(till - .1, s['to'])
    elif not pack.get('wide'):                       # in the long video big words stand there already: the sign of the part, or the poster next to his face
        extra.append({'k': 'words', 'from': 0.0, 'to': OPEN, 'text': big_words(pack)})
    alone = []
    for a, b, k in mentions(people, tl):
        a, b = max(a, till), min(b, q['dur'])
        if k not in pics or b - a < .9:
            continue
        here = seen_on(q, people[k]['on'], a, b)
        if here:                                     # he is on the board: the photo belongs to him there
            sign = sign_of(q, here[2], people[k]['name'], here[0], here[1])
            if sign:
                s, a, b = sign
                s.setdefault('pics', []).append({'src': src(k, 'small'), 'from': round(a, 3), 'to': round(b, 3), 'side': side_of(q, s, a, b)[1]})
                seen.append(k)
                light(q, here[2], a, lit(q, tl, a, b))
        else:
            seen.append(k)
            alone.append({'k': 'man', 'from': round(a, 3), 'to': round(b, 3), 'photo': src(k, 'small'), 'text': people[k]['name']})
    for x, y in zip(alone, alone[1:]):               # one after the other: they share one place
        x['to'] = min(x['to'], round(y['from'] + .05, 3))
    q['show'] += extra + [x for x in alone if x['to'] - x['from'] > .3]
    used = list(dict.fromkeys(seen))
    q['photos'] = sorted({pics[k][size] for k in used for size in ('big', 'small')})
    return [pics[k]['credit'] for k in used]


def picture(pack, tl, job, episode=None, face=None):
    """direct.props() with photos: (props, what it says about the play, credits). Whatever goes wrong here, there is a picture."""
    os.makedirs(job, exist_ok=True)
    prefix = f'job-{os.path.basename(os.path.abspath(job))}'
    nobody = dict(people=[], hero=None, sub='')
    try:
        who = cast_of(pack, os.path.dirname(os.path.abspath(episode)) if episode else None)
        pics = gather(who, tl, job)
    except Exception as e:
        print('   no photos:', type(e).__name__, str(e)[:200], flush=True)
        who, pics = nobody, {}
    for w, p in ((who, pics), (nobody, {})):
        q, info = direct.props(pack, tl, face=face, lively=OPEN if w['hero'] not in p else 0)
        try:
            return q, info, dress(q, pack, w, p, tl, prefix)
        except Exception as e:
            print('   no photos:', type(e).__name__, str(e)[:200], flush=True)
    return (*direct.props(pack, tl, face=face), [])

