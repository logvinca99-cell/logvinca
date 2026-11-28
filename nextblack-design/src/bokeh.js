// 좌우 대칭 보케: <div class="bokeh" data-n="9" data-seed="3" data-max="60"></div>
for (const el of document.querySelectorAll('.bokeh')) {
  let s = +(el.dataset.seed || 1); const R = () => (s = (s * 9301 + 49297) % 233280) / 233280;
  const W = document.body.clientWidth, H = document.body.clientHeight, n = +(el.dataset.n || 8), mx = +(el.dataset.max || 50);
  const inner = +(el.dataset.inner || 0.3); // 가운데 비우는 비율
  let h = '';
  for (let k = 0; k < n; k++) {
    const d = 8 + R() * mx, x = (inner + R() * (1 - inner)) * W / 2, y = R() * H, o = .35 + R() * .55;
    for (const sx of [W / 2 - x, W / 2 + x]) h += `<i style="left:${sx - d / 2}px;top:${y - d / 2}px;width:${d}px;height:${d}px;opacity:${o}"></i>`;
  }
  el.innerHTML = h;
}
