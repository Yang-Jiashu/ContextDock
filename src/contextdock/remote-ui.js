// The remote dashboard deliberately asks for permission only on a user gesture.
Object.assign(messages,{
  remotePair:["Pair with your computer","连接到电脑"],
  remoteCode:["Enter the 10-digit code shown on your computer.","输入电脑终端显示的 10 位一次性配对码。"],
  remoteSubmit:["Pair this device","配对这台设备"],
  remoteDigits:["Use all 10 digits, including any leading zero.","请输入完整的 10 位数字，保留开头的 0。"],
  remoteRetry:["Check the code or use a new one from your computer.","请核对配对码，或使用电脑上的新配对码。"],
  remoteInstall:["Set up completion alerts","接收任务完成通知"],
  remoteIOS:["On iOS 16.4 or newer, open this page in Safari, tap Share → Add to Home Screen, then open the icon before pairing.","使用 iOS 16.4 或更高版本。先在 Safari 轻点「分享」→「添加到主屏幕」，从图标打开后再配对。"],
  remoteAndroid:["Open this page in Chrome. After pairing, enable alerts and allow notifications.","用 Chrome 打开这个页面。配对后开启提醒，允许浏览器发送通知。"],
  remoteAlerts:["Task completion alerts","任务完成提醒"],
  remoteShortAlerts:["Alerts","提醒"],
  remoteEnable:["Enable","开启"],
  remoteDisable:["Turn off","关闭"],
  remoteTest:["Test","测试"],
  remoteTestSent:["Test sent. Check this device’s notifications.","已发送测试，请查看这台设备的通知。"],
  remoteEnabled:["Alerts on. Send a test to check delivery.","提醒已开启。点「测试」检查是否收到通知。"],
  remoteDisabled:["Alerts off for this device.","这台设备的提醒已关闭。"],
  remoteUnsupported:["Use HTTPS and a browser with Web Push support.","请通过 HTTPS 访问，并使用支持网页推送的浏览器。"],
  remoteApp:["For iPhone alerts, add this page to the Home Screen in Safari and open the icon.","iPhone 需先在 Safari 将本页添加到主屏幕，再从图标打开才能接收通知。"],
  remoteBlocked:["Allow notifications for this app or site in your device settings.","请在系统或浏览器设置中允许这个应用或网站发送通知。"],
  remotePushError:["Could not update alerts. Check the connection and try again.","提醒设置未更新，请检查网络连接后重试。"],
  remoteTestError:["Could not send the test. Check the connection and try again.","测试发送失败，请检查网络后重试。"],
  remoteRenew:["Alerts are no longer active. Enable them again, then send a test.","提醒订阅已失效。请重新开启，再点「测试」。"],
  remoteFilter:["Filter by","筛选"],
  remoteSend:["Send a handoff to","发送交接给"],
  remoteWorker:["Worker active","执行器在线"],
  remoteAssign:["Assign","指派"],
  remoteFollowup:["Hand off result","交接结果"],
  remoteReassign:["Reassign","改派"],
  remoteRecipient:["Agent name","接收任务的 Agent"],
  remoteAssignment:["Choose an agent or enter its name. Running the task requires a separate confirmation.","选择或输入 Agent 名称。交给执行器处理需要另行确认。"],
  remoteCancelQueued:["Reassigning cancels the queued run.","改派会取消原先排队的执行请求。"],
  remoteQueued:["Dispatched · Awaiting pickup","已派发 · 等待领取"],
  remoteConfirm:["Confirm dispatch","确认派发"],
  remoteCost:["This sends the title and listed file paths to the selected model. Model usage may incur fees.","任务标题和声明的文件路径将发给所选模型，可能产生费用。"],
  remoteScope:["The CLI runs in a temporary empty folder and returns text. It cannot edit the project or control an open IDE session.","执行程序在临时空目录中返回文字答复，无法修改项目或控制已打开的 IDE 会话。"],
  remoteOriginal:["The original handoff text will also be sent.","以下原始交接正文也会发送给模型。"],
  remoteEngine:["Destination","执行程序"],
  remotePreviewFailed:["Could not verify the task. Please refresh and try again.","未能核实要发送的内容，请刷新任务后重试。"],
  remoteOffline:["This worker is offline. Start it on the computer.","执行器不在线，请先在电脑上启动。"],
  remoteAssigned:["Assigned to ","已指派给 "]
});

