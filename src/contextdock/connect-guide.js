"use strict";

// Never interpolate user input into shell commands. API credentials live only
// in the active password field and the authenticated local POST body.
const ConnectGuide=(()=>{
  const builtins={codex:"Codex",claude:"Claude Code",dsh:"DeepSeek Harness",deepseek:"DeepSeek API",api:"Custom API",ollama:"Ollama"};
  const name=id=>id==="api"?tr("自定义 API","Custom API"):id==="stdio"?tr("外部程序","External adapter"):builtins[id]||id;
  const style=id=>({
    codex:["terminal","blue"],claude:["pen","coral"],dsh:["route","violet"],
    deepseek:["bolt","blue"],api:["adapter","violet"],ollama:["stack","mint"]
  })[id]||["adapter","sky"];
  const destination=(id,model)=>[name(id),id==="stdio"?null:model].filter(Boolean).join(" · ");
  const describe=w=>w.name+" · "+destination(w.engine,w.model);
  const option=w=>new Option(w.model?describe(w):w.name,w.name);
  const canManage=()=>local&&state?.phone.local&&!readOnly;
  let dialog=null, engine="codex", windows=false, expanded=false, pendingAction=false;
  let available=new Map();
  const node=(tag,id,text)=>{
    const item=el(tag,"",text);
    item.id=id;
    return item;
  };
  function command(personal){
    const model=windows?'$env:CONTEXTDOCK_OLLAMA_MODEL = "gemma3:4b"\n':"export CONTEXTDOCK_OLLAMA_MODEL='gemma3:4b'\n";
    const file=windows?'$HOME\\contextdock-agent.py':'$HOME/contextdock-agent.py';
    const prefix=engine==="ollama"?model:engine==="api"?
      "contextdock provider set custom --protocol chat --base-url https://api.example.com/v1 --model my-model --key-env WORK_API_KEY\n":"";
    if(personal){
      const start=local?"contextdock personal --open ":"contextdock personal --remote ";
      return prefix+start+(engine==="stdio"?'--adapter "custom='+file+'"':"--worker "+(engine==="api"?"api:custom":engine));
    }
    const worker=engine==="stdio"?'stdio --name custom --adapter "'+file+'"':engine==="api"?"api --profile custom":engine;
    return prefix+"contextdock --project . worker "+worker;
  }
  function preparation(){
    if(engine==="ollama")return tr("启动 Ollama，确认已下载本地对话模型。","Start Ollama with a downloaded local chat model.");
    if(engine==="stdio")return tr(
      "将可信的适配器放到项目外的用户主目录，命名为 contextdock-agent.py。可参考源码中的 examples/stdio_agent.py。程序以你的系统权限运行。",
      "Place a trusted adapter at contextdock-agent.py in your home folder outside the project. See examples/stdio_agent.py in the source. It runs with your account permissions.");
    if(engine==="api")return tr(
      "在电脑设置 WORK_API_KEY 环境变量，按实际服务替换示例中的协议、基础地址和模型 ID。密钥请勿写进命令或聊天。",
      "Set WORK_API_KEY on your computer. Replace the example protocol, base URL and model ID. Keep the key out of commands and chats.");
    if(engine==="deepseek"||engine==="dsh")return (engine==="dsh"?tr("先在电脑安装 DeepSeek Harness（dsh）。","Install DeepSeek Harness (dsh) on your computer. "):"")+
      tr("在电脑设置 DEEPSEEK_API_KEY 环境变量，模型调用可能收费。","Set DEEPSEEK_API_KEY on your computer. Model fees may apply.");
    const title=engine==="codex"?"Codex CLI":"Claude Code";
    return tr("在电脑上安装 "+title+" 并登录。云端调用可能收费。","Install and sign in to "+title+" on your computer. Provider fees may apply.");
  }
  function checklist(personal,desktop){
    const list=node("ol","connect-steps");
    const step=text=>list.append(el("li","",text));
    step(preparation());
    if(!personal){
      step(tr("在同一项目目录另开终端，运行下方命令。保留原服务。","Open a second terminal in this project and run the command below. Leave the service running."));
      step(tr("保持电脑唤醒，回到本页选择新上线的 Agent。","Keep the computer awake. Select the new agent here when it appears."));
      return list;
    }
    const mode=local?tr("只在本机","Local only"):tr("手机可操作","Full access");
    const start=local?tr("启动并打开助理","Start and open assistant"):tr("启动手机访问","Start phone access");
    if(desktop){
      step(tr("复制未发送的草稿，等任务结束后停止服务。在桌面应用中选「"+mode+"」，点「选择模型 +」并勾选 "+builtins[engine]+"。",
              "Copy drafts and let tasks finish. Stop the service. In the desktop app, select “"+mode+"” → “Choose models +” and check "+builtins[engine]+"."));
    }else{
      step(tr("复制未发送的草稿，等任务结束后停止服务。在电脑终端运行下方命令。","Copy drafts and let tasks finish before stopping the service. Run the command on your computer."));
    }
    const click=desktop?tr((engine==="ollama"?"选好本地模型后，":"")+"点「"+start+"」。",
                           (engine==="ollama"?"Pick a local model. ":"")+"Click “"+start+"”. "):"";
    step(click+(local?tr("在新打开的页面选择 Agent。","Choose your agent in the new page."):
      tr("保持电脑唤醒，手机通过同一私网用新码配对。","Keep the computer awake and pair your phone again with the new code on the same private network.")));
    return list;
  }
  function terminal(personal,desktop){
    const details=node("details","connect-terminal");
    details.open=expanded||!desktop;
    details.ontoggle=()=>{if(desktop&&details.isConnected)expanded=details.open;};
    const summary=el("summary");
    summary.append(icon("terminal"),el("span","",desktop?tr("也可以用终端启动","Use the terminal instead"):tr("电脑终端","Computer terminal")));
    summary.onclick=()=>{
      if(!details.open)requestAnimationFrame(()=>{
        if(details.isConnected&&details.open)details.scrollIntoView({block:"nearest",behavior:matchMedia("(prefers-reduced-motion: reduce)").matches?"instant":"smooth"});
      });
    };
    const shell=node("select","connect-os");
    label(shell,tr("电脑系统","Computer OS"));
    shell.add(new Option("macOS / Linux","posix"));
    shell.add(new Option("Windows · PowerShell","windows"));
    shell.value=windows?"windows":"posix";
    const code=node("pre","connect-command");
    code.tabIndex=0;
    const info=node("p","connect-info");
    info.setAttribute("role","status");
    const copy=button("solid",tr("复制命令","Copy command"),async()=>{
      const text=code.textContent;
      try{
        await navigator.clipboard.writeText(text);
        if(details.isConnected&&text===code.textContent)info.textContent=tr("命令已复制","Command copied");
      }catch{
        if(!details.isConnected||text!==code.textContent)return;
        const range=document.createRange();
        range.selectNodeContents(code);
        const selection=getSelection();
        selection?.removeAllRanges();
        selection?.addRange(range);
        info.textContent=tr("请手动复制上方命令","Copy the command above manually");
      }
    });
    copy.id="connect-copy";
    const controls=el("div","line");
    controls.append(shell,copy);
    const note=el("p","fine");
    function update(){
      windows=shell.value==="windows";
      info.textContent="";
      code.textContent=command(personal);
      const tips=[];
      if(engine==="ollama")tips.push(tr("将 gemma3:4b 换成已安装的完整模型名。","Replace gemma3:4b with your installed model name."));
      if(personal&&desktop)tips.push(tr("复制草稿，等任务结束后停止原服务。","Copy drafts and stop the current service once work is finished."));
      if(personal&&!local)tips.push(tr("默认使用 Tailscale。自建代理请沿用原来的 --origin。","Defaults to Tailscale. Keep your existing --origin for a private proxy."));
      tips.push(windows?tr("独立版用 & 加带引号的程序完整路径替换 contextdock。","For a standalone build replace contextdock with & and the quoted executable path."):
        tr("独立版将 contextdock 换成程序的完整路径。","For a standalone build replace contextdock with the executable path."));
      tips.push(tr("自定义数据目录请保留 --home 参数。","Keep --home if you use a custom data folder."));
      note.textContent=tips.join(" ");
    }
    shell.onchange=update;
    update();
    details.append(summary,code,controls,info,note);
    return details;
  }
  function agentName(){
    let id=engine;
    for(let i=2;state.workers.some(w=>w.name===id);i++)id=engine+"-"+i;
    return id;
  }
  function errorMessage(error){
    // Never echo provider responses, form values or OS errors into the page.
    const message=error?.message||"";
    for(const [pattern,cn,en] of [
      [/not listed/i,"模型列表没有该模型，请核对模型 ID 和密钥权限。","Model missing from the list. Check the ID and key permissions."],
      [/does not support.*models/i,"该地址不支持查询模型列表。请手动确认地址和模型后启动。","Model listing is unavailable. Verify the URL and model manually before starting."],
      [/access denied|key|credentials/i,"请检查密钥及权限，密钥只能填在专用输入框内。","Check the key and permissions. Use only the API key field for credentials."],
      [/base URL|HTTPS/i,"请填写 HTTPS 基础地址，去掉参数和密钥。本机回环地址可用 HTTP。","Use an HTTPS base URL without credentials or query parameters. Loopback also supports HTTP."],
      [/quota|rate limit/i,"调用已达限额，请检查余额或稍后重试。","Rate limit or quota reached. Check your account or try later."],
      [/already|unique|in use/i,"该名称已在使用，请换个名称。","That name is already in use. Pick another name."],
      [/install|not found|executable|PATH/i,"请在电脑安装对应的命令行工具并确认终端可以运行。","Install the CLI on this computer and check that it runs in the terminal."],
      [/timed out|aborted/i,"连接超时，请检查网络和在线列表后再试。","Timed out. Check the network and online agents before retrying."],
      [/agent name/i,"名称仅支持字母、数字和 _ . @ -，最多 64 个字符。","Use up to 64 letters, digits or _ . @ - for the name."],
      [/model/i,"请检查模型 ID、协议和服务地址。","Check the model ID, protocol and provider URL."]
    ])if(pattern.test(message))return tr(cn,en);
    return tr("无法完成操作。请检查电脑服务和连接设置。","Could not complete the action. Check the service and connection settings.");
  }
  function freeze(on){
    pendingAction=on;
    for(const control of dialog.querySelectorAll("fieldset,#connect-engines button,#connect-running button,#connect-stdio"))control.disabled=on;
  }
  function erase(){
    const key=dialog?.querySelector("#connect-key");
    if(key)key.value="";
  }
  function form(){
    const fields=node("fieldset","connect-form");
    fields.setAttribute("aria-label",tr("连接设置","Connection settings"));
    const login=["codex","claude"].includes(engine), deep=["dsh","deepseek"].includes(engine);
    const protocol=node("select","connect-protocol");
    for(const [value,text] of [["chat","Chat Completions"],["responses","Responses"],["messages","Messages"]])protocol.add(new Option(text,value));
    protocol.value=login?(engine==="codex"?"responses":"messages"):"chat";
    protocol.disabled=engine!=="api";
    function input(id,value="",placeholder=""){
      const box=node("input","connect-"+id);
      box.autocomplete="off";box.spellcheck=false;box.autocapitalize="none";
      box.value=value;box.placeholder=placeholder;
      return box;
    }
    const agent=input("name",agentName());
    const model=input("model",deep?"deepseek-flash":engine==="ollama"?"gemma3:4b":"",tr("填写模型 ID","Enter model ID"));
    const url=input("url",deep?"https://api.deepseek.com":engine==="claude"?"https://api.anthropic.com/v1":
      engine==="codex"?"https://api.openai.com/v1":"","https://api.example.com/v1");
    url.type="url";
    const key=input("key","",tr("输入密钥","Enter API key"));
    key.type="password";key.autocomplete="new-password";
    const api=node("div","connect-api");
    const more=node("input","connect-custom");more.type="checkbox";
    const details=node("small","connect-note");
    const result=node("p","connect-result");result.setAttribute("role","status");
    function field(title,control){
      const row=el("label");
      row.append(el("span","",title),control);
      return row;
    }
    const test=button("light",tr("测试连接","Test connection"),()=>submit("test"));
    const start=button("solid",tr("启动并选中","Start and select"),()=>submit("start"),"bolt");
    test.id="connect-test";start.id="connect-start";
    const controls=el("div","connect-controls");
    controls.append(test,start);
    const basics=el("div","connect-basics");
    basics.append(field(tr("Agent 名称","Agent name"),agent));
    if(engine==="ollama")basics.append(field(tr("本地模型","Local model"),model));
    if(login){
      const toggle=el("label","connect-toggle");
      toggle.append(more,el("span","",tr("使用自定义 API","Use custom API")));
      basics.append(toggle);
    }
    fields.append(basics);
    if(engine!=="ollama"){
      api.append(field(tr("接口协议","Protocol"),protocol),field(tr("模型 ID","Model ID"),model),
        field(tr("基础地址 · Base URL","Base URL"),url),field(tr("API 密钥","API key"),key));
      fields.append(api);
    }
    const usesApi=()=>engine!=="ollama"&&(!login||more.checked);
    function reset(){
      result.textContent="";
      api.hidden=!usesApi();
      if(usesApi()){
        details.textContent=tr("请核对服务地址。测试仅查询模型列表，调用模型可能收费。密钥只保留到服务停止。",
          "Check the URL. Testing only requests the model list. The key stays in memory until shutdown. Usage fees may apply.");
        if(engine==="claude")details.textContent+=tr(" 地址需以 /v1 结尾。"," The URL must end in /v1.");
      }else details.textContent=engine==="ollama"?preparation():tr(
        "使用电脑上已登录的 "+name(engine)+"。测试仅检查命令行程序。模型调用可能收费。",
        "Uses your "+name(engine)+" login here. Testing only checks for the CLI. Model fees may apply.");
    }
    fields.oninput=e=>{
      if([url,protocol,more].includes(e.target))erase();
      reset();
    };
    reset();
    fields.append(details,result,controls);
    async function submit(action){
      if(!canManage()||pendingAction)return;
      const id=agent.value.trim();
      const message=(text,fail=false)=>{
        result.classList.toggle("error",fail);
        result.textContent=text;
      };
      if(!id||id==="phone"||state.workers.some(w=>w.name===id)){
        message(tr("请填写尚未使用的 Agent 名称，不能用 phone。","Choose an unused agent name other than phone."),true);
        agent.focus();return;
      }
      const data={agent:id,engine};
      if(usesApi()||engine==="ollama")data.model=model.value.trim();
      if(usesApi()){
        if(!url.value.trim()||!data.model){
          message(tr("请填写基础地址和模型 ID。","Enter a base URL and model ID."),true);
          (data.model?url:model).focus();return;
        }
        let host="";
        try{host=new URL(url.value.trim()).hostname;}catch{}
        if(!key.value.trim()&&(login||engine==="dsh"||!["localhost","127.0.0.1","[::1]"].includes(host))){
          message(tr("请填写此服务的 API 密钥。","Enter the API key for this provider."),true);
          key.focus();return;
        }
        data.base_url=url.value.trim();data.protocol=protocol.value;data.key=key.value.trim();
      }
      freeze(true);
      message(action==="test"?tr("正在检查…","Checking…"):tr("正在启动…","Starting…"));
      try{
        const response=await post("/api/engines/"+action,data);
        if(!fields.isConnected)return;
        if(!response.ok||response.agent!==id||response.engine!==engine)throw Error();
        if(action==="test"){
          message(usesApi()?tr("连接成功，已在服务端找到模型。","Connected. The provider lists this model."):
            engine==="ollama"?tr("本地模型可用。","Local model available."):tr("已找到命令行程序。","CLI found."));
          return;
        }
        erase();
        await refresh();
        if(!fields.isConnected)return;
        clear();
        const select=$("worker");
        if(state.workers.some(w=>w.name===id)){
          select.value=id;select.dispatchEvent(new Event("change",{bubbles:true}));
        }else toast(tr("已启动，请在刷新后的列表中选择 "+id,"Started. Select "+id+" when it appears."));
      }catch(error){
        if(fields.isConnected)message(errorMessage(error),true);
      }finally{
        if(fields.isConnected)freeze(false);
      }
    }
    return fields;
  }
  function running(names){
    const panel=$("connect-running");
    panel.replaceChildren();
    if(!names.length)return;
    const summary=el("summary","",tr("本页启动的 Agent","Started here")+" · "+names.length);
    panel.append(summary);
    for(const id of names){
      const row=el("div","line"),worker=state.workers.find(w=>w.name===id);
      const stop=button("text",tr("停止","Stop"),async()=>{
        if(!canManage()||pendingAction)return;
        if(!confirm(tr("停止 "+id+"？它将无法继续接收任务。","Stop "+id+"? It will no longer receive tasks.")))return;
        freeze(true);
        try{
          await post("/api/engines/stop",{agent:id});
          if(!panel.isConnected)return;
          await refresh();
          if(panel.isConnected){names=names.filter(n=>n!==id);running(names);}
        }catch(err){
          if(panel.isConnected)toast(errorMessage(err));
        }finally{if(panel.isConnected)freeze(false);}
      });
      label(stop,tr("停止 ","Stop ")+id);
      row.append(el("span","",worker?describe(worker):id),stop);
      panel.append(row);
    }
  }
  async function inventory(){
    const panel=$("connect-running");
    try{
      const data=await post("/api/engines/list",{});
      if(!panel.isConnected)return;
      available=new Map(data.engines.map(item=>[item.engine,item.available]));
      for(const item of $("connect-engines").children){
        if(available.get(item.dataset.engine)===false)item.querySelector("small").textContent=tr("未检测到","Not detected");
      }
      availability();
      running(data.running);
    }catch{
      if(panel.isConnected)panel.replaceChildren(el("small","",tr("无法获取本机 Agent 列表。","Could not load local agents.")));
    }
  }
  function availability(){
    const note=$("connect-available");
    if(!note)return;
    note.hidden=available.get(engine)!==false;
    note.textContent=tr("电脑上未检测到 "+name(engine)+"。请先安装命令行工具，再测试连接。","Could not find "+name(engine)+" here. Install its CLI, then test again.");
  }
  function renderSteps(){
    erase();
    const personal=state.isolated;
    const manage=canManage()&&engine!=="stdio";
    const desktop=personal&&["codex","claude","ollama"].includes(engine);
    for(const item of dialog.querySelectorAll("[data-engine]"))item.setAttribute("aria-pressed",String(item.dataset.engine===engine));
    const content=$("connect-content");
    if(manage){
      content.replaceChildren(node("p","connect-available"),form());
      availability();
    }else content.replaceChildren(checklist(personal,desktop),terminal(personal,desktop));
  }
  function draw(){
    erase();
    const top=el("div","line");
    const title=node("h2","connect-title",tr("连接 Agent","Connect an agent"));
    const close=button("round","",clear,"close");
    close.id="connect-guide-close";
    label(close,tr("关闭","Close"));
    top.append(title,close);
    const intro=el("p","sub",canManage()?tr("在这台电脑上启动，保留当前对话和草稿。","Start on this computer and keep your current chat and draft."):
      tr("在电脑上完成设置，再回到这里选择在线 Agent。","Set up on your computer, then select an online agent here."));
    const choices=node("div","connect-engines");
    choices.setAttribute("role","group");
    choices.setAttribute("aria-label",tr("选择 Agent 类型","Choose an agent type"));
    const choice=(id,caption)=>{
      const b=button("",caption,()=>{
        if(engine!==id&&!pendingAction){engine=id;renderSteps();}
      });
      b.dataset.engine=id;
      return b;
    };
    for(const id of Object.keys(builtins)){
      const b=choice(id,name(id));
      const [art,tone]=style(id);
      b.dataset.tone=tone;
      const face=el("span","tile");face.append(icon(art));
      const kind=id==="ollama"?tr("本地模型","Local model"):["api","deepseek"].includes(id)?tr("直连 API","Direct API"):tr("命令行","CLI");
      b.prepend(face);b.append(el("small","",kind));
      choices.append(b);
    }
    const stdio=choice("stdio",tr("接入 stdio 外部程序","Connect a stdio adapter"));
    stdio.id="connect-stdio";stdio.prepend(icon("terminal"));
    if(dialog.contains($("toast")))document.body.append($("toast"));
    const scope=el("p","connect-scope");
    scope.append(icon(state.isolated?"memory":"stack"),el("span","",state.isolated?
      tr("发送前你可以核对内容。配对设备可阅读对话。","Review before sending. Paired devices can read the conversation."):
      tr("项目成员可见发送的内容和答复。请勿附上私人资料。","Sent content and replies enter the shared project journal. Leave private details out.")));
    dialog.replaceChildren(top,intro,node("details","connect-running"),choices,node("div","connect-content"),stdio,scope);
    renderSteps();
  }
  function open(){
    if(!state||readOnly||dialog?.open||busy||sending)return;
    dialog=node("dialog","connect-guide");
    dialog.setAttribute("aria-labelledby","connect-title");
    dialog.oncancel=e=>{e.preventDefault();clear();};
    dialog.onclose=e=>{if(e.target===dialog)clear();};
    document.body.append(dialog);
    draw();
    dialog.showModal();
    if(canManage())inventory();
  }
  function clear(){
    if(!dialog)return;
    erase();
    if(dialog.contains($("toast")))document.body.append($("toast"));
    dialog.close();
    dialog.remove();dialog=null;
    pendingAction=false;available.clear();
    engine="codex";windows=false;expanded=false;
  }
  window.addEventListener("pagehide",clear);
  return {open,clear,style,destination,option,describe,setup(){if(dialog?.open)clear();}};
})();
