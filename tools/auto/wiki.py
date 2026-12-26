"""Results, scorers, minutes and shirt numbers from Wikipedia's official API (free to use, facts only). The AI never decides who scored: this does."""
import datetime
import json
import os
import re
import unicodedata
import urllib.parse
import urllib.request

API = 'https://en.wikipedia.org/w/api.php'
AGENT = 'BoxToBoxFactory/1.1 (https://github.com/abdelati88/boxtobox; one small request a few times a day)'
# article of the club, how much people care, names he may type in the bot
CLUBS = {
    'Arsenal F.C.': (10, 'arsenal ارسنال الارسنال'), 'Manchester City F.C.': (10, 'city السيتي سيتي'), 'Real Madrid CF': (10, 'madrid الريال ريال'), 'FC Barcelona': (10, 'barcelona barca برشلونه البرسا برشلونة'),
    'Liverpool F.C.': (9, 'liverpool ليفربول'), 'Manchester United F.C.': (9, 'united اليونايتد يونايتد'), 'Chelsea F.C.': (8, 'chelsea تشيلسي'), 'FC Bayern Munich': (8, 'bayern بايرن البايرن'),
    'Paris Saint-Germain FC': (8, 'psg باريس'), 'Tottenham Hotspur F.C.': (7, 'tottenham spurs توتنهام'), 'Atlético Madrid': (6, 'atletico اتلتيكو اتليتكو'), 'Inter Milan': (6, 'inter انتر الانتر'),
    'AC Milan': (6, 'milan ميلان'), 'Juventus FC': (6, 'juventus juve يوفي يوفنتوس'), 'Borussia Dortmund': (6, 'dortmund دورتموند'), 'Newcastle United F.C.': (5, 'newcastle نيوكاسل'),
    'Aston Villa F.C.': (5, 'villa فيلا'), 'SSC Napoli': (5, 'napoli نابولي'),
    'Bayer 04 Leverkusen': (6, 'leverkusen ليفركوزن'), 'RB Leipzig': (5, 'leipzig لايبزيج لايبزيغ'), 'VfB Stuttgart': (4, 'stuttgart شتوتجارت'), 'Eintracht Frankfurt': (4, 'frankfurt فرانكفورت'),
    'AS Roma': (5, 'roma روما'), 'Atalanta BC': (5, 'atalanta اتالانتا'), 'SS Lazio': (4, 'lazio لاتسيو'), 'Como 1907': (4, 'como كومو'),
    'Athletic Bilbao': (5, 'bilbao بيلباو بلباو'), 'Villarreal CF': (4, 'villarreal فياريال'), 'Real Betis': (4, 'betis بيتيس'), 'Sevilla FC': (4, 'sevilla اشبيليه اشبيلية'), 'Real Sociedad': (4, 'sociedad سوسيداد')}
MONTHS = {m: i for i, m in enumerate('January February March April May June July August September October November December'.split(), 1)}


def plain(text):
    """lower case, no accents: Guimarães -> guimaraes"""
    t = unicodedata.normalize('NFKD', text.replace('ø', 'o').replace('Ø', 'O').replace('ß', 'ss').replace('ł', 'l').replace('đ', 'd').replace('ı', 'i'))
    return ' '.join(re.sub(r"[^\w\s'-]", ' ', ''.join(c for c in t if not unicodedata.combining(c)).lower()).split())


def season(day):
    y = day.year if day.month >= 7 else day.year - 1
    return f'{y}–{(y + 1) % 100:02d}'


def texts(titles):
    """{title we asked for: wikitext}. Missing pages are left out."""
    out = {}
    for i in range(0, len(titles), 6):
        part = titles[i:i + 6]
        q = urllib.parse.urlencode(dict(action='query', format='json', formatversion=2, prop='revisions', rvprop='content', rvslots='main', redirects=1, titles='|'.join(part)))
        req = urllib.request.Request(API, data=q.encode(), headers={'User-Agent': AGENT})
        with urllib.request.urlopen(req, timeout=90) as r:
            d = json.load(r)['query']
        went = {x['from']: x['to'] for k in ('normalized', 'redirects') for x in d.get(k, [])}
        got = {p['title']: p['revisions'][0]['slots']['main']['content'] for p in d['pages'] if p.get('revisions')}
        for t in part:
            to = t
            for _ in range(3):
                to = went.get(to, to)
            if to in got:
                out[t] = got[to]
    return out