function renderRemotePairing() {
  const panel=$("pair-notice");
  // Polling and language changes must leave the one-time code and focus intact.
  let form=$("pair-form");
  if (!form) {
    form=el("form");
    form.id="pair-form";
    const title=el("h1");
    const label=el("label");
    label.htmlFor="pair-code";
    const input=el("input");
    input.id="pair-code";
    input.inputMode="numeric";
    input.autocomplete="one-time-code";
    input.enterKeyHint="go";
    input.dir="ltr";
    input.placeholder="00000 00000";
    input.setAttribute("aria-describedby","pair-error");
    const error=el("div","blocker");
    error.id="pair-error";
    error.setAttribute("role","alert");
    error.hidden=true;
    const submit=el("button","primary");
    submit.id="pair-submit";
    submit.type="submit";
    const help=el("div","pair-guide");
    const ios=el("p");
    const android=el("p");
    help.append(el("strong"),ios,android);
    form.append(title,label,input,error,submit,help);
    if (needsHomeScreen()) form.insertBefore(help,label);
    panel.replaceChildren(form);
    input.oninput=()=>{
      error.hidden=true;
      input.removeAttribute("aria-invalid");
      const digits=input.value.normalize("NFKC").replace(/[\s-]/g,"");
      if (digits!==input.value) input.value=digits;
    };
    form.onsubmit=async event=>{
      event.preventDefault();
      if (submit.disabled) return;
      error.hidden=true;
      if (!/^\d{10}$/.test(input.value)) {
        error.textContent=t("remoteDigits");
        error.hidden=false;
        input.setAttribute("aria-invalid","true");
        input.focus();
        return;
      }
      input.readOnly=submit.disabled=true;
      submit.textContent=t("phonePending");
      try {
        await pairRemote(input.value);
        input.value="";
      } catch {
        error.textContent=t("remoteRetry");
        error.hidden=false;
        input.setAttribute("aria-invalid","true");
        input.select();
      } finally {
        input.readOnly=submit.disabled=false;
        submit.textContent=t("remoteSubmit");
      }
    };
  }
  form.querySelector("h1").textContent=t("remotePair");
  form.querySelector("label").textContent=t("remoteCode");
  $("pair-submit").textContent=t($("pair-submit").disabled?"phonePending":"remoteSubmit");
  form.querySelector("strong").textContent=t("remoteInstall");
  for (const [i,platform] of ["iPhone","Android"].entries()) {
    form.querySelectorAll("p")[i].replaceChildren(el("b","",platform),
      document.createTextNode(t(i?"remoteAndroid":"remoteIOS")));
  }
}

function needsHomeScreen() {
  const apple=/iPhone|iPad|iPod/.test(navigator.userAgent) ||
    (navigator.platform==="MacIntel" && navigator.maxTouchPoints>1);
  return apple && !navigator.standalone && !matchMedia("(display-mode: standalone)").matches;
}

function pushCapability() {
  if (needsHomeScreen()) {
    return "remoteApp";
  }
  if (!window.isSecureContext || !phone.pushKey || !navigator.serviceWorker ||
      !window.PushManager || !window.Notification) return "remoteUnsupported";
  if (Notification.permission==="denied" || (phone.subscribed && Notification.permission!=="granted")) {
    return "remoteBlocked";
  }
  return "";
}

let remotePush={};
function applicationKey() {
  const raw=phone.pushKey.replace(/-/g,"+").replace(/_/g,"/");
  return Uint8Array.from(atob(raw),c=>c.charCodeAt(0));
}

