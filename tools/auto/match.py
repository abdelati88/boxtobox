"""From a finished match to an episode: the facts from match reports, checked page by page; then the drawing and the script."""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, '..'), os.path.join(HERE, '..', 'plays')]
import rebuild
import sources
import stage
import wiki
import writer
from brain import ask
from stage import Bad

CREDIT = 'Drawn from match reports. Positions are approximate'
SHORT = {'Manchester United': 'Man United', 'Manchester City': 'Man City', 'Tottenham Hotspur': 'Tottenham', 'Wolverhampton Wanderers': 'Wolves', 'Brighton & Hove Albion': 'Brighton', 'Newcastle United': 'Newcastle',
         'Nottingham Forest': "Nott'm Forest", 'West Ham United': 'West Ham', 'Leeds United': 'Leeds', 'Paris Saint-Germain': 'PSG', 'Bayern Munich': 'Bayern', 'Borussia Dortmund': 'Dortmund', 'Atlético Madrid': 'Atlético',
         'Leicester City': 'Leicester', 'Ipswich Town': 'Ipswich', 'Coventry City': 'Coventry', 'Hull City': 'Hull', 'Inter Milan': 'Inter', 'AC Milan': 'Milan'}
# shirt, shorts. Teams that are missing here play in white and dark blue.
SHIRTS = {'Arsenal F.C.': ('#d3202c', '#fff7ee'), 'Manchester City F.C.': ('#7cc4ee', '#fff7ee'), 'Liverpool F.C.': ('#c8102e', '#c8102e'), 'Manchester United F.C.': ('#d81f26', '#fff7ee'), 'Chelsea F.C.': ('#2347b0', '#2347b0'),
          'Tottenham Hotspur F.C.': ('#f3efe6', '#1a2747'), 'Newcastle United F.C.': ('#23262e', '#23262e'), 'Aston Villa F.C.': ('#7a1f3d', '#fff7ee'), 'Crystal Palace F.C.': ('#2a52c9', '#c4122e'), 'Everton F.C.': ('#2347b0', '#fff7ee'),
          'Brighton & Hove Albion F.C.': ('#2a6fd6', '#2a6fd6'), 'West Ham United F.C.': ('#7a263a', '#fff7ee'), 'Fulham F.C.': ('#f3efe6', '#1b2233'), 'Brentford F.C.': ('#d3202c', '#1b2233'), 'AFC Bournemouth': ('#c4122e', '#1b2233'),
          'Wolverhampton Wanderers F.C.': ('#f2a71b', '#1b2233'), 'Nottingham Forest F.C.': ('#c8102e', '#fff7ee'), 'Leeds United F.C.': ('#f3efe6', '#f3efe6'), 'Sunderland A.F.C.': ('#d3202c', '#1b2233'), 'Ipswich Town F.C.': ('#2347b0', '#fff7ee'),
          'Coventry City F.C.': ('#7cc4ee', '#7cc4ee'), 'Hull City A.F.C.': ('#f08a24', '#1b2233'), 'Leicester City F.C.': ('#2347b0', '#fff7ee'), 'Burnley F.C.': ('#7a263a', '#fff7ee'), 'Southampton F.C.': ('#d3202c', '#1b2233'),
          'Real Madrid CF': ('#f3efe6', '#f3efe6'), 'FC Barcelona': ('#8a1f4b', '#1f3f8f'), 'Atlético Madrid': ('#d3202c', '#2347b0'), 'FC Bayern Munich': ('#d3202c', '#d3202c'), 'Borussia Dortmund': ('#f4c430', '#1b2233'),
          'Paris Saint-Germain FC': ('#1f2a5c', '#1f2a5c'), 'Inter Milan': ('#1f57b8', '#1b2233'), 'AC Milan': ('#b5121b', '#fff7ee'), 'Juventus FC': ('#f3efe6', '#1b2233'), 'SSC Napoli': ('#2f9be0', '#fff7ee')}


def short(name):
    return SHORT.get(name, re.sub(r'\s+(F\.?C\.?|A\.?F\.?C\.?|CF)$', '', name))


def rgb(c):
    return [int(c[i:i + 2], 16) for i in (1, 3, 5)]


def kit(shirt, shorts):
    light = sum(a * b for a, b in zip(rgb(shirt), (.3, .59, .11)))
    return dict(shirt=shirt, sleeve=shirt, shorts=shorts, sock=shirt, line='#%02x%02x%02x' % tuple(int(v * .55) for v in rgb(shirt)), text='#1b2233' if light > 150 else '#fff7ee')


def kits(attack, defence):
    apart = lambda a, b: sum(abs(x - y) * w for x, y, w in zip(rgb(a), rgb(b), (1, 1.4, .8)))
    a = SHIRTS.get(attack, ('#f3efe6', '#1a2747'))
    choice = [SHIRTS.get(defence, ('#24345c', '#24345c')), ('#f3efe6', '#1a2747'), ('#24345c', '#24345c'), ('#f4c430', '#1b2233')]
    d = next(x for x in choice if apart(a[0], x[0]) > 190)
    return dict(att=kit(*a), **{'def': kit(*d)}, gkAtt=kit('#3fae6a', '#2f8f55'), gkDef=kit('#e9d84a', '#cdbb2f') if d[0] != '#f4c430' and a[0] != '#f4c430' else kit('#b96ad9', '#8d45aa'))


def pick(goals, answer):
    m = re.sub(r'[^\d+]', '', answer['minute'])
    same = [g for g in goals if g['minute'] == m] or [g for g in goals if m and abs(wiki.order(g['minute']) - wiki.order(m)) <= 1.01]
    last = lambda n: wiki.plain(n).split()[-1]
    return next((g for g in same if last(g['full']) in wiki.plain(answer['scorer']) or last(g['name']) in wiki.plain(answer['scorer'])), None)


