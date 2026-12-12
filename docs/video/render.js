// node render.js <workers> [fps] [scale]  -> out/chunk_<i>.mp4, then concat list
const { chromium } = require('playwright');
const { spawn } = require('child_process');
const fs = require('fs');
const W = parseInt(process.argv[2] || '4'), FPS = parseInt(process.argv[3] || '30');
const tl = JSON.parse(fs.readFileSync(__dirname + '/timeline.json'));
const N = Math.ceil(tl.total * FPS);
fs.mkdirSync(__dirname + '/out', { recursive: true });
async function worker(i, browser) {
  const a = Math.floor(N * i / W), b = Math.floor(N * (i + 1) / W);
  const page = await browser.newPage({ viewport: { width: 1920, height: 1080 }, deviceScaleFactor: 1 });
  await page.goto('file://' + __dirname + '/render.html');
  await page.evaluate(() => document.fonts.ready);
  const ff = spawn('ffmpeg', ['-y', '-loglevel', 'error', '-f', 'image2pipe', '-framerate', String(FPS), '-c:v', 'png', '-i', '-',
    '-c:v', 'libx264', '-preset', 'medium', '-crf', '17', '-pix_fmt', 'yuv420p', '-tune', 'animation', '-r', String(FPS), `${__dirname}/out/chunk_${i}.mp4`], { stdio: ['pipe', 'inherit', 'inherit'] });
  const t0 = Date.now();
  for (let f = a; f < b; f++) {
    await page.evaluate(t => seek(t), f / FPS);
    const buf = await page.screenshot({ type: 'png' });
    if (!ff.stdin.write(buf)) await new Promise(r => ff.stdin.once('drain', r));
    if ((f - a) % 600 === 0) console.log(`w${i} ${f - a}/${b - a} ${((Date.now() - t0) / 1000).toFixed(0)}s`);
  }
  ff.stdin.end();
  await new Promise(r => ff.on('close', r));
  await page.close();
}
(async () => {
  const browser = await chromium.launch();
  await Promise.all([...Array(W).keys()].map(i => worker(i, browser)));
  await browser.close();
  fs.writeFileSync(__dirname + '/out/list.txt', [...Array(W).keys()].map(i => `file 'chunk_${i}.mp4'`).join('\n') + '\n');
  console.log('frames', N);
})();
