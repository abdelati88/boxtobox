"""Writes the long video of the week: five goals and the one idea that connects them. It lasts more than six minutes and he records it in seven short parts.

Every finished step is saved at once in jobs/made/week-notes/<week>/, so a usage limit of the AI tool or a closed Mac only pauses the work.
Nothing here is believed: each part goes through the same checks as a Short (numbers, names, the drawing, a fact check).
"""
import datetime
import itertools
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, '..'), os.path.join(HERE, '..', 'plays')]
import match
import photos
import watch
import wide
import wiki
import writer
from brain import TEXT, WHOLE, YES, arr, ask, maybe, obj, one_of
from common import load, save
from stage import Bad

GOALS, ASK = 5, 11                                   # goals in a video, and how many we may try to research
LEAST = dict(opening=22, goal=66, end=32)            # seconds of each part at least: together more than six minutes, even if he reads fast
NUMBER = ['one', 'two', 'three', 'four', 'five']
_line = dict(text=TEXT, say=maybe(TEXT), view=one_of(*wide.VIEWS), ball=YES, sync=arr(obj(word=TEXT, moment=TEXT), 0, 3), marks=arr(writer.MARK, 0, 8))
CHAPTER = obj(**writer.MOVE, note=TEXT, goal_after=WHOLE, lines=arr(obj(**_line, **{'from': TEXT}, to=TEXT), 13, 20))
PLAN = obj(theme=TEXT, title=TEXT, why=TEXT, thumb=arr(TEXT, 2, 2), hashtags=arr(TEXT, 1, 3), goals=arr(obj(goal=WHOLE, angle=TEXT, note=TEXT), GOALS, GOALS))
TALK = obj(**_line, goal=maybe(WHOLE), poster=maybe(TEXT), **{'from': maybe(TEXT)}, to=maybe(TEXT))
FRAME = obj(opening=arr(TALK, 4, 8), end=arr(TALK, 7, 12))

STYLE = """- Present tense, short common words, spoken to the viewer ("Watch...", "Look at..."). No hype words (insane, masterclass, unreal), no idioms a learner would not know, no words that are hard to say. Never talk about "this video" or "this channel".
- `say`: the same line with the same number of words, numbers as words ("26" -> "twenty-six", "3-1" -> "three-one"), and hard names spelled the way they sound ("Guimarães" -> "Gimaraesh"). null when nothing changes."""

MARKS = """- `sync` ties a word of the line to a moment, for example the word "gives" to the moment the pass leaves.
- `marks` say what to point at (unused fields are null):
  star {who}: ring and name on the player the line is about (one or two per line).  rival {who}: red ring on a defender, or on several ("d_lcb d_rcb"); name true to show the name of one.
  run {who, from, to}: draws his run while it happens.  ball {from, to}: draws the way of the ball.
  gap {a, b, text}: a line between two players with a short text.  tag {who, text}: a short text next to a player, at most 12 letters.
  space {who, at}: marks the free ground where this player will be at that moment.
  arrow {who or "ball", from, to, text}: a drawn arrow for a run or a pass; text like "1 pass", "2 run". Only after the goal.
  `word`: the mark waits until he says this word. `tone`: red, mint, peach, paper or ink, normally null.
- `ball` false: the ball is not needed in this picture, so the camera may go closer to the marked players. Normally true.
- At most 3 texts at the same time. Point only at what the words talk about."""

VOICE = f"""THE VIDEO: once a week, about seven minutes, wide screen. Five goals of this week and one idea that connects them. A football fan from Egypt reads your lines aloud, in simple English, next to a board where small players act out every goal.
You write ONE CHAPTER now: one goal, 65 to 85 seconds.

THE LINES
- 15 to 18 lines, 145 to 180 words together, 3 to 15 words each. `goal_after` = how many lines come before the goal: 8 to 10. Then one very short line at the goal, 1 to 5 words ("Roof of the net. 3-1."). Then 5 to 7 lines that look at it again.
- Line 1 gives the number and the match in one line: "Number two. Liverpool against Tottenham, and there is still no goal." Then the situation: what is hard for this team now? Then the move, one action per line. The last line before the goal ends with tension.
- Looking again is why people watch a long video: show what they missed the first time. Where was the free space, and who made it? When does the run start? Who should have seen it, and what could he do? One question or one answer per line. Not the same words again.
- The last line starts with "So" and tells a player what to copy.
- `note`: that lesson as a sign on the screen, 2 to 4 words, at most 24 letters: "Go over them".
{STYLE}

THE PICTURE. Every line shows a part of the move: `from` and `to` are moments (a name like "s3" or "e2", also with "+0.4" or "-0.4").
- Until the goal, time only goes forward, and a line starts where the line before ended. If `from` and `to` are the same, the picture waits while he explains. The last `to` before the goal is at most the moment "shot".
- `steps`: he talks for half a minute before the goal, so begin as early in the move as the reports allow, with up to 9 actions.
- The line at the goal: from "goal" to "goal". After it, every line may show any part of the move again, slowly: 0 to 3 seconds of the move per line.
- `view`: "tv" for the move itself, "top" from high above when it is about space or the shape of a team, "left" or "right" from that touchline when it is about timing or a line. Change the view when the thought changes, not in every line.
{MARKS}"""

