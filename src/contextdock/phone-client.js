// Embedded by opt-in phone servers. A code is exchanged once for a
// separate session credential. Neither value belongs in an HTTP URL.
const phone = {connected:false, edit:false, token:"", tag:"", expiresAt:null, agent:""};
const sessionKey="contextdock.phone";
let expiryTimer;
let openingPhone=true;
let revokeUnconfirmed=false;
let revoking=false;

function pairingNotice() {
  const panel=$("pair-notice");
  panel.hidden=phone.connected || openingPhone;
  document.querySelector("main").toggleAttribute("data-ready",phone.connected);
  if (!panel.hidden) {
    if (phone.token) {
      panel.replaceChildren(
        el("h2","",zh()?"正在重新连接电脑":"Reconnecting to your computer"),
        el("p","",remoteMode
          ? (zh()?"请检查手机网络、私网连接和电脑上的远程服务。":"Check mobile data, the private network and the remote service on your computer.")
          : (zh()?"请检查 Wi-Fi 和电脑上的共享命令。":"Check Wi-Fi and the sharing command on your computer."))
      );
      return;
    }
    if (revoking) {
      panel.replaceChildren(el("h2","",zh()?"正在断开…":"Disconnecting…"));
      return;
    }
    if (revokeUnconfirmed) {
      panel.replaceChildren(
        el("h2","",zh()?"本页已清除":"Cleared this tab"),
        el("p","",zh()?"电脑未确认断开。请在电脑上按 Ctrl+C 停止共享。"
          :"Your computer did not confirm disconnection. Press Ctrl+C on the computer to stop sharing.")
      );
      $("sync").textContent=zh()?"未连接":"Disconnected";
      $("refresh").hidden=true;
      return;
    }
    if (remoteMode) return remotePairing();
    panel.replaceChildren(
      el("h2","",zh()?"需要重新配对":"Pair this phone"),
      el("p","",zh()?"在电脑的项目目录重新运行以下命令，再用手机扫描新二维码。每个码只能使用一次。"
        :"Run this command again in the project on your computer, then scan the new code. Each code works once."),
      el("code","","contextdock phone")
    );
    $("sync").textContent=zh()?"未连接":"Disconnected";
    $("sync").className="small";
    $("refresh").hidden=true;
  }
}

function lockPhone() {
  clearTimeout(expiryTimer);
  openingPhone=false;
  try { sessionStorage.removeItem(sessionKey); } catch {}
  Object.assign(phone,{connected:false,token:"",tag:"",edit:false,expiresAt:null,agent:""});
  board=lastSnapshot=syncedAt=null;
  visible={tasks:[],notes:[]};
  claims.clear();
  expanded.clear();
  $("manual").close();
  $("manual").querySelector("textarea").value="";
  $("query").value="";
  $("agent").replaceChildren();
  $("project").textContent=t("project");
  $("project").removeAttribute("title");
  $("updated").textContent=$("meta").textContent=$("scope").textContent="";
  $("notes").replaceChildren();
  $("tasks").replaceChildren();
  $("toast").hidden=true;
  renderPhoneTools();
  if (remoteMode) cleanupRemoteUI();
  pairingNotice();
}

async function sendPhone(url, data, token) {
  const controller=new AbortController();
  const timer=setTimeout(()=>controller.abort(),12000);
  try {
    const response=await fetch(url,{
      method:"POST", cache:"no-store", credentials:"omit", redirect:"error",keepalive:url==="/api/disconnect",
      headers:{"Content-Type":"application/json","Authorization":"Bearer "+token},
      body:JSON.stringify(data), signal:controller.signal
    });
    if (response.status===401) {
      lockPhone();
      throw Error(zh()?"请重新配对。":"Please pair again.");
    }
    const result=await response.json();
    if (!response.ok) throw Error(result.error||String(response.status));
    return result;
  } catch (error) {
    if (error.name==="AbortError" || error instanceof TypeError) {
      throw Error(zh()?"未收到电脑确认。请检查连接和最新记录后重试。"
        :"No confirmation. Check the connection and latest records before retrying.");
    }
    throw error;
  } finally { clearTimeout(timer); }
}

async function phonePost(path,data) {
  if (!phone.connected || !phone.edit) throw Error(t("phoneRead"));
  const result=remoteMode ? await sendRemote(path,data) : await sendPhone(path,data,phone.token);
  await refresh();
  return result;
}

async function disconnectPhone() {
  if (remoteMode) return disconnectRemote();
  const token=phone.token;
  revoking=true;
  lockPhone();
  try {
    await sendPhone("/api/disconnect",{},token);
  } catch {
    revokeUnconfirmed=true;
  } finally {
    revoking=false;
    pairingNotice();
  }
}

function setPhoneSession(settings, serverDate) {
  phone.connected=true;
  phone.edit=settings.edit===true;
  phone.agent=settings.agent;
  phone.expiresAt=settings.expires_at;
  const left=Date.parse(phone.expiresAt)-(Date.parse(serverDate) || Date.now());
  clearTimeout(expiryTimer);
  expiryTimer=setTimeout(lockPhone,Math.max(0,left));
  pairingNotice();
  renderPhoneTools();
}

async function startPhone() {
  const code=new URLSearchParams(location.hash.slice(1)).get("pair");
  if (location.hash) history.replaceState(null,"",location.pathname);
  if (code) {
    try {
      const result=await sendPhone("/api/pair",{},code);
      phone.token=result.session;
      try { sessionStorage.setItem(sessionKey,phone.token); } catch {}
    } catch { lockPhone(); return; }
  } else {
    try { phone.token=sessionStorage.getItem(sessionKey)||""; } catch {}
  }
  openingPhone=false;
  if (!phone.token) { lockPhone(); return; }
  await refresh();
}
