// 실제 형광펜 느낌: 매끈한 가장자리 + 비스듬한 펜 끝 + 결 줄무늬 + 살짝 기울기
(function(){let seed=7;const R=()=>(seed=(seed*9301+49297)%233280)/233280;let n=0;
for(const el of document.querySelectorAll('.mk')){n++;const w=el.offsetWidth,h=el.offsetHeight,st=el.dataset.s||'full',col=el.dataset.c||'#FF8DC0';
 const top=st==='full'?h*.14:st==='low'?h*.55:h*.80, bot=st==='line'?h*.95:h*.95, ext=h*.05, sk=h*.10;
 const x0=-ext,x1=w+ext,tilt=(R()-.5)*h*.05,wy=()=>((R()-.5)*h*.025).toFixed(1);
 const d=`M${x0+sk},${top+tilt} C${w*.3},${top+tilt*.6+ +wy()} ${w*.7},${top-tilt*.4+ +wy()} ${x1},${top-tilt} L${x1-sk},${bot-tilt} C${w*.7},${bot-tilt*.4+ +wy()} ${w*.3},${bot+tilt*.6+ +wy()} ${x0},${bot+tilt} Z`;
 const sh=bot-top;let streak='';for(let k=1;k<4;k++){const y=top+sh*k/4+(R()-.5)*3;streak+=`<path d="M${x0+sk*.5},${y} L${x1-sk*.5},${y-tilt*.5}" stroke="#fff" stroke-opacity=".18" stroke-width="${(sh*.05).toFixed(1)}"/>`}
 el.insertAdjacentHTML('afterbegin',`<svg class="m" viewBox="0 0 ${w} ${h}" style="left:0;top:0;width:${w}px;height:${h}px"><g style="mix-blend-mode:multiply" opacity=".9"><path d="${d}" fill="${col}"/>${streak}<path d="M${x1-sk*1.2},${top-tilt+2} L${x1},${top-tilt} L${x1-sk},${bot-tilt} L${x1-sk*2},${bot-tilt-1}Z" fill="${col}" opacity=".35"/></g></svg>`);}
})();
