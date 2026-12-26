#!/usr/bin/env python3
"""Keeps episodes coming, by itself. The worker starts it in the background; nobody has to call it.

  supply.py auto --left N      the strongest topic of today: what the football pages talk about (topic.py) or a goal of yesterday's big match (match.py);
                               when there is neither, a new play, if fewer than KEEP are left
  supply.py match [club]       the newest match (of that club), because he asked for it in the bot
  supply.py idea <id>          an episode about one topic of the list in the bot (tools/auto/watch.py)
  supply.py topic "<words>"    an episode about a topic that he sent himself: a few words, or the link of a post, a video or an article
  supply.py ideas              only look what the pages talk about now
  supply.py week [<id/words>]  the long video of this week: one topic in five parts (topic.py), or five goals (long.py) when no topic has enough facts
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
import topic
import watch
import wiki
import writer
from brain import NoBrain
from common import ROOT, Stop, load, save
from stage import Bad

MADE = os.path.join(ROOT, 'jobs', 'made')
KEEP, TRIES = 5, 2
ENOUGH = 11.5                                        # how interesting a match must be to get an episode without being asked
STRONG = 11.0                                        # and a topic of the pages
CAIRO = zoneinfo.ZoneInfo('Africa/Cairo')


class Nothing(Exception):
    pass


def journal(update=None):
    path = os.path.join(MADE, 'journal.json')
    j = {**dict(matches={}, plays={}, topics={}), **(load(path) if os.path.exists(path) else {})}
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


def worth_topic(q, today):
    """On the same scale as worth_telling(): how strong the topic is, how many pages talk about it, how big the club is, and how old it is."""
    said = ' ' + wiki.plain(q['idea']) + ' '
    club = max((w for w, names in wiki.CLUBS.values() if any(f' {n} ' in said for n in names.split() if n.isascii())), default=4)
    newest = max((x.get('day') or today.isoformat() for x in q['items']), default=today.isoformat())
    return 5.5 + 1.6 * q['strength'] + (len({x['name'] for x in q['items']}) - 1) + .35 * club - .5 * max(0, (today - datetime.date.fromisoformat(newest)).days)


def made_packs():
    return [load(os.path.join(MADE, f)) for f in sorted(os.listdir(MADE)) if re.fullmatch(r'(topic|week)-[a-z0-9-]+\.json', f)] if os.path.isdir(MADE) else []


def told_topics():
    """What we have explained already, the newest first, so that the pages do not send us round in circles."""
    packs = sorted((p for p in made_packs() if p.get('kind') in ('topic', 'week')), key=lambda p: p.get('day', ''), reverse=True)
    return list(dict.fromkeys(filter(None, (p.get('topic') or (p.get('researched') or {}).get('subject') for p in packs))))[:40]


def make_auto(left):
    """One new episode a day, the strongest thing there is: a topic of the pages or a goal of a big match. After a match a topic goes first, and the other way round."""
    today, j = datetime.datetime.now(CAIRO).date(), journal()
    made = sorted((x['made'], kind) for kind in ('matches', 'topics') for x in j[kind].values() if x.get('made'))
    options, why = [], 'today already has a new episode'
    if not made or made[-1][0] != today.isoformat():
        options, why = strongest(today, j, made[-1][1] if made else None), 'no finished match and no strong topic'
    else:
        watch.refresh()                              # the pages are read all day long, also when the episode of today is written
    for _, kind, x in options[:3]:                   # when one has no good pages, the next one gets its chance
        try:
            return dict(kind='match', id=make_match(only=x)) if kind == 'matches' else dict(kind='topic', id=make_topic(x))
        except Bad as e:
            print('  ', e, flush=True)
            why = str(e)
    print('  ', why, flush=True)
    if left >= KEEP:
        raise Nothing('enough plays are ready')
    return dict(kind='play', id=make_play())


def strongest(today, j, last):
    """[(how strong, matches or topics, the thing itself)]. `last` is what the newest episode was about."""
    games = [m for m in wiki.recent(today, 6) if wiki.tellable(m)]
    ideas = watch.calmly(games, told_topics())
    options = [(worth_telling(m, today, ideas), 'matches', m) for m in games if not told(m) and j['matches'].get(key(m), {}).get('tries', 0) < TRIES and worth_telling(m, today, ideas) >= ENOUGH]
    options += [(worth_topic(q, today), 'topics', q) for q in ideas if q.get('kind', 'goal') != 'goal' and not j['topics'].get(q['id'], {}).get('made') and j['topics'].get(q['id'], {}).get('tries', 0) < TRIES and worth_topic(q, today) >= STRONG]
    return sorted(options, key=lambda o: o[0] + 2 * (last is not None and o[1] != last), reverse=True)


def make_topic(q):
    today, tries = datetime.datetime.now(CAIRO).date(), journal()['topics'].get(q['id'], {}).get('tries', 0)
    print(datetime.datetime.now().isoformat(timespec='seconds'), 'topic:', q['idea'][:160], flush=True)

    def note(**more):
        journal(lambda j: j['topics'].setdefault(q['id'], dict(idea=q['idea'], tries=0)).update(more))
    note(tries=tries + 1)
    taken = {f[:-5] for f in os.listdir(MADE) if f.startswith('topic-')} if os.path.isdir(MADE) else set()
    try:
        i = keep(topic.episode(q, today, taken))
    except Bad as e:
        note(why=str(e)[:500])
        raise
    except NoBrain:
        note(tries=tries)                            # not the topic's fault
        raise
    note(id=i, made=today.isoformat())
    return i


def make_match(club=None, asked=False, used=(), idea=None, only=None):
    today = datetime.datetime.now(CAIRO).date()
    done = journal()['matches']
    games = [only] if only else [m for m in wiki.recent(today, 9, [club] if club else None) if wiki.tellable(m)]
    ideas, without = watch.ideas(), ()
    if idea:                                         # he chose it from the list in the bot
        found = [m for m in games if watch.game(m) == idea['match']]
        without = [i for i in all_told() if found and i.startswith(match.prefix(found[0]))]
    elif asked:                                      # the newest one first, then the most interesting
        found = sorted(games, key=lambda m: (m['day'], wiki.interest(m)), reverse=True)
        found = [m for m in found if told(m) not in used]
        if found and told(found[0]):                 # written already, and he has not seen it
            return told(found[0])
    else:
        found = games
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


def wanted(which):
    """The topic with this number in the list, or a new one from his own words."""
    return next((q for q in watch.ideas() if q['id'] == which), None) or watch.lead(which)


def make_week(which=None):
    """The long video. What is written stays written: the next try goes on where this one stopped."""
    today = datetime.datetime.now(CAIRO).date()
    week, there = long.week_id(today), lambda i: os.path.exists(os.path.join(MADE, i + '.json'))
    if which:                                        # he wants this topic, also when the week has its video already
        q = wanted(which)
        if q.get('kind') == 'goal':
            raise Bad('one goal is not enough for a long video')
        notes = os.path.join(MADE, 'week-notes', f'{week}-{q["id"]}')
        named = long.Notes(notes).get('week') or next(i for i in (week + x for x in ('', *'bcdefghij')) if not there(i))
        long.Notes(notes).put('week', named)
        return keep_week(topic.long_video(named, today, [q], MADE, notes))
    if there(week):
        return week
    games = [m for m in wiki.recent(today, 8) if wiki.tellable(m)]
    notes = long.Notes(os.path.join(MADE, 'week-notes', week + '-topic'))
    tries, ideas = notes.get('tries') or 0, watch.ideas() if (notes.get('topic') or {}).get('found') else watch.calmly(games, told_topics(), strict=True)
    if tries < TRIES:
        leads = sorted((q for q in ideas if q.get('rich') and q['kind'] != 'goal'), key=lambda q: worth_topic(q, today), reverse=True)
        try:
            return keep_week(topic.long_video(week, today, leads, MADE, notes.folder))
        except Bad as e:
            notes.put('tries', tries + 1)
            if notes.get('plan') and tries + 1 < TRIES:
                raise                                # the topic is good, one part is not yet: next time
            print('  ', e, '-> five goals of the week instead', flush=True)
    told_ = [p['researched'] for p in (load(os.path.join(MADE, i + '.json')) for i in all_told() if there(i)) if p.get('researched') and age(p, today) <= 8]
    return keep_week(long.write(today, games, ideas, told_, MADE))


def keep_week(packs):
    video, *parts = packs
    for p in [*parts, video]:                        # the video last: without its parts nobody may see it
        keep(p)
    return video['id']


def list_ideas():
    """A fresh look at what the pages talk about."""
    games = [m for m in wiki.recent(datetime.datetime.now(CAIRO).date(), 9) if wiki.tellable(m)]
    if not watch.think(games, force=True, told=told_topics()):
        raise Nothing('the pages talk about nothing that we can tell')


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
    p.add_argument('what', nargs='?', default='auto', choices=['auto', 'match', 'idea', 'topic', 'ideas', 'week', 'play'])
    p.add_argument('which', nargs='?')
    p.add_argument('--left', type=int, default=0)
    p.add_argument('--used', default='')
    a = p.parse_args(args)
    if a.what == 'match':
        return dict(kind='match', id=make_match(a.which, asked=True, used=set(a.used.split(','))))
    if a.what in ('idea', 'topic'):
        q = wanted(a.which) if a.what == 'topic' else next((x for x in watch.ideas() if x['id'] == a.which), None)
        if not q:
            raise Nothing('this topic is not in the list any more')
        return dict(kind='match', id=make_match(asked=True, idea=q)) if q['match'] and q.get('kind', 'goal') == 'goal' else dict(kind='topic', id=make_topic(q))
    if a.what == 'ideas':
        list_ideas()
        return dict(kind='ideas')
    if a.what == 'week':
        return dict(kind='week', id=make_week(a.which))
    if a.what == 'play':
        return dict(kind='play', id=make_play())
    try:
        return make_auto(a.left)
    except OSError as e:                             # the internet is away: the plays keep the channel going
        print('  ', e, flush=True)
        if a.left >= KEEP:
            raise Nothing('enough plays are ready')
    return dict(kind='play', id=make_play())


def main():
    os.makedirs(MADE, exist_ok=True)
    signal.signal(signal.SIGTERM, lambda *a: sys.exit('stopped'))      # the worker needs the AI for something else; what is finished is saved
    try:
        r = run(sys.argv[1:])
    except Nothing as e:
        r = dict(error='nothing', why=str(e))
    except Stop as e:                                # a link that nobody can read: the message is for him
        r = dict(error='stop', why=str(e))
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