function matchesKey(subscription,key) {
  const previous=new Uint8Array(subscription.options?.applicationServerKey || []);
  return previous.length===key.length && previous.every((value,i)=>value===key[i]);
}

// A 304 can carry the answer. The local switch may have changed twice since
// that board snapshot, and a test can invalidate the server subscription.
function reconcilePush(receipt) {
  const state=remotePush;
  if (!phone.connected || state.busy || receipt!==state.receipt) return;
  const subscribed=board.phone.subscribed===true;
  // System permission can change while the app is in the background, even
  // when the server still has the same subscription and returns a 304.
  if (phone.subscribed===subscribed) return pushControls();
  if (phone.subscribed && !subscribed) {
    clearTimeout(state.timer);
    state.notice="remoteRenew";
    state.error=true;
    state.renew=true;
  } else if (subscribed) {
    // A different tab may already have restored delivery.
    state.notice="";
    state.error=false;
    state.renew=false;
    // Keep only a tab-local reference. Another tab may replace this endpoint
    // between a 410 and the user's next enable tap.
    if (!pushCapability()) preparePush().then(async registration=>{
      const sub=await registration?.pushManager.getSubscription();
      if (state===remotePush && !state.busy && phone.subscribed && state.receipt===receipt) {
        state.endpoint=sub && matchesKey(sub,applicationKey()) ? sub.endpoint : undefined;
      }
    }).catch(()=>{});
  }
  phone.subscribed=subscribed;
  pushControls();
}

function pushControls() {
  const toggle=$("push-toggle"), test=$("push-test"), status=$("push-status");
  if (!toggle || !phone.connected) return;
  const issue=pushCapability();
  toggle.title=t(remotePush.busy?"phonePending":phone.subscribed?"remoteDisable":"remoteEnable");
  toggle.setAttribute("aria-busy",String(!!remotePush.busy));
  toggle.setAttribute("aria-label",t("remoteAlerts"));
  toggle.setAttribute("aria-pressed",String(phone.subscribed));
  toggle.disabled=!!remotePush.busy || (!phone.subscribed && !!issue);
  test.textContent=t("remoteTest");
  test.hidden=!phone.subscribed;
  test.disabled=!!remotePush.busy || !!issue;
  const message=issue || remotePush.notice;
  status.hidden=!message;
  status.classList.toggle("blocker", !!remotePush.error);
  status.textContent=message?t(message):"";
}

function preparePush() {
  if (!remotePush.registration) {
    // Pre-register so the permission prompt can follow the button tap immediately.
    remotePush.registration=navigator.serviceWorker.register("/sw.js")
      .then(()=>navigator.serviceWorker.ready).catch(()=>null);
  }
  return remotePush.registration;
}

async function verifyPushScope() {
  // A sleeping tab may wake after another workspace has paired on this URL.
  // Validate the current page before removing a subscription with a different key.
  const headers=localHeaders();
  if (phone.tag) headers["If-None-Match"]=phone.tag;
  const response=await fetch("/api/board",{
    cache:"no-store",headers,credentials:"same-origin",redirect:"error",signal:AbortSignal.timeout(9000)
  });
  if (response.status===412) changedService();
  if (response.status===401) lockPhone();
  if (!response.ok && response.status!==304) throw Error();
}

