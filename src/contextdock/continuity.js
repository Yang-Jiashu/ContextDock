"use strict";

// A goal has a link to a reply only through a recorded step run. Never fall
// back to an unrelated chat if a linked reply has left the recent window.
function continuitySource(data,goalId,threadId){
  if(!goalId){
    const thread=data.threads.find(x=>x.id===threadId);
    const reply=thread?.turns.slice().reverse().find(x=>!x.stale&&x.status==="done"&&x.answer);
    return {reply};
  }
  const goal=data.goals.find(x=>x.id===goalId&&!x.completed&&x.total);
  if(!goal)return null;
  const items=goal.items.map(id=>data.todos.find(x=>x.id===id));
  const next=items.find(item=>item&&!item.done);
  if(!next)return null;
  for(const run of data.runs){
    if(run.status!=="done"||!goal.items.includes(run.item_id))continue;
    const thread=data.threads.find(x=>x.id===run.thread_id);
    const reply=thread?.turns.find(x=>x.task_id===run.task_id&&!x.stale&&x.status==="done"&&x.answer);
    if(reply)return {goal,next,reply};
  }
  return {goal,next};
}

function openContinuity(){
  if(!state||!["chat","today"].includes(view))return;
  const initial=state, page=view, thread=view==="chat"?current:null, step=linkedStep;
  const composer=$("composer"), draft=composer.value;
  const dlg=sheet(tr("继续工作","Continue work"),tr(
    "只追加到当前草稿。你可以再编辑，确认后才发送。",
    "Add text to your draft and review it before sending."
  ));
  const recipes=[
    [tr("提炼下一步","Next step"),tr("请提炼一个能立刻开始的具体步骤，说明需要什么，以及怎样才算完成。","Identify one next step I can start now, what I need and how to tell when it is done.")],
    [tr("交接摘要","Handoff"),tr("请为接手的人整理一份简短交接，列出目标、已确认进展、待核实信息和下一步。","Write a short handoff with the goal, confirmed progress, open questions and next action.")],
    [tr("找遗漏","Find gaps"),tr("请找出可能遗漏的限制、风险和未经验证的假设，按优先级给出核实方法。","Check for missing constraints, risks and unverified assumptions. Prioritize ways to check them.")]
  ];
  const panel=el("div","continuity"), choices=el("div","continuity-recipes");
  let recipe=0;
  recipes.forEach(([title],index)=>{
    const b=button("light",title,()=>{recipe=index;renderPreview();});
    choices.append(b);
  });
  const active=initial.goals.filter(x=>x.total&&!x.completed);
  const goals=el("select"), details=el("p","continuity-goal");
  goals.id="continuity-goal";label(goals,tr("引用进行中的目标","Reference an active goal"));
  goals.add(new Option(tr("不引用目标","No goal"),""));
  for(const g of active)goals.add(new Option(g.title+" · #"+g.id,String(g.id)));
  goals.hidden=!active.length;
  if(step&&active.some(x=>x.id===step.goal_id))goals.value=String(step.goal_id);
  const source=el("label","continuity-source row"), include=el("input"), caption=el("span");
  include.type="checkbox";include.id="continuity-answer";source.append(include,caption);
  const preview=el("pre","continuity-preview"), count=el("small","fine");
  preview.id="continuity-preview";preview.setAttribute("aria-live","polite");
  panel.append(choices,goals,details,source);
  if(step)panel.append(el("small","fine",tr("引用目标不会更改当前关联的步骤。","Referencing a goal keeps the current step linked.")));
  const heading=el("div","line");
  heading.append(el("strong","",tr("将追加的内容","Text to append")),count);
  panel.append(heading,preview);
  dlg.panel.append(panel);
  const append=dlg.action("append-continuity",tr("追加到草稿","Append to draft"),async()=>{
    const value=candidate();
    if(value.length>composer.maxLength)return;
    // The phone or another tab may have edited the goal since the sheet opened.
    const stamp=fresh+1;
    panel.inert=true;
    try{await refresh();}finally{panel.inert=false;}
    if(!dlg.live())return;
    if(!$("offline").hidden){dlg.error(tr("暂时无法核对来源，请联网后重试。","Reconnect to verify the source and try again."));return;}
    if(stamp!==fresh){dlg.error(tr("正在同步记录，请稍后再试。","Records are syncing. Try again shortly."));return;}
    if(page!==view||(page==="chat"&&thread!==current)||step!==linkedStep||draft!==composer.value||
       value!==candidate()||JSON.stringify(read(initial))!==JSON.stringify(read(state))){
      panel.hidden=true;append.hidden=true;
      dlg.error(tr("来源或草稿已变化，请关闭后重新选择。","The source or draft changed. Close and reopen to review it."));return;
    }
    closeSheet();composer.value=value;
    composer.dispatchEvent(new Event("input",{bubbles:true}));
    composer.focus();composer.setSelectionRange(value.length,value.length);
  });
  function read(data){return continuitySource(data,Number(goals.value),thread);}
  function candidate(){return draft+(draft?"\n\n":"")+preview.textContent;}
  function renderPreview(){
    const {goal,next,reply}=read(initial);
    Array.from(choices.children).forEach((b,i)=>b.setAttribute("aria-pressed",String(recipe===i)));
    const lines=[recipes[recipe][1]];
    details.hidden=false;
    if(goal){
      details.textContent=tr("已完成 ","Completed ")+goal.done+" / "+goal.total+" · "+tr("下一项 ","Next ")+next.title;
      lines.push(tr("目标 #","Goal #")+goal.id+" · "+goal.title,details.textContent);
    }else{
      details.hidden=!!reply;
      details.textContent=active.length?tr("可选一个目标，或只使用上面的提问。","Choose a goal or use the prompt on its own."):
        tr("暂无可引用的记录。先添加提问，再补充背景。","No records to quote yet. Add a prompt and fill in the context.");
    }
    source.hidden=!reply;
    caption.textContent="";
    if(reply){
      const origin=(goal?tr("目标答复","goal reply"):tr("当前对话答复","chat reply"))+" · "+reply.agent+" #"+reply.task_id;
      caption.textContent=tr("引用近期","Quote recent ")+origin;
      if(include.checked){
        const chars=Array.from(reply.answer), clipped=chars.length>600;
        lines.push(tr("引用","Quoted ")+origin+tr("（仅供参考）"," (reference only)"),
          chars.slice(0,600).join("")+(clipped?tr("…（已截断）","… (truncated)"):""));
      }
    }
    preview.textContent=lines.join("\n");
    const size=candidate().length;
    append.disabled=size>composer.maxLength;
    count.textContent=tr("追加后 ","After appending ")+size+" / "+composer.maxLength;
    dlg.error(append.disabled?tr("超出草稿上限，请减少引用或缩短原文。","Draft too long. Use fewer references or shorten your text."):"");
  }
  goals.onchange=()=>{include.checked=false;renderPreview();};
  include.onchange=renderPreview;
  renderPreview();
}
