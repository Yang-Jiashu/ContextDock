"use strict";

// A watch belongs to the personal workspace. No drafts or evidence in web storage.
const Attention=(()=>{
  const overview=()=>state?.watches||[];
  const enabled=()=>!readOnly&&Array.isArray(state?.watches);
  const finished=w=>["resolved","dismissed"].includes(w.status);
  // Align Today with the single alert selected by the push service.
  const dueFirst=(a,b)=>Number(b.alert)-Number(a.alert)||
    a.check_at.localeCompare(b.check_at)||a.id-b.id;
  const sourceKey=()=>JSON.stringify([state.memories,state.goals,state.todos,state.watch_links,state.runs]);
  const title=w=>tr(...({
    waiting:["关注中","Watching"], due:["待核实","Check now"], review:["有回复","Review reply"],
    changed:["依据有变","Source changed"], unavailable:["资料不全","Source missing"],
    covered:["步骤已完成","Step complete"], paused:["已暂停","Paused"],
    resolved:["已处理","Resolved"], dismissed:["不再关注","Dismissed"]
  }[w.status]||["待确认","Check status"]));
  const reason=w=>tr(...({
    awaiting:["到了核对时间，再看有没有结果。","Dori will check at the time you chose."],
    missing:["还没看到完成确认。已在线下处理的话，可以在这里确认。","No confirmation recorded. You can mark this handled offline."],
    memory_changed:["关联记忆更新了。原来的判断还适用吗？","A linked memory changed. Does your earlier decision still hold?"],
    memory_unavailable:["记忆已不可用。先暂停提醒，等你重新选择依据。","The memory is unavailable. Alerts are quiet until the source is available."],
    step_unavailable:["找不到关联步骤。先暂停提醒，等你重新选择步骤。","The step is unavailable. Alerts are quiet until you choose another step."],
    step_done:["目标步骤已完成，这里不再提醒。","The linked step is complete. No reminder needed."],
    reply_ready:["助理已有回复，等你确认是否达到预期。","An agent replied. Check whether the result meets your expectations."],
    reply_stale:["上次答复的依据变了，请重新核对。","A source used in the last reply changed. Review it again."],
    paused:["按你的选择，暂不提醒。","You paused these reminders."],
    resolved:["你已确认处理完毕。","You marked this as handled."],
    dismissed:["你选择了不再关注。","You decided to stop watching."]
  }[w.reason]||["请核对最新记录。","Check the latest records."]));

  function clear(){
    for(const id of ["watch-open","goal-watch","watch-cue"]){
      $(id).onclick=null;$(id).hidden=true;
    }
    $("watch-cue").replaceChildren();
  }
  function render(){
    if(!enabled())return clear();
    for(const id of ["watch-open","goal-watch"]){
      $(id).hidden=false;$(id).onclick=list;
    }
    const cue=$("watch-cue"), watch=overview().filter(w=>w.alert).sort(dueFirst)[0];
    cue.hidden=!watch;
    cue.onclick=null;
    cue.replaceChildren();
    if(watch){
      const main=el("span","grow");
      main.append(el("small","",t("watch")+" · "+title(watch)),
        el("strong","",watch.intent),
        el("span","watch-advice",watch.reason==="missing"?
          tr("还在等这个结果吗？","Still waiting for this? ")+watch.expectation:reason(watch)));
      cue.append(icon("watch"),main,icon("next"));
      cue.onclick=()=>detail(watch.id);
    }
    // A sheet can stay open through a remote change. Never replace a form draft.
    sheetSession?.watchUpdate?.();
  }
  function open(id){
    if(!enabled())return;
    if(document.querySelector("dialog[open]")){
      toast(tr("请先完成当前操作，再到「持续关注」查看。","Finish here, then open Watches."));
    }else detail(id);
  }
  function panel(heading,note=""){
    const dlg=sheet(heading,note);
    dlg.root=el("div","watch-panel");
    dlg.panel.append(dlg.root);
    $("goal-sheet").scrollTop=0;
    return dlg;
  }
  function list(){
    if(!enabled())return;
    const dlg=panel(t("watch"),tr(
      "记下你在等的结果。到了核对时间，小渡只在需要你确认时提醒。",
      "Tell Dori what you’re waiting for. At check time, only items that need your attention surface."
    ));
    const rows=el("div");rows.id="watch-list";
    const ideas=el("div");ideas.id="watch-ideas";
    dlg.root.append(ideas,rows);
    let suggestedFrom;
    dlg.action("watch-suggest",tr("从记录中找","Find ideas"),async()=>{
      suggestedFrom=sourceKey();
      const {suggestions}=await mutate("watch_suggest",{query:""});
      if(!dlg.live())return;
      ideas.replaceChildren(el("small","",suggestions.length?
        tr("这些是根据记录推测的关注点，选中后可修改。","Possible interests from your records. Edit before saving."):
        tr("暂时没有合适的线索。可以先添加目标或记忆。","No matches yet. Try adding a goal or a memory.")));
      for(const item of suggestions){
        const row=el("article","watch-idea");
        const use=button("text watch-adopt",tr("用这条起草","Use as draft"),async()=>{
          // This action copies a goal title or memory into an editable field.
          // Never carry an expired or forgotten source into a new watch.
          use.disabled=true;
          try{
            const data=await mutate("watch_suggest",{query:""});
            if(!dlg.live()||!row.isConnected)return;
            if(data.suggestions.some(s=>JSON.stringify(s)===JSON.stringify(item)))edit(null,item);
            else{
              ideas.replaceChildren();
              dlg.error(tr("记录已变化，请重新查找。","Records changed. Find ideas again."));
            }
          }catch(e){dlg.error(e);}finally{use.disabled=false;}
        },"edit");
        row.append(el("strong","",item.intent),evidence(item.evidence),use);
        ideas.append(row);
      }
      $("goal-sheet").scrollTop=0;
    },"light");
    dlg.action("watch-new",tr("新建关注","New watch"),()=>edit());
    let stamp;
    function fill(){
      if(ideas.childElementCount&&suggestedFrom!==sourceKey())ideas.replaceChildren();
      const watches=overview().slice().sort(dueFirst), key=JSON.stringify(watches);
      if(key===stamp)return;
      stamp=key;
      const history=el("details");history.id="watch-history";
      history.open=!!$("watch-history")?.open;
      history.append(el("summary","",tr("已结束","Closed")));
      rows.replaceChildren();
      if(!watches.length){
        const intro=el("div","watch-example");
        intro.append(icon("watch"),el("small","",tr("例如","Example")),
          el("strong","",tr("出发前，酒店确认入住了吗？","Did the hotel confirm before the trip?")),
          el("p","",tr("关联「确认预订」这一步。勾选完成后，就不会再提醒。","Link a booking step. Once you check it off, Dori stays quiet.")));
        rows.append(intro);
      }
      for(const w of watches){
        const row=button("watch-row",null,()=>detail(w.id));
        row.dataset.id=w.id;row.dataset.alert=String(w.alert);
        const main=el("span","grow");
        main.append(el("strong","",w.intent),el("small","",title(w)+" · "+when(w.check_at)));
        row.append(main,icon("next"));
        (finished(w)?history:rows).append(row);
      }
      if(history.childElementCount>1)rows.append(history);
    }
    sheetSession.watchUpdate=fill;
    fill();
  }

  function evidence(items,watch=null){
    const group=el("details","watch-evidence");
    group.append(el("summary","",tr("判断依据","Evidence")+" · "+items.length));
    if(!items.length)group.append(el("small","",tr("没有可引用的关联记录。","No linked records available.")));
    for(const e of items){
      const card=el("article"), origin=e.type==="memory"?MemoryLibrary.kindName(e):
        e.type==="goal"?tr("目标步骤","Goal step"):e.agent||t("chat");
      const labels=[origin+" #"+e.id+(e.revision?" · v"+e.revision:"")];
      if(e.reason==="linked")labels.push(tr("已关联","Linked"));
      if(e.reason==="changed")labels.push(tr("已更新","Updated"));
      if(e.reason==="related")labels.push("#"+e.source+tr(" 关联 "," related to ")+"#"+e.target);
      if(e.reason==="supports")labels.push("#"+e.source+tr(" 支持 "," supports ")+"#"+e.target);
      if(e.reason==="terms")labels.push(tr("关键词匹配","Matched words"));
      if(e.at)labels.push(when(e.at));
      card.append(el("small","",labels.join(" · ")));
      if(e.docthinker_id)card.append(el("small","","DocThinker · "+e.docthinker_scope+" · "+e.docthinker_id+" · v"+e.docthinker_version));
      if(e.source_task_id)card.append(el("small","",tr("来源 · 对话 #","Source · Chat #")+e.source_task_id));
      if(e.title&&e.title!==watch?.intent)card.append(el("strong","",e.title));
      card.append(el("p","",e.text));
      if(e.answer)card.append(el("p","watch-answer",e.answer));
      if(e.reason==="terms"&&e.terms?.length)card.append(el("small","",tr("共同提到","In common")+" · "+e.terms.join(" · ")));
      if(e.type==="goal"&&state.goals.some(g=>g.id===e.goal_id)){
        card.append(button("text",tr("查看目标","Open goal"),()=>{closeSheet();focusGoal(e.goal_id);},"next"));
      }
      if(e.type==="turn"&&state.threads.some(x=>x.id===e.thread_id)){
        card.append(button("text",tr("查看对话","Open chat"),()=>{closeSheet();show("chat",e.thread_id);},"chat"));
      }
      if(watch&&!finished(watch)){
        // Bring only explicit selections into the existing reviewed handoff.
        // A new head needs a fresh binding before it can become an attachment.
        if(e.type==="memory"&&["linked","related","supports"].includes(e.reason)){
          const box=el("input");box.type="checkbox";box.id="watch-include-memory-"+e.id;
          box.dataset.memory=String(e.id);box.dataset.revision=String(e.revision);
          const label=el("label","watch-include");
          label.append(box,el("span","",tr("起草时附上这条记忆","Attach this memory to the draft")));
          card.append(label);
        }
        if(e.type==="goal"&&e.reason==="linked"&&!e.done){
          const box=el("input");box.type="checkbox";box.id="watch-include-step";
          const label=el("label","watch-include");
          label.append(box,el("span","",tr("让答复回到这一步","Link the reply to this step")));
          card.append(label);
        }
      }
      group.append(card);
    }
    return group;
  }

  // Identity and revision travel together. An unavailable source can never
  // silently become a different memory or an unlinked watch on the next save.
  function edit(w=null,idea=null){
    const dlg=panel(w?tr("编辑关注","Edit watch"):tr("新建关注","New watch"));
    const seed=w||idea, requestId=randomId();
    const intent=field("watch-intent","text",tr("例如，准备出行","For example, get ready for a trip"),160);
    const expectation=field("watch-expectation","textarea",tr("例如，收到酒店的入住确认","For example, a booking confirmation from the hotel"),300);
    expectation.rows=2;
    const check=el("input");check.type="datetime-local";check.id="watch-check";
    const step=el("select");step.id="watch-step";
    const memory=el("select");memory.id="watch-memory";
    const zone=Intl.DateTimeFormat().resolvedOptions().timeZone;
    const sources=el("small","watch-hint");
    function add(input,name){
      const caption=el("label","watch-field",name);caption.htmlFor=input.id;
      dlg.root.append(caption,input);
    }
    add(intent,tr("你在意的事","What matters to you?"));
    add(expectation,tr("你在等什么结果？","What are you waiting for?"));
    add(check,tr("什么时候核对？","When should Dori check?")+(zone?" · "+zone:""));
    add(step,tr("跟踪目标步骤（可选）","Watch a goal step (optional)"));
    add(memory,tr("留意这条记忆的变化（可选）","Watch a memory for changes (optional)"));
    dlg.root.append(sources,el("p","fine",tr("保存在电脑上，有编辑权限的配对设备可见。","Saved on your computer and visible to paired devices with edit access.")+" "+
      (state.phone.subscribed?tr("已开启通知。","Alerts are on."):tr("要接收推送，请在设置中开启通知。","Enable alerts in Settings for push notifications."))));
    intent.value=seed?.intent||"";
    expectation.value=seed?.expectation||"";
    check.value=localTime(w?new Date(w.check_at):new Date(Date.now()+3600000));
    const unavailable=tr("已不可用，请重新选择","Unavailable. Choose again.");
    function choices(selector,none,options,selectedId){
      selector.replaceChildren(new Option(none,""));
      for(const [id,text] of options)selector.add(new Option(text,String(id)));
      if(selectedId){
        selector.value=String(selectedId);
        if(!selector.value)selector.add(new Option(unavailable,"-",false,true));
      }
    }
    function fill(stepId,memoryId){
      const openItems=new Map(state.todos.filter(x=>!x.done).map(x=>[x.id,x.title]));
      const steps=state.goals.flatMap(g=>g.items.filter(id=>openItems.has(id)).map(id=>[id,g.title+" · "+openItems.get(id)]));
      choices(step,tr("不关联步骤","No step"),steps,stepId);
      choices(memory,tr("不关联记忆","No memory"),state.memories.map(m=>[m.id,"#"+m.id+" · "+m.body]),memoryId);
      showSelection();
    }
    function showSelection(){
      const lines=[];
      for(const input of [step,memory])if(input.value)lines.push(input.selectedOptions[0].text);
      const m=state.memories.find(x=>x.id===Number(memory.value));
      if(m&&m.id===seed?.memory?.id&&(m.revision||1)!==seed.memory.revision){
        lines.push(tr("保存后改用新版记忆","Saving will use the updated memory")+" · v"+seed.memory.revision+" → v"+m.revision);
      }
      sources.textContent=lines.join("\n");
    }
    step.onchange=memory.onchange=showSelection;
    fill(seed?.step?.item_id,seed?.memory?.id);
    if(idea?.step)expectation.value=state.todos.find(x=>x.id===idea.step.item_id)?.title||"";
    dlg.action("watch-back",t("cancel"),()=>w?detail(w.id):list(),"light");
    const save=dlg.action("watch-save",w?tr("保存并关注","Save and watch"):tr("开始关注","Start watching"),async()=>{
      for(const input of [intent,expectation,check,step,memory]){
        if(!input.validity.valid||input.value==="-"||(!input.value.trim()&&input.tagName!=="SELECT")){
          input.focus();dlg.error(tr("请核对此项。","Check this field."));return;
        }
      }
      const item=Number(step.value), goal=state.goals.find(g=>g.items.includes(item));
      const m=state.memories.find(x=>x.id===Number(memory.value));
      const data={
        intent:intent.value.trim(),expectation:expectation.value.trim(),
        check_at:w&&check.value===localTime(new Date(w.check_at))?w.check_at:localDue(check.value),
        memory:m?{id:m.id,revision:m.revision||1}:null,
        step:goal?{goal_id:goal.id,item_id:item}:null
      };
      const result=await saveChange(dlg,w?"watch_edit":"watch_create",
        {...data,...(w?identity(w):{request_id:requestId})});
      if(result)detail(result.id);
    });
    let previous=sourceKey(), memories=state.memories;
    sheetSession.watchUpdate=()=>{
      const key=sourceKey();
      if(key!==previous){
        const id=Number(memory.value), m=state.memories.find(x=>x.id===id);
        const old=memories.find(x=>x.id===id);
        previous=key;memories=state.memories;
        fill(step.value,memory.value);
        if(id&&m&&(old?.revision||1)!==(m.revision||1)){
          memory.add(new Option(tr("记忆已变化，请重新选择","Memory changed. Choose again."),"-",false,true));
          showSelection();
        }
      }
      if(w&&overview().find(x=>x.id===w.id)?.revision!==w.revision){
        save.disabled=true;dlg.error(tr("关注已变化，请关闭后重新核对。","Watch changed. Close and check it again."));
      }
    };
    intent.focus({preventScroll:true});
  }

  const identity=w=>({watch_id:w.id,expected_revision:w.revision});
  async function saveChange(dlg,operation,data){
    if(dlg.root.inert)return;
    dlg.root.inert=dlg.controls.inert=true;
    try{
      const result=await mutate(operation,data);
      if(!dlg.live())return;
      sheetSession.watchUpdate=null;
      await refresh();
      if(dlg.live())return result;
    }finally{dlg.root.inert=dlg.controls.inert=false;}
  }
  async function detail(id){
    const dlg=panel(t("watch"),tr("正在核对记录…","Checking records…"));
    let w;
    try{w=await mutate("watch_detail",{watch_id:id});}
    catch(e){if(dlg.live()){dlg.panel.querySelector(".sub").remove();dlg.error(e);}return;}
    if(!dlg.live())return;
    dlg.panel.querySelector(".sub").remove();
    const data=el("div","watch-focus");
    data.dataset.alert=String(w.alert);
    data.append(el("small","",title(w)+" · "+when(w.check_at,true)),
      el("strong","",w.intent),el("p","",w.expectation),el("div","",reason(w)));
    const facts=evidence(w.evidence,w);
    facts.id="watch-evidence";
    const actions=el("div","watch-tools");
    dlg.root.append(data,facts,actions);
    const act=async(action,until=null)=>{
      if(action==="delete"&&!confirm(tr("永久删除此关注？关联的目标和记忆会保留。","Delete this watch? Linked goals and memories will stay.")))return;
      const result=await saveChange(dlg,"watch_act",{...identity(w),action,until});
      if(result)list();
    };
    function tool(id,caption,run,art){
      const b=button("text",caption,async()=>{
        if(!dlg.live()||b.disabled)return;
        b.disabled=true;dlg.error("");
        try{await run();}catch(e){dlg.error(e);}finally{b.disabled=false;}
      },art);
      b.id="watch-"+id;actions.append(b);
    }
    tool("edit",tr("编辑","Edit"),()=>edit(w),"edit");
    if(!finished(w)){
      if(w.alert)tool("snooze",tr("一小时后","In one hour"),()=>act("snooze",new Date(Date.now()+3600000).toISOString()),"time");
      if(w.status==="paused")tool("resume",tr("恢复关注","Resume"),()=>act("resume"));
      else tool("pause",tr("暂停","Pause"),()=>act("pause"));
      tool("dismiss",tr("不再关注","Dismiss"),()=>act("dismiss"));
    }
    tool("delete",t("delete"),()=>act("delete"),"bin");
    if(!finished(w)){
      const draft=button("light",tr("起草提问","Draft a question"),async()=>{
        if(draft.disabled)return;
        draft.disabled=true;
        try{
          const current=await mutate("watch_detail",{watch_id:id});
          if(!dlg.live())return;
          if(!draft.isConnected)return;
          if(current.revision!==w.revision||current.reason!==w.reason||
             JSON.stringify(current.evidence)!==JSON.stringify(w.evidence)){changed();return;}
          const memoryIds=[];
          for(const box of facts.querySelectorAll("input[data-memory]:checked")){
            const source=state.memories.find(m=>m.id===Number(box.dataset.memory));
            if(!source||(source.revision||1)!==Number(box.dataset.revision)){changed();return;}
            memoryIds.push(source.id);
          }
          const step=$("watch-include-step")?.checked?w.step:null;
          const prompt=tr("结合下列目标和预期结果，帮我找出一件值得核实的事，建议下一步。不要代我操作。","Suggest one thing to verify and one next step. Do not take any action for me.");
          if(replaceDraft([prompt,w.intent,w.expectation].join("\n\n"),step)&&memoryIds.length){
            for(const memoryId of memoryIds)selected.add(memoryId);
            $("choices").hidden=false;
            setupComposer();
          }
        }catch(e){dlg.error(e);}finally{draft.disabled=false;}
      },"chat");
      draft.id="watch-draft";
      dlg.root.append(draft,el("small","watch-note",tr("默认只起草目标和预期。可在「判断依据」中勾选记忆或关联步骤，预览后再发送。","Draft the goal and expectation. Optionally select memories or a step in Evidence. Preview before sending.")));
    }
    dlg.action("watch-back",tr("全部关注","All watches"),list,"light");
    if(!finished(w))dlg.action("watch-resolve",tr("已处理","Mark handled"),()=>act("resolve"));
    function changed(){
      sheetSession.watchUpdate=null;
      dlg.root.replaceChildren(el("p","sub",tr("记录已变化，请重新查看。","Records changed. Check again.")),
        button("light",tr("重新查看","Reload"),()=>detail(id)));
      $("watch-resolve")?.remove();
    }
    const previous=sourceKey();
    sheetSession.watchUpdate=()=>{
      const item=overview().find(x=>x.id===id);
      if(!item||item.revision!==w.revision||item.reason!==w.reason||item.status!==w.status||
        item.task_id!==w.task_id||item.alert!==w.alert||
        previous!==sourceKey())changed();
    };
  }
  return {clear,render,open};
})();
