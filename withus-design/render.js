// 위드어스 하단: node render.js  (가로 1000px, 장당 2000px 이하로 섹션 단위 분할)
const { chromium } = require('playwright'); const { execFileSync } = require('child_process');
const fs = require('fs'); const path = require('path');
const OUT = path.join(__dirname, 'output'), MAX = 2000;
const jobs = process.argv[2] ? [{ file: process.argv[2], out: process.argv[3] }] : [{ file: 'real_top.html', out: 'withus_real_top' }, { file: 'real_bottom.html', out: 'withus_real_bottom' }];
(async () => { const b = await chromium.launch();
  for (const j of jobs) {
    const p = await b.newPage({ viewport: { width: 1000, height: 400 } });
    await p.goto('file://' + path.join(__dirname, 'src', j.file)); await p.waitForSelector('body[data-done]'); await p.waitForTimeout(300);
    const { total, cuts } = await p.evaluate(() => ({ total: document.documentElement.scrollHeight,
      cuts: [...document.querySelectorAll('body > section')].map(e => Math.round(e.getBoundingClientRect().top + scrollY)) }));
    await p.setViewportSize({ width: 1000, height: total });
    const parts = []; let s = 0;
    while (total - s > MAX) { const ok = cuts.filter(c => c > s + 300 && c - s <= MAX); const e = ok.length ? ok[ok.length - 1] : s + MAX; parts.push([s, e]); s = e; }
    parts.push([s, total]);
    for (const f of fs.readdirSync(OUT)) if (new RegExp(`^${j.out}(_\\d+)?\\.png$`).test(f)) fs.unlinkSync(path.join(OUT, f));
    for (let i = 0; i < parts.length; i++) {
      const f = path.join(OUT, parts.length === 1 ? `${j.out}.png` : `${j.out}_${String(i + 1).padStart(2, '0')}.png`);
      await p.screenshot({ path: f, clip: { x: 0, y: parts[i][0], width: 1000, height: parts[i][1] - parts[i][0] } });
      if (fs.statSync(f).size > 1500000) try { execFileSync('pngquant', ['--quality=80-95', '--force', '--ext', '.png', f]); }
      catch (x) { execFileSync('python3', ['-c', `from PIL import Image;i=Image.open('${f}').convert('RGB');i.quantize(256,method=2).save('${f}',optimize=True)`]); }
      console.log(path.basename(f), parts[i][1] - parts[i][0] + 'px', Math.round(fs.statSync(f).size / 1024) + 'KB');
    }
    await p.close();
  }
  await b.close(); })();
