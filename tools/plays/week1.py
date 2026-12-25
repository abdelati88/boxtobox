#!/usr/bin/env python3
"""The first six position plays. Every number in a script was measured on the tracking data (see check() at the end of each play).

  python3 tools/plays/week1.py          writes episodes/play-*.json
Times called "m" are seconds inside the tracked window. Times in quotes are tied to his words: "3:watch" = the word watch in line 3.
"""
import os
import sys

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')]
import tracks
from common import ROOT, save


def kit(shirt, shorts=None, text='#fff7ee', line='#1b2233', sleeve=None, sock=None):
    return dict(shirt=shirt, sleeve=sleeve or shirt, shorts=shorts or shirt, sock=sock or shirt, line=line, text=text)


KEEPER, KEEPER2 = kit('#e9d84a', '#cdbb2f', '#141b2c', '#7d7118'), kit('#3fae6a', '#2f8f55', '#fff7ee', '#1c5a35')
YELLOW, NAVY = kit('#f4c430', '#182033', '#182033', '#a97f0c'), kit('#24345c', '#1a2747', '#fff2df', '#0f1a33')
BLUE, GREEN = kit('#2a6fd6', '#0f1a33', '#fff7ee', '#12305f'), kit('#2f9e5b', '#10231a', '#fff7ee', '#14502d')
PURPLE, ORANGE = kit('#7a3fb5', '#f08a24', '#fff7ee', '#43206a'), kit('#f08a24', '#7a1f2b', '#fff7ee', '#8a4408')
SKY, RED = kit('#7cc4ee', '#1b2f5c', '#142042', '#2f6c94'), kit('#d3202c', '#d3202c', '#fff7ee', '#7d0f18')


class Play:
    def __init__(self, name, where, kits, lines, drop, title, why, lesson, score, tags):
        scene, info = tracks.window(*where)
        self.f = tracks.Facts(scene)
        for p in scene['players']:
            p.pop('seen'), p.pop('role')
        att, de = kits
        self.d = dict(id=f'play-{name}', kind='play', title=title, why=why, lines=[dict(text=t[0], say=t[1]) if isinstance(t, tuple) else dict(text=t) for t in lines],
                      description=f'{lesson}\n\n{info["home"]} vs {info["away"]}, {info["date"]}. Every player is where he really was.\n{tracks.CREDIT} (MIT).',
                      hashtags=['#football', '#soccer', '#tactics', *tags, '#shorts'], drop=dict(goal=True, **drop), moments={}, scene=scene,
                      kits=dict(att=att, **{'def': de}, gkAtt=KEEPER2, gkDef=KEEPER), shots=[], show=[], acts=[],
                      score=dict(zip(('minute', 'before', 'after'), score)), credit=tracks.CREDIT, cta=dict(text='Follow for the next play', **{'from': 'end-1.6'}), facts={})

    def shot(self, begin, play, cam):
        self.d['shots'].append({'from': begin, 'play': play, 'cam': cam})

    def show(self, k, begin, end, **q):
        self.d['show'].append(dict(k=k, **{'from': begin, 'to': end}, **q))

    def star(self, who, begin, end, text=None, **q):                 # the player the episode is about: ring and name tag
        self.show('ring', begin, end, who=who)
        self.show('label', begin, end, who=who, text=text or f'No. {who[1:]}', **q)

    def rival(self, who, begin, end):
        self.show('ring', begin, end, who=who, tone='red', solid=True)

    def kick(self, who, m):
        self.d['acts'].append(dict(k='kick', who=who, m=m))

    def finish(self, shot, goal, u=None, z=.6):
        """The ball after the last touch: into the net. The tracking often loses the ball there, so when it does, `u` says where it went in."""
        ball, k = self.d['scene']['ball'], self.d['scene']['fps']
        a, b = round(shot * k), round(goal * k)
        if u is not None:
            s = list(ball[a])
            for i in range(a, b + 1):
                f = (i - a) / (b - a)
                ball[i] = [round(s[0] + (u - s[0]) * f, 2), round(s[1] * (1 - f), 2), round(s[2] + (z - s[2]) * f, 2)]
        last = ball[b]
        if abs(last[0]) > 3.6 or abs(last[1]) > 1.2:
            raise ValueError(f'{self.d["id"]}: the ball is at {last} when it should cross the goal line')
        for i in range(b + 1, len(ball)):
            f = 1 - 2.718 ** (-(i - b) / k * 6)
            ball[i] = [round(max(-3.3, min(3.3, last[0])), 2), round(last[1] * (1 - f) - 1.3 * f, 2), round(last[2] * (1 - f) + .1 * f, 2)]

    def check(self, **claims):
        """name=(measured, what the script says, tolerance)"""
        for name, (real, said, tol) in claims.items():
            assert abs(real - said) <= tol, f'{self.d["id"]}: {name} is {real:.2f}, the script says {said}'
            self.d['facts'][name] = round(float(real), 2)

    def write(self):
        save(os.path.join(ROOT, 'episodes', self.d['id'] + '.json'), self.d, compact=True)
        return self.d