async function changePush(test) {
  const state=remotePush;
  if (state.busy || !phone.connected) return;
  clearTimeout(state.timer);
  state.busy=true;
  state.notice="";
  state.error=false;
  pushControls();
  try {
    if (test) {
      await sendRemote("/api/push/test",{});
      state.notice="remoteTestSent";
    } else if (phone.subscribed) {
      await sendRemote("/api/push/unsubscribe",{});
      if (state!==remotePush) return;
      phone.subscribed=false;
      state.notice="remoteDisabled";
      // Server removal is authoritative even if the device has cleared permission.
      try {
        const registration=await navigator.serviceWorker.getRegistration("/");
        const existing=await registration?.pushManager.getSubscription();
        if (state===remotePush && existing && existing.endpoint===state.endpoint &&
            matchesKey(existing,applicationKey())) {
          await existing.unsubscribe();
        }
      } catch {}
    } else {
      const permission=Notification.permission==="granted"?"granted":await Notification.requestPermission();
      if (permission!=="granted") {
        state.notice="remoteBlocked";
        return;
      }
      if (state!==remotePush) return;
      const registration=await Promise.race([
        preparePush(),new Promise(resolve=>setTimeout(()=>resolve(null),10000))
      ]);
      if (!registration) throw Error();
      const key=applicationKey();
      let subscription=await registration.pushManager.getSubscription();
      if (state!==remotePush) return;
      // Replace an expired browser endpoint only on an explicit enable tap.
      // A restarted server may also have generated a new VAPID key.
      if (subscription) {
        if (!matchesKey(subscription,key)) {
          await verifyPushScope();
          if (state!==remotePush) return;
          // Another tab may have refreshed the endpoint during the scope check.
          subscription=await registration.pushManager.getSubscription();
        }
        if (state!==remotePush) return;
        if (subscription && (!matchesKey(subscription,key) ||
            (state.renew && subscription.endpoint===state.endpoint) ||
            (subscription.expirationTime!=null && subscription.expirationTime<=Date.now()))) {
          await subscription.unsubscribe();
          subscription=null;
        }
      }
      if (state!==remotePush) return;
      subscription??=await registration.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:key});
      if (state!==remotePush) return;
      await sendRemote("/api/push/subscribe",{subscription:subscription.toJSON(),lang});
      if (state!==remotePush) return;
      state.endpoint=subscription.endpoint;
      phone.subscribed=true;
      state.renew=false;
      state.notice="remoteEnabled";
    }
  } catch {
    state.notice=pushCapability() || (test?"remoteTestError":"remotePushError");
    state.error=true;
    state.registration=null;
  } finally {
    state.busy=false;
    if (state===remotePush) {
      // Disregard subscription data from polls that started before this change.
      state.receipt=Symbol();
      pushControls();
      if (state.error) refresh();
      if (!state.error) state.timer=setTimeout(()=>{
        state.notice="";
        pushControls();
      },8000);
    }
  }
}

function agentList() {
  return (board?.agents || []).filter(agent=>typeof agent.name==="string" && agent.name);
}

function markRemoteAgent() {
  for (const button of document.querySelectorAll("[data-filter-agent]")) {
    button.setAttribute("aria-pressed",String(button.dataset.filterAgent===$("agent").value));
  }
}

function remoteAgentCard(agent) {
  const card=el("div","remote-agent");
  const name=agent.name;
  const filter=makeButton("","agent-filter",()=>{
    $("agent").value=$("agent").value===name?"":name;
    resetLimits();
    markRemoteAgent();
  });
  filter.dataset.filterAgent=name;
  filter.setAttribute("aria-label",t("remoteFilter")+" "+name);
  const title=el("span","row");
  title.append(el("bdi","",name));
  if (agent.worker) {
    const live=el("small","online",t("remoteWorker"));
    live.title=t("remoteWorker");
    live.setAttribute("aria-label",t("remoteWorker"));
    title.append(live);
    filter.setAttribute("aria-label",filter.getAttribute("aria-label")+" · "+t("remoteWorker"));
  }
  const metrics=el("small","row agent-counts");
  for (const key of ["open","claimed","done"]) {
    const count=el("span","row",agent[key]);
    count.title=t(key)+" "+agent[key];
    count.dataset.status=key;
    count.prepend(icon(key),el("span","metric-label",t(key)));
    metrics.append(count);
  }
  filter.setAttribute("aria-label",filter.getAttribute("aria-label")+" · "+Array.from(metrics.children,n=>n.title).join(" · "));
  if (agent.last_at) filter.title=timestamp(agent.last_at).title;
  filter.append(title,metrics);
  card.append(filter);
  if (phone.edit) {
    const send=makeButton("","agent-send",()=>{
      openPhoneDialog("handoff");
      if ($("phone-to")) $("phone-to").value=name;
    });
    send.dataset.sendAgent=name;
    send.setAttribute("aria-label",t("remoteSend")+" "+name);
    send.title=t("remoteSend")+" "+name;
    send.append(icon("send"),el("span","",t("handoff")));
    card.append(send);
  }
  return card;
}

