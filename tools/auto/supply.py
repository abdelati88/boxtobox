#!/usr/bin/env python3
"""Keeps episodes coming, by itself. The worker starts it in the background; nobody has to call it.

  supply.py auto --left N      an episode about yesterday's big match, if there was one; otherwise a new play when fewer than KEEP are left
  supply.py match [club]       the newest match (of that club), because he asked for it in the bot
  supply.py idea <id>          an episode about one idea of the analysts (tools/auto/watch.py), because he chose it in the bot
  supply.py ideas              only look what the analysts talk about now
  supply.py week               the long video of this week (tools/auto/long.py), in about seven parts
  supply.py play               one more play
  --used id,id                 match episodes that he has seen already

The episode goes to jobs/made/, and what happened to jobs/made/last.json: {"id": ...} or {"error": code, "why": text}.
"""
import argparse
import datetime
import os
import re
import signal
import sys
import traceback
import zoneinfo

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, '..'), os.path.join(HERE, '..', 'plays')]
import long
import match
import plays
import watch
import wiki
import writer
from brain import NoBrain
from common import ROOT, load, save
from stage import Bad

MADE = os.path.join(ROOT, 'jobs', 'made')
KEEP, TRIES = 5, 2
ENOUGH = 11.5                                        # how interesting a match must be to get an episode without being asked
CAIRO = zoneinfo.ZoneInfo('Africa/Cairo')


class Nothing(Exception):
    pass


def journal(update=None):
    path = os.path.join(MADE, 'journal.json')
    j = load(path) if os.path.exists(path) else dict(matches={}, plays={})
    if update:
        update(j)
        save(path, j)
    return j


def key(m):
    return f'{m["day"]} {m["home"]} {m["away"]}'


def keep(pack):
    if not re.fullmatch(r'[a-z0-9-]{3,52}', pack['id']):
        raise Bad('bad id ' + pack['id'])
    save(os.path.join(MADE, pack['id'] + '.json'), pack, compact=True)
    return pack['id']


def told(m):
    """The episode that this match has already, from here or from GitHub."""
    return next((i for i in all_told() if i.startswith(match.prefix(m))), None)


def age(m, today):
    return (today - datetime.date.fromisoformat(m['day'])).days


def worth_telling(m, today, ideas):
    """A big match of yesterday, or one of the last days that the analysts still talk about."""
    return wiki.interest(m) + watch.heat(m, ideas) - 1.2 * max(0, age(m, today) - 1)


def make_match(club=None, asked=False, used=(), idea=None):
    today = datetime.datetime.now(CAIRO).date()
    done = journal()['matches']
    if not asked and any(x.get('made') == today.isoformat() for x in done.values()):
        raise Nothing('today already has a match episode')
    games = [m for m in wiki.recent(today, 9 if asked else 6, [club] if club else None) if wiki.tellable(m)]
    ideas, without = watch.ideas() if asked else watch.calmly(games), ()
    if idea:                                         # he chose it from the list in the bot
        found = [m for m in games if watch.game(m) == idea['match']]
        without = [i for i in all_told() if found and i.startswith(match.prefix(found[0]))]
    elif asked:                                      # the newest one first, then the most interesting
        found = sorted(games, key=lambda m: (m['day'], wiki.interest(m)), reverse=True)
        found = [m for m in found if told(m) not in used]
        if found and told(found[0]):                 # written already, and he has not seen it
            return told(found[0])
    else:
        found = [m for m in games if worth_telling(m, today, ideas) >= ENOUGH and not told(m) and done.get(key(m), {}).get('tries', 0) < TRIES]
        found.sort(key=lambda m: worth_telling(m, today, ideas), reverse=True)
    if not found:
        raise Nothing('no finished match to tell')
    m = found[0]
    print(datetime.datetime.now().isoformat(timespec='seconds'), 'match:', m['home'], m['score'], m['away'], m['day'], flush=True)

    def note(**q):
        journal(lambda j: j['matches'].setdefault(key(m), dict(tries=0)).update(q))
    note(tries=done.get(key(m), {}).get('tries', 0) + 1)
    try:
        i = keep(match.episode(m, [idea] if idea else watch.about(m, ideas)[:5], without))
    except Bad as e:
        note(why=str(e)[:500])
        raise Bad(f'{m["home"]} {m["score"]} {m["away"]}: {e}')
    except NoBrain:
        note(tries=done.get(key(m), {}).get('tries', 0))      # not the match's fault
        raise
    note(id=i, made=today.isoformat())
    return i


def all_told():
    """Every match episode that exists, from here or from GitHub."""
    return [f[:-5] for folder in (os.path.join(ROOT, 'episodes'), MADE) if os.path.isdir(folder) for f in sorted(os.listdir(folder)) if f.startswith('match-') and f.endswith('.json')]