OK = ' Also fine: explanations how football works in general, what a player could have done, where to look, and words about the camera or the picture ("from above", "look again").'


def words(lines):
    return sum(len(x['text'].split()) for x in lines)


def week_id(day):
    return f'week-{day - datetime.timedelta(days=day.weekday()):%m%d}'


class Notes:
    """What is finished already."""

    def __init__(self, folder):
        self.folder = folder

    def path(self, name):
        return os.path.join(self.folder, name + '.json')

    def get(self, name):
        return load(self.path(name)) if os.path.exists(self.path(name)) else None

    def put(self, name, value):
        save(self.path(name), value, compact=True)
        return value


# ---- 1. five goals with enough facts
def find_goals(notes, games, ideas, told):
    """`told`: goals that were researched for a Short this week. They need no new research."""
    book = notes.get('goals') or dict(found=[], tried=[])
    have = {match.ident(d['match'], d['goal']) for d in book['found']}
    for d in told:
        if match.ident(d['match'], d['goal']) not in have and len(book['found']) < GOALS - 2 and len(d['facts']) >= 5:
            book['found'].append(d)
            have.add(match.ident(d['match'], d['goal']))
    notes.put('goals', book)
    ranked = sorted((m for m in games if wiki.tellable(m)), key=lambda m: wiki.interest(m) + watch.heat(m, ideas), reverse=True)[:9]
    for turn, m in [(turn, m) for turn in range(3) for m in ranked]:                  # one goal of every match, and only then a second one
        if len(book['found']) >= GOALS or len(book['tried']) >= ASK:
            break
        of_it = sum(watch.game(d['match']) == watch.game(m) for d in book['found'])
        if of_it > turn or book['tried'].count(watch.game(m)) > turn or len(wiki.tellable(m)) <= of_it:
            continue
        book['tried'].append(watch.game(m))
        try:
            g = match.Goal.find(m, watch.about(m, ideas)[:5], have, rich=True)
        except Bad as e:
            print('  ', e, flush=True)
            notes.put('goals', book)
            continue
        book['found'].append(g.d)
        have.add(g.id)
        notes.put('goals', book)
    if len(book['found']) < GOALS:
        raise Bad(f'only {len(book["found"])} goals of this week have good reports')
    return [match.Goal(d) for d in book['found'][:GOALS]]


# ---- 2. the idea
def plan_prompt(goals, ideas):
    rows = '\n\n'.join(f'GOAL {i}: {g.goal["full"]}, {g.score["after"]}, {g.goal["minute"]}\'\n{g.text}' for i, g in enumerate(goals))
    talk = '\n'.join(f'- {q["idea"]} ({", ".join(watch.names(q)[:3])})' for q in ideas[:10])
    return f"""You plan the weekly long video of a football channel: five goals of this week, told one after the other on a drawn board, and ONE idea that connects them. The viewers want to play better and understand matches.

THE FIVE GOALS
{rows}

WHAT ANALYSTS TALK ABOUT THIS WEEK (ideas only; use one if it really fits these goals)
{talk or '- (nothing)'}

{writer.TRUTH}

- theme: the idea in one simple sentence that is true for all five goals: "Every goal starts with somebody who moves before the pass." Honest and concrete. If no single idea fits, take the question that they answer together.
- goals: all five, each once, in the order of the video: a strong one first, the best one last. `goal` is its number above. `angle`: one sentence, what this chapter should show, and how it adds something new to the theme. `note`: what a player learns from it, as a sign on the screen: 2 to 4 words, at most 24 letters, five different ones.
- title: at most 60 characters, for YouTube: the theme as a promise or a question, with nothing that the video does not show. No names of all five players, no "Top 5".
- thumb: two short rows for the preview picture, at most 13 letters each: ["NOBODY", "SEES HIM"].
- why: one short sentence in Egyptian Arabic for the owner: what is the idea of this week.
- hashtags: one to three, like "#tactics"."""


