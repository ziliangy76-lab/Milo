"use strict";

// 这里只管理选中项和对话框。数据以 Python 事务的提交结果为准。
function setupManagement(root, act) {
  const q = selector => root.querySelector(selector);
  const page = q(".xo-mem"), events = q(".xo-log"), panel = q(".mm-dialog"), notice = q(".mm-notice");
  const html = value=>String(value).replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll(">","&gt;").replaceAll('"',"&quot;");
  const icon = (name,cls="")=>'<svg aria-hidden="true" class="'+cls+'"><use href="#mm-'+name+'"/></svg>';
  const badge = (name,hue)=>'<span class="mm-badge" style="--hue:'+hue+'">'+icon(name)+'</span>';
  const button = (action,label,ic="",cls="mm-action",key="")=>'<button type="button" data-do="'+action+'" class="'+cls+'" data-key="'+html(key)+'">'+(ic?icon(ic):"")+html(label)+'</button>';
  const iconButton = (action,label,ic,cls="",key="")=>'<button type="button" data-do="'+action+'" data-key="'+html(key)+'" aria-label="'+html(label)+'" title="'+html(label)+'" class="mm-icon '+cls+'">'+icon(ic)+'</button>';
  const colors={
    "学习习惯":["clock","#8bc4ff"],"长期目标":["target","#b7a2ff"],"个人偏好":["heart","#ffc47c"],
    "技术背景":["code","#7addc6"],"其他":["note","#bfcbeb"]
  };
  const control=(choice,heading,description,name,checked)=>'<label class="mm-switchrow">'+icon(name)+'<span class="mm-copy"><strong>'+heading+'</strong><small>'+description+'</small></span><input type="checkbox" role="switch" data-change="'+choice+'" aria-label="'+heading+'" '+(checked?"checked":"")+'></label>';
  const editRow=(name,label,value,action,ic="arrow")=>{
    const tag=action?"button":"div";
    return '<'+tag+' class="mm-linkrow" '+(action?'type="button" data-do="'+action+'"':'')+'><span class="mm-field">'+icon(name)+label+'</span><span class="mm-value">'+html(value)+(action?icon(ic):"")+'</span></'+tag+'>';
  };
  let state, memories=[], logs=[], selected="", expanded=null, incognito=false;
  let modal="", target=null, versionPage=0, toastTimer, jumpTo="", busy=false;
  const byId = id=>memories.find(m=>m.id===id);
  const picked = ()=>byId(selected);
  const lastUse = m=>logs.find(e=>m.last&&e.usedAt===m.last&&e.refs.includes(m.id));
  const canUse = m=>m.used&&!incognito;
  function dateText(raw){
    if(!raw)return "从未使用";
    const d=new Date(raw);
    if(Number.isNaN(+d))return raw;
    const today=new Date().toDateString()===d.toDateString();
    return (today?"今天":raw.slice(0,10))+" "+raw.slice(11,16);
  }
  function summary(){
    const count=memories.filter(canUse).length;
    delete notice.dataset.error;
    notice.dataset.feedback="false";
    notice.innerHTML=incognito?icon("incognito")+"无痕聊天 · 已暂停读写":icon("shield")+
      (state.tab==="log"?"本次最近 24 条 · 退出后清空":state.error?"记忆库暂不可用":"仅本机保存 · "+count+" 条记忆可用");
  }
  function feedback(message,error=false){
    clearTimeout(toastTimer);
    notice.dataset.feedback="true";
    notice.dataset.error=String(error);
    notice.innerHTML=(error?"":icon("check"))+html(message);
    toastTimer=setTimeout(summary,3100);
  }
  function memoryView(){
    const m=picked();
    const rows=memories.map(item=>{
      const desc=item.used?html(item.type):"已休眠";
      return '<button type="button" class="mm-choice" data-do="pick" data-key="'+html(item.id)+'" aria-pressed="'+(m===item)+'">'+
        badge(...(colors[item.type]||colors["其他"]))+'<span class="mm-copy"><strong>'+html(item.name)+'</strong><small>'+desc+'</small></span>'+
        (item.locked?icon("lock"):!item.used?icon("moon"):"")+'</button>';
    }).join("");
    const header='<div class="mm-grouphead"><h2>全部记忆 <span class="mm-total">'+memories.length+'</span></h2>'+iconButton("add","添加记忆","plus","mm-new")+'</div>';
    const count=memories.filter(i=>!i.used).length;
    const left='<section class="mm-catalog" aria-label="全部记忆">'+header+rows+
        '<div class="mm-side-count">'+(count?count+" 条已休眠":"")+'</div></section>';
    if(!m)return '<div class="mm-layout">'+left+'<div class="mm-empty">'+icon("orbit")+'<h3>还没有保存的记忆</h3>'+button("add","添加记忆","plus","mm-action mm-main")+'</div></div>';
    const linked=lastUse(m);
    const inUse=canUse(m);
    const status=incognito?"无痕聊天中":m.used?"Milo 可以使用":"已休眠";
    const details='<section class="mm-detail" aria-label="记忆详情"><div class="mm-row"><h1>'+html(m.name)+'</h1>'+button("edit","编辑","edit")+'</div>'+
      '<p class="mm-body">'+html(m.versions[0].body)+'</p>'+
      '<div class="mm-switches">'+
      control("use","允许 Milo 使用",incognito?"无痕聊天期间，所有记忆暂停使用":m.used?"关闭后休眠，保留内容":"已停止检索，打开后恢复使用","eye",m.used)+
      control("lock","锁定记忆",m.locked?"仅可在记忆库中手动修改或删除":"阻止聊天指令覆盖这条记忆","lock",m.locked)+
      '</div>'+
      editRow("msg","记忆来源",m.source,"source")+
      editRow("clock","最近使用",dateText(m.last),linked?"jump":"","out")+
      editRow("history","版本历史",m.versions.length+" 个版本","versions")+
      '<div class="mm-dangerrow"><span class="mm-status '+(!inUse?"mm-off":"")+'">'+status+'</span>'+button("forget","彻底遗忘","trash","mm-action mm-danger")+'</div></section>';
    return '<div class="mm-layout">'+left+details+'</div>';
  }
  function eventView(e){
    if(e.redacted)return ["shield","#84ddc9","已移除与遗忘内容有关的执行详情。"];
    if(e.name==="检索有效记忆")return ["orbit","#86dfc3",e.refs.length?"Milo 使用了下方记忆的当时版本。点击名称可查看当前内容和版本历史。":"没有找到匹配的有效记忆。"];
    if(e.name.includes("记忆")||e.name.includes("同名"))return ["note","#ffc47c","可以在记忆库里查看已保存的内容和历史版本。"];
    if(e.name.includes("专注"))return ["clock","#8bc4ff","专注计时由桌宠管理，收起控制台不会打断计时。"];
    if(e.name.includes("任务")||e.name.includes("待办")||e.name.includes("便签"))return ["target","#b7a2ff","使用了本机待办工具。删除此记录会保留待办内容。"];
    if(e.name.includes("时间"))return ["clock","#8bc4ff","按清单顺序分配给 Generative Agents、MemGPT 和 MemoryBank。"];
    if(e.name.includes("模型"))return ["msg","#8bc4ff","已切换到本地指令。"];
    return ["book","#b7a2ff","操作来自内置阅读清单。删除记录不会改变阅读进度。"];
  }
  function logView(){
    const header='<div class="mm-row"><h1>本次运行 <span class="mm-total">· '+logs.length+' 条</span></h1>'+(logs.length?button("purge","清空记录","trash","mm-action mm-danger"):"")+'</div>';
    const rows=logs.map(e=>{
      const open=e.id===expanded;
      const [ic,tone,detail]=eventView(e);
      const chips=e.refs.map(id=>byId(id)).filter(Boolean).map(m=>'<button type="button" class="mm-ref" data-do="go-memory" data-key="'+html(m.id)+'">'+html(m.name)+(!m.used?" · 已休眠":"")+icon("out")+'</button>').join("");
      const tagText=chips?(e.written?"本次保存的记忆":"当时使用的记忆"):e.redacted?"相关记忆已遗忘":
        e.refs.length?(state.loading?"正在读取记忆关联…":"关联记忆不可用"):"没有使用长期记忆";
      return '<section class="mm-event xo-event-item"><div class="mm-eventbar"><button type="button" class="mm-acthead" data-do="expand" data-key="'+e.id+'" aria-expanded="'+open+'">'+
        badge(ic,tone)+'<span class="mm-copy"><strong>'+html(e.name)+'</strong><small>'+html(e.sub)+'</small></span><time>'+html(e.time)+'</time>'+icon("arrow","mm-caret")+'</button>'+
        iconButton("delete","删除「"+e.name+"」","trash","mm-delete",e.id)+'</div>'+
        (open?'<div class="mm-inspect"><p>'+html(detail)+'</p><div class="mm-tags"><span>'+tagText+'</span>'+chips+'</div></div>':"")+'</section>';
    }).join("");
    return '<section class="mm-logs">'+header+'<p class="mm-explain">删除执行记录只移除操作详情和引用，已保存的记忆和待办会保留。</p>'+
      (rows||'<div class="mm-empty">'+icon("history")+'<h3>暂无执行记录</h3><p>已保存的记忆、待办和阅读进度都会保留。</p>'+button("to-mem","查看记忆库","orbit")+'</div>')+'</section>';
  }
  function render(){
    const listTop=q(".mm-catalog")?.scrollTop||0, detailTop=q(".mm-detail")?.scrollTop||0;
    const oldScroll=q(".xo-content").scrollTop;
    const err=state.error?'<div class="mm-window-error">'+html(state.error)+button("load","重试")+'</div>':"";
    page.innerHTML=state.tab!=="memory"?"":err||(state.loading&&!memories.length?'<div class="mm-empty">正在读取记忆…</div>':memoryView());
    events.innerHTML=state.tab==="log"?err+logView():"";
    if(q(".mm-catalog"))q(".mm-catalog").scrollTop=listTop;
    if(q(".mm-detail"))q(".mm-detail").scrollTop=detailTop;
    q(".xo-content").scrollTop=oldScroll;
    if(jumpTo&&!state.loading){
      const anchor=jumpTo==="log"?q(".mm-acthead[aria-expanded=true]"):q(".mm-choice[aria-pressed=true]");
      if(anchor)anchor.scrollIntoView({block:"nearest"});
      if(jumpTo==="log")q(".mm-inspect")?.scrollIntoView({block:"nearest"});
      if(jumpTo==="memory"&&q(".mm-detail")){
        q(".mm-detail").scrollTop=0;
        if(innerWidth<=548)q(".mm-detail").scrollIntoView({block:"start"});
      }
      jumpTo="";
    }
    q(".mm-prefs").disabled=!!state.error;
    clearTimeout(toastTimer);
    summary();
  }
  function finish(){
    modal="";target=null;
    panel.close();
    panel.replaceChildren();
  }
  function dialog(title,ic,body,actions="",danger=false){
    panel.innerHTML='<header class="mm-row"><h2 id="mm-dtitle" class="'+(danger?"warn":"")+'">'+icon(ic)+html(title)+'</h2>'+iconButton("cancel","关闭","close")+'</header>'+
      body+'<div role="alert" hidden></div>'+(actions?'<div class="mm-actions">'+actions+'</div>':"");
    if(!panel.open)panel.showModal();
    panel.scrollTop=0;
    const focus=panel.querySelector("input[type=text]")||panel.querySelector(".mm-actions [data-do=cancel]")||panel.querySelector("button");
    focus?.focus({preventScroll:true});
  }
  function error(message){
    if(!panel.open){feedback(message,true);return}
    const warning=panel.querySelector("[role=alert]");
    warning.hidden=false;
    warning.textContent=message;
    warning.scrollIntoView({block:"nearest"});
  }
  const confirmButtons=(ok,danger=false)=>button("cancel","取消")+button("confirm",ok,"","mm-action "+(danger?"mm-red":"mm-main"));
  function editor(fresh){
    const item=fresh?null:picked();
    const kinds=Object.keys(colors).map(c=>'<option '+(c===(item?.type||"其他")?"selected":"")+'>'+c+'</option>').join("");
    const f='<div class="mm-form"><label>记忆名称<input type="text" name="nickname" required autocomplete="off" maxlength="42" placeholder="例如，学习时间" value="'+html(item?.name||"")+'"></label><label>分类<select name="type">'+kinds+'</select></label><label>内容<textarea name="description" maxlength="500" required placeholder="写下想让 Milo 记住的事…">'+html(item?.versions[0].body||"")+'</textarea></label></div>';
    dialog(fresh?"添加记忆":"编辑记忆",fresh?"plus":"edit",f,confirmButtons(fresh?"添加":"保存修改"));
  }

  function versions(){
    const list=target.item.versions;
    const part=list.slice(2*versionPage,2*versionPage+2).map((v,i)=>{
      const index=i+2*versionPage;
      return '<article class="mm-version '+(index===0?"current":"")+'"><div class="mm-row"><span>'+(index===0?"当前 · ":"")+"版本 "+(list.length-index)+'</span><span>'+html(dateText(v.when))+'</span></div>'+
        '<p class="mm-versionname">'+html(v.name)+' · '+html(v.type)+' · '+html(v.source)+'</p><p>'+html(v.body)+'</p>'+
        (index?button("restore","恢复此版","history","mm-action",index):"")+'</article>';
    }).join("");
    dialog("版本历史","history",part,(versionPage?button("prev","更新版本"):"")+(versionPage*2+2<list.length?button("next","更早版本"):""));
  }
  function show(action,id){
    modal=action;
    if(!panel.open)target={item:picked()};
    const m=target.item;
    if(action==="edit"||action==="add")editor(action==="add");
    if(action==="settings"){
      dialog("记忆设置","settings",'<div class="mm-privacy">'+
        control("private","无痕聊天","对话不读取或写入长期记忆。待办和阅读功能仍可使用。","incognito",incognito)+
        control("suggestions","允许 Milo 提议保存","开启后，说「我喜欢…」或「我叫…」时，Milo 会先问你是否保存。","msg",state.prefs.suggestions)+
        '</div><p class="mm-tip">无痕聊天不会清空已有记忆。你仍可在记忆库里手动管理它们。</p>',button("cancel","完成","","mm-action mm-main"));
    }
    if(action==="source"){
      dialog("记忆来源","msg",'<p>'+html(m.source)+' · '+html(dateText(m.created))+'</p><p class="mm-tip">'+html(m.versions.at(-1).body)+'</p><p>最近更新于 '+html(dateText(m.versions[0].when))+'。</p>',button("versions","版本历史","history"));
    }
    if(action==="versions"){versionPage=0;versions()}
    if(action==="restore"){
      const v=m.versions[id];
      target.restore=v.id;
      dialog("恢复到版本 "+(m.versions.length-id)+"？","history",'<p>'+html(v.name)+' · '+html(v.type)+'</p><p>'+html(v.body)+'</p><p class="mm-tip">恢复名称、分类和内容，保留现有版本和使用设置。</p>',confirmButtons("恢复此版"));
    }
    if(action==="forget"){
      const scope=m.versions.length>1?"的全部 "+m.versions.length+" 个版本":"";
      dialog("彻底遗忘这条记忆？","trash",'<p>将永久删除「'+html(m.name)+'」'+scope+'。'+(m.locked?"即使记忆已锁定，你仍可以删除它。":"")+'</p><p class="mm-tip">相关执行记录保留任务名和时间，移除这条记忆的引用。已显示的聊天消息仍会保留至退出。此操作无法撤销。</p>',confirmButtons("彻底遗忘",true),true);
    }
    if(action==="delete"||action==="purge"){
      const one=action==="delete";
      target.ids=one?[id]:logs.map(e=>e.id);
      const description=one?"将移除「"+html(logs.find(e=>e.id===id).name)+"」的执行记录和记忆引用。":"将清空当前显示的全部 "+logs.length+" 条记录和记忆引用。";
      dialog(one?"删除这条执行记录？":"清空本次执行记录？","trash",'<p>'+description+'</p><p class="mm-tip">记忆库、待办和阅读进度都会保留。此操作无法撤销。</p>',confirmButtons(one?"删除记录":"清空记录",true),true);
    }
  }
  function run(action, data={}){
    if(busy||state.loading||state.busy){
      error("正在处理上一项操作，请稍后再试。");
      return;
    }
    busy=true;
    act("manage", JSON.stringify({action,...data}));
  }
  const identity=m=>({id:m.id,version:m.versions[0].id});
  function confirmAction(){
    if(modal==="delete"||modal==="purge"){
      run("remove",{confirmed:true,ids:target.ids});
    }else if(modal==="forget"){
      run("forget",{confirmed:true,...identity(target.item)});
    }else if(modal==="restore"){
      run("restore",{target:target.restore,...identity(target.item)});
    }else if(modal==="edit"||modal==="add"){
      const name=panel.querySelector("[name=nickname]").value.trim();
      const type=panel.querySelector("[name=type]").value;
      const body=panel.querySelector("[name=description]").value.trim();
      if(!name||!body){error(name?"请填写记忆内容。":"请填写记忆名称。");return}
      run(modal,{name,body,type,...(modal==="edit"?identity(target.item):{})});
    }
  }
  panel.addEventListener("cancel", e=>{e.preventDefault();if(!busy)finish()});
  root.addEventListener("click",e=>{
    if(e.target===panel){
      const r=panel.getBoundingClientRect();
      if(!busy&&(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom))finish();
      return;
    }
    const b=e.target.closest("button[data-do]");
    if(!b||b.disabled||busy)return;
    const action=b.dataset.do, key=b.dataset.key;
    if(action==="cancel"){finish();return}
    if(action==="confirm"){confirmAction();return}
    if(action==="prev"||action==="next"){versionPage+=action==="next"?1:-1;versions();return}
    if(action==="load"){run("load");return}
    if(action==="jump"){
      expanded=lastUse(picked())?.id;
      jumpTo="log";
      act("log");
    }else if(action==="go-memory"||action==="to-mem"){
      if(key)selected=key;
      jumpTo="memory";
      act("memory");
    }else if(action==="pick"){
      selected=key;jumpTo="memory";render();
      q(".mm-choice[aria-pressed=true]")?.focus({preventScroll:true});
    }else if(action==="expand"){
      const id=Number(key);
      expanded=expanded===id?0:id;
      if(expanded)jumpTo="log";
      render();
      q('[data-do=expand][data-key="'+id+'"]')?.focus({preventScroll:true});
    }else if(["settings","add","edit","source","versions","restore","forget","delete","purge"].includes(action)){
      show(action,Number(key));
    }
  });
  panel.addEventListener("input",()=>{
    panel.querySelector("[role=alert]").hidden=true;
  });
  root.addEventListener("change",e=>{
    const key=e.target.dataset.change;
    if(!key)return;
    const value=e.target.checked;
    e.target.checked=!value;
    if(key==="private"||key==="suggestions")run(key,{value});
    if(key==="lock"||key==="use")run(key,{value,...identity(picked())});
  });
  function update(s){
    const prev=state;
    state=s;
    const response=s.response;
    if(response)busy=false;
    if(!s.desk||s.tab==="list"||s.tab==="models"){
      if(panel.open)finish();
      page.replaceChildren();
      events.replaceChildren();
      memories=[];logs=[];
      return;
    }
    if(prev?.tab!==s.tab&&panel.open)finish();
    memories=s.memories||[];
    logs=s.events;
    incognito=s.prefs.private;
    if(s.tab==="memory"){
      if(response?.selected){selected=response.selected;jumpTo="memory"}
      if(!picked()&&!s.loading)selected=memories[0]?.id||"";
    }
    if(s.tab==="log"&&(expanded===null||expanded&&!logs.some(e=>e.id===expanded)))expanded=logs[0]?.id||0;
    const done=response?.done;
    if(done&&panel.open&&!["load","private","suggestions"].includes(done))finish();
    render();
    if(modal==="settings"){
      for(const field of panel.querySelectorAll("[data-change]")){
        field.checked=s.prefs[field.dataset.change];
        field.disabled=!!s.loading;
      }
      if(done==="private"||done==="suggestions")panel.querySelector('[data-change="'+done+'"]').focus({preventScroll:true});
    }
    if(response?.error)error(response.error);
    else if(response?.notice)feedback(response.notice);
    if(done==="lock"||done==="use")q('[data-change="'+done+'"]')?.focus({preventScroll:true});
    if(panel.open)panel.querySelectorAll("button").forEach(b=>{b.disabled=busy});
  }
  const sky=q(".mm-sky"),stars=document.createDocumentFragment();
  let seed=97;
  const random=()=>((seed=(seed*16807)%2147483647)/2147483647);
  for(let i=0;i<105;i++){
    const star=document.createElement("b"),r=(random()*1.7+.45).toFixed(1);
    star.style.cssText="left:"+(random()*97+1.5)+"%;top:"+(random()*100)+"%;width:"+r+"px;height:"+r+"px;opacity:"+(random()*.65+.18)+";";
    stars.append(star);
  }
  sky.prepend(stars);
  return {update};
}
