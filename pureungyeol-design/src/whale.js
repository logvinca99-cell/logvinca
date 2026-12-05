// 푸른이(고래 사장님). <span class="wh" data-p="base|happy|crown|wink"></span>
window.WH=(p='base')=>{const K='#0E3640';
 const eyes=p==='happy'?`<path d="M68 82 Q76 72 84 82" fill="none" stroke="${K}" stroke-width="5" stroke-linecap="round"/><path d="M116 82 Q124 72 132 82" fill="none" stroke="${K}" stroke-width="5" stroke-linecap="round"/>`
  :`<ellipse cx="76" cy="80" rx="7" ry="9" fill="${K}"/><ellipse cx="124" cy="80" rx="7" ry="9" fill="${K}"/><circle cx="78" cy="77" r="2.6" fill="#fff"/><circle cx="126" cy="77" r="2.6" fill="#fff"/>`;
 const spout=p==='crown'?`<g transform="translate(100 24)"><path d="M-26 6 L-30 -22 L-13 -8 L0 -30 L13 -8 L30 -22 L26 6Z" fill="#FFD45C" stroke="#E0A92A" stroke-width="3" stroke-linejoin="round"/><circle cx="0" cy="-30" r="4.5" fill="#FF9EB0"/></g>`
  :`<path d="M100 28 C100 18 100 12 100 8" stroke="#BFEFF5" stroke-width="7" stroke-linecap="round"/><path d="M100 18 C92 8 82 8 78 14" fill="none" stroke="#BFEFF5" stroke-width="6" stroke-linecap="round"/><path d="M100 18 C108 8 118 8 122 14" fill="none" stroke="#BFEFF5" stroke-width="6" stroke-linecap="round"/><circle cx="74" cy="20" r="4" fill="#BFEFF5"/><circle cx="126" cy="20" r="4" fill="#BFEFF5"/>`;
 return `<svg viewBox="0 -12 200 154" style="display:block;width:100%;height:auto;overflow:visible">${spout}
 <path d="M24 92 C24 52 60 30 104 30 C150 30 176 58 176 92 C176 122 150 138 104 138 C60 138 24 126 24 92Z" fill="#1C7F93"/>
 <path d="M40 60 C52 44 70 38 88 37" fill="none" stroke="#3FA6B9" stroke-width="7" stroke-linecap="round"/>
 <path d="M28 104 C40 128 70 138 104 138 C140 138 168 126 174 104 C150 116 60 118 28 104Z" fill="#DFF6F8"/>
 <path d="M174 86 C186 72 196 70 198 78 C196 92 186 98 176 100Z" fill="#1C7F93"/>
 ${eyes}<ellipse cx="62" cy="98" rx="9" ry="5" fill="#FF9EB0" opacity=".8"/><ellipse cx="138" cy="98" rx="9" ry="5" fill="#FF9EB0" opacity=".8"/>
 <path d="M92 96 Q100 104 108 96" fill="none" stroke="${K}" stroke-width="4" stroke-linecap="round"/></svg>`};
window.WAVE=(W,H,amp,len,col,op=1,ph=0)=>{let d=`M0,${H}`;for(let x=0;x<=W;x+=4){d+=` L${x},${(H*.5+Math.sin((x/len)*Math.PI*2+ph)*amp).toFixed(1)}`}return `<path d="${d} L${W},${H}Z" fill="${col}" opacity="${op}"/>`};
document.addEventListener('DOMContentLoaded',()=>{
 for(const e of document.querySelectorAll('.wh'))e.innerHTML=WH(e.dataset.p);
 for(const e of document.querySelectorAll('.sea')){const W=e.clientWidth,H=e.clientHeight;e.innerHTML=`<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" style="display:block;width:100%;height:100%">${WAVE(W,H,H*.12,W>1000?240:170,'#7FD9E4',.6,0)}${WAVE(W,H,H*.1,W>1000?200:140,e.dataset.c||'#fff',.92,2)}</svg>`}
});
