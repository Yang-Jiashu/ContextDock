"use strict";
const $=id=>document.getElementById(id);
const local=location.protocol==="http:";
const serviceScope=document.documentElement.dataset.serviceScope;
const key="contextdock.personal", locked="contextdock.remote.signedOut."+serviceScope;
let serviceChanged=false;
const fragment=new URLSearchParams(location.hash.slice(1));
if(location.hash) history.replaceState(null,"",location.pathname);
let language=document.documentElement.dataset.language;
try {language=localStorage.getItem("contextdock.language")||language;} catch {}
if (!["zh","en"].includes(language)) language=navigator.language.startsWith("zh")?"zh":"en";
const zh=()=>language==="zh";
const tr=(a,b)=>zh()?a:b;
let readOnly=document.documentElement.dataset.readOnly==="true";
const taskCopy={
  pair:["只读查看任务","View tasks only"],
  notifications:["任务完成通知","Task completion alerts"],
  expired:["任务已停止或未被领取，请在电脑上检查。","Stopped or unclaimed. Check this task on your computer."],
  activity:["最近对话","Recent chats"],
};
const copy={
  watch:["持续关注","Watches"],
  readOnly:["只读","Read only"],
  appearance:["外观","Appearance"],system:["跟随系统","System"],dawn:["晨光","Dawn"],night:["月夜","Moonlight"],
  activity:["任务动态","Agent activity"],allChats:["对话","Chats"],search:["搜索","Search"],connectAgent:["连接 Agent","Connect agent"],
  resume:["接着做","Pick up"],goals:["目标","Goals"],newGoal:["新建目标","New goal"],makePlan:["让 AI 拆解","Plan with AI"],importGoal:["导入清单","Import a list"],
  pair:["连接个人助理","Pair your assistant"],code:["一次性配对码","One-time pairing code"],
  connect:["连接这台设备","Connect this device"],today:["今天","Today"],chat:["对话","Chats"],
  todos:["待办","To-dos"],memory:["记忆","Memory"],settings:["设置","Settings"],
  recent:["最近对话","Recent chats"],new:["新对话","New chat"],board:["协作面板","Agent dashboard"],
  send:["预览","Review"],yourDay:["今日安排","Your day"],all:["全部待办","All to-dos"],
  addTodo:["添加待办","Add to-do"],addMemory:["添加记忆","Add memory"],
  todoNote:["时间以当前设备为准。开启通知后，到点会提醒你。","Times are local to this device. Enable alerts for scheduled reminders."],
  memoryNote:["记忆保存在电脑上，配对设备可见。每次发送前，由你选择分享哪几条。","Saved on your computer and visible on paired devices. You choose what to include with each message."],
  due:["提醒时间（选填）","Remind me at (optional)"],cancel:["取消","Cancel"],confirm:["确认发送","Confirm and send"],
  save:["保存","Save"],language:["语言","Language"],notifications:["到期和任务完成提醒","Reminders and task alerts"],
  disconnect:["断开这台设备","Disconnect this device"],offline:["连接中断，正在重试。请检查电脑上的服务。","Offline. Retrying. Check the service on your computer."],
  previous:["已完成","Completed"],later:["之后","Upcoming"],unscheduled:["未设时间","Anytime"],overdue:["已逾期","Overdue"],
  empty:["暂无待办","No to-dos yet"],nomem:["还没有记忆，可以先记下一条偏好。","No memories yet. Save a preference to get started."],
  delete:["删除","Delete"],nochat:["还没有对话","No chats yet"],local:["个人空间","Personal space"],
  localOnly:["仅限本机","Local access"],secure:["私网连接","Private network"],
  prompt:["想让小渡帮你做什么？","What can Dori help you with?"],ask:["问问助理","Ask the assistant"],
  reminder:["设个提醒","Reminder"],remember:["记住偏好","Remember"],brief:["今日概览","Briefing"],
  answers:["对话回复","Chat replies"],expired:["已停止或未被领取。可在协作面板查看详情。","Stopped or unclaimed. Check the agent dashboard."],
  open:["等待接单…","Queued…"],claimed:["正在处理…","Working…"],me:["我","You"],
  setup:["还没有在线的 Agent。点「连接 Agent」开始设置。","Choose Connect agent below to set up your first chat."],
  failed:["连接失败，请检查网络和电脑服务。","Could not connect. Check the network and computer service."],
};
const t=k=>((readOnly&&taskCopy[k])||copy[k])[zh()?0:1];
function el(tag,cls,text) {
  const x=document.createElement(tag);
  if(cls) x.className=cls;
  if(text!==undefined) x.textContent=text;
  return x;
}
function icon(name){
  const n="http://www.w3.org/2000/svg";
  const s=document.createElementNS(n,"svg"), u=document.createElementNS(n,"use");
  s.setAttribute("aria-hidden","true"); u.setAttribute("href","#i-"+name); s.append(u); return s;
}
function button(cls,label,click,art){
  const b=el("button",cls);
  if(art) b.append(icon(art));
  if(label) b.append(el("span","",label));
  b.onclick=click; return b;
}
const label=(b,text)=>{b.setAttribute("aria-label",text);b.title=text;};
let noticeTimer;
function toast(message){
  clearTimeout(noticeTimer);
  (document.querySelector("dialog[open]") || document.body).append($("toast"));
  $("toast").textContent=message;
  $("toast").hidden=false;
  noticeTimer=setTimeout(()=>$("toast").hidden=true,4800);
}
const pad=x=>String(x).padStart(2,"0");
function localTime(d){
  return [d.getFullYear(),pad(d.getMonth()+1),pad(d.getDate())].join("-")+"T"+pad(d.getHours())+":"+pad(d.getMinutes());
}
function clock(){
  const d=new Date(), offset=-d.getTimezoneOffset(), n=Math.abs(offset);
  return localTime(d)+":"+pad(d.getSeconds())+(offset<0?"-":"+")+pad(Math.floor(n/60))+":"+pad(n%60);
}
function when(s,includeZone=false){
  const d=new Date(s);
  return d.toLocaleString(zh()?"zh-CN":"en-US",{month:"short",day:"numeric",year:d.getFullYear()===new Date().getFullYear()?undefined:"numeric",hour:"2-digit",minute:"2-digit",hourCycle:"h23",timeZoneName:includeZone?"short":undefined});
}
let state=null, tag="", view="today", current=null, selected=new Set(), pending=null;
let bearer="", revoking=false, busy=false, fresh=0, expireTimer, lastMinute="", newChat=false;
let target={todo:Number(fragment.get("todo")),task:Number(fragment.get("task")),
  insight:Number(fragment.get("insight")),watch:Number(fragment.get("watch")),scope:fragment.get("scope")};
