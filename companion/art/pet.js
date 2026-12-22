"use strict";
// Qt 只传递相对光标坐标、窗口位移和行为状态，动画在本地运行。
const sky = document.body;
const find = selector => document.querySelector(selector);
const anchor = find(".stage");
const move = find(".mi-move");
const settings = {tracking: 100, breeze: 100, blink: true};
let paused = false;
let hop;
const reduced=matchMedia("(prefers-reduced-motion: reduce)");
const bound=(n,a=0,b=1)=>Math.max(a,Math.min(n,b));
const tau=Math.PI*2;
let seed=291;
function random(){seed=seed*16807%2147483647;return seed/2147483647}

// 光球形态
const canvas=find(".mi-orb"),ctx=canvas.getContext("2d");
const colorStops=(v,colors)=>{colors.forEach((c,i)=>v.addColorStop(i/(colors.length-1),c));return v};
const glow=(x,y,r,colors)=>colorStops(ctx.createRadialGradient(x,y,0,x,y,r),colors);
function dot(x,y,r,fill){
  ctx.fillStyle=fill;ctx.beginPath();ctx.arc(x,y,r,0,tau);ctx.fill();
}
function star(x,y,r,a){
  ctx.save();ctx.translate(x,y);ctx.rotate(a);ctx.fillStyle="#fff9df";ctx.beginPath();ctx.moveTo(0,-r);
  for(let n=0;n<4;n++){ctx.quadraticCurveTo(.11*r,-.13*r,r,0);ctx.rotate(Math.PI/2)}
  ctx.fill();ctx.restore();
}
function orbit(t,front,n){
  const r=n===0?273:n===1?244:289;
  const angle=[-.36,-.36,1.06][n]+.14*Math.sin(t*.52+n*.1);
  const incline=[.245,.245,.27][n]+.08*Math.sin(t*.73);
  ctx.save();ctx.rotate(angle);
  function point(theta){
    const z=Math.sin(theta)*Math.sqrt(1-incline*incline),k=1/(1-z*.1);
    return [Math.cos(theta)*r*k,Math.sin(theta)*r*incline*k,z];
  }
  ctx.beginPath();
  for(let i=0;i<=128;i++){
    const [x,y]=point((i/128+(front?0:1))*Math.PI);
    if(i===0)ctx.moveTo(x,y);else ctx.lineTo(x,y);
  }
  ctx.lineWidth=n===0?4:1.4;ctx.strokeStyle=n===0?"#fff4b4":n===1?"#ffda7e":"#ffe1a881";
  if(n===2){ctx.setLineDash([4,8]);ctx.lineDashOffset=-29*t}
  ctx.shadowColor="#ffb140";ctx.shadowBlur=n===0?10:4;ctx.stroke();
  ctx.shadowBlur=0;
  for(let j=0;j<11;j++){
    const [x,y,z]=point(t*(.96-n*.15)+j*tau/11+n*1.72);
    if((z>=0)!==front)continue;
    if(j===0){
      dot(x,y,38,glow(x,y,38,["#fffde7","#ffb54090","#ffa33700"]));
      star(x,y,n===0?18:11,t*.3);
    }else dot(x,y,1.45+z,"#fff4cd");
  }
  ctx.restore();
}
function drawOrb(t){
  ctx.setTransform(1,0,0,1,360,360);ctx.clearRect(-360,-360,720,720);
  const pulse=Math.sin(2*t);
  dot(0,0,350,glow(0,0,350,["#ffb62bf2","#fa962392","#ff963700"]));
  for(let i=0;i<3;i++)orbit(t,false,i);
  const pearl=ctx.createRadialGradient(-40,-63,9,0,0,182);
  ["#fff3ad","#ffd15c","#efa11a","#b75a0e","#94400b","#e88b28","#fff1ac"].forEach((v,i)=>pearl.addColorStop([0,.27,.49,.71,.84,.94,1][i],v));
  dot(0,0,182,pearl);
  ctx.beginPath();ctx.arc(0,0,182,0,tau);ctx.strokeStyle="#fff2bd";ctx.lineWidth=3;ctx.stroke();
  ctx.save();ctx.clip();
  for(let k=0;k<92;k++){
    const lat=Math.acos(1-2*(k+.5)/92),angle=2.39996*k+t*.49;
    const x=Math.sin(lat)*Math.cos(angle),y=Math.cos(lat),z=Math.sin(lat)*Math.sin(angle);
    if(z<0)continue;
    dot(173*x,173*y,1+1.6*z,"#fffccaaf");
  }
  ctx.beginPath();ctx.ellipse(-76,-111,58,18,-.52,0,tau);ctx.fillStyle="#fffbe085";ctx.fill();
  dot(17,-10,144,glow(17,-10,144,["#fff9e8","#ffdb54b5","#ffe66500"]));
  ctx.shadowColor="#fffbd8";ctx.shadowBlur=19;
  star(8,0,110+pulse*9,.07*Math.cos(t));
  ctx.restore();
  for(let i=2;i>=0;i--)orbit(t,true,i);
}
let orbFrame=0,last=0;
function orbLoop(now){
  if(sky.dataset.pose!=="orb"||paused)return;
  if(reduced.matches||now-last>32){drawOrb(reduced.matches?1.5:now/1000);last=now}
  if(!reduced.matches&&!paused)orbFrame=requestAnimationFrame(orbLoop);
}
function toggleAnimation(){
  cancelAnimationFrame(orbFrame);
  if(sky.dataset.pose==="orb"){last=-100;orbLoop(performance.now())}
}
reduced.addEventListener("change",toggleAnimation);

