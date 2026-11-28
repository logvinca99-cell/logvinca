// 넥스트블랙 검은 고양이. <div class="cat" data-v="peek|crown|happy|face|wink"></div>
(function () {
  const K = '#0B0B0B', L = '#D7FF3E', P = '#FF8FB1';
  const eyes = (y, happy) => happy
    ? `<path d="M42 ${y + 2} Q56 ${y - 14} 70 ${y + 2}" fill="none" stroke="${L}" stroke-width="7" stroke-linecap="round"/><path d="M90 ${y + 2} Q104 ${y - 14} 118 ${y + 2}" fill="none" stroke="${L}" stroke-width="7" stroke-linecap="round"/>`
    : `<ellipse cx="56" cy="${y}" rx="15" ry="11" fill="${L}"/><ellipse cx="104" cy="${y}" rx="15" ry="11" fill="${L}"/><ellipse cx="56" cy="${y}" rx="3.6" ry="10" fill="${K}"/><ellipse cx="104" cy="${y}" rx="3.6" ry="10" fill="${K}"/>`;
  const nose = y => `<path d="M74 ${y} L86 ${y} L80 ${y + 7}Z" fill="${P}"/>`;
  const whisk = y => `<g stroke="${K}" stroke-width="3" stroke-linecap="round"><path d="M14 ${y} L-6 ${y - 4}"/><path d="M14 ${y + 9} L-6 ${y + 12}"/><path d="M146 ${y} L166 ${y - 4}"/><path d="M146 ${y + 9} L166 ${y + 12}"/></g>`;
  const peek = (happy) => `<path d="M22 110 C14 70 18 40 28 6 L58 34 C72 30 88 30 102 34 L132 6 C142 40 146 70 138 110Z" fill="${K}"/>
    <path d="M36 26 L52 38 L40 46Z M124 26 L108 38 L120 46Z" fill="${P}"/>${eyes(70, happy)}${nose(86)}${whisk(84)}`;
  const crown = `<g transform="translate(80 -2)"><path d="M-34 0 L-38 -30 L-18 -14 L0 -36 L18 -14 L38 -30 L34 0Z" fill="${L}" stroke="${K}" stroke-width="5" stroke-linejoin="round"/><circle cx="0" cy="-36" r="5" fill="${P}" stroke="${K}" stroke-width="3"/></g>`;
  const face = `<path d="M26 74 L30 6 L74 36Z M134 74 L130 6 L86 36Z" fill="${K}"/><path d="M38 52 L40 24 L60 38Z M122 52 L120 24 L100 38Z" fill="${P}"/>
    <ellipse cx="80" cy="88" rx="66" ry="58" fill="${K}"/>${eyes(86, false)}${nose(104)}${whisk(102)}`;
  const V = {
    peek: ['0 0 160 110', peek(false)], happy: ['0 0 160 110', peek(true)],
    crown: ['0 -44 160 154', peek(true) + crown], face: ['0 0 160 150', face],
  };
  for (const el of document.querySelectorAll('.cat')) {
    const [vb, g] = V[el.dataset.v] || V.peek;
    el.innerHTML = `<svg viewBox="${vb}" style="display:block;width:100%;height:auto;overflow:visible">${g}</svg>`;
  }
})();
