"use strict";

// Loaded before the stylesheets so the initial paint uses the right palette.
// Only a three-value preference is kept on this origin, never workspace data.
const Appearance=(()=>{
  const key="contextdock.appearance", root=document.documentElement;
  const scheme=matchMedia("(prefers-color-scheme: dark)");
  const modes=["system","light","dark"];
  let chosen="system",describe=null;
  const valid=value=>modes.includes(value)?value:"system";
  function restore(){
    try {chosen=valid(localStorage.getItem(key));} catch {}
    apply();
  }
  function apply(){
    const dark=chosen==="system"?scheme.matches:chosen==="dark";
    root.dataset.theme=dark?"dark":"light";
    const chrome=document.querySelector('meta[name="theme-color"]');
    if(chrome)chrome.content=dark?"#101923":"#fbfaf7";
    if(!describe)return;
    const toggle=document.getElementById("scene-toggle");
    const hint=dark?describe("切换到晨光","Switch to Dawn"):describe("切换到月夜","Switch to Moonlight");
    toggle.title=hint;
    toggle.setAttribute("aria-label",hint);
    for(const input of document.querySelectorAll('input[name="appearance"]')){
      input.checked=input.value===chosen;
    }
  }
  function choose(value){
    chosen=valid(value);
    apply();
    try {localStorage.setItem(key,chosen);} catch {}
  }
  scheme.addEventListener("change",()=>{if(chosen==="system")apply();});
  window.addEventListener("storage",event=>{
    if(event.key===key||event.key===null)restore();
  });
  window.addEventListener("pageshow",event=>{if(event.persisted)restore();});
  restore();
  function setup(translate){
    describe=translate;
    document.getElementById("scene-toggle").onclick=()=>choose(root.dataset.theme==="dark"?"light":"dark");
    document.getElementById("appearance").onchange=e=>choose(e.target.value);
    apply();
  }
  return {setup};
})();
