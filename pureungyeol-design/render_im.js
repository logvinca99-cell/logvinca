// BLUE88 상단·하단: node render_page.js  (가로 1000px, 장당 2000px 이하로 자동 분할)
const { chromium } = require('playwright'); const { execFileSync } = require('child_process');
const fs = require('fs'); const path = require('path');
const OUT = path.join(__dirname, 'output'); const SCALE = 1000 / 860, MAX = 2000;
const jobs = [{ file: 'im_top.html', out: 'pureungyeol_im_top' }, { file: 'im_bottom.html', out: 'pureungyeol_im_bottom' }];
(async () => { const b = await chromium.launch();
  for (const j of jobs) {
    const p = await b.newPage({ viewport: { width: 860, height: 400 }, deviceScaleFactor: SCALE });
    await p.goto('file://' + path.join(__dirname, 'src', j.file)); await p.evaluate(() => document.fonts.ready); await p.waitForTimeout(200);
    const { total, cuts } = await p.evaluate(() => {
      const cuts = []; const els = [...document.querySelectorAll('body > .sec, .sec > .row, body > .bar')];
      for (const el of els) { const r = el.getBoundingClientRect(); cuts.push(r.top + window.scrollY - 1); }
      return { total: document.documentElement.scrollHeight, cuts: [...new Set(cuts)].sort((a, b) => a - b) };
    });
    await p.setViewportSize({ width: 860, height: Math.ceil(total) });
    const maxCss = MAX / SCALE, parts = []; let s = 0;
    while (total - s > maxCss) { const ok = cuts.filter(c => c > s + 300 && c - s <= maxCss); const e = ok.length ? ok[ok.length - 1] : s + maxCss; parts.push([s, e]); s = e; }
    parts.push([s, total]);
    for (const f of fs.readdirSync(OUT)) if (new RegExp(`^${j.out}(_\\d+)?\\.png$`).test(f)) fs.unlinkSync(path.join(OUT, f));
    for (let i = 0; i < parts.length; i++) {
      const px = v => Math.floor(v * SCALE) / SCALE; const a = px(parts[i][0]), e = px(parts[i][1]);
      const f = path.join(OUT, parts.length === 1 ? `${j.out}.png` : `${j.out}_${String(i + 1).padStart(2, '0')}.png`);
      await p.screenshot({ path: f, clip: { x: 0, y: a, width: 860, height: e - a } });
      try { execFileSync('pngquant', ['--quality=80-95', '--speed', '1', '--force', '--ext', '.png', f]); } catch (x) {}
      console.log(path.basename(f), Math.round(fs.statSync(f).size / 1024) + 'KB');
    }
    await p.close();
  }
  await b.close(); })();