def check_plan(a):
    out = []
    if sorted(q['goal'] for q in a['goals']) != list(range(GOALS)):
        out.append('goals must name all five goals, each once')
    if len(a['title']) > 70:
        out.append('the title is longer than 60 characters')
    if any(len(t) > 14 for t in a['thumb']):
        out.append('a row of thumb is longer than 13 letters')
    notes = [q['note'] for q in a['goals']]
    if any(len(n) > 26 for n in notes) or len({n.lower() for n in notes}) < GOALS:
        out.append('every note needs at most 24 letters, and no two may be the same')
    if not re.search('[\u0600-\u06ff]', a['why']):
        out.append('"why" must be in Egyptian Arabic')
    return out


def loop(task, prompt, schema, check, rounds=4):
    """ask until check() has nothing to say."""
    said = prompt
    for turn in range(rounds):
        a = ask(f'{task} {turn + 1}', said, schema)
        bad = check(a)
        if not bad:
            return a
        writer.refused(f'{task} {turn + 1}', a, bad)
        print('   problems:', *bad, sep='\n    - ', flush=True)
        said = f'{prompt}\n\nYOUR LAST ANSWER\n{json.dumps(a, ensure_ascii=False)}\n\nPROBLEMS WITH IT\n- ' + '\n- '.join(bad) + '\n\nRepair these problems and return the whole answer again. Keep what was good.'
    raise Bad(f'{task}: ' + ' | '.join(bad)[:500])


# ---- 3. the chapters
def chapter_prompt(k, g, angle, note, theme, before):
    m = g.match
    return f"""{VOICE}

{writer.TRUTH}

{writer.BOARD}

EXAMPLE of a good chapter (another goal):
{writer.example('example_chapter.json')}

THE IDEA OF THE WHOLE VIDEO: {theme}
THIS CHAPTER IS NUMBER {NUMBER[k].upper()} OF FIVE. What it should show: {angle} (an idea for the sign: "{note}")
{'Already told in the chapters before: ' + '; '.join(before) if before else 'It is the first chapter.'}

THIS GOAL: {m[g.att]} score. {m['home']} {g.goal['after']} {m['away']} ({g.goal['before']} before), minute {g.goal['minute']}, scorer {g.goal['full']}. {m['cup']}, {m['day']}. Final score {m['score']}.
Back lines at that time (3 or 4 defenders): {g.lines}
FACTS
{g.text}
NOT KNOWN, so do not say it: {'; '.join(g.d['unsure']) or 'nothing listed'}

First decide what people did not see when they watched this goal. Then place the move, then write the chapter."""


def check_chapter(k, numbered=True):
    def shape(q):
        out, lines, n = [], q['lines'], words(q['lines'])
        if not 135 <= n <= 192:
            out.append(f'all lines together have {n} words; they should have 145 to 180')
        if not lines[-1]['text'].lower().startswith('so'):
            out.append('the last line should start with "So"')
        if numbered and f'number {NUMBER[k]}' not in lines[0]['text'].lower():
            out.append(f'line 1 should start with "Number {NUMBER[k]}."')
        if not 0 < q['goal_after'] < len(lines) or len(lines[q['goal_after']]['text'].split()) > 7:
            out.append('the line at the goal (or key moment) should have at most 5 words, and goal_after must count the lines before it')
        if len(q['note']) > 26:
            out.append('"note" is longer than 24 letters')
        out += [f'line {i}: the text "{m["text"]}" on the board is too long (at most 12 letters)' for i, x in enumerate(lines, 1) for m in x.get('marks', []) if len(m.get('text') or '') > 16]
        return out
    return shape


