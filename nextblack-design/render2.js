const { chromium } = require('playwright');
const path = require('path');
const jobs = [['top2_a.html','nextblack2_top_A',860,470,1000/860],['top2_b.html','nextblack2_top_B',860,470,1000/860],['profile2.html','nextblack2_profile_1300',1000,1000,1.3]];
(async () => {
  const b = await chromium.launch();
  for (const [f,out,w,h,sc] of jobs) { const p = await b.newPage({viewport:{width:w,height:h},deviceScaleFactor:sc}); await p.goto('file://'+path.join(__dirname,'src',f)); await p.evaluate(()=>document.fonts.ready); await p.waitForTimeout(100); await p.screenshot({path:`output/${out}.png`}); await p.close(); }
  const p = await b.newPage({viewport:{width:600,height:100},deviceScaleFactor:2}); await p.goto('file://'+path.join(__dirname,'src','wm2.html')); await p.evaluate(()=>document.fonts.ready);
  await p.locator('#w').screenshot({path:'output/nextblack2_wm_corner_left.png',omitBackground:true}); await b.close();
})();
