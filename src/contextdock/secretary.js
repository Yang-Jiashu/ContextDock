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
    if(viewing&&current?.live()&&viewing.token!==state.stream.token){
      // The stream clock also advances once per minute. Refresh its evidence
      // without reopening the sheet or discarding the owner's place in history.
      const d=current, {id,before}=viewing;
      viewing.token=state.stream.token;
      const token=viewing.token;
      if(d.context)d.context.hidden=true;
      request("show",before?{id,before}:{id}).then(({intent,context})=>{
        if(!d.live()||token!==viewing?.token)return;
        if(d.revision!==intent.revision)return show(id,before);
        if(d.leads===context.map(lead=>lead.key).join(",")){
          if(d.context)d.context.hidden=false;
          return;
        }
        d.context?.remove();
        related(d,context);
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
      if(!data.intents.length)d.box.append(section(tr("例如","Example"),
        el("strong","",tr("每月复盘一次，留出周末陪家人","Protect family weekends")),
        el("p","",tr("每月最后一天整理下月的出差安排。改票前先问我。","Review next month’s travel at month-end. Ask before changing a ticket."))));
      for(const item of data.intents){
        const row=button("stream-card","",()=>show(item.id)),body=el("div");
        const open=data.reviews.some(r=>r.intent_id===item.id&&r.open);
        body.append(el("small","",open?tr("待你核对","For review"):phases()[item.state]+" · "+cycles()[item.every]),
          el("strong","",item.title),el("p","",item.next));
        if(item.next_at)body.append(el("small","",stamp(item.next_at)));
        row.append(body,icon("next"));d.box.append(row);
      }
    }catch(e){d.error(e);}
  }
  function edit(item){
    const d=page(item?tr("修改跟进","Edit commitment"):tr("新建长期意图","New commitment"));
    const form=el("form","sec-form");
    form.onsubmit=e=>e.preventDefault();d.box.append(form);
    const inputs={};
    function add(key,caption,type,value,limit,required=true){
      const lbl=el("label","",caption);
      const node=typeof type==="object"?el("select"):field("sec-"+key,type,caption,limit);
      if(typeof type==="object")for(const [k,v] of Object.entries(type))node.add(new Option(v,k));
      node.id="sec-"+key;node.value=item?.[key]??value;node.required=required;
      inputs[key]=node;lbl.append(node);form.append(lbl);
    }
    const t=new Date();t.setDate(t.getDate()+1);t.setHours(9,0,0,0);
    const first=new Date(t.getTime()-t.getTimezoneOffset()*60000).toISOString().slice(0,16);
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
    const required=[inputs.title,inputs.why,inputs.next,inputs.zone];
    for(const f of required)f.oninput=()=>f.setCustomValidity("");
    d.action("sec-back",tr("返回","Back"),()=>item?show(item.id):list(),"light");
    d.action("sec-save",tr("保存","Save"),async()=>{
      for(const f of required){
        f.setCustomValidity(f.value.trim()?"":tr("请填写这一项。","Enter a value."));
      }
      if(!form.reportValidity())return;
      const args=Object.fromEntries(Object.entries(inputs).map(([k,node])=>[k,node.value.trim()]));
      if(!args.topic)args.topic=args.title;
      if(item)for(const k of Object.keys(args))if(item[k]===args[k])delete args[k];
      if(item&&!Object.keys(args).length)return show(item.id);
      const r=item?await request("revise",{id:item.id,revision:item.revision,...args}):await request("track",{request_id,...args});
      if(d.live())await show(r.intent.id);
    });
  }
  function related(d,context){
    d.leads=context.map(lead=>lead.key).join(",");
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
  function timeline(history){
    const log=el("details","stream-group sec-history");log.id="sec-history";
    log.append(el("summary","",tr("变更记录","History")+" · "+history.length));
    const events={...phases(),created:tr("已建立","Created"),revised:tr("已修改","Revised"),active:tr("已恢复","Resumed")};
    for(const h of history){
      const item=el("div","sec-cite");
      const snap=h.snapshot;
      item.append(el("small","","v"+h.revision+" · "+events[h.event]+" · "+stamp(h.at)),
        el("strong","",snap.title),el("p","",snap.why),el("p","",tr("下一步 · ","Next step · ")+snap.next));
      if(snap.constraint)item.append(el("p","",snap.constraint));
      item.append(el("small","",cycles()[snap.every]+" · "+snap.zone+" · "+policies()[snap.policy]));
      log.append(item);
    }
    return log;
  }
  async function show(id,before){
    const d=page(tr("长期意图","Commitment"));
    viewing={id,before,token:state.stream.token};
    d.action("sec-list",tr("全部","All"),list,"light");
    try{
      const {intent:i,preference:p,reviews,history,next_before,context=[]}=await request("show",before?{id,before}:{id});
      if(!d.live())return;
      d.revision=i.revision;
      const ref={id,revision:i.revision};
      const change=async(op,args)=>{
        await request(op,args);
        if(d.live())await show(id);
      };
      const intro=el("div","stream-intro");
      intro.append(el("small","",phases()[i.state]+" · "+cycles()[i.every]+" · "+policies()[i.policy]),
        el("h3","",i.title),el("p","",i.why),el("strong","",i.next));
      if(i.constraint)intro.append(el("p","",i.constraint));
      if(i.next_at)intro.append(el("small","",tr("下次 · ","Next · ")+stamp(i.next_at)));
      d.box.append(intro);
      if(canEdit()&&["active","paused"].includes(i.state)){
        d.action("sec-edit",tr("编辑","Edit"),()=>edit(i));
        const row=el("div","stream-row");
        const entries=i.state==="active"?[["paused",tr("暂停","Pause")]]:[["active",tr("继续","Resume")]];
        entries.push(["done",tr("完成","Complete")],["stopped",tr("停止","Stop")]);
        for(const [state,label] of entries)row.append(trigger(d,label,async()=>{
          if(["done","stopped"].includes(state)&&!confirm(tr("终止跟进并保留历史？","End follow-up and keep history?")))return;
          await change("state",{...ref,state});
        }));
        d.box.append(row);
      }
      const origins={unknown:tr("证据不足","Not enough evidence"),changing:tr("选择有变化","Mixed choices"),explicit:tr("你已指定","Your instruction"),inferred:tr("根据历史推测","Inferred")};
      const pref=section(tr("偏好 · ","Preferences · ")+p.topic,
        el("strong","",[origins[p.origin],Object.hasOwn(policies(),p.value)?policies()[p.value]:p.value].filter(Boolean).join(" · ")),
        el("p","",tr("已记录 "+p.distinct_days+" 天的选择","Choices across "+p.distinct_days+" days")));
      if(p.stale||p.possible_change)pref.append(el("small","",tr("偏好可能已经变化，请核对。","Your preferences may have changed.")));
      pref.id="sec-preference";
      if(Object.keys(p.years||{}).length>1){
        const trends=el("details","sec-lead");
        trends.append(el("summary","",tr("历年选择","Choices by year")));
        for(const [year,counts] of Object.entries(p.years).reverse()){
          trends.append(el("p","",year+" · "+Object.entries(counts).map(([value,n])=>(Object.hasOwn(policies(),value)?policies()[value]:value)+" × "+n).join(" · ")));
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
      d.box.append(timeline(history));
    }catch(e){d.error(e);}
  }
  return {render,clear};
})();
