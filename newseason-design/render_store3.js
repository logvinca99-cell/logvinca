// 뉴시즌 3차(타이포 포스터) 스토어 꾸미기: node render_store3.js
const { chromium } = require('playwright'); const { execFileSync } = require('child_process');
const fs = require('fs'); const path = require('path');
const OUT = path.join(__dirname, 'output', 'store3'); fs.mkdirSync(OUT, { recursive: true });
const J = (k, s, out, w, h, sc = 1, tr = false, el = null) => ({ k, s, out, w, h, sc, tr, el });
const jobs = [
  J('profile', 'm', '01_profile_1300x1300', 1000, 1000, 1.3),
  J('logo', 'pc', '02_logo_pc_260x80', 260, 80, 1, true), J('logo', 'm', '02_logo_mobile_600x80', 600, 80, 1, true),
  J('promo1', 'pc', '03_promo1_pc_1920x400', 1920, 400), J('promo1', 'm', '03_promo1_mobile_750x600', 750, 600),
  J('promo2', 'pc', '04_promo2_pc_1920x400', 1920, 400), J('promo2', 'm', '04_promo2_mobile_750x600', 750, 600),
  J('promo3', 'pc', '05_promo3_pc_1920x400', 1920, 400), J('promo3', 'm', '05_promo3_mobile_750x600', 750, 600),
  J('free', 'pc', '06_free_banner_pc_1280x200', 1280, 200), J('free', 'm', '06_free_banner_mobile_750x240', 750, 240),
  J('thumb', 'pc', '07_event_thumb_popup_1200x675', 1200, 675),
  J('main', 'm', '08_event_main_mobile_750x1200', 750, 1200), J('main', 'pc', '08_event_main_pc_2880x960', 1440, 480, 2),
  J('promo4', 'pc', '09_promo4_reviewking_pc_1920x400', 1920, 400), J('promo4', 'm', '09_promo4_reviewking_mobile_750x600', 750, 600),
  J('wm', 'pc', '../newseason3_watermark', 700, 200, 1, true, '#w'),
];
(async () => {
  const only = process.argv.slice(2); const b = await chromium.launch();
  const tpl = fs.readFileSync(path.join(__dirname, 'src', 's5.html'), 'utf8');
  for (const j of jobs) {
    if (only.length && !only.some(o => j.out.includes(o))) continue;
    const src = path.join(__dirname, 'src', `.tmp_${path.basename(j.out)}.html`);
    fs.writeFileSync(src, tpl.split('__KIND__').join(j.k).split('__SIZE__').join(j.s).split('__W__').join(j.w).split('__H__').join(j.h));
    const p = await b.newPage({ viewport: { width: j.w, height: j.h }, deviceScaleFactor: j.sc });
    await p.goto('file://' + src); await p.evaluate(() => document.fonts.ready); await p.waitForTimeout(250);
    const f = path.join(OUT, j.out + '.png');
    if (j.el) await p.locator(j.el).screenshot({ path: f, omitBackground: true });
    else await p.screenshot({ path: f, clip: { x: 0, y: 0, width: j.w, height: j.h }, omitBackground: j.tr });
    await p.close(); fs.unlinkSync(src);
    try { execFileSync('pngquant', ['--quality=80-95', '--speed', '1', '--force', '--ext', '.png', f]); } catch (e) {}
    console.log(path.basename(j.out), Math.round(fs.statSync(f).size / 1024) + 'KB');
  }
  await b.close();
})();
