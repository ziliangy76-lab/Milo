"use strict";

// 同一张白毛脸的两套装束。眼睑沿原画轮廓裁切，给眨眼的手指留出空间。
function snowProfiles(tech) {
  const left = {
    rim:[246,256,244,236,276,216,298,241],
    shut:[241,257,253,272,276,274,299,258],
    bottom:"Q304 246 300 261 Q275 276 264 273 Q245 271 246 256Z",
    area:"M226 257 Q239 245 230 234 L242 231 L244 217 L264 220 Q287 217 301 237 L303 264 Q279 279 254 276 L242 266Z",
    center:[278,251,22.4,23.1,1,0],tilt:-.31,hand:-1,range:[12,7.8,7.5,7.6]
  };
  const right = {
    rim:[347,224,350,207,387,191,404,221],
    shut:[347,236,364,247,391,241,404,226],
    bottom:"Q407 243 391 246 Q359 254 351 240 Q346 234 347 224Z",
    area:"M342 226 Q342 206 367 196 L377 184 L383 193 L401 190 L401 197 L420 208 L409 225 Q406 239 394 247 Q363 254 349 246Z",
    center:[375.5,225,22.7,23.7,-1,1],tilt:-.18,hand:1,range:[11.7,10.4,7.1,7.2]
  };
  const wink = {
    rim:[237,254,235,228,270,214,289,244],
    bottom:"L290 259 Q272 271 262 271 Q249 273 239 265 Q244 257 237 254Z",
    center:[269,249.5,21.6,23.6,1,0],tilt:-.35,hand:-1,range:[11.6,7.5,7.2,7.8],
    offset:tech?-6.8:0
  };
  const studyLeft = {
    rim:[264,263,265,239,300,224,321,244],
    shut:[263,266,277,282,300,279,320,266],
    bottom:"Q326 255 320 266 Q302 278 287 279 Q265 279 264 263Z",
    area:"M241 267 Q254 258 247 243 L264 239 L263 224 L276 227 Q304 222 325 238 L324 268 Q281 295 241 267Z",
    center:[302,255,23.9,24.2,-1,0],tilt:-.18,hand:-1,range:[13.8,7,7.2,7.4]
  };
  const studyRight = {
    rim:[365,231,367,203,397,196,411,218],
    shut:[366,237,380,254,400,247,412,228],
    bottom:"Q413 244 397 247 L379 250 Q365 249 365 231Z",
    area:"M361 230 Q361 204 377 198 L388 184 L390 194 L406 187 L413 197 L426 204 L413 229 Q405 257 373 252Z",
    center:[386,228,18.5,24,-1,0],tilt:-.18,hand:1,range:[9,8,7,6]
  };
  function profile(x,y,center,pair,dx,dy) {
    // dx / dy 是不同姿态左侧卷发根部的静态偏移量。
    for(const e of pair){
      const r=e.rim;
      e.window=new Path2D("M"+r.slice(0,2).join(" ")+" C"+r.slice(2).join(" ")+e.bottom);
      if(e.area)e.skin=new Path2D(e.area);
    }
    const front=new Path2D("M-40 358 L70 358 Q117 344 141 364 Q152 397 104 384 C92 406 100 432 135 441 Q186 455 169 499 L160 522 C150 541 174 552 187 526 L204 572 H-40Z");
    const mask = new Path2D();
    mask.addPath(front,new DOMMatrix().translate(dx,dy));
    const base = new Path2D("M0 0H627V627H0Z");
    base.addPath(mask);
    const tail=new Path2D();
    tail.addPath(new Path2D("M-40 358 L70 358 Q117 344 142 354 Q165 392 121 407 Q129 428 149 439 Q170 450 167 483 Q160 506 160 522 C149 542 177 550 186 528 L202 578 H-40Z"),new DOMMatrix().translate(dx,dy));
    return {tile:[x,y],center,pair,base,tail,dx,dy};
  }
  return {
    idle:profile(0,0,[325,237],[left,right],0,tech?4:0),
    happy:profile(627,0,[316,237],[wink],tech?-21:-14,0),
    think:profile(0,627,[339,242],[studyLeft,studyRight],-1,tech?-3:0),
    sleep:profile(627,627,[309,250],[],tech?-20:-15,tech?-4:0)
  };
}

