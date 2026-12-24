"use strict";
// No fetch interception or journal caching. Only display verified, minimal push events.
self.addEventListener("install",event=>event.waitUntil(self.skipWaiting()));
self.addEventListener("activate",event=>event.waitUntil(self.clients.claim()));
const validId=value=>Number.isSafeInteger(value) && value>0;
const validScope=value=>typeof value==="string" && /^[a-f0-9]{32}$/.test(value);
self.addEventListener("push",event=>{
  let probe=null,insight=false,task=null, todo=null, watch=null, scope=null, zh=false;
  try {
    const data=event.data.json();
    if (validScope(data.scope)) scope=data.scope;
    if(scope && data.insight===true) insight=true;
    else if (validId(data.todo_id)) todo=data.todo_id;
    else if (validId(data.task_id)) task=data.task_id;
    else if (scope && validId(data.watch_id)) watch=data.watch_id;
    if(scope && validScope(data.probe) && data.tag==="contextdock-test")probe=data.probe;
    zh=/[\u4e00-\u9fff]/.test(String(data.body));
  } catch {}
  let body=zh ? "测试通知已送达。" : "Test notification received.";
  let tag="contextdock-test";
  if(insight) {
    body=zh ? "有一处变化值得确认。" : "One change to review.";
    tag="contextdock-insight";
  } else if (todo) {
    body=zh ? "待办提醒，点按查看。" : "A reminder is due. Tap to view it.";
    tag="contextdock-todo-"+todo;
  } else if (task) {
    body=zh ? "任务 #"+task+" 已完成，点按查看结果。" : "Task #"+task+" is complete. Tap to see the result.";
    tag="contextdock-task-"+task;
  } else if (watch) {
    body=zh ? "你关注的事有待确认，点按查看。" : "A watch needs your attention. Tap to review.";
    tag="contextdock-watch-"+watch;
  }
  if (scope && (task||todo||watch||insight)) tag+="-"+scope;
  event.waitUntil((async()=>{
    await self.registration.showNotification("ContextDock",{
      body,icon:"/frost-192.png",badge:"/frost-badge.png",tag,
      data:insight ? {insight:1,scope} : todo ? {todo,scope} : watch ? {watch,scope} : {task,scope}
    });
    if(probe){
      // The browser accepted showNotification. This cannot attest to an OS lock screen.
      try{
        await fetch("/api/push/receipt",{method:"POST",credentials:"same-origin",
          redirect:"error",cache:"no-store",headers:{"Content-Type":"application/json","X-ContextDock-Scope":scope},
          body:JSON.stringify({probe})});
      }catch{}
    }
  })());
});
self.addEventListener("notificationclick",event=>{
  event.notification.close();
  const {task,todo,watch,insight,scope}=event.notification.data || {};
  const url=new URL("/",self.location.origin);
  const target=validId(todo) ? {todo} : validId(task) ? {task} :
    validId(watch) && validScope(scope) ? {watch} : insight===1 && validScope(scope) ? {insight:1} : null;
  if (target && validScope(scope)) target.scope=scope;
  if (target) url.hash=new URLSearchParams(target).toString();
  event.waitUntil((async()=>{
    // Only a controlled app page can accept the worker's scoped message.
    // A mobile browser can discard a background tab after matchAll().
    let tabs=[];
    try { tabs=await self.clients.matchAll({type:"window"}); } catch {}
    for (const tab of tabs) {
      try {
        const page=new URL(tab.url);
        if (page.origin!==url.origin || !["/","/board"].includes(page.pathname)) continue;
        await tab.focus();
        if (target) tab.postMessage(target);
        return;
      } catch {} // Try the next live tab before opening the original deep link.
    }
    return self.clients.openWindow(url.href);
  })());
});
