const { chromium } = require('playwright'); const fs = require('fs'); const path = require('path');
const OUT = path.join(__dirname, 'output', 'concept5'); fs.mkdirSync(OUT, { recursive: true });
(async () => { const b = await chromium.launch();
  for (const k of ['A','B','C','D']) for (const [s,w,h] of [['pc',1920,400],['m',750,600]]) {
    const src = path.join(__dirname,'src',`.tmp_c5${k}${s}.html`); fs.writeFileSync(src, fs.readFileSync(path.join(__dirname,'src',`c5_${k}.html`),'utf8').split('__SIZE__').join(s));
    const p = await b.newPage({viewport:{width:w,height:h}}); await p.goto('file://'+src); await p.evaluate(()=>document.fonts.ready); await p.waitForTimeout(120);
    await p.screenshot({path:path.join(OUT,`c5_${k}_${s}.png`)}); await p.close(); fs.unlinkSync(src); }
  await b.close(); })();
