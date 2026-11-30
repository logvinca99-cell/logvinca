window.MARK2={
// A 물결 테두리 스티커 배지
A:()=>{let p='';const n=16,R=48,r=42;for(let i=0;i<n*2;i++){const a=Math.PI*i/n-Math.PI/2,rr=i%2?r:R;p+=(i?'L':'M')+(50+rr*Math.cos(a)).toFixed(1)+' '+(50+rr*Math.sin(a)).toFixed(1)}
 return `<svg viewBox="0 0 100 100"><path d="${p}Z" fill="#FF5FA2" stroke="#111" stroke-width="4" stroke-linejoin="round"/><circle cx="50" cy="50" r="31" fill="#fff" stroke="#111" stroke-width="4"/><text x="50" y="59" text-anchor="middle" font-family="PP" font-weight="800" font-size="26" fill="#111">NS</text></svg>`},
// B 새싹
B:()=>`<svg viewBox="0 0 100 100"><rect x="4" y="4" width="92" height="92" rx="26" fill="#FFE14D" stroke="#0B3D23" stroke-width="5"/>
 <path d="M50 80 V50" stroke="#0B3D23" stroke-width="7" stroke-linecap="round"/>
 <path d="M50 52 C50 32 34 22 18 24 C18 42 30 54 50 52Z" fill="#13A050" stroke="#0B3D23" stroke-width="5" stroke-linejoin="round"/>
 <path d="M50 52 C50 32 66 22 82 24 C82 42 70 54 50 52Z" fill="#22B862" stroke="#0B3D23" stroke-width="5" stroke-linejoin="round"/></svg>`,
// C NEW! 말풍선
C:()=>`<svg viewBox="0 0 120 100"><path d="M14 8 H106 Q116 8 116 18 V66 Q116 76 106 76 H72 L60 94 L48 76 H14 Q4 76 4 66 V18 Q4 8 14 8Z" fill="#2BD66B" stroke="#13204A" stroke-width="5" stroke-linejoin="round"/>
 <text x="60" y="54" text-anchor="middle" font-family="PP" font-weight="800" font-size="34" fill="#13204A">NEW!</text></svg>`};
for(const el of document.querySelectorAll('.mk')) el.innerHTML=MARK2[el.dataset.m]().replace('<svg','<svg style="display:block;width:100%;height:auto;overflow:visible"');
// C 도형: 좌우 대칭 원
for(const el of document.querySelectorAll('.C .fx')){const W=el.clientWidth,H=el.clientHeight,s=Math.min(W,H)*(W/H<1.7?.66:1);
 const set=[[0,0,.55,'#2BD66B'],[0,1,.42,'#7FD3FF'],[.04,.5,.16,'#13204A']];let h='';
 for(const[x,y,r,c]of set){const R=r*s;for(const cx of[x*W,W-x*W])h+=`<i style="left:${cx-R}px;top:${y*H-R}px;width:${2*R}px;height:${2*R}px;background:${c}"></i>`}el.innerHTML=h}
