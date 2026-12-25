// Renders one job. Usage: node tools/render.mjs <job folder>                 -> picture.mp4 (no sound)
//                         node tools/render.mjs <job folder> 10,250,400 [w]  -> stills/010.jpeg ... (w = width in pixels)
import {bundle} from '@remotion/bundler';
import {ensureBrowser, openBrowser, renderMedia, renderStill, selectComposition} from '@remotion/renderer';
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
if (inputProps.face) {
  const to = path.join(out, 'public', inputProps.face);
  fs.mkdirSync(path.dirname(to), {recursive: true});
  fs.copyFileSync(path.join(job, 'face.mp4'), to);
}
// Always the official headless shell: a normal desktop Chrome drops frames into the video.
const own = process.env.B2B_BROWSER;
if (!own) await ensureBrowser();
const browserExecutable = own ?? null, puppeteerInstance = await openBrowser('chrome', {browserExecutable});
const common = {serveUrl: out, inputProps, puppeteerInstance, browserExecutable};
const composition = await selectComposition({...common, id: 'Board'});
if (stills) {
  const dir = path.join(job, 'stills'), list = stills.split(',').map(Number);
  fs.rmSync(dir, {recursive: true, force: true});
  fs.mkdirSync(dir);
  let next = 0;
  const work = async () => { while (next < list.length) { const f = list[next++]; await renderStill({...common, composition, frame: Math.min(f, composition.durationInFrames - 1), output: path.join(dir, `${String(f).padStart(4, '0')}.jpeg`), imageFormat: 'jpeg', jpegQuality: 88, scale: width / 1080}); } };
  await Promise.all([work(), work()]);
} else {
  let last = -1;
  await renderMedia({...common, composition, codec: 'h264', muted: true, imageFormat: 'jpeg', jpegQuality: 95, pixelFormat: 'yuv420p', colorSpace: 'bt709', videoBitrate: '5000k', encodingMaxRate: '9000k', encodingBufferSize: '16000k', gopSize: 30,
    concurrency: Math.max(1, Math.min(6, Math.floor(os.cpus().length * 0.75))), outputLocation: path.join(job, 'picture.mp4'), onProgress: ({progress}) => { const p = Math.floor(progress * 10); if (p > last) { last = p; console.log(`${p * 10}%`); } }});
}
await puppeteerInstance.close({silent: true}).catch(() => {});
if (inputProps.face) fs.rmSync(path.dirname(path.join(out, 'public', inputProps.face)), {recursive: true, force: true});
process.exit(0);
