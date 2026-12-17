// 사진마다 큰 워터마크(가운데 로고 + 사선 반복 글자)를 덮는다
function addWatermarks(){document.querySelectorAll('img').forEach(img=>{const w=document.createElement('div');w.className='pic';w.style.borderRadius=getComputedStyle(img).borderRadius;
img.parentNode.insertBefore(w,img);w.appendChild(img);const W=img.getBoundingClientRect().width;
w.insertAdjacentHTML('beforeend',`<div class="wmt"></div><div class="wmc"><b style="font-size:${Math.round(W*.15)}px">WITH US</b><span style="font-size:${Math.round(W*.045)}px">위드어스</span></div>`)})}
