const { chromium } = require('playwright'); const path = require('path');
const S = { board: [1200, 640], prof: [640, 640], top: [860, 560], ban: [1920, 400] };
(async () => { const b = await chromium.launch();
  for (const v of ['A', 'B', 'C']) for (const [p, [w, h]] of Object.entries(S)) {
    const pg = await b.newPage({ viewport: { width: w, height: h } });
    await pg.goto('file://' + path.join(__dirname, 'src', 'concept.html') + `?v=${v}&p=${p}`); await pg.evaluate(() => document.fonts.ready); await pg.waitForTimeout(150);
    await pg.screenshot({ path: path.join(__dirname, 'output', 'concept', `dz_${v}_${p}.png`) }); await pg.close(); }
  await b.close(); })();
