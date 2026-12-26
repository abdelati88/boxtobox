// The match board. Everything it draws comes from one props file that tools/direct.py builds:
// real player positions, his words with their times, and a list of "show" items (rings, labels, distances...).
import React from 'react';
import {AbsoluteFill, Audio, continueRender, delayRender, Img, OffthreadVideo, staticFile, useCurrentFrame} from 'remotion';

const C = {bg: '#141b2c', paper: '#fff2df', peach: '#ffae74', mint: '#a8d6c8', muted: '#a9b7c9', red: '#ff6b5e', ink: '#0d1424'};
type Tone = 'peach' | 'paper' | 'red' | 'mint' | 'ink';
const TONE: Record<Tone, {bg: string; fg: string}> = {peach: {bg: C.peach, fg: C.bg}, paper: {bg: C.paper, fg: C.bg}, red: {bg: C.red, fg: C.ink}, mint: {bg: C.mint, fg: C.bg}, ink: {bg: C.ink, fg: C.peach}};
export type Kit = {shirt: string; sleeve: string; shorts: string; sock: string; line: string; text: string};
type Pl = {id: string; n: string; name: string; team: 'att' | 'def'; gk?: boolean; p: number[][]; d: number[]};
type Wd = {text: string; start: number; end: number; scene: number};
// from/to are video seconds. m0/m1 are match seconds.
export type Show = {k: 'ring' | 'label' | 'pill' | 'link' | 'space' | 'run' | 'ball' | 'arrow' | 'pull' | 'meter' | 'speed' | 'big' | 'focus' | 'card' | 'list' | 'poster' | 'me' | 'hero' | 'words' | 'man'; from: number; to: number; who?: string; ids?: string[]; a?: string; b?: string; sub?: string; items?: {text: string; at: number}[];
  text?: string; tone?: Tone; size?: number; dx?: number; dy?: number; below?: boolean; solid?: boolean; r?: number; m0?: number; m1?: number; dash?: boolean; width?: number; frac?: number; dim?: number; grow?: number; unit?: string; photo?: string; pics?: {src: string; from: number; to: number; side: 'left' | 'right'}[]};
// One move: who is where, the shirts, the goal. A Short has one of them, the long video cuts between several.
type Move = {scene: {t0: number; fps: number; players: Pl[]; ball: number[][]}; kits: {att: Kit; def: Kit; gkAtt: Kit; gkDef: Kit}; acts: {k: 'kick' | 'head'; who: string; m: number}[]; goalAt: number; goalM: number; score: {minute: string; before: string; after: string} | null};
export type BoardProps = {
  frames: number; dur: number; bpm: number; drop: number | null; goal: boolean; words: Wd[]; face: string | null; audio: string | null; wide: boolean; tag: string | null;
  sets: Move[]; set: number[] | null; match: number[]; cam: number[][]; cuts: number[]; show: Show[]; credit: string; cta: {text: string; from: number} | null; thumb?: string[]; photos?: string[];
};
// Where things stand in the two pictures we make: the Short, and the long video. tools/direct.py knows the same numbers.
const TALL = {w: 1080, h: 1920, cx: 540, cy: 1130, px: [34, 1046], py: [660, 1340], low: 66, cap: {top: 518, big: 62, small: 52, most: 4, long: 27}, face: {x: 540, y: 300, r: 200}};
const WIDE: typeof TALL = {w: 1920, h: 1080, cx: 960, cy: 590, px: [34, 1886], py: [170, 846], low: 0, cap: {top: 936, big: 56, small: 48, most: 7, long: 38}, face: {x: 180, y: 896, r: 142}};
const Lay = React.createContext(TALL);

const ready = delayRender('Cairo');
if (typeof FontFace !== 'undefined') {
  const f = new FontFace('Cairo', `url(${staticFile('cairo-latin.woff2')})`, {weight: '200 1000'});
  f.load().then(() => { document.fonts.add(f); continueRender(ready); });
} else continueRender(ready);

