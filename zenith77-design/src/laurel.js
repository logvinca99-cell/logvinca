// 월계수·트로피·메달 SVG 부품 (금속 질감)
const METAL = {
  silver: { leaf: ['#FFFFFF', '#D4D7DC', '#7A7F87', '#E3E5E8'], rib: '#5E636B', chrome: ['#5E636B', '#F6F7F8', '#A9AEB5', '#EEF0F2', '#7E838B', '#E2E4E7', '#62666D'] },
  gold: { leaf: ['#FFF4CF', '#E7C877', '#9A7424', '#F1DB9A'], rib: '#7A5A18', chrome: ['#7A5A18', '#FFF1C4', '#C9A24A', '#FBE7A6', '#8F6A20', '#F0D58A', '#6E5115'] } };
function defs(m) { const M = METAL[m], c = M.chrome;
  return `<linearGradient id="lf-${m}" x1="0" x2="1"><stop offset="0" stop-color="${M.leaf[0]}"/><stop offset=".45" stop-color="${M.leaf[1]}"/><stop offset=".55" stop-color="${M.leaf[2]}"/><stop offset="1" stop-color="${M.leaf[3]}"/></linearGradient>
  <linearGradient id="ch-${m}" x1="0" x2="1">${c.map((s, i) => `<stop offset="${[0, .17, .33, .5, .68, .85, 1][i]}" stop-color="${s}"/>`).join('')}</linearGradient>
  <linearGradient id="chv-${m}" x1="0" y1="0" x2="0" y2="1">${c.map((s, i) => `<stop offset="${[0, .17, .33, .5, .68, .85, 1][i]}" stop-color="${s}"/>`).join('')}</linearGradient>`; }
function leaf(x, y, ang, L, W, m) {
  return `<g transform="translate(${x.toFixed(1)} ${y.toFixed(1)}) rotate(${ang.toFixed(1)})"><path d="M0 0 C${W * .62} ${-L * .22} ${W * .5} ${-L * .72} 0 ${-L} C${-W * .5} ${-L * .72} ${-W * .62} ${-L * .22} 0 0Z" fill="url(#lf-${m})" stroke="${METAL[m].rib}" stroke-opacity=".35" stroke-width=".8"/><path d="M0 ${-L * .06} Q${W * .06} ${-L * .5} 0 ${-L * .86}" fill="none" stroke="${METAL[m].rib}" stroke-opacity=".55" stroke-width="1"/></g>`; }
// 한쪽 가지: 원(cx,cy,R) 위 a0→a1(도, SVG 각) 따라 자람. side=-1 왼쪽, 1 오른쪽(거울)
function branch(cx, cy, R, a0, a1, n, L, W, m) {
  let s = '', d = ''; const rad = a => a * Math.PI / 180;
  for (let i = 0; i <= 40; i++) { const a = rad(a0 + (a1 - a0) * i / 40); d += (i ? 'L' : 'M') + (cx + R * Math.cos(a)).toFixed(1) + ' ' + (cy + R * Math.sin(a)).toFixed(1); }
  s += `<path d="${d}" fill="none" stroke="url(#ch-${m})" stroke-width="${(W * .16).toFixed(1)}" stroke-linecap="round"/>`;
  for (let i = 0; i < n; i++) { const t = (i + .5) / n, a = rad(a0 + (a1 - a0) * t), x = cx + R * Math.cos(a), y = cy + R * Math.sin(a);
    const dir = Math.sign(a1 - a0), tx = -Math.sin(a) * dir, ty = Math.cos(a) * dir, base = Math.atan2(ty, tx) * 180 / Math.PI + 90;
    const k = 1 - t * .45, l = L * k, w = W * k;
    s += leaf(x, y, base - 38 * dir, l, w, m) + leaf(x, y, base + 30 * dir, l * .9, w * .92, m); }
  const at = rad(a1), x = cx + R * Math.cos(at), y = cy + R * Math.sin(at), dir = Math.sign(a1 - a0);
  s += leaf(x, y, Math.atan2(Math.cos(at) * dir, -Math.sin(at) * dir) * 180 / Math.PI + 90, L * .5, W * .5, m);
  return s; }
// 양쪽 월계관: 아래(90°)에서 시작해 위로
function wreath(cx, cy, R, m = 'silver', span = 128, n = 9, L = 58, W = 24) {
  return branch(cx, cy, R, 104, 104 + span, n, L, W, m) + branch(cx, cy, R, 76, 76 - span, n, L, W, m)
    + `<path d="M${cx - 30} ${cy + R + 4} q30 -16 60 0" fill="none" stroke="url(#ch-${m})" stroke-width="6" stroke-linecap="round"/>`; }
function star5(x, y, r, fill) { let p = ''; for (let i = 0; i < 10; i++) { const a = -Math.PI / 2 + i * Math.PI / 5, rr = i % 2 ? r * .45 : r; p += (i ? 'L' : 'M') + (x + rr * Math.cos(a)).toFixed(1) + ' ' + (y + rr * Math.sin(a)).toFixed(1); } return `<path d="${p}Z" fill="${fill}"/>`; }
// 리본 배너 (꼬리 접힘 포함)
function ribbon(cx, y, w, h, m, text, fs = 26, col = '#fff') { const x0 = cx - w / 2, x1 = cx + w / 2, t = 54, d = 14;
  return `<path d="M${x0 - t + 6} ${y + d} H${x0 + 6} V${y + d + h} H${x0 - t + 6} L${x0 - t + 26} ${y + d + h / 2} Z" fill="#0B0B0C" stroke="url(#ch-${m})" stroke-width="2"/>
  <path d="M${x1 + t - 6} ${y + d} H${x1 - 6} V${y + d + h} H${x1 + t - 6} L${x1 + t - 26} ${y + d + h / 2} Z" fill="#0B0B0C" stroke="url(#ch-${m})" stroke-width="2"/>
  <path d="M${x0 + 6} ${y + h} L${x0 + 6} ${y + d + h} L${x0 + 20} ${y + h}Z" fill="#000"/><path d="M${x1 - 6} ${y + h} L${x1 - 6} ${y + d + h} L${x1 - 20} ${y + h}Z" fill="#000"/>
  <rect x="${x0}" y="${y}" width="${w}" height="${h}" fill="#141517" stroke="url(#ch-${m})" stroke-width="2.5"/>
  <text x="${cx + fs * .2}" y="${y + h / 2 + fs * .36}" text-anchor="middle" font-family="Gothic A1" font-weight="800" font-size="${fs}" fill="${col}" letter-spacing="${fs * .4}">${text}</text>`; }