// 四个姿态的眼眶、眼睑、发束关节都使用原画单格的 627 × 627 坐标。
function makeCompanion(){
  const host=find(".mi-frames"),surface=find(".mi-live");
  const sheets={milo:find(".mi-atlas"),snow:new Image(),"snow-tech":new Image()};
  sheets.snow.src="snow.png";
  sheets["snow-tech"].src="snow-tech.png";
  let atlas=sheets.milo;
  const g=surface.getContext("2d",{alpha:true}),pad=24,S=627;
  const eyes={
    left:{
      rim:[219.2,248.1,235,239.7,263.2,236.9,290.4,246.9],
      shut:[217.8,253,237,267.5,259,267,288.2,257],
      bottom:"L286.8 257.2 Q270 259.8 254 265.6 Q242 270.2 235 264.5 Q225.2 257.1 219.2 248.1Z",
      area:"M215 250 L244 228 Q261 226 276 233 L272 245 Q282 239 286 234 L293 244 L288 259 Q260 269 235 274 L218 259Z",
      fringe:"M196 239Q222 235 241 224L235 235Q228 246 214 256Z M271 244Q279 231 278 220L288 222Q284 235 271 244Z",
      center:[262.4,246.4,22.6,22.7,2.8,2.5],tilt:-.29,hand:-1,
      range:[13.7,8.6,5.4,6.4]
    },
    right:{
      rim:[335.5,237.5,354,220.6,381.5,207.9,407.8,206.2],
      shut:[337.7,239.7,361,245.3,389,238.1,407.3,219.6],
      bottom:"C406.7 222 402.8 231.5 393.4 235.5 Q389.2 237 381 237.5 L351.1 241.8 Q340 244 335.5 237.5Z",
      area:"M331 237 Q345 214 371 201 L389 189 L392 193 L408 181 L409 194 L418 192 Q416 201 411 223 Q407 236 393 241 L346 247 L333 244Z",
      center:[371.2,220.2,21.7,27.2,0,4.1],tilt:-.22,hand:1,
      range:[11.7,11.8,6.7,6.9]
    },
    single:{
      rim:[229.9,250.4,246.1,241.8,274.6,237.7,300.2,245.9],
      shut:[231.4,255,249,270.5,274,267.2,298.4,255.1],
      bottom:"L298.9 254.4 Q279 260 263 265.7 Q254 269.8 248 266.5 Q239.2 262.7 229.9 250.4Z",
      center:[272.8,246.4,22,22.9,3.4,1.6],tilt:-.28,hand:-1,
      range:[13.3,9,5.5,6.5]
    },
    focusL:{
      rim:[243.2,266.6,264,261.5,297.2,253.3,321.7,259.8],
      shut:[244,272,266,289,291,285,315,273],
      bottom:"Q315.5 266 315.2 273.3 Q295 278.3 276 282.8 Q261 287.7 251 278.4 Q245.7 273.6 243.2 266.6Z",
      area:"M241 271 L267 248 C275 245 299 245 315 249 L330 259 L321 276 L266 292 L246 284Z",
      fringe:"M224 261Q253 250 272 241L262 253 240 270Z",
      center:[296.6,268.3,19.6,23,2.2,-.3],tilt:-.14,hand:-1,
      range:[12,6.3,5.5,5.8]
    },
    focusR:{
      rim:[362.8,254.8,376,237.6,405,224.2,418.5,219.1],
      shut:[363.5,257,382,264,404,253,414.5,233.5],
      bottom:"Q416.3 245 405.2 253.4 Q393.5 257.6 377.2 259.5 Q365.6 262.1 362.8 254.8Z",
      area:"M360 262 Q362 234 399 214 L414 200 416 205 428 196 419 235 410 257 375 265Z",
      center:[392.7,243.4,15.6,25.5,-1,1.3],tilt:.13,hand:1,
      range:[9.4,6.5,6,6.2]
    }
  };
  for(const e of Object.values(eyes)){
    const r=e.rim;
    e.window=new Path2D("M"+r.slice(0,2).join(" ")+" C"+r.slice(2).join(" ")+e.bottom);
    if(e.area)e.skin=new Path2D(e.area);
    if(e.fringe)e.bangs=new Path2D(e.fringe);
  }
  const darkProfiles={
    idle:{tile:[0,0],pair:[eyes.left,eyes.right],center:[316,235],pivot:[120,343],
      cut:"M-8 370 L97 370 Q114 362 119 342 C153 340 187 364 183 393 Q177 410 199 434 L226 452 C180 480 156 499 152 537 L148 558 L-8 574Z",
      keep:"M-8 370 L97 370 Q114 362 119 342 C155 341 195 361 190 396 Q185 410 199 428 Q197 462 171 479 C144 498 149 503 146 527 Q145 551 110 555 L-8 574Z",
      core:"M119 341 C148 328 207 350 255 414 L253 521 Q170 497 125 517Z",
      tip:[84,493],root:[119,344]},
    happy:{tile:[627,0],pair:[eyes.single],center:[325,237],pivot:[116,346],
      cut:"M-6 369 L92 369 Q107 364 115 345 Q153 362 151 387 Q152 406 193 419 L208 451 Q154 479 159 533 L157 568 L-6 572Z",
      keep:"M-6 369 L92 369 Q107 364 115 345 Q168 369 161 386 L197 411 Q196 449 171 471 C150 489 157 507 154 523 Q151 553 108 555 L-6 572Z",
      core:"M115 344 C170 337 225 350 248 416 L241 528 Q172 486 121 510Z",
      tip:[69,504],root:[116,345]},
    think:{tile:[0,627],pair:[eyes.focusL,eyes.focusR],center:[342,258],pivot:[121,377],
      cut:"M-8 381 H106 L122 375 Q152 356 176 397 L179 428 L224 462 C171 487 145 492 146 544 L144 572 L-8 582Z",
      keep:"M-8 381 H106 L122 375 Q155 350 182 386 L191 423 Q199 453 165 478 C139 495 145 500 141 529 Q137 560 107 565 L-8 582Z",
      core:"M120 374 C139 331 233 343 240 426 L236 524 Q169 495 117 520Z",
      tip:[83,506],root:[123,374]},
    sleep:{tile:[627,627],pair:[],center:[321,245],pivot:[118,336],
      cut:"M-6 343 H102 L118 334 Q153 340 165 373 L156 405 L214 460 Q153 496 146 542 L141 574 L-6 580Z",
      keep:"M-6 343 H102 L118 334 Q170 336 177 374 L164 402 Q176 468 158 487 C139 505 145 516 139 540 Q133 558 102 560 L-6 580Z",
      core:"M116 333 C167 312 218 359 250 400 L231 525 Q164 494 121 514Z",
      tip:[79,507],root:[118,336]}
  };
  for(const p of Object.values(darkProfiles)){
    p.base=new Path2D("M0 0H627V627H0Z "+p.cut);
    p.tail=new Path2D(p.keep);
    p.back=new Path2D(p.core);
  }
  const rigs={milo:darkProfiles,snow:snowProfiles(false),"snow-tech":snowProfiles(true)};
  let profiles=darkProfiles;
  function line(x0,y0,x1,y1,colors){
    return colorStops(g.createLinearGradient(x0,y0,x1,y1),colors);
  }
  function oval(x,y,rx,ry,angle,fill){
    g.beginPath();g.ellipse(x,y,rx,ry,angle,0,tau);g.fillStyle=fill;g.fill();
  }
  function blinkLid(e,b){
    if(!e.skin||b<=.001)return;
    const u=e.rim.map((v,i)=>v+(e.shut[i]-v)*b);
    const [x,y,a,c,d,f,z,h]=u;
    g.save();g.clip(e.skin);
    if(b<.96){
      g.beginPath();g.moveTo(x-14,y-120);g.lineTo(z+17,h-120);g.lineTo(z+17,h);
      g.lineTo(z,h);g.bezierCurveTo(d,f,a,c,x,y);g.lineTo(x-14,y);g.closePath();g.clip();
    }
    g.fillStyle=line(x,y-23,z,h+19,profiles===darkProfiles?
      ["#ffdcc6","#ffdfcb","#ffe0cb"]:["#ffe4db","#ffede7","#ffd9cd"]);
    g.fillRect(x-21,y-100,135,175);
    g.beginPath();g.moveTo(x-7,y+1);g.bezierCurveTo(a,c,d,f,z+6,h-2);
    g.lineWidth=8;g.lineCap="round";g.strokeStyle="#e78c793d";g.stroke();
    if(e.bangs){g.fillStyle="#392024";g.fill(e.bangs)}
    g.restore();
    const sign=e.hand,w=4.7+4*(1-b);
    g.save();g.beginPath();g.moveTo(x-(sign<0?7:0),y-(sign<0?6:0));
    g.bezierCurveTo(a,c-w*1.35,d,f-w*1.35,z+(sign>0?6:0),h-(sign>0?9:0));
    g.bezierCurveTo(d+2,f+2,a,c+2,x-(sign<0?7:0),y-(sign<0?6:0));
    g.fillStyle="#250e15";g.fill();
    const point=(t,i)=>u[i]*(1-t)**3+3*u[i+2]*t*(1-t)**2+3*u[i+4]*t*t*(1-t)+u[i+6]*t**3;
    for(const t of sign===1?[.77,.87]:[.13,.22]){
      let px=point(t,0),py=point(t,1)-2;
      g.beginPath();g.moveTo(px-2,py);
      g.quadraticCurveTo(px,py-1,px+sign*6,py+(b*8-4));g.lineTo(px+2,py-1);
      g.fill();
    }
    g.restore();
  }
  function drawEye(e,fx,fy,blink){
    const [sx,sy,rx,ry,dx,dy]=e.center,[neg,pos,up,down]=e.range;
    const ox=fx*(fx<0?neg:pos),oy=fy*(fy<0?up:down);
    const x=sx+ox,y=sy+oy,px=x+dx,py=y+dy;
    g.save();g.clip(e.window);
    g.fillStyle=line(sx-4,sy-6,sx,sy+16,["#ead4c9","#fff8f3","#fffcf4"]);
    g.fillRect(sx-66,sy-57,138,113);
    oval(x,y,rx,ry,e.tilt,"#371222");
    const pigment=line(x-3,y-8,x+4,y+19,["#370b1c","#76132c","#bc2a45","#ed5360","#fe8583"]);
    oval(x,y,rx-1.55,ry-1.5,e.tilt,pigment);
    g.save();g.clip();
    oval(px-4,py+14,rx*.69,ry*.33,e.tilt,"#ff626f58");
    oval(px,py,rx*.195,ry*.34,e.tilt,"#44081f");
    oval(px,py-1,rx*.114,ry*.261,e.tilt,"#260b18");
    g.restore();
    const r=e.rim;
    g.beginPath();g.moveTo(r[0],r[1]);g.bezierCurveTo(...r.slice(2));
    g.strokeStyle="#47122135";g.lineWidth=14;g.stroke();
    g.strokeStyle="#3c0c1970";g.lineWidth=2.5;g.stroke();
    oval(px-2.2-ox*.12,py-3.7-oy*.1,1.82,3.94,e.tilt-.1,"#fff9e8");
    oval(px+6.2-ox*.12,py+6.8-oy*.1,1.18,1.5,0,"#ff9ca7");
    g.restore();
    blinkLid(e,blink);
  }
  const aim={x:0,y:0,inFrame:false,since:0},sight={x:0,y:0};
  const curl={a:0,v:0},tip={a:0,v:0},flyaway={a:0,v:0};
  let shift=0;
  function swing(piece,force,frequency,damping,dt){
    const restoring=frequency*frequency*(force-Math.sin(piece.a));
    piece.v+=(restoring-2*damping*frequency*piece.v)*dt;
    piece.a+=piece.v*dt;
    piece.a=bound(piece.a,-.19,.19);
  }
  function advanceHair(t,dt,profile,box){
    // 窗口在桌面移动时，给三段发束不同的初速度。
    const samplingShift=shift/Math.max(1,box.width);
    shift=0;
    const inertia=bound(samplingShift*3.7,-.34,.34);
    const gain=settings.breeze/100*(profile===profiles.sleep ? .54 : 1)*(reduced.matches?0:1);
    const wind=gain*(.066*Math.sin(1.98*t+.4)+.022*Math.sin(3.02*t-.5)+.016*Math.sin(.86*t+1.72));
    if(!gain){for(const p of [curl,tip,flyaway])p.a=p.v=0;return}
    curl.v+=inertia;tip.v+=inertia*.46;flyaway.v+=inertia*.7;
    const passes=Math.max(1,Math.ceil(dt*120));
    for(let i=0;i<passes;i++){
      const step=dt/passes;
      swing(curl,wind,6.3,.61,step);
      swing(tip,curl.a*1.45+.021*gain*Math.sin(3.25*t+.8),5.7,.54,step);
      swing(flyaway,.8*tip.a+gain*(.04*Math.sin(2.54*t-2.3)+.018*Math.cos(3.14*t)),5.8,.6,step);
    }
  }
  function looseHair(p){
    const [x,y]=p.root,[tx,ty]=p.tip;
    const w=curl.a*95,m=tip.a*118,h=flyaway.a*104;
    const blush=line(x,y,tx-60-h,ty,["#241216","#492325","#a4583f","#2d171b"]);
    g.save();g.lineJoin="round";
    g.lineWidth=1.35;g.strokeStyle="#1b0d12";g.fillStyle=blush;
    g.beginPath();g.moveTo(x+10,y-6);
    g.bezierCurveTo(x-12-w,y+58,24-m,y+4,14-m,ty-61+h*.32);
    g.bezierCurveTo(4-m,ty-20+h*.27,27-h,ty+18-h*.3,tx-18-h,ty+15-h*.15);
    g.bezierCurveTo(27-h,ty+13-h*.3,9-m,ty-28+h*.27,21-m,ty-60+h*.32);
    g.bezierCurveTo(35-m,y+11,115-w,y+55,x+17,y-3);
    g.fill();g.stroke();
    g.lineWidth=1.0;g.strokeStyle="#df96719c";g.beginPath();
    g.moveTo(x-34-w,y+25);g.bezierCurveTo(43-m,y+35,13-m,ty-88+h*.4,13.5-m,ty-57+h*.32);g.stroke();
    g.fillStyle="#311a1c";g.strokeStyle="#1c0f13";g.lineWidth=1.4;
    g.beginPath();g.moveTo(175,116);
    g.bezierCurveTo(128,210,42-w*.33,206,43-w*.67,272-m*.32);
    g.bezierCurveTo(43-m*.68,310-h*.57,58-h,326-h*.42,86-h,326-h*.3);
    g.bezierCurveTo(51-h,318-h*.49,45-m*.67,292-h*.49,50-w*.67,267-m*.32);
    g.bezierCurveTo(60-w*.4,214,137,203,179,135);
    g.fill();g.stroke();
    g.restore();
  }
  function paintHair(p){
    const tile=()=>g.drawImage(atlas,p.tile[0],p.tile[1],S,S,0,0,S,S);
    if(profiles!==darkProfiles){
      snowHair(g,p,tile,curl,tip,flyaway,line);
      return;
    }
    const angle=.15*Math.tanh(curl.a/.15),lowerEdge=132-170*angle;
    g.save();
    g.beginPath();g.moveTo(100,300);g.lineTo(280,300);g.lineTo(280,540);
    g.lineTo(lowerEdge+4,540);g.bezierCurveTo(lowerEdge+2,505,lowerEdge,490,99,449);g.closePath();g.clip();
    g.fillStyle=line(110,360,184,483,["#4d2c28","#241417","#1f1116"]);g.fill(p.back);g.restore();
    looseHair(p);
    const [x,y]=p.pivot;
    g.save();
    g.translate(x,y);g.rotate(angle);g.translate(-x,-y);
    g.clip(p.tail);
    tile();g.restore();
    g.save();g.clip(p.base,"evenodd");tile();g.restore();
  }
  let raf=0,loaded=false,lastDraw=0,age=0;
  let nextBlink=2.6+Math.random()*1.45,blinkStart=-10,repeat=false;
  function blinkValue(mood){
    if(reduced.matches||!settings.blink||mood==="sleep"||mood==="happy"){
      blinkStart=-10;nextBlink=Math.max(nextBlink,age+1.3);return 0;
    }
    if(age>=nextBlink){
      blinkStart=age;
      repeat=!repeat&&Math.random()<.11;
      nextBlink=age+(repeat ? .39 : 3.15+Math.random()*3.62);
    }
    const delta=age-blinkStart;
    if(delta<0||delta>.223)return 0;
    const z=delta<.076?delta/.076:delta<.104?1:1-(delta-.104)/.119;
    return z*z*(3-2*z);
  }
  function focus(p,box,dt){
    const follow=aim.inFrame&&p.pair.length>0&&performance.now()-aim.since<2400;
    const dx=aim.x-box.left-box.width*p.center[0]/S;
    const dy=aim.y-box.top-box.height*p.center[1]/S;
    const soften=Math.max(55,box.width*.255);
    const dist=Math.sqrt(dx*dx+dy*dy+soften*soften);
    const attention=follow?(p===profiles.think ? .46 : 1)*settings.tracking/100:0;
    const factor=reduced.matches?1:1-Math.exp(-dt/(follow ? .062 : .21));
    sight.x+=(dx/dist*attention-sight.x)*factor;
    sight.y+=(dy/dist*attention-sight.y)*factor;
  }
  function frame(now,force=false){
    if(!loaded||(!force&&paused))return;
    const mood=sky.dataset.pose,p=profiles[mood];
    if(!p||(!force&&document.hidden))return;
    const elapsed=lastDraw?now-lastDraw:16;
    if(!force&&elapsed<(mood==="sleep"?62:30)){queue();return}
    const dt=bound(elapsed/1000,.001,.05);
    lastDraw=now;age+=dt;
    const box=move.getBoundingClientRect();
    if(!box.width)return;
    focus(p,box,dt);advanceHair(age,dt,p,box);
    const shut=blinkValue(mood);
    g.setTransform(1,0,0,1,pad,pad);g.clearRect(-pad,-pad,S+2*pad,S+2*pad);
    paintHair(p);
    for(const e of p.pair){
      if(profiles===darkProfiles)drawEye(e,sight.x,sight.y,shut);
      else snowEye(g,e,sight.x,sight.y,shut,oval,line,blinkLid);
    }
    if(!host.classList.contains("mi-ready"))host.classList.add("mi-ready");
    if(!reduced.matches)queue();
  }
  function queue(){
    if(!paused&&!raf&&loaded&&!document.hidden&&sky.dataset.pose!=="orb"){
      raf=requestAnimationFrame(now=>{raf=0;frame(now)});
    }
  }
  function refresh(){
    cancelAnimationFrame(raf);raf=0;
    if(!profiles[sky.dataset.pose]){
      host.classList.remove("mi-ready");shift=0;return;
    }
    if(loaded)frame(performance.now(),true);
  }
  // 窗口左上角是原点，鼠标坐标允许在窗口外或另一个显示器上。
  function point(x,y,travel) {
    aim.x=x;
    aim.y=y;
    aim.inFrame=true;
    aim.since=performance.now();
    shift+=travel;
    if(reduced.matches) {
      clearTimeout(rest);
      rest=setTimeout(()=>{ aim.inFrame=false;queue() },2450);
    }
    queue();
  }
  let rest;
  function dress(key){
    if(!Object.hasOwn(sheets,key)||key===sky.dataset.sheet)return;
    const changing=!!sky.dataset.sheet;
    atlas=sheets[key];
    profiles=rigs[key];
    sky.dataset.sheet=key;
    refresh();
    if(changing&&sky.dataset.pose!=="orb")starVeil();
  }
  reduced.addEventListener("change",refresh);
  Promise.all(Object.values(sheets).map(img=>img.decode())).then(()=>{
    if(!g||Object.values(sheets).some(img=>img.naturalWidth!==1254||img.naturalHeight!==1254))return;
    loaded=true;
    connectToDesktop();
  });
  return {refresh,point,dress};
}