// Tab-local only. "Today" and the new-chat composer have distinct drafts.
const drafts=new Map();
function draftKey(page,id){
  return page==="today"?"today":page==="chat"?(id||"new"):null;
}
function saveComposer(key){
  const text=$("composer").value;
  if(text||selected.size||linkedStep)drafts.set(key,{text,selected,linkedStep,worker:$("worker").value});
  else drafts.delete(key);
}
function restoreComposer(key){
  const saved=drafts.get(key);
  drafts.delete(key);
  $("composer").value=saved?.text||"";
  selected=saved?.selected||new Set();
  linkedStep=saved?.linkedStep||null;
  $("choices").hidden=true;
  if(saved&&[...$("worker").options].some(o=>o.value===saved.worker))$("worker").value=saved.worker;
  return !!saved;
}
const pages=["today","chat","goals","todos","memory"];
function translate(){
  Appearance.setup(tr);MemoryLibrary.setup();Relay.setup();setupCapture();setupGoals();DockGraph.setup();ConnectGuide.setup();
  $("retry-load").textContent=tr("重试","Retry");
  $("nav").setAttribute("aria-label",tr("主要功能","Navigation"));
  document.documentElement.lang=zh()?"zh-CN":"en";
  for(const node of document.querySelectorAll("[data-t]")) node.textContent=t(node.dataset.t);
  for(const node of document.querySelectorAll(".language")) {
    node.textContent=tr("English","中文");
    node.onclick=()=>{
      language=tr("en","zh");
      try {localStorage.setItem("contextdock.language",language);}catch{}
      translate();
      if(state) render();
    };
  }
  $("pair-help").textContent=local?tr("请从电脑终端打开新的个人助理链接。","Open a new assistant link from your terminal."):
    tr("输入电脑上显示的 10 位配对码，每台设备用不同的码。","Enter the ten digits on your computer. Each device needs its own code.");
  if(readOnly)$("pair-help").textContent=tr(
    "这台设备能查看最近的提问和回复，接收完成通知，不能修改或派发任务。",
    "This device can read recent questions and replies and receive completion alerts. It cannot edit or send tasks."
  )+" "+$("pair-help").textContent;
  else if(!local)$("pair-help").textContent=tr(
    "配对后可读写整个个人空间并派发任务。只连接你信任的设备。",
    "Pairing allows this device to read and edit your entire personal space and send tasks. Pair only trusted devices."
  )+" "+$("pair-help").textContent;
  $("pair-tip").textContent=local?tr("链接 10 分钟内有效。若已用完，请重启服务。","Links last ten minutes. Restart the service if all links were used."):
    tr("iPhone 请先在 Safari 选择「分享」→「添加到主屏幕」，从图标启动后再配对。安卓可用 Chrome。","On iPhone, use Safari → Share → Add to Home Screen and pair from the icon. On Android use Chrome.");
  for(const [id,title] of Object.entries({bell:t("notifications"),settings:t("settings"),"settings-close":tr("关闭","Close"),"continue-work":t("resume"),worker:tr("选择 Agent","Choose an agent"),composer:t("prompt"),"thread-select":t("recent"),"draft-text":tr("内容","Content")})) label($(id),title);
  $("nav").replaceChildren(...pages.map(id=>{
    const nav=button("",t(id),()=>show(id),id);nav.id="nav-"+id;return nav;
  }));
  $("shortcuts").replaceChildren(
    button("light",t("reminder"),()=>draft("todo",""),"time"),
    button("light",t("remember"),()=>draft("memory",""),"memory"),
    button("light",t("newGoal"),()=>editGoal(),"goals"),
    button("light",t("brief"),brief,"today")
  );
}
function errorText(e){
  const m=e?.message||"";
  if(!zh())return m||t("failed");
  if(m.startsWith("Possible credential"))return "内容看起来包含密钥或密码，请先移除。";
  if(/expired|changed|unavailable|preview|offline|already sent/i.test(m))return "内容或执行器已变化，请刷新后重新预览。";
  if(/current reply/i.test(m))return "上一条请求还在处理，请稍后追问。";
  if(/exceed|maximum/i.test(m))return "内容过长，请缩短输入或减少附加的记忆。";
  if(/fetch|aborted|load failed|network/i.test(m))return t("failed");
  return m||t("failed");
}
function headers(){
  const fields={"X-ContextDock-Scope":serviceScope};
  if(local&&bearer)fields.Authorization="Bearer "+bearer;
  return fields;
}
async function request(path,options){
  const controller=new AbortController();
  const id=setTimeout(()=>controller.abort(),15000);
  try{
    const response=await fetch(path,{credentials:local?"omit":"same-origin",redirect:"error",cache:"no-store",signal:controller.signal,...options});
    if(response.status===412){
      serviceChanged=true;
      lock();
      throw Error("Service changed. Reload the page.");
    }
    return response;
  }finally{clearTimeout(id);}
}
async function post(path,data){
  const r=await request(path,{method:"POST",body:JSON.stringify(data),headers:{"Content-Type":"application/json",...headers()}});
  if(r.status===401 && path!=="/api/pair")lock();
  const res=await r.json();
  if(!r.ok)throw Error(res.error||String(r.status));
  return res;
}
const mutate=(name,data)=>post("/api/personal/"+name,data);
function lock(message=""){
  clearTimeout(expireTimer); fresh++; generation++;
  closeCapture();MemoryLibrary.reset();Relay.clear();clearActions();resetGoals();DockGraph.close();Dock.clear();Activity.clear();ConnectGuide.clear();
  Attention.clear();Streams.clear();Secretary.clear();
  $("retry-load").hidden=true;
  state=null; tag=bearer=""; current=null; view="today";newChat=false;
  delete $("worker").dataset.list;
  drafts.clear();selected.clear(); pending=null;$("choices").hidden=true;
  $("allow-tools").checked=false;$("allow-tools").onchange=null;
  try {sessionStorage.removeItem(key);}catch{}
  for(const dialog of document.querySelectorAll("dialog[open]")) dialog.close();
  for(const id of ["turns","memory-list","choices","todos-list","recent","latest","today-list","thread-select","preview-title","preview-body","review-info","session-name","space-name","worker","toast","device-label","connected","summary"]) $(id).replaceChildren();
  for(const id of ["draft-text","draft-due","composer","pair-code"])$(id).value="";
  $("app").hidden=true;$("gate").hidden=false;$("loading").hidden=true;$("pair-form").hidden=false;
  $("pair-error").textContent=message;
  renderAlerts(null);
  if(serviceChanged){
    target={};
    $("pair-form").hidden=true;
    $("loading").textContent=tr("电脑服务已切换。重新打开后请核对工作区。","The computer service changed. Reopen and check the workspace.");
    $("loading").hidden=false;
    $("retry-load").textContent=tr("打开当前工作区","Open current workspace");
    $("retry-load").hidden=false;
    $("retry-load").onclick=()=>location.assign("/");
  }
}
async function pair(code){
  if($("pair-submit").disabled)return;
  $("pair-submit").disabled=true;
  try{
    const reply=await post("/api/pair",{code});
    if(local){
      bearer=reply.session;
      try{sessionStorage.setItem(key,bearer);}catch{}
    }
    try{localStorage.removeItem(locked);}catch{}
    $("pair-code").value="";
    // Pairing has consumed this code. A transient first snapshot failure
    // must retry the authenticated read, not send the code a second time.
    $("pair-form").hidden=true;
    $("loading").textContent=tr("正在连接…","Connecting…");
    $("loading").hidden=false;
    await refresh();
  }catch{lock(tr("请检查配对码，或使用电脑上新的链接。","Check the code or use a new link from your computer."));}
  finally{$("pair-submit").disabled=false;}
}
async function disconnect(){
  revoking=true;fresh++;
  try{localStorage.setItem(locked,"1");}catch{}
  $("app").hidden=true; $("preferences").close();
  let confirmed=false;
  try{
    await post("/api/disconnect",{});
    confirmed=true;
    try{localStorage.removeItem(locked);}catch{}
  }catch{}
  lock(confirmed?tr("已断开。","Disconnected."):tr("电脑未确认断开，请在电脑按 Ctrl+C 停止服务。","Disconnect not confirmed. Stop the service on your computer."));
  revoking=false;
}
// A timer must not supersede the refresh requested by a user action.
let refreshing=0;
async function refresh(){
  if(serviceChanged || revoking || (local&&!bearer))return;
  const stamp=++fresh;
  refreshing++;
  try{
    const r=await request("/api/personal",{headers:{...headers(),...(tag?{"If-None-Match":tag}:{})}});
    if(stamp!==fresh)return;
    if(r.status===401){lock();return;}
    if(!r.ok && r.status!==304) throw Error();
    if(r.status!==304){
      const data=await r.json();
      if(stamp!==fresh)return;
      // A service restart on the same origin may change this browser's access.
      // Drop drafts, open dialogs and any earlier workspace data before rendering.
      if(readOnly!==!!data.phone.read_only){
        lock();
        readOnly=!!data.phone.read_only;
        document.documentElement.dataset.readOnly=String(readOnly);
        translate();
      }
      if(!state){
        const left=Date.parse(data.phone.expires_at)-(Date.parse(r.headers.get("Date"))||Date.now());
        expireTimer=setTimeout(()=>lock(tr("会话已过期。","Session expired.")),Math.max(0,left));
      }
      MemoryLibrary.changed(state,data);
      state=data;tag=r.headers.get("ETag");
      $("gate").hidden=true;$("retry-load").hidden=true;$("app").hidden=false;
      render();
    }else if(lastMinute!==localTime(new Date()))render();
    $("offline").hidden=true;
    if(state && (target.todo||target.task||target.watch||target.insight))openTarget();
  }catch{
    if(stamp!==fresh)return;
    if(!state){$("loading").textContent=t("failed");$("retry-load").hidden=false;}else $("offline").hidden=false;
  }finally{refreshing--;}
}
function scheduled(){
  const day=localTime(new Date()).slice(0,10);
  return state.todos.filter(x=>!x.done && (!x.due_at || localTime(new Date(x.due_at)).slice(0,10)<=day))
    .sort((a,b)=>(a.due_at||"z").localeCompare(b.due_at||"z"));
}
function empty(text,art){
  const box=el("div","empty");box.append(icon(art),el("span","",text));return box;
}
function todoRow(item,full){
  const row=el("div","todo row");row.dataset.done=String(item.done);
  if(full)row.id="todo-"+item.id;
  const check=el("input");check.type="checkbox";check.checked=item.done;label(check,item.title);
  check.onchange=async()=>{
    check.disabled=true;
    try{await mutate("set_done",{item_id:item.id,done:check.checked});await refresh();}
    catch(e){check.checked=item.done;toast(errorText(e));}
    finally{check.disabled=false;}
  };
  const main=el("div","grow");main.append(el("div","",item.title));
  if(item.due_at){
    const late=!item.done && Date.parse(item.due_at)<Date.now();
    main.append(el("small",late?"late":"",(late?t("overdue")+" · ":"")+when(item.due_at,true)));
  }
  row.append(check,main);
  if(full)row.append(shareButton(item.title,item.due_at,item.id),deleteButton("remove",{item_id:item.id},item.title));
  return row;
}
function deleteButton(op,args,text){
  const b=button("round",null,()=>review(op,args,text),"bin");label(b,t("delete"));return b;
}
function summary(){
  const due=scheduled();
  const today=localTime(new Date()).slice(0,10);
  const timed=due.filter(x=>x.due_at && localTime(new Date(x.due_at)).startsWith(today)).length;
  const late=due.filter(x=>x.due_at&&Date.parse(x.due_at)<Date.now()).length;
  return due.length?tr(due.length+" 项待办 · "+timed+" 个提醒",due.length+(due.length===1?" to-do":" to-dos")+" · "+timed+(timed===1?" reminder":" reminders"))+
    (late?tr(" · "+late+" 项逾期"," · "+late+" overdue"):""):tr("今天很轻松，想做点什么？","Your day is clear. What’s on your mind?");
}
function brief(){
  if(!state)return;
  const items=scheduled();
  review("brief",{},summary()+"\n\n"+items.map(i=>"• "+(i.due_at?when(i.due_at):t("unscheduled"))+"   "+i.title).join("\n"));
}
function lists(){
  const list=$("todos-list"), home=$("today-list");
  const goal=state.goals.find(g=>!g.completed&&g.total>0);
  const next=goal?.items.find(id=>state.todos.some(x=>id===x.id&&!x.done));
  home.replaceChildren(...scheduled().filter(x=>x.id!==next||x.due_at).slice(0,4).map(x=>todoRow(x,false)));
  if(!home.children.length&&!next&&!state.plans?.some(p=>["scheduled","needs_review"].includes(p.status)))
    home.append(button("empty",t("addTodo"),()=>draft("todo",""),"plus"));
  list.replaceChildren();
  const groups={overdue:[],today:[],later:[],unscheduled:[],previous:[]};
  const day=localTime(new Date()).slice(0,10);
  for(const x of [...state.todos].sort((a,b)=>(a.due_at||"z").localeCompare(b.due_at||"z"))){
    const group=x.done?"previous":!x.due_at?"unscheduled":Date.parse(x.due_at)<Date.now()?"overdue":
      localTime(new Date(x.due_at)).slice(0,10)===day?"today":"later";
    groups[group].push(x);
  }
  for(const [group,items] of Object.entries(groups)){
    if(items.length)list.append(el("h3","",t(group)+" · "+items.length),...items.map(x=>todoRow(x,true)));
  }
  if(!list.children.length)list.append(empty(t("empty"),"todos"));
  MemoryLibrary.render();
}
function chats(){
  const recent=$("recent"),turns=$("turns"), select=$("thread-select");
  const thread=state.threads.find(x=>x.id===current);
  const lastReply=turns.lastElementChild;
  const lastID=lastReply?.id, waiting=lastReply?.hasAttribute("data-waiting");
  recent.replaceChildren();turns.replaceChildren();
  select.replaceChildren(new Option(t("new"),""));
  for(const [i,x] of state.threads.entries()){
    const pick=()=>show("chat",x.id);
    select.add(new Option(x.title,String(x.id)));
    const link=button("",x.title,pick);
    link.dataset.phase=Activity.phase(x);
    link.title=x.title;
    if(view==="chat" && current===x.id)link.setAttribute("aria-current","page");
    if(i<7)recent.append(link);
  }
  if(!state.threads.length)recent.append(el("small","",t("nochat")));
  Activity.render();
  select.value=thread?String(thread.id):"";
  select.hidden=!state.threads.length;
  if(thread){
    for(const turn of thread.turns){
      const q=el("div","turn me"),a=el("div","turn reply");
      q.append(el("small","",t("me")),el("p","",turn.text));
      a.id="task-"+turn.task_id;
      a.toggleAttribute("data-waiting",["open","claimed"].includes(turn.status));
      a.append(el("small","",turn.agent+" · #"+turn.task_id),el("p","",turn.answer||t(turn.status)));
      if(!readOnly&&turn===thread.turns.at(-1)&&turn.status==="expired"){
        const retry=button("text",tr("把原问题放入草稿","Use original question"),()=>{
          const input=$("composer");
          if(!input.value.trim()){
            input.value=turn.text;
            input.dispatchEvent(new Event("input",{bubbles:true}));
          }else if(input.value!==turn.text){
            toast(tr("已保留现有草稿，清空后可以放入原问题。","Draft kept. Clear it to reuse the original question."));
          }
          input.focus();
        },"resume");
        a.append(retry);
      }
      if(turn.answer&&!readOnly&&turn.stale){
        a.append(el("p","memory-stale",tr("关联的记忆已变化或失效，此回复仅供回看。","This reply is for reference only. A memory it used changed or expired.")));
      }else if(turn.answer&&!readOnly){
        const todo=button("text",t("addTodo"),()=>draft("todo",turn.answer.slice(0,240)),"plus");
        const save=button("text",t("remember"),()=>rememberReply(turn),"memory");
        const row=el("div","row");row.append(todo,save,shareButton(turn.answer),planFromReply(turn));a.append(row);
      }
      turns.append(q,a);
      if(turn.answer&&lastID===a.id&&waiting)Dock.animate(a,[{opacity:.48,transform:"translateY(8px)"},{}],285);
    }
  }else{
    turns.append(empty(state.workers.length?tr("问一个问题，或选择最近的对话继续。","Start with a question or pick an earlier chat."):t("setup"),"chat"));
  }
}
function memoryCount(){
  label($("include-memory"),tr("附上记忆","Include memories")+" · "+selected.size);
  $("memory-count").toggleAttribute("data-selected",selected.size>0);
  $("memory-count").textContent=tr("附上记忆","Memory")+(selected.size?" · "+selected.size:"");
  $("include-memory").setAttribute("aria-expanded",String(!$("choices").hidden));
}
function setupComposer(){
  const worker=$("worker"), old=worker.value;
  const listKey=JSON.stringify([state.workers,language]);
  if(worker.dataset.list!==listKey){
    worker.dataset.list=listKey;
    worker.replaceChildren(...state.workers.map(ConnectGuide.option));
    if(state.workers.length>1)worker.add(new Option(tr("智能选择","Auto"),":auto"));
    if(!state.workers.length)worker.add(new Option(tr("本地助理","Local"),""));
  }
  worker.disabled=!state.workers.length;
  worker.hidden=view!=="chat"||!state.workers.length;
  const connect=$("connect-agent");
  connect.hidden=readOnly;
  connect.classList.toggle("compact",!!state.workers.length);
  label(connect,t("connectAgent"));
  $("landing").hidden=view!=="today"||!state.workers.length;
  $("toolbar").classList.toggle("with-dock",!$("landing").hidden);
  if([...worker.options].some(w=>w.value===old))worker.value=old;
  else if(state.workers.some(w=>w.name==="codex"))worker.value="codex";
  $("composer").placeholder=view==="chat" && current?tr("继续追问，或换一个 Agent 接手…","Ask a follow-up or switch agents…"):
    state.workers.length?t("prompt"):tr("试试「明天下午 3 点提醒我取快递」","Try “Remind me tomorrow at 3 pm to pick up a parcel”");
  selected=new Set([...selected].filter(id=>state.memories.some(m=>m.id===id)));
  const choices=$("choices");
  choices.replaceChildren(...state.memories.map(x=>{
    const row=el("label"), box=el("input");
    box.type="checkbox";box.checked=selected.has(x.id);
    box.onchange=()=>{
      if(box.checked&&selected.size>=20){box.checked=false;toast(tr("最多选择 20 条记忆。","Choose up to 20 memories."));return;}
      if(box.checked)selected.add(x.id);else selected.delete(x.id);
      memoryCount();
    };
    row.append(box,el("span","",x.body));return row;
  }));
  if(!choices.children.length)choices.append(button("text",t("addMemory"),()=>draft("memory",""),"plus"));
  memoryCount();
  MemoryLibrary.consider();
}
function render(){
  if(!state)return;
  const now=new Date(),hour=now.getHours();
  lastMinute=localTime(now);
  if(current&&!busy&&!state.threads.some(x=>x.id===current)){
    if(view==="chat"){
      if(readOnly)view="today";
      else {saveComposer(current);restoreComposer("new");}
      toast(tr("原对话已不在最近记录中。","That chat is no longer in recent history."));
    }
    current=null;newChat=true;
  }
  $("date").textContent=now.toLocaleDateString(zh()?"zh-CN":"en-US",{weekday:"long",month:"long",day:"numeric"});
  $("greeting").textContent=readOnly?tr("任务动态","Agent activity"):hour<12?tr("早上好","Good morning"):hour<18?tr("下午好","Good afternoon"):tr("晚上好","Good evening");
  $("space-name").textContent=state.isolated?t("local"):state.project;
  $("connected").textContent=state.workers.length?tr(state.workers.length+" 个 Agent 在线",state.workers.length+" online"):t(state.phone.local?"localOnly":"secure");
  document.querySelector(".dot").classList.toggle("active",state.workers.length>0);
  $("bell").setAttribute("aria-pressed",String(state.phone.subscribed));
  const space=readOnly?t("readOnly"):state.isolated?t("local"):state.project;
  $("session-name").textContent=space+" · "+t(state.phone.local?"localOnly":"secure");
  $("session-desc").textContent=readOnly?
    tr("仅显示最近的提问和回复。请在电脑上处理任务。","Only recent questions and replies are visible. Manage tasks on your computer."):
    state.isolated?
    tr("数据保存在电脑的独立空间，配对设备共享。","Stored in a separate space on this computer, shared with paired devices."):
    tr("已连接项目。发送给模型的内容也会保存到项目共享记录。","Connected to a project. Messages sent to models also enter its shared journal.");
  $("device-label").hidden=!state.phone.device_label;
  $("device-label").textContent=state.phone.device_label?tr("本设备编号 ","This device ")+state.phone.device_label:"";
  $("expiry").textContent=tr("会话到期  ","Session ends  ")+when(state.phone.expires_at);
  for(const id of pages){
    $(id).hidden=view!==id;
    const nav=$("nav-"+id);
    if(view===id)nav.setAttribute("aria-current","page");else nav.removeAttribute("aria-current");
  }
  document.body.dataset.view=view;
  $("access-mode").hidden=!readOnly;
  $("activity-back").hidden=!readOnly||view!=="chat";
  $("compose").hidden=readOnly||!(view==="today"||view==="chat");
  $("home-info").hidden=view!=="today";
  const stay=!readOnly&&view==="chat"&&window.scrollY+innerHeight>=document.documentElement.scrollHeight-100;
  if(!readOnly){lists();renderPlans();}
  chats();Relay.render();
  if(!readOnly){setupComposer();renderGoals();Attention.render();Streams.render();Secretary.render();}
  renderAlerts(state.phone);
  if(!readOnly)Dock.sync();
  if(stay)scrollTo(0,chatBottom());
}
function chatBottom(){
  const extra=document.documentElement.scrollHeight-innerHeight;
  return extra>110?extra:Math.max(0,Math.min(extra,$("app").querySelector("header").offsetHeight));
}
function show(next,thread){
  if(!state)return;
  if(readOnly){
    if(next==="chat"&&!state.threads.some(x=>x.id===thread))return;
    const previousPage=view, previousThread=current;
    view=next==="chat"?"chat":"today";
    current=view==="chat"?thread:null;
    render();
    if(current){
      $("activity-back").focus({preventScroll:true});
      $("turns").lastElementChild?.scrollIntoView({block:"start"});
    }else{
      // The active filter may have lost this thread while we were reading.
      const row=$("activity-"+previousThread)||$("latest").querySelector("button");
      scrollTo(0,0);
      row?.focus();
    }
    Dock.switchPage(view,previousPage);
    return;
  }
  const previousPage=view, before=draftKey(view,current);
  if(next==="chat"){
    if(thread!==undefined){current=thread;newChat=!thread;}
    else if(!current&&!newChat)current=state.threads[0]?.id||null;
  }
  const after=draftKey(next,current);
  let restored=false;
  if(before!==after){
    if(before!==null)saveComposer(before);
    restored=restoreComposer(after);
  }
  view=next;
  render();
  if(view==="chat"&&current&&!restored&&before!==after){
    const previous=state.threads.find(x=>x.id===current)?.turns.at(-1)?.agent;
    if($("worker").value!==":auto"&&state.workers.some(w=>w.name===previous))$("worker").value=previous;
  }
  scrollTo(0,view==="chat"&&current?chatBottom():0);
  Dock.switchPage(view,previousPage);
}
function openTarget(){
  const {todo,task,watch,insight,scope}=target; target={};
  if(scope!==serviceScope)return toast(tr("此通知属于此前的连接，无法在这里打开。","This alert belongs to an earlier connection."));
  if(insight===1&&!readOnly&&state.stream){
    Streams.open();
  }else if(Number.isSafeInteger(watch)&&watch>0&&!readOnly){
    Attention.open(watch);
  }else if(todo&&!readOnly){
    show("todos");
    const row=$("todo-"+todo);
    if(row){
      row.tabIndex=-1;row.focus();row.scrollIntoView({block:"center"});
    }else toast(tr("未找到待办，可能已删除。","This to-do may have been deleted."));
  }else if(task){
    const thread=state.threads.find(x=>x.turns.some(q=>q.task_id===task));
    if(thread){
      show("chat",thread.id);
      $("task-"+task)?.scrollIntoView({block:"center"});
    }else if(readOnly)toast(tr("任务不在最近对话中，请在电脑上查看。","This task is outside recent chats. Check your computer."));
    else location.assign("/board#task="+Number(task)+"&scope="+serviceScope);
  }
}
const randomId=()=>Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,"0")).join("");
function review(op,args,body,info="",title=""){
  const dlg=$("review");
  if(!state||dlg.open)return;
  pending={op,args};
  const edit=["remember","add"].includes(op), remove=["forget","remove"].includes(op);
  $("review-title").textContent=op==="brief"?t("yourDay"):remove?t("delete"):op==="remember"?t("addMemory"):
    op==="add"?t("addTodo"):tr("发送给 ","Send to ")+args.agent+" · "+info;
  $("review-error").textContent="";
  $("editor").hidden=!edit;
  MemoryLibrary.prepare(op);
  $("schedule").hidden=op!=="add";
  $("preview").hidden=edit;
  $("preview-title").textContent=title;
  $("preview-body").textContent=body;
  $("confirm").hidden=op==="brief"||op==="local";
  $("local-actions").hidden=op!=="local";
  $("confirm").textContent=remove?t("delete"):edit?t("save"):t("confirm");
  $("confirm").className=remove?"danger":"solid";
  $("cancel").textContent=op==="brief"?tr("关闭","Close"):t("cancel");
  $("draft-text").maxLength=op==="add"?240:500;
  $("draft-text").value=edit?body:"";
  $("draft-text").placeholder=op==="add"?tr("明天下午 3 点提醒我取快递","Remind me tomorrow at 3 pm to pick up a parcel"):"";
  $("draft-due").value=args.due_at?localTime(new Date(args.due_at)):"";
  $("due-hint").textContent=state.phone.subscribed?t("todoNote"):
    tr("当前设备未开启通知。保存后可在右上角开启。","Alerts are off. Enable them in settings after saving.");
  if(op==="add"){
    const zone=Intl.DateTimeFormat().resolvedOptions().timeZone;
    if(zone)$("due-hint").textContent=zone+" · "+$("due-hint").textContent;
    todoAction();
  }
  if(op==="local")$("review-title").textContent=tr("当前未连接模型","No model connected");
  $("review-info").textContent=op==="local"?t("setup"):op==="send"?
    tr("本次会调用模型，可能收费。上方内容和答复将保存在"+(state.isolated?"个人空间":"项目共享记录")+"，其他配对设备可见。","Model fees may apply. The content above and the answer will be saved in "+(state.isolated?"your personal space":"the shared project journal")+" and visible to paired devices."):
    op==="remember"?t("memoryNote"):op==="forget"?tr("将永久删除此记忆及其所有版本。历史对话和项目记录中已分享的副本仍会保留。","Permanently deletes this memory and all its versions. Shared copies remain in conversations and project history."):
    op==="remove"?tr("删除后不再提醒。","This also cancels the reminder."):"";
  if(op==="send"&&state.workers.some(w=>w.name===args.agent&&w.engine==="stdio")){
    $("review-info").textContent+=tr(" 此执行器是电脑上注册的外部程序，拥有本机用户权限，可按其配置访问文件和联网。"," This external adapter runs with your desktop user’s permissions, including file and network access.");
  }
  if(args.step)$("review-info").textContent+=tr(" 回复会关联到当前目标步骤，完成状态由你确认。"," The reply will be linked to this step. You mark the step complete.");
  prepareTools(op);
  prepareActions(op,body);
  dlg.showModal();
  if(edit && !body)$("draft-text").focus();
}
function draft(kind,text,due=null,fromInput=false){
  review(kind==="memory"?"remember":"add",{request_id:randomId(),due_at:due},text);
  if(pending)pending.fromInput=fromInput;
}
function localDue(value){
  const d=new Date(value);
  if(!Number.isFinite(d.getTime())||localTime(d)!==value){
    throw Error(tr("所选时间在本地时区不存在，请另选时间。","That time does not exist in this time zone. Choose another."));
  }
  return d.toISOString();
}
function reminderDue(suggestion){
  // Resolve wall-clock reminders with the device's offset on that date.
  // Durations such as “in an hour” already describe an exact instant.
  return suggestion.local_due?localDue(suggestion.local_due):suggestion.due_at;
}
function needsTimeReview(){
  return !$("draft-due").value&&!pending.plain&&/提醒\s*我|\bremind\s+me\b/i.test($("draft-text").value);
}
function todoAction(){
  if(pending?.op!=="add")return;
  $("confirm").textContent=needsTimeReview()?tr("识别提醒时间","Review reminder"):
    pending.plain&&!$("draft-due").value?tr("仅保存文字","Save text only"):t("save");
}
for(const id of ["draft-text","draft-due"]){
  $(id).addEventListener("input",()=>{
    if(pending?.op!=="add")return;
    pending.plain=false;
    $("review-error").textContent="";
    todoAction();
  });
}
async function reviewReminder(value){
  // A paired device only sends typed text to the host after the user taps
  // Review. Do not overwrite a newer edit while the preview is in flight.
  const session=pending, result=await mutate("parse",{text:value,now:clock()});
  if(!state||pending!==session||$("draft-text").value.trim()!==value||$("draft-due").value)return;
  if(result.kind!=="todo"||!result.due_at){
    pending.plain=true;
    todoAction();
    $("review-error").textContent=tr("未识别到有效时间。请手动选择时间，或只保存文字。","No valid reminder time found. Pick a time or save the text only.");
    return;
  }
  const due=reminderDue(result);
  pending.args.due_at=due;
  $("draft-text").value=result.text;
  $("draft-due").value=localTime(new Date(due));
  $("review-info").textContent=tr("请核对标题和提醒时间，再保存。","Check the title and time before saving.");
  todoAction();
}
// Only the exact draft that initiated a preview can be confirmed. A changed
// auto route or an edited attachment list invalidates async work as well.
let sending=false, generation=0;
function draftStamp(){
  const text=$("composer").value.trim();
  return JSON.stringify([generation,view,current,linkedStep,language,text,$("worker").value,
    chooseWorker(text),[...selected]]);
}
function isCurrent(stamp){
  if(!state||stamp!==draftStamp()){
    if(state)toast(tr("选择已变化，请重新预览。","Selection changed. Review again."));
    return false;
  }
  return true;
}
for(const id of ["worker","choices","composer"]){
  $(id).addEventListener(id==="composer"?"input":"change",()=>generation++);
}
async function submit(){
  const text=$("composer").value.trim();
  if(!text){$("composer").focus();return;}
  if(sending||!state)return;
  const stamp=draftStamp();
  const agent=chooseWorker(text), memory_ids=[...selected];
  sending=true;$("send").disabled=true;$("send").setAttribute("aria-busy","true");
  try{
    const suggestion=await mutate("parse",{text,now:clock()});
    if(!isCurrent(stamp))return;
    if(suggestion.kind==="brief"){brief();return;}
    if(["memory","todo"].includes(suggestion.kind)){
      draft(suggestion.kind,suggestion.text,reminderDue(suggestion),true);
      return;
    }
    if(!agent){
      review("local",{},text);
      return;
    }
    const question={agent,thread_id:view==="chat"?current:null,memory_ids,lang:language,text};
    if(linkedStep)question.step={...linkedStep};
    const preview=await mutate("preview",question);
    if(!isCurrent(stamp))return;
    if($("review").open)return;
    const engine=ConnectGuide.destination(preview.engine,preview.model);
    review("send",{...question,digest:preview.digest,request_id:randomId()},preview.body,engine,preview.title);
    pending.stamp=stamp;
  }catch(e){toast(errorText(e));}
  finally{sending=false;$("send").disabled=false;$("send").removeAttribute("aria-busy");}
}
async function confirmAction(){
  if(!pending||busy||!state||$("confirm").disabled)return;
  const {op,args,fromInput}=pending;
  if(op==="send"&&pending.stamp!==draftStamp()){
    $("review-error").textContent=tr("选择已变化，请取消并重新预览。","Selection changed. Cancel and review again.");
    $("confirm").disabled=true;
    return;
  }
  const data={...args};
  $("review-error").textContent="";
  busy=true;$("cancel").disabled=$("confirm").disabled=true;
  try{
    if(op==="remember"||op==="add"){
      const value=$("draft-text").value.trim();
      if(!value)throw Error(tr("请填写内容。","Enter some text."));
      if(op==="remember"){data.body=value;delete data.due_at;Object.assign(data,MemoryLibrary.fields("memory"));}
      else{
        const due=$("draft-due").value;
        if(!$("draft-due").validity.valid)throw Error(tr("请核对时间。","Check the time."));
        if(needsTimeReview()){await reviewReminder(value);return;}
        data.title=value;
        // Preserve the actual second on relative reminders unless the time was edited.
        data.due_at=due?localDue(due):null;
        if(args.due_at && due===localTime(new Date(args.due_at)))data.due_at=args.due_at;
        if(due && !(Date.parse(data.due_at)>Date.now()))throw Error(tr("提醒时间应在未来。","Choose a future time."));
      }
    }
    const delayed=op==="send"&&$("schedule-run").checked;
    if(delayed)data.run_at=dispatchTime();
    const result=await mutate(delayed?"schedule":op,data);
    if(!state)return;
    $("review").close();pending=null;
    MemoryLibrary.saved(op);
    if(fromInput||op==="send")$("composer").value="";
    if(op==="send"){
      detachStep();selected.clear();$("choices").hidden=true;
    }
    await refresh();
    if(!state)return;
    if(delayed){
      show("todos");
      toast(tr("已预约，保持电脑和执行器在线。","Scheduled. Keep your computer and worker online."));
    }else if(op==="send")show("chat",result.thread_id);
    else if(op==="add"||op==="remember"){
      if(fromInput)show(op==="add"?"todos":"memory");
      toast(op==="add"?tr("已添加待办","To-do added"):tr("已保存记忆","Memory saved"));
    }else toast(tr("已删除","Deleted"));
  }catch(e){$("review-error").textContent=errorText(e);}
  finally{busy=false;$("cancel").disabled=$("confirm").disabled=false;}
}
for(const kind of ["todo","memory"]){
  $("local-"+kind).onclick=()=>{
    $("review").close();
    const text=$("composer").value.trim();
    draft(kind,text.slice(0,kind==="todo"?240:500),null,true);
    if($("draft-text").value.length!==text.length)$("review-error").textContent=tr("草稿已截短，请检查后保存。","Draft shortened. Check it before saving.");
  };
}
function settings(){if(state)$("preferences").showModal();}
$("settings").onclick=$("bell").onclick=settings;
$("settings-close").onclick=()=>$("preferences").close();
$("disconnect").onclick=disconnect;
$("retry-load").onclick=()=>{if(!refreshing)refresh();};
$("pair-form").onsubmit=e=>{e.preventDefault();pair($("pair-code").value.normalize("NFKC").replace(/[\s-]/g,""));};
$("review").oncancel=e=>{if(busy)e.preventDefault();};
$("cancel").onclick=()=>{$("review").close();pending=null;};
$("confirm").onclick=confirmAction;
$("send").onclick=submit;
$("continue-work").onclick=openContinuity;
$("composer").onkeydown=e=>{
  if(e.key==="Enter"&&!e.shiftKey&&!e.isComposing && (!matchMedia("(pointer:coarse)").matches||e.ctrlKey||e.metaKey)){
    e.preventDefault();submit();
  }
};
$("include-memory").onclick=()=>{$("choices").hidden=!$("choices").hidden;memoryCount();};
$("connect-agent").onclick=()=>ConnectGuide.open();
$("find").querySelector("kbd").textContent=/Mac|iPhone|iPad/.test(navigator.platform)?"⌘ K":"Ctrl K";
document.addEventListener("keydown",e=>{
  if(state&&!readOnly&&!busy&&!e.isComposing&&(e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==="k"&&!document.querySelector("dialog[open]")){
    e.preventDefault();$("find").click();
  }
});
$("activity-back").onclick=()=>show("today");
$("start-chat").onclick=$("new").onclick=()=>{show("chat",null);$("composer").focus();};
$("thread-select").onchange=()=>show("chat",Number($("thread-select").value)||null);
$("all-todos").onclick=()=>show("todos");
$("all-chats").onclick=()=>show("chat");
$("add-todo").onclick=()=>draft("todo","");
$("add-memory").onclick=()=>draft("memory","");
async function start(){
  translate();
  if("serviceWorker" in navigator)navigator.serviceWorker.addEventListener("message",e=>{
    if(!e.source||e.source!==navigator.serviceWorker.controller)return;
    const {todo,task,watch,insight,scope}=e.data||{};
    if(Number.isSafeInteger(todo)||Number.isSafeInteger(task)||Number.isSafeInteger(watch)||insight===1){
      target={todo,task,watch,insight,scope};refresh();
    }
  });
  const code=fragment.get("pair");
  let mustRevoke=false;
  try{
    if(local)bearer=sessionStorage.getItem(key)||"";
    mustRevoke=localStorage.getItem(locked)==="1";
  }catch{}
  if(code&&local){await pair(code);return;}
  if(mustRevoke){
    if(!local||bearer)await disconnect();
    else lock();
    return;
  }
  if(local&&!bearer){lock();return;}
  await refresh();
}
async function poll(){
  if(document.hidden||refreshing||busy||revoking||(!$("pair-form").hidden&&!state))return;
  await refresh();
}
document.addEventListener("visibilitychange",()=>{if(!document.hidden)poll();});
window.addEventListener("pageshow",e=>{if(e.persisted)poll();});
setInterval(poll,4000);
start();