function renderRemoteUI() {
  if (!phone.connected) return;
  const panel=$("remote-tools");
  if (!$("push-toggle")) {
    const line=el("div","row push-row");
    const heading=el("strong");
    heading.id="push-title";
    const toggle=makeButton("","",()=>changePush(false));
    toggle.id="push-toggle";
    const test=makeButton("","link",()=>changePush(true));
    test.id="push-test";
    const status=el("p","small");
    status.id="push-status";
    status.setAttribute("role","status");
    line.append(icon("bell"),heading,test,toggle);
    const alerts=el("div","remote-alerts");
    alerts.append(line,status);
    const agents=el("div");
    agents.id="remote-agents";
    panel.append(alerts,agents);
    $("agent").addEventListener("change",markRemoteAgent);
    $("clear").addEventListener("click",markRemoteAgent);
    if (!pushCapability()) preparePush();
  }
  $("push-title").replaceChildren(el("span","full-alert",t("remoteAlerts")),el("span","short-alert",t("remoteShortAlerts")));
  pushControls();
  const agents=$("remote-agents");
  const list=agentList();
  const names=new Set(Array.from($("agent").options,o=>o.value));
  for (const {name} of list) {
    if (!names.has(name)) $("agent").add(new Option(name,name));
  }
  const stamp=JSON.stringify([lang,phone.edit,list]);
  if (remotePush.lastAgents!==stamp) {
    const position=agents.scrollLeft;
    agents.replaceChildren(...list.map(remoteAgentCard));
    agents.scrollLeft=position;
    remotePush.lastAgents=stamp;
  }
  markRemoteAgent();
}

function followUp(task) {
  if (!phone.connected || !phone.edit || $("phone-dialog")) return;
  openPhoneDialog("handoff");
  // An editable draft only. Do not copy the original private handoff or paths.
  const source=(zh()?"任务 #":"Task #")+task.id+" · "+task.owner;
  $("phone-body").value=source+"\n"+task.title+"\n\n"+task.summary;
  $("phone-task").value=(zh()?"复核任务 #":"Review the result of task #")+task.id+(zh()?" 的结果":"");
  $("phone-to").focus();
}

function remoteTaskAction(item,task) {
  if (!phone.connected || !phone.edit) return;
  if (task.status==="done") {
    const next=makeButton(t("remoteFollowup"),"",()=>followUp(task));
    next.dataset.action="followup";
    next.dataset.taskId=task.id;
    next.setAttribute("aria-label",t("remoteFollowup")+" #"+task.id);
    const actions=el("div","row phone-actions");
    actions.append(next);
    item.append(actions);
    return;
  }
  if (task.status!=="open") return;
  const label=t(task.to_agent?"remoteReassign":"remoteAssign");
  const button=makeButton(label,"",()=>openAssignment(task,label));
  button.dataset.taskId=task.id;
  button.dataset.action="assign";
  button.setAttribute("aria-label",label+" #"+task.id);
  const bar=item.querySelector(".phone-actions") || el("div","row phone-actions");
  bar.append(button);
  if (!bar.parentNode) item.append(bar);
  if (task.dispatched) {
    item.append(el("small","pill progress remote-queued",t("remoteQueued")));
  } else if (task.to_agent && agentList().some(a=>a.name===task.to_agent && a.worker)) {
    const runLabel=zh()?"交给 "+task.to_agent+" 执行":"Run with "+task.to_agent;
    const run=makeButton(runLabel,"primary",()=>openDispatch(task,runLabel));
    run.dataset.action="dispatch";
    run.dataset.taskId=task.id;
    bar.append(run);
  }
}