def braces(text, i):
    """The whole template that starts at i."""
    depth, k = 0, i
    while k < len(text) - 1:
        two = text[k:k + 2]
        if two == '{{':
            depth, k = depth + 1, k + 2
        elif two == '}}':
            depth, k = depth - 1, k + 2
            if not depth:
                return text[i:k]
        else:
            k += 1
    return ''


def fields(template):
    """{name: value} of a template; bars inside links and inner templates do not count."""
    parts, depth, cur = [], 0, ''
    body, k = template[2:-2], 0
    while k < len(body):
        two = body[k:k + 2]
        if two in ('{{', '[['):
            depth, cur, k = depth + 1, cur + two, k + 2
        elif two in ('}}', ']]'):
            depth, cur, k = depth - 1, cur + two, k + 2
        elif body[k] == '|' and not depth:
            parts.append(cur)
            cur, k = '', k + 1
        else:
            cur, k = cur + body[k], k + 1
    parts.append(cur)
    return {a.strip().lower(): b.strip() for a, e, b in (p.partition('=') for p in parts[1:]) if e}


def link(text):
    """(article, shown name) of the first link, or the bare text."""
    t = re.sub(r'<ref.*?(/>|</ref>)|<!--.*?-->', '', text, flags=re.S)
    m = re.search(r'\[\[([^\]|]+)(?:\|([^\]]*))?\]\]', t)
    if m:
        return m[1].strip(), (m[2] or m[1]).strip()
    t = re.sub(r"\{\{[^{}]*\}\}|'''?|&nbsp;", ' ', t).strip(' *,')
    return None, ' '.join(t.split())


def day_of(text):
    m = re.search(r'(\d{4})\|0?(\d{1,2})\|0?(\d{1,2})', text)
    if m:
        return datetime.date(int(m[1]), int(m[2]), int(m[3]))
    m = re.search(r'(\d{1,2})\s+([A-Z][a-z]+)\s+(\d{4})', text)
    if m and m[2] in MONTHS:
        return datetime.date(int(m[3]), MONTHS[m[2]], int(m[1]))
    return None


def order(minute):
    a, _, b = minute.partition('+')
    return int(a) + int(b or 0) / 100


def scorers(text, team):
    out = []
    for row in re.split(r'\n\s*\*|^\s*\*|<br\s*/?>', text):
        for g in re.finditer(r'\{\{\s*goal\s*\|([^{}]*)\}\}', row, re.I):
            article, name = link(row)
            q = [x.strip() for x in g[1].split('|')]
            for i in range(0, len(q), 2):
                minute = re.sub(r"[^\d+]", '', q[i])
                if minute:
                    note = (q[i + 1] if i + 1 < len(q) else '').lower()
                    out.append(dict(team=team, name=name, full=re.sub(r'\s*\(.*\)$', '', article or name), minute=minute, penalty='pen' in note, own='o' in note and 'g' in note))
    return out


def matches(page, club, text):
    """Every finished match on a club's season page."""
    out, own = [], re.sub(r'\s*(F\.C\.|FC|CF|A\.F\.C\.|SSC|AC)\s*', ' ', club).strip()
    for m in re.finditer(r'\{\{\s*football ?box collapsible', text, re.I):
        f = fields(braces(text, m.start()))
        score, day = re.search(r'(\d+)\s*[–-]\s*(\d+)', re.sub(r'<ref.*', '', f.get('score', ''), flags=re.S)), day_of(f.get('date', ''))
        if not score or not day:
            continue
        a, b = link(f.get('team1', '')), link(f.get('team2', ''))
        goals = sorted(scorers(f.get('goals1', ''), 1) + scorers(f.get('goals2', ''), 2), key=lambda g: order(g['minute']))
        s = [0, 0]
        for g in goals:
            g['before'] = f'{s[0]}–{s[1]}'
            s[g['team'] - 1] += 1
            g['after'] = f'{s[0]}–{s[1]}'
        final = [int(score[1]), int(score[2])]
        round_ = f.get('round', '')
        out.append(dict(day=day.isoformat(), home=a[1] or own, away=b[1] or own, home_article=a[0] or club, away_article=b[0] or club, score=f'{final[0]}–{final[1]}', goals=goals, whole=s == final,
                        cup='Champions League' if 'Champions League' in round_ else 'Europa League' if 'Europa League' in round_ else 'cup' if re.search(r'Cup|Copa|Coppa|Pokal|Coupe', round_) else 'league', report=re.search(r'https?://\S+', f.get('report', '') + ' ')[0] if 'http' in f.get('report', '') else ''))
    return out