// 桃金色渐变和反光点随视线移动，轮廓、上睫毛和下眼睑留在原位。
function snowEye(g,e,fx,fy,blink,oval,line,blinkLid) {
  const [sx,sy,rx,ry,dx,dy]=e.center;
  const [left,right,up,down]=e.range;
  const ox=fx*(fx<0?left:right),oy=fy*(fy<0?up:down);
  const x=sx+ox,y=sy+oy;
  g.save();
  if(e.offset)g.translate(e.offset,0);
  g.save();
  g.clip(e.window);
  g.fillStyle=line(sx,sy-16,sx,sy+13,["#c2b8c4","#fff9f5","#fffefb"]);
  g.fillRect(sx-56,sy-55,112,110);
  oval(x,y,rx,ry,e.tilt,"#692738");
  const color=line(x-3,y-ry*.85,x+4,y+ry,["#561d33","#a43346","#f86e5f","#ffa768","#ffe8af"]);
  oval(x,y,rx-1.4,ry-1.3,e.tilt,color);
  g.save();g.clip();
  oval(x+dx,y+dy,rx*.29,ry*.39,e.tilt,"#9d3345");
  oval(x+dx,y+dy+2,rx*.20,ry*.28,e.tilt,"#f37b69");
  oval(x+3,y+ry*.68,rx*.76,ry*.46,0,"#ffdc918c");
  oval(x-11,y+6,1.25,2.7,-.23,"#ffeda5");
  oval(x+13,y+8,1.65,2.3,.2,"#ffefbf");
  g.restore();
  g.beginPath();g.moveTo(e.rim[0],e.rim[1]);g.bezierCurveTo(...e.rim.slice(2));
  g.lineWidth=7;g.strokeStyle="#4d16393f";g.stroke();
  oval(x-2-ox*.15,y-10-oy*.17,5.2,5.3,0,"#fffdf9");
  oval(x-10-ox*.15,y-8-oy*.17,1.5,1.5,0,"#fffbeb");
  oval(x+6-ox*.15,y-9-oy*.17,1.05,1.04,0,"#fff9fc");
  g.restore();
  blinkLid(e,blink);
  g.restore();
}

function snowHair(g,p,tile,curl,tip,flyaway,line) {
  // 主卷发绕发根转动，后面的细发束沿两段迟滞的曲线摆动。
  const angle=.094*Math.tanh(curl.a/.12);
  const a=tip.a*90,b=flyaway.a*104;
  g.save();
  g.translate(p.dx,p.dy);
  g.fillStyle=line(107,350,151,508,["#ebdaea","#c99bb8","#b586a6"]);
  g.beginPath();g.moveTo(88,352);g.lineTo(163,348);g.lineTo(147,430);
  g.bezierCurveTo(175,448,169,484,160,510);
  g.lineTo(125-140*angle,506);g.lineTo(88,398);g.fill();
  g.strokeStyle="#794961";g.lineWidth=1.4;
  g.fillStyle=line(91,352,34,495,["#dfbad6","#fff7ff","#f3e5f8","#be95ae"]);
  g.beginPath();g.moveTo(94,353);
  g.bezierCurveTo(50-a,372,32-a,374,28-a,403);
  g.bezierCurveTo(18-b,449,11-b,480,59-b,489);
  g.bezierCurveTo(14-b,475,24-b,448,35-a,403);
  g.bezierCurveTo(41-a,373,74-a,366,110,355);g.fill();g.stroke();
  g.restore();
  const x=94+p.dx, y=354+p.dy;
  g.save();g.translate(x,y);g.rotate(angle);g.translate(-x,-y);
  g.clip(p.tail);tile();g.restore();
  g.save();g.clip(p.base,"evenodd");tile();g.restore();
}
