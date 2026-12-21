"use strict";

// The home feed summarizes the same bounded thread history as Chats. A turn
// has a delivery status, not a read receipt. Never label old replies as new.
const Activity=(()=>{
  let filter="all", expanded=false;
  const phase=thread=>{
    const relay=Relay.find(thread.id);
    if(relay?.status==="needs_review")return "attention";
    if(relay&&["waiting","reviewing"].includes(relay.status))return "working";
    const turn=thread.turns.at(-1);
    if(turn.status==="expired")return "attention";
    return ["open","claimed"].includes(turn.status)?"working":"answered";
  };
  const copy=()=>({
    all:tr("全部","All"), attention:tr("需处理","Review"), working:tr("进行中","Active"),
    answered:tr("已回复","Replied")
  });
  function choose(next){
    filter=next;expanded=false;feed();
  }
  function since(turn){
    const stamp=new Date(turn.updated_at);
    if(!Number.isFinite(stamp.getTime()))return "";
    const minutes=Math.floor((Date.now()-stamp.getTime())/60000);
    // Clocks can differ between the phone and host. Show the host time on skew.
    const time=stamp.toLocaleTimeString(zh()?"zh-CN":"en-US",{hour:"2-digit",minute:"2-digit",hour12:false});
    if(minutes<0||minutes>=1440)return when(turn.updated_at);
    if(!["open","claimed"].includes(turn.status))return time;
    const duration=minutes<1?tr("刚刚","just now"):minutes<60?tr(minutes+" 分钟",minutes+" min"):tr(Math.floor(minutes/60)+" 小时",Math.floor(minutes/60)+" h");
    if(turn.status==="open")return tr("等待接单 · ","Waiting · ")+duration;
    return minutes<1?tr("刚刚开始","Just started"):tr("已运行 "+duration,"Running for "+duration);
  }
  function line(thread){
    const turn=thread.turns.at(-1),kind=phase(thread);
    const item=button("thread",null,()=>show("chat",thread.id));
    if(readOnly)item.id="activity-"+thread.id;
    item.dataset.phase=kind;
    const engine=state.workers.find(w=>w.name===turn.agent)?.engine;
    const [symbol]=ConnectGuide.style(engine);
    const agent=el("span","avatar");
    agent.dataset.engine=engine||"";
    agent.append(icon(symbol));
    const rest=el("div","grow");
    const status=kind==="attention"?tr("未完成","Stopped"):turn.status==="open"?tr("排队中","Queued"):copy()[kind];
    const first=el("div","subject");
    first.append(el("strong","",thread.title),el("span","phase",status));
    const sub=el("small","byline");
    const relay=Relay.find(thread.id);
    const detail=relay&&["waiting","reviewing","needs_review"].includes(relay.status)?Relay.status(relay):
      kind==="attention"&&readOnly?tr("请在电脑上查看","Check your computer"):
      kind==="attention"?tr("打开对话检查并重新提问","Open to review and ask again"):
      !readOnly&&turn.stale?tr("依据已变化，旧回复仅供回看","Source changed. Review the earlier reply in chat."):
      turn.answer||since(turn)||t(turn.status);
    if(turn.updated_at)item.title=thread.title+" · "+when(turn.updated_at);
    sub.append(el("span","agent-name",turn.agent),el("span","excerpt",detail));
    if(turn.updated_at&&kind==="answered")sub.append(el("time","",since(turn)));
    rest.append(first,sub);
    item.append(agent,rest);
    return item;
  }
  function feed(){
    const names=copy(), group=$("status-filters"),list=$("latest"),more=$("more-threads");
    const threads=state.threads;
    const sets={all:threads,attention:[],working:[],answered:[]};
    for(const thread of threads)sets[phase(thread)].push(thread);
    // Keep the chosen filter even if the final job has just finished.
    const buttons=[];
    if(threads.length){
      for(const [id,caption] of Object.entries(names)){
        if(id!=="all"&&!sets[id].length&&filter!==id)continue;
        const b=button("",caption,()=>{
          choose(id);
          group.querySelector('[aria-pressed=true]')?.focus({preventScroll:true});
        });
        b.dataset.filter=id;
        b.setAttribute("aria-pressed",String(filter===id));
        b.append(el("small","",String(sets[id].length)));
        buttons.push(b);
      }
    }else filter="all";
    group.hidden=threads.length<2&&filter==="all";
    group.setAttribute("aria-label",tr("按任务状态筛选","Filter activity by status"));
    group.replaceChildren(...buttons);
    const result=filter==="all"?[...sets.attention,...sets.working,...sets.answered]:sets[filter];
    list.replaceChildren(...result.slice(0,expanded?result.length:4).map(line));
    more.hidden=result.length<=4;
    more.textContent=expanded?tr("收起","Show less"):tr("再看 "+(result.length-4)+" 条","Show "+(result.length-4)+" more");
    more.onclick=()=>{
      expanded=!expanded;feed();
      if(!expanded)$("activity").scrollIntoView({block:"nearest"});
    };
    if(!result.length){
      if(threads.length){
        list.append(button("empty",tr("这里已清空，查看全部动态","Nothing here. View all activity"),()=>choose("all"),"next"));
      }else if(readOnly){
        const box=el("div","start-here");
        box.append(icon("chat"),el("strong","",t("nochat")),
          el("p","",tr("在电脑上发起对话后，这里会自动显示进度和回复。","Start a chat on your computer to see progress and replies here.")));
        list.append(box);
      }else{
        const connected=!!state.workers.length;
        const box=el("div","start-here");
        box.append(icon(connected?"chat":"adapter"),
          el("strong","",connected?tr("发起第一条对话","Start your first chat"):tr("让电脑上的 Agent 接手任务","Connect your first agent")),
          el("p","",connected?tr("输入任务，选好 Agent，预览后再发送。","Write a request, choose an agent and review before sending."):
            tr("连接后可以查看进度、接收回复，或把对话交给另一个 Agent。","Follow requests here and hand a conversation to another agent.")));
        box.append(connected?button("text",tr("写下任务","Write a request"),()=>$("composer").focus(),"edit"):
          button("text",t("connectAgent"),()=>ConnectGuide.open(),"next"));
        list.append(box);
      }
    }
  }
  function render(){
    const threads=state.threads;
    const paused=(state.plans||[]).filter(p=>p.status==="needs_review").length;
    const need=threads.filter(x=>phase(x)==="attention").length, busy=threads.filter(x=>phase(x)==="working").length;
    const due=scheduled(),late=due.filter(x=>x.due_at&&Date.parse(x.due_at)<Date.now()).length;
    const count=need||paused||late||busy||due.length;
    let title;
    if(need)title=tr(need+" 个未完成的请求需要查看",need+(need===1?" request needs review":" requests need review"));
    else if(paused)title=tr(paused+" 条预约已暂停",paused+(paused===1?" scheduled request paused":" scheduled requests paused"));
    else if(late)title=tr(late+" 项待办已逾期",late+(late===1?" overdue to-do":" overdue to-dos"));
    else if(busy)title=tr(busy+" 个任务进行中",busy+(busy===1?" active request":" active requests"));
    else if(count)title=tr("今天还有 "+count+" 项待办",count+(count===1?" to-do left today":" to-dos left today"));
    else if(readOnly)title=tr("查看进度和回复","Follow progress and replies");
    else title=state.workers.length?tr("从一件想做的事开始。","What would you like to work on?"):tr("可以先记一条待办或提醒。","Start with a to-do or reminder.");
    const summary=$("summary");
    summary.replaceChildren(el("span","",title));
    summary.disabled=!count;
    if(count)summary.append(icon("next"));
    summary.onclick=()=>{
      if(need||(!paused&&!late&&busy)){
        choose(need?"attention":"working");
        $("activity").scrollIntoView({block:"start"});
        $("latest").querySelector("button")?.focus({preventScroll:true});
      }else show("todos");
    };
    feed();
  }
  function clear(){
    filter="all";expanded=false;
    $("status-filters").replaceChildren();$("summary").onclick=null;
    $("more-threads").textContent="";
  }
  return {phase,render,clear};
})();
