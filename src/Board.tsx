// The match board. Everything it draws comes from one props file that tools/direct.py builds:
// real player positions, his words with their times, and a list of "show" items (rings, labels, distances...).
import React from 'react';
import {AbsoluteFill, Audio, continueRender, delayRender, OffthreadVideo, staticFile, useCurrentFrame} from 'remotion';

const C = {bg: '#141b2c', paper: '#fff2df', peach: '#ffae74', mint: '#a8d6c8', muted: '#a9b7c9', red: '#ff6b5e', ink: '#0d1424'};
type Tone = 'peach' | 'paper' | 'red' | 'mint' | 'ink';
const TONE: Record<Tone, {bg: string; fg: string}> = {peach: {bg: C.peach, fg: C.bg}, paper: {bg: C.paper, fg: C.bg}, red: {bg: C.red, fg: C.ink}, mint: {bg: C.mint, fg: C.bg}, ink: {bg: C.ink, fg: C.peach}};
export type Kit = {shirt: string; sleeve: string; shorts: string; sock: string; line: string; text: string};
type Pl = {id: string; n: string; name: string; team: 'att' | 'def'; gk?: boolean; p: number[][]; d: number[]};
type Wd = {text: string; start: number; end: number; scene: number};
// from/to are video seconds. m0/m1 are match seconds.
export type Show = {k: 'ring' | 'label' | 'pill' | 'link' | 'space' | 'run' | 'ball' | 'arrow' | 'pull' | 'meter' | 'speed' | 'big' | 'focus'; from: number; to: number; who?: string; ids?: string[]; a?: string; b?: string;
  text?: string; tone?: Tone; size?: number; dx?: number; dy?: number; below?: boolean; solid?: boolean; r?: number; m0?: number; m1?: number; dash?: boolean; width?: number; frac?: number; dim?: number; grow?: number; unit?: string};