def write_chapter(k, g, plan, before, week):
    q = plan['goals'][k]
    head = dict(id=f'{week}-{k + 2}', kind='part', week=week, title=plan['title'], why='', credit=match.CREDIT)

    def build(a):
        move = g.move(a)
        return match.directed(move, lambda: wide.make('goal', a, [move], dict(head, sounds={p['name']: p['ipa'][:40] for p in a['people'] if p.get('ipa')}), card=dict(number=str(k + 1), text=g.goal['full'], sub=f'{g.score["after"]}, {g.score["minute"]}'),
                                                      note=a['note'], tag=f'{k + 1} / {GOALS}', least=LEAST['goal']))
    pack, a = writer.write(f'chapter {k + 1}', chapter_prompt(k, g, q['angle'], q['note'], plan['theme'], before), CHAPTER, build, g.text, g.allowed | {k + 1}, names=True, more=g.check_people, shape=check_chapter(k), polish=False, but=OK, rounds=7)
    return dict(pack=pack, story=a)


# ---- 4. the opening and the end
GOAL_WORDS = dict(one='goal', all='goals', next='that the next goal comes tomorrow', theme='THE IDEA')
PART_WORDS = dict(one='part', all='parts', next='that the next idea comes tomorrow', theme='THE TOPIC')


def frame_prompt(goals, plan, chapters, w=GOAL_WORDS):
    rows, one, all_ = [], w['one'], w['all']
    for k, (g, c) in enumerate(zip(goals, chapters)):
        move, a = c['pack']['sets'][0], c['story']
        rows.append(f"""{one.upper()} {k} (chapter {k + 1}): {', '.join(filter(None, (g.goal['full'], g.score['after'], g.score['minute'])))}. Lesson: "{a['note']}"
  moments in seconds: {', '.join(f'{n}={t:.1f}' for n, t in move['moments'].items())}
  players: {', '.join(f'{p["id"]} = {p["name"]}' for p in a['people'])}; the others are d_lcb, a_lw and so on
  what he says about it: {' '.join(x['text'] for x in a['lines'])}""")
    return f"""You write the OPENING and the END of the weekly long video of a football channel. A football fan from Egypt reads your lines aloud, in simple English. The five chapters in the middle are finished.
{w['theme']}: {plan['theme']}
TITLE: {plan['title']}

{chr(10).join(rows)}

{writer.TRUTH}

THE OPENING: 5 to 7 lines, 45 to 65 words, 3 to 14 words each.
- Line 1 makes people stay: the idea as a surprise or a question. No greeting, no channel name. Then two or three of the {all_}, one line each: show the strangest moment, and do not tell how it ends. The last line promises what they will see at the end of the video or be able to do.
THE END: 8 to 11 lines, 60 to 95 words.
- First one line that turns to the lessons. Then the five {all_} in order, exactly one line for each: `goal` set, the lesson in a new sentence that starts with its number ("One. ...", "Two. ..."), and the moment that shows it. The sign with the lesson appears by itself. Then one or two lines that bring the idea together. Last: one honest question that people can answer in the comments, and {w['next']}.
{STYLE}

THE PICTURE
- A line either shows a {one}: `goal` = its number, `from` and `to` = moments of THAT {one}, 0 to 3 seconds apart, `poster` null. Or his face is big and words stand next to it: `poster` = 1 to 3 rows with "|" between them, at most 17 letters each ("Nobody looks|behind him"), and goal, from and to are null. Line 1 of the opening has a poster. In the end only the five numbered lines show a {one}; all its other lines have a poster.
- `view`: "tv", "top" from high above, "left" or "right" from that touchline.
{MARKS}"""


def fill(lines):
    """What a line with a poster does not need."""
    return [dict(x, goal=x.get('goal') or 0, **{'from': x.get('from') or 'start', 'to': x.get('to') or x.get('from') or 'start'}) if x.get('poster') else x for x in lines]


