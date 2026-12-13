"use strict";

// Two fresh requests, one explicit authorization. The server owns the timer,
// validates the workers and prepares the second request, even if this tab sleeps.
const Relay=(()=>{
  let session=null;
  const pending=new Set();
  const field=name=>$("relay-"+name);
  const list=()=>readOnly?[]:state?.relays||[];
  function find(id){
    const item=list().find(item=>item.thread_id===id);
    if(!item)return;
    // A later, independent follow-up should no longer inherit an old relay status.
    const last=state.threads.find(x=>x.id===id)?.turns.at(-1)?.task_id;
    if(last===item.task_id||last===item.review_task_id)return item;
  }
  const firstAnswered=item=>state.threads.find(x=>x.id===item.thread_id)?.turns
    .some(t=>t.task_id===item.task_id&&t.status==="done");
  function status(item){
    switch(item.status){
      case "waiting":return firstAnswered(item)?tr("已回复，即将交给 "+item.reviewer,"Reply ready. Passing to "+item.reviewer+" soon"):
        tr("等待 "+item.agent+" 回复","Waiting for "+item.agent);
      case "reviewing":return tr(item.reviewer+" 正在复核",item.reviewer+" is reviewing");
      case "done":return tr("复核完成","Review complete");
      case "cancelled":return tr("已取消自动复核","Automatic review cancelled");
      default:return tr("自动接力中断，请检查对话","Relay stopped. Check this chat");
    }
  }
  function setup(){
    const open=field("open");
    open.querySelector("span").textContent=tr("双人接力","Relay");
    label(open,tr("让两个 Agent 接力完成任务","Have two agents work in sequence"));
    open.onclick=start;
    label(field("close"),tr("关闭","Close"));
    label(field("swap"),tr("交换顺序","Swap agents"));
    field("first").textContent=tr("先回答","Answer");
    field("second").textContent=tr("再复核","Review");
    field("question").textContent=tr("交给他们的任务","Your request");
    field("text").placeholder=tr("描述一个需要第二个 Agent 把关的任务…","What should the second agent double-check?");
    field("example").textContent=tr("填入示例","Try an example");
    field("example").onclick=()=>{
      field("text").value=tr("登录页刚修过闪退，请列出 3 个回归测试，写清步骤和预期结果。",
        "List 3 regression tests for a login crash fix, including steps and expected results.");
      field("text").focus();
    };
    field("scope").textContent=tr("另开一段对话，不含之前的聊天、目标或工具权限。",
      "Starts a new chat without earlier conversations, goals or tool access.");
    field("back").textContent=tr("修改","Edit");
    field("close").onclick=()=>field("dialog").close();
    field("dialog").oncancel=e=>{if(session?.working)e.preventDefault();};
    field("dialog").onclose=()=>{if(!field("dialog").open)reset();};
    field("back").onclick=()=>{session.preview=null;step();};
    field("next").onclick=advance;
    field("allow").onchange=()=>{field("next").disabled=!field("allow").checked;};
    field("swap").onclick=()=>{
      const a=field("agent"),b=field("reviewer");
      [a.value,b.value]=[b.value,a.value];
      Dock.animate(field("dialog").querySelector(".relay-path"),[{opacity:.65,transform:"translateY(3px)"},{}],220);
    };
  }
  // The composer may target just one worker. Never carry consent over to a
  // second worker, even when both were selected in the same browser tab.
  function memoryPicker(){
    const job=session;
    const records=state.memories.slice().sort((a,b)=>Number(selected.has(b.id))-Number(selected.has(a.id)));
    job.library=state.memories;
    const previous=field("memories");
    previous?.remove();
    if(!records.length)return;
    const panel=el("details"), summary=el("summary"), count=el("span");
    panel.id="relay-memories";
    panel.open=!!previous?.open;
    const update=()=>{
      const n=job.picks.size;
      count.textContent=n?tr("已选 "+n+" 条",n+" selected"):tr("未附加","None");
      panel.classList.toggle("attached",n>0);
    };
    summary.append(icon("memory"),el("span","grow",tr("给两位 Agent 附上记忆","Share memories with both agents")),count);
    const list=el("div","relay-choices");
    panel.append(summary,el("p","fine",tr("只发送在这里勾选的内容。","Only memories checked here will be sent.")));
    if(records.length>5){
      const search=el("input");
      search.type="search";
      search.placeholder=tr("查找要分享的记忆","Find a memory");
      label(search,search.placeholder);
      const empty=el("p","fine",tr("找不到匹配的记忆。","No matching memories."));
      search.oninput=()=>{
        const query=search.value.trim().toLowerCase();
        for(const row of list.children)row.hidden=!row.textContent.toLowerCase().includes(query);
        empty.hidden=!!list.querySelector("label:not([hidden])");
      };
      search.value=previous?.querySelector("input[type=search]")?.value||"";
      panel.append(search,empty);
    }
    for(const entry of records){
      const row=el("label"), box=el("input");
      box.type="checkbox";
      box.value=String(entry.id);
      box.checked=job.picks.has(entry.id);
      box.onchange=()=>{
        field("error").textContent="";
        if(box.checked&&job.picks.size>=20){
          box.checked=false;
          field("error").textContent=tr("最多附上 20 条记忆。","Choose up to 20 memories.");
          return;
        }
        if(box.checked)job.picks.set(entry.id,entry);
        else job.picks.delete(entry.id);
        update();
      };
      row.append(box,el("span","",entry.body));
      list.append(row);
    }
    panel.append(list);
    panel.querySelector("input[type=search]")?.oninput();
    field("scope").before(panel);
    update();
  }
  function checkSelection(){
    if(!session||session.working||state.memories===session.library)return;
    const changed=(a,b)=>!b||a.id!==b.id||a.body!==b.body||a.revision!==b.revision;
    const prior=session.library;
    session.library=state.memories;
    if(prior.length===state.memories.length&&!prior.some((entry,i)=>changed(entry,state.memories[i])))return;
    if([...session.picks.values()].some(entry=>changed(entry,state.memories.find(m=>m.id===entry.id)))){
      session.preview=session.request=null;
      session.picks.clear();
      field("memories")?.remove();
      field("body").replaceChildren();
      field("instruction").replaceChildren();
      step();
      field("error").textContent=tr("记忆有变动，已清空选择。请重新核对。","A memory changed. Select again before sharing.");
    }
    memoryPicker();
  }
  function reset(){
    if(session?.working)working(false);
    session=null;
    field("memories")?.remove();
    for(const id of ["body","instruction","send-to","pass-to","terms","error","agent","reviewer"])
      field(id).replaceChildren();
    field("consent").querySelector("span").textContent="";
    field("text").value="";
    field("allow").checked=false;
  }
  function clear(){
    if(field("dialog").open)field("dialog").close();
    reset();pending.clear();
    for(const id of ["active","watch"]){field(id).replaceChildren();field(id).hidden=true;}
    field("open").hidden=true;
  }
  function start(){
    if(!state||readOnly||session||busy||sending||state.workers.length<2)return;
    session={stamp:draftStamp(),picks:new Map()};
    memoryPicker();
    const names=state.workers.map(w=>w.name);
    const first=names.includes($("worker").value)?$("worker").value:names[0];
    for(const id of ["agent","reviewer"])field(id).replaceChildren(...names.map(n=>new Option(n,n)));
    field("agent").value=first;
    field("reviewer").value=names.find(n=>n!==first);
    field("text").value=$("composer").value;
    step();
    field("dialog").showModal();
  }
  function step(){
    const preview=session.preview;
    field("dialog").scrollTop=0;
    field("setup").hidden=!!preview;
    field("review").hidden=field("back").hidden=!preview;
    field("allow").checked=false;
    field("error").textContent="";
    field("title").textContent=preview?tr("确认两次发送","Check both requests"):tr("双人接力","Agent relay");
    field("intro").textContent=preview?tr("首次回复生成后，小渡会自动交给第二个 Agent。","Dori will pass the first reply to the second agent automatically."):
      tr("一个 Agent 先回答，另一个检查遗漏和错误。","One agent answers. Another checks for gaps and mistakes.");
    field("next").textContent=preview?tr("开始接力","Start relay"):tr("预览两步","Review both steps");
    field("next").disabled=!!preview;
    if(!preview)return;
    const model=(name,engine,version)=>[name,engine===name?null:engine,version].filter(Boolean).join(" · ");
    field("send-to").textContent=model(preview.agent,preview.engine,preview.model);
    field("body").textContent=preview.body;
    field("pass-to").textContent=model(preview.reviewer,preview.reviewer_engine,preview.reviewer_model);
    field("instruction").textContent=preview.review_text;
    const external=[preview.engine,preview.reviewer_engine].includes("stdio");
    field("terms").textContent=tr(
      "首次回复后等待 10 秒，发出前可取消复核。授权最多有效 30 分钟。两次调用都可能收费，内容和答复会存入"+(state.isolated?"个人空间":"项目共享记录")+"，配对设备可见。",
      "We wait 10 seconds after the first reply. Cancel before review starts. Authorization lasts up to 30 minutes. Both calls may incur fees. Content and replies are saved in "+(state.isolated?"your personal space":"the project journal")+" and visible on paired devices."
    )+(external?tr(" 外部程序拥有本机用户权限，可访问文件和网络。"," External adapters run with desktop user permissions, including file and network access."):"");
    field("consent").querySelector("span").textContent=session.picks.size?tr(
      "我同意把选中的 "+session.picks.size+" 条记忆发给两位 Agent，并将原问题和 "+preview.agent+" 的首次答复自动交给 "+preview.reviewer+" 复核。",
      "I agree to share the selected memories ("+session.picks.size+") with both agents and forward my question and "+preview.agent+"'s first reply to "+preview.reviewer+" for review."
    ):tr(
      "我同意将原问题和 "+preview.agent+" 即将生成的回复自动发给 "+preview.reviewer+" 复核。",
      "I authorize sharing my question and "+preview.agent+"'s upcoming reply with "+preview.reviewer+" for review.");
  }
  function working(value){
    session.working=value;
    for(const input of field("setup").querySelectorAll("input"))input.disabled=value;
    for(const id of ["close","back","next","text","agent","reviewer","example","swap","allow"])field(id).disabled=value;
    field("next").setAttribute("aria-busy",String(value));
    field("next").disabled=value||!!session.preview&&!field("allow").checked;
  }
  async function advance(){
    const job=session;
    if(!job||job.working||!state||readOnly)return;
    field("error").textContent="";
    const text=field("text").value.trim(), agent=field("agent").value, reviewer=field("reviewer").value;
    if(!text){field("text").focus();field("error").textContent=tr("请填写任务。","Enter your request.");return;}
    if(agent===reviewer){field("error").textContent=tr("请选择两个不同的 Agent。","Choose two different agents.");return;}
    if(![agent,reviewer].every(name=>state.workers.some(w=>w.name===name))){
      field("error").textContent=tr("Agent 已离线，请关闭并重新选择。","An agent went offline. Close and choose again.");
      return;
    }
    working(true);
    try{
      if(!job.preview){
        job.request={text,agent,reviewer,lang:language};
        if(job.picks.size)job.request.memory_ids=[...job.picks.keys()];
        const preview=await mutate("relay_preview",job.request);
        if(session!==job)return;
        job.preview=preview;
        job.request={...job.request,digest:preview.digest,request_id:randomId()};
        step();return;
      }
      if(!field("allow").checked)return;
      const item=await mutate("relay",job.request);
      if(session!==job)return;
      if(job.stamp===draftStamp()&&$("composer").value.trim()===job.request.text&&!linkedStep&&!selected.size)
        $("composer").value="";
      working(false);
      field("dialog").close();reset();
      await refresh();
      if(!state||readOnly)return;
      if(state.threads.some(x=>x.id===item.thread_id))show("chat",item.thread_id);
      else toast(tr("接力已提交，请在任务动态中查看。","Relay submitted. Check Agent activity."));
    }catch(error){
      if(session===job)field("error").textContent=errorText(error);
    }finally{if(session===job){working(false);checkSelection();}}
  }
  async function cancel(item){
    if(!state||readOnly||pending.has(item.id))return;
    pending.add(item.id);render();
    try{
      await mutate("relay_cancel",{relay_id:item.id});
      if(state)toast(tr("后续复核已取消，首次请求保留。","Review cancelled. The first request is unchanged."));
    }catch{
      if(state)toast(tr("未能确认取消，请检查接力进度。","Could not confirm cancellation. Check relay progress."));
    }finally{
      pending.delete(item.id);
      if(state){await refresh();render();}
    }
  }
  function card(item,home){
    const box=el("article","relay-card");
    box.dataset.relay=item.status;
    const info=el("div","grow"),path=el("div","relay-track");
    path.append(icon(item.status==="done"?"send":"route"),el("b","",item.agent),icon("next"),el("b","",item.reviewer));
    info.append(path,el("small","",status(item)));
    if(home){
      const thread=state.threads.find(x=>x.id===item.thread_id);
      const open=thread?button("relay-link",null,()=>show("chat",thread.id)):el("div");
      open.append(el("strong","",item.title||thread?.title),info);
      box.append(open);
    }else box.append(info);
    if(item.status==="waiting"){
      const stop=button("text",tr("取消复核","Cancel review"),()=>cancel(item));
      stop.disabled=pending.has(item.id);
      box.append(stop);
    }
    return box;
  }
  function render(){
    if(!state||readOnly){clear();return;}
    checkSelection();
    field("open").hidden=state.workers.length<2;
    const active=list().filter(item=>["waiting","reviewing"].includes(item.status));
    field("active").hidden=view!=="today"||!active.length;
    field("active").replaceChildren(...(view==="today"?active.map(x=>card(x,true)):[]));
    const item=view==="chat"&&find(current);
    field("watch").hidden=!item;
    field("watch").replaceChildren(...(item?[card(item,false)]:[]));
  }
  return {setup,render,find,status,clear};
})();
