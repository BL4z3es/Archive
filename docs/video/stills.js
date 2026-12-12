// usage: node stills.js t1 t2 ...   (seconds) -> shots/t_<t>.png ; or "scene" to shoot each scene end
const { chromium } = require('playwright');
const fs = require('fs');
(async () => {
  const tl = JSON.parse(fs.readFileSync(__dirname + '/timeline.json'));
  let times = process.argv.slice(2);
  if (times[0] === 'scenes') times = tl.scenes.map(s => (s.end - 0.5).toFixed(2));
  const b = await chromium.launch();
  const p = await b.newPage({ viewport: { width: 1920, height: 1080 }, deviceScaleFactor: 1 });
  const errs = [];
  p.on('pageerror', e => errs.push(String(e)));
  p.on('console', m => { if (m.type() === 'error') errs.push(m.text()); });
  await p.goto('file://' + __dirname + '/render.html');
  await p.evaluate(() => document.fonts.ready);
  fs.mkdirSync(__dirname + '/shots', { recursive: true });
  for (const t of times) {
    await p.evaluate(t => seek(t), parseFloat(t));
    await p.screenshot({ path: `${__dirname}/shots/t_${parseFloat(t).toFixed(1)}.png` });
  }
  if (errs.length) console.log('ERRORS', errs.join('\n'));
  await b.close();
  console.log('ok', times.join(' '));
})();