export type BoardProps = {
  frames: number; dur: number; bpm: number; drop: number | null; goal: boolean; words: Wd[]; face: string | null; audio: string | null;
  scene: {t0: number; fps: number; players: Pl[]; ball: number[][]}; kits: {att: Kit; def: Kit; gkAtt: Kit; gkDef: Kit};
  match: number[]; goalAt: number; cam: number[][]; cuts: number[]; show: Show[]; acts: {k: 'kick' | 'head'; who: string; m: number}[];
  score: {minute: string; before: string; after: string} | null; credit: string; cta: {text: string; from: number} | null;
};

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
const F = 2020, CX = 540, CY = 1130;
type P2 = {x: number; y: number; k: number};
const makeProject = (c: number[]) => {
  const e = (c[3] * Math.PI) / 180, a = (c[4] * Math.PI) / 180, D = c[2];
  const C3 = [c[0] + D * Math.cos(e) * Math.sin(a), c[1] + D * Math.cos(e) * Math.cos(a), D * Math.sin(e)];
  const f = [-Math.cos(e) * Math.sin(a), -Math.cos(e) * Math.cos(a), -Math.sin(e)], r = [Math.cos(a), -Math.sin(a), 0];
  const up = [-Math.sin(e) * Math.sin(a), -Math.sin(e) * Math.cos(a), Math.cos(e)];
  return (u: number, w: number, z = 0): P2 => {
    const d = [u - C3[0], w - C3[1], z - C3[2]], zc = Math.max(1, d[0] * f[0] + d[1] * f[1] + d[2] * f[2]), k = F / zc;
    return {x: CX + (d[0] * r[0] + d[1] * r[1]) * k, y: CY - (d[0] * up[0] + d[1] * up[1] + d[2] * up[2]) * k, k};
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

const Player: React.FC<{P: Proj; u: number; w: number; phase: number; speed: number; c: Kit; n: string; dim: number; kick: number; jump: number; el: number}> = ({P, u, w, phase, speed, c, n, dim, kick, jump, el}) => {
  const p = P(u, w), s = p.k * 1.6, h = clamp(Math.cos((el * Math.PI) / 180) / Math.cos((34 * Math.PI) / 180), 0.72, 1.05);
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

const Pill: React.FC<{x: number; y: number; text: string; tone?: Tone; size?: number; k?: number; o?: number}> = ({x, y, text, tone = 'peach', size = 38, k = 1, o = 1}) => {
  const w = text.length * size * 0.55 + size * 1.1, h = size * 1.5, px = clamp(x, w / 2 + 34, 1046 - w / 2), py = clamp(y, 660, 1340);
  return <g transform={`translate(${px.toFixed(1)},${py.toFixed(1)}) scale(${k})`} opacity={o}><rect x={-w / 2} y={-h / 2} width={w} height={h} rx={h * 0.32} fill={TONE[tone].bg} /><text x={0} y={size * 0.34} textAnchor="middle" fontFamily="Cairo" fontWeight={800} fontSize={size} fill={TONE[tone].fg}>{text}</text></g>;
};
const Arrow: React.FC<{pts: P2[]; k: number; color: string; width?: number; dash?: string}> = ({pts, k, color, width = 13, dash}) => {
  if (k <= 0.02 || pts.length < 2) return null;
  const n = Math.max(2, Math.round((pts.length - 1) * clamp(k)) + 1), q = pts.slice(0, n), a = q[Math.max(0, n - 4)], b = q[n - 1], an = (Math.atan2(b.y - a.y, b.x - a.x) * 180) / Math.PI;
  return <g><path d={path(q, false)} fill="none" stroke="#07130e" strokeWidth={width + 9} strokeLinecap="round" opacity={0.35} /><path d={path(q, false)} fill="none" stroke={color} strokeWidth={width} strokeLinecap="round" strokeLinejoin="round" strokeDasharray={dash} /><path transform={`translate(${b.x},${b.y}) rotate(${an})`} d="M-12,-24 L30,0 L-12,24 Z" fill={color} stroke="#07130e" strokeOpacity={0.35} strokeWidth={4} /></g>;
};

// ---- captions: up to four words at a time, the spoken word is highlighted. The first ones are bright from the start: they are the cover.
const chunk = (words: Wd[]) => {
  const cl: Wd[][] = []; let cur: Wd[] = [];
  words.forEach((w, i, a) => { cur.push(w); const n = a[i + 1]; if (!n || /[.?!]$/.test(w.text) || (/,$/.test(w.text) && cur.length > 1) || n.scene !== w.scene) { cl.push(cur); cur = []; } });
  return cl.flatMap((c) => { const k = Math.ceil(c.length / 4), out: Wd[][] = []; let i = 0; for (let j = 0; j < k; j++) { const n = Math.ceil((c.length - i) / (k - j)); out.push(c.slice(i, i + n)); i += n; } return out; });
};
const Captions: React.FC<{t: number; words: Wd[]}> = ({t, words}) => {
  const chunks = React.useMemo(() => chunk(words), [words]);
  const i = chunks.findIndex((g, k) => (k === 0 || t >= g[0].start - 0.05) && (k === chunks.length - 1 || t < chunks[k + 1][0].start - 0.05));
  if (i < 0) return null;
  const g = chunks[i], end = g[g.length - 1].end, k = i === 0 ? 1 : eo(ramp(t, g[0].start - 0.05, 0.13)), len = g.map((w) => w.text).join(' ').length;
  if (t > end + 0.75) return null;
  return <div style={{position: 'absolute', top: 518, left: 0, width: 1080, display: 'flex', justifyContent: 'center'}}><div style={{background: '#0d1424ee', borderRadius: 24, padding: '4px 32px 10px', fontFamily: 'Cairo', fontWeight: 900, fontSize: len > 27 ? 52 : 62, lineHeight: 1.36, transform: `translateY(${(1 - k) * 16}px) scale(${0.94 + 0.06 * k})`, opacity: k, whiteSpace: 'pre'}}>{g.map((w, j) => <span key={j} style={{color: t >= w.start - 0.03 && (j === g.length - 1 || t < g[j + 1].start - 0.03) ? C.peach : t >= w.start || i === 0 ? C.paper : '#fff2df77'}}>{w.text}{j < g.length - 1 ? ' ' : ''}</span>)}</div></div>;
};

const FR = 200, FY = 300;
const Face: React.FC<{src: string | null}> = ({src}) => (
  <div style={{position: 'absolute', left: 540 - FR, top: FY - FR, width: 2 * FR, height: 2 * FR, borderRadius: '50%', overflow: 'hidden', background: '#222d45'}}>
    {src ? <OffthreadVideo muted src={staticFile(src)} style={{width: '100%', height: '100%', objectFit: 'cover'}} /> : null}
    <div style={{position: 'absolute', inset: 0, borderRadius: '50%', border: `6px solid ${C.paper}`}} />
  </div>
);

export const Board: React.FC<BoardProps> = (q) => {
  const frame = useCurrentFrame(), t = frame / 30, S = q.scene, beat = 60 / q.bpm;
  const m = q.match[Math.min(frame, q.match.length - 1)];            // the moment of the real match shown in this picture
  const at = (arr: number[][], x: number) => { const y = clamp((x - S.t0) * S.fps, 0, arr.length - 1.001), i = Math.floor(y), k = y - i; return arr[i].map((v, j) => v + (arr[i + 1][j] - v) * k); };
  const at1 = (arr: number[], x: number) => { const y = clamp((x - S.t0) * S.fps, 0, arr.length - 1.001), i = Math.floor(y); return arr[i] + (arr[i + 1] - arr[i]) * (y - i); };
  const who = (id?: string) => S.players.find((p) => p.id === id);
  const cam = q.cam[Math.min(frame, q.cam.length - 1)], hit = q.drop !== null && q.goal && t >= q.drop ? t - q.drop : -1, shake = hit >= 0 ? Math.exp(-hit * 7) : 0;
  const bar = (t % (beat * 4)) / (beat * 4), pulse = 1 + 0.01 * Math.exp(-bar * 9) + 0.03 * shake, P = makeProject(cam), b = at(S.ball, m), horizon = P(0, -6).y;
  const pos = (id?: string, x = m) => { const p = who(id); if (!p) return P(0, 0); const z = at(p.p, x); return P(z[0], z[1]); };
  const live = q.show.filter((s) => t >= s.from && t < s.to), of = (k: Show['k']) => live.filter((s) => s.k === k);
  const seg = (arr: number[][], a: number, z: number, n = 60, flat = false) => Array.from({length: n + 1}, (_, i) => { const e = at(arr, a + ((z - a) * i) / n); return P(e[0], e[1], flat ? 0 : (e[2] ?? 0) + 0.15); });
  const focus = of('focus'), D = Math.max(0, ...focus.map((s) => win(t, s.from, s.to) * (s.dim ?? 0.35)));
  const hi = (id: string) => Math.max(0, ...focus.map((s) => (s.ids?.includes(id) ? win(t, s.from, s.to) : 0)));
  const list = S.players.map((p) => { const [u, w] = at(p.p, m); return {p, u, w, phase: at1(p.d, m), speed: (at1(p.d, m + 0.08) - at1(p.d, m - 0.08)) / 0.16, k: P(u, w).k}; }).sort((x, y) => x.k - y.k);
  const act = (k: 'kick' | 'head', id: string) => Math.max(0, ...q.acts.filter((e) => e.k === k && e.who === id).map((e) => (k === 'kick' ? clamp(1 - Math.abs(m - e.m) / 0.18) : Math.max(0, 1 - Math.pow((m - e.m) / 0.28, 2)))));
  const bp = P(b[0], b[1], (b[2] ?? 0) + 0.15), bs = P(b[0], b[1]), br = Math.max(12, bp.k * 0.34), main = focus[0]?.ids?.[0], sp = main ? pos(main) : bs;
  const flash = hit >= 0 ? Math.exp(-hit * 9) : 0, cut = Math.max(0, ...q.cuts.map((c) => (t >= c && t < c + 0.2 ? 1 - ramp(t, c, 0.2) : 0)));
  const pop = (s: Show) => back(ramp(t, s.from, 0.3)), out = (s: Show) => 1 - ramp(t, s.to - 0.25, 0.25), tone = (s: Show, d: Tone) => TONE[s.tone ?? d].bg;
  const dist = (s: Show) => { const p = who(s.who)!; return Math.max(0, at1(p.d, Math.min(m, s.m1 ?? 1e9)) - at1(p.d, s.m0 ?? 0)); };
  const talking = q.words.some((w) => t >= w.start && t < w.end + 0.06);
  return (
    <AbsoluteFill style={{background: C.bg, fontFamily: 'Cairo', overflow: 'hidden'}}>
      <svg width={1080} height={1920} style={{position: 'absolute', inset: 0}}>
        <defs>
          <linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#0c1220" /><stop offset="1" stopColor="#22304c" /></linearGradient>
          <pattern id="crowd" width="38" height="30" patternUnits="userSpaceOnUse"><circle cx="8" cy="9" r="6" fill="#33435f" /><circle cx="27" cy="7" r="6" fill="#54303f" /><circle cx="18" cy="23" r="6" fill="#3a4b69" /><circle cx="36" cy="22" r="6" fill="#2f3f5b" /></pattern>
          <linearGradient id="shade" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#07130e" stopOpacity="0" /><stop offset="1" stopColor="#07130e" stopOpacity="0.8" /></linearGradient>
          <linearGradient id="top" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#0c1220" /><stop offset="0.7" stopColor="#0c1220" stopOpacity="0.9" /><stop offset="1" stopColor="#0c1220" stopOpacity="0" /></linearGradient>
          <radialGradient id="spot" gradientUnits="userSpaceOnUse" cx={sp.x} cy={sp.y - 60} r="620"><stop offset="0" stopColor="#fff" stopOpacity="0.16" /><stop offset="1" stopColor="#fff" stopOpacity="0" /></radialGradient>
        </defs>
        <g transform={`translate(540,1100) scale(${pulse.toFixed(4)}) translate(${(-540 + shake * 16 * Math.sin(t * 90)).toFixed(1)},${(-1100 + shake * 12 * Math.cos(t * 77)).toFixed(1)})`}>
          <rect x={-60} y={-60} width={1200} height={Math.max(0, horizon + 100)} fill="url(#sky)" />
          <g transform={`translate(${-cam[4] * 9 - 120},${horizon - 292})`} opacity={0.8}><rect width={1360} height={264} fill="url(#crowd)" /></g>
          <rect x={-60} y={horizon} width={1200} height={2100} fill="#1a6a43" />
          <Pitch P={P} />
          <path d={path([P(-45, -5.8), P(45, -5.8), P(45, -5.8, 1.15), P(-45, -5.8, 1.15)])} fill="#141c2f" />
          <path d={path([P(-45, -5.8, 1.02), P(45, -5.8, 1.02), P(45, -5.8, 1.15), P(-45, -5.8, 1.15)])} fill={C.peach} opacity={0.8} />
          <rect x={-60} y={horizon} width={1200} height={2100} fill="url(#spot)" opacity={clamp(D * 2.4)} />
          <Goal P={P} hit={hit} at={q.goalAt} />
          {of('space').map((s, i) => { const p = who(s.who)!, c = at(p.p, s.m0 ?? m), r = (s.r ?? 5) * eo(ramp(t, s.from, s.grow ?? 0.6)), z = Array.from({length: 72}, (_, j) => { const a = (j / 72) * Math.PI * 2; return P(c[0] + r * Math.cos(a), c[1] + r * Math.sin(a)); }); return <g key={i} opacity={out(s)}><path d={path(z)} fill={tone(s, 'mint')} opacity={0.28} /><path d={path(z)} fill="none" stroke={tone(s, 'mint')} strokeWidth={6} strokeDasharray="22 14" /></g>; })}
          {of('run').map((s, i) => { const p = who(s.who)!, e = Math.min(m, s.m1 ?? 1e9); if (e <= s.m0! + 0.02) return null; const z = seg(p.p, s.m0!, e, 70, true); return <g key={i} opacity={out(s)}><path d={path(z, false)} fill="none" stroke="#07130e" strokeWidth={24} strokeLinecap="round" opacity={0.35} /><path d={path(z, false)} fill="none" stroke={tone(s, 'peach')} strokeWidth={13} strokeLinecap="round" strokeLinejoin="round" /></g>; })}
          {of('ball').map((s, i) => { const e = Math.min(m, s.m1 ?? 1e9); if (e <= s.m0! + 0.02) return null; return <g key={i} opacity={out(s)}><path d={path(seg(S.ball, s.m0!, e, 40, true), false)} fill="none" stroke="#07130e" strokeWidth={8} opacity={0.28} strokeLinecap="round" /><path d={path(seg(S.ball, s.m0!, e, 50), false)} fill="none" stroke={C.paper} strokeWidth={10} strokeLinecap="round" strokeDasharray="3 18" /></g>; })}
          {of('ring').map((s, i) => { const p = pos(s.who); return <ellipse key={i} opacity={win(t, s.from, s.to)} cx={p.x} cy={p.y} rx={p.k * 1.2} ry={p.k * 0.72} fill={tone(s, 'peach')} fillOpacity={0.16} stroke={tone(s, 'peach')} strokeWidth={7} strokeDasharray={s.solid ? undefined : '30 14'} strokeDashoffset={-t * 46} />; })}
          {of('pull').map((s, i) => { const a = at(who(s.a)!.p, s.m0 ?? m), c = at(who(s.b)!.p, m), f = s.frac ?? 0.82; return <g key={i} opacity={out(s)}><Arrow pts={Array.from({length: 24}, (_, j) => { const k = (j / 23) * f; return P(a[0] + (c[0] - a[0]) * k, a[1] + (c[1] - a[1]) * k); })} k={eo(ramp(t, s.from + 0.2, 0.7))} color={tone(s, 'red')} width={11} dash="20 14" /></g>; })}
          {of('link').map((s, i) => { const a = pos(s.a), c = pos(s.b), k = eo(ramp(t, s.from, 0.45)); return <line key={i} x1={a.x} y1={a.y} x2={a.x + (c.x - a.x) * k} y2={a.y + (c.y - a.y) * k} stroke={tone(s, 'paper')} strokeWidth={8} opacity={out(s)} />; })}
          {of('arrow').map((s, i) => <g key={i} opacity={out(s)}><Arrow pts={seg(s.who === 'ball' ? S.ball : who(s.who)!.p, s.m0!, s.m1!, 30, true)} k={eo(ramp(t, s.from, s.grow ?? 0.5))} color={tone(s, s.who === 'ball' ? 'paper' : 'peach')} width={s.width ?? (s.who === 'ball' ? 13 : 16)} dash={s.dash ?? s.who === 'ball' ? '4 18' : undefined} /></g>)}
          <ellipse cx={bs.x} cy={bs.y} rx={br * 1.05} ry={br * 0.5} fill="#07130e" opacity={0.5} />
          {list.map(({p, u, w, phase, speed}) => <Player key={p.id} P={P} u={u} w={w} phase={phase} speed={speed} el={cam[3]} c={p.gk ? (p.team === 'att' ? q.kits.gkAtt : q.kits.gkDef) : q.kits[p.team]} n={p.n} dim={1 - D * (1 - clamp(hi(p.id)))} kick={act('kick', p.id)} jump={act('head', p.id) * 0.2} />)}
          <circle cx={bp.x} cy={bp.y} r={br} fill="#fffaf0" stroke={C.bg} strokeWidth={3.5} /><circle cx={bp.x} cy={bp.y} r={br * 0.36} fill={C.bg} />
          {of('label').map((s, i) => { const p = pos(s.who); return <Pill key={i} x={p.x + (s.dx ?? 0)} y={s.below ? p.y + p.k * 1.25 + (s.dy ?? 0) : p.y - p.k * 3.3 + (s.dy ?? 0)} text={s.text ?? who(s.who)!.name} tone={s.tone ?? 'peach'} size={s.size ?? 42} k={s.from <= 0.02 ? 1 : pop(s)} o={out(s)} />; })}
          {of('pill').map((s, i) => { const a = pos(s.a ?? s.who), c = s.b ? pos(s.b) : a; return <Pill key={i} x={(a.x + c.x) / 2 + (s.dx ?? 0)} y={(a.y + c.y) / 2 + (s.dy ?? 0)} text={s.text ?? ''} tone={s.tone ?? 'paper'} size={s.size ?? 62} k={pop(s)} o={out(s)} />; })}
        </g>
        <rect y={1360} width={1080} height={560} fill="url(#shade)" />
        <rect width={1080} height={760} fill="url(#top)" opacity={clamp((660 - horizon) / 160)} />
        {of('meter').map((s, i) => <g key={i} opacity={out(s)} transform="translate(0,72)"><Pill x={340} y={1340} text={`${Math.round(dist(s))} ${s.unit ?? 'metres'}`} size={60} k={pop(s)} /><Pill x={760} y={1340} text={`${Math.max(0, Math.min(m, s.m1 ?? 1e9) - s.m0!).toFixed(1)} sec`} tone="ink" size={60} k={back(ramp(t, s.from + 0.15, 0.3))} /></g>)}
        {of('speed').map((s, i) => { const p = who(s.who)!, v = ((at1(p.d, m + 0.25) - at1(p.d, m - 0.25)) / 0.5) * 3.6; return <g key={i} opacity={out(s)} transform="translate(0,72)"><Pill x={540} y={1340} text={`${v.toFixed(0)} km/h`} tone="ink" size={60} k={pop(s)} /></g>; })}
        {of('big').map((s, i) => <g key={i} opacity={out(s)} transform="translate(0,66)"><Pill x={540} y={1340} text={s.text ?? ''} tone={s.tone ?? 'paper'} size={s.size ?? 56} k={pop(s)} /></g>)}
        <rect width={1080} height={1920} fill={C.paper} opacity={flash * 0.55 + cut * 0.35} />
        <circle cx={540} cy={FY} r={FR + 15 + (talking ? 6 : 0.6) * Math.abs(Math.sin(t * 11))} fill="none" stroke={C.peach} strokeWidth={6} opacity={0.45} />
      </svg>
      <Face src={q.face} />
      <Captions t={t} words={q.words} />
      {q.score && <div style={{position: 'absolute', left: 60, top: 1500, display: 'flex', alignItems: 'center', gap: 16, fontWeight: 800, fontSize: 38, color: C.paper, background: '#0d1424ee', borderRadius: 16, padding: '4px 22px 4px 8px', transform: `scale(${hit >= 0 ? 1 + 0.18 * Math.exp(-hit * 5) : 1})`, transformOrigin: 'left center'}}><span style={{background: C.peach, color: C.bg, borderRadius: 11, padding: '0 14px'}}>{q.score.minute}</span><span>{hit >= 0 ? q.score.after : q.score.before}</span></div>}
      <div style={{position: 'absolute', left: 60, top: 1580, fontWeight: 600, fontSize: 24, color: C.paper, background: '#0d1424cc', borderRadius: 10, padding: '0 14px'}}>{q.credit}</div>
      {q.cta && t > q.cta.from && <div style={{position: 'absolute', top: 1400, width: 1080, display: 'flex', justifyContent: 'center', transform: `scale(${back(ramp(t, q.cta.from, 0.35))})`}}><div style={{background: C.paper, color: C.bg, borderRadius: 18, padding: '2px 32px 8px', fontWeight: 900, fontSize: 52, lineHeight: 1.35}}>{q.cta.text}</div></div>}
      {q.audio ? <Audio src={staticFile(q.audio)} /> : null}
    </AbsoluteFill>
  );
};
