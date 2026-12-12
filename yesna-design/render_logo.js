// 와이에스나 썸네일 로고 (투명 PNG) + 이중선 썸네일 미리보기: node render_logo.js
const { chromium } = require('playwright'); const path = require('path');
const W = { A: 330, B: 400, C: 330, D: 200 };
(async () => { const b = await chromium.launch(); const p = await b.newPage({ viewport: { width: 900, height: 600 }, deviceScaleFactor: 2 });
  for (const v of Object.keys(W)) { await p.goto('file://' + path.join(__dirname, 'src/logo.html') + '?v=' + v); await p.waitForSelector('body[data-done]'); await p.waitForTimeout(150);
    await (await p.$('.w')).screenshot({ path: path.join(__dirname, 'output', `ysna_thumb_logo_${v}.png`), omitBackground: true }); }
  const t = await b.newPage({ viewport: { width: 1000, height: 1000 } });
  for (const v of Object.keys(W)) { await t.goto('file://' + path.join(__dirname, 'src/thumb.html') + `?v=${v}&w=${W[v]}`); await t.waitForSelector('body[data-done]');
    await t.screenshot({ path: path.join(__dirname, 'output', `ysna_thumb_preview_${v}.png`) }); }
  await b.close(); })();
