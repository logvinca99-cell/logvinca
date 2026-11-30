// 배송 단계 아이콘 (선 굵기 통일, 네이비)
window.ICONS={
cart:'<path d="M6 10h6l5 22h20l5-15H15"/><circle cx="19" cy="39" r="3"/><circle cx="35" cy="39" r="3"/><path d="M22 20l4 4 7-7"/>',
ware:'<path d="M6 40V18L24 8l18 10v22"/><path d="M13 40V24h22v16"/><path d="M13 30h22M13 35h22"/>',
check:'<rect x="11" y="8" width="26" height="34" rx="3"/><path d="M19 8V5h10v3"/><path d="M16 19l3 3 5-5M16 30l3 3 5-5M28 20h5M28 31h5"/>',
plane:'<path d="M5 26l9-2 7-12h5l-3 12 11-1 4-5h4l-2 8 2 8h-4l-4-5-11-1 3 12h-5l-7-12-9-2z"/>',
doc:'<path d="M12 6h16l8 8v12"/><path d="M12 6v34h12"/><path d="M28 6v8h8"/><path d="M17 19h10M17 25h7"/><circle cx="33" cy="33" r="6"/><path d="M37.5 37.5L43 43"/>',
truck:'<rect x="4" y="13" width="25" height="19" rx="2"/><path d="M29 19h8l6 7v6H29z"/><circle cx="13" cy="35" r="4"/><circle cx="35" cy="35" r="4"/>',
chk:'<rect x="5" y="9" width="30" height="30" rx="4"/><path d="M13 23l7 7 18-20"/>',
};
for(const el of document.querySelectorAll('[data-ic]')){const c=el.dataset.col||'#0B2A5B';el.innerHTML=`<svg viewBox="0 0 48 48" fill="none" stroke="${c}" stroke-width="${el.dataset.sw||3}" stroke-linecap="round" stroke-linejoin="round" style="display:block;width:100%;height:100%">${ICONS[el.dataset.ic]}</svg>`}
