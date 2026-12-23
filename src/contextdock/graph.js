"use strict";

const DockGraph=(()=>{
  let scene,session;
  const types={
    goal:["目标","Goal"],todo:["待办","To-do"],turn:["问答","Turn"],
    thread:["对话","Chat"],memory:["记忆","Memory"],case:["事件","Event"],signal:["来源","Source"]
  };
  const names={
    step:["目标步骤","Goal step"],run:["执行记录","Step run"],turn:["对话轮次","Chat turn"],
    source:["记忆来源","Memory source"],used:["附在请求中","In request"],
    semantic:["推测关联","Inferred link"],
    topic:["同主题","Same topic"],observed:["自动关联","Observed link"],related:["相关","Related"],supports:["支持","Supports"]
  };
  const captions={
    open:["等待接单","Queued"],expired:["已过期","Expired"],claimed:["进行中","Running"],
    done:["已完成","Done"]
  };
  const describe=n=>tr(...types[n.kind])+" #"+n.id.split(":")[1];
  const glyph={goal:"goals",todo:"todos",turn:"chat",thread:"list",memory:"memory",case:"graph",signal:"list"};
  const help=()=>tr("点选节点查看记录，拖动调整位置","Select a node to inspect it. Drag to arrange.");
  function setup(){
    if(!scene){
      scene=graphScene(select);
      new ResizeObserver(()=>{
        const s=session;
        if(!s?.id||s.pending||s.review||!$("map-viewport").clientWidth||capacity()===s.capacity)return;
        s.ids=windowIds(s.id,[...s.path].reverse());draw();
      }).observe($("map-viewport"));
    }
    const title=tr("上下文图谱","Context graph");
    label($("graph-open"),title);
    $("graph-open").querySelector("span").textContent=tr("图谱","Graph");
    $("graph-open").onclick=()=>open(view==="chat"&&current?"thread:"+current:"");
    $("map-title").textContent=title;
    for(const [id,value] of Object.entries({
      canvas:tr("关联记录","Related records"),query:tr("搜索记录和答复","Search records and replies"),
      search:tr("搜索","Search"),close:tr("关闭","Close"),reset:tr("返回最近记录","Recent records"),
      fit:tr("复位布局","Fit graph"),center:tr("以此为中心重新加载","Reload around this record"),
      "zoom-in":tr("放大","Zoom in"),"zoom-out":tr("缩小","Zoom out"),preview:tr("编辑引用","Edit excerpts")
    }))label($("map-"+id),value);
    $("map-query").placeholder=$("map-query").title;
    $("map-reset").replaceChildren(icon("resume"),el("span","",tr("最近","Recent")));
    $("map-selected").setAttribute("aria-live","polite");
    $("map-empty").setAttribute("role","status");
    $("map-trail").setAttribute("aria-live","polite");
    $("map-detail").setAttribute("aria-live","polite");
    $("map-close").onclick=close;
    $("context-map").oncancel=e=>{e.preventDefault();close();};
    $("map-form").onsubmit=e=>{e.preventDefault();load($("map-query").value.trim());};
    $("map-reset").onclick=()=>load("");
    $("map-center").onclick=()=>load("",session.id,true);
    $("map-list").onclick=()=>list(!session.list);
    $("map-path").onclick=()=>{
      const s=session;
      s.start=s.start?"":s.id;s.path=s.start?[s.id]:[];
      message("");render();
    };
    $("map-pick").onclick=()=>toggle(session.nodes.get(session.id));
    $("map-suggest").replaceChildren(icon("magic"),el("span","",tr("选入相关记录","Add related")));
    label($("map-suggest"),tr("选入相关记录，含当前记录最多 5 条","Add related records, up to five including this one"));
    $("map-suggest").onclick=()=>{
      const s=session;
      const add=GraphPack.suggest(s.data,s.id,s.query);
      for(const {id} of add)if(s.picks.size<6&&!s.picks.has(id))s.picks.set(id,s.nodes.get(id));
      message("");selection();draw();
    };
    $("map-review").onclick=()=>review(false);
    $("map-back").textContent=tr("返回图谱","Back to graph");
    $("map-back").onclick=()=>{session.review=null;editor(false);$("map-review").focus({preventScroll:true});};
    $("map-preview").oninput=budget;
    $("map-append").replaceChildren(el("span","",tr("加入草稿","Add to draft")),icon("next"));
    $("map-append").onclick=()=>review(true);
    $("map-help").textContent=help();
    $("map-key").replaceChildren(...Object.entries(types).map(([k,v])=>el("span","map-"+k,tr(...v))));
  }
  function message(value){$("map-error").textContent=value;}
  function open(focus=""){
    if(!state||session)return;
    session={picks:new Map(),key:draftKey(view,current),list:false};
    $("context-map").showModal();
    editor(false);load("",focus);
    session.timer=setInterval(refreshCase,12000);
  }
  // Refresh the recent view only while idle. A path, draft or search pins
  // its snapshot until the user chooses to reload it.
  async function refreshCase(){
    const s=session;
    const idle=()=>s&&session===s&&s.data&&!s.pending&&!s.review&&!s.picks.size&&!s.start&&
      !document.hidden&&!s.list&&!s.query&&!s.focus&&!$("map-query").value&&
      (!s.id||["case","signal"].includes(s.nodes.get(s.id)?.kind));
    if(!idle()||s.polling)return;
    const previous=s.data;
    s.polling=true;
    try{
      const data=await mutate("graph",{query:"",focus:""});
      if(!idle()||previous!==s.data||JSON.stringify(data)===JSON.stringify(previous))return;
      if(!data.nodes.some(n=>["case","signal"].includes(n.kind))&&!s.id)return;
      const ids=new Map(data.nodes.map(n=>[n.id,n]));
      if(!ids.has(s.id)){load("");return;}
      s.nodes=ids;s.data=data;s.ids=windowIds(s.id);render();
    }catch{
      if(idle()&&previous===s.data)load("");
    }finally{s.polling=false;}
  }
  function close(){
    clearInterval(session?.timer);
    const dialog=$("context-map");
    session=null;scene?.clear();
    $("map-body").removeAttribute("aria-busy");
    $("map-body").classList.remove("map-blank");
    $("map-help").textContent=help();
    $("map-results").hidden=true;
    if(dialog.open)dialog.close();
    if(dialog.contains($("toast")))document.body.append($("toast"));
    $("map-query").value=$("map-preview").value="";
    for(const id of ["detail","links","picks","results","trail","error","budget","notice","count","empty","selected","review-title"])
      $("map-"+id).replaceChildren();
  }
  function loading(s,value){
    s.pending=value;
    $("map-body").inert=value;
    for(const id of ["search","list","reset","append","back","preview"])$("map-"+id).disabled=value;
    if(!value)budget();
  }
  function empty(query){
    const title=query?tr("没有匹配的记录","No matching records"):tr("从一条记忆开始","Start with a memory");
    const hint=query?tr("换个关键词，或返回最近记录。","Try another search or return to recent records."):
      tr("保存一条偏好。下次提问时选中它，就能在这里看到它和答复的关联。","Save a preference. Include it in a question to see how it connects to the reply.");
    const action=query?button("light",tr("最近记录","Recent records"),()=>load(""),"resume"):
      button("solid",tr("新建记忆","New memory"),()=>{close();draft("memory","");},"plus");
    $("map-empty").replaceChildren(icon(query?"find":"graph"),el("strong","",title),el("p","",hint),action);
  }
  async function load(query,focus="",center=false){
    const s=session;
    if(!s||s.pending)return;
    s.focus=focus;loading(s,true);message("");
    $("map-query").value=query;
    // Keep the current neighborhood visible but inert while fetching its
    // replacement. Never leave it on screen after an error or disconnect.
    scene.pause();
    $("map-body").setAttribute("aria-busy","true");
    if(!s.id)$("map-actions").hidden=$("map-controls").hidden=true;
    $(s.id?"map-count":"map-empty").textContent=tr("读取记录中…","Loading records…");
    try{
      const data=await mutate("graph",{query,focus});
      if(session!==s)return;
      s.data=data;s.id=data.focus;s.nodes=new Map(data.nodes.map(n=>[n.id,n]));
      $("map-body").classList.remove("map-blank");
      s.ids=windowIds(s.id);
      if(s.id)$("map-empty").replaceChildren();
      else empty(query);
    }catch(e){
      if(session!==s)return;
      s.id="";s.data={nodes:[],edges:[],matches:[]};s.nodes=new Map();
      $("map-empty").textContent=tr("请重试或返回最近记录。","Try again or return to recent records.");
      message(errorText(e));
    }finally{
      if(session===s){
        $("map-body").removeAttribute("aria-busy");
        s.start="";s.path=[];s.query=query;
        if(!s.id){
          scene.clear();
          for(const id of ["detail","links","count"])$("map-"+id).replaceChildren();
        }
        loading(s,false);list(false);render();
        if(center&&s.id)scene.center(s.id);
        $("map-list").disabled=!s.id;
      }
    }
  }
  // Draw one connected neighborhood. The list retains *all* loaded records,
  // including isolated records and components with no path to this one.
  function capacity(){
    const box=$("map-viewport");
    return Math.max(4,Math.min(16,Math.floor(box.clientWidth*box.clientHeight/13000)));
  }
  function windowIds(root,priority=[]){
    if(!root)return [];
    session.capacity=capacity();
    const ids=new Set([root,...priority.filter(id=>id!==root).slice(0,session.capacity-1)]);
    for(const id of ids){
      for(const e of session.data.edges){
        if(ids.size>=session.capacity)return [...ids];
        if(e.source===id)ids.add(e.target);
        if(e.target===id)ids.add(e.source);
      }
    }
    return [...ids];
  }
  function select(id){
    const s=session;
    if(!s||s.pending||s.review||!s.nodes.has(id))return;
    message("");
    if(s.id===id&&!s.list)return;
    s.id=id;
    if(s.start)s.path=GraphPack.path(s.data,s.start,id);
    if(!s.ids.includes(id)||s.path.some(v=>!s.ids.includes(v)))s.ids=windowIds(id,[...s.path].reverse());
    if(s.list)list(false);
    render();
  }
  function list(visible){
    const s=session;
    s.list=visible;
    if(visible)scene.pause();
    $("map-list").setAttribute("aria-pressed",String(visible));
    const name=visible?tr("图谱","Graph"):tr("列表","List");
    $("map-list").replaceChildren(icon(visible?"graph":"list"),el("span","",name));
    label($("map-list"),name);
    $("map-results").hidden=!visible;
    $("map-viewport").inert=visible;
    $("map-controls").hidden=visible||!s.id;
    if(!visible){$("map-results").replaceChildren();return;}
    const rows=[];
    for(const n of s.nodes.values()){
      const match=s.data.matches.includes(n.id);
      const b=link(n,(match?tr("匹配 · ","Match · "):"")+describe(n));
      if(n.id===s.id)b.setAttribute("aria-current","true");
      rows.push(b);
    }
    $("map-results").replaceChildren(el("h3","",summary()),...rows);
    $("map-results").scrollTop=0;
  }
  function summary(){
    const s=session,d=s.data;
    const label=tr(s.ids.length+" / "+d.nodes.length+" 条记录",s.ids.length+" / "+d.nodes.length+" records");
    const count=s.query?tr(" · "+d.matches.length+" 条匹配"," · "+d.matches.length+" matches"):"";
    return label+count+(d.limited?tr(" · 局部"," · Partial"):"");
  }
  function draw(){
    const s=session;
    if(!s.id)return;
    $("map-count").textContent=summary();
    scene.update({nodes:s.nodes,ids:s.ids,id:s.id,edges:s.data.edges,path:s.path,picks:s.picks,describe,relation:k=>tr(...names[k])});
  }
  function link(n,caption){
    const b=button("map-link","",()=>select(n.id));
    const text=el("span","map-link-copy"),pic=el("span","map-symbol map-"+n.kind);
    pic.append(icon(n.done?"send":glyph[n.kind]));
    text.append(el("span","",n.text),el("small","",caption));
    b.append(pic,text,icon("next"));
    return b;
  }
  function trail(s){
    const pane=$("map-trail");
    pane.replaceChildren();
    $("map-path").setAttribute("aria-pressed",String(!!s.start));
    $("map-help").textContent=s.start?tr("点选终点，查看它与起点的关系","Select an endpoint to trace its links."):help();
    if(!s.start)return;
    if(s.start===s.id){
      pane.append(el("strong","",tr("起点 · ","From ")+describe(s.nodes.get(s.start))),
        el("p","",tr("点选另一个节点，查看两条记录之间的最短路径。","Pick a second node to see the shortest path between them.")));
      return;
    }
    if(!s.path.length){
      pane.append(el("p","",tr("本批记录中未找到路径。","No path in these records.")));return;
    }
    const hops=s.path.length-1;
    pane.append(el("strong","",tr("最短路径 · "+hops+" 步","Shortest path · "+hops+(hops===1?" hop":" hops"))));
    for(let i=1;i<s.path.length;i++){
      const a=s.path[i-1],b=s.path[i];
      const e=s.data.edges.find(e=>(e.source===a&&e.target===b)||(e.source===b&&e.target===a));
      const step=el("div","");
      step.append(el("span","",describe(s.nodes.get(a))+(e.kind==="related"?" ↔ ":a===e.source?" → ":" ← ")+describe(s.nodes.get(b))),
        el("small","",tr(...names[e.kind])));
      pane.append(step);
    }
    const ids=new Set([...s.picks.keys(),...s.path]);
    if(s.path.some(id=>s.nodes.get(id).stale)){
      pane.append(el("p","",tr("路径中有仅供回看的记录，请单独选入其他记录。","This path includes historical replies. Pick other records individually.")));
    }else if(ids.size>6){
      pane.append(el("p","",tr("一次最多选 6 条，可逐条加入。","Select up to six records individually.")));
    }else if(ids.size===s.picks.size){
      pane.firstElementChild.append(el("span","",tr("已全部选入","All selected")));
    }else pane.append(button("text",tr("选入整条路径","Add entire path"),()=>{
      if(new Set([...s.picks.keys(),...ids]).size>6)return;
      for(const id of ids)if(!s.picks.has(id))s.picks.set(id,s.nodes.get(id));
      selection();draw();
    },"plus"));
  }
  function linkData(a,b,kind){
    return {source:Number(a.id.slice(7)),target:Number(b.id.slice(7)),kind,
      source_revision:a.memory_revision,target_revision:b.memory_revision};
  }
  async function changeLink(s,remove,data){
    if(session!==s||s.pending||readOnly)return;
    loading(s,true);message("");
    try{
      await mutate(remove?"memory_unlink":"memory_link",data);
    }catch(e){
      if(session===s)message(/changed|unavailable|existing link/i.test(e.message)?
        tr("记忆或关联已变更，请重新加载图谱。","A memory or link changed. Reload the graph."):errorText(e));
      return;
    }finally{if(session===s)loading(s,false);}
    if(session===s)await load(s.query,s.id,true);
  }
  function linkEditor(s,n,connected){
    const box=el("details","map-memory-edit");
    box.append(el("summary","",tr("关联另一条记忆","Link another memory")));
    box.ontoggle=()=>{
      if(!box.open||session!==s||!box.isConnected)return;
      box.ontoggle=null;
      populateLinks(box,s,n,connected);
    };
    return box;
  }
  function populateLinks(box,s,n,connected){
    const options=state.memories.filter(m=>!connected.has("memory:"+m.id));
    if(!options.length){
      box.append(el("p","fine",tr("没有其他可关联的有效记忆。","No more active memories to link.")));
      return;
    }
    const kind=el("select"),target=el("select"),filter=el("input"),preview=el("p","fine");
    label(kind,tr("关系","Relation"));label(target,tr("目标记忆","Target memory"));
    kind.append(new Option(tr("↔ 与这条记忆相关","↔ Related to"),"related"),
      new Option(tr("→ 当前记忆支持","→ This memory supports"),"supports"));
    const save=button("solid",tr("保存关联","Save link"),()=>{
      const m=options.find(item=>String(item.id)===target.value);
      if(m)changeLink(s,false,linkData(n,{id:"memory:"+m.id,memory_revision:m.revision||1},kind.value));
    },"plus");
    target.onchange=()=>{
      const m=options.find(item=>String(item.id)===target.value);
      save.disabled=!m;preview.textContent=m?.body||"";
    };
    filter.type="search";
    filter.placeholder=tr("按内容或编号筛选","Filter by text or ID");label(filter,filter.placeholder);
    filter.oninput=()=>{
      const q=filter.value.trim().toLowerCase();
      const found=options.filter(m=>("#"+m.id+" "+m.body).toLowerCase().includes(q));
      target.replaceChildren(new Option(found.length?tr("选择记忆","Choose a memory"):tr("没有匹配","No matches"),""));
      const fragment=document.createDocumentFragment();
      for(const m of found)fragment.append(new Option("#"+m.id+" · "+m.body.slice(0,80),m.id));
      target.append(fragment);
      target.onchange();
    };
    filter.oninput();
    box.append(kind);
    if(options.length>6)box.append(filter);
    box.append(target,preview,save);
  }
  function evidence(s,e,jump){
    const labels={
      conflict:["可能冲突","Possible conflict"],change:["可能有变更","Possible change"],
      supports:["可能相互印证","May corroborate"],depends:["可能有前提","Possible dependency"],
      related:["可能相关","Possibly related"]
    };
    const block=el("div","map-inference"),proof=el("details");
    block.append(jump);
    if(!e.source_quote||!e.target_quote)return block;
    const origin=e.basis==="model"?tr("本机模型","Local model"):tr("本地规则","Local rule");
    const strength=tr("匹配分","Match score")+" "+Math.round(e.confidence*100);
    const summary=el("summary","",tr(...labels[e.relation])+" · "+strength);
    proof.append(summary,el("small","",origin+" · "+tr("推测不代表授权","No authorization implied")));
    for(const key of ["source","target"]){
      const n=s.nodes.get(e[key]);
      proof.append(el("small","",describe(n)+" · "+when(n.at)),el("blockquote","",e[key+"_quote"]));
    }
    if(!readOnly&&state?.phone?.local){
      const reject=button("text",tr("这两条无关","Reject this link"),async()=>{
        if(session!==s||s.pending||reject.disabled)return;
        if(!confirm(tr("隐藏这两个版本之间的关联？原始记录会保留。","Hide this link for these two versions? Both records will remain.")))return;
        loading(s,true);message("");
        try{
          await mutate("stream_reject_link",{source:e.source,target:e.target,
            source_version:e.source_version,target_version:e.target_version});
        }catch(error){
          if(session===s)message(errorText(error));
          return;
        }finally{if(session===s)loading(s,false);}
        if(session===s)await load(s.query);
      });
      proof.append(reject);
    }
    block.append(proof);
    return block;
  }
  function render(){
    const s=session,n=s.nodes.get(s.id);
    $("map-actions").hidden=!n;
    selection();
    if(!n)return;
    draw();
    $("map-inspector").scrollTop=0;
    const pane=$("map-detail"),info=el("div","line");
    info.append(el("strong","map-"+n.kind,describe(n)));
    const status=n.kind==="todo"?n.done?tr(...captions.done):tr("未完成","Open"):n.status?tr(...captions[n.status]):"";
    const revision=n.memory_revision?tr("版本 ","Revision ")+n.memory_revision:"";
    const category=n.memory_kind?MemoryLibrary.kindName({kind:n.memory_kind}):"";
    info.append(el("small","",[n.agent,status,category,revision].filter(Boolean).join(" · ")));
    pane.replaceChildren(info,el("p","map-text",n.text));
    if(n.kind==="signal"){
      pane.append(el("small","",n.origin+" · "+when(n.at)+" · "+tr("关联仅供参考，请核对两边的原文。","Check both sources before relying on a link.")));
    }
    if(n.kind==="case"){
      pane.append(el("small","",tr("事件时间 ","Event ")+when(n.at)+" · "+tr("首次观察 ","First seen ")+when(n.observed_at)));
    }
    if(n.due_at)pane.append(el("small","",when(n.due_at)));
    if(n.stale)pane.append(el("p","map-stale",tr("引用的记忆已变更或失效，此记录仅供回看。","This turn relied on outdated memory. For review only.")));
    if(n.answer)pane.append(el("p","map-answer",n.answer));
    $("map-path").replaceChildren(icon(s.start?"close":"route"),el("span","",s.start?tr("退出路径","End path"):tr("找路径","Find path")));
    const rows=[],connected=new Set([n.id]);
    for(const e of s.data.edges){
      if(e.source!==s.id&&e.target!==s.id)continue;
      const out=e.source===s.id;
      const other=s.nodes.get(out?e.target:e.source);
      const arrow=e.kind==="related"?"↔ ":out?"→ ":"← ";
      const jump=link(other,arrow+tr(...names[e.kind])+" · "+describe(other));
      if(e.kind==="semantic"){rows.push(evidence(s,e,jump));continue;}
      if(readOnly||!["related","supports"].includes(e.kind)){rows.push(jump);continue;}
      connected.add(other.id);
      const row=el("div","map-linked");
      const remove=button("round","",()=>{
        changeLink(s,true,linkData(s.nodes.get(e.source),s.nodes.get(e.target),e.kind));
      },"close");
      label(remove,tr("解除关联 · ","Unlink · ")+describe(other));
      row.append(jump,remove);rows.push(row);
    }
    if(!readOnly&&n.kind==="memory")pane.append(linkEditor(s,n,connected));
    $("map-links").replaceChildren(el("h3","",tr("直接关联","Direct links")+" · "+rows.length),...rows);
    if(!rows.length)$("map-links").append(el("p","fine",tr("当前图谱没有显示与它直接关联的记录。","No direct links in this view.")));
  }
  function toggle(n){
    const s=session;
    if(!s.picks.delete(n.id)&&s.picks.size<6)s.picks.set(n.id,n);
    message("");selection();draw();
  }
  function selection(){
    const s=session,count=s.picks.size,chosen=s.picks.has(s.id);
    $("map-body").classList.toggle("map-blank",!s.id&&!count);
    trail(s);
    $("map-pick").replaceChildren(icon(chosen?"send":"plus"),el("span","",chosen?tr("已选入","Selected"):tr("选入上下文","Select record")));
    $("map-pick").setAttribute("aria-pressed",String(chosen));
    label($("map-pick"),chosen?tr("已选入，点击移除","Selected, press to remove"):tr("选入上下文，预览后可加入草稿","Select record to review for the draft"));
    const stale=s.nodes.get(s.id)?.stale;
    $("map-pick").disabled=!chosen&&(count>=6||!!stale);
    $("map-selected").replaceChildren(el("span","",tr("已选上下文","Selected context")),el("small","",count+" / 6"));
    $("map-suggest").disabled=!s.id||count>=6||!!stale;
    const chips=[...s.picks.values()].map((n,index)=>{
      const b=button("map-chip map-"+n.kind,describe(n),()=>toggle(n));
      b.prepend(el("small","",index+1));b.append(icon("close"));
      label(b,tr("移除 ","Remove ")+describe(n)+" · "+n.text);return b;
    });
    $("map-picks").replaceChildren(...chips);
    $("map-review").replaceChildren(el("span","",tr("预览后加入草稿","Review and add to draft")),icon("next"));
    $("map-review").disabled=!count;
  }
  function editor(visible){
    if(visible)scene.pause();
    $("map-editor").hidden=!visible;
    $("map-tools").hidden=$("map-body").hidden=visible;
    if(!visible)$("map-preview").value="";
    message("");budget();
  }
  function budget(){
    const r=session?.review,value=$("map-preview").value;
    $("map-append").disabled=!r||r.overflow||!value.trim()||value.length>r.limit;
    $("map-budget").textContent=r?value.length+" / "+r.limit+tr(" 字符"," characters"):"";
  }
  function original(s){
    if(draftKey(view,current)!==s.key)throw Error(tr("草稿已切换，请重新打开图谱。","Draft switched. Reopen the graph."));
    return s.key===null?drafts.get("today")?.text||"":$("composer").value;
  }
  async function review(append){
    const s=session;
    if(!s||s.pending||!s.picks.size||s.picks.size>6)return;
    const ids=[...s.picks.keys()],r=s.review;
    const value=$("map-preview").value;
    if(append&&(!r||r.overflow||!value.trim()||value.length>r.limit))return;
    loading(s,true);message("");
    try{
      const data=await mutate("graph_sources",{ids});
      if(session!==s)return;
      const edges=JSON.stringify(data.edges);
      if(data.nodes.length!==ids.length||data.nodes.some((n,i)=>n.id!==ids[i]||s.picks.get(n.id).revision!==n.revision)||(append&&r.edges!==edges))
        throw Error(tr("记录或关系已变更，请返回图谱重新加载并选择。","Sources or links changed. Reload and select again."));
      const before=original(s),prefix=before?before+"\n\n":"";
      if(append){
        if(before!==r.before||value!==$("map-preview").value)throw Error(tr("草稿已变更，请重新预览。","Draft changed. Review again."));
        close();
        if(s.key===null)show("today");
        $("composer").value=prefix+value;
        $("composer").focus();return;
      }
      const limit=Math.max(0,2000-prefix.length);
      const result=GraphPack.build(data,ids,zh(),limit);
      s.review={edges,before,limit,overflow:result.overflow};
      $("map-review-title").textContent=tr("预览引用","Review excerpts");
      const note=s.key===null||s.key==="today"?
        tr("编辑后可加入「今天」的草稿，发送前仍需你确认。","Edit before adding to Today’s draft. You’ll confirm separately before sending."):
        tr("编辑后可加入当前对话的草稿，发送前仍需你确认。","Edit before adding to this chat’s draft. You’ll confirm separately before sending.");
      $("map-notice").textContent=(result.truncated?tr("长记录已节选。","Long records were shortened. "):"")+
        note;
      $("map-preview").maxLength=limit;
      $("map-preview").value=result.text;
      $("map-preview").readOnly=result.overflow;
      editor(true);
      $("map-review-title").tabIndex=-1;
      $("map-review-title").focus({preventScroll:true});
      if(result.overflow)message(tr("草稿空间不足，请减少引用或缩短原草稿。","Not enough space. Choose fewer records or shorten the draft."));
    }catch(e){if(session===s)message(errorText(e));}
    finally{if(session===s)loading(s,false);}
  }
  function shortcut(kind,id){
    const b=button("round map-jump","",()=>open(kind+":"+id),"graph");
    label(b,tr("在图谱中查看","View in graph"));
    return b;
  }
  return {setup,open,close,shortcut};
})();
