// DAWZONE 표지판 모음. data-sg="circ|plate|light|uturn|info|tri" + 옵션
(function(){
const K='#141414',O='#FF6A13';
const glare=(id)=>`<linearGradient id="gl${id}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".0"/><stop offset=".42" stop-color="#fff" stop-opacity=".0"/><stop offset=".5" stop-color="#fff" stop-opacity=".55"/><stop offset=".58" stop-color="#fff" stop-opacity="0"/></linearGradient>`;
let n=0;
const S={
circ:(d)=>{const id=n++,t=d.t||'다우존',sub=d.sub===undefined?'DAWZONE':d.sub,ring=d.ring||O,num=/^[0-9,.~]+[A-Z]*$/.test(t);
 const nfs=t.length>=5?33:t.length==4?40:t.length==3?52:66;const fs=num?Math.min(+(d.fs||99),nfs):+(d.fs||(t.length>3?36:42));
 return `<svg viewBox="0 0 200 200"><defs>${glare(id)}<clipPath id="cc${id}"><circle cx="100" cy="100" r="94"/></clipPath></defs>
 <circle cx="100" cy="100" r="95" fill="#fff" stroke="${K}" stroke-width="5"/><circle cx="100" cy="100" r="78" fill="#fff" stroke="${ring}" stroke-width="24"/>
 <text x="100" y="${sub?104:100+fs*.36}" text-anchor="middle" font-family="${num?'BG':'Black Han Sans'}" font-size="${fs}" fill="${K}">${t}</text>
 ${sub?`<text x="100" y="${num?140:136}" text-anchor="middle" font-family="BG" font-size="${d.ss||15}" fill="${ring}" letter-spacing="1">${sub}</text>`:''}
 <rect x="0" y="0" width="200" height="200" fill="url(#gl${id})" clip-path="url(#cc${id})"/></svg>`},
plate:(d)=>{const id=n++,w=+(d.w||420),h=+(d.h||120),bgc=d.bgc||O,fg=d.fg||'#fff';
 return `<svg viewBox="0 0 ${w} ${h}"><defs>${glare(id)}</defs><rect x="3" y="3" width="${w-6}" height="${h-6}" rx="18" fill="${bgc}" stroke="${K}" stroke-width="5"/><rect x="13" y="13" width="${w-26}" height="${h-26}" rx="11" fill="none" stroke="${fg}" stroke-width="4"/>
 <text x="${w/2}" y="${h*.56}" text-anchor="middle" font-family="Black Han Sans" font-size="${d.fs||46}" fill="${fg}">${d.t||''}</text>
 ${d.sub?`<text x="${w/2}" y="${h*.83}" text-anchor="middle" font-family="BG" font-size="${d.ss||16}" fill="${fg}" letter-spacing="2" opacity=".9">${d.sub}</text>`:''}
 <rect x="3" y="3" width="${w-6}" height="${h-6}" rx="18" fill="url(#gl${id})"/></svg>`},
uturn:()=>`<svg viewBox="0 0 100 100"><circle cx="50" cy="50" r="46" fill="#2F6FED" stroke="${K}" stroke-width="5"/><path d="M36 74 V44 A14 14 0 0 1 64 44 V60" fill="none" stroke="#fff" stroke-width="9" stroke-linecap="round"/><path d="M52 56 L64 70 L76 56Z" fill="#fff"/></svg>`,
info:()=>`<svg viewBox="0 0 100 100"><rect x="5" y="5" width="90" height="90" rx="16" fill="#2F6FED" stroke="${K}" stroke-width="5"/><circle cx="50" cy="28" r="8" fill="#fff"/><rect x="42" y="42" width="16" height="38" rx="5" fill="#fff"/></svg>`,
tri:()=>`<svg viewBox="0 0 110 100"><path d="M55 6 L105 94 H5Z" fill="#FFC531" stroke="${K}" stroke-width="6" stroke-linejoin="round"/><rect x="49" y="34" width="12" height="32" rx="6" fill="${K}"/><circle cx="55" cy="78" r="7" fill="${K}"/></svg>`,
crown:()=>`<svg viewBox="0 0 200 200"><circle cx="100" cy="100" r="95" fill="#fff" stroke="${K}" stroke-width="5"/><circle cx="100" cy="100" r="78" fill="#fff" stroke="${O}" stroke-width="24"/><path d="M58 128 L62 76 L84 98 L100 66 L116 98 L138 76 L142 128Z" fill="#FFC531" stroke="${K}" stroke-width="5" stroke-linejoin="round"/></svg>`,
};
for(const el of document.querySelectorAll('[data-sg]'))el.innerHTML=S[el.dataset.sg](el.dataset).replace('<svg','<svg style="display:block;width:100%;height:auto;overflow:visible"');
})();