def cam(at, on, D, el, az, du=0, dw=0):
    return dict(at=at, on=on, D=D, el=el, az=az, du=du, dw=dw)


def fullback():
    p = Play('fullback-free-run', (2011166, 8100, 8270, 'Wellington'), (YELLOW, NAVY),
             ['Fullbacks, your best run starts without the ball.', ('Watch number 19. He starts deep in his own half.', 'Watch number nineteen. He starts deep in his own half.'),
              ('He runs 67 metres in nine seconds.', 'He runs sixty-seven metres in nine seconds.'), 'Nobody goes with him.', 'When the pass comes, the nearest defender is nine metres away.',
              'Now he gets it, and plays one touch across goal.', 'Tap in.', "So don't wait for the ball. Run first, and it finds you."],
             dict(before=6, m=13.45, after=.4, hold=.55), 'Fullbacks: run before you get the ball', 'ظهير أيسر جري 67 متر من غير كورة، ومحدش راح معاه. جول.',
             'Fullbacks: the best run starts without the ball.', ("10'", 'Wellington 0–1 Melbourne V.', 'Wellington 1–1 Melbourne V.'), ['#fullback'])
    f = p.f
    p.check(run=(f.run('a19', 3.4, 12.4), 67, 1), seconds=(12.4 - 3.4, 9, .1), gap=(f.nearest('a19', 10.0)[0], 9, .5))
    p.shot('start', [['start', 2.6], ['2:start', 3.4], ['2:end', 4.0], ['4:end', 9.2], ['5:comes', 10.0], ['5:end+0.1', 10.05], ['6:one', 12.35], ['drop-0.3', 13.1], ['drop', 13.45], ['8:start-0.17', 14.8]],
           [cam('start', dict(a19=1), 44, 38, -6, du=5, dw=-3), cam('2:end', dict(a19=.75, ball=.25), 50, 38, -6, dw=-3), cam('4:end', dict(a19=.7, ball=.3), 48, 36, -3, dw=-4), cam('5:end', dict(a19=.7, d6=.3), 42, 36, 0, dw=-1),
            cam('6:one', dict(a19=.55, a3=.45), 42, 33, 5, dw=0), cam('8:start-0.17', [-5, 5], 40, 32, 8)])
    p.shot('8:start-0.17', [['8:start-0.17', 9.6], ['end', 10.0]], [cam('8:start-0.17', [-14, 36], 108, 56, 0), cam('end', [-14, 34], 102, 55, 0)])
    p.show('focus', 'start', '3:start', ids=['a19'], dim=.45)
    p.star('a19', 'start', '6:one+0.3')
    p.show('run', '3:start', '7:start+0.5', who='a19', m0=3.4, m1=12.4)
    p.show('meter', '3:start', 'drop-0.1', who='a19', m0=3.4, m1=12.4)
    p.show('focus', '5:nearest-0.2', '6:start', ids=['a19', 'd6'], dim=.45)
    p.rival('d6', '5:nearest-0.2', '6:start+0.1')
    p.show('link', '5:nearest', '6:start+0.1', a='a19', b='d6')
    p.show('pill', '5:nine-0.1', '6:start+0.1', a='a19', b='d6', dy=70, text='9 m', size=66)
    p.show('ball', '6:start', 'drop+0.8', m0=10.0, m1=13.5)
    p.show('ring', '8:start-0.15', 'end+1', who='a19')
    p.show('arrow', '8:run', 'end+1', who='a19', m0=3.4, m1=12.4, grow=1.1, width=20)
    p.show('arrow', '8:it', 'end+1', who='ball', m0=10.0, m1=12.4, grow=.5)
    p.show('pill', '8:run+0.3', 'end+1', who='a19', dx=-70, dy=150, text='run first', tone='peach', size=56)
    p.finish(13.1, 13.45)
    for w, m in (('a19', 12.4), ('a3', 13.1)):
        p.kick(w, m)
    return p.write()