def make_week():
    """The long video. What is written stays written: the next try goes on where this one stopped."""
    today = datetime.datetime.now(CAIRO).date()
    if os.path.exists(os.path.join(MADE, long.week_id(today) + '.json')):
        return long.week_id(today)
    games = [m for m in wiki.recent(today, 8) if wiki.tellable(m)]
    told_ = [p['researched'] for p in (load(os.path.join(MADE, i + '.json')) for i in all_told() if os.path.exists(os.path.join(MADE, i + '.json'))) if p.get('researched') and age(p, today) <= 8]
    video, *parts = long.write(today, games, watch.calmly(games), told_, MADE)
    for p in [*parts, video]:                        # the video last: without its parts nobody may see it
        keep(p)
    return video['id']


def list_ideas():
    """A fresh look at what the analysts talk about."""
    games = [m for m in wiki.recent(datetime.datetime.now(CAIRO).date(), 9) if wiki.tellable(m)]
    if not watch.think(games, force=True):
        raise Nothing('the analysts talk about no goal that we can tell')


def used_goals():
    """Goals of the library that already became an episode."""
    out = set()
    for folder in (os.path.join(ROOT, 'episodes'), MADE):
        for f in os.listdir(folder) if os.path.isdir(folder) else []:
            if f.startswith('play-') and f.endswith('.json'):
                out.add(load(os.path.join(folder, f)).get('source'))
    with open(os.path.join(plays.LIBRARY, 'used.txt'), encoding='utf-8') as f:
        return out | set(f.read().split())


def worth(entry):
    """Long moves with many players and good tracking first."""
    t = [a for a in entry['acts']]
    return min(6, len(t)) + 2 * entry['quality']['seen'] + entry['quality']['goal_tracked'] + sum('run: ' in f for f in entry['facts']) * .4


def make_play():
    j, gone = journal(), used_goals()
    left = [plays.load(n) for n in plays.names() if n not in gone and j['plays'].get(n, {}).get('tries', 0) < TRIES]
    if not left:
        raise Nothing('every goal of the library is used')
    e = max(left, key=worth)
    journal(lambda j: j['plays'].setdefault(e['id'], dict(tries=0)).update(tries=j['plays'].get(e['id'], {}).get('tries', 0) + 1))
    facts = '\n'.join('- ' + f for f in e['facts'])
    allowed = {n for f in e['facts'] for n in writer.numbers(f)} | {round(float(x)) for f in e['facts'] for x in re.findall(r'\d+\.\d+', f)} | {int(p['n']) for p in e['scene']['players']}
    pack, _ = writer.write('play', writer.play_prompt(e), writer.PLAY_SCHEMA, lambda q: plays.episode(e, q), facts, allowed)
    taken = {f[:-5] for folder in (os.path.join(ROOT, 'episodes'), MADE) if os.path.isdir(folder) for f in os.listdir(folder)}
    while pack['id'] in taken:
        pack['id'] = pack['id'][:44] + '-' + e['id'][-4:] if not pack['id'].endswith(e['id'][-4:]) else pack['id'] + 'b'
    return keep(pack)


def run(args):
    p = argparse.ArgumentParser()
    p.add_argument('what', nargs='?', default='auto', choices=['auto', 'match', 'idea', 'ideas', 'week', 'play'])
    p.add_argument('which', nargs='?')
    p.add_argument('--left', type=int, default=0)
    p.add_argument('--used', default='')
    a = p.parse_args(args)
    what, left = a.what, a.left
    if what == 'match':
        return dict(kind='match', id=make_match(a.which, asked=True, used=set(a.used.split(','))))
    if what == 'idea':
        q = next((x for x in watch.ideas() if x['id'] == a.which and x['match']), None)
        if not q:
            raise Nothing('this idea is not in the list any more')
        return dict(kind='match', id=make_match(asked=True, idea=q))
    if what == 'ideas':
        list_ideas()
        return dict(kind='ideas')
    if what == 'week':
        return dict(kind='week', id=make_week())
    if what == 'play':
        return dict(kind='play', id=make_play())
    try:
        return dict(kind='match', id=make_match())
    except (Nothing, Bad, OSError) as e:             # no match, or no good reports: the plays keep the channel going
        print('  ', e, flush=True)
        if left >= KEEP:
            raise Nothing('enough plays are ready')
    return dict(kind='play', id=make_play())


def main():
    os.makedirs(MADE, exist_ok=True)
    signal.signal(signal.SIGTERM, lambda *a: sys.exit('stopped'))      # the worker needs the AI for something else; what is finished is saved
    try:
        r = run(sys.argv[1:])
    except Nothing as e:
        r = dict(error='nothing', why=str(e))
    except NoBrain as e:
        r = dict(error='no_ai', why=str(e)[:600])
    except Bad as e:
        r = dict(error='bad', why=str(e)[:600])
    except OSError as e:
        r = dict(error='offline', why=str(e)[:300])
    except Exception as e:
        traceback.print_exc()
        r = dict(error='crash', why=f'{type(e).__name__}: {e}'[:300])
    if 'week' in sys.argv[1:2]:
        r['kind'] = 'week'
    r['at'] = datetime.datetime.now(CAIRO).isoformat(timespec='minutes')
    save(os.path.join(MADE, 'last.json'), r)
    print(r, flush=True)


if __name__ == '__main__':
    main()
