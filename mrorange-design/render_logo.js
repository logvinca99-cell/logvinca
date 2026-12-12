// 썸네일용 로고 (투명 PNG): node render_logo.js
const { chromium } = require('playwright'); const path = require('path');
(async () => { const b = await chromium.launch(); const p = await b.newPage({ viewport: { width: 900, height: 600 }, deviceScaleFactor: 2 });
  for (const v of ['A', 'B', 'C', 'D']) { await p.goto('file://' + path.join(__dirname, 'src/logo.html') + '?v=' + v); await p.waitForSelector('body[data-done]'); await p.waitForTimeout(150);
    await (await p.$('.w')).screenshot({ path: path.join(__dirname, 'output', `mrorange_thumb_logo_${v}.png`), omitBackground: true }); }
  await b.close(); })();
