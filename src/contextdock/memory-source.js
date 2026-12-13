"use strict";

// Keep the editable preference separate from the optional link to its original reply.
function rememberReply(turn){
  if(!state || $("review").open || !turn.answer)return;
  const args={request_id:randomId(),source_task_id:turn.task_id};
  const draft=turn.answer.slice(0,500).replace(/[\ud800-\udbff]$/,"");
  review("remember",args,draft);
  if(draft.length!==turn.answer.length){
    $("review-info").append(tr(" 回复较长，仅填入开头部分，请编辑后保存。"," Only the start of this long reply fits. Edit it before saving."));
  }
  const option=el("label","row memory-link");
  const check=el("input");
  check.type="checkbox";
  check.checked=true;
  check.onchange=()=>{
    if(busy){check.checked=!!args.source_task_id;return;}
    if(check.checked)args.source_task_id=turn.task_id;
    else delete args.source_task_id;
  };
  option.append(check,el("span","",tr("关联原始对话","Link original conversation")+" · "+turn.agent+" #"+turn.task_id));
  $("review-info").append(option);
}

function memoryWithSource(memory){
  const area=el("div","grow");
  area.append(el("div","",memory.body));
  if(memory.source_task_id){
    const text=tr("查看原始记录","View original")+" · #"+memory.source_task_id;
    area.append(button("text memory-source",text,()=>inspectMemorySource(memory)));
  }else if(memory.docthinker_id!==undefined){
    const origin=["DocThinker",memory.docthinker_scope,"#"+memory.docthinker_id,"v"+memory.docthinker_version];
    area.append(el("small","memory-import",origin.join(" · ")));
  }else{
    area.append(el("small","memory-manual",tr("手动保存","Saved manually")));
  }
  return area;
}

async function inspectMemorySource(memory){
  const dlg=sheet(tr("记忆出处","Memory source"),memory.body);
  const wait=el("small","",tr("正在加载…","Loading…"));
  dlg.panel.append(wait);
  try{
    const source=await mutate("memory_source",{memory_id:memory.id});
    if(!dlg.live())return;
    if(source.task_id!==memory.source_task_id)throw Error();
    const card=el("article","hit");
    card.append(
      el("strong","",tr("原始问题","Original question")),el("p","",source.text),
      el("strong","",source.agent+" · #"+source.task_id),el("p","answer",source.answer)
    );
    wait.replaceWith(card);
  }catch{
    if(!dlg.live())return;
    wait.remove();
    dlg.error(tr("暂时无法查看原始记录，请检查连接和记忆是否仍在。","Original unavailable. Check your connection and whether the memory still exists."));
  }
}