def striker():
    p = Play('striker-early-run', (1899585, 51780, 51925, 'Wellington'), (YELLOW, BLUE),
             ['Strikers, when do you start your run?', "If you wait for the pass, you're late.", 'Here, his team wins the ball.', ('Number 7 is running less than one second later.', 'Number seven is running less than one second later.'),
              ("At the pass, he's doing 26 kilometres an hour. The defender is doing 18.", "At the pass, he's doing twenty-six kilometres an hour. The defender is doing eighteen."), "Too late. He's through.", 'Goal.',
              'So run when your team wins it, not when they pass it.'],
             dict(before=6, m=13.1, after=.4, hold=1.15), 'Strikers: you start your run too late', 'المهاجم بدأ يجري بعد أقل من ثانية من قطع الكورة، فالمدافع ملحقهوش.',
             'Strikers: run when your team wins the ball, not when they pass it.', ("82'", 'Auckland FC 1–0 Wellington', 'Auckland FC 1–1 Wellington'), ['#striker'])
    f = p.f
    sp = lambda w, m: f.run(w, m - .25, m + .25) / .5 * 3.6
    p.check(his_speed=(sp('a7', 9.2), 26, 1), defender_speed=(sp('d5', 9.2), 18, 1), reaction=(7.6 - 6.8, .8, .15))
    p.shot('start', [['start', 6.3], ['2:start', 6.5], ['3:start', 6.62], ['3:wins', 6.8], ['4:running', 7.6], ['4:end', 8.6], ['5:pass', 9.2], ['5:end', 9.32], ['6:late', 10.0], ['6:end', 11.55], ['drop-1.0', 11.8], ['drop', 13.1], ['8:start-0.17', 14.2]],
           [cam('start', dict(a7=1), 42, 38, 4, dw=1), cam('2:end', dict(a7=.7, ball=.3), 46, 38, 4, dw=-1), cam('3:wins', dict(a7=.5, ball=.5), 50, 38, 4, dw=-3), cam('5:pass', dict(a7=.75, ball=.25), 42, 37, 3, dw=-2),
            cam('6:start+0.3', dict(a7=.8, ball=.2), 42, 34, 2, dw=-4), cam('drop', [-5.5, 7.5], 40, 31, -6), cam('8:start-0.17', [-5.5, 6.5], 42, 31, -8)])
    p.shot('8:start-0.17', [['8:start-0.17', 6.8], ['8:wins', 7.0], ['end', 9.2]], [cam('8:start-0.17', [-13, 42], 66, 54, 0), cam('end', [-13, 40], 60, 52, 0)])
    p.show('focus', 'start', '3:start', ids=['a7'], dim=.5)
    p.star('a7', 'start', '6:start+0.3')
    p.show('ring', '3:start-0.1', '4:start+0.4', who='a14')
    p.show('pill', '3:wins', '4:start+0.4', who='a14', dy=95, text='ball won', size=48)
    p.show('run', '4:start', '7:start+0.5', who='a7', m0=7.6, m1=11.8)
    p.show('focus', '5:start-0.1', '6:start', ids=['a7', 'd5', 'a14'], dim=.5)
    p.rival('d5', '5:start-0.1', '6:late>+0.3')
    p.show('pill', '5:26', '6:start', who='a7', dx=130, dy=60, text='26 km/h', tone='peach', size=54)
    p.show('pill', '5:18', '6:start', who='d5', dx=-150, dy=-40, text='18 km/h', tone='red', size=54)
    p.show('ball', '6:start', 'drop+0.8', m0=9.2, m1=13.1)
    p.show('ring', '8:start-0.15', 'end+1', who='a7')
    p.show('arrow', '8:run', 'end+1', who='a7', m0=7.6, m1=10.6, grow=.8, width=18)
    p.show('pill', '8:run+0.2', 'end+1', who='a7', dx=190, dy=30, text='1 run', tone='peach', size=52)
    p.show('arrow', '8:pass', 'end+1', who='ball', m0=9.2, m1=10.3, grow=.5)
    p.show('pill', '8:pass+0.1', 'end+1', who='a14', dx=-20, dy=110, text='2 pass', size=52)
    p.finish(11.8, 13.1)
    for w, m in (('a14', 9.2), ('a7', 11.8)):
        p.kick(w, m)
    return p.write()


