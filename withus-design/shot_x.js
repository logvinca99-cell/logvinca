const { chromium } = require('playwright'); const path = require('path');
(async () => { const b = await chromium.launch(); const p = await b.newPage({ viewport: { width: 1000, height: 800 } });
  for (const n of ['news', 'parcel', 'metro', 'manual']) { await p.goto('file://' + path.join(__dirname, 'src/x', n + '.html')); await p.waitForSelector('body[data-done]'); await p.waitForTimeout(250);
    await p.screenshot({ path: path.join(__dirname, 'output', `withus_idea_${n}.png`), fullPage: true }); }
  await b.close(); })();
