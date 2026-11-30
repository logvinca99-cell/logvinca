// DAWZONE 다우존: node render_storeB.js
const { chromium } = require('playwright'); const { execFileSync } = require('child_process');
const fs = require('fs'); const path = require('path');
const OUT = path.join(__dirname, 'output', 'store'); fs.mkdirSync(OUT, { recursive: true });
const J = (file, out, w, h, sc, vars = {}, transparent = false, el = null) => ({ file, out, w, h, sc, vars, transparent, el });
const jobs = [
  J('sw_profile.html', '01_profile_1300x1300', 1000, 1000, 1.3),
  J('sw_logo.html', '02_logo_pc_260x80', 260, 80, 1, { __W__: 260, __F__: 26, __G__: 8, __C__: 54 }, true),
  J('sw_logo.html', '02_logo_mobile_600x80', 600, 80, 1, { __W__: 600, __F__: 44, __G__: 14, __C__: 70 }, true),
  J('sw_promo1.html', '03_promo1_pc_1920x400', 1920, 400, 1, { __SIZE__: 'pc', __K__: 1 }),
  J('sw_promo1.html', '03_promo1_mobile_750x600', 750, 600, 1, { __SIZE__: 'm', __K__: .8 }),
  J('sw_promo2.html', '04_promo2_pc_1920x400', 1920, 400, 1, { __SIZE__: 'pc', __K__: 1 }),
  J('sw_promo2.html', '04_promo2_mobile_750x600', 750, 600, 1, { __SIZE__: 'm', __K__: .8 }),
  J('sw_promo3.html', '05_promo3_pc_1920x400', 1920, 400, 1, { __SIZE__: 'pc', __K__: 1 }),
  J('sw_promo3.html', '05_promo3_mobile_750x600', 750, 600, 1, { __SIZE__: 'm', __K__: .8 }),
  J('sw_free.html', '06_free_banner_pc_1280x200', 1280, 200, 1, { __SIZE__: 'pc', __K__: 1 }),
  J('sw_free.html', '06_free_banner_mobile_750x240', 750, 240, 1, { __SIZE__: 'm', __K__: .8 }),
  J('sw_thumb.html', '07_event_thumb_popup_1200x675', 1200, 675, 1),
  J('sw_main.html', '08_event_main_mobile_750x1200', 750, 1200, 1, { __SIZE__: 'm', __K__: .55 }),
  J('sw_main.html', '08_event_main_pc_2880x960', 1440, 480, 2, { __SIZE__: 'pc', __K__: 1 }),
  J('sw_promo4.html', '09_promo4_reviewking_pc_1920x400', 1920, 400, 1, { __SIZE__: 'pc', __K__: 1 }),
  J('sw_promo4.html', '09_promo4_reviewking_mobile_750x600', 750, 600, 1, { __SIZE__: 'm', __K__: .8 }),
  J('dw_top.html', '../dawzone_top', 860, 400, 1000 / 860),
  J('sw_wm.html', '../dawzone_watermark', 700, 200, 1, {}, true, '#w'),
];
(async () => {
  const only = process.argv.slice(2); const b = await chromium.launch();
  for (const j of jobs) {
    if (only.length && !only.some(o => j.out.includes(o))) continue;
    let src = path.join(__dirname, 'src', j.file);
    if (Object.keys(j.vars).length) { let h = fs.readFileSync(src, 'utf8'); for (const [k, v] of Object.entries(j.vars)) h = h.split(k).join(String(v)); src = path.join(__dirname, 'src', `.tmp_${path.basename(j.out)}.html`); fs.writeFileSync(src, h); }
    const p = await b.newPage({ viewport: { width: j.w, height: j.h }, deviceScaleFactor: j.sc });
    await p.goto('file://' + src); await p.evaluate(() => document.fonts.ready); await p.waitForTimeout(150);
    const f = path.join(OUT, j.out + '.png');
    if (j.el) await p.locator(j.el).screenshot({ path: f, omitBackground: true });
    else await p.screenshot({ path: f, clip: { x: 0, y: 0, width: j.w, height: j.h }, omitBackground: j.transparent });
    await p.close(); if (src.includes('.tmp_')) fs.unlinkSync(src);
    try { execFileSync('pngquant', ['--quality=80-95', '--speed', '1', '--force', '--ext', '.png', f]); } catch (e) {}
    console.log(j.out, Math.round(fs.statSync(f).size / 1024) + 'KB');
  }
  await b.close();
})();