def corner():
    p = Play('corner-counter', (1959846, 21990, 22190, 'Melbourne V'), (NAVY, GREEN),
             ['Their corner. Thirteen seconds later, their own net.', ('The ball falls to number 10, next to his own box.', 'The ball falls to number ten, next to his own box.'), 'They left only one defender back.',
              ('Number 7 runs 72 metres at full speed.', 'Number seven runs seventy-two metres at full speed.'), ('The pass goes in front of him, and number 10 keeps running.', 'The pass goes in front of him, and number ten keeps running.'), ('42 more metres to finish his own move.', 'Forty-two more metres to finish his own move.'),
              'Two players. One goal.', "So when you stop a corner, don't clear it. Run."],
             dict(before=6, m=17.9, after=.4, hold=.8), 'Two players, one corner, one goal', 'كورنر عليهم اتقلب جول ليهم في 13 ثانية، باتنين لعيبة بس.',
             "When you stop a corner, don't clear it. Run.", ("37'", 'Melbourne V. 1–1 Western Utd', 'Melbourne V. 2–1 Western Utd'), ['#counterattack'])
    f = p.f
    back = min(sum(q['team'] == 'def' and not q['gk'] and f.at(q['id'], m)[1] < 75 for q in p.d['scene']['players']) for m in (1.0, 3.0, 5.2))
    most = max(sum(q['team'] == 'def' and not q['gk'] and f.at(q['id'], m)[1] < 75 for q in p.d['scene']['players']) for m in (1.0, 3.0, 5.2))
    p.check(seconds=(17.9 - 5.2, 13, .5), one_back=(back, 1, 0), never_more=(most, 1, 0), run7=(f.run('a7', 5.3, 14.2), 72, 1), run10=(f.run('a10', 11.3, 17.3), 42, 1))
    p.shot('start', [['start', 4.3], ['1:end', 5.2], ['2:falls', 6.0], ['2:end', 6.8], ['3:end', 7.3], ['4:end', 10.4], ['5:pass', 11.2], ['5:keeps', 13.6], ['6:start', 14.3], ['6:end', 16.6], ['drop-0.4', 17.3], ['drop', 17.9], ['8:start-0.17', 19.2]],
           [cam('start', [-6, 95], 58, 40, 0), cam('1:end', [-9, 92], 54, 40, 0), cam('2:end', dict(a10=.6, a7=.4), 48, 38, -3, dw=-4), cam('3:only', dict(a10=.35, d13=.65), 58, 42, -3, dw=2), cam('3:end+0.2', dict(a10=.35, d13=.65), 58, 42, -3, dw=2), cam('4:runs+0.6', dict(a10=.5, a7=.5), 54, 40, -2, dw=-5), cam('4:end', dict(a10=.45, a7=.55), 50, 38, 0, dw=-5),
            cam('5:keeps', dict(a10=.45, a7=.55), 54, 37, 2, dw=-4), cam('6:end', dict(a10=.5, a7=.5), 50, 34, 3, dw=-1), cam('8:start-0.17', [0, 6], 42, 32, 8)])
    p.shot('8:start-0.17', [['8:start-0.17', 5.2], ['end', 6.6]], [cam('8:start-0.17', [-8, 46], 140, 56, 0), cam('end', [-8, 45], 136, 55, 0)])
    p.show('focus', '2:start', '3:start', ids=['a10', 'a7'], dim=.4)
    p.star('a10', '2:start', '7:start+0.4')
    p.show('focus', '3:start', '4:start', ids=['a10', 'd13'], dim=.5)
    p.rival('d13', '3:start', '4:start+0.6')
    p.show('pill', '3:one-0.1', '4:start+0.3', who='d13', dy=80, text='1 defender', tone='red', size=50)
    p.star('a7', '4:start-0.1', '6:start+0.4')
    p.show('run', '4:start', '6:end', who='a7', m0=5.3, m1=14.2)
    p.show('meter', '4:start', '5:keeps', who='a7', m0=5.3, m1=14.2)
    p.show('ball', '5:pass', '6:start+0.3', m0=11.2, m1=14.2)
    p.show('run', '5:keeps', '7:start+0.5', who='a10', m0=11.3, m1=17.3, tone='mint')
    p.show('meter', '6:start-0.1', 'drop-0.1', who='a10', m0=11.3, m1=17.3)
    p.show('ball', '6:move', 'drop+0.8', m0=16.3, m1=17.9)
    p.show('arrow', '8:corner', 'end+1', who='a10', m0=5.2, m1=17.3, grow=1.2, width=16, tone='mint')
    p.show('arrow', '8:corner', 'end+1', who='a7', m0=5.3, m1=16.0, grow=1.2, width=16)
    p.show('pill', "8:clear", 'end+1', who='a7', dx=170, dy=-300, text='7', tone='peach', size=56)
    p.show('pill', "8:clear", 'end+1', who='a10', dx=-90, dy=-300, text='10', tone='mint', size=56)
    p.finish(17.3, 17.9)
    for w, m in (('a10', 11.2), ('a7', 16.3), ('a10', 17.3)):
        p.kick(w, m)
    return p.write()


