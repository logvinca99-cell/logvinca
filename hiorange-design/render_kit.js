// 하이오렌지 스토어 꾸미기 16장 + 워터마크: node render_kit.js
const { chromium } = require('playwright'); const path = require('path'); const fs = require('fs');
const OUT = path.join(__dirname, 'output', 'store'); fs.mkdirSync(OUT, { recursive: true });
const J = [['profile', '01_profile_1300x1300', 2], ['logo_m', '02_logo_mobile_600x80', 1, 1], ['logo_pc', '02_logo_pc_260x80', 1, 1],
  ['p1_pc', '03_promo1_pc_1920x400', 1], ['p1_m', '03_promo1_mobile_750x600', 1], ['p2_pc', '04_promo2_pc_1920x400', 1], ['p2_m', '04_promo2_mobile_750x600', 1],
  ['p3_pc', '05_promo3_pc_1920x400', 1], ['p3_m', '05_promo3_mobile_750x600', 1], ['fb_pc', '06_free_banner_pc_1280x200', 1], ['fb_m', '06_free_banner_mobile_750x240', 1],
  ['ev_thumb', '07_event_thumb_popup_1200x675', 1], ['ev_m', '08_event_main_mobile_750x1200', 1], ['ev_pc', '08_event_main_pc_2880x960', 2],
  ['p4_pc', '09_promo4_reviewking_pc_1920x400', 1], ['p4_m', '09_promo4_reviewking_mobile_750x600', 1], ['wm', '../hiorange_watermark', 1, 1]];
(async () => { const b = await chromium.launch();
  for (const [id, name, dsf, tr] of J) { const p = await b.newPage({ viewport: { width: 2000, height: 1300 }, deviceScaleFactor: dsf });
    await p.goto('file://' + path.join(__dirname, 'src/kit.html') + '?id=' + id); await p.waitForSelector('body[data-done]'); await p.waitForTimeout(150);
    const f = path.join(OUT, name + '.png'); await (await p.$('#r > *')).screenshot({ path: f, omitBackground: !!tr }); await p.close();
    console.log(name, Math.round(fs.statSync(f).size / 1024) + 'KB'); }
  await b.close(); })();
