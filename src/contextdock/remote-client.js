// A Secure HttpOnly cookie authenticates this browser. No token is exposed to JS.
const signedOut="contextdock.remote.signedOut";
let requestedTask=Number(new URLSearchParams(location.hash.slice(1)).get("task"));
if (location.hash) history.replaceState(null,"",location.pathname);

async function sendRemote(path,data) {
  const controller=new AbortController();
  const timer=setTimeout(()=>controller.abort(),15000);
  try {
    const response=await fetch(path,{
      method:"POST", credentials:"same-origin", redirect:"error", cache:"no-store",
      headers:{"Content-Type":"application/json"}, body:JSON.stringify(data),
      signal:controller.signal,keepalive:path==="/api/disconnect"
    });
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
  $("refresh").hidden=true;
  $("sync").textContent=zh()?"未配对":"Not paired";
  $("sync").className="small";
  renderRemotePairing();
}

async function startRemote() {
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.addEventListener("message",event=>{
      if (event.source!==navigator.serviceWorker.controller) return;
      requestedTask=event.data?.task;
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
