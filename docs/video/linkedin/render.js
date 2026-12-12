// node render.js <workers> [fps]  -> out/chunk_<i>.mp4 and out/list.txt (1080x1350)
const { chromium } = require('playwright');
const { spawn } = require('child_process');
const fs = require('fs');
const W = parseInt(process.argv[2] || '4'), FPS = parseInt(process.argv[3] || '30');
fs.mkdirSync(__dirname + '/out', { recursive: true });
async function worker(i, browser, N) {
  const a = Math.floor(N * i / W), b = Math.floor(N * (i + 1) / W);
  const page = await browser.newPage({ viewport: { width: 1080, height: 1350 }, deviceScaleFactor: 1 });
  await page.goto('file://' + __dirname + '/index.html');
  await page.evaluate(() => document.fonts.ready);
  const ff = spawn('ffmpeg', ['-y', '-loglevel', 'error', '-f', 'image2pipe', '-framerate', String(FPS), '-c:v', 'png', '-i', '-',
    '-c:v', 'libx264', '-preset', 'medium', '-crf', '16', '-pix_fmt', 'yuv420p', '-tune', 'animation', '-r', String(FPS),
    `${__dirname}/out/chunk_${i}.mp4`], { stdio: ['pipe', 'inherit', 'inherit'] });
  for (let f = a; f < b; f++) {
    await page.evaluate(t => seek(t), f / FPS);
    const buf = await page.screenshot({ type: 'png' });
    if (!ff.stdin.write(buf)) await new Promise(r => ff.stdin.once('drain', r));
  }
  ff.stdin.end();
  await new Promise(r => ff.on('close', r));
  await page.close();
}
(async () => {
  const browser = await chromium.launch();
  const probe = await browser.newPage();
  await probe.goto('file://' + __dirname + '/index.html');
  const total = await probe.evaluate(() => TL.total);
  await probe.close();
  const N = Math.round(total * FPS);
  await Promise.all([...Array(W).keys()].map(i => worker(i, browser, N)));
  await browser.close();
  fs.writeFileSync(__dirname + '/out/list.txt', [...Array(W).keys()].map(i => `file 'chunk_${i}.mp4'`).join('\n') + '\n');
  console.log('frames', N);
})();