def write_frame(goals, plan, chapters, week, w=GOAL_WORDS, facts=None, credit=match.CREDIT, but=OK):
    moves = [c['pack']['sets'][0] for c in chapters]
    facts = facts or '\n'.join(f'GOAL {k + 1}: {g.goal["full"]}, {g.score["after"]}\n{g.text}' for k, g in enumerate(goals))
    allowed = set().union(*(g.allowed for g in goals)) | set(range(6))
    sounds = {n: s for c in chapters for n, s in c['pack'].get('sounds', {}).items()}
    out, turn = {}, itertools.count()

    def check(a):
        now = next(turn)
        q, bad = {name: writer.story(dict(lines=a[name]), turn=now)['lines'] for name in ('opening', 'end')}, []
        for name, lo, hi, number in (('opening', 38, 78, 1), ('end', 52, 112, GOALS + 2)):
            lines, where = q[name], f'{name}, '
            n = words(lines)
            bad += [where + b for b in writer.check_numbers(lines, allowed)]
            if not lo <= n <= hi:
                bad.append(f'{name}: {n} words; it should have {lo + 7} to {hi - 13}')
            if not lines[0].get('poster'):
                bad.append(where + 'line 1 needs a poster')
            for i, x in enumerate(lines, 1):
                rows = (x.get('poster') or '').split('|')
                if len(rows) > 3 or any(len(r) > 19 for r in rows):
                    bad.append(where + f'line {i}: a poster has at most 3 rows of 17 letters')
                if not x.get('poster') and not (x.get('goal') is not None and 0 <= x['goal'] < GOALS and x.get('from') and x.get('to')):
                    bad.append(where + f'line {i} needs a poster, or a number in `goal`, from and to')
            if name == 'end' and [x['goal'] for x in lines if not x.get('poster')] != list(range(GOALS)):
                bad.append(where + f'the five {w["all"]} come in order (0, 1, 2, 3, 4), exactly one line for each, and all other lines need a poster')
        if bad:
            return bad
        for name, n in (('opening', 1), ('end', GOALS + 2)):
            lines = fill(q[name])
            story = dict(names=True, lines=lines, round=now)
            if name == 'end':
                own = [i for i, x in enumerate(lines, 1) if not x.get('poster')]
                story.update(list=[dict(text=chapters[k]['story']['note'], line=i) for k, i in enumerate(own)], list_to=f'{own[-1] + 1}:start-0.1')
            try:
                out[name] = wide.make(name, story, moves, dict(id=f'{week}-{n}', kind='part', week=week, title=plan['title'], why='', credit=credit, sounds=sounds), least=LEAST[name])
            except Bad as e:
                bad.append(f'{name}: {e}')
        if not bad:
            bad = [f'{name}, {b}' for name in ('opening', 'end') for b in writer.fact_check(name, q[name], facts, but)]
        return bad
    loop('opening and end', frame_prompt(goals, plan, chapters, w), FRAME, check, 6)
    return out


# ---- 5. the video
def write(day, games, ideas, told, made):
    """Returns the finished packs: the video and its seven parts. `made` is the folder for episodes."""
    week = week_id(day)
    notes = Notes(os.path.join(made, 'week-notes', week))
    goals = find_goals(notes, games, ideas, told)
    plan = notes.get('plan') or notes.put('plan', loop('plan of the week', plan_prompt(goals, ideas), PLAN, check_plan))
    goals = [goals[q['goal']] for q in plan['goals']]
    chapters = []
    for k, g in enumerate(goals):
        before = [f'{c["story"]["note"]}: {" ".join(x["text"] for x in c["story"]["lines"][-2:])}' for c in chapters]
        chapters.append(notes.get(f'chapter{k + 1}') or notes.put(f'chapter{k + 1}', write_chapter(k, g, plan, before, week)))
    frame = notes.get('frame') or notes.put('frame', write_frame(goals, plan, chapters, week))
    every = [g.d for g in goals]
    parts = [photos.remember(frame['opening'], every), *(photos.remember(c['pack'], g.d) for c, g in zip(chapters, goals)), photos.remember(frame['end'], every)]
    names = ['البداية', *(f'جول {k + 1}: {g.goal["name"]}' for k, g in enumerate(goals)), 'النهاية']
    shown = ['Intro', *(f'{g.goal["full"]}, {g.score["after"]}' for g in goals), 'What we learned']
    sites = ', '.join(dict.fromkeys(p['site'] for g in goals for p in g.pages))
    seen = ', '.join(dict.fromkeys(x['name'] for g in goals if g.d.get('idea') for x in g.d['idea']['items']))
    video = dict(id=week, kind='week', day=day.isoformat(), title=plan['title'], why=plan['why'], theme=plan['theme'], thumb=plan['thumb'], parts=[p['id'] for p in parts], names=names, chapters=shown,
                 description=f'{plan["theme"]}\n\nThe boards are drawn from match reports, so positions are approximate.\nReports: {sites}.' + (f'\nAnalysts who talk about these ideas: {seen}.' if seen else ''),
                 hashtags=list(dict.fromkeys(['#football', '#tactics', *plan['hashtags']]))[:5], looks=[dict(name=g.goal['name'], url=g.look) for g in goals], seconds=round(sum(LEAST.values()) + 4 * LEAST['goal']))
    return [video, *parts]
