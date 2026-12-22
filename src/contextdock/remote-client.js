// HTTPS uses HttpOnly cookies. A local-only assistant shares a bearer in this tab.
const localPersonal=location.protocol==="http:" && location.pathname==="/board";
// Fixed for this document. Never adopt a new server's identity on a poll:
// its task numbers may match a dialog that the user already opened.
const serviceScope=document.documentElement.dataset.serviceScope;
let serviceChanged=false;
function localHeaders(){
  const fields={"X-ContextDock-Scope":serviceScope};
  if (localPersonal) {
    try {fields.Authorization="Bearer "+(sessionStorage.getItem("contextdock.personal")||"");} catch {}
  }
  return fields;
}
const signedOut="contextdock.remote.signedOut."+serviceScope;
const entry=new URLSearchParams(location.hash.slice(1));
let requestedTask=Number(entry.get("task")), requestedScope=entry.get("scope");
if (location.hash) history.replaceState(null,"",location.pathname);

function changedService(){
  serviceChanged=true;
  requestedTask=null;
  lockPhone();
}

function expiredAlert(){
  clearTimeout(copiedTimer);
  $("toast").textContent=zh()?"此通知属于此前的连接，无法在这里打开。":"This alert belongs to an earlier connection.";
  $("toast").hidden=false;
  copiedTimer=setTimeout(()=>$("toast").hidden=true,5000);
}

async function sendRemote(path,data) {
  const controller=new AbortController();
  const timer=setTimeout(()=>controller.abort(),15000);
  try {
    const response=await fetch(path,{
      method:"POST", credentials:"same-origin", redirect:"error", cache:"no-store",
      headers:{"Content-Type":"application/json",...localHeaders()}, body:JSON.stringify(data),
      signal:controller.signal,keepalive:path==="/api/disconnect"
    });
    if (response.status===412) changedService();
    if (response.status===401 && path!=="/api/pair") lockPhone();
    const result=await response.json();
    if (!response.ok) throw Error(result.error||String(response.status));
    return result;
  } finally {clearTimeout(timer);}
}

async function pairRemote(code) {
  await sendRemote("/api/pair",{code});
  try {localStorage.removeItem(signedOut);} catch {}
  phone.token="cookie";
  $("refresh").hidden=false;
  await refresh();
}

async function disconnectRemote() {
  revoking=true;
  try {localStorage.setItem(signedOut,"1");} catch {}
  lockPhone();
  try {
    await sendRemote("/api/disconnect",{});
    try {localStorage.removeItem(signedOut);} catch {}
    revokeUnconfirmed=false;
  } catch {revokeUnconfirmed=true;}
  finally {revoking=false; pairingNotice();}
}

function remotePairing() {
  if (serviceChanged) {
    const link=el("a","",zh()?"打开当前工作区":"Open current workspace");
    link.href="/";
    $("pair-notice").replaceChildren(
      el("h2","",zh()?"电脑服务已切换":"The computer service changed"),
      el("p","",zh()?"旧页面已停止同步。重新打开后请核对工作区。":"This tab stopped syncing. Reopen and check the workspace before continuing."),
      link
    );
    $("refresh").hidden=true;
    return;
  }
  if ($("personal-link")) {
    if (localPersonal) {try {sessionStorage.removeItem("contextdock.personal");} catch {}}
    const link=el("a","",zh()?"返回个人助理，重新配对":"Return to the assistant to pair");
    link.href="/";
    $("pair-notice").replaceChildren(link);
    $("sync").textContent=zh()?"未连接":"Disconnected";
    return;
  }
  $("refresh").hidden=true;
  $("sync").textContent=zh()?"未配对":"Not paired";
  $("sync").className="small";
  renderRemotePairing();
}

async function startRemote() {
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.addEventListener("message",event=>{
      if (event.source!==navigator.serviceWorker.controller) return;
      if (event.data?.scope!==serviceScope) return expiredAlert();
      if (event.data?.insight===1 && $("personal-link")) {
        location.assign("/#insight=1&scope="+serviceScope);
        return;
      }
      if (event.data?.todo && $("personal-link")) {
        location.assign("/#todo="+Number(event.data.todo)+"&scope="+serviceScope);
        return;
      }
      if (Number.isSafeInteger(event.data.watch) && event.data.watch>0 && $("personal-link")) {
        location.assign("/#watch="+event.data.watch+"&scope="+serviceScope);
        return;
      }
      requestedScope=event.data.scope;
      requestedTask=event.data.task;
      if (phone.connected) showResult();
    });
  }
  openingPhone=false;
  // A local sign-out while offline must not silently reopen the journal.
  let retry=false;
  try {retry=localStorage.getItem(signedOut)==="1";} catch {}
  if (retry) {
    try {await sendRemote("/api/disconnect",{});} catch {}
    lockPhone();
    return;
  }
  phone.token="cookie";
  await refresh();
}

async function showResult() {
  if (!Number.isSafeInteger(requestedTask) || requestedTask<=0 || !phone.connected) return;
  const id=requestedTask;
  requestedTask=null;
  if (requestedScope!==serviceScope) return expiredAlert();
  const message=el("div","result-body",t("phonePending"));
  $("result-dialog")?.remove();
  const dialog=el("dialog");
  dialog.id="result-dialog";
  const close=makeButton(t("close"),"",()=>dialog.close());
  const actions=el("div","row");
  actions.append(close);
  dialog.append(el("h2","",(zh()?"任务 #":"Task #")+id),message,actions);
  $("remote-tools").append(dialog);
  dialog.onclose=()=>dialog.remove();
  dialog.showModal();
  try {
    const data=await sendRemote("/api/result",{task_id:id});
    if (phone.connected && dialog.open) {
      message.replaceChildren(el("strong","",data.title),el("p","",data.summary));
      if (phone.edit && !$("phone-dialog")) {
        const next=makeButton(t("remoteFollowup"),"primary",()=>{
          dialog.close();
          followUp(data);
        });
        next.id="result-handoff";
        actions.append(next);
      }
    }
  } catch {
    message.textContent=zh()?"无法读取任务结果，请检查连接和配对。":"Check the connection and pairing to read the result.";
  }
}
