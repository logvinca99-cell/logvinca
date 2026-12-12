// 미스터오렌지(국내): node render.js [job...]  848px 설계 → 가로 1000px, 장당 2000px 이하
const { chromium } = require('playwright'); const { execFileSync } = require('child_process');
const fs = require('fs'); const path = require('path');
const OUT = path.join(__dirname, 'output'); const SCALE = 1000 / 848;
const jobs = [{ file: 'top.html', out: 'mrorange_kr_top' }, { file: 'bottom.html', out: 'mrorange_kr_bottom' }].filter(j => process.argv.length < 3 || process.argv.slice(2).includes(j.file.replace('.html','')));
(async () => { const b = await chromium.launch();
  for (const j of jobs) {
    const p = await b.newPage({ viewport: { width: 848, height: 400 }, deviceScaleFactor: SCALE });
    await p.goto('file://' + path.join(__dirname, 'src', j.file)); await p.waitForSelector('body[data-done]'); await p.waitForTimeout(200);
    const { total, cuts } = await p.evaluate(() => ({ total: document.documentElement.scrollHeight,
      cuts: [...document.querySelectorAll('[data-cut]')].map(e => e.getBoundingClientRect().top + scrollY) }));
    await p.setViewportSize({ width: 848, height: Math.ceil(total) });
    const maxCss = 2000 / SCALE, parts = []; let s = 0;
    while (total - s > maxCss) { const ok = cuts.filter(c => c > s + 300 && c - s <= maxCss); const e = ok.length ? ok[ok.length - 1] : s + maxCss; parts.push([s, e]); s = e; }
    parts.push([s, total]);
    for (const f of fs.readdirSync(OUT)) if (new RegExp(`^${j.out}(_\\d+)?\\.png$`).test(f)) fs.unlinkSync(path.join(OUT, f));
    for (let i = 0; i < parts.length; i++) {
      const px = v => Math.round(v * SCALE) / SCALE; const a = px(parts[i][0]), e = px(parts[i][1]);
      const f = path.join(OUT, parts.length === 1 ? `${j.out}.png` : `${j.out}_${String(i + 1).padStart(2, '0')}.png`);
      await p.screenshot({ path: f, clip: { x: 0, y: a, width: 848, height: e - a } });
      try { execFileSync('pngquant', ['--quality=80-95', '--speed', '1', '--force', '--ext', '.png', f]); } catch (x) { try { execFileSync('python3', ['-c', 'import sys;from PIL import Image;im=Image.open(sys.argv[1]).convert("RGB");im.quantize(256,method=2,dither=0).save(sys.argv[1],optimize=True)', f]); } catch (y) {} }
      console.log(path.basename(f), Math.round(fs.statSync(f).size / 1024) + 'KB');
    }
    await p.close();
  }
  await b.close(); })();
