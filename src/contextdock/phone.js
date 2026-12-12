// Mobile controls are separate from the lists replaced by the board's polling loop.
Object.assign(messages,{
  phoneEdit:["Can edit","可编辑"],
  phoneRead:["Read only","只读"],
  phoneUntil:["Expires ","到期 "],
  phoneCancel:["Cancel","取消"],
  phoneRequired:["Enter a message before submitting.","请填写内容。"],
  phoneDisconnect:["Disconnect","断开"],
  phoneLeave:["Disconnect this phone?","断开这台手机？"],
  phoneReturn:["Reconnect with a new code from your computer. Your saved work stays on the computer.","重新连接需要电脑生成新的二维码。已保存的内容会保留在电脑上。"],
  phoneHandoff:["New handoff","发交接"],
  phoneShare:["Everyone in this project can read the handoff. Leave out secrets and private conversations.","项目成员都能看到交接。请勿填写密钥或私人对话。"],
  phoneBody:["Progress and next steps","进展和下一步"],
  phoneTo:["Send to an agent (optional)","接收方（选填）"],
  phoneTask:["Follow-up task title (optional)","后续任务标题（选填）"],
  phoneFiles:["Related paths, one per line (optional)","相关文件，每行一个相对路径（选填）"],
  phoneSummary:["Result and checks","结果和验证情况"],
  phoneSend:["Send handoff","发送交接"],
  phonePending:["Working…","处理中…"],
  phoneSent:["Handoff sent","交接已发送"],
  phoneClaim:["Claim task","领取任务"],
  phoneFinish:["Finish task","完成任务"],
  phoneRelease:["Release task","释放任务"],
  phoneClaimHint:["You will claim this task as phone. Other agents will see it as in progress.","你将以 phone 的身份领取这项任务，其他 Agent 会看到它正在进行。"],
  phoneReleaseHint:["Other agents will be able to claim this task again.","释放后，其他 Agent 可以重新领取这项任务。"],
  phoneDoneHint:["Your summary will appear in the project journal.","完成后，结果会写入项目记录。"],
  phoneSuccessClaim:["Task claimed","已领取任务"],
  phoneSuccessFinish:["Task completed","已完成任务"],
  phoneSuccessRelease:["Task released","已释放任务"]
});

let phoneNoticeTimer;
function renderPhoneTools() {
  const panel=$("mobile-tools");
  $("phone-handoff")?.remove();
  $("copy").classList.toggle("primary",!phone.edit);
  if (!phone.connected) {
    $("task-shortcuts").replaceChildren();
    clearTimeout(phoneNoticeTimer);
    $("phone-dialog")?.close();
    $("phone-dialog")?.remove();
    panel.replaceChildren();
    return;
  }
  const expiry=new Date(phone.expiresAt);
  const mode=el("div","row phone-mode");
  const info=el("div");
  const time=el("small","",t("phoneUntil")+timestamp(phone.expiresAt).textContent);
  time.title=expiry.toLocaleString(locale());
  info.append(el("strong","",t(phone.edit?"phoneEdit":"phoneRead")),time);
  mode.append(info);
  const disconnect=makeButton("","icon",()=>openPhoneDialog("disconnect"));
  disconnect.setAttribute("aria-label",t("phoneDisconnect"));
  disconnect.title=t("phoneDisconnect");
  disconnect.append(icon("off"));
  disconnect.id="phone-disconnect";
  const strip=el("div","row");
  strip.id="phone-strip";
  strip.append(mode,disconnect);
  if (phone.edit) {
    const handoff=makeButton(t("phoneHandoff"),"primary",()=>openPhoneDialog("handoff"));
    handoff.id="phone-handoff";
    handoff.prepend(icon("send"));
    $("board-actions").append(handoff);
  }
  const feedback=$("phone-feedback") || el("div");
  feedback.id="phone-feedback";
  feedback.setAttribute("role","status");
  panel.replaceChildren(strip,feedback);
  const footer=document.querySelector('footer [data-i18n="footer"]');
  if (footer) footer.textContent=zh()
    ? (phone.edit?"手机协作":"手机只读")+" · 每 4 秒刷新"
    : (phone.edit?"Phone access":"Read-only phone access")+" · Refreshes every 4 seconds";
}

