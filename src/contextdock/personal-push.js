// The dashboard and assistant share the origin's worker and Web Push subscription.
const renderAlerts=(()=>{
  const label=(cn,en)=>zh()?cn:en;
  let session;

  function unavailable(phone) {
    const apple=/iPhone|iPad|iPod/.test(navigator.userAgent) ||
      (navigator.platform==="MacIntel" && navigator.maxTouchPoints>1);
    if (apple && !navigator.standalone && !matchMedia("(display-mode: standalone)").matches) {
      return label("iOS 16.4 及以上，请在 Safari 轻点「分享」→「添加到主屏幕」，从图标打开并配对。",
        "On iOS 16.4 or newer, use Share → Add to Home Screen in Safari. Open the icon and pair there.");
    }
    if (!isSecureContext || !phone.push_key || !navigator.serviceWorker || !window.PushManager || !window.Notification) {
      return label("请使用支持网页推送的浏览器和安全连接。","Use a secure connection and a browser with Web Push.");
    }
    if (Notification.permission==="denied" || (phone.subscribed && Notification.permission!=="granted")) {
      return label("请在系统或浏览器设置中允许此应用发送通知。","Allow notifications for this app in system or browser settings.");
    }
    return "";
  }

  function draw() {
    const button=$("alerts"), test=$("alert-test"), hint=$("alert-hint");
    const phone=session?.phone, on=!!phone?.subscribed;
    const issue=phone?unavailable(phone):"";
    button.hidden=hint.hidden=!phone;
    button.textContent=session?.busy?label("处理中…","Working…"):
      on?label("关闭通知","Turn off alerts"):label("开启通知","Enable alerts");
    button.setAttribute("aria-pressed",String(on));
    // Permission may have been revoked. Keep server-side removal available.
    button.disabled=!phone || !!session.busy || (!on && !!issue);
    test.hidden=!on;
    test.disabled=!on || !!session.busy || !!issue;
    test.textContent=label("发送测试","Send test");
    if (!phone) {
      hint.textContent="";
      return;
    }
    const purpose=phone.read_only?label("任务完成时通知我。","Get notified when tasks finish. "):
      label("接收任务完成通知、待办和持续关注提醒。","Get task completion alerts, reminders and watch notifications. ");
    const scope=phone.local?
      label("仅限这台电脑的浏览器，服务重启后请重新开启。","Only in this computer’s browser. Enable again after restarting the service."):
      label("请保持电脑在线。","Keep your computer online.");
    const delivery={
      accepted:label("推送服务已接收，正在等待浏览器回执。","Push accepted. Waiting for the browser."),
      browser:label("浏览器已确认显示请求。锁屏可见性取决于系统设置。","Browser confirmed the display request. Check OS settings for lock-screen visibility."),
      unconfirmed:label("未收到浏览器回执，请检查联网、配对和通知设置。","No receipt. Check connection, pairing and notification settings.")
    };
    hint.textContent=issue || (on&&delivery[phone.test_delivery]) || (session.expired?
      label("通知订阅已失效，请重新开启。","Your subscription expired. Enable alerts again."):purpose+scope);
  }

  function prepare(state) {
    // Start the worker early so the permission prompt can follow the tap directly.
    state.ready??=Promise.resolve().then(()=>navigator.serviceWorker.register("/sw.js"))
      .then(()=>navigator.serviceWorker.ready).catch(()=>null);
    return state.ready;
  }

  async function subscribe(state) {
    const permission=Notification.permission==="granted"?"granted":await Notification.requestPermission();
    if (session!==state) return;
    if (permission!=="granted") {
      toast(label("未获通知权限，提醒未开启。","Alerts need notification permission."));
      return;
    }
    const worker=await Promise.race([prepare(state),new Promise(resolve=>setTimeout(()=>resolve(null),10000))]);
    if (session!==state) return;
    if (!worker) throw Error();
    const encoded=state.phone.push_key.replace(/-/g,"+").replace(/_/g,"/");
    const key=Uint8Array.from(atob(encoded),c=>c.charCodeAt(0));
    let sub=await worker.pushManager.getSubscription();
    if (session!==state) return;
    if (sub) {
      const old=new Uint8Array(sub.options?.applicationServerKey || []);
      // The server can rotate its VAPID key while this browser keeps an old endpoint.
      if (state.expired || (sub.expirationTime!=null && sub.expirationTime<=Date.now()) ||
          old.length!==key.length || !old.every((byte,i)=>byte===key[i])) {
        await sub.unsubscribe();
        sub=null;
      }
    }
    if (session!==state) return;
    sub??=await worker.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:key});
    if (session!==state) return;
    await post("/api/push/subscribe",{subscription:sub.toJSON(),lang:zh()?"zh":"en"});
    if (session!==state) return;
    state.phone.subscribed=true;
    state.expired=false;
    toast(label("通知已开启，请发送测试确认。","Alerts enabled. Send a test to check delivery."));
  }

  async function change(test) {
    const state=session;
    if (!state || state.busy) return;
    state.busy=true;
    draw();
    try {
      if (test) {
        await post("/api/push/test",state.phone.local?{}:{receipt:true});
        if (session===state) toast(label("测试已发出，请查看通知。","Test sent. Check your notifications."));
      } else if (state.phone.subscribed) {
        await post("/api/push/unsubscribe",{});
        if (session!==state) return;
        state.phone.subscribed=false;
        toast(label("此设备的通知已关闭。","Alerts turned off on this device."));
        try {
          const worker=await navigator.serviceWorker.getRegistration("/");
          const sub=await worker?.pushManager.getSubscription();
          if (session===state) await sub?.unsubscribe();
        } catch {} // The server already removed this device, even if permission was revoked.
      } else {
        await subscribe(state);
      }
    } catch {
      state.ready=null;
      if (session===state) toast(test?
        label("测试失败，请检查网络和通知权限。","Test failed. Check your connection and permissions."):
        label("通知设置未更新，请检查连接后重试。","Could not update alerts. Check your connection and retry."));
    } finally {
      state.busy=false;
      if (session===state) {
        draw();
        // A failed test can mean the provider expired the endpoint.
        await refresh();
      }
    }
  }

  return function renderAlerts(phone) {
    if (!phone) {
      session=null;
    } else if (!session || session.phone.push_key!==phone.push_key) {
      session={phone};
      if (!unavailable(phone)) prepare(session);
    } else {
      if (phone.subscribed) session.expired=false;
      else if (session.phone.subscribed) session.expired=true;
      session.phone=phone;
    }
    $("alerts").onclick=()=>change(false);
    $("alert-test").onclick=()=>change(true);
    draw();
  };
})();
