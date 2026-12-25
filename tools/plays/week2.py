#!/usr/bin/env python3
"""Position plays written by hand for goals of library/, filmed by tools/auto/stage.py. Same form as the AI's answers.
  python3 tools/plays/week2.py [name ...]     writes episodes/play-*.json"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, '..'), os.path.join(HERE, '..', 'auto')]
import facts
import plays
import stage
import writer
from common import ROOT, save

L = lambda text, a, b, *marks, say=None, sync=(): dict(text=text, **({'say': say} if say else {}), **{'from': a, 'to': b}, sync=[list(s) for s in sync], marks=list(marks))
star = lambda who, **q: dict(do='star', who=who, **q)
rival = lambda who, **q: dict(do='rival', who=who, **q)
run = lambda who, a, b, **q: dict(do='run', who=who, **{'from': a, 'to': b}, **q)
ball = lambda a, b, **q: dict(do='ball', **{'from': a, 'to': b}, **q)
gap = lambda a, b, text, **q: dict(do='gap', a=a, b=b, text=text, **q)
tag = lambda who, text, **q: dict(do='tag', who=who, text=text, **q)
meter = lambda who, a, b, **q: dict(do='meter', who=who, **{'from': a, 'to': b}, **q)
arrow = lambda who, a, b, word, text=None, **q: dict(do='arrow', who=who, **{'from': a, 'to': b}, word=word, **({'text': text} if text else {}), **q)

STORIES = {
    'g1927964-36634': None,                          # tools/auto/example_play.json
    'g1874553-38918': dict(slug='striker-runs-first', title='Strikers: this tap-in starts 30 metres out', why='المهاجم بدأ يجري قبل العرضية من 30 متر، فوصل لوحده قدام الجول.',
        lesson='Strikers: run before the cross, not after it.', hashtags=['#striker'], goal_after=6, lines=[
            L('This tap-in starts 30 metres from goal.', 13.95, 14.25, star('a26'), tag('a26', '30 m', word='30'), say='This tap-in starts thirty metres from goal.'),
            L('10 defenders behind the ball. No way through.', 'r4', 'r4+0.5', rival('ALL@r4'), say='Ten defenders behind the ball. No way through.'),
            L('So they wait. Then one pass into the middle.', 'r4+0.5', 'p5-0.2', star('a6'), ball('p4', 'r5'), sync=[('one', 'p4')]),
            L('Now wide, to the right back.', 'p5-0.2', 14.2, star('a20'), ball('p5', 'r6'), sync=[('wide', 'p5')]),
            L("Look at number 26. He doesn't wait for the cross.", 14.2, 15.4, star('a26'), run('a26', 14.0, 'r7'), say="Look at number twenty-six. He doesn't wait for the cross."),
            L('26 metres at 30 kilometres an hour. Nobody can follow him.', 15.4, 17.0, star('a26'), run('a26', 14.0, 'r7'), ball('p6', 'goal'), say='Twenty-six metres at thirty kilometres an hour. Nobody can follow him.'),
            L('Tap-in.', 'goal', 'goal'),
            L('So run before the cross, not after it.', 14.0, 15.2, arrow('a26', 14.0, 'r7', 'run', '1 run'), arrow('ball', 'p6', 'r7', 'cross', '2 cross'))]),
    'g1927964-5551': dict(slug='come-late', title="Don't all run at the same time", why='اتنين جريوا بدري، والتالت جه متأخر من ورا لوحده وجاب الجول.',
        lesson='When everybody runs early, the late runner is the one who scores.', hashtags=['#midfielder'], goal_after=6, lines=[
            L("Don't watch the man with the ball. Watch number 23.", 12.6, 13.0, star('a23'), say="Don't watch the man with the ball. Watch number twenty-three."),
            L('Number 14 runs with it, all the way down the left.', 'r3+0.2', 10.9, star('a14'), run('a14', 'r3', 'p3'), say='Number fourteen runs with it, all the way down the left.'),
            L('Number 26 runs to the far side.', 10.9, 13.0, star('a26'), run('a26', 11.7, 'r4'), say='Number twenty-six runs to the far side.'),
            L('And number 23 comes late, from deep.', 13.0, 14.5, star('a23'), run('a23', 12.1, 'r5'), say='And number twenty-three comes late, from deep.'),
            L('The pass goes to 26. One touch.', 14.5, 'r4', star('a26'), ball('p3', 'r4'), say='The pass goes to twenty-six. One touch.', sync=[('pass', 'p3')]),
            L('And who is coming through the middle?', 'r4', 16.4, star('a23'), run('a23', 12.1, 'r5'), ball('p4', 'goal')),
            L('Number 23. Goal.', 'goal', 'goal', say='Number twenty-three. Goal.'),
            L("So don't all run at the same time. Somebody comes late.", 12.4, 13.6, arrow('a26', 11.7, 'r4', 'run', '1 first'), arrow('a23', 12.1, 'r5', 'late', '2 late'))]),
    'g1959846-4026': dict(slug='time-on-the-ball', title='One pass beats nine defenders', why='محدش ضغط على اللي معاه الكورة، فباصة واحدة عدّت من 9 مدافعين.',
        lesson='When the man with the ball has time, run behind the defence.', hashtags=['#passing'], goal_after=6, lines=[
            L('10 defenders behind the ball. One pass beats nine of them.', 'r3', 'r3+0.4', rival('ALL@r3'), say='Ten defenders behind the ball. One pass beats nine of them.'),
            L('Number 14 has it, and nobody comes to him.', 'r3+0.4', 8.3, star('a14'), say='Number fourteen has it, and nobody comes to him.'),
            L('So he has all the time in the world.', 8.3, 8.7, star('a14')),
            L('And number 5, the centre back, goes behind the line.', 8.7, 9.1, star('a5'), run('a5', 8.9, 'r4'), say='And number five, the centre back, goes behind the line.'),
            L('Here comes the pass. Everybody is on the wrong side.', 9.1, 'r4', star('a5'), run('a5', 8.9, 'r4'), ball('p3', 'r4'), sync=[('pass', 'p3')]),
            L('One touch to control, one to finish.', 'r4', 'shot-0.2', star('a5')),
            L('Goal.', 'goal', 'goal'),
            L('So when the passer has time, run behind.', 9.0, 9.8, arrow('ball', 'p3', 'r4', 'passer', 'time'), arrow('a5', 8.9, 'r4', 'run', 'run'))]),
    'g1959846-42213': dict(slug='pass-and-sprint', title='Pass, then sprint: 87 metres to goal', why='باصي من لمسة وجري 36 متر على طول، فالكورة رجعتله على الجناح.',
        lesson='After your pass, sprint: the next pass is for you.', hashtags=['#counterattack'], goal_after=6, lines=[
            L('This attack starts 87 metres from goal. Watch number 37.', 'p2-0.2', 'r3', star('a37'), say='This attack starts eighty-seven metres from goal. Watch number thirty-seven.'),
            L('First touch, and then he sprints.', 'r3', 'r4+0.1', star('a37'), ball('p3', 'r4'), sync=[('touch', 'p3')]),
            L('36 metres at 32 kilometres an hour.', 'r4+0.1', 'r6-0.1', star('a37'), run('a37', 5.7, 'r6'), meter('a37', 5.7, 'r6'), ball('p5', 'r6'), say='Thirty-six metres at thirty-two kilometres an hour.'),
            L('So the long pass finds him on the right.', 'r6-0.1', 'r6+0.4', star('a37'), run('a37', 5.7, 'r6'), ball('p5', 'r6')),
            L('He carries it to the box. Look who is coming.', 'r6+0.4', 'p6-0.2', star('a37'), run('a20', 8.9, 'r7')),
            L('Number 20 ran 43 metres for this.', 'p6-0.2', 'shot-0.3', star('a20'), run('a20', 8.9, 'r7'), ball('p6', 'goal'), say='Number twenty ran forty-three metres for this.'),
            L('Goal. 2-2.', 'goal', 'goal', say='Goal. Two-two.'),
            L("So don't admire your pass. Sprint.", 5.6, 7.6, arrow('ball', 'p3', 'r4', 'pass', '1 pass'), arrow('a37', 5.7, 'r6', 'sprint', '2 sprint'))]),
    'g1996435-28199': dict(slug='slow-run', title='This run is slow. It still beats eight defenders', why='الجري كان بطيء 18 كيلو في الساعة، بس بدأ مع الباصة بالظبط فعدّى من الكل.',
        lesson='A run behind the defence is about the moment, not about speed.', hashtags=['#timing'], goal_after=6, lines=[
            L('This run is slow. And it beats eight defenders.', 12.1, 12.4, star('a10'), rival('d3 d51 d20 d62 d55 d14 d10 d12')),
            L('Number 6 has the ball in front of them all.', 'r3', 'r3+0.5', star('a6'), say='Number six has the ball in front of them all.'),
            L('Number 10 waits, out on the right.', 'r3+0.5', 12.0, star('a10'), say='Number ten waits, out on the right.'),
            L('He goes at the moment of the pass.', 12.0, 12.7, star('a10'), run('a10', 12.1, 'r4'), ball('p3', 'r4'), sync=[('pass', 'p3')]),
            L("Only 18 kilometres an hour. But now he's behind everybody.", 12.7, 'r4-0.1', star('a10'), run('a10', 12.1, 'r4'), ball('p3', 'r4'), tag('a10', '18 km/h', word='18'), say="Only eighteen kilometres an hour. But now he's behind everybody."),
            L('First touch, across the goal.', 'r4-0.1', 'r5-0.3', ball('p4', 'goal'), star('a9', word='across'), sync=[('touch', 'p4')]),
            L('Goal. 2-0.', 'goal', 'goal', say='Goal. Two-nil.'),
            L("So it's not the speed of the run. It's the moment.", 12.1, 13.2, arrow('a10', 12.1, 'r4', 'run', 'same moment'), arrow('ball', 'p3', 'r4', 'moment'))]),
    'g2007721-43269': dict(slug='overlap-fifty', title='The left back who ran 50 metres twice as smart', why='الظهير باصى وكمّل جري 50 متر من بره، وهو اللي عمل العرضية.',
        lesson='Pass to your winger, then run past him.', hashtags=['#fullback'], goal_after=6, lines=[
            L('Their goalkeeper has the ball. 18 seconds later, they score.', 'start+0.4', 'p1-0.3', star('a40'), say='Their goalkeeper has the ball. Eighteen seconds later, they score.'),
            L('He gives it to number 12, the left back.', 'p1-0.3', 'r2', star('a12'), ball('p1', 'r2'), say='He gives it to number twelve, the left back.', sync=[('gives', 'p1')]),
            L('Number 12 runs 22 metres, then finds number 7.', 'r2', 'p2+0.1', star('a12'), run('a12', 'r2', 'p2'), ball('p2', 'r3'), say='Number twelve runs twenty-two metres, then finds number seven.'),
            L("And here is the trick. He doesn't stop.", 'p2+0.1', 9.6, star('a12'), run('a12', 7.2, 'r4')),
            L('50 metres, around the outside. Nobody goes with him.', 9.6, 'p4-0.3', star('a12'), run('a12', 7.2, 'r4'), ball('p3', 'r4'), say='Fifty metres, around the outside. Nobody goes with him.'),
            L('One touch. The cross goes to the far side.', 'p4-0.3', 'r5-0.3', star('a11', word='far'), ball('p4', 'goal'), sync=[('touch', 'p4')]),
            L('Header. 1-1.', 'goal', 'goal', say='Header. One-one.'),
            L('So give it to your winger, then run past him.', 7.1, 9.5, arrow('ball', 'p2', 'r3', 'give', '1 pass'), arrow('a12', 7.2, 'r4', 'run', '2 run'))]),
    'g2011166-58663': dict(slug='stay-out', title='Everybody runs in. He stays out', why='كله جري جوه الصندوق، وهو وقف بره لوحده والكورة رجعتله.',
        lesson='When everybody runs into the box, the edge of it is free.', hashtags=['#midfielder'], goal_after=6, lines=[
            L('Everybody runs into the box. Number 8 stays out.', 11.5, 11.8, star('a8'), say='Everybody runs into the box. Number eight stays out.'),
            L('Number 6 takes the ball 51 metres up the right.', 'r3+0.2', 7.9, star('a6'), run('a6', 'r3', 'p3'), say='Number six takes the ball fifty-one metres up the right.'),
            L('Two teammates sprint into the box.', 7.9, 10.0, star('a29 a7'), run('a29', 5.1, 12.5), run('a7', 5.5, 12.4)),
            L('The defenders run back with them.', 10.0, 11.2, rival('d5 d4 d22 d14')),
            L('Now look at number 8. 12 metres of space.', 11.2, 'p3', star('a8'), dict(do='space', who='a8', at='p3', r=7), say='Now look at number eight. Twelve metres of space.'),
            L('The pass comes back to him. First time.', 'p3', 'shot-0.1', star('a8'), ball('p3', 'goal'), sync=[('pass', 'p3+0.1')]),
            L('Goal, from 20 metres.', 'goal', 'goal', say='Goal, from twenty metres.'),
            L('So when everybody runs in, stay out.', 10.6, 11.9, arrow('a29', 7.5, 12.5, 'everybody', 'in'), arrow('a7', 7.5, 12.4, 'runs'), arrow('a8', 8.0, 'shot', 'stay', 'out', tone='mint'))]),
    'g2015213-42647': dict(slug='first-touch-count', title='Count the first touches in this goal', why='4 باصات، 3 منهم من أول لمسة، والدفاع ملحقش يتحرك.',
        lesson='Know where the ball goes before it comes.', hashtags=['#passing'], goal_after=6, lines=[
            L('Four passes, three of them first touch. Count with me.', 'start+0.5', 'p1-0.2', star('a17')),
            L('One. Number 17, straight up the pitch.', 'p1', 'r2', star('a17'), ball('p1', 'r2'), say='One. Number seventeen, straight up the pitch.'),
            L('Number 77 takes a touch, and gives it to 24.', 'r2', 'p3-0.3', star('a77'), star('a24', word='24'), ball('p2', 'r3'), say='Number seventy-seven takes a touch, and gives it to twenty-four.', sync=[('gives', 'p2')]),
            L('Two. A header, back to 77.', 'p3-0.1', 'p4-0.3', star('a24'), ball('p3', 'r4'), say='Two. A header, back to seventy-seven.', sync=[('header', 'p3')]),
            L('Three. First touch again, to the left.', 'p4', 8.3, star('a77'), ball('p4', 'r5')),
            L('And number 32 is alone. Nine metres of space.', 8.3, 'shot-0.1', star('a32'), dict(do='space', who='a32', at='r5', r=6, word='nine'), say='And number thirty-two is alone. Nine metres of space.'),
            L('First touch. 3-0.', 'goal', 'goal', say='First touch. Three-nil.'),
            L('So know where it goes before it comes.', 'p3', 'p4+0.6', arrow('ball', 'p3', 'r4', 'know', '1'), arrow('ball', 'p4', 'r5', 'before', '2'))]),
}


def resolve(who, f, story, entry):
    """'ALL@r4' = every defender between the ball and the goal at that moment."""
    if '@' not in str(who):
        return who
    m = entry['moments'][who.split('@')[1]]
    w = f.at('ball', m)[1]
    return ' '.join(p['id'] for p in entry['scene']['players'] if p['team'] == 'def' and not p['gk'] and f.at(p['id'], m)[1] < w - .5)


def make(name):
    entry, story = plays.load(name), STORIES[name]
    if story is None:
        text = writer.example('example_play.json')
        import json
        story = writer.story(json.loads(text[text.index('{"slug"'):]))
    f = facts.Facts(entry['scene'])
    for x in story['lines']:
        for m in x['marks']:
            if m.get('who'):
                m['who'] = resolve(m['who'], f, story, entry)
    allowed = {n for t in entry['facts'] for n in writer.numbers(t)} | {round(float(x)) for t in entry['facts'] for x in __import__('re').findall(r'\d+\.\d+', t)} | {int(p['n']) for p in entry['scene']['players']} | {int(p) for p in entry['score']['minute'].strip("'").split()} | {entry['score']['team'] + 1, entry['score']['opp']}
    bad = writer.check_shape(story) + writer.check_numbers(story['lines'], allowed)
    if bad:
        raise stage.Bad('; '.join(bad))
    return plays.episode(entry, story)


if __name__ == '__main__':
    for n in sys.argv[1:] or STORIES:
        try:
            p = make(n)
        except stage.Bad as e:
            print('BAD', n, STORIES[n] and STORIES[n]['slug'], '|', e)
            continue
        save(os.path.join(ROOT, 'episodes', p['id'] + '.json'), p, compact=True)
        print('ok ', n, p['id'])
