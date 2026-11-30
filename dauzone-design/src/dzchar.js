window.DZ={
// A 말랑 반죽: 아래 가장자리가 카드 위로 흘러내림
dough:(o={})=>`<svg viewBox="0 0 200 136"><path d="M14 96 C10 46 52 12 100 12 C148 12 190 46 186 96 L186 106 Q186 118 176 118 Q166 118 166 106 L166 98 L130 98 L130 120 Q130 134 117 134 Q104 134 104 120 L104 98 L62 98 L62 110 Q62 121 51 121 Q40 121 40 110 L40 98 L14 98Z" fill="#fff" stroke="#3A1E0F" stroke-width="5" stroke-linejoin="round"/>
 <path d="M44 40 Q60 26 80 24" fill="none" stroke="#FFE7D4" stroke-width="7" stroke-linecap="round"/>
 ${o.happy?'<path d="M66 64 Q78 52 90 64" fill="none" stroke="#3A1E0F" stroke-width="6" stroke-linecap="round"/><path d="M110 64 Q122 52 134 64" fill="none" stroke="#3A1E0F" stroke-width="6" stroke-linecap="round"/>':'<ellipse cx="78" cy="60" rx="7" ry="9" fill="#3A1E0F"/><ellipse cx="122" cy="60" rx="7" ry="9" fill="#3A1E0F"/><circle cx="80" cy="56" r="2.5" fill="#fff"/><circle cx="124" cy="56" r="2.5" fill="#fff"/>'}
 <ellipse cx="62" cy="76" rx="10" ry="6" fill="#FF9DB0" opacity=".85"/><ellipse cx="138" cy="76" rx="10" ry="6" fill="#FF9DB0" opacity=".85"/>
 <path d="M90 76 Q100 86 110 76" fill="none" stroke="#3A1E0F" stroke-width="5" stroke-linecap="round"/></svg>`,
// B 표지판 (제한속도 표지 모양)
sign:(t='다우존',sub='')=>`<svg viewBox="0 0 200 200"><circle cx="100" cy="100" r="94" fill="#fff" stroke="#10233F" stroke-width="5"/><circle cx="100" cy="100" r="80" fill="#fff" stroke="#FF3B30" stroke-width="22"/>
 <text x="100" y="${sub?104:117}" text-anchor="middle" font-family="PT" font-weight="900" font-size="${t.length>5?36:t.length>3?44:50}" fill="#10233F" letter-spacing="-2">${t}</text>${sub?`<text x="100" y="138" text-anchor="middle" font-family="UB" font-weight="800" font-size="17" fill="#10233F" letter-spacing="1">${sub}</text>`:''}</svg>`,
// C UFO
ufo:()=>`<svg viewBox="0 0 200 150"><defs><linearGradient id="bm" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FFF6B0" stop-opacity=".9"/><stop offset="1" stop-color="#FFF6B0" stop-opacity="0"/></linearGradient></defs><path d="M66 96 L36 150 H164 L134 96Z" fill="url(#bm)"/>
 <path d="M62 66 Q62 22 100 22 Q138 22 138 66Z" fill="#CFF3FF" stroke="#1D1A4D" stroke-width="5"/>
 <ellipse cx="100" cy="56" rx="22" ry="19" fill="#9BF07A" stroke="#1D1A4D" stroke-width="4"/><path d="M90 38 L84 26 M110 38 L116 26" stroke="#1D1A4D" stroke-width="4" stroke-linecap="round"/><circle cx="84" cy="25" r="4" fill="#FF4FA3"/><circle cx="116" cy="25" r="4" fill="#FF4FA3"/>
 <ellipse cx="92" cy="54" rx="4" ry="6" fill="#1D1A4D"/><ellipse cx="108" cy="54" rx="4" ry="6" fill="#1D1A4D"/><path d="M94 64 Q100 69 106 64" fill="none" stroke="#1D1A4D" stroke-width="3.5" stroke-linecap="round"/>
 <ellipse cx="100" cy="80" rx="88" ry="22" fill="#FF4FA3" stroke="#1D1A4D" stroke-width="5"/>
 <circle cx="44" cy="80" r="6" fill="#FFE14D"/><circle cx="72" cy="86" r="6" fill="#FFE14D"/><circle cx="100" cy="88" r="6" fill="#FFE14D"/><circle cx="128" cy="86" r="6" fill="#FFE14D"/><circle cx="156" cy="80" r="6" fill="#FFE14D"/></svg>`};
for(const el of document.querySelectorAll('[data-dz]')){const k=el.dataset.dz;const svg=k==='sign'?DZ.sign(el.dataset.t,el.dataset.s||''):DZ[k]({happy:el.dataset.h==='1'});el.innerHTML=svg.replace('<svg','<svg style="display:block;width:100%;height:auto;overflow:visible"')}
for(const el of document.querySelectorAll('.C .fx')){const W=el.clientWidth,H=el.clientHeight;let s=7,h='';const R=()=>(s=(s*9301+49297)%233280)/233280;
 for(let i=0;i<9;i++){const x=(.02+R()*.26)*W,y=R()*H,z=10+R()*22;for(const cx of[x,W-x])h+=`<i style="left:${cx-z/2}px;top:${y-z/2}px;--s:${z}px"></i>`}el.innerHTML=h}
