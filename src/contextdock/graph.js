"use strict";

const DockGraph=(()=>{
  let scene,session;
  const types={
    goal:["目标","Goal"],todo:["待办","To-do"],turn:["问答","Turn"],
    thread:["对话","Chat"],memory:["记忆","Memory"]
  };
  const names={
    step:["目标步骤","Goal step"],run:["执行记录","Step run"],turn:["对话轮次","Chat turn"],
    source:["记忆来源","Memory source"],used:["附在请求中","In request"]
  };
  const captions={
    open:["等待接单","Queued"],expired:["已过期","Expired"],claimed:["进行中","Running"],
    done:["已完成","Done"]
  };
  const describe=n=>tr(...types[n.kind])+" #"+n.id.split(":")[1];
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
    $("map-suggest").textContent=tr("推荐相关记录","Suggest records");
    $("map-suggest").onclick=()=>{
      const s=session;
      const add=GraphPack.suggest(s.data,s.id,s.query);
      for(const {id} of add)if(s.picks.size<6&&!s.picks.has(id))s.picks.set(id,s.nodes.get(id));
      message("");selection();draw();
    };
    $("map-review").onclick=()=>review(false);
    $("map-back").textContent=tr("返回图谱","Back");
    $("map-back").onclick=()=>{session.review=null;editor(false);};
    $("map-preview").oninput=budget;
    $("map-append").textContent=tr("追加到草稿","Add to draft");
    $("map-append").onclick=()=>review(true);
    $("map-help").textContent=tr("拖动排布 · 缩放查看 · 箭头表示记录方向","Drag to arrange · Zoom to explore · Arrows show recorded direction");
    $("map-key").replaceChildren(...Object.entries(types).map(([k,v])=>el("span","map-"+k,tr(...v))));
  }
  function message(value){$("map-error").textContent=value;}
  function open(focus=""){
    if(!state||session)return;
    session={picks:new Map(),key:draftKey(view,current),list:false};
    $("context-map").showModal();
    editor(false);load("",focus);
  }
  function close(){
    const dialog=$("context-map");
    session=null;scene?.clear();
    $("map-body").removeAttribute("aria-busy");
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
  async function load(query,focus="",center=false){
    const s=session;
    if(!s||s.pending)return;
    loading(s,true);message("");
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
      s.ids=windowIds(s.id);
      $("map-empty").textContent=s.id?"":query?tr("没有匹配的记录","No matching records"):
        tr("先创建目标、保存记忆或发起对话。","Create a goal, save a memory or start a chat.");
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
    const text=el("span");
    text.append(el("small","map-"+n.kind,caption),el("span","",n.text));
    b.append(text,icon("next"));
    return b;
  }
  function trail(s){
    const pane=$("map-trail");
    pane.replaceChildren();
    if(!s.start)return;
    if(s.start===s.id){
      pane.append(el("p","",tr("再选一条记录，查找双向最短路径。","Pick another record to find the shortest path in either direction.")));
      return;
    }
    if(!s.path.length){
      pane.append(el("p","",tr("本批记录中未找到路径。","No path in these records.")));return;
    }
    pane.append(el("strong","",tr("路径 · "+(s.path.length-1)+" 步","Path · "+(s.path.length-1)+" hops")));
    for(let i=1;i<s.path.length;i++){
      const a=s.path[i-1],b=s.path[i];
      const e=s.data.edges.find(e=>(e.source===a&&e.target===b)||(e.source===b&&e.target===a));
      pane.append(el("div","",describe(s.nodes.get(a))+(a===e.source?" → ":" ← ")+describe(s.nodes.get(b))+" · "+tr(...names[e.kind])));
    }
    const ids=new Set([...s.picks.keys(),...s.path]);
    if(ids.size<=6&&ids.size>s.picks.size)pane.append(button("text",tr("选择整条路径","Select path"),()=>{
      if(new Set([...s.picks.keys(),...ids]).size>6)return;
      for(const id of ids)if(!s.picks.has(id))s.picks.set(id,s.nodes.get(id));
      selection();draw();
    }));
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
    info.append(el("small","",[n.agent,status].filter(Boolean).join(" · ")));
    pane.replaceChildren(info,el("p","map-text",n.text));
    if(n.due_at)pane.append(el("small","",when(n.due_at)));
    if(n.answer)pane.append(el("p","map-answer",n.answer));
    $("map-path").replaceChildren(icon("route"),el("span","",s.start?tr("退出路径","End path"):tr("找路径","Find path")));
    const rows=[];
    for(const e of s.data.edges){
      if(e.source!==s.id&&e.target!==s.id)continue;
      const out=e.source===s.id;
      const other=s.nodes.get(out?e.target:e.source);
      rows.push(link(other,(out?"→ ":"← ")+tr(...names[e.kind])+" · "+describe(other)));
    }
    $("map-links").replaceChildren(el("h3","",tr("直接关联","Direct links")+" · "+rows.length),...rows);
  }
  function toggle(n){
    const s=session;
    if(!s.picks.delete(n.id)&&s.picks.size<6)s.picks.set(n.id,n);
    message("");selection();draw();
  }
  function selection(){
    const s=session,count=s.picks.size,chosen=s.picks.has(s.id);
    trail(s);
    $("map-pick").replaceChildren(icon(chosen?"send":"plus"),el("span","",chosen?tr("已选","Selected"):tr("选择","Select")));
    $("map-pick").setAttribute("aria-pressed",String(chosen));
    $("map-pick").disabled=!chosen&&count>=6;
    $("map-selected").textContent=tr("已选上下文","Selected")+" · "+count+"/6";
    $("map-suggest").disabled=!s.id||count>=6;
    const chips=[...s.picks.values()].map(n=>{
      const b=button("map-chip map-"+n.kind,describe(n),()=>toggle(n),"close");
      label(b,tr("移除 ","Remove ")+describe(n)+" · "+n.text);return b;
    });
    $("map-picks").replaceChildren(...chips);
    $("map-review").replaceChildren(el("span","",tr("预览引用","Review excerpts")),icon("next"));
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
    $("map-budget").textContent=r?value.length+" / "+r.limit+" · "+tr("草稿上限 2,000 字符","Draft limit 2,000 characters"):"";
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
      $("map-review-title").textContent=s.key===null||s.key==="today"?tr("追加到今天的草稿","Add to Today’s draft"):tr("追加到当前对话草稿","Add to this chat’s draft");
      $("map-notice").textContent=(result.truncated?tr("长记录已节选。","Long records were shortened. "):"")+
        tr("可编辑下方引用。这里只追加文字，不会发送。发送前仍可核对历史消息和附带记忆。","Edit the excerpts below. This only appends text. Review chat history and attached memories before sending.");
      $("map-preview").maxLength=limit;
      $("map-preview").value=result.text;
      $("map-preview").readOnly=result.overflow;
      editor(true);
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
