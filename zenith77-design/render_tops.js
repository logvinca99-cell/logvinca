// 제니스77 상단 시안 A~F: node render_tops.js
const { chromium } = require('playwright'); const path = require('path');
(async () => { const b = await chromium.launch(); const p = await b.newPage({ viewport: { width: 1000, height: 600 } });
  for (const v of 'ABCDEF') { await p.goto('file://' + path.join(__dirname, 'src/tops.html') + '?v=' + v); await p.waitForSelector('body[data-done]'); await p.waitForTimeout(250);
    await (await p.$('section')).screenshot({ path: path.join(__dirname, 'output', `zenith77_top_${v}.png`) }); }
  await b.close(); })();