async function openDispatch(task,label) {
  if (!phone.connected || !phone.edit || $("dispatch-dialog")) return;
  const dialog=el("dialog");
  dialog.id="dispatch-dialog";
  const title=el("h2","",label+" #"+task.id);
  title.id="dispatch-title";
  dialog.setAttribute("aria-labelledby",title.id);
  const provider=el("div","pill progress");
  provider.id="dispatch-engine";
  provider.hidden=true;
  const review=el("div","dispatch-review",t("phonePending"));
  const request={task_id:task.id,revision:task.revision};
  const cancel=makeButton(t("phoneCancel"),"",()=>dialog.close());
  cancel.id="dispatch-cancel";
  const submit=el("button","primary",t("remoteConfirm"));
  submit.id="dispatch-submit";
  submit.disabled=true;
  const row=el("div","row");
  row.append(cancel,submit);
  const error=el("div","blocker");
  error.id="dispatch-error";
  error.setAttribute("role","alert");
  error.hidden=true;
  const cost=el("p","",t("remoteCost")), scope=el("small","",t("remoteScope"));
  dialog.append(title,provider,cost,review,scope,error,row);
  $("remote-tools").append(dialog);
  dialog.oncancel=event=>{ if (cancel.disabled) event.preventDefault(); };
  dialog.onclose=()=>dialog.remove();
  dialog.showModal();
  cancel.focus({preventScroll:true});
  // Confirm exactly the title, path references and optional handoff the CLI will see.
  try {
    const {task:current,note,engine,model,model_id,handoff_digest}=await sendRemote("/api/preview",request);
    if (!dialog.open || !phone.connected) return;
    const engines={codex:"Codex CLI",claude:"Claude Code",dsh:"DeepSeek Harness",deepseek:"DeepSeek API",
      api:zh()?"自定义 API":"Custom API",ollama:"Ollama",stdio:"stdio"};
    if (!Object.hasOwn(engines,engine) || current.id!==task.id || current.revision!==task.revision ||
        current.to_agent!==task.to_agent || current.status!=="open" ||
        typeof current.title!=="string" || !Array.isArray(current.files) ||
        (note?.id??null)!==current.handoff_id ||
        (note && (typeof note.body!=="string" || note.agent!==current.created_by || note.kind!=="handoff"))) throw Error();
    if (note && current.created_by!=="phone") {
      if (!handoff_digest) throw Error();
      request.handoff_digest=handoff_digest;
    }
    provider.textContent=t("remoteEngine")+" · "+engines[engine]+" ("+engine+")";
    if(!["codex","claude"].includes(engine) || model || model_id){
      if(typeof model!=="string"||!model||typeof model_id!=="string"||!model_id)throw Error();
      provider.textContent=t("remoteEngine")+" · "+engines[engine]+" · "+model;
      request.model_id=model_id;
      if(engine!=="ollama"&&engine!=="stdio"){
        cost.textContent=zh()?"请核对接收下方内容的服务和模型。调用可能产生费用。":
          "Verify the provider and model that will receive the content below. Charges may apply.";
        scope.textContent=zh()?"只有电脑端能改变连接设置。":"Only the computer can change connection settings.";
      }
      if(engine==="stdio"){
        cost.textContent=zh()?"将以下内容发给电脑上配置的外部程序。它可能把内容发给第三方并产生费用。":
          "The external program configured on your computer will receive the material below. It may send data to other services and incur fees.";
        scope.textContent=zh()?"外部程序具有电脑用户的权限。仅在信任该程序时确认。":
          "The program runs with your computer account’s permissions. Confirm only if you trust it.";
      }
    }
    provider.hidden=false;
    request.engine=engine;
    review.replaceChildren(el("strong","",current.title));
    if (current.files.length) review.append(el("code","",current.files.join("\n")));
    if (note) review.append(el("small","",note.agent+" · "+t("remoteOriginal")),el("p","",note.body));
    submit.disabled=false;
  } catch {
    review.hidden=true;
    error.textContent=t("remotePreviewFailed");
    error.hidden=false;
    return;
  }
  submit.onclick=async()=>{
    if (submit.disabled || !phone.connected) return;
    cancel.disabled=submit.disabled=true;
    submit.textContent=t("phonePending");
    error.hidden=true;
    try {
      await phonePost("/api/dispatch",request);
      dialog.close();
      remoteFeedback(t("remoteQueued"));
    } catch (reason) {
      cancel.disabled=submit.disabled=false;
      submit.textContent=t("remoteConfirm");
      error.textContent=reason.message.startsWith("Worker is offline")?t("remoteOffline"):phoneError(reason.message);
      error.hidden=false;
    }
  };
}

