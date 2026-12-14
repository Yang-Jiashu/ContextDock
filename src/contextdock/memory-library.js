"use strict";

// Only a match is automatic. A memory enters the existing preview flow through
// the same user-operated checkbox as a manual attachment.
const MemoryLibrary=(()=>{
  const kinds={
    note:["笔记","Note"], preference:["偏好","Preference"], decision:["决策","Decision"],
    experience:["经验","Experience"], finding:["发现","Finding"]
  };
  const reasons={
    preference:["你的偏好","Your preference"], match:["关键词匹配","Matching words"],
    related:["相关话题","Related topic"], recent:["最近使用","Recent"],
    experience:["相关经验","Past experience"]
  };
  const statuses={
    archived:["已归档","Archived"], expired:["已过期","Expired"], stale:["来源已变化","Source changed"]
  };
  const kindName=m=>tr(...(kinds[m.kind]||kinds.note));
  const preference="contextdock.localMemorySuggestions";
  let automatic, inactive=false, inactiveRows=null, libraryTicket=0, loadingLibrary=false;
  let timer, requestId=0, lastDraft="", suggestionDialog;

  function setup(){
    if(automatic===undefined){
      // A paired device must opt in before any draft goes to its host.
      automatic=local;
      if(local)try{automatic=localStorage.getItem(preference)!=="off";}catch{}
      const input=$("composer");
      input.addEventListener("input",e=>e.isComposing?clearMatches():consider());
      input.addEventListener("compositionend",consider);
      input.addEventListener("focus",consider);
      document.addEventListener("visibilitychange",()=>{
        if(document.hidden)clearMatches();
        else consider();
      });
    }
    $("memory-option-name").textContent=tr("输入时推荐相关记忆","Suggest memories as I type");
    $("memory-option-note").textContent=local?
      tr("在本机查找记忆与历史回复，由你决定是否附上。","Search memories and past replies locally. Attach only what you choose."):
      tr("本次会话中，将未发送的草稿传给配对电脑查找记录。不会自动发给模型。","For this session, send drafts to the paired computer for matching. No automatic sharing with a model.");
    $("memory-automatic").checked=automatic;
    $("memory-automatic").onchange=e=>{
      automatic=e.target.checked;
      if(local)try{localStorage.setItem(preference,automatic?"on":"off");}catch{}
      consider();
    };
    $("memory-active").textContent=tr("可用","Active");
    $("memory-inactive").textContent=tr("已停用","Inactive");
    $("memory-active").onclick=()=>switchTab(false);
    $("memory-inactive").onclick=()=>switchTab(true);
    const search=$("memory-search");
    search.placeholder=tr("搜索内容或类型","Search text or type");
    label(search,search.placeholder);
    search.oninput=render;
  }
  function reset(){
    clearMatches();
    if(!local)automatic=$("memory-automatic").checked=false;
    $("memory-search").value="";
    $("memory-fields").replaceChildren();
    invalidateLibrary();inactive=false;
  }
  function invalidateLibrary(){
    libraryTicket++;loadingLibrary=false;
    inactiveRows=null;
  }
  function switchTab(off){
    inactive=off;
    invalidateLibrary();
    render();
  }
  function saved(op){
    if(op==="remember"){$("memory-search").value="";switchTab(false);}
    if(op==="forget")switchTab(inactive);
  }
  function same(a,b){
    return b&&a.body===b.body&&(a.revision||1)===(b.revision||1);
  }
  function changed(before,after){
    if(!before||readOnly)return;
    const active=new Map(after.memories.map(m=>[m.id,m]));
    const outOfDate=before.memories.filter(m=>!same(m,active.get(m.id)));
    if(!outOfDate.length&&active.size===before.memories.length)return;
    invalidateLibrary();clearMatches();
    // A corrected memory has the same ID. Carrying the old selection over
    // would attach text the user never picked, even in a parked chat draft.
    let dropped=false;
    for(const m of outOfDate){
      if(selected.delete(m.id))dropped=true;
      for(const saved of drafts.values())if(saved.selected.delete(m.id))dropped=true;
    }
    if(dropped){
      generation++;
      toast(tr("一条已选记忆发生变化，已从草稿中移除。","A selected memory changed and was detached from drafts."));
    }
  }

  function addFields(area,id,m={}){
    const type=el("select"), expiry=el("input");
    type.id=id+"-kind";
    for(const [key,names] of Object.entries(kinds))type.add(new Option(tr(...names),key));
    type.value=m.kind||"note";
    expiry.type="datetime-local";expiry.id=id+"-until";
    if(m.valid_until)expiry.value=localTime(new Date(m.valid_until));
    const a=el("label","",tr("类型","Type")), b=el("label","",tr("有效期至（可选）","Valid until (optional)"));
    a.append(type);b.append(expiry);
    area.classList.add("memory-fields");area.append(a,b);
  }
  function prepare(op){
    const area=$("memory-fields");
    area.replaceChildren();area.hidden=op!=="remember";
    if(!area.hidden)addFields(area,"memory");
  }
  function fields(id,m={}){
    const input=$(id+"-until");
    const unchanged=m.valid_until&&localTime(new Date(m.valid_until))===input.value;
    const d=new Date(unchanged?m.valid_until:input.value);
    if(!input.validity.valid||(input.value&&(!Number.isFinite(d.getTime())||d<=new Date()||localTime(d)!==input.value))){
      input.focus();
      throw Error(tr("请选择未来的本地时间，或清空有效期。","Choose a future local time or clear the expiry."));
    }
    return {kind:$(id+"-kind").value,valid_until:unchanged?m.valid_until:input.value?d.toISOString():null};
  }
  function metadata(m){
    const meta=el("div","memory-meta");
    meta.append(el("strong","memory-kind",kindName(m)));
    if(statuses[m.status])meta.append(el("strong","memory-status",tr(...statuses[m.status])));
    if(m.valid_until)meta.append(el("small","",tr("到期 ","Until ")+when(m.valid_until)));
    return meta;
  }
  const ref=m=>({memory_id:m.id,expected_revision:m.revision||1});
  function card(m){
    const box=el("article","memo"), header=metadata(m);
    const tools=el("div","memory-tools");
    if(!inactive)tools.append(DockGraph.shortcut("memory",m.id));
    tools.append(deleteButton("forget",ref(m),m.body));
    header.append(tools);
    const actions=el("div","memory-actions");
    if(m.status!=="stale")actions.append(button("text memory-edit",tr("编辑","Edit"),()=>edit(m),"edit"));
    const version=" · v"+(m.revision||1);
    actions.append(button("text memory-history",tr("历史","History")+version,()=>history(m),"time"));
    if(m.status!=="stale"){
      const caption=m.archived?tr("取消归档","Unarchive"):tr("归档","Archive");
      actions.append(button("text memory-archive",caption,()=>archive(m,caption)));
    }
    box.append(header,memoryWithSource(m),actions);
    if(m.status==="stale")box.append(el("small","",tr("原始记录已变化，核对后可另存新记忆。","Review the changed source before saving a new memory.")));
    return box;
  }
  async function loadInactive(){
    if(loadingLibrary)return;
    loadingLibrary=true;
    const stamp=++libraryTicket;
    $("memory-list").replaceChildren(empty(tr("正在加载…","Loading…"),"time"));
    try{
      const data=await mutate("memory_library",{});
      if(stamp!==libraryTicket)return;
      inactiveRows=data.memories.filter(m=>m.status!=="active");
      render();
    }catch{
      if(stamp!==libraryTicket)return;
      $("memory-list").replaceChildren(button("light",tr("加载失败，点此重试","Could not load. Retry"),loadInactive));
    }finally{if(stamp===libraryTicket)loadingLibrary=false;}
  }
  function render(){
    if(view!=="memory"||!state||readOnly){
      if(inactive){invalidateLibrary();inactive=false;}
      return;
    }
    $("memory-active").setAttribute("aria-pressed",String(!inactive));
    $("memory-inactive").setAttribute("aria-pressed",String(inactive));
    if(inactive&&!inactiveRows){loadInactive();return;}
    const query=$("memory-search").value.trim().toLowerCase();
    const rows=(inactive?inactiveRows:state.memories).filter(m=>
      !query||m.body.toLowerCase().includes(query)||kindName(m).toLowerCase().includes(query));
    const none=query?tr("没有匹配的记忆","No matches"):inactive?
      tr("归档、过期或来源变化的记忆会显示在这里。","Archived, expired and outdated memories appear here."):t("nomem");
    $("memory-list").replaceChildren(...(rows.length?rows.map(card):[empty(none,"memory")]));
  }
  async function save(dlg,op,m,data){
    await mutate(op,{...ref(m),...data});
    if(!state)return;
    if(dlg.live())closeSheet();
    invalidateLibrary();
    await refresh();
    if(inactive)render();
    if(state)toast(tr("记忆已更新","Memory updated"));
  }
  function edit(m){
    const dlg=sheet(tr("编辑记忆","Edit memory"),tr("保存后仍可查看或恢复旧版本。时间以当前设备为准。","Past versions stay available. Times are local to this device."));
    const body=field("memory-correction","textarea",tr("记忆内容","Memory text"),500);
    body.value=m.body;
    const area=el("div");
    addFields(area,"correction",m);
    dlg.panel.append(body,area);
    dlg.action("memory-update",t("save"),()=>{
      if(!body.value.trim()){body.focus();return;}
      return save(dlg,"memory_revise",m,{body:body.value.trim(),...fields("correction",m)});
    });
  }
  function archive(m,caption){
    const note=m.archived?
      tr("有效期内的记忆将重新参与推荐。","Valid memories will be eligible for suggestions again."):
      tr("归档后不会再被推荐或附加，历史版本会保留。","Archived memories keep their history and are excluded from suggestions and attachments.");
    const dlg=sheet(caption,note);
    dlg.panel.append(el("p","memory-body",m.body));
    dlg.action("memory-toggle-archive",caption,()=>save(dlg,"memory_archive",m,{archived:!m.archived}));
  }
  function restore(m,row){
    const caption=tr("恢复版本 ","Restore ")+ "v"+row.revision;
    const dlg=sheet(caption,tr("将还原内容、类型、有效期和归档状态，生成一个新版本。","The text, type, expiry and archive status will be restored as a new version."));
    dlg.panel.append(metadata(row),el("p","memory-body",row.body));
    dlg.action("memory-restore",caption,()=>save(dlg,"memory_restore",m,{revision:row.revision}));
  }
  async function history(m){
    const dlg=sheet(tr("版本历史","Version history"));
    const wait=el("small","",tr("正在加载…","Loading…"));
    dlg.panel.append(wait);
    try{
      const {revisions}=await mutate("memory_history",{memory_id:m.id});
      if(!dlg.live())return;
      for(const row of [...revisions].sort((a,b)=>b.revision-a.revision)){
        const current=row.revision===(m.revision||1), block=el("article","memory-revision");
        const title="v"+row.revision+(current?tr(" · 当前"," · Current"):"")+" · "+when(row.updated_at||row.created_at);
        block.append(el("small","",title),metadata(row),el("p","memory-body",row.body));
        if(!current&&m.status!=="stale")block.append(button("text memory-restore",tr("恢复此版本","Restore this version"),()=>restore(m,row),"resume"));
        dlg.panel.append(block);
      }
    }catch(e){dlg.error(e);}finally{wait.remove();}
  }

  function clearMatches(){
    clearTimeout(timer);
    requestId++;lastDraft="";
    const slot=$("memory-suggestions");
    slot.hidden=true;slot.replaceChildren();
    if(suggestionDialog?.live())closeSheet();
    suggestionDialog=null;
  }
  function draftToken(){
    if(!automatic||!state||readOnly||document.hidden||$("compose").hidden||revoking)return "";
    const query=$("composer").value.trim();
    if(query.length<2||query.length>2000)return "";
    return JSON.stringify([view,current,language,query]);
  }
  function consider(){
    const token=draftToken();
    if(lastDraft===token)return;
    clearMatches();
    if(!token)return;
    lastDraft=token;
    const stamp=requestId;
    const live=()=>requestId===stamp&&draftToken()===token;
    timer=setTimeout(async()=>{
      if(!live())return;
      try{
        const data=await mutate("memory_suggest",{query:$("composer").value.trim()});
        if(!live())return;
        const active=new Map(state.memories.map(m=>[m.id,m]));
        const memories=data.memories.filter(m=>same(m,active.get(m.id)));
        const project=data.project_memories||[], episodes=data.episodes||[];
        const count=memories.length+project.length+episodes.length;
        if(!count)return;
        const slot=$("memory-suggestions");
        const open=button("memory-matches",null,()=>{
          if(live())inspect(memories,project,episodes,live);
          else consider();
        },"memory");
        open.append(el("strong","",tr("相关记录","Related")+" · "+count),
          el("span","grow",memories[0]?.body||project[0]?.body||episodes[0].text),icon("next"));
        label(open,tr("查看 "+count+" 条相关记录","Review "+count+" related records"));
        // Keep the send button steady both on Today and in the sticky chat bar.
        if(view==="today")$("toolbar").after(slot);
        else $("choices").before(slot);
        slot.replaceChildren(open);slot.hidden=false;
      }catch{
        // Matching is optional. A failed search must not interrupt typing.
        if(live())clearMatches();
      }
    },420);
  }
  function attach(m,live){
    const toggle=button("light memory-attach",null,()=>{
      if(!live())return;
      const index=state.memories.findIndex(item=>item.id===m.id&&same(item,m));
      if(index<0)return;
      $("choices").querySelectorAll("input")[index].click();
      display();
    });
    function display(){
      toggle.setAttribute("aria-pressed",String(selected.has(m.id)));
      toggle.textContent=selected.has(m.id)?tr("已附上 · 取消","Attached · Remove"):tr("附上","Attach");
    }
    display();return toggle;
  }
  async function addCopy(m,live,dlg,insert){
    if(!live()||!dlg.live()||insert.disabled)return;
    const draft=$("composer"), original=draft.value;
    // Project changes are independent of the personal snapshot's ETag.
    // Revalidate the exact copy, without silently substituting newer text.
    insert.disabled=true;
    try{
      const data=await mutate("memory_suggest",{query:original.trim()});
      if(!live()||!dlg.live()||draft.value!==original)return;
      if(!data.project_memories?.some(item=>item.id===m.id&&same(m,item))){
        clearMatches();consider();
        toast(tr("项目记忆已变更或失效，请重新核对。","Project memory changed or expired. Review again."));
        return;
      }
    }catch(e){dlg.error(e);return;}finally{insert.disabled=false;}
    const text=[draft.value,m.body].filter(Boolean).join("\n\n");
    if(text.length>draft.maxLength){toast(tr("超出草稿长度，请复制需要的部分。","Too long. Copy only the text you need."));return;}
    closeSheet();
    draft.value=text;
    draft.dispatchEvent(new Event("input",{bubbles:true}));
    draft.focus();
    toast(tr("已插入项目副本，发送前请核对。","Project copy inserted. Verify before sending."));
  }
  function inspect(memories,project,episodes,live){
    const dlg=sheet(tr("相关记录","Related records"),tr("在电脑上查找。仅附上你选中的记忆，发送前还可预览。","Matched on your computer. Choose what to attach, then review before sending."));
    suggestionDialog=dlg;
    for(const m of memories){
      const row=el("article","memory-match"), header=metadata(m);
      const why=tr(...(reasons[m.reason]||reasons.related));
      const origin=m.source_task_id?tr("回复 #","Reply #")+m.source_task_id:m.docthinker_id!==undefined?"DocThinker":tr("个人记忆","Personal memory");
      header.append(el("small","",origin+" · "+why));
      row.append(header,el("p","memory-body",m.body),attach(m,live));
      dlg.panel.append(row);
    }
    for(const m of project){
      const row=el("article","memory-match");
      const insert=button("light memory-insert",tr("插入草稿","Insert into draft"),()=>addCopy(m,live,dlg,insert));
      row.append(el("strong","",tr("项目副本 · 发送前请核对","Project copy · verify before sending")),
        el("small","",kindName(m)+" · "+m.created_by+" · v"+m.revision),
        el("p","memory-body",m.body),insert);
      dlg.panel.append(row);
    }
    for(const turn of episodes){
      const row=el("details","memory-episode"), heading=el("summary");
      heading.append(el("small","",tr("历史回复","Past reply")+" · "+turn.agent+" #"+turn.task_id),el("strong","",turn.text));
      const controls=el("div","memory-actions");
      controls.append(button("text memory-consolidate",tr("整理为记忆","Edit and remember"),()=>{
        if(!live())return;
        closeSheet();rememberReply(turn);
      },"memory"));
      if(state.threads.some(t=>t.id===turn.thread_id)){
        controls.append(button("text memory-open",tr("查看对话","Open chat"),()=>{
          if(!live())return;
          closeSheet();show("chat",turn.thread_id);
        },"chat"));
      }
      row.append(heading,el("p","memory-body",turn.answer),controls);
      dlg.panel.append(row);
    }
    dlg.action("memory-settings",tr("管理记忆","Manage memory"),()=>{closeSheet();show("memory");},"text");
    dlg.action("memory-done",tr("完成","Done"),closeSheet);
  }
  return {setup,reset,changed,saved,prepare,fields,render,consider,kindName};
})();