def overlap():
    p = Play('winger-go-inside', (1925299, 44130, 44330, 'Perth'), (PURPLE, ORANGE),
             ["Winger, don't look for space. Make it.", ('Number 17 takes the ball inside.', 'Number seventeen takes the ball inside.'), 'Two defenders come to him.', 'Now look at the space outside.',
              ('The right back runs 53 metres into it.', 'The right back runs fifty-three metres into it.'), 'At the pass, nobody is within seven metres. First time cross.', 'Goal.', 'So go inside, and take them with you. The space is outside.'],
             dict(before=6, m=17.75, after=.4, hold=1.45), 'Wingers: stop looking for space', 'الجناح دخل لجوه وسحب معاه اتنين مدافعين، والظهير لقى الجنب فاضي.',
             'Wingers: go inside, take defenders with you, and the space opens outside.', ("69'", 'Brisbane 0–0 Perth', 'Brisbane 0–1 Perth'), ['#winger'])
    f = p.f
    p.check(run=(f.run('a19', 8.0, 15.3), 53, 1), gap=(min(f.nearest('a19', 13.7)[0], 8), 7.5, .5), first=(f.gap('a17', 'd26', 13.7), 2.5, .5), second=(f.gap('a17', 'd21', 13.7), 4.3, .5))
    p.shot('start', [['start', 9.6], ['1:end', 10.0], ['2:end', 11.6], ['3:end', 13.2], ['4:start', 13.35], ['4:end', 13.45], ['5:start', 13.5], ['5:end', 13.6], ['6:pass', 13.7], ['6:seven', 13.85], ['6:first', 14.5], ['6:cross', 15.3], ['drop-0.35', 17.3], ['drop', 17.75], ['8:start-0.17', 18.9]],
           [cam('start', dict(a17=1), 40, 38, 4, dw=-1), cam('2:end', dict(a17=1), 40, 38, 4, dw=-1), cam('3:end', dict(a17=1), 34, 40, 4), cam('4:end', [14.5, 17], 42, 46, 0), cam('5:start+0.5', [14, 27], 72, 50, 0), cam('5:end', [15, 22], 58, 46, 0),
            cam('6:seven', dict(a19=.7, a17=.3), 42, 38, 0), cam('6:cross', dict(a19=.7, a9=.3), 46, 35, -3), cam('6:cross>+0.8', [1, 7.5], 50, 33, -7), cam('drop', [-3, 6], 42, 32, -8), cam('8:start-0.17', [-3, 6], 44, 32, -9)])
    p.shot('8:start-0.17', [['8:start-0.17', 12.4], ['end', 13.7]], [cam('8:start-0.17', [15, 24], 62, 56, 0), cam('end', [15, 23], 58, 55, 0)])
    p.show('focus', 'start', '3:start', ids=['a17'], dim=.4)
    p.star('a17', 'start', '4:start')
    p.show('run', '2:start', '4:start+0.3', who='a17', m0=10.0, m1=13.7)
    p.show('focus', '3:start', '4:start+0.2', ids=['a17', 'd26', 'd21'], dim=.5)
    p.rival('d26', '3:start', '5:start')
    p.rival('d21', '3:start', '5:start')
    p.show('space', '4:space-0.1', '6:start', who='a19', m0=13.9, r=5.2)
    p.star('a19', '5:start-0.1', '6:cross>+0.3')
    p.show('arrow', '5:runs-0.1', '6:first', who='a19', m0=8.0, m1=13.7, grow=1.0, width=16)
    p.show('pill', '5:53', '6:start', who='a19', dx=-190, dy=150, text='53 metres', tone='peach', size=56)
    p.show('focus', '6:start', '6:first', ids=['a19', 'd21', 'd26'], dim=.4)
    p.show('link', '6:nobody', '6:first', a='a19', b='d21')
    p.show('pill', '6:seven', '6:first', a='a19', b='d21', dy=66, text='7+ m', size=58)
    p.show('ball', '6:first', 'drop+0.8', m0=13.7, m1=17.75)
    p.show('ring', '8:start-0.15', 'end+1', who='a17')
    p.show('arrow', '8:inside', 'end+1', who='a17', m0=10.2, m1=13.7, grow=.6, width=18)
    p.show('pill', '8:inside+0.1', 'end+1', who='a17', dx=-190, dy=60, text='1 inside', tone='peach', size=52)
    p.rival('d26', '8:take', 'end+1')
    p.rival('d21', '8:take', 'end+1')
    p.show('space', '8:space-0.1', 'end+1', who='a19', m0=13.9, r=5.2)
    p.show('pill', '8:outside-0.2', 'end+1', who='a19', dx=-10, dy=-190, text='2 outside', size=52)
    p.finish(17.3, 17.75, u=-2.9)
    for w, m in (('a17', 13.7), ('a19', 15.3), ('a9', 17.3)):
        p.kick(w, m)
    return p.write()


