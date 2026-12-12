// node stills.js t1 t2 ...  -> shots/t<time>.png (1080x1350); also logs page errors
const { chromium } = require('playwright');
const fs = require('fs');
(async () => {
  const times = process.argv.slice(2).map(Number);
  fs.mkdirSync(__dirname + '/shots', { recursive: true });
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1080, height: 1350 }, deviceScaleFactor: 1 });
  page.on('pageerror', e => console.log('PAGEERROR', e.message));
  page.on('console', m => { if (m.type() === 'error') console.log('CONSOLE', m.text()); });
  await page.goto('file://' + __dirname + '/index.html');
  await page.evaluate(() => document.fonts.ready);
  for (const t of times) {
    await page.evaluate(x => seek(x), t);
    await page.screenshot({ path: `${__dirname}/shots/t${String(t).padStart(5, '0')}.png` });
  }
  await browser.close();
  console.log('shots', times.length);
})();
