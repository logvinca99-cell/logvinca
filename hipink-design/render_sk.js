const { chromium } = require('playwright'); const { execFileSync } = require('child_process'); const fs = require('fs'); const path = require('path');
const OUT = path.join(__dirname, 'output', 'store'); fs.mkdirSync(OUT, { recursive: true });
const J = (k, s, out, w, h, sc = 1) => ({ k, s, out, w, h, sc });
const jobs = [J('profile','m','01_profile_1300x1300',1000,1000,1.3),J('logo','pc','02_logo_pc_260x80',260,80),J('logo','m','02_logo_mobile_600x80',600,80),J('promo1','pc','03_promo1_pc_1920x400',1920,400),J('promo1','m','03_promo1_mobile_750x600',750,600),
 J('promo2','pc','04_promo2_pc_1920x400',1920,400),J('promo2','m','04_promo2_mobile_750x600',750,600),
 J('promo3','pc','05_promo3_pc_1920x400',1920,400),J('promo3','m','05_promo3_mobile_750x600',750,600),
 J('free','pc','06_free_banner_pc_1280x200',1280,200),J('free','m','06_free_banner_mobile_750x240',750,240),
 J('thumb','pc','07_event_thumb_popup_1200x675',1200,675),
 J('main','m','08_event_main_mobile_750x1200',750,1200),J('main','pc','08_event_main_pc_2880x960',1440,480,2),
 J('promo4','pc','09_promo4_reviewking_pc_1920x400',1920,400),J('promo4','m','09_promo4_reviewking_mobile_750x600',750,600),J('wm','pc','../hipink_watermark',700,200)];
(async () => { const only = process.argv.slice(2); const b = await chromium.launch();
 for (const j of jobs) { if (only.length && !only.some(o => j.out.includes(o))) continue;
  const p = await b.newPage({ viewport: { width: j.w, height: j.h }, deviceScaleFactor: j.sc });
  p.on('pageerror', e => console.log(j.out, e.message));
  await p.goto('file://' + path.join(__dirname, 'src', 'sk.html') + `?k=${j.k}&s=${j.s}&w=${j.w}&h=${j.h}`); await p.waitForSelector('body[data-done]'); await p.waitForTimeout(150);
  const f = path.join(OUT, j.out + '.png'); if (j.k==='wm') await p.locator('#w').screenshot({ path: f, omitBackground: true }); else await p.screenshot({ path: f, omitBackground: j.k==='logo' }); await p.close();
  try { execFileSync('pngquant', ['--quality=80-95', '--speed', '1', '--force', '--ext', '.png', f]); } catch (e) {}
  console.log(j.out, Math.round(fs.statSync(f).size / 1024) + 'KB'); }
 await b.close(); })();