def research(match):
    """The goal, and facts that stand on at least two pages which our own program opened."""
    goals = wiki.tellable(match)
    if not goals:
        raise Bad('no goal from play that Wikipedia knows completely')
    ask_for, bad = writer.find_prompt(match, goals), []
    for turn in range(3):
        a = ask(f'research {turn + 1}', ask_for, writer.FIND, web=True)
        goal, bad = pick(goals, a['goal']), []
        if not goal:
            bad.append(f'the goal {a["goal"]} is not in the list')
        checked = sources.verify(a['sources'])
        good = [i for i, why in checked if why is None]
        bad += [f'page {i} ({a["sources"][i]["url"]}): {why}' for i, why in checked if why]
        facts = [f['text'].strip() for f in a['facts'] if set(f['sources']) & set(good)]
        print(f'   pages that check out: {len(good)} of {len(checked)}, facts kept: {len(facts)} of {len(a["facts"])}', *bad, sep='\n    - ', flush=True)
        if goal and len(good) >= 2 and len(facts) >= 3:
            return goal, facts, [dict(site=a['sources'][i]['site'], url=a['sources'][i]['url']) for i in good], a
        ask_for = writer.find_prompt(match, goals) + f'\n\nYOUR LAST ANSWER\n{json.dumps(a, ensure_ascii=False)}\n\nPROBLEMS\n- ' + '\n- '.join(bad or ['too few facts']) + '\n\nKeep the goal if the pages describe it well. Find other pages for the ones that failed, copy the quotes exactly, and return the whole answer again.'
    raise Bad('not enough readable match reports: ' + '; '.join(bad)[:400])


def prefix(match):
    """How the id of every episode about this match begins."""
    w = lambda t: re.sub(r'[^a-z0-9]', '', wiki.plain(short(t)))[:10]
    return f"match-{match['day'][5:].replace('-', '')}-{w(match['home'])}-{w(match['away'])}-"


def ident(match, goal):
    return prefix(match) + re.sub('[^a-z0-9]', '', wiki.plain(goal['name']))[:10] + re.sub('[^0-9]', '', goal['minute'])


def episode(match):
    goal, facts, pages, a = research(match)
    home = goal['team'] == 1
    att, de = ('home', 'away') if home else ('away', 'home')
    squads = {k: wiki.squad(match[k + '_article']) for k in ('home', 'away')}
    line = lambda side: a.get(f'back_line_{side}') if a.get(f'back_line_{side}') in (3, 4, 5) else None
    back = {side: 3 if line(side) in (3, 5) else 4 for side in ('home', 'away')}
    row = lambda s: f'{short(match["home"])} {s} {short(match["away"])}'
    about = [f'{match["home"]} {goal["after"]} {match["away"]} after this goal ({goal["before"]} before it), minute {goal["minute"]}, scorer {goal["full"]}', *facts]
    text = '\n'.join('- ' + f for f in about)
    allowed = set(writer.numbers(' '.join(about))) | {int(x) for x in re.findall(r'\d+', goal['after'] + ' ' + goal['minute'])}
    names = {}

    def more(q):
        out = []
        if writer.names_only(q['lines'][0]['text'], [match['home'], match['away'], short(match['home']), short(match['away'])]):
            out.append('line 1 starts with nothing but the names of the teams. Start with what is surprising')
        for p in q['people']:
            mine, other = (squads[att], squads[de]) if p['team'] == 'att' else (squads[de], squads[att])
            p['number'] = names[p['id']] = wiki.number(mine, p['name'])
            known = lambda people: any(wiki.plain(p['name']).split()[-1] in (wiki.plain(x[2]) + ' ' + wiki.plain(x[3])).split() for x in people)
            if mine and not known(mine):
                out.append(f'{p["name"]} does not play for {match[att if p["team"] == "att" else de]}' + (f', but for {match[de if p["team"] == "att" else att]}' if known(other) else '. Remove him or correct the name'))
        last = next((p['name'] for p in q['people'] if p['id'] == q['steps'][-1]['who']), '')
        if wiki.plain(last).split()[-1:] not in (wiki.plain(goal['full']).split()[-1:], wiki.plain(goal['name']).split()[-1:]):
            out.append(f'the last step must be the finish of {goal["name"]}')
        return out

    def build(q):
        q.update(back_line_att=back[att], back_line_def=back[de])
        scene, moments, acts = rebuild.rebuild(q)
        sites = ', '.join(dict.fromkeys(p['site'] for p in pages))
        head = dict(id=ident(match, goal), kind='match', title=q['title'], why=q['why'],
                    description=f'{q["lesson"]}\n\n{row(goal["after"])}, {goal["minute"]}\' {goal["full"]}. The board is drawn from match reports, so positions are approximate.\nReports: {sites}.',
                    hashtags=['#football', '#soccer', '#tactics', *q['hashtags'][:2], '#shorts'], kits=kits(match[att + '_article'], match[de + '_article']),
                    sounds={p['name']: p['ipa'][:40] for p in q['people'] if p.get('ipa')}, score=dict(minute=goal['minute'] + "'", before=row(goal['before']), after=row(goal['after'])), credit=CREDIT,
                    day=match['day'], pages=pages, look=f'https://www.youtube.com/results?search_query={short(match["home"])}+{short(match["away"])}+{goal["name"]}+goal+highlights'.replace(' ', '+'))
        return stage.make(q, scene, moments, acts, head)

    pack, _ = writer.write('match', writer.match_prompt(match, goal, text, a.get('unsure', []), f'{match["home"]} {back["home"]}, {match["away"]} {back["away"]}'), writer.MATCH_SCHEMA, build, text, allowed, names=True, more=more)
    return pack