function remoteFeedback(message) {
  if (!phone.connected) return;
  const feedback=$("phone-feedback");
  feedback.textContent=message;
  clearTimeout(phoneNoticeTimer);
  phoneNoticeTimer=setTimeout(()=>{feedback.textContent="";},4000);
}

function openAssignment(task,label) {
  if (!phone.connected || !phone.edit || $("assign-dialog")) return;
  const dialog=el("dialog");
  dialog.id="assign-dialog";
  const title=el("h2","",label+" #"+task.id);
  title.id="assign-title";
  dialog.setAttribute("aria-labelledby",title.id);
  const form=el("form");
  const caption=el("label","",t("remoteRecipient"));
  caption.htmlFor="assign-to";
  const input=el("input");
  input.id=caption.htmlFor;
  input.autocapitalize="off";
  input.spellcheck=false;
  input.autocomplete="off";
  input.maxLength=64;
  input.required=true;
  input.pattern=".*\\S.*";
  input.placeholder=task.to_agent || "codex";
  const known=el("datalist");
  known.id="assign-agents";
  for (const agent of agentList()) known.append(new Option(agent.name,agent.name));
  input.setAttribute("list",known.id);
  const submit=el("button","primary",label);
  submit.id="assign-submit";
  submit.type="submit";
  const cancel=makeButton(t("phoneCancel"),"",()=>dialog.close());
  cancel.type="button";
  cancel.id="assign-cancel";
  const row=el("div","row");
  row.append(cancel,submit);
  const error=el("div","blocker");
  error.id="assign-error";
  error.setAttribute("role","alert");
  error.hidden=true;
  form.append(title,el("p","",task.title),caption,input,known,el("small","",t("remoteAssignment")));
  if (task.dispatched) form.append(el("p","decision",t("remoteCancelQueued")));
  form.append(error,row);
  dialog.append(form);
  $("remote-tools").append(dialog);
  dialog.oncancel=event=>{ if (cancel.disabled) event.preventDefault(); };
  dialog.onclose=()=>dialog.remove();
  form.onsubmit=async event=>{
    event.preventDefault();
    if (submit.disabled || !phone.connected || !input.value.trim()) return;
    cancel.disabled=submit.disabled=input.readOnly=true;
    submit.textContent=t("phonePending");
    error.hidden=true;
    const name=input.value.trim();
    try {
      await phonePost("/api/assign",{task_id:task.id,revision:task.revision,to_agent:name});
      dialog.close();
      remoteFeedback(t("remoteAssigned")+name);
    } catch (reason) {
      cancel.disabled=submit.disabled=input.readOnly=false;
      submit.textContent=label;
      error.textContent=phoneError(reason.message);
      error.hidden=false;
    }
  };
  dialog.showModal();
}

function cleanupRemoteUI() {
  clearTimeout(remotePush.timer);
  remotePush={};
  phone.pushKey="";
  phone.subscribed=false;
  $("result-dialog")?.close();
  $("assign-dialog")?.close();
  $("dispatch-dialog")?.close();
  $("remote-tools").replaceChildren();
  $("pair-notice").replaceChildren();
}
