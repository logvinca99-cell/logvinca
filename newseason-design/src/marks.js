// 브랜드 마크: <span class="mk" data-m="A|B|C" data-w="white?"></span>
window.MARK={
A:(w)=>`<svg viewBox="0 0 100 100"><g>
 <path d="M48 48 H18 A30 30 0 0 1 48 18 Z" fill="${w?'#fff':'#FF8FAB'}"/>
 <path d="M52 48 V18 A30 30 0 0 1 82 48 Z" fill="${w?'#fff':'#38B6F0'}"/>
 <path d="M48 52 V82 A30 30 0 0 1 18 52 Z" fill="${w?'#fff':'#FFA23C'}"/>
 <path d="M52 52 H82 A30 30 0 0 1 52 82 Z" fill="${w?'#fff':'#3E4FC4'}"/></g></svg>`,
B:(w)=>`<svg viewBox="0 0 100 100"><defs><linearGradient id="sg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FFC94D"/><stop offset=".55" stop-color="#FF8A4C"/><stop offset="1" stop-color="#FF5B3A"/></linearGradient></defs>
 <path d="M14 66 A36 36 0 0 1 86 66 Z" fill="${w?'#fff':'url(#sg)'}"/>
 <rect x="6" y="72" width="88" height="7" rx="3.5" fill="${w?'#fff':'#1C1F33'}"/><rect x="22" y="84" width="56" height="7" rx="3.5" fill="${w?'#fff':'#1C1F33'}"/></svg>`,
C:(w)=>`<svg viewBox="0 0 100 100"><defs><linearGradient id="tg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#3FD0C9"/><stop offset="1" stop-color="#0B6E6F"/></linearGradient></defs>
 <path d="M50 10 A40 40 0 1 1 15.4 30" fill="none" stroke="${w?'#fff':'url(#tg)'}" stroke-width="9" stroke-linecap="round"/>
 <path d="M24.4 13.4 L27.6 38.8 L3.2 26.2 Z" fill="${w?'#fff':'#3FD0C9'}" stroke="${w?'#fff':'#3FD0C9'}" stroke-width="3" stroke-linejoin="round"/>
 <path d="M36 66 V36 L64 66 V36" fill="none" stroke="${w?'#fff':'#0B3B3C'}" stroke-width="9" stroke-linecap="round" stroke-linejoin="round"/></svg>`};
for(const el of document.querySelectorAll('.mk')) el.innerHTML=MARK[el.dataset.m](el.dataset.w==='1').replace('<svg','<svg style="display:block;width:100%;height:auto;overflow:visible"');