// 光球送出一圈金色星屑。轨道的前后半圈亮度、速度不同。
const magic=find(".mi-magic").getContext("2d");
let veilFrame=0;
function clearVeil(){
  cancelAnimationFrame(veilFrame);
  magic.clearRect(0,0,480,480);
}
function starVeil(){
  clearVeil();
  if(paused || reduced.matches || document.hidden)return;
  const begin=performance.now();
  const orb=find(".mi-bead").getBoundingClientRect(),box=anchor.getBoundingClientRect();
  const origin=[(orb.x+orb.width/2-box.x)*480/box.width,(orb.y+orb.height/2-box.y)*480/box.height];
  function sweep(now){
    const t=bound((now-begin)/570);
    magic.clearRect(0,0,480,480);
    if(t>=1 || paused || document.hidden)return;
    const gain=Math.sin(Math.PI*Math.sqrt(t));
    const x=origin[0]+(230-origin[0])*Math.min(t*4,1);
    const y=origin[1]+(224-origin[1])*Math.min(t*4,1);
    const aura=magic.createRadialGradient(x,y,1,x,y,72+t*340);
    aura.addColorStop(0,"#fff7c9dd");
    aura.addColorStop(.45,"#ffd98780");
    aura.addColorStop(1,"#ffc56700");
    magic.save();magic.globalAlpha=gain;
    magic.fillStyle=aura;magic.fillRect(0,0,480,480);
    magic.shadowColor="#fcb139";magic.shadowBlur=8;
    for(let i=0;i<32;i++){
      const q=i/32;
      const a=t*4.7+q*8.8;
      const depth=(1+Math.sin(a))*.5;
      const radius=(104+q*71)*Math.min(1,t*4+.18);
      const px=x+radius*Math.cos(a),py=y+(q-.45)*320+depth*48-t*72;
      magic.save();magic.translate(px,py);magic.rotate(.38*Math.sin(a));
      magic.globalAlpha=gain*(.36+.64*depth);
      magic.fillStyle=i%2?"#fff9d9":"#ffc959";
      const size=(i%4===0?17:7)*(.58+depth*.42)*gain;
      magic.beginPath();magic.moveTo(0,-size);
      for(let k=0;k<4;k++){
        magic.quadraticCurveTo(size*.12,-size*.12,size,0);
        magic.rotate(Math.PI/2);
      }
      magic.fill();magic.restore();
    }
    magic.restore();
    veilFrame=requestAnimationFrame(sweep);
  }
  veilFrame=requestAnimationFrame(sweep);
}
function burst(){
  const container=find(".mi-burst");
  container.replaceChildren();
  if(reduced.matches||paused)return;
  const r=anchor.offsetWidth;
  for(let i=0;i<11;i++){
    const ang=tau*(i/11)+.04;
    const part=document.createElement("i");
    part.style.width=bound(r*(.016+random()*.028),4,14)+"px";
    container.appendChild(part);
    const distance=r*(.115+random()*.07),x=Math.cos(ang)*distance,y=Math.sin(ang)*distance;
    let anim=part.animate([0,.22,.55,1].map((p,k)=>({
      offset:p,opacity:[0,1,.92,0][k],
      transform:"translate("+(x*(p+.21))+"px,"+(y*(p+.21)-p*(1-p)*r*.16)+"px) rotate("+p*92+"deg) scale("+[.5,1.25,.96,.18][k]+")"
    })),{duration:660+random()*360,delay:i*13,easing:"ease-out"});
    anim.onfinish=()=>part.remove();
  }
}
function pose(v,effects=false){
  sky.dataset.pose=v;find(".mi-burst").replaceChildren();
  toggleAnimation();companion.refresh();
  hop?.cancel();
  if(effects&&!reduced.matches&&v!=="orb"){
    const h=Math.min(14,anchor.offsetHeight*.05);
    const d=v==="happy"?-h:v==="sleep"?h*.38:-h*.42;
    hop=move.animate([{transform:"translateY(0)"},{transform:"translateY("+d+"px)",offset:.38},{transform:"translateY(0)"}],{duration:v==="sleep"?800:500,easing:"ease-in-out"});
  }
  if(v==="happy"&&effects)burst();
}
const companion=makeCompanion();

function setBehavior(mood,freeze){
  const changed=sky.dataset.pose!==mood;
  const restart=paused!==freeze;
  paused=freeze;
  sky.classList.toggle("paused",paused);
  if(paused) {
    hop?.cancel();
    clearVeil();
    find(".mi-burst").replaceChildren();
    cancelAnimationFrame(orbFrame);
  }
  if(mood==="orb")clearVeil();
  if(changed&&sky.dataset.sheet==="snow"&&mood!=="orb"&&sky.dataset.pose!=="orb"){
    starVeil();
  }
  if(changed||restart)pose(mood,changed&&!freeze);
}

function connectToDesktop(){
  new QWebChannel(qt.webChannelTransport, channel => {
    const bridge=channel.objects.desktop;
    bridge.position.connect(companion.point);
    bridge.appearance.connect(companion.dress);
    bridge.behavior.connect(setBehavior);
    bridge.ready();
  });
}
