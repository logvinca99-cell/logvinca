window.PG={
wave:(W,H,amp,len,col,op=1,ph=0)=>{let d=`M0,${H}`;for(let x=0;x<=W;x+=4){d+=` L${x},${(H*.5+Math.sin((x/len)*Math.PI*2+ph)*amp).toFixed(1)}`}d+=` L${W},${H}Z`;return `<path d="${d}" fill="${col}" opacity="${op}"/>`},
// 결이: 물결 캐릭터
gyeol:()=>`<svg viewBox="0 0 160 130"><path d="M14 112 C10 60 40 16 92 16 C126 16 150 40 146 68 C142 90 118 96 108 82 C100 70 112 58 122 64 C116 48 98 42 84 50 C64 62 66 96 92 112Z" fill="#0F8C86"/><path d="M14 112 C10 60 40 16 92 16" fill="none" stroke="#7FD6CF" stroke-width="6" stroke-linecap="round" opacity=".7"/>
 <ellipse cx="44" cy="76" rx="6" ry="8" fill="#fff"/><ellipse cx="66" cy="70" rx="6" ry="8" fill="#fff"/><ellipse cx="45" cy="78" rx="3" ry="4" fill="#16302D"/><ellipse cx="67" cy="72" rx="3" ry="4" fill="#16302D"/>
 <ellipse cx="38" cy="92" rx="6" ry="3.5" fill="#FF9EB0" opacity=".8"/><ellipse cx="76" cy="86" rx="6" ry="3.5" fill="#FF9EB0" opacity=".8"/><path d="M52 88 Q57 93 62 88" fill="none" stroke="#fff" stroke-width="3" stroke-linecap="round"/><path d="M6 112 H120" stroke="#0F8C86" stroke-width="8" stroke-linecap="round"/></svg>`,
// 푸른이: 고래 사장님
whale:()=>`<svg viewBox="0 0 200 150"><path d="M100 22 C96 8 86 4 80 8 M100 22 C104 6 116 4 122 10 M100 22 C100 12 100 6 100 2" fill="none" stroke="#fff" stroke-width="6" stroke-linecap="round"/>
 <path d="M24 92 C24 52 60 30 104 30 C150 30 176 58 176 92 C176 122 150 138 104 138 C60 138 24 126 24 92Z" fill="#1C7F93"/><path d="M28 104 C40 128 70 138 104 138 C140 138 168 126 174 104 C150 116 60 118 28 104Z" fill="#DFF6F8"/>
 <path d="M176 84 C188 72 196 70 198 78 C196 90 186 96 176 98Z" fill="#1C7F93"/>
 <ellipse cx="76" cy="80" rx="7" ry="9" fill="#0E3640"/><ellipse cx="124" cy="80" rx="7" ry="9" fill="#0E3640"/><circle cx="78" cy="77" r="2.6" fill="#fff"/><circle cx="126" cy="77" r="2.6" fill="#fff"/>
 <ellipse cx="62" cy="98" rx="9" ry="5" fill="#FF9EB0" opacity=".75"/><ellipse cx="138" cy="98" rx="9" ry="5" fill="#FF9EB0" opacity=".75"/><path d="M92 96 Q100 104 108 96" fill="none" stroke="#0E3640" stroke-width="4" stroke-linecap="round"/></svg>`,
crackle:(W,H,seed=3)=>{let s=seed;const R=()=>(s=(s*9301+49297)%233280)/233280;let p='';for(let i=0;i<14;i++){let x=R()*W,y=R()*H,d=`M${x.toFixed(0)},${y.toFixed(0)}`;for(let k=0;k<3;k++){x+=(R()-.5)*120;y+=(R()-.5)*90;d+=` L${x.toFixed(0)},${y.toFixed(0)}`}p+=`<path d="${d}" fill="none" stroke="#fff" stroke-width="${(0.6+R()*0.8).toFixed(1)}" opacity="${(.18+R()*.25).toFixed(2)}"/>`}return `<svg viewBox="0 0 ${W} ${H}" style="position:absolute;inset:0;width:100%;height:100%">${p}</svg>`},
};
