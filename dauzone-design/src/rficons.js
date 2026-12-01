const P={truck:'<rect x="4" y="13" width="25" height="19" rx="2"/><path d="M29 19h8l6 7v6H29z"/><circle cx="13" cy="35" r="4"/><circle cx="35" cy="35" r="4"/>',
check:'<rect x="11" y="8" width="26" height="34" rx="3"/><path d="M19 8V5h10v3"/><path d="M16 19l3 3 5-5M16 30l3 3 5-5M28 20h5M28 31h5"/>',
ret:'<path d="M14 18 H34 A8 8 0 0 1 34 34 H18"/><path d="M20 11 L13 18 L20 25"/>',
cancel:'<circle cx="24" cy="24" r="17"/><path d="M17 17 L31 31 M31 17 L17 31"/>',
tag:'<path d="M8 8 H24 L42 26 L26 42 L8 24Z"/><circle cx="17" cy="17" r="3"/>',
ruler:'<rect x="6" y="16" width="36" height="16" rx="3"/><path d="M13 16v6M20 16v8M27 16v6M34 16v8"/>',
lock:'<rect x="10" y="21" width="28" height="20" rx="3"/><path d="M16 21 V15 A8 8 0 0 1 32 15 V21"/>',
chat:'<path d="M8 10 H40 V32 H22 L13 40 V32 H8Z"/><path d="M15 19 H33 M15 25 H27"/>',
refund:'<circle cx="24" cy="24" r="17"/><path d="M24 14 V34 M29 18 H21.5 A4 4 0 0 0 21.5 26 H26.5 A4 4 0 0 1 26.5 34 H18"/>',
img:'<rect x="7" y="9" width="34" height="30" rx="3"/><circle cx="17" cy="19" r="3.5"/><path d="M7 33 L18 24 L26 31 L32 26 L41 33"/>',
box:'<path d="M8 16 L24 8 L40 16 V34 L24 42 L8 34Z"/><path d="M8 16 L24 24 L40 16 M24 24 V42"/>'};
for(const e of document.querySelectorAll('[data-i]')){e.innerHTML=`<svg viewBox="0 0 48 48" fill="none" stroke="${e.dataset.c||'#141414'}" stroke-width="${e.dataset.w||3}" stroke-linecap="round" stroke-linejoin="round" style="display:block;width:100%;height:100%">${P[e.dataset.i]}</svg>`}
