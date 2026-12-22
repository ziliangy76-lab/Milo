"use strict";

// 专注面板的星球。只在控制台可见时绘制。
function startOrbit(sun) {
const reduced=matchMedia("(prefers-reduced-motion: reduce)");
const TAU=2*Math.PI;
const randomizer=seed=>()=>{seed=seed*16807%2147483647;return seed/2147483647};
const stops=(gradient,colors)=>{colors.forEach((color,i)=>gradient.addColorStop(i/(colors.length-1),color));return gradient};
function halo(g,x,y,r,...colors){
  g.fillStyle=stops(g.createRadialGradient(x,y,0,x,y,r),colors);
  g.fillRect(x-r,y-r,2*r,2*r);
}
function disc(g,x,y,r,fill){
  g.beginPath();g.arc(x,y,r,0,TAU);g.fillStyle=fill;g.fill();
}
function shine(g,x,y,r,color) {
  g.save();g.translate(x,y);g.beginPath();g.moveTo(0,-r);
  for(let i=0;i<4;i++){g.quadraticCurveTo(r*.105,-r*.105,r,0);g.rotate(TAU/4)}
  g.fillStyle=color;g.fill();g.restore();
}
const g=sun.getContext("2d"),dustSeed=randomizer(257);
const dust=Array.from({length:125},()=>[dustSeed()*194-97,dustSeed()*130-65,.27+.8*dustSeed(),dustSeed()*TAU]);
const gold="#ffe7a4";
function gyro(t){
  g.setTransform(2,0,0,2,204,166);g.clearRect(-102,-83,204,166);
  const breathe=Math.sin(t*1.7);
  halo(g,0,0,81,"#ffb13f84","#d580222e","#936b3a12","#16253d00");
  g.fillStyle="#ffd48d";
  for(const [x,y,r,rate]of dust){
    g.globalAlpha=(.48+.34*Math.sin(t*1.8+rate))*(1-Math.min(1,Math.hypot(x,y)/109));
    g.fillRect(x,y+Math.sin(t*.6+rate)*2,r,r);
  }
  g.globalAlpha=1;
  g.save();g.rotate(t*.08);
  for(let i=0;i<3;i++){
    g.beginPath();g.arc(0,0,51+i*4,.28+i*1.77,1.68+i*1.77);
    g.lineWidth=i===2?1.3:.7;g.strokeStyle="#fcd8a04f";g.stroke();
  }
  for(let j=0;j<96;j++){
    const a=TAU*j/96,x=Math.cos(a),y=Math.sin(a),r=j%8===0?59:56;
    g.beginPath();g.moveTo(x*54,y*54);g.lineTo(x*r,y*r);
    g.strokeStyle=j%8===0?"#ffda90a3":"#fff1c450";g.lineWidth=.72;g.stroke();
  }
  g.restore();
  function orbit(i,front){
    const radius=[76,68,53][i];
    const tilt=[-.39,-.24,1.04][i]+.06*Math.sin(t*.68+i),depth=[.27,.39,.52][i]+.05*Math.sin(t*.72+i);
    g.save();g.rotate(tilt);
    g.beginPath();g.ellipse(0,0,radius,radius*depth,0,front?0:Math.PI,front?Math.PI:TAU);
    g.lineWidth=i===0?1.45:.67;g.strokeStyle=i===0?"#ffde82":i===1?"#ffc76db0":"#ffda8c91";
    if(i===2)g.setLineDash([1.2,3.3]);
    g.shadowColor="#ff8b1d";g.shadowBlur=i===0?7:2;g.stroke();g.shadowBlur=0;
    for(let j=0;j<7;j++){
      const a=t*(.51+i*.19)+j*TAU/7+i*1.4+.22;
      const z=Math.sin(a);
      if((z>0)!==front)continue;
      const x=radius*Math.cos(a),y=radius*z*depth;
      if(!j){
        halo(g,x,y,10,"#ffed9ebf","#ffb12f50","#ffa51c00");
        disc(g,x,y,i===0?2.9:1.75,"#fffdda");
      }else disc(g,x,y,.86+.39*z,"#fff7c6");
    }
    g.restore();
  }
  for(let i=0;i<3;i++)orbit(i,false);
  const r=36+breathe*.7;
  const light=g.createRadialGradient(-9,-13,1,0,0,r);
  ["#fff4b9","#ffd560","#f79b22","#cf661c","#a54613","#ffae32","#ffeaa3"].forEach((s,i)=>light.addColorStop([0,.32,.63,.79,.92,.98,1][i],s));
  disc(g,0,0,r,light);
  g.strokeStyle="#fff8c1";g.shadowColor="#fa9817";g.shadowBlur=8;g.lineWidth=.8;g.stroke();g.shadowBlur=0;
  g.save();g.clip();g.rotate(-.44);
  g.lineWidth=.5;g.strokeStyle="#ffebac7a";
  for(let i=0;i<9;i++){
    const theta=i*Math.PI/9+t*.26;
    g.beginPath();g.ellipse(0,0,r*Math.abs(Math.cos(theta)),r,0,Math.sin(theta)>=0?Math.PI/2:-Math.PI/2,Math.sin(theta)>=0?Math.PI*1.5:Math.PI/2);
    g.stroke();
  }
  for(let i=-4;i<=4;i++){
    const y=i*6.8,x=Math.sqrt(r*r-y*y);
    g.beginPath();g.ellipse(0,y,x,x*.19,0,0,Math.PI);g.stroke();
  }
  g.rotate(.44);
  halo(g,0,-1,32,"#fffcda","#ffd76da8","#ffc54a00");
  for(let i=0;i<80;i++){
    const theta=i*2.4+t*.4,lat=Math.acos(1-2*(i+.5)/80);
    if(Math.sin(theta)>0)disc(g,.98*r*Math.cos(theta)*Math.sin(lat),.98*r*Math.cos(lat),.85,"#fffbddcf");
  }
  g.restore();
  for(let i=2;i>=0;i--)orbit(i,true);
  g.save();g.shadowColor="#fff1b3";g.shadowBlur=16;shine(g,0,-1,24+breathe*1.7,"#fffce0");g.restore();
  shine(g,-52,-32,5,gold);shine(g,45,32,3.5,"#fff");
}
let last=-100,raf=0;
function animate(ms){
  raf=0;
  if(document.hidden)return;
  const still=reduced.matches;
  if(sun.offsetWidth&&(still||ms-last>42)){gyro(still?1.3:ms/1000);last=ms}
  if(!still)raf=requestAnimationFrame(animate);
}
function wake(){cancelAnimationFrame(raf);last=-100;animate(performance.now())}
document.addEventListener("visibilitychange",wake);
reduced.addEventListener("change",wake);
new ResizeObserver(wake).observe(sun);
  wake();
}
