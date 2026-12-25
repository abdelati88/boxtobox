"""Opens the pages that the AI says it read, and looks for the words that it says are there. A quote that is not on the page counts for nothing."""
import html
import html.parser
import ipaddress
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser

from wiki import AGENT, plain

LIMIT = 4_000_000
_robots = {}


class Words(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.skip, self.parts = 0, []

    def handle_starttag(self, tag, attrs):
        self.skip += tag in ('style', 'noscript', 'svg')
        if tag in ('p', 'br', 'li', 'div', 'td', 'h1', 'h2', 'h3'):
            self.parts.append(' ')

    def handle_endtag(self, tag):
        self.skip = max(0, self.skip - (tag in ('style', 'noscript', 'svg')))

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def public(url):
    q = urllib.parse.urlsplit(url)
    if q.scheme != 'https' or not q.hostname or q.username or q.port not in (None, 443):
        raise ValueError('not a normal https address')
    if any(not ipaddress.ip_address(a[4][0]).is_global for a in socket.getaddrinfo(q.hostname, 443, type=socket.SOCK_STREAM)):
        raise ValueError('not a public website')
    return q


class Careful(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, new):
        public(new)
        return super().redirect_request(req, fp, code, msg, headers, new)


def _open(url, limit=LIMIT, accept='text/html,application/xhtml+xml'):
    public(url)
    req = urllib.request.Request(url, headers={'User-Agent': AGENT, 'Accept': accept, 'Accept-Language': 'en'})
    with urllib.request.build_opener(Careful).open(req, timeout=30) as r:
        return r.read(limit).decode(r.headers.get_content_charset() or 'utf-8', errors='replace')


def allowed(q):
    """What the website says in robots.txt."""
    if q.hostname not in _robots:
        rules = urllib.robotparser.RobotFileParser()
        try:
            rules.parse(_open(f'https://{q.hostname}/robots.txt', 500_000).splitlines())
        except urllib.error.HTTPError as e:
            rules.allow_all = e.code in (404, 410)
            rules.disallow_all = not rules.allow_all
        except (OSError, ValueError):
            rules.disallow_all = True
        _robots[q.hostname] = rules
    return _robots[q.hostname].can_fetch('BoxToBoxFactory', q.geturl())


def text_of(url):
    q = public(url)
    if not allowed(q):
        raise ValueError('the website does not want programs to read it')
    raw = _open(url)
    p = Words()
    p.feed(raw)
    return ' '.join(p.parts) + ' ' + html.unescape(re.sub(r'\\u([0-9a-fA-F]{4})', lambda m: chr(int(m[1], 16)), raw))      # some sites keep the article in a script


def said(quote, text):
    """How much of the quote is really there: 1 = every three words in a row."""
    three = lambda t: [tuple(w[i:i + 3]) for w in [plain(t).replace("'", ' ').replace('-', ' ').split()] for i in range(len(w) - 2)]
    want, have = three(quote), set(three(re.sub(r'<[^>]+>', ' ', text)))
    return sum(x in have for x in want) / len(want) if len(want) >= 4 else 0


def verify(sources):
    """[(index, None or why not)]"""
    out, seen = [], set()
    for i, s in enumerate(sources):
        try:
            host = '.'.join(public(s['url']).hostname.split('.')[-2:])
            share = said(s['quote'], text_of(s['url']))
            why = None if share >= .75 else f'these words are not on the page (found {share:.0%} of them)'
            if why is None and host in seen:
                why = 'we already have a page from this website; use another one'
            if why is None:
                seen.add(host)
        except (ValueError, OSError, urllib.error.URLError) as e:
            why = f'our program could not open it ({str(e)[:80]})'
        out.append((i, why))
    return out
