window.NI={
truck:'<rect x="4" y="13" width="25" height="19" rx="2"/><path d="M29 19h8l6 7v6H29z"/><circle cx="13" cy="35" r="4"/><circle cx="35" cy="35" r="4"/>',
cart:'<path d="M6 10h6l5 22h20l5-15H15"/><circle cx="19" cy="39" r="3"/><circle cx="35" cy="39" r="3"/>',
ware:'<path d="M6 40V18L24 8l18 10v22"/><path d="M13 40V24h22v16"/><path d="M13 30h22M13 35h22"/>',
check:'<rect x="11" y="8" width="26" height="34" rx="3"/><path d="M19 8V5h10v3"/><path d="M16 19l3 3 5-5M16 30l3 3 5-5M28 20h5M28 31h5"/>',
box:'<path d="M8 16 L24 8 L40 16 V34 L24 42 L8 34Z"/><path d="M8 16 L24 24 L40 16 M24 24 V42"/>',
home:'<path d="M8 22 L24 9 L40 22 V40 H8Z"/><path d="M19 40 V29 H29 V40"/>',
ruler:'<rect x="6" y="16" width="36" height="16" rx="3"/><path d="M13 16v6M20 16v8M27 16v6M34 16v8"/>',
tag:'<path d="M8 8 H24 L42 26 L26 42 L8 24Z"/><circle cx="17" cy="17" r="3"/>',
ret:'<path d="M14 18 H34 A8 8 0 0 1 34 34 H18"/><path d="M20 11 L13 18 L20 25"/>',
cancel:'<circle cx="24" cy="24" r="17"/><path d="M17 17 L31 31 M31 17 L17 31"/>',
shield:'<path d="M24 6 L39 12 V23 C39 33 32 39 24 42 C16 39 9 33 9 23 V12Z"/><path d="M17 24 L22 29 L31 19"/>',
refund:'<circle cx="24" cy="24" r="17"/><path d="M24 14 V34 M29 18 H21.5 A4 4 0 0 0 21.5 26 H26.5 A4 4 0 0 1 26.5 34 H18"/>',
chat:'<path d="M8 10 H40 V32 H22 L13 40 V32 H8Z"/><path d="M15 19 H33 M15 25 H27"/>',
img:'<rect x="7" y="9" width="34" height="30" rx="3"/><circle cx="17" cy="19" r="3.5"/><path d="M7 33 L18 24 L26 31 L32 26 L41 33"/>',
lock:'<rect x="10" y="21" width="28" height="20" rx="3"/><path d="M16 21 V15 A8 8 0 0 1 32 15 V21"/><circle cx="24" cy="31" r="2.5"/>',
};
for(const el of document.querySelectorAll('[data-ni]')){const c=el.dataset.c||'#13204A';el.innerHTML=`<svg viewBox="0 0 48 48" fill="none" stroke="${c}" stroke-width="${el.dataset.w||3}" stroke-linecap="round" stroke-linejoin="round" style="display:block;width:100%;height:100%">${NI[el.dataset.ni]}</svg>`}