def underlap():
    p = Play('underlap', (1996435, 21140, 21305, 'Sydney'), (SKY, RED),
             ['You know the overlap. This is the underlap.', ('Number 17 passes to the winger, wide on the line.', 'Number seventeen passes to the winger, wide on the line.'), 'Then he runs inside, between two defenders.',
              ('26 metres in three seconds.', 'Twenty-six metres in three seconds.'), 'The ball comes back. One touch across the box.', 'And who arrives? The winger who passed it.', 'Goal.', "So pass outside, run inside. They can't watch both."],
             dict(before=6, m=15.0, after=.4, hold=.75), 'You know the overlap. Do you know this one?', 'باصي لبره واجري لجوه: الـ underlap اللي فتح دفاع أديلايد.',
             'The underlap: pass outside, run inside.', ("36'", 'Sydney FC 0–0 Adelaide', 'Sydney FC 1–0 Adelaide'), ['#underlap'])
    f = p.f
    between = f.at('d10', 8.5)[0] < f.at('a17', 8.5)[0] < f.at('d62', 8.5)[0]
    p.check(run=(f.run('a17', 6.9, 10.2), 26, 1), seconds=(10.2 - 6.9, 3.3, .1), between=(float(between), 1, 0), left=(f.gap('a17', 'd10', 8.5), 3.2, .6), right=(f.gap('a17', 'd62', 8.5), 3.9, .6))
    p.shot('start', [['start', 5.9], ['1:end', 6.5], ['2:passes', 6.8], ['2:end', 7.6], ['3:between', 8.3], ['3:end', 8.6], ['4:end', 9.9], ['5:back', 10.2], ['5:end', 11.5], ['6:arrives', 12.9], ['6:end', 14.0], ['drop-0.7', 14.1], ['drop', 15.0], ['8:start-0.17', 16.1]],
           [cam('start', dict(a17=1), 42, 38, 6, du=-1, dw=-2), cam('2:end', dict(a17=.6, a10=.4), 40, 38, 6, dw=-1), cam('3:end', dict(a17=1), 34, 42, 5), cam('4:end', dict(a17=1), 38, 38, 3, du=-2), cam('5:end', [13, 11], 52, 36, 2),
            cam('6:arrives', dict(a10=.8, a9=.2), 40, 35, 0, dw=-1), cam('drop', [4, 7.5], 38, 32, -3), cam('8:start-0.17', [4, 7], 40, 32, -5)])
    p.shot('8:start-0.17', [['8:start-0.17', 6.7], ['end', 8.4]], [cam('8:start-0.17', [25, 28], 54, 56, 0), cam('end', [25, 27], 50, 55, 0)])
    p.show('focus', 'start', '3:start', ids=['a17', 'a10'], dim=.4)
    p.star('a17', 'start', '6:start')
    p.star('a10', '2:winger-0.1', '3:start+0.3', text='Winger', tone='paper')
    p.show('ball', '2:passes', '3:start+0.2', m0=6.8, m1=8.0)
    p.show('run', '3:start', '6:start', who='a17', m0=6.9, m1=10.2)
    p.show('focus', '3:between-0.2', '4:start+0.2', ids=['a17', 'd10', 'd62'], dim=.5)
    p.rival('d10', '3:between-0.2', '4:start+0.3')
    p.rival('d62', '3:between-0.2', '4:start+0.3')
    p.show('meter', '4:start-0.1', '5:comes', who='a17', m0=6.9, m1=10.2)
    p.show('ball', '5:start', '6:start', m0=8.5, m1=11.5)
    p.star('a10', '6:who', 'drop-0.1', text='The winger', tone='paper')
    p.show('run', '6:start', '7:start+0.5', who='a10', m0=8.5, m1=14.1, tone='mint')
    p.show('ball', '6:winger', 'drop+0.8', m0=13.2, m1=15.0)
    p.show('ring', '8:start-0.15', 'end+1', who='a17')
    p.show('arrow', '8:outside-0.1', 'end+1', who='ball', m0=6.8, m1=8.0, grow=.4)
    p.show('pill', '8:outside', 'end+1', who='a10', dx=-60, dy=-150, text='1 outside', size=50)
    p.show('arrow', '8:inside-0.1', 'end+1', who='a17', m0=6.9, m1=10.2, grow=.7, width=18)
    p.show('pill', '8:inside', 'end+1', who='a17', dx=-215, dy=90, text='2 inside', tone='peach', size=54)
    p.finish(14.1, 15.0)
    for w, m in (('a17', 6.8), ('a10', 8.5), ('a17', 10.2), ('a9', 13.2), ('a10', 14.1)):
        p.kick(w, m)
    return p.write()


