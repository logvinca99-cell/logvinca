const {chromium}=require('playwright');(async()=>{const b=await chromium.launch();const pg=await b.newPage({viewport:{width:860,height:1000}});
for(const v of ['1','2','3'])for(const p of ['top','bot']){await pg.goto('file://'+process.cwd()+`/src/ed.html?v=${v}&p=${p}`);await pg.waitForSelector('body[data-done]');await pg.waitForTimeout(200);await pg.screenshot({path:`output/concept/ed_v${v}_${p}.png`,fullPage:true})}
await b.close()})()
