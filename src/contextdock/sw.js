"use strict";
// No fetch interception or journal caching. Only display verified, minimal push events.
self.addEventListener("install",event=>event.waitUntil(self.skipWaiting()));
self.addEventListener("activate",event=>event.waitUntil(self.clients.claim()));
self.addEventListener("push",event=>{
  let task=null, zh=false;
  try {
    const data=event.data.json();
    if (Number.isSafeInteger(data.task_id) && data.task_id>0) task=data.task_id;
    zh=/[\u4e00-\u9fff]/.test(String(data.body));
  } catch {}
  const body=task
    ? (zh ? "任务 #"+task+" 已完成，点按查看结果。" : "Task #"+task+" is complete. Tap to see the result.")
    : (zh ? "测试通知已送达。" : "Test notification received.");
  event.waitUntil(self.registration.showNotification("ContextDock",{
    body,icon:"/icon-192.png",tag:task?"contextdock-task-"+task:"contextdock-test",data:{task}
  }));
});
self.addEventListener("notificationclick",event=>{
  event.notification.close();
  const task=event.notification.data?.task;
  const url=new URL("/",self.location.origin);
  if (Number.isSafeInteger(task) && task>0) url.hash="task="+task;
  event.waitUntil((async()=>{
    const tabs=await self.clients.matchAll({type:"window",includeUncontrolled:true});
    const tab=tabs.find(c=>new URL(c.url).origin===url.origin);
    if (!tab) return self.clients.openWindow(url.href);
    await tab.focus();
    if (task) tab.postMessage({task});
  })());
});
