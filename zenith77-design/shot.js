const { chromium } = require('playwright'); const path = require('path');
(async () => { const b = await chromium.launch(); const p = await b.newPage({ viewport: { width: 1000, height: 600 } });
  await p.goto('file://' + path.join(__dirname, 'src', process.argv[2])); await p.waitForSelector('body[data-done]'); await p.waitForTimeout(300);
  await p.screenshot({ path: process.argv[3], fullPage: true }); await b.close(); })();