def third():
    p = Play('third-man', (2015213, 69500, 69630, 'Auckland'), (BLUE, GREEN),
             ['Two touches, and the whole defence is gone.', ('Number 22. First time.', 'Number twenty-two. First time.'), ('Number 25. First time too.', 'Number twenty-five. First time too.'), ('But watch number 21.', 'But watch number twenty-one.'),
              'He starts running before the second pass.', 'Two defenders chase him. The keeper comes out. Too late.', 'Goal.', "So when your striker gets the ball, don't watch him. Run past him."],
             dict(before=6, m=11.7, after=.4, hold=.8), 'Two touches. Whole defence gone.', 'لمستين بس شالوا الدفاع كله: سر الـ third man.',
             'The third man: when your striker gets the ball, run past him.', ("94'", 'Western Utd 3–1 Auckland FC', 'Western Utd 3–2 Auckland FC'), ['#passing'])
    f = p.f
    p.check(two_behind=(sum(f.at(d, 7.7)[1] > f.at('ball', 7.7)[1] for d in ('d4', 'd6')), 2, 0), keeper_out=(f.at('d33', 10.7)[1], 20, 2), start_before_pass=(5.9 - 5.1, .8, .1))
    p.shot('start', [['start', 4.3], ['1:end', 4.75], ['2:first', 4.9], ['2:end', 5.3], ['3:first', 5.9], ['3:end', 6.2]],
           [cam('start', [9, 53], 50, 40, -2), cam('2:end', [8, 53], 44, 40, -2), cam('3:end', [7, 50], 42, 40, -2)])
    p.shot('4:start-0.15', [['4:start-0.15', 4.7], ['4:end', 5.1], ['5:end', 6.6], ['6:start', 7.1], ['6:chase', 7.9], ['6:keeper', 9.0], ['6:out', 9.8], ['6:end', 10.7], ['drop', 11.7], ['8:start-0.17', 12.9]],
           [cam('4:start-0.15', dict(a21=.7, a25=.3), 44, 40, -4, dw=2), cam('5:end', dict(a21=.8, ball=.2), 42, 39, -3, dw=1), cam('6:chase', dict(a21=1), 40, 36, 0, dw=-2), cam('6:out', dict(a21=.7, d33=.3), 40, 34, 3, dw=-2), cam('drop', [-1, 7], 38, 32, 5), cam('8:start-0.17', [-1, 6.5], 40, 32, 6)])
    p.shot('8:start-0.17', [['8:start-0.17', 4.9], ['8:ball', 5.3], ['end', 6.6]], [cam('8:start-0.17', [8, 50], 58, 56, 0), cam('end', [8, 48], 54, 55, 0)])
    p.show('focus', 'start', '3:end', ids=['a22', 'a25'], dim=.35)
    p.show('ring', 'start', '3:start', who='a22')
    p.show('ring', 'start', '3:end', who='a25')
    p.show('pill', '2:first', '3:start', who='a22', dy=95, text='1 touch', tone='ink', size=54)
    p.show('ball', '2:first', '3:first', m0=4.9, m1=5.9)
    p.show('pill', '3:first', '4:start', who='a25', dx=-60, dy=95, text='1 touch', tone='ink', size=54)
    p.show('ball', '3:first', '4:start-0.15', m0=5.9, m1=7.7)
    p.show('focus', '4:start-0.15', '5:end+0.2', ids=['a21', 'a25'], dim=.45)
    p.star('a21', '4:start-0.15', '6:late>+0.2')
    p.show('run', '5:start', '7:start+0.5', who='a21', m0=5.1, m1=10.7)
    p.show('ball', '5:second-0.1', 'drop+0.8', m0=5.9, m1=11.7)
    p.rival('d4', '6:start', '6:keeper')
    p.rival('d6', '6:start', '6:keeper')
    p.show('ring', '6:keeper-0.1', '6:out>+0.1', who='d33', tone='red', solid=True)
    p.show('ring', '8:start-0.15', 'end+1', who='a21')
    p.show('ring', '8:striker', 'end+1', who='a25')
    p.show('arrow', '8:gets', 'end+1', who='ball', m0=4.9, m1=5.9, grow=.4)
    p.show('pill', '8:gets+0.2', 'end+1', who='a25', dx=-90, dy=100, text='1 striker', size=50)
    p.show('arrow', '8:run', 'end+1', who='a21', m0=5.1, m1=7.9, grow=.6, width=18)
    p.show('pill', '8:run+0.2', 'end+1', who='a21', dx=170, dy=60, text='2 run past', tone='peach', size=54)
    p.finish(10.7, 11.7)
    for w, m in (('a22', 4.9), ('a25', 5.9), ('a21', 10.7)):
        p.kick(w, m)
    return p.write()


PLAYS = dict(fullback=fullback, striker=striker, corner=corner, overlap=overlap, underlap=underlap, third=third)

if __name__ == '__main__':
    for name in sys.argv[1:] or PLAYS:
        d = PLAYS[name]()
        print(d['id'], d['facts'])
