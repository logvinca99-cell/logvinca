const K='#1D1A4D',PK='#FF4FA3',Y='#FFE14D',MT='#9BF07A';
window.DZ2={
// 1. 표지판 캐릭터 (다우존이)
mascot:(o={})=>`<svg viewBox="0 0 220 ${o.half?150:250}">
 ${o.half?'':`<rect x="102" y="170" width="16" height="66" rx="4" fill="#fff" stroke="${K}" stroke-width="5"/><ellipse cx="110" cy="240" rx="40" ry="9" fill="${K}"/>`}
 <path d="M26 96 Q6 80 12 58" fill="none" stroke="${K}" stroke-width="7" stroke-linecap="round"/><circle cx="12" cy="54" r="9" fill="#fff" stroke="${K}" stroke-width="5"/>
 <path d="M194 96 Q214 80 208 58" fill="none" stroke="${K}" stroke-width="7" stroke-linecap="round"/><circle cx="208" cy="54" r="9" fill="#fff" stroke="${K}" stroke-width="5"/>
 <circle cx="110" cy="98" r="84" fill="${PK}" stroke="${K}" stroke-width="6"/><circle cx="110" cy="98" r="62" fill="#fff" stroke="${K}" stroke-width="5"/>
 <path d="M52 52 Q70 32 96 28" fill="none" stroke="#FF9ACB" stroke-width="7" stroke-linecap="round"/>
 ${o.text?`<text x="110" y="${o.sub?104:116}" text-anchor="middle" font-family="PT" font-weight="900" font-size="${o.text.length>4?34:42}" fill="${K}" letter-spacing="-2">${o.text}</text>${o.sub?`<text x="110" y="132" text-anchor="middle" font-family="UB" font-weight="800" font-size="14" fill="${PK}" letter-spacing="1">${o.sub}</text>`:''}`:
 `<ellipse cx="88" cy="90" rx="8" ry="11" fill="${K}"/><ellipse cx="132" cy="90" rx="8" ry="11" fill="${K}"/><circle cx="90" cy="86" r="3" fill="#fff"/><circle cx="134" cy="86" r="3" fill="#fff"/>
 <ellipse cx="70" cy="110" rx="10" ry="6" fill="#FFB3D6"/><ellipse cx="150" cy="110" rx="10" ry="6" fill="#FFB3D6"/><path d="M96 112 Q110 126 124 112" fill="none" stroke="${K}" stroke-width="5" stroke-linecap="round"/>`}</svg>`,
// 원형 표지 (로고·스티커)
circ:(t,sub,ring=PK)=>`<svg viewBox="0 0 200 200"><circle cx="100" cy="100" r="94" fill="#fff" stroke="${K}" stroke-width="6"/><circle cx="100" cy="100" r="79" fill="#fff" stroke="${ring}" stroke-width="22"/>
 <text x="100" y="${sub?104:116}" text-anchor="middle" font-family="PT" font-weight="900" font-size="${t.length>5?34:t.length>3?44:50}" fill="${K}" letter-spacing="-2">${t}</text>${sub?`<text x="100" y="136" text-anchor="middle" font-family="UB" font-weight="800" font-size="15" fill="${ring}" letter-spacing="1">${sub}</text>`:''}</svg>`,
dia:()=>`<svg viewBox="0 0 120 120"><rect x="22" y="22" width="76" height="76" rx="10" transform="rotate(45 60 60)" fill="${Y}" stroke="${K}" stroke-width="6"/><rect x="54" y="32" width="12" height="36" rx="6" fill="${K}"/><circle cx="60" cy="82" r="7" fill="${K}"/></svg>`,
oct:()=>`<svg viewBox="0 0 120 120"><path d="M38 6 H82 L114 38 V82 L82 114 H38 L6 82 V38Z" fill="${PK}" stroke="${K}" stroke-width="6" stroke-linejoin="round"/><text x="60" y="71" text-anchor="middle" font-family="UB" font-weight="800" font-size="27" fill="#fff">SALE</text></svg>`,
arr:(flip)=>`<svg viewBox="0 0 140 90"><rect x="5" y="5" width="130" height="80" rx="16" fill="${MT}" stroke="${K}" stroke-width="6"/><path d="${flip?'M100 45 H44 M64 25 L44 45 L64 65':'M40 45 H96 M76 25 L96 45 L76 65'}" fill="none" stroke="${K}" stroke-width="10" stroke-linecap="round" stroke-linejoin="round"/></svg>`,
tri:()=>`<svg viewBox="0 0 120 108"><path d="M60 8 L114 100 H6Z" fill="#fff" stroke="${K}" stroke-width="6" stroke-linejoin="round"/><path d="M60 40 l6 14 15 1 -12 9 4 15 -13 -8 -13 8 4 -15 -12 -9 15 -1z" fill="${PK}"/></svg>`};
const fit=s=>s.replace('<svg','<svg style="display:block;width:100%;height:auto;overflow:visible"');
for(const el of document.querySelectorAll('[data-s2]')){const d=el.dataset;let s='';
 if(d.s2==='mascot')s=DZ2.mascot({half:d.half==='1',text:d.t,sub:d.sub});
 else if(d.s2==='circ')s=DZ2.circ(d.t,d.sub||'',d.ring||PK);
 else s=DZ2[d.s2](d.flip==='1');
 el.innerHTML=fit(s);}
for(const el of document.querySelectorAll('.stars')){const W=el.clientWidth,H=el.clientHeight;let s=+(el.dataset.seed||7),h='';const R=()=>(s=(s*9301+49297)%233280)/233280;const n=+(el.dataset.n||9),lim=+(el.dataset.y||1);
 for(let i=0;i<n;i++){const x=(.02+R()*.26)*W,y=R()*H*lim,z=10+R()*20;for(const cx of[x,W-x])h+=`<i style="left:${cx-z/2}px;top:${y-z/2}px;--s:${z}px"></i>`}el.innerHTML=h}
