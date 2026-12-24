"use strict";

// Reuse the private goal sheet. No schedules or preference evidence in browser storage.
const Secretary=(()=>{
  const name=()=>tr("秘书","Secretary");
  const cycles=()=>({hour:tr("每小时","Hourly"),day:tr("每天","Daily"),week:tr("每周","Weekly"),month:tr("每月","Monthly"),year:tr("每年","Yearly")});
  const policies=()=>({brief:tr("静默整理","Private brief"),remind:tr("到时提醒","Remind me"),adaptive:tr("按偏好决定是否提醒","Follow my preferences"),review:tr("交给我确认","Ask me to review")});
  const phases=()=>({active:tr("跟进中","Active"),paused:tr("已暂停","Paused"),done:tr("已完成","Done"),stopped:tr("已停止","Stopped")});
  const stamp=v=>new Date(v).toLocaleString(zh()?"zh-CN":"en",{dateStyle:"medium",timeStyle:"short"});
  const request=(op,args={})=>mutate("secretary_"+op,args);
  const canEdit=()=>state?.phone?.local===true;
  let current, viewing;
  function clear(){
    if(current?.live())closeSheet();
    current=viewing=null;
    const b=$("secretary-open");b.hidden=true;b.onclick=null;b.replaceChildren();
  }
  function render(){
    if(!state?.stream||readOnly)return clear();
    if(current?.live())current.refreshQuiet?.();
    if(viewing&&current?.live()&&viewing.token!==state.stream.token){
      // The stream clock also advances once per minute. Refresh its evidence
      // without reopening the sheet or discarding the owner's place in history.
      const d=current, {id,before}=viewing;
      viewing.token=state.stream.token;
      const token=viewing.token;
      const sensitive=[d.context,d.links].filter(Boolean);
      for(const node of sensitive)node.hidden=true;
      detail(id,before).then(data=>{
        if(!d.live()||token!==viewing?.token)return;
        if(!d.data)return show(id,before,data);
        if(d.data!==JSON.stringify(data))return show(id,before,data);
        for(const node of sensitive)node.hidden=false;
      }).catch(e=>{if(d.live())d.error(e);});
    }
    const b=$("secretary-open");b.hidden=false;b.textContent=name();b.onclick=list;
  }
  function page(title,note){
    viewing=null;
    const d=sheet(title,note);
    d.box=el("div","stream-panel sec-panel");d.panel.append(d.box);
    $("goal-sheet").scrollTop=0;current=d;return d;
  }
  function section(title,...items){
    const s=el("section","sec-block");s.append(el("small","",title),...items);return s;
  }
  function trigger(d,caption,action){
    const b=button("light",caption,async()=>{
      if(!d.live()||b.disabled)return;
      b.disabled=true;d.error("");
      try{await action();}catch(e){d.error(e);}finally{b.disabled=false;}
    });
    return b;
  }
  async function list(){
    const d=page(name(),tr("记下为什么要做、下一步和边界。电脑上的助理运行时会按时跟进。","Keep the reason, next step and boundaries together. Leave your assistant running to follow up on time."));
    if(canEdit())d.action("sec-new",tr("新建长期意图","New commitment"),()=>edit());
    try{
      const data=await request("list");
      if(!d.live())return;
      if(!data.intents.length){
        d.example=section(tr("例如","Example"),
          el("strong","",tr("每月复盘一次，留出周末陪家人","Protect family weekends")),
          el("p","",tr("每月最后一天整理下月的出差安排。改票前先问我。","Review next month’s travel at month-end. Ask before changing a ticket.")));
        d.box.append(d.example);
      }
      const reasons={
        schedule:tr("排期需调整","Schedule needs attention"),owner:tr("需要本人决定","Your decision is needed"),
        conflict:tr("两条依据有冲突","Two sources disagree"),depends:tr("前提可能有变","A prerequisite may have changed"),
        change:tr("原决定可能有变化","Earlier decision may have changed"),reminder:tr("到期提醒","Reminder due")
      };
      const focus=canEdit()&&data.intents.find(i=>i.state==="active"&&i.id===data.focus?.id);
      const items=focus?[focus,...data.intents.filter(i=>i!==focus)]:data.intents;
      for(const item of items){
        const row=button("stream-card","",()=>show(item.id)),body=el("div");
        const open=data.reviews.some(r=>r.intent_id===item.id&&r.open);
        if(item===focus&&reasons[data.focus.reason])body.append(el("small","sec-focus",reasons[data.focus.reason]));
        body.append(el("small","",open?tr("待你核对","For review"):phases()[item.state]+" · "+cycles()[item.every]),
          el("strong","",item.title));
        if(item.state==="active"||item.state==="paused")body.append(el("p","",item.next));
        if(item.next_at)body.append(el("small","",stamp(item.next_at)));
        row.append(body,icon("next"));d.box.append(row);
        if(item===focus)d.priority=row;
      }
    }catch(e){d.error(e);}
    if(d.live()&&canEdit())quietPanel(d);
  }
  // Only the owner sees inferred interests. Keep the list usable even if
  // discovery is unavailable, and never retry a write on a stale signal.
  function quietPanel(d){
    const panel=el("section","sec-quiet");panel.id="sec-quiet";
    panel.setAttribute("aria-label",tr("主动发现","Quiet discovery"));
    panel.append(el("small","",tr("正在读取本机线索…","Checking local signals…")));
    if(d.priority)d.priority.after(panel);
    else d.box.prepend(panel);
    const live=()=>d.live()&&canEdit()&&state.stream&&!readOnly;
    let token,snapshot,busy=false;
    async function load(op="quiet",args={}){
      if(!live()||busy)return;
      busy=true;token=state.stream.token;
      panel.setAttribute("aria-busy","true");
      for(const b of panel.querySelectorAll("button"))b.disabled=true;
      try{
        const data=await request(op,{lang:language,...args});
        if(!live()||token!==state.stream.token)return;
        const next=JSON.stringify([data.enabled,data.paused,data.focus,data.cards,data.grants,data.history,data.rhythms]);
        if(next!==snapshot){
          quietView(panel,data,!!d.priority,load);
          if(d.example)d.example.hidden=!!data.cards.length;
          snapshot=next;
        }
        if(op==="quiet_feedback"){
          const replies={useful:tr("已记下这条线索有用。","Marked as useful."),
            less:tr("已记下你希望少看此类建议。","Preference saved for fewer suggestions like this."),
            snooze:tr("已推迟 24 小时。","Snoozed for 24 hours."),done:tr("已标记为处理完毕。","Marked as done.")};
          panel.querySelector('[role="status"]').textContent=replies[args.action];
        }
        if(op!=="quiet")refresh();
      }catch{
        if(!live())return;
        snapshot=null;
        if(d.example)d.example.hidden=false;
        const warning=el("small","",op==="quiet"?tr("暂时无法读取主动发现。","Discovery is unavailable."):
          tr("未能确认操作结果，请重新读取。","Couldn’t confirm the change. Reload to check."));
        warning.setAttribute("role","alert");
        panel.replaceChildren(warning,button("text",tr("重新读取","Reload"),()=>load()));
      }finally{
        busy=false;
        if(live()){
          panel.removeAttribute("aria-busy");
          for(const b of panel.querySelectorAll("button"))b.disabled=false;
          panel.classList.remove("sec-refreshing");
          d.refreshQuiet();
        }
      }
    }
    d.refreshQuiet=()=>{
      if(!live())return panel.remove();
      if(token!==state.stream.token){
        panel.classList.add("sec-refreshing");
        load();
      }
    };
    load();
  }
  function quietView(panel,{enabled,paused,focus,cards,grants,history,rhythms=[]},priority,load){
    const kinds={conflict:tr("依据有分歧","Conflicting evidence"),absence:tr("缺少近况","Missing update"),
      shift:tr("重心有变","Shift in focus"),dependency:tr("前提有变","Dependency changed"),
      trend:tr("近期趋势","Recent trend"),interest:tr("持续关注","Recurring interest"),
      promise:tr("可能的承诺","Possible commitment"),deadline:tr("截止时间","Deadline"),
      warning:tr("风险提示","Service warning"),incident:tr("工作流运行","Workflow run"),
      request:tr("可能的请求","Possible request")};
    const roles={owner:tr("承诺人","Person who made the commitment"),recipient:tr("收件人","Recipient"),
      coordinator:tr("协调人","Coordinator"),choice:tr("决策人","Decision maker"),
      maintainer:tr("维护者","Maintainer"),waiting:tr("请求发起人","Requester")};
    const stages={shown:tr("已置顶","Shown for review"),promised:tr("待履行","Delivery pending"),
      recheck:tr("需重新核对","Recheck needed"),partial:tr("可能只交付了部分","Possibly sent in part"),
      partial_ack:tr("部分交付后收到回复","Reply after partial delivery"),acknowledged:tr("收到回应","Reply received"),
      sent:tr("已发出","Sent"),answered:tr("已回复","Answered"),risk:tr("可能受影响","At risk"),
      revised:tr("时间可能有变","Time may have changed"),dated:tr("原文已注明","Time identified"),
      verify:tr("时间待核实","Verify timing"),open:tr("待排查","Needs investigation"),
      pending:tr("重试中","Retry in progress"),resolved:tr("已恢复","Recovered"),
      requested:tr("待查看","For review"),coordinating:tr("待协调","Coordination needed"),
      waiting:tr("等待对方回复","Awaiting their reply")};
    const actions={grant:tr("已授权跟进","Follow-up allowed"),revoke:tr("已撤销授权","Permission revoked"),
      created:tr("已添加私密待办","Private to-do added"),updated:tr("已更新私密待办","Private to-do updated"),
      withdrawn:tr("已撤回待办","To-do withdrawn"),completed:tr("已完成待办","To-do completed"),
      useful:tr("有用","Useful"),less:tr("减少同类建议","Fewer suggestions"),snooze:tr("稍后再看","Snoozed"),done:tr("已处理","Done")};
    const title=el("div","line sec-quiet-title"),heading=el("strong","row",tr("主动发现","Quiet discovery"));
    heading.prepend(icon("branch"));
    const toggle=button(enabled?"text":"light",enabled?tr("暂停发现","Pause discovery"):
      paused?tr("继续发现","Resume discovery"):tr("开启发现","Enable discovery"),()=>{
      if(enabled&&grants.length&&!confirm(tr("暂停会撤销全部自动跟进授权，撤回未完成的自动待办，保留反馈。继续吗？",
        "Pausing revokes all follow-up permissions and withdraws pending automatic to-dos. Keep your feedback and pause?")))return;
      load("quiet_set",{enabled:!enabled});
    });
    toggle.id="sec-quiet-toggle";title.append(heading,toggle);
    const open=new Set([...panel.querySelectorAll("details[open]")].map(x=>x.id));
    const notice=el("small","sec-notice");notice.setAttribute("role","status");
    panel.replaceChildren(title,notice);
    function fold(id,caption){
      const box=el("details","sec-lead");
      box.id=id;box.open=open.has(id);box.append(el("summary","",caption));return box;
    }
    function localTime(iso){
      const time=el("time","",stamp(iso));
      time.dateTime=iso;
      return time;
    }
    function matter(box,why,c){
      if(roles[c.role])box.append(el("small","sec-role",tr("可能的角色 · ","Possible role · ")+roles[c.role]));
      if(c.due){
        const due=el("div","sec-due");
        due.append(el("small","",tr("本地截止时间（待核实）","Possible cutoff in your time zone")),localTime(c.due));
        if(c.zone)due.append(el("small","sec-zone",tr("原文时区 · ","Source time zone · ")+c.zone));
        box.append(due);
      }
      if(c.coinciding?.length){
        const others=el("details","sec-lead sec-coinciding"),list=el("ul");
        for(const peer of c.coinciding)list.append(el("li","",peer.topic));
        others.append(el("summary","",tr("同一时间的其他事项","Other items at this time")+" · "+c.coinciding.length),list);
        box.append(others);
      }
      if(c.options?.some(iso=>iso!==c.due)){
        const choices=el("details","sec-lead sec-options"),times=el("ul");
        for(const iso of c.options){
          const item=el("li"),time=el("time","",iso);
          time.dateTime=iso;item.append(time);
          if(c.option_quotes?.[iso])item.append(el("blockquote","",c.option_quotes[iso]));
          times.append(item);
        }
        choices.append(el("summary","",tr("待核实的备选时间（UTC）","Unconfirmed times (UTC)")+" · "+c.options.length),times);
        box.append(choices);
      }
      box.append(el("p","",c.reason));
      // Source passages are untrusted. Keep them separate from the suggested step.
      if(c.note||c.condition){
        const excerpt=el("div","sec-excerpt");
        if(c.note&&c.condition&&(c.note.includes(c.condition)||c.condition.includes(c.note))){
          excerpt.append(el("small","",tr("原文中的条件 · 未核实","Unverified condition in the source")),
            el("blockquote","sec-note sec-condition",c.note.length>c.condition.length?c.note:c.condition));
        }else{
          if(c.note)excerpt.append(el("small","",tr("原文摘录 · 未核实","Unverified source text")),
            el("blockquote","sec-note",c.note));
          if(c.condition)excerpt.append(el("small","",tr("原文中的条件 · 未核实","Unverified condition in the source")),
            el("blockquote","sec-condition",c.condition));
        }
        box.append(excerpt);
      }
      if(c.observed){
        const observed=el("small","sec-observed",tr("来源时间 · ","Source time · "));
        observed.append(localTime(c.observed));why.append(observed);
      }
      if(c.timeline?.length){
        const changes=el("ol","sec-timeline");
        for(const event of c.timeline){
          const item=el("li");
          item.append(el("span","",stages[event.stage]||tr("状态更新","Status update")),localTime(event.at));
          changes.append(item);
        }
        why.append(el("small","",tr("本机状态记录","Local timeline")),changes);
      }
    }
    function signal(c){
      const box=el("div","sec-signal"),key=c.key;
      const why=el("details","sec-lead");
      const review={local:tr("本机规则","Local rules"),confirm:tr("本机模型支持跟进","Local model suggests follow-up"),
        uncertain:tr("本机模型无法判断","Local model uncertain"),dismiss:tr("本机模型建议略过","Local model suggests skipping")};
      why.classList.add("sec-proof");
      why.append(el("summary","",tr("查看依据","Evidence")+" · "+c.quotes.length),
        el("small","",[review[c.verdict],tr("启发式评分 ","Heuristic score ")+c.confidence+"/100",
          c.days&&tr("个人记录涉及 "+c.days+" 天","Personal records across "+c.days+(c.days===1?" day":" days"))].filter(Boolean).join(" · ")));
      const label=[kinds[c.kind]||c.kind,stages[c.stage]].filter(Boolean).join(" · ");
      box.append(el("small","sec-kind",label),el("strong","",c.headline));
      if(c.stage)matter(box,why,c);
      else box.append(el("p","",c.reason));
      for(const q of c.quotes){
        const cite=el("div","sec-cite");
        cite.append(el("small","",stamp(q.at)+" · "+q.kind+" #"+q.id),el("p","",q.text));why.append(cite);
      }
      if(c.anchor&&!c.note)box.append(el("small","sec-anchor",(c.intent_id?tr("你的安排 · ","Your plan · "):tr("你曾提到 · ","You mentioned · "))+c.anchor));
      if(c.next)box.append(el("p","sec-next",tr("下一步 · ","Next step · ")+c.next));
      if(c.draft){
        const draft=el("details","sec-lead sec-draft");
        draft.append(el("summary","",tr("核实草稿 · 仅本机，未发送","Verification draft · Local, unsent")),el("p","",c.draft));
        box.append(draft);
      }
      box.append(why);
      if(c.todo_id)box.append(el("small","sec-handled",tr("已跟进 · 私密待办 #","Handled · Private to-do #")+c.todo_id));
      const pausedBy={less:actions.less,snooze:tr("已推迟 24 小时","Snoozed for 24 hours"),done:actions.done,completed:actions.completed,
        owner:tr("请先核对长期意图。","Review the commitment first.")};
      if(pausedBy[c.policy])box.append(el("small","sec-handled",pausedBy[c.policy]));
      const votes=el("div","stream-row sec-feedback");
      for(const [action,caption] of [["useful",actions.useful],["less",tr("少看此类","Show less")],
        ["snooze",tr("稍后 24 小时","Snooze 24h")],["done",actions.done]]){
        const b=button("light",caption,()=>load("quiet_feedback",{key,action}));
        b.dataset.vote=action;votes.append(b);
      }
      box.append(votes);
      if(c.can_grant!==false&&!["stale","owner"].includes(c.policy)&&!grants.some(g=>g.topic===c.topic)){
        const detail=el("details","sec-lead sec-permission");
        detail.append(el("summary","",c.episode?tr("仅跟进这件事","Follow just this matter"):tr("自动跟进这个主题","Follow this topic automatically")),
          el("strong","",c.topic),
          el("p","",c.episode?tr("仅维护一条无日期的核对待办，完成或撤权后停止。获准查看待办的设备只会看到通用步骤。","Keep one undated check until completion or revocation. Authorized devices see only the general step."):tr("有变化需要跟进时，在本机添加或更新一条无日期的私密待办。已授权设备可以看到待办和主题。撤销授权会撤回未完成的自动待办。",
            "Keep one private, undated to-do on this computer when a change needs follow-up. Authorized devices can see the topic and to-do. Revoking removes the pending automatic to-do.")),
          el("small","",tr("不发消息、不推送、不改日历。","No messages, alerts or calendar changes.")),
          button("solid",tr("允许跟进 30 天","Allow for 30 days"),()=>load("quiet_grant",{key})));
        box.append(detail);
      }
      return box;
    }
    const lead=priority?null:focus;
    const timing=tr("标记专注任务完成的时段，会用于优化你另行授权的同主题排期。",
      "When you mark focus blocks done, the time helps schedule future blocks you authorize for that topic.");
    if(!enabled)panel.append(el("p","",paused?
      tr("主动发现已暂停。恢复后，如需自动待办，请重新授权。","Discovery is paused. After resuming, grant new permissions for automatic to-dos."):
      tr("根据你已授权的来源和跟进中的意图，在本机发现值得关注的变化。",
        "Spot changes on this computer using sources you’ve authorized and active commitments.")+" "+timing));
    else if(lead){
      const item=signal(lead);item.id="sec-signal";panel.append(item);
    }else if(!priority)panel.append(el("p","",cards.length?
      tr("目前没有需要你处理的变化。","Nothing needs your attention right now."):
      tr("暂无线索。可在「洞察」连接来源。","No signals yet. Connect a source in Insights.")));
    const permissions=grants.length>1?fold("sec-grants",tr("自动跟进权限","Automatic follow-ups")+" · "+grants.length):panel;
    for(const g of grants){
      const row=el("div","line sec-grant"),info=el("div","grow");
      const todo=cards.find(c=>c.topic===g.topic&&c.todo_id)?.todo_id;
      info.append(el("strong","",g.topic+(todo?tr(" · 私密待办 #"," · Private to-do #")+todo:"")),
        el("small","",tr("自动跟进至 ","Automatic until ")+when(g.until)));
      row.append(info,button("light",tr("撤销授权","Revoke"),()=>load("quiet_revoke",{grant_id:g.id})));permissions.append(row);
    }
    if(permissions!==panel)panel.append(permissions);
    const others=cards.filter(c=>c.key!==lead?.key);
    if(enabled&&others.length){
      const topics=fold("sec-interests",(lead?tr("其他关注主题","Other interests"):tr("关注的主题","Interests"))+" · "+others.length);
      const states={watch:tr("留意中","Watching"),focus:tr("待查看","For review"),
        handled:tr("已跟进","Handled"),quiet:tr("暂不打扰","Quiet")};
      for(const c of others){
        const entry=el("details","sec-lead");
        entry.append(el("summary","",c.topic+" · "+states[c.state]));
        entry.ontoggle=()=>{
          if(entry.open&&!entry.querySelector(".sec-signal"))entry.append(signal(c));
        };
        topics.append(entry);
      }
      panel.append(topics);
    }
    if(enabled&&rhythms.length){
      const times=fold("sec-rhythms",tr("常用专注时段","Focus patterns")+" · "+rhythms.length);
      times.append(el("small","",timing));
      for(const r of rhythms){
        const period=r.period==="morning"?tr("上午","Morning"):tr("下午","Afternoon");
        times.append(el("p","",[r.topic,period,r.zone,r.days+tr(" 天"," days")].join(" · ")));
      }
      panel.append(times);
    }
    if(history.length){
      const log=fold("sec-quiet-history",tr("近期处理","Recent activity")+" · "+history.length);
      for(const event of history){
        const row=el("div","sec-event");
        row.append(el("strong","",actions[event.action]||event.action),el("span","",event.topic),el("small","",stamp(event.at)));
        log.append(row);
      }
      panel.append(log);
    }
    panel.append(el("small","sec-boundary",tr("发现记录仅本机可见。自动待办须逐个主题授权。不发消息、不推送、不改日历。",
      "Discovery history stays on this computer. Automatic to-dos require permission for each topic. No messages, alerts or calendar changes.")));
    if(enabled||paused)panel.append(button("text sec-forget",tr("忘记发现记录","Forget discovery history"),()=>{
      if(confirm(tr("关闭主动发现，清除发现记录、反馈、时段偏好、自动跟进授权和自动待办？原始来源和长期意图会保留。",
        "Disable discovery and erase its history, feedback, timing patterns, permissions and automatic to-dos? Sources and commitments stay in place.")))
        load("quiet_forget");
    }));
  }
  const statuses=()=>({
    progress:tr("有进展","Progress"),waiting:tr("等回复","Waiting"),blocked:tr("遇到阻碍","Blocked"),
    changed:tr("改变决定","Changed direction"),completed:tr("已完成","Completed")
  });
  const dateInput=t=>new Date(t.getTime()-t.getTimezoneOffset()*60000).toISOString().slice(0,16);
  const commitment=i=>({id:i.id,revision:i.revision});
  function editor(d,item={}){
    const form=el("form","sec-form"),inputs={};
    form.onsubmit=e=>e.preventDefault();d.box.append(form);
    function add(key,caption,type,value,limit,required=true){
      const lbl=el("label","",caption);
      const node=typeof type==="object"?el("select"):field("sec-"+key,type,caption,limit);
      if(typeof type==="object")for(const [k,v] of Object.entries(type))node.add(new Option(v,k));
      node.id="sec-"+key;node.value=item?.[key]??value;node.required=required;
      node.oninput=()=>node.setCustomValidity("");
      inputs[key]=node;lbl.append(node);form.append(lbl);return node;
    }
    function values(){
      const args={};
      for(const [k,node] of Object.entries(inputs)){
        if(node.disabled)continue;
        args[k]=node.value.trim();
        if(node.required&&!args[k])node.setCustomValidity(tr("请填写这一项。","Enter a value."));
      }
      return form.reportValidity()?args:null;
    }
    return {add,form,values};
  }
  function checkpoint(i){
    const d=page(tr("记录进展","Record progress"),i.title+" · v"+i.revision);
    const {add,values,form}=editor(d);
    form.classList.add("sec-checkpoint");
    const status=add("status",tr("目前怎么样","Status"),statuses(),"progress");
    add("outcome",tr("发生了什么","What happened"),"textarea","",720);
    const why=add("why",tr("现在为什么这样做","New reason"),"textarea","",480);
    const next=add("next",tr("下一步","Next step"),"text",i.next,240);
    add("evidence",tr("依据或出处（选填）","Reference (optional)"),"text","",180,false);
    const note=el("small");d.box.append(note);
    status.onchange=()=>{
      const end=status.value==="completed";
      why.parentElement.hidden=why.disabled=status.value!=="changed";
      next.parentElement.hidden=next.disabled=end;
      note.textContent=end?tr("保存后结束跟进，保留历史。","Saving ends this commitment and keeps its history."):
        tr("保存后会关闭此前的提醒和排期委托。","Saving closes previous reminders and delegated time blocks.");
    };
    status.onchange();
    d.action("sec-back",tr("返回","Back"),()=>show(i.id),"light");
    d.action("sec-save-progress",tr("保存进展","Save progress"),async()=>{
      const args=values();if(!args)return;
      if(args.status==="changed"&&args.why===i.why)return d.error(tr("请写下新的理由。","Provide a new reason."));
      await request("checkpoint",{...commitment(i),...args});
      if(d.live())await show(i.id);
    });
  }
  function delegate(i){
    const d=page(tr("委托排期","Delegate a focus block"),i.next);
    const {add,form,values}=editor(d);
    form.classList.add("sec-schedule");
    const zone=Intl.DateTimeFormat().resolvedOptions().timeZone;
    const now=Date.now(),day=86400000;
    const first=add("not_before",tr("最早开始","No earlier than")+" · "+zone,"datetime-local","",24,false);
    const deadline=add("deadline",tr("截止时间","Deadline")+" · "+zone,"datetime-local",dateInput(new Date(now+3*day)));
    deadline.max=first.max=dateInput(new Date(now+31*day));
    deadline.min=dateInput(new Date(now));
    add("window_start",tr("每日开始","Daily start")+" · "+i.zone,"time","09:00");
    add("window_end",tr("每日结束","Daily end")+" · "+i.zone,"time","18:00");
    const minutes=add("minutes",tr("时长（分钟）","Minutes"),"number","45");
    minutes.min="15";minutes.max="180";
    add("priority",tr("优先级","Priority"),{1:tr("最低","Lowest"),2:tr("低","Low"),3:tr("普通","Normal"),4:tr("高","High"),5:tr("最高","Highest")},"3");
    const allow=el("input");allow.type="checkbox";allow.id="sec-calendar-free";
    const consent=el("label","sec-consent");
    consent.append(allow,el("span","",tr("未接入日历时，也允许按上述时段排期","Allow planning without a connected calendar")));
    d.box.append(consent,el("small","",tr("只为这一步安排一次私密待办。31 天内可自动避开冲突，不改外部日历。","One private reminder for this step. May move around conflicts within 31 days. External calendars stay unchanged.")));
    d.action("sec-back",tr("返回","Back"),()=>show(i.id),"light");
    d.action("sec-authorize",tr("授权一次","Authorize once"),async()=>{
      const args=values();if(!args)return;
      for(const key of ["not_before","deadline"]){
        if(!args[key]){delete args[key];continue;}
        const t=new Date(args[key]);
        if(!Number.isFinite(t.getTime())||dateInput(t)!==args[key])return d.error(tr("请选择有效的本地时间。","Choose a valid local time."));
        args[key]=t.toISOString();
      }
      if(args.deadline<=(args.not_before||new Date().toISOString()))return d.error(tr("截止时间需要晚于开始时间。","Move the deadline after the start."));
      try{
        await mutate("autonomy_grant",{...commitment(i),...args,minutes:+args.minutes,priority:+args.priority,calendar_free:allow.checked});
      }catch(e){
        if(/Connect a working calendar/.test(e.message))return d.error(tr("请连接可用日历，或在没有日历时明确允许排期。","Connect a working calendar, or allow planning without one."));
        if(/work window/.test(e.message))return d.error(tr("请在同一天内留出足够长的时段。","Choose a longer window on the same day."));
        throw e;
      }
      if(d.live())await show(i.id);
    });
  }
  function schedule(d,i,grant){
    if(!canEdit()||i.state!=="active")return;
    const group=section(tr("专注排期","Focus block"));group.id="sec-schedule";
    const row=el("div","stream-row");
    if(grant){
      const state={planned:tr("已排期","Scheduled"),review:tr("待核对","For review"),stale:tr("已失效","Invalidated"),
        expired:tr("已到期","Expired"),revoked:tr("已撤销","Revoked"),done:tr("本次已完成","Block completed")};
      const reasons={
        first_free:tr("最早空档","First free slot"),preference:tr("已考虑时段偏好","Time preference considered"),
        conflict_resolved:tr("已避开冲突","Avoided a conflict"),calendar_changed:tr("日历有变","Calendar changed"),
        calendar_scope_changed:tr("日历来源有变","Calendar sources changed"),calendar_unavailable:tr("日历暂不可用","Calendar unavailable"),
        no_slot:tr("没有足够长的空档","No slot fits"),missed:tr("已错过","Missed block"),
        active_conflict:tr("当前时段有冲突","Conflict in progress"),owner_review:tr("需要本人确认","Owner review needed"),
        intent_changed:tr("意图已更新","Commitment changed"),year_without_update:tr("已一年未更新","No update for a year"),...statuses()
      };
      group.append(el("strong","",[state[grant.state],reasons[grant.reason]].filter(Boolean).join(" · ")));
      if(grant.start)group.append(el("p","",stamp(grant.start)+" · "+grant.minutes+tr(" 分钟"," min")));
    }
    if(grant&&["planned","review"].includes(grant.state)){
      group.append(el("small","",tr("截止 · ","Deadline · ")+stamp(grant.deadline)));
      const finish=async op=>{await mutate("autonomy_"+op,{grant_id:grant.id});if(d.live())await show(i.id);};
      if(grant.state==="planned")row.append(trigger(d,tr("本次已做完","Mark block done"),()=>finish("done")));
      row.append(trigger(d,tr("撤销委托","Revoke"),()=>finish("revoke")));
    }else row.append(trigger(d,tr("委托排期","Delegate a focus block"),()=>delegate(i)));
    group.append(row);d.box.append(group);
  }
  function summary(intro,c){
    if(c.last){
      const result=el("div","sec-result");
      result.append(el("small","",tr("上次结果 · ","Last outcome · ")+statuses()[c.last.status]+" · "+stamp(c.last.at)),
        el("p","",c.last.outcome));
      if(c.last.evidence)result.append(el("small","",tr("依据 · ","Reference · ")+c.last.evidence));
      intro.append(result);
    }
    if(c.unresolved)intro.append(el("strong","",tr("下一步 · ","Next step · ")+c.unresolved));
    if(c.uncertainties.length){
      const flags={...statuses(),owner_review:tr("需本人确认","Owner review needed"),source_conflict:tr("来源有分歧","Sources disagree"),
        year_without_update:tr("超过一年未更新","No update for a year"),preference_conflict:tr("偏好有变化","Preference may have changed"),
        preference_stale:tr("偏好过期","Outdated preference"),preference_uncertain:tr("偏好尚不明确","No clear preference")};
      intro.append(el("p","sec-flags",tr("待确认 · ","Unresolved · ")+c.uncertainties.map(k=>flags[k]||k).join(" / ")));
    }
    if(c.previous_decision){
      const past=el("details","sec-lead");past.id="sec-previous";const p=c.previous_decision;
      past.append(el("summary","",tr("此前决定","Previous decision")+" · v"+p.revision),
        el("small","",tr("已于以下时间替换 · ","Superseded · ")+stamp(c.changed_at)),el("p","",p.why),el("p","",p.next));
      if(p.constraint)past.append(el("small","",p.constraint));
      intro.append(past);
    }
  }
  function crossSources(d,links){
    if(!links.length)return;
    const group=el("details","stream-group");group.id="sec-links";d.links=group;
    group.append(el("summary","",tr("跨来源依据","Cross-source evidence")+" · "+links.length));
    const kinds={related:tr("相关","Related"),change:tr("变化","Change"),depends:tr("依赖","Dependency"),
      conflict:tr("有分歧","Conflict"),supports:tr("相互印证","Supporting evidence")};
    for(const entry of links){
      const pair=el("div","sec-cite");
      pair.append(el("small","",[kinds[entry.relation]||kinds.related,entry.basis==="model"?tr("模型推断","Model inference"):tr("规则关联","Rule-based link")].join(" · ")));
      for(const side of ["source","target"])pair.append(el("strong","",entry[side+"_title"]),el("p","",entry[side+"_quote"]));
      group.append(pair);
    }
    d.box.append(group);
  }
  function edit(item){
    const d=page(item?tr("修改跟进","Edit commitment"):tr("新建长期意图","New commitment"));
    const {add,values}=editor(d,item);
    const t=new Date();t.setDate(t.getDate()+1);t.setHours(9,0,0,0);
    const first=dateInput(t);
    add("title",tr("持续跟进什么","What to follow"),"text","",120);
    add("why",tr("为什么重要","Why it matters"),"textarea","",480);
    add("next",tr("下一步","Next step"),"text","",240);
    add("constraint",tr("不能越过的边界（选填）","Boundaries (optional)"),"text","",480,false);
    add("at",tr("首次跟进时间","First check-in"),"datetime-local",first);
    add("zone",tr("时区","Time zone"),"text",Intl.DateTimeFormat().resolvedOptions().timeZone||"UTC",80);
    add("every",tr("重复","Repeat"),cycles(),"month");
    add("policy",tr("处理方式","Action"),policies(),"brief");
    add("topic",tr("偏好归类（默认同标题）","Preference topic (defaults to title)"),"text","",120,false);
    d.box.append(el("small","",tr("只会生成私密简报或待办。不会发信、改约或付款。","Creates a private brief or reminder. Never emails, reschedules or pays.")));
    const request_id=crypto.randomUUID();
    d.action("sec-back",tr("返回","Back"),()=>item?show(item.id):list(),"light");
    d.action("sec-save",tr("保存","Save"),async()=>{
      const args=values();if(!args)return;
      if(!args.topic)args.topic=args.title;
      if(item)for(const k of Object.keys(args))if(item[k]===args[k])delete args[k];
      if(item&&!Object.keys(args).length)return show(item.id);
      const r=item?await request("revise",{id:item.id,revision:item.revision,...args}):await request("track",{request_id,...args});
      if(d.live())await show(r.intent.id);
    });
  }
  function related(d,context){
    if(!context.length)return;
    const group=section(tr("同主题线索","Related insights"));
    group.id="sec-context";d.context=group;
    for(const lead of context){
      const entry=el("details","sec-lead");
      const summary=el("summary","",lead.headline);
      const lines=el("div","sec-evidence");
      entry.append(summary,lines);
      entry.ontoggle=async()=>{
        lines.replaceChildren();
        if(!entry.open||!d.live())return;
        try{
          const {insight,records}=await mutate("stream_detail",{key:lead.key,lang:language});
          if(!entry.open||!d.live())return;
          lines.append(el("p","",insight.suggestion));
          for(const r of records){
            const cite=el("div","sec-cite");
            cite.append(el("small","",stamp(r.at)+" · "+r.title),el("p","",r.text));
            lines.append(cite);
          }
        }catch(e){
          if(entry.open&&d.live())lines.replaceChildren(el("p","",tr("依据已变化，请重新打开。","Evidence changed. Reopen this commitment.")));
        }
      };
      group.append(entry);
    }
    d.box.querySelector("#sec-preference").after(group);
  }
  function timeline(history,progress){
    const log=el("details","stream-group sec-history");log.id="sec-history";
    log.append(el("summary","",tr("变更记录","History")+" · "+history.length));
    const events={...phases(),...statuses(),created:tr("已建立","Created"),revised:tr("已修改","Revised"),active:tr("已恢复","Resumed")};
    for(const h of history){
      const item=el("div","sec-cite");
      const snap=h.snapshot;
      item.append(el("small","","v"+h.revision+" · "+events[h.event]+" · "+stamp(h.at)),
        el("strong","",snap.title),el("p","",snap.why));
      const event=progress.find(m=>m.revision===h.revision);
      if(event)item.append(el("p","",tr("结果 · ","Outcome · ")+event.outcome));
      if(snap.state==="active"||snap.state==="paused")item.append(el("p","",tr("下一步 · ","Next step · ")+snap.next));
      if(snap.constraint)item.append(el("p","",snap.constraint));
      item.append(el("small","",cycles()[snap.every]+" · "+snap.zone+" · "+policies()[snap.policy]));
      log.append(item);
    }
    return log;
  }
  async function detail(id,before){
    const [data,plan]=await Promise.all([request("show",before?{id,before}:{id}),
      canEdit()?mutate("autonomy_list",{}):null]);
    return {...data,grant:plan?.grants.find(g=>g.intent_id===id)};
  }
  async function show(id,before,loaded){
    const d=page(tr("长期意图","Commitment"));
    viewing={id,before,token:state.stream.token};
    d.action("sec-list",tr("全部","All"),list,"light");
    try{
      const data=loaded||await detail(id,before);
      const {intent:i,preference:p,reviews,history,next_before,context=[],continuity,related:links,grant}=data;
      if(!d.live())return;
      d.data=JSON.stringify(data);
      const ref={id,revision:i.revision};
      const change=async(op,args)=>{
        await request(op,args);
        if(d.live())await show(id);
      };
      const intro=el("div","stream-intro");
      intro.append(el("small","",phases()[i.state]+" · "+cycles()[i.every]+" · "+policies()[i.policy]),
        el("h3","",i.title),el("p","",i.why));
      summary(intro,continuity);
      if(i.constraint)intro.append(el("p","",i.constraint));
      if(i.next_at&&i.state==="active"){
        const due=new Date(i.next_at)<=new Date()?tr("待跟进 · ","Check-in due · "):tr("下次 · ","Next · ");
        intro.append(el("small","",due+stamp(i.next_at)));
      }
      d.box.append(intro);
      if(canEdit()&&["active","paused"].includes(i.state)){
        d.action("sec-edit",tr("编辑","Edit"),()=>edit(i),"light");
        d.action("sec-progress",tr("记录进展","Record progress"),()=>checkpoint(i));
        const row=el("div","stream-row");
        const entries=i.state==="active"?[["paused",tr("暂停","Pause")]]:[["active",tr("继续","Resume")]];
        entries.push(["done",tr("完成","Complete")],["stopped",tr("停止","Stop")]);
        for(const [state,label] of entries)row.append(trigger(d,label,async()=>{
          if(["done","stopped"].includes(state)&&!confirm(tr("终止跟进并保留历史？","End follow-up and keep history?")))return;
          await change("state",{...ref,state});
        }));
        d.box.append(row);
      }
      schedule(d,i,grant);
      crossSources(d,links);
      const origins={unknown:tr("证据不足","Not enough evidence"),changing:tr("选择有变化","Mixed choices"),explicit:tr("你已指定","Your instruction"),inferred:tr("根据历史推测","Inferred")};
      const pref=section(tr("偏好 · ","Preferences · ")+p.topic,
        el("strong","",[origins[p.origin],Object.hasOwn(policies(),p.value)?policies()[p.value]:p.value].filter(Boolean).join(" · ")),
        el("p","",tr("已记录 "+p.distinct_days+" 天的选择","Choices across "+p.distinct_days+" days")));
      if(p.stale||p.possible_change)pref.append(el("small","",tr("偏好可能已经变化，请核对。","Your preferences may have changed.")));
      pref.id="sec-preference";
      if(p.patterns.length&&p.distinct_days>1){
        const trends=el("details","sec-lead");trends.id="sec-patterns";
        trends.append(el("summary","",tr("历年偏好变化","Preferences by year")));
        const signals={first:tr("首次明确","First pattern"),shift:tr("有变化","Shift"),consistent:tr("延续","Consistent"),insufficient:tr("证据不足","Insufficient evidence")};
        for(const x of p.patterns.slice().reverse()){
          const label=Object.hasOwn(policies(),x.leading)?policies()[x.leading]:x.leading;
          trends.append(el("p","",[x.year,signals[x.signal],label].filter(Boolean).join(" · ")),
            el("small","",tr(x.days+" 天中有 "+x.support+" 天倾向一致，"+x.conflicted+" 天有分歧",x.support+" of "+x.days+" days agree, "+x.conflicted+" mixed")));
        }
        pref.append(trends);
      }
      if(canEdit()&&i.policy==="adaptive"&&["active","paused"].includes(i.state)){
        const row=el("div","stream-row");
        for(const value of ["brief","remind"])row.append(trigger(d,tr("指定","Use")+" · "+policies()[value],()=>change("choose",{topic:i.topic,value,explicit:true,source:"web-"+crypto.randomUUID()})));
        pref.append(row);
        if(p.origin!=="explicit"){
          const once=el("details","sec-lead"),choices=el("div","stream-row");
          once.append(el("summary","",tr("只记录这一次的偏好","Record a one-time preference")),
            el("small","",tr("最近三个有记录的日期选择一致，才会按偏好安排。","The last three recorded dates must agree before reminders adapt.")));
          for(const value of ["brief","remind"])choices.append(trigger(d,policies()[value],
            ()=>change("choose",{topic:i.topic,value,explicit:false,source:"choice-"+crypto.randomUUID()})));
          once.append(choices);pref.append(once);
        }
      }
      d.box.append(pref);
      related(d,context);
      for(const r of reviews){
        const s=section(stamp(r.at)+" · "+policies()[r.decision],el("p","",r.summary));
        s.classList.add("sec-review");
        const why={owner_review_required:tr("由你确认","Your review requested"),standing_instruction:tr("按设置执行","As instructed"),recent_dismissals:tr("最近两次未采纳，暂不打扰","Kept quiet after two recent dismissals"),insufficient_or_changing_evidence:tr("偏好不明确，暂不打扰","Quiet until preferences are clear"),unknown_delivery_preference:tr("尚未指定提醒方式","No reminder preference"),goal_changed:tr("关联目标有变化","Linked goal changed")};
        const reason=why[r.reason]||origins[r.reason];
        if(reason)s.append(el("small","",reason+(r.skipped?tr(" · 合并了 "+r.skipped+" 次错过的检查"," · "+r.skipped+" missed checks combined"):"")));
        if(canEdit()&&r.open)s.append(trigger(d,tr("已处理","Acknowledge"),()=>change("ack",{...ref,review_id:r.id})));
        d.box.append(s);
      }
      if(next_before)d.box.append(trigger(d,tr("更早的简报","Older reviews"),()=>show(id,next_before)));
      if(before)d.box.append(trigger(d,tr("返回最新简报","Latest reviews"),()=>show(id)));
      d.box.append(timeline(history,continuity.progress));
    }catch(e){d.error(e);}
  }
  return {render,clear};
})();
