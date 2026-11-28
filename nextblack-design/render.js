const { chromium } = require('playwright');
const path = require('path');
const { execFileSync } = require('child_process');
const jobs = [
  ['top_a.html', 'nextblack_top_A', 860, 470, 1000/860],
  ['top_b.html', 'nextblack_top_B', 860, 430, 1000/860],
  ['profile.html', 'nextblack_profile_1300', 1000, 1000, 1.3],
  ['guide.html', 'nextblack_brand_guide', 1400, 0, 1],
];
(async () => {
  const b = await chromium.launch();
  for (const [f, out, w, h, sc] of jobs) {
    const p = await b.newPage({ viewport: { width: w, height: h || 800 }, deviceScaleFactor: sc });
    await p.goto('file://' + path.join(__dirname, 'src', f)); await p.evaluate(() => document.fonts.ready); await p.waitForTimeout(100);
    await p.screenshot({ path: `output/${out}.png`, fullPage: !h }); await p.close(); console.log(out);
  }
  const p = await b.newPage({ viewport: { width: 300, height: 100 }, deviceScaleFactor: 2 });
  await p.goto('file://' + path.join(__dirname, 'src', 'wm.html')); await p.evaluate(() => document.fonts.ready);
  await p.locator('#w').screenshot({ path: 'output/nextblack_wm_corner_left.png', omitBackground: true });
  await b.close();
})();