def recent(today, back=2, clubs=None):
    """Finished matches of the last days, the most interesting first."""
    clubs = clubs or list(CLUBS)
    pages = texts([f'{season(today)} {c} season' for c in clubs])
    out = {}
    for c in clubs:
        for m in matches(None, c, pages.get(f'{season(today)} {c} season', '')):
            if 0 <= (today - datetime.date.fromisoformat(m['day'])).days <= back:
                key = (m['day'], plain(m['home']).split()[0])
                if key not in out or len(m['goals']) > len(out[key]['goals']):
                    out[key] = m
    return sorted(out.values(), key=interest, reverse=True)


def interest(m):
    w = sorted((CLUBS.get(m[k], (1, ''))[0] for k in ('home_article', 'away_article')), reverse=True)
    return w[0] + w[1] * 1.2 + (5 if m['cup'] == 'Champions League' else 0) + min(6, len(m['goals'])) * .5 - (3 if m['cup'] == 'cup' else 0) + m['day'].count('') * 0


def tellable(m):
    """Goals that can become an episode: scored from play, and Wikipedia has all of them."""
    return [g for g in m['goals'] if not g['penalty'] and not g['own']] if m['whole'] else []


def squad(article):
    """[(number, position, full name, shown name, article)] from the club's article. The last one is the whole link, "Gavi (footballer)", or '' without a link."""
    out = []
    for text in texts([article]).values():
        for m in re.finditer(r'\{\{\s*f(?:s2?|ootball squad2?) player\s*\|', text, re.I):
            f = fields(braces(text, m.start()))
            a, shown = link(f.get('name', ''))
            if re.fullmatch(r'\d{1,2}', f.get('no', '')) and shown:
                out.append((f['no'], f.get('pos', ''), re.sub(r'\s*\(.*\)$', '', a or shown), shown, a or ''))
    return out


def manager_in(text):
    """(article, shown name) of the manager in the text of a club's article, or None when there is nobody or more than one."""
    box = re.search(r'\{\{\s*infobox (football|soccer) club', text, re.I)
    value = re.sub(r'<ref[^>]*/>|<ref.*?</ref>|<!--.*?-->', '', fields(braces(text, box.start())).get('manager', '') if box else '', flags=re.S)
    return link(value) if value.count('[[') == 1 else None


def manager(article):
    """Who manages this club today. Never ask the AI for this: it remembers the one before."""
    if os.environ.get('B2B_CHECK'):
        raise OSError('no internet in a check')
    return next((manager_in(t) for t in texts([article]).values()), None)


def number(people, name):
    """Shirt number of a player, or '' when it is not certain."""
    want = plain(name)
    hit = [p for p in people if want in (plain(p[2]), plain(p[3]))] or [p for p in people if want.split()[-1:] == plain(p[2]).split()[-1:] or want.split()[-1:] == plain(p[3]).split()[-1:]]
    nums = {p[0] for p in hit}
    return nums.pop() if len(nums) == 1 else ''


def club_named(text):
    """The club he typed in the bot, in Arabic or English."""
    words = {re.sub('[أإآ]', 'ا', w) for w in plain(text).split()}
    return next((c for c, (_, names) in CLUBS.items() if words & {re.sub('[أإآ]', 'ا', plain(n)) for n in names.split()}), None)
