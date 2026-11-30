// NEW! 말풍선 마크 <span class="bub" data-t="NEW!" data-c="g|w|n"></span>
// 좌우 대칭 원 <div class="shapes" data-set="w|n|g" data-k="1"></div>
(function(){
  const fills={g:['#2BD66B','#13204A','#13204A'],w:['#FFFFFF','#13204A','#13204A'],n:['#13204A','#2BD66B','#FFFFFF']};
  for(const el of document.querySelectorAll('.bub')){const [f,s,t]=fills[el.dataset.c||'g'];const txt=el.dataset.t||'NEW!';
    el.innerHTML=`<svg viewBox="0 0 120 100" style="display:block;width:100%;height:auto;overflow:visible"><path d="M14 8 H106 Q116 8 116 18 V66 Q116 76 106 76 H72 L60 94 L48 76 H14 Q4 76 4 66 V18 Q4 8 14 8Z" fill="${f}" stroke="${s}" stroke-width="5" stroke-linejoin="round"/><text x="60" y="54" text-anchor="middle" font-family="PP" font-weight="800" font-size="${txt.length>4?26:34}" fill="${t}">${txt}</text></svg>`;}
  const SETS={w:[[0,0,.55,'#2BD66B'],[0,1,.42,'#7FD3FF'],[.04,.5,.16,'#13204A']],
              n:[[0,0,.55,'#2BD66B'],[0,1,.42,'#7FD3FF'],[.04,.5,.16,'#FFFFFF']],
              g:[[0,0,.55,'#13204A'],[0,1,.42,'#7FD3FF'],[.04,.5,.16,'#FFFFFF']]};
  for(const el of document.querySelectorAll('.shapes')){const W=el.clientWidth,H=el.clientHeight,s=Math.min(W,H)*(+(el.dataset.k||1))*(W/H<1.7?.66:1);let h='';
    for(const[x,y,r,c]of SETS[el.dataset.set||'w']){const R=r*s;for(const cx of[x*W,W-x*W])h+=`<i style="left:${cx-R}px;top:${y*H-R}px;width:${2*R}px;height:${2*R}px;background:${c}"></i>`}el.innerHTML=h;}
})();
