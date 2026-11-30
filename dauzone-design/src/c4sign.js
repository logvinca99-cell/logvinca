// 원형 표지판: data-t 글자, data-sub 아래 작은 영문, data-on="o" (주황 바탕 위)
for(const el of document.querySelectorAll('.sign')){const t=el.dataset.t||'다우존',sub=el.dataset.sub||'',big=t.length<=3;
 const fs=t.length>5?32:t.length>3?38:40;
 el.innerHTML=`<svg viewBox="0 0 200 200" style="display:block;width:100%;height:auto;overflow:visible">
 <circle cx="100" cy="100" r="95" fill="#fff" stroke="#111" stroke-width="5"/><circle cx="100" cy="100" r="78" fill="#fff" stroke="#FF6A13" stroke-width="24"/>
 <text x="100" y="${sub?104:117}" text-anchor="middle" font-family="${/^[0-9,]+$/.test(t)?'PP':'PT'}" font-weight="${/^[0-9,]+$/.test(t)?800:900}" font-size="${fs}" fill="#111" letter-spacing="-1.5">${t}</text>
 ${sub?`<text x="100" y="137" text-anchor="middle" font-family="PP" font-weight="800" font-size="16" fill="#FF6A13" letter-spacing="1.5">${sub}</text>`:''}</svg>`}
