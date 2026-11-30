// ∞ 마크: <span class="inf" data-c="grad|white|navy" style="width:..."></span>
// 동심원: <div class="arcs" data-set="top|banner|tall"></div> (좌우 대칭)
(function(){
  let n=0;
  for (const el of document.querySelectorAll('.inf')) {
    const id='g'+(n++), c=el.dataset.c||'grad';
    const stroke = c==='white' ? `url(#${id}w)` : c==='navy' ? '#0B2A5B' : `url(#${id})`;
    el.innerHTML=`<svg viewBox="0 0 120 60" style="display:block;width:100%;height:auto;overflow:visible"><defs>
      <linearGradient id="${id}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#7BB8FF"/><stop offset=".5" stop-color="#2F7DE1"/><stop offset="1" stop-color="#1A56B5"/></linearGradient>
      <linearGradient id="${id}w" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#FFFFFF"/><stop offset=".55" stop-color="#E6F0FF"/><stop offset="1" stop-color="#A9CBF6"/></linearGradient></defs>
      <path d="M60 30 C48 18 38 12 28 12 C16 12 9 19 9 30 C9 41 16 48 28 48 C38 48 48 42 60 30 C72 18 82 12 92 12 C104 12 111 19 111 30 C111 41 104 48 92 48 C82 48 72 42 60 30Z" fill="none" stroke="${stroke}" stroke-width="12.5" stroke-linejoin="round"/></svg>`;
  }
  for (const el of document.querySelectorAll('.arcs')) {
    const W=el.clientWidth,H=el.clientHeight, r=+(el.dataset.r||Math.max(W,H)*0.42), y=+(el.dataset.y||0.15)*H, k=+(el.dataset.n||3), x=+(el.dataset.x||0.06)*W;
    let h='';
    for (let i=0;i<k;i++){ const R=r+i*r*0.32;
      for (const cx of [x, W-x]) h+=`<i style="left:${cx-R}px;top:${y-R}px;width:${2*R}px;height:${2*R}px;opacity:${1-i*0.25}"></i>`; }
    el.innerHTML=h;
  }
})();