const clamp = (x: number, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const eo = (x: number) => 1 - Math.pow(1 - clamp(x), 3);
const back = (x: number) => { const k = clamp(x), c = 1.70158; return 1 + (c + 1) * Math.pow(k - 1, 3) + c * Math.pow(k - 1, 2); };
const ramp = (t: number, a: number, d: number) => clamp((t - a) / d);
const win = (t: number, a: number, b: number, i = 0.25, o = 0.25) => ramp(t, a, i) * (1 - ramp(t, b - o, o));

// ---- pitch space: u = metres right of the centre line of the pitch, w = metres from the attacked goal line, z = height
const F = 2020;
type P2 = {x: number; y: number; k: number};
const makeProject = (c: number[], L: typeof TALL) => {
  const e = (c[3] * Math.PI) / 180, a = (c[4] * Math.PI) / 180, D = c[2];
  const C3 = [c[0] + D * Math.cos(e) * Math.sin(a), c[1] + D * Math.cos(e) * Math.cos(a), D * Math.sin(e)];
  const f = [-Math.cos(e) * Math.sin(a), -Math.cos(e) * Math.cos(a), -Math.sin(e)], r = [Math.cos(a), -Math.sin(a), 0];
  const up = [-Math.sin(e) * Math.sin(a), -Math.sin(e) * Math.cos(a), Math.cos(e)];
  return (u: number, w: number, z = 0): P2 => {
    const d = [u - C3[0], w - C3[1], z - C3[2]], zc = Math.max(1, d[0] * f[0] + d[1] * f[1] + d[2] * f[2]), k = F / zc;
    return {x: L.cx + (d[0] * r[0] + d[1] * r[1]) * k, y: L.cy - (d[0] * up[0] + d[1] * up[1] + d[2] * up[2]) * k, k};
  };
};
type Proj = ReturnType<typeof makeProject>;
const path = (pts: P2[], close = true) => 'M' + pts.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join('L') + (close ? 'Z' : '');
const ribbon = (P: Proj, a: number[], b: number[], width = 0.16) => {
  const dx = b[0] - a[0], dy = b[1] - a[1], L = Math.hypot(dx, dy) || 1, nx = ((-dy / L) * width) / 2, ny = ((dx / L) * width) / 2;
  return path([P(a[0] + nx, a[1] + ny), P(b[0] + nx, b[1] + ny), P(b[0] - nx, b[1] - ny), P(a[0] - nx, a[1] - ny)]);
};
const arcP = (P: Proj, cu: number, cw: number, r: number, a0: number, a1: number, width = 0.16) => {
  const o: P2[] = [], n: P2[] = [], N = 48;
  for (let i = 0; i <= N; i++) { const t = a0 + ((a1 - a0) * i) / N; o.push(P(cu + (r + width / 2) * Math.cos(t), cw + (r + width / 2) * Math.sin(t))); n.push(P(cu + (r - width / 2) * Math.cos(t), cw + (r - width / 2) * Math.sin(t))); }
  return path([...o, ...n.reverse()]);
};

const Pitch: React.FC<{P: Proj}> = React.memo(({P}) => {
  const W = 34, H = 105, L: string[] = [], s = Math.asin(5.5 / 9.15);
  L.push(ribbon(P, [-W, 0], [W, 0]), ribbon(P, [-W, 0], [-W, H]), ribbon(P, [W, 0], [W, H]), ribbon(P, [-W, 52.5], [W, 52.5]), ribbon(P, [-W, H], [W, H]), arcP(P, 0, 52.5, 9.15, 0, 2 * Math.PI));
  for (const q of [0, 1]) {
    const y = (v: number) => (q ? H - v : v), g = q ? -1 : 1;
    L.push(ribbon(P, [-20.16, y(0)], [-20.16, y(16.5)]), ribbon(P, [20.16, y(0)], [20.16, y(16.5)]), ribbon(P, [-20.16, y(16.5)], [20.16, y(16.5)]), ribbon(P, [-9.16, y(0)], [-9.16, y(5.5)]), ribbon(P, [9.16, y(0)], [9.16, y(5.5)]), ribbon(P, [-9.16, y(5.5)], [9.16, y(5.5)]));
    L.push(arcP(P, 0, y(11), 9.15, g * s, g * (Math.PI - s)), arcP(P, -W, y(0), 1, 0, (g * Math.PI) / 2, 0.12), arcP(P, W, y(0), 1, (g * Math.PI) / 2, g * Math.PI, 0.12));
  }
  const st = []; for (let i = -1; i < 20; i++) st.push(<path key={i} d={path([P(-60, i * 5.5), P(60, i * 5.5), P(60, (i + 1) * 5.5), P(-60, (i + 1) * 5.5)])} fill={i % 2 ? '#1a6a43' : '#1f7a4d'} />);
  const spot = P(0, 11);
  return <g>{st}<path d={L.join('')} fill="#fffaf0" opacity={0.88} /><ellipse cx={spot.x} cy={spot.y} rx={spot.k * 0.16} ry={spot.k * 0.09} fill="#fffaf0" opacity={0.88} />
    {[-W, W].map((u) => { const a = P(u, 0), b = P(u, 0, 1.6); return <g key={u}><line x1={a.x} y1={a.y} x2={b.x} y2={b.y} stroke="#fffaf0" strokeWidth={a.k * 0.07} /><path d={path([P(u, 0, 1.6), P(u, 0, 1.2), P(u + (u < 0 ? 0.6 : -0.6), 0, 1.4)])} fill={C.red} /></g>; })}</g>;
});

const Goal: React.FC<{P: Proj; hit: number; at: number}> = ({P, hit, at}) => {
  const g = 3.66, h = 2.44, dp = 2.1, net: string[] = [], c = clamp(at, -3.4, 3.4);
  const bulge = (u: number, z: number) => (hit > 0 ? 0.95 * Math.exp(-hit * 2) * Math.cos(hit * 9) * Math.exp(-((u - c) ** 2) / 1.6 - (z - 1.3) ** 2) : 0);
  for (let i = 0; i <= 16; i++) { const u = -g + (2 * g * i) / 16; net.push(path([P(u, 0, h), P(u, -dp * 0.55, h), ...[0.75, 0.5, 0.25, 0].map((q) => P(u, -dp * (1 - 0.45 * q) - bulge(u, h * q), h * q))], false)); }
  for (let j = 0; j <= 6; j++) { const z = (h * j) / 6; net.push(path(Array.from({length: 17}, (_, i) => { const u = -g + (2 * g * i) / 16; return P(u, -dp * (1 - 0.45 * (z / h)) - bulge(u, z), z); }), false)); }
  const post = (a: P2, b: P2) => <line x1={a.x} y1={a.y} x2={b.x} y2={b.y} stroke="#fffaf0" strokeWidth={a.k * 0.17} strokeLinecap="round" />;
  return <g><path d={net.join('')} fill="none" stroke="#fffaf0" strokeWidth={1.5} opacity={0.42} />{post(P(-g, 0), P(-g, 0, h))}{post(P(g, 0), P(g, 0, h))}{post(P(-g, 0, h), P(g, 0, h))}</g>;
};

// Seen from far away the players would be too small for a phone, so there they shrink much less than the pitch (tools/direct.py `big` is the same).
const big = (k: number) => (k < 36 ? 36 - (36 - k) * 0.4 : k);

const Player: React.FC<{P: Proj; u: number; w: number; phase: number; speed: number; c: Kit; n: string; dim: number; kick: number; jump: number; el: number}> = ({P, u, w, phase, speed, c, n, dim, kick, jump, el}) => {
  const p = P(u, w), s = big(p.k) * 1.6, h = clamp(Math.cos((el * Math.PI) / 180) / Math.cos((34 * Math.PI) / 180), 0.72, 1.05);
  const sw = clamp(speed / 5) * 0.3, l = Math.sin(phase * 1.75) * sw * s, lift = Math.abs(Math.cos(phase * 1.75)) * 0.03 * s + jump * s, Y = (v: number) => v * h * s, X = (v: number) => v * s;
  return (
    <g transform={`translate(${p.x.toFixed(1)},${p.y.toFixed(1)})`} opacity={dim}>
      <ellipse cx={X(0.12)} cy={0} rx={X(0.48)} ry={X(0.2)} fill="#07130e" opacity={0.45} />
      <g transform={`translate(0,${(-lift).toFixed(1)})`}>
        <line x1={X(-0.11)} y1={Y(-0.62)} x2={X(-0.12) + l} y2={Y(-0.05)} stroke={c.sock} strokeWidth={X(0.15)} strokeLinecap="round" />
        <line x1={X(0.11)} y1={Y(-0.62)} x2={X(0.12) - l + kick * X(0.5)} y2={Y(-0.05) - kick * Y(0.42)} stroke={c.sock} strokeWidth={X(0.15)} strokeLinecap="round" />
        <line x1={X(-0.3)} y1={Y(-1.14)} x2={X(-0.42) - l * 0.5} y2={Y(-0.74)} stroke={c.sleeve} strokeWidth={X(0.14)} strokeLinecap="round" />
        <line x1={X(0.3)} y1={Y(-1.14)} x2={X(0.42) + l * 0.5} y2={Y(-0.74)} stroke={c.sleeve} strokeWidth={X(0.14)} strokeLinecap="round" />
        <path d={`M${X(-0.25)},${Y(-0.72)} L${X(0.25)},${Y(-0.72)} L${X(0.26)},${Y(-0.42)} L${X(0.03)},${Y(-0.42)} L0,${Y(-0.52)} L${X(-0.03)},${Y(-0.42)} L${X(-0.26)},${Y(-0.42)} Z`} fill={c.shorts} stroke={c.line} strokeWidth={X(0.02)} strokeLinejoin="round" />
        <path d={`M${X(-0.34)},${Y(-1.2)} Q0,${Y(-1.4)} ${X(0.34)},${Y(-1.2)} L${X(0.24)},${Y(-0.64)} Q0,${Y(-0.58)} ${X(-0.24)},${Y(-0.64)} Z`} fill={c.shirt} stroke={c.line} strokeWidth={X(0.03)} />
        <circle cx={0} cy={Y(-1.5)} r={X(0.17)} fill={c.shirt} stroke={c.line} strokeWidth={X(0.03)} />
        <text x={0} y={Y(-0.8)} textAnchor="middle" fontFamily="Cairo" fontWeight={900} fontSize={X(n.length > 1 ? 0.38 : 0.44)} fill={c.text}>{n}</text>
      </g>
    </g>
  );
};

// Where a sign really stands: it never leaves the picture. tools/photos.py box_of() has the same sums.
const pillBox = (L: typeof TALL, x: number, y: number, text: string, size: number, room = [0, 0]) => { const w = text.length * size * 0.55 + size * 1.1; return {w, h: size * 1.5, px: clamp(x, w / 2 + L.px[0] + room[0], L.px[1] - w / 2 - room[1]), py: clamp(y, L.py[0], L.py[1])}; };
const Pill: React.FC<{x: number; y: number; text: string; tone?: Tone; size?: number; k?: number; o?: number; room?: number[]}> = ({x, y, text, tone = 'peach', size = 38, k = 1, o = 1, room}) => {
  const L = React.useContext(Lay), {w, h, px, py} = pillBox(L, x, y, text, size, room);
  return <g transform={`translate(${px.toFixed(1)},${py.toFixed(1)}) scale(${k})`} opacity={o}><rect x={-w / 2} y={-h / 2} width={w} height={h} rx={h * 0.32} fill={TONE[tone].bg} /><text x={0} y={size * 0.34} textAnchor="middle" fontFamily="Cairo" fontWeight={800} fontSize={size} fill={TONE[tone].fg}>{text}</text></g>;
};
const Arrow: React.FC<{pts: P2[]; k: number; color: string; width?: number; dash?: string}> = ({pts, k, color, width = 13, dash}) => {
  if (k <= 0.02 || pts.length < 2) return null;
  const n = Math.max(2, Math.round((pts.length - 1) * clamp(k)) + 1), q = pts.slice(0, n), a = q[Math.max(0, n - 4)], b = q[n - 1], an = (Math.atan2(b.y - a.y, b.x - a.x) * 180) / Math.PI;
  return <g><path d={path(q, false)} fill="none" stroke="#07130e" strokeWidth={width + 9} strokeLinecap="round" opacity={0.35} /><path d={path(q, false)} fill="none" stroke={color} strokeWidth={width} strokeLinecap="round" strokeLinejoin="round" strokeDasharray={dash} /><path transform={`translate(${b.x},${b.y}) rotate(${an})`} d="M-12,-24 L30,0 L-12,24 Z" fill={color} stroke="#07130e" strokeOpacity={0.35} strokeWidth={4} /></g>;
};

// ---- captions: up to four words at a time, the spoken word is highlighted. The first ones are bright from the start: they are the cover.
const chunk = (words: Wd[], most: number) => {
  const cl: Wd[][] = []; let cur: Wd[] = [];
  words.forEach((w, i, a) => { cur.push(w); const n = a[i + 1]; if (!n || /[.?!]$/.test(w.text) || (/,$/.test(w.text) && cur.length > 1) || n.scene !== w.scene) { cl.push(cur); cur = []; } });
  return cl.flatMap((c) => { const k = Math.ceil(c.length / most), out: Wd[][] = []; let i = 0; for (let j = 0; j < k; j++) { const n = Math.ceil((c.length - i) / (k - j)); out.push(c.slice(i, i + n)); i += n; } return out; });
};
const Captions: React.FC<{t: number; words: Wd[]}> = ({t, words}) => {
  const {w: width, cap} = React.useContext(Lay), chunks = React.useMemo(() => chunk(words, cap.most), [words, cap]);
  const i = chunks.findIndex((g, k) => (k === 0 || t >= g[0].start - 0.05) && (k === chunks.length - 1 || t < chunks[k + 1][0].start - 0.05));
  if (i < 0) return null;
  const g = chunks[i], end = g[g.length - 1].end, k = i === 0 ? 1 : eo(ramp(t, g[0].start - 0.05, 0.13)), len = g.map((w) => w.text).join(' ').length;
  if (t > end + 0.75) return null;
  return <div style={{position: 'absolute', top: cap.top, left: 0, width, display: 'flex', justifyContent: 'center'}}><div style={{background: '#0d1424ee', borderRadius: 24, padding: '4px 32px 10px', fontFamily: 'Cairo', fontWeight: 900, fontSize: len > cap.long ? cap.small : cap.big, lineHeight: 1.36, transform: `translateY(${(1 - k) * 16}px) scale(${0.94 + 0.06 * k})`, opacity: k, whiteSpace: 'pre'}}>{g.map((w, j) => <span key={j} style={{color: t >= w.start - 0.03 && (j === g.length - 1 || t < g[j + 1].start - 0.03) ? C.peach : t >= w.start || i === 0 ? C.paper : '#fff2df77'}}>{w.text}{j < g.length - 1 ? ' ' : ''}</span>)}</div></div>;
};

const Face: React.FC<{src: string | null; x: number; y: number; r: number}> = ({src, x, y, r}) => (
  <div style={{position: 'absolute', left: x - r, top: y - r, width: 2 * r, height: 2 * r, borderRadius: '50%', overflow: 'hidden', background: '#222d45'}}>
    {src ? <OffthreadVideo muted src={staticFile(src)} style={{width: '100%', height: '100%', objectFit: 'cover'}} /> : null}
    <div style={{position: 'absolute', inset: 0, borderRadius: '50%', border: `6px solid ${C.paper}`}} />
  </div>
);

// ---- only in the long video: the number of the next goal, the list of what we learned, and big words next to his face
const Thumb: React.FC<{rows: string[]; face: string | null}> = ({rows, face}) => (
  <AbsoluteFill style={{background: 'linear-gradient(176deg, #0c1220fa 0%, #0c1220e6 40%, #0c122066 58%, #0c122000 72%)'}}>
    <div style={{position: 'absolute', left: 70, top: 50, display: 'flex', flexDirection: 'column'}}>
      {rows.map((x, i) => <div key={i} style={{fontWeight: 900, fontSize: Math.min(250, 1900 / Math.max(6, x.length)), lineHeight: 1.05, color: i % 2 ? C.peach : C.paper, textShadow: '0 8px 40px #0c1220'}}>{x}</div>)}
    </div>
    {face ? <div style={{position: 'absolute', right: 30, bottom: 30, width: 720, height: 720, borderRadius: '50%', overflow: 'hidden', border: `18px solid ${C.peach}`}}><Img src={staticFile(face)} style={{width: '100%', height: '100%', objectFit: 'cover'}} /></div> : null}
  </AbsoluteFill>
);
const Card: React.FC<{s: Show; t: number; photo?: boolean}> = ({s, t, photo}) => {
  const o = win(t, s.from, s.to, 0.01, 0.3), k = back(ramp(t, s.from, 0.4));
  if (photo) return <AbsoluteFill style={{background: '#0c1220d9', opacity: o}}><div style={{position: 'absolute', left: 90, top: 40, width: 900}}>
    <div style={{fontWeight: 900, fontSize: 330, lineHeight: 1.05, color: C.peach}}>{s.a}</div><div style={{fontWeight: 900, fontSize: 96, lineHeight: 1.1, color: C.paper}}>{s.text}</div><div style={{fontWeight: 700, fontSize: 44, lineHeight: 1.5, color: C.muted}}>{s.sub}</div></div></AbsoluteFill>;
  return <AbsoluteFill style={{background: '#0c1220d9', opacity: o, justifyContent: 'center', alignItems: 'center', flexDirection: 'row', gap: 60}}>
    <div style={{fontWeight: 900, fontSize: 430, lineHeight: 1, color: C.peach, transform: `scale(${k})`}}>{s.a}</div>
    <div style={{transform: `translateX(${(1 - eo(ramp(t, s.from + 0.1, 0.4))) * 60}px)`, opacity: ramp(t, s.from + 0.1, 0.25)}}><div style={{fontWeight: 900, fontSize: 104, lineHeight: 1.1, color: C.paper}}>{s.text}</div><div style={{fontWeight: 700, fontSize: 46, lineHeight: 1.5, color: C.muted}}>{s.sub}</div></div>
  </AbsoluteFill>;
};
const List: React.FC<{s: Show; t: number}> = ({s, t}) => (
  <div style={{position: 'absolute', right: 70, top: 150, display: 'flex', flexDirection: 'column', gap: 20, alignItems: 'flex-start', width: 830, opacity: win(t, s.from, s.to, 0.2, 0.3)}}>
    {s.items!.map((x, i) => { const k = ramp(t, x.at, 0.35); return <div key={i} style={{display: 'flex', alignItems: 'center', gap: 22, opacity: k, transform: `translateX(${(1 - eo(k)) * 70}px)`, background: '#0d1424f2', borderRadius: 22, padding: '10px 34px 12px 14px'}}><span style={{background: C.peach, color: C.bg, borderRadius: 15, width: 74, height: 74, display: 'grid', placeItems: 'center', fontWeight: 900, fontSize: 48}}>{i + 1}</span><span style={{fontWeight: 800, fontSize: 48, lineHeight: 1.2, color: C.paper}}>{x.text}</span></div>; })}
  </div>
);
const Poster: React.FC<{s: Show; t: number}> = ({s, t}) => (
  <div style={{position: 'absolute', left: 880, right: 60, top: 0, bottom: 190, display: 'flex', flexDirection: 'column', justifyContent: 'center', opacity: win(t, s.from, s.to, 0.2, 0.25)}}>
    {s.text!.split('|').map((x, i) => <div key={i} style={{fontWeight: 900, fontSize: x.length > 18 ? 88 : 112, lineHeight: 1.12, color: i % 2 ? C.peach : C.paper, transform: `translateX(${(1 - eo(ramp(t, s.from + 0.12 * i, 0.4))) * 80}px)`}}>{x}</div>)}
  </div>
);

// ---- real photos (tools/photos.py): a big one at the start, a small round one when he says a name. Without a photo big words stand there.
const Hero: React.FC<{s: Show; t: number; wide: boolean}> = ({s, t, wide}) => {
  const o = 1 - ramp(t, s.to - 0.25, 0.25), side = wide ? 790 : 850, long = Math.max(8, s.text!.length);
  return <div style={{position: 'absolute', left: wide ? 1050 : 115, top: wide ? 70 : 640, width: side, height: side, opacity: o, transform: `scale(${1.03 - 0.015 * clamp(t / s.to)})`}}>
    <div style={{position: 'absolute', inset: 0, borderRadius: 48, overflow: 'hidden', border: `10px solid ${C.paper}`, boxShadow: '0 24px 90px #000000aa'}}><Img src={staticFile(s.photo!)} style={{width: '100%', height: '100%', objectFit: 'cover', display: 'block'}} /></div>
    <div style={{position: 'absolute', left: -40, right: -40, bottom: s.sub ? -70 : -44, display: 'flex', flexDirection: 'column', alignItems: 'center'}}>
      <div style={{background: C.peach, color: C.bg, borderRadius: 24, padding: '0 38px 8px', fontWeight: 900, fontSize: Math.min(104, 1500 / long), lineHeight: 1.3, whiteSpace: 'nowrap'}}>{s.text}</div>
      {s.sub ? <div style={{background: C.ink, color: C.paper, borderRadius: 18, padding: '0 30px 6px', marginTop: 8, fontWeight: 800, fontSize: 50, lineHeight: 1.35, whiteSpace: 'nowrap'}}>{s.sub}</div> : null}
    </div>
  </div>;
};
const Words: React.FC<{s: Show; t: number; wide: boolean}> = ({s, t, wide}) => {
  const rows = s.text!.split('|');
  return <div style={{position: 'absolute', left: 0, right: 0, top: wide ? 200 : 650, display: 'flex', flexDirection: 'column', alignItems: 'center', opacity: 1 - ramp(t, s.to - 0.25, 0.25), transform: `scale(${1 + 0.03 * clamp(t / s.to)})`}}>
    {rows.map((x, i) => <div key={i} style={{fontWeight: 900, fontSize: Math.min(250, 1560 / Math.max(4, x.length)), lineHeight: 1.08, color: i % 2 ? C.peach : C.paper, textShadow: '0 6px 0 #0c1220, 0 0 60px #0c1220, 0 0 24px #0c1220', whiteSpace: 'nowrap'}}>{x}</div>)}
  </div>;
};
const Round: React.FC<{src: string; x: number; y: number; r: number; k: number; o: number}> = ({src, x, y, r, k, o}) => (
  <div style={{position: 'absolute', left: x - r, top: y - r, width: 2 * r, height: 2 * r, borderRadius: '50%', overflow: 'hidden', border: `5px solid ${C.paper}`, boxSizing: 'border-box', background: C.ink, transform: `scale(${k})`, opacity: o}}><Img src={staticFile(src)} style={{width: '100%', height: '100%', objectFit: 'cover', display: 'block'}} /></div>
);
const Man: React.FC<{s: Show; t: number; wide: boolean}> = ({s, t, wide}) => {
  const half = s.text!.length * 10.5 + 22, x = Math.min(wide ? 1712 : 900, (wide ? 1920 : 1080) - 40 - half), y = wide ? 890 : 372, r = wide ? 88 : 92, k = back(ramp(t, s.from, 0.3)), o = 1 - ramp(t, s.to - 0.25, 0.25);
  return <><Round src={s.photo!} x={x} y={y} r={r} k={k} o={o} /><div style={{position: 'absolute', left: x - 200, width: 400, top: y + r - 22, display: 'flex', justifyContent: 'center', opacity: o, transform: `scale(${k})`}}><div style={{background: C.peach, color: C.bg, borderRadius: 14, padding: '0 18px 3px', fontWeight: 800, fontSize: 36, lineHeight: 1.35, whiteSpace: 'nowrap'}}>{s.text}</div></div></>;
};

export const Board: React.FC<BoardProps> = (q) => {
  const L = q.wide ? WIDE : TALL, frame = useCurrentFrame(), t = frame / 30, now = q.sets[q.set ? q.set[Math.min(frame, q.set.length - 1)] : 0], S = now.scene, beat = 60 / q.bpm;
  const m = q.match[Math.min(frame, q.match.length - 1)];            // the moment of the real match shown in this picture
  const at = (arr: number[][], x: number) => { const y = clamp((x - S.t0) * S.fps, 0, arr.length - 1.001), i = Math.floor(y), k = y - i; return arr[i].map((v, j) => v + (arr[i + 1][j] - v) * k); };
  const at1 = (arr: number[], x: number) => { const y = clamp((x - S.t0) * S.fps, 0, arr.length - 1.001), i = Math.floor(y); return arr[i] + (arr[i + 1] - arr[i]) * (y - i); };
  const who = (id?: string) => S.players.find((p) => p.id === id);
  const cam = q.cam[Math.min(frame, q.cam.length - 1)], hit = q.drop !== null && q.goal && t >= q.drop ? t - q.drop : -1, shake = hit >= 0 ? Math.exp(-hit * 7) : 0;
  const bar = (t % (beat * 4)) / (beat * 4), pulse = 1 + (q.wide ? 0.004 : 0.01) * Math.exp(-bar * 9) + 0.03 * shake, P = makeProject(cam, L), b = at(S.ball, m), horizon = P(0, -6).y, slope = (P(20, -6).y - P(-20, -6).y) / (P(20, -6).x - P(-20, -6).x || 1), far = (x: number) => horizon + (x - P(0, -6).x) * slope, tilt = (Math.atan(slope) * 180) / Math.PI;
  const pos = (id?: string, x = m) => { const p = who(id); if (!p) return P(0, 0); const z = at(p.p, x); return P(z[0], z[1]); };
  const live = q.show.filter((s) => t >= s.from && t < s.to), of = (k: Show['k']) => live.filter((s) => s.k === k);
  const seg = (arr: number[][], a: number, z: number, n = 60, flat = false) => Array.from({length: n + 1}, (_, i) => { const e = at(arr, a + ((z - a) * i) / n); return P(e[0], e[1], flat ? 0 : (e[2] ?? 0) + 0.15); });
  const focus = of('focus'), D = Math.max(0, ...focus.map((s) => win(t, s.from, s.to) * (s.dim ?? 0.35)));
  const hi = (id: string) => Math.max(0, ...focus.map((s) => (s.ids?.includes(id) ? win(t, s.from, s.to) : 0)));
  const list = S.players.map((p) => { const [u, w] = at(p.p, m); return {p, u, w, phase: at1(p.d, m), speed: (at1(p.d, m + 0.08) - at1(p.d, m - 0.08)) / 0.16, k: P(u, w).k}; }).sort((x, y) => x.k - y.k);
  const act = (k: 'kick' | 'head', id: string) => Math.max(0, ...now.acts.filter((e) => e.k === k && e.who === id).map((e) => (k === 'kick' ? clamp(1 - Math.abs(m - e.m) / 0.18) : Math.max(0, 1 - Math.pow((m - e.m) / 0.28, 2)))));
  const bp = P(b[0], b[1], (b[2] ?? 0) + 0.15), bs = P(b[0], b[1]), br = Math.max(12, bp.k * 0.34), main = focus[0]?.ids?.[0], sp = main ? pos(main) : bs;
  const flash = hit >= 0 ? Math.exp(-hit * 9) : 0, cut = Math.max(0, ...q.cuts.map((c) => (t >= c && t < c + 0.2 ? 1 - ramp(t, c, 0.2) : 0)));
  const pop = (s: Show) => back(ramp(t, s.from, 0.3)), out = (s: Show) => 1 - ramp(t, s.to - 0.25, 0.25), tone = (s: Show, d: Tone) => TONE[s.tone ?? d].bg;
  const dist = (s: Show) => { const p = who(s.who)!; return Math.max(0, at1(p.d, Math.min(m, s.m1 ?? 1e9)) - at1(p.d, s.m0 ?? 0)); };
  const talking = q.words.some((w) => t >= w.start && t < w.end + 0.06), net = q.wide ? (m >= now.goalM ? m - now.goalM : -1) : hit;     // in a replay the net moves again, without the flash
  const me = Math.max(0, ...of('me').map((s) => Math.min(s.from <= 0.02 ? 1 : eo(ramp(t, s.from, 0.45)), 1 - eo(ramp(t, s.to - 0.4, 0.4))))), mix = (a: number, z: number) => a + (z - a) * me, fx = mix(L.face.x, 460), fy = mix(L.face.y, 470), fr = mix(L.face.r, 330);
  const picture = q.thumb !== undefined, hero = of('hero')[0], big_ = of('words')[0], cover = hero ?? big_;
  // the round photo stands at the end of the name sign and moves with it. Near the edge the sign makes room, so the photo is never cut off
  const R = q.wide ? 64 : 72, sign = (s: Show) => { const p = pos(s.who), room = [0, 0]; for (const x of s.pics ?? []) if (t >= x.from && t < x.to) room[x.side === 'left' ? 0 : 1] = (2 * R - 6) * Math.min(ramp(t, x.from, 0.12), 1 - ramp(t, x.to - 0.12, 0.12)); return {x: p.x + (s.dx ?? 0), y: s.below ? p.y + big(p.k) * 1.25 + (s.dy ?? 0) : p.y - big(p.k) * 3.3 + (s.dy ?? 0), text: s.text ?? who(s.who)!.name, size: s.size ?? 42, room}; };
  const rounds = of('label').flatMap((s) => (s.pics ?? []).filter((x) => t >= x.from && t < x.to).map((x) => { const g = sign(s), z = pillBox(L, g.x, g.y, g.text, g.size, g.room); return {...x, r: R, x: x.side === 'left' ? z.px - z.w / 2 - R + 6 : z.px + z.w / 2 + R - 6, y: z.py}; }));
  const sum = now.score && (q.wide ? m >= now.goalM : hit >= 0) ? now.score.after : now.score?.before;
  return (
    <Lay.Provider value={L}><AbsoluteFill style={{background: C.bg, fontFamily: 'Cairo', overflow: 'hidden'}}>
      <svg width={L.w} height={L.h} style={{position: 'absolute', inset: 0}}>
        <defs>
          <linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#0c1220" /><stop offset="1" stopColor="#22304c" /></linearGradient>
          <pattern id="crowd" width="38" height="30" patternUnits="userSpaceOnUse"><circle cx="8" cy="9" r="6" fill="#33435f" /><circle cx="27" cy="7" r="6" fill="#54303f" /><circle cx="18" cy="23" r="6" fill="#3a4b69" /><circle cx="36" cy="22" r="6" fill="#2f3f5b" /></pattern>
          <linearGradient id="shade" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#07130e" stopOpacity="0" /><stop offset="1" stopColor="#07130e" stopOpacity="0.8" /></linearGradient>
          <linearGradient id="top" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#0c1220" /><stop offset="0.7" stopColor="#0c1220" stopOpacity="0.9" /><stop offset="1" stopColor="#0c1220" stopOpacity="0" /></linearGradient>
          <radialGradient id="spot" gradientUnits="userSpaceOnUse" cx={sp.x} cy={sp.y - 60} r="620"><stop offset="0" stopColor="#fff" stopOpacity="0.16" /><stop offset="1" stopColor="#fff" stopOpacity="0" /></radialGradient>
        </defs>
        <g transform={`translate(${L.cx},${L.cy - 30}) scale(${pulse.toFixed(4)}) translate(${(-L.cx + shake * 16 * Math.sin(t * 90)).toFixed(1)},${(30 - L.cy + shake * 12 * Math.cos(t * 77)).toFixed(1)})`}>
          <rect x={-60} y={-60} width={L.w + 120} height={Math.max(0, Math.max(horizon, far(-60), far(L.w + 60)) + 100)} fill="url(#sky)" />
          <g transform={`rotate(${tilt.toFixed(2)},${L.cx},${far(L.cx).toFixed(1)}) translate(${-cam[4] * 9 - 120 - (q.wide ? 700 : 0)},${(q.wide ? far(L.cx) : horizon) - 292 - (q.wide ? 300 : 0)})`} opacity={0.8}><rect width={L.w + (q.wide ? 1700 : 280)} height={q.wide ? 564 : 264} fill="url(#crowd)" /></g>
          <path d={`M-60,${far(-60)}L${L.w + 60},${far(L.w + 60)}V${horizon + 2100}H-60Z`} fill="#1a6a43" />
          <Pitch P={P} />
          <path d={path([P(-45, -5.8), P(45, -5.8), P(45, -5.8, 1.15), P(-45, -5.8, 1.15)])} fill="#141c2f" />
          <path d={path([P(-45, -5.8, 1.02), P(45, -5.8, 1.02), P(45, -5.8, 1.15), P(-45, -5.8, 1.15)])} fill={C.peach} opacity={0.8} />
          <path d={`M-60,${far(-60)}L${L.w + 60},${far(L.w + 60)}V${horizon + 2100}H-60Z`} fill="url(#spot)" opacity={clamp(D * 2.4)} />
          <Goal P={P} hit={net} at={now.goalAt} />
          {of('space').map((s, i) => { const p = who(s.who)!, c = at(p.p, s.m0 ?? m), r = (s.r ?? 5) * eo(ramp(t, s.from, s.grow ?? 0.6)), z = Array.from({length: 72}, (_, j) => { const a = (j / 72) * Math.PI * 2; return P(c[0] + r * Math.cos(a), c[1] + r * Math.sin(a)); }); return <g key={i} opacity={out(s)}><path d={path(z)} fill={tone(s, 'mint')} opacity={0.28} /><path d={path(z)} fill="none" stroke={tone(s, 'mint')} strokeWidth={6} strokeDasharray="22 14" /></g>; })}
          {of('run').map((s, i) => { const p = who(s.who)!, e = Math.min(m, s.m1 ?? 1e9); if (e <= s.m0! + 0.02) return null; const z = seg(p.p, s.m0!, e, 70, true); return <g key={i} opacity={out(s)}><path d={path(z, false)} fill="none" stroke="#07130e" strokeWidth={24} strokeLinecap="round" opacity={0.35} /><path d={path(z, false)} fill="none" stroke={tone(s, 'peach')} strokeWidth={13} strokeLinecap="round" strokeLinejoin="round" /></g>; })}
          {of('ball').map((s, i) => { const e = Math.min(m, s.m1 ?? 1e9); if (e <= s.m0! + 0.02) return null; return <g key={i} opacity={out(s)}><path d={path(seg(S.ball, s.m0!, e, 40, true), false)} fill="none" stroke="#07130e" strokeWidth={8} opacity={0.28} strokeLinecap="round" /><path d={path(seg(S.ball, s.m0!, e, 50), false)} fill="none" stroke={C.paper} strokeWidth={10} strokeLinecap="round" strokeDasharray="3 18" /></g>; })}
          {of('ring').map((s, i) => { const p = pos(s.who); return <ellipse key={i} opacity={win(t, s.from, s.to)} cx={p.x} cy={p.y} rx={big(p.k) * 1.2} ry={big(p.k) * 0.72} fill={tone(s, 'peach')} fillOpacity={0.16} stroke={tone(s, 'peach')} strokeWidth={7} strokeDasharray={s.solid ? undefined : '30 14'} strokeDashoffset={-t * 46} />; })}
          {of('pull').map((s, i) => { const a = at(who(s.a)!.p, s.m0 ?? m), c = at(who(s.b)!.p, m), f = s.frac ?? 0.82; return <g key={i} opacity={out(s)}><Arrow pts={Array.from({length: 24}, (_, j) => { const k = (j / 23) * f; return P(a[0] + (c[0] - a[0]) * k, a[1] + (c[1] - a[1]) * k); })} k={eo(ramp(t, s.from + 0.2, 0.7))} color={tone(s, 'red')} width={11} dash="20 14" /></g>; })}
          {of('link').map((s, i) => { const a = pos(s.a), c = pos(s.b), k = eo(ramp(t, s.from, 0.45)); return <line key={i} x1={a.x} y1={a.y} x2={a.x + (c.x - a.x) * k} y2={a.y + (c.y - a.y) * k} stroke={tone(s, 'paper')} strokeWidth={8} opacity={out(s)} />; })}
          {of('arrow').map((s, i) => <g key={i} opacity={out(s)}><Arrow pts={seg(s.who === 'ball' ? S.ball : who(s.who)!.p, s.m0!, s.m1!, 30, true)} k={eo(ramp(t, s.from, s.grow ?? 0.5))} color={tone(s, s.who === 'ball' ? 'paper' : 'peach')} width={s.width ?? (s.who === 'ball' ? 13 : 16)} dash={s.dash ?? s.who === 'ball' ? '4 18' : undefined} /></g>)}
          <ellipse cx={bs.x} cy={bs.y} rx={br * 1.05} ry={br * 0.5} fill="#07130e" opacity={0.5} />
          {list.map(({p, u, w, phase, speed}) => <Player key={p.id} P={P} u={u} w={w} phase={phase} speed={speed} el={cam[3]} c={p.gk ? (p.team === 'att' ? now.kits.gkAtt : now.kits.gkDef) : now.kits[p.team]} n={p.n} dim={1 - D * (1 - clamp(hi(p.id)))} kick={act('kick', p.id)} jump={act('head', p.id) * 0.2} />)}
          <circle cx={bp.x} cy={bp.y} r={br} fill="#fffaf0" stroke={C.bg} strokeWidth={3.5} /><circle cx={bp.x} cy={bp.y} r={br * 0.36} fill={C.bg} />
          {of('label').map((s, i) => <Pill key={i} {...sign(s)} tone={s.tone ?? 'peach'} k={s.from <= 0.02 ? 1 : pop(s)} o={out(s)} />)}
          {of('pill').map((s, i) => { const a = pos(s.a ?? s.who), c = s.b ? pos(s.b) : a; return <Pill key={i} x={(a.x + c.x) / 2 + (s.dx ?? 0)} y={(a.y + c.y) / 2 + (s.dy ?? 0)} text={s.text ?? ''} tone={s.tone ?? 'paper'} size={s.size ?? 62} k={pop(s)} o={out(s)} />; })}
        </g>
        <rect y={L.h - (q.wide ? 230 : 560)} width={L.w} height={q.wide ? 230 : 560} fill="url(#shade)" />
        {q.wide ? null : <rect width={1080} height={760} fill="url(#top)" opacity={clamp((660 - horizon) / 160)} />}
        {of('meter').map((s, i) => <g key={i} opacity={out(s)} transform="translate(0,72)"><Pill x={340} y={1340} text={`${Math.round(dist(s))} ${s.unit ?? 'metres'}`} size={60} k={pop(s)} /><Pill x={760} y={1340} text={`${Math.max(0, Math.min(m, s.m1 ?? 1e9) - s.m0!).toFixed(1)} sec`} tone="ink" size={60} k={back(ramp(t, s.from + 0.15, 0.3))} /></g>)}
        {of('speed').map((s, i) => { const p = who(s.who)!, v = ((at1(p.d, m + 0.25) - at1(p.d, m - 0.25)) / 0.5) * 3.6; return <g key={i} opacity={out(s)} transform="translate(0,72)"><Pill x={540} y={1340} text={`${v.toFixed(0)} km/h`} tone="ink" size={60} k={pop(s)} /></g>; })}
        {(q.wide ? [] : of('big')).map((s, i) => <g key={i} opacity={out(s)} transform={`translate(0,${L.low})`}><Pill x={L.cx} y={L.py[1]} text={s.text ?? ''} tone={s.tone ?? 'paper'} size={s.size ?? 56} k={pop(s)} /></g>)}
        <rect width={L.w} height={L.h} fill={C.paper} opacity={flash * (q.wide ? 0.4 : 0.55) + cut * (q.wide ? 0.16 : 0.35)} />
        {cover ? <rect width={L.w} height={L.h} fill="#0c1220" opacity={(hero ? 0.66 : 0.3) * (1 - ramp(t, cover.to - 0.25, 0.25)) * (1 - me)} /> : null}
        {me > 0 ? <rect width={L.w} height={L.h} fill="#0c1220" opacity={0.74 * me} /> : null}
        {picture ? null : <circle cx={fx} cy={fy} r={fr + 15 + (talking ? 6 : 0.6) * Math.abs(Math.sin(t * 11))} fill="none" stroke={C.peach} strokeWidth={6} opacity={0.45} />}
      </svg>
      {picture ? <Thumb rows={q.thumb!} face={q.face} /> : <>
      {(q.wide ? of('big') : []).map((s, i) => <div key={i} style={{position: 'absolute', top: 30, width: L.w, display: 'flex', justifyContent: 'center', opacity: out(s), transform: `scale(${pop(s)})`}}><div style={{background: C.paper, color: C.bg, borderRadius: 18, padding: '2px 34px 8px', fontWeight: 900, fontSize: 60, lineHeight: 1.35}}>{s.text}</div></div>)}
      {of('list').map((s, i) => <List key={i} s={s} t={t} />)}
      {of('poster').map((s, i) => <Poster key={i} s={s} t={t} />)}
      {rounds.length ? <AbsoluteFill style={{transformOrigin: `${L.cx}px ${L.cy - 30}px`, transform: `scale(${pulse.toFixed(4)}) translate(${(shake * 16 * Math.sin(t * 90)).toFixed(1)}px,${(shake * 12 * Math.cos(t * 77)).toFixed(1)}px)`}}>{rounds.map((x, i) => <Round key={i} src={x.src} x={x.x} y={x.y} r={x.r} k={back(ramp(t, x.from, 0.3))} o={1 - ramp(t, x.to - 0.25, 0.25)} />)}</AbsoluteFill> : null}
      {of('card').map((s, i) => <Card key={i} s={s} t={t} photo={!!hero} />)}
      {hero ? <Hero s={hero} t={t} wide={q.wide} /> : null}
      {big_ ? <Words s={big_} t={t} wide={q.wide} /> : null}
      {of('man').map((s, i) => <Man key={i} s={s} t={t} wide={q.wide} />)}
      <Face src={q.face} x={fx} y={fy} r={fr} />
      <Captions t={t} words={q.words} />
      {q.tag && !cover && <div style={{position: 'absolute', ...(q.wide ? {right: 48, top: 40} : {left: 60, top: 1500}), fontWeight: 800, fontSize: 34, color: C.bg, background: C.peach, borderRadius: 14, padding: '2px 20px 4px'}}>{q.tag}</div>}
      {now.score && !cover && !of('poster').length && !of('card').length && <div style={{position: 'absolute', left: q.wide ? 48 : 60, top: q.wide ? 40 : 1500, display: 'flex', alignItems: 'center', gap: 16, fontWeight: 800, fontSize: 38, color: C.paper, background: '#0d1424ee', borderRadius: 16, padding: '4px 22px 4px 8px', transform: `scale(${hit >= 0 ? 1 + 0.18 * Math.exp(-hit * 5) : 1})`, transformOrigin: 'left center'}}><span style={{background: C.peach, color: C.bg, borderRadius: 11, padding: '0 14px'}}>{now.score.minute}</span><span>{sum}</span></div>}
      <div style={{position: 'absolute', ...(q.wide ? {right: 48, bottom: 26} : {left: 60, top: 1580}), fontWeight: 600, fontSize: q.wide ? 20 : 24, color: C.paper, background: '#0d1424cc', borderRadius: 10, padding: '0 14px'}}>{q.credit}</div>
      {q.cta && t > q.cta.from && <div style={{position: 'absolute', top: 1400, width: 1080, display: 'flex', justifyContent: 'center', transform: `scale(${back(ramp(t, q.cta.from, 0.35))})`}}><div style={{background: C.paper, color: C.bg, borderRadius: 18, padding: '2px 32px 8px', fontWeight: 900, fontSize: 52, lineHeight: 1.35}}>{q.cta.text}</div></div>}
      {q.audio ? <Audio src={staticFile(q.audio)} /> : null}
      </>}
    </AbsoluteFill></Lay.Provider>
  );
};
