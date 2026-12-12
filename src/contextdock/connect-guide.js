"use strict";

// Instructions only. No provider calls, launch URLs or user-controlled shell text.
const ConnectGuide=(()=>{
  const builtins={codex:"Codex",claude:"Claude",ollama:"Ollama"};
  let dialog=null, engine="codex", windows=false, expanded=false;
  const node=(tag,id,text)=>{
    const item=el(tag,"",text);
    item.id=id;
    return item;
  };
  function command(personal){
    const model=windows?'$env:CONTEXTDOCK_OLLAMA_MODEL = "gemma3:4b"\n':"export CONTEXTDOCK_OLLAMA_MODEL='gemma3:4b'\n";
    const file=windows?'$HOME\\contextdock-agent.py':'$HOME/contextdock-agent.py';
    const prefix=engine==="ollama"?model:"";
    if(personal){
      const start=local?"contextdock personal --open ":"contextdock personal --remote ";
      return prefix+start+(engine==="stdio"?'--adapter "custom='+file+'"':"--worker "+engine);
    }
    const worker=engine==="stdio"?'stdio --name custom --adapter "'+file+'"':engine;
    return prefix+"contextdock --project . worker "+worker;
  }
  function preparation(){
    if(engine==="ollama")return tr("启动 Ollama，确认已下载本地对话模型。","Start Ollama with a downloaded local chat model.");
    if(engine==="stdio")return tr(
      "将可信的适配器放到项目外的用户主目录，命名为 contextdock-agent.py。可参考源码中的 examples/stdio_agent.py。程序以你的系统权限运行。",
      "Place a trusted adapter at contextdock-agent.py in your home folder outside the project. See examples/stdio_agent.py in the source. It runs with your account permissions.");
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
    const mode=local?tr("只在本机","This computer"):tr("电脑与手机","Computer and phones");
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
  function renderSteps(){
    const personal=state.isolated;
    const desktop=personal&&engine!=="stdio";
    for(const item of $("connect-engines").children)item.setAttribute("aria-pressed",String(item.dataset.engine===engine));
    $("connect-content").replaceChildren(checklist(personal,desktop),terminal(personal,desktop));
  }
  function draw(){
    const top=el("div","line");
    const title=node("h2","connect-title",tr("连接 Agent","Connect an agent"));
    const close=button("round","",()=>dialog.close(),"close");
    close.id="connect-guide-close";
    label(close,tr("关闭","Close"));
    top.append(title,close);
    const intro=el("p","sub",tr("现在就能记待办、设提醒、保存偏好。要开始对话，请在电脑上接入一个 Agent。",
      "To-dos, reminders and memory are ready. To chat, connect an agent on your computer."));
    const choices=node("div","connect-engines");
    choices.setAttribute("role","group");
    choices.setAttribute("aria-label",tr("选择 Agent 类型","Choose an agent type"));
    for(const [key,name] of [...Object.entries(builtins),["stdio",tr("自定义","Custom")]]){
      const choice=button("",name,()=>{
        if(engine!==key){engine=key;renderSteps();}
      });
      choice.dataset.engine=key;
      choices.append(choice);
    }
    const scope=el("p","connect-scope");
    scope.append(icon(state.isolated?"memory":"stack"),el("span","",state.isolated?
      tr("个人空间仅与配对设备共享。确认后才将所选内容交给 Agent。","Personal space is shared with paired devices. You confirm what goes to the agent."):
      tr("项目成员可见发送的内容和答复。请勿附上私人资料。","Sent content and replies enter the shared project journal. Leave private details out.")));
    if(dialog.contains($("toast")))document.body.append($("toast"));
    dialog.replaceChildren(top,intro,choices,node("div","connect-content"),scope);
    renderSteps();
  }
  function open(){
    if(!state||dialog?.open)return;
    if(!dialog){
      dialog=node("dialog","connect-guide");
      dialog.setAttribute("aria-labelledby","connect-title");
      document.body.append(dialog);
    }
    draw();
    dialog.showModal();
    dialog.scrollTop=0;
  }
  function clear(){
    if(dialog){
      dialog.close();
      if(dialog.contains($("toast")))document.body.append($("toast"));
      dialog.remove();
      dialog=null;
    }
    engine="codex";windows=false;expanded=false;
  }
  return {open,clear,setup(){if(dialog?.open&&state)draw();}};
})();
