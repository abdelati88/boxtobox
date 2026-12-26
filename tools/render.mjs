// Renders one job. Usage: node tools/render.mjs <job folder>                 -> picture.mp4 (no sound)
//                         node tools/render.mjs <job folder> 10,250,400 [w]  -> stills/010.jpeg ... (w = width in pixels)
import {bundle} from '@remotion/bundler';
import {ensureBrowser, openBrowser, renderMedia, renderStill, selectComposition} from '@remotion/renderer';
import {execFileSync} from 'node:child_process';
import {createHash} from 'node:crypto';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

const root = path.resolve(import.meta.dirname, '..'), job = path.resolve(process.argv[2]), stills = process.argv[3], width = Number(process.argv[4] ?? 540);
const out = path.join(root, '.bundle'), stamp = path.join(out, 'stamp.txt');
const files = (d) => fs.readdirSync(d, {withFileTypes: true}).flatMap((f) => (f.isDirectory() ? files(path.join(d, f.name)) : [path.join(d, f.name)])).sort();
const hash = createHash('sha256');
for (const f of [...files(path.join(root, 'src')), ...files(path.join(root, 'public')), path.join(root, 'package.json')]) hash.update(f).update(fs.readFileSync(f));
const now = hash.digest('hex');
if (!fs.existsSync(stamp) || fs.readFileSync(stamp, 'utf8') !== now) {
  fs.rmSync(out, {recursive: true, force: true});
  await bundle({entryPoint: path.join(root, 'src/index.ts'), outDir: out, publicDir: path.join(root, 'public')});
  fs.writeFileSync(stamp, now);
}
const inputProps = JSON.parse(fs.readFileSync(path.join(job, 'props.json'), 'utf8'));
// His face and the photos are private or borrowed, so they are here only while the picture is drawn.
const mine = path.join(out, 'public', `job-${path.basename(job)}`), bring = (inputProps.photos ?? []).map((f) => [f, path.join(mine, f)]);
if (inputProps.face) bring.push([path.basename(inputProps.face), path.join(out, 'public', inputProps.face)]);
for (const [from, to] of bring) {
  fs.mkdirSync(path.dirname(to), {recursive: true});
  fs.copyFileSync(path.join(job, path.basename(from)), to);
}
// Always the official headless shell: a normal desktop Chrome drops frames into the video.
const own = process.env.B2B_BROWSER;
if (!own) await ensureBrowser();
const browserExecutable = own ?? null, open = () => openBrowser('chrome', {browserExecutable});
let puppeteerInstance = await open();
const common = {serveUrl: out, inputProps, browserExecutable}, composition = await selectComposition({...common, puppeteerInstance, id: 'Board'});
if (stills) {
  const dir = path.join(job, 'stills'), list = stills.split(',').map(Number);
  fs.rmSync(dir, {recursive: true, force: true});
  fs.mkdirSync(dir);
  let next = 0;
  const work = async () => { while (next < list.length) { const f = list[next++]; await renderStill({...common, puppeteerInstance, composition, frame: Math.min(f, composition.durationInFrames - 1), output: path.join(dir, `${String(f).padStart(4, '0')}.jpeg`), imageFormat: 'jpeg', jpegQuality: 88, scale: width / composition.width}); } };
  await Promise.all([work(), work()]);
} else {
  // Memory grows with every picture that has his face in it, so a long part is rendered in pieces, each with a fresh browser.
  const n = composition.durationInFrames, count = Math.max(1, Math.round(n / 750)), pieces = Array.from({length: count}, (_, i) => [Math.round((i * n) / count), Math.round(((i + 1) * n) / count) - 1]);
  const file = (i) => path.join(job, pieces.length > 1 ? `piece_${i}.mp4` : 'picture.mp4');
  let last = -1;
  for (const [i, frameRange] of pieces.entries()) {
    if (i) { await puppeteerInstance.close({silent: true}).catch(() => {}); puppeteerInstance = await open(); }
    await renderMedia({...common, puppeteerInstance, composition, frameRange, codec: 'h264', muted: true, imageFormat: 'jpeg', jpegQuality: 95, pixelFormat: 'yuv420p', colorSpace: 'bt709', videoBitrate: inputProps.wide ? '6500k' : '5000k', encodingMaxRate: inputProps.wide ? '11000k' : '9000k', encodingBufferSize: '16000k', gopSize: 30, scale: Number(process.env.B2B_SCALE ?? 1),
      offthreadVideoCacheSizeInBytes: 300 * 1024 * 1024, concurrency: Math.max(1, Math.min(6, Math.floor(os.cpus().length * 0.75))), outputLocation: file(i), onProgress: ({progress}) => { const p = Math.floor(((i + progress) / pieces.length) * 10); if (p > last) { last = p; console.log(`${p * 10}%`); } }});
  }
  if (pieces.length > 1) {
    const list = path.join(job, 'pieces.txt');
    fs.writeFileSync(list, pieces.map(([a, b], i) => `file '${file(i)}'\nduration ${((b - a + 1) / composition.fps).toFixed(6)}\n`).join(''));
    execFileSync('ffmpeg', ['-nostdin', '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', list, '-c', 'copy', path.join(job, 'picture.mp4')]);
    for (const f of [list, ...pieces.map((_, i) => file(i))]) fs.rmSync(f);
  }
}
await puppeteerInstance.close({silent: true}).catch(() => {});
for (const [, to] of bring) fs.rmSync(path.dirname(to), {recursive: true, force: true});
process.exit(0);