const phoneActions={
  handoff:["phoneHandoff","phoneShare","phoneSent"],
  claim:["phoneClaim","phoneClaimHint","phoneSuccessClaim"],
  release:["phoneRelease","phoneReleaseHint","phoneSuccessRelease"],
  finish:["phoneFinish","phoneDoneHint","phoneSuccessFinish"],
  disconnect:["phoneLeave","phoneReturn"]
};

function phoneTaskActions(item,task) {
  if (!phone.connected || !phone.edit) return;
  const actions=task.status==="open" ? ["claim"]
    : task.status==="claimed" && task.owner===phone.agent ? ["release","finish"] : [];
  if (!actions.length) return;
  const bar=el("div","row phone-actions");
  for (const action of actions) {
    const label=t(phoneActions[action][0]);
    const button=makeButton(label,action==="finish"?"primary":"",()=>openPhoneDialog(action,task));
    button.dataset.taskId=task.id;
    button.dataset.action=action;
    button.setAttribute("aria-label",label+" #"+task.id);
    bar.append(button);
  }
  item.append(bar);
}

function phoneError(message) {
  if (!zh()) return message;
  if (message.startsWith("Task changed.")) return "任务已更新。请关闭对话框，刷新后核对任务状态。";
  if (message.startsWith("Possible credential")) return "内容中可能包含密钥，请删除后重试。";
  if (message.startsWith("Use letters,")) return "接收方名称可用字母、数字、下划线、点、@ 和连字符。";
  if (message.startsWith("request_id has")) return "原交接已保存，请核对记录后重新发起交接。";
  if (message.includes("relative file") || message.startsWith("path exceeds")) {
    return "请填写项目相对路径，每行一个，每条最多 300 个字符，最多 20 条。";
  }
  const conflict=message.match(/^(.+) overlaps task #(\d+) claimed by (.+)\. Coordinate/);
  if (conflict) return `${conflict[1]} 正由 ${conflict[3]} 的任务 #${conflict[2]} 使用，请先协调。`;
  return message;
}

function openPhoneDialog(action,task) {
  if (!phone.connected || $("phone-dialog") || (!phone.edit && action!=="disconnect")) return;
  const [title,hint,success]=phoneActions[action];
  const dialog=el("dialog");
  dialog.id="phone-dialog";
  dialog.setAttribute("aria-labelledby","phone-title");
  dialog.setAttribute("aria-describedby","phone-hint");
  const form=el("form");
  form.autocomplete="off";
  const fields=el("div");
  fields.id="phone-fields";
  const heading=el("h2","",t(title)+(task?" #"+task.id:""));
  heading.id="phone-title";
  const help=el("p","",remoteMode && action==="disconnect"
    ? (zh()?"这台设备将停止接收提醒。再次连接需要新的配对码。":"This device will stop receiving alerts. Reconnecting requires a new pairing code.")
    : t(hint));
  help.id="phone-hint";
  fields.append(heading);
  if (task) fields.append(el("p","phone-target",task.title));
  fields.append(help);
  function field(key,label,maxLength,rows=0,required=false) {
    const control=el(rows?"textarea":"input");
    control.id="phone-"+key;
    control.required=required;
    if (maxLength) control.maxLength=maxLength;
    if (rows) control.rows=rows;
    const caption=el("label","",t(label));
    caption.htmlFor=control.id;
    fields.append(caption,control);
    return control;
  }
  let body,to,followup,files,summary,requestId;
  if (action==="handoff") {
    body=field("body","phoneBody",4000,4,true);
    to=field("to","phoneTo",64);
    to.autocapitalize="off";
    to.placeholder=zh()?"例如 codex":"e.g. codex";
    if (remoteMode) {
      const agents=el("datalist");
      agents.id="handoff-agents";
      for (const agent of agentList()) {
        if (agent.name!==phone.agent) agents.append(new Option(agent.name,agent.name));
      }
      fields.append(agents);
      to.setAttribute("list",agents.id);
    }
    followup=field("task","phoneTask",240);
    files=field("files","phoneFiles",0,2);
    files.autocapitalize="off";
    files.spellcheck=false;
    files.placeholder="src/main.py";
  } else if (action==="finish") {
    summary=field("summary","phoneSummary",1000,4,true);
  }
  const controls=el("div","phone-controls");
  const error=el("div","blocker");
  error.id="phone-error";
  error.setAttribute("role","alert");
  error.hidden=true;
  const buttons=el("div","row");
  const cancel=makeButton(t("phoneCancel"),"",()=>dialog.close());
  cancel.type="button";
  cancel.id="phone-cancel";
  const confirmText=t(action==="handoff"?"phoneSend":action==="disconnect"?"phoneDisconnect":title);
  const submit=el("button","primary",confirmText);
  submit.type="submit";
  submit.id="phone-submit";
  buttons.append(cancel,submit);
  controls.append(error,buttons);
  form.append(fields,controls);
  dialog.append(form);
  document.body.append(dialog);
  dialog.oncancel=event=>{ if (submit.disabled) event.preventDefault(); };
  dialog.onclose=()=>dialog.remove();
  // Mobile keyboards often use Enter to advance between optional fields.
  form.onkeydown=event=>{
    if (event.key==="Enter" && event.target.tagName==="INPUT" && !event.isComposing) {
      event.preventDefault();
      (event.target===to ? followup : files).focus();
    }
  };
  form.onsubmit=async event=>{
    event.preventDefault();
    if (submit.disabled || !phone.connected) return;
    error.hidden=true;
    const inputs=fields.querySelectorAll("input,textarea");
    try {
      const required=body || summary;
      if (required && !required.value.trim()) {
        required.focus();
        throw Error(t("phoneRequired"));
      }
      cancel.disabled=submit.disabled=true;
      submit.textContent=t("phonePending");
      for (const input of inputs) input.readOnly=true;
      if (action==="disconnect") {
        await disconnectPhone();
        dialog.close();
        return;
      }
      if (action==="handoff") {
        // Every retry of this draft uses the same key, even after a lost response.
        requestId ??= Array.from(crypto.getRandomValues(new Uint8Array(16)),
          n=>n.toString(16).padStart(2,"0")).join("");
        const payload={body:body.value.trim(),request_id:requestId};
        if (to.value.trim()) payload.to_agent=to.value.trim();
        if (followup.value.trim()) payload.task_title=followup.value.trim();
        if (files.value.trim()) payload.files=files.value.split(/\r?\n/).map(s=>s.trim()).filter(Boolean);
        await phonePost("/api/handoff",payload);
      } else {
        const payload={action,task_id:task.id,revision:task.revision};
        if (summary) payload.summary=summary.value.trim();
        await phonePost("/api/task",payload);
      }
      dialog.close();
      if (!phone.connected) return;
      const feedback=$("phone-feedback");
      feedback.textContent=t(success)+(task?" #"+task.id:"");
      clearTimeout(phoneNoticeTimer);
      phoneNoticeTimer=setTimeout(()=>{feedback.textContent="";},4000);
    } catch (reason) {
      cancel.disabled=submit.disabled=false;
      submit.textContent=confirmText;
      for (const input of inputs) input.readOnly=false;
      error.textContent=phoneError(reason.message);
      error.hidden=false;
      error.scrollIntoView({block:"nearest"});
    }
  };
  dialog.showModal();
}
