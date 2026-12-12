"use strict";

// One native select drives both keyboard and touch controls. Hover only moves
// Dori. Changing tabs or a worker never submits a draft.
const Dock = (() => {
  const reduced = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
  const wide = matchMedia("(min-width: 801px)");
  const stage = document.getElementById("runway");
  const bird = document.getElementById("perch");
  const tray = document.getElementById("agent-dock");
  const nav = document.getElementById("nav");
  const marker = document.createElement("i");
  marker.id="nav-highlight";
  marker.setAttribute("aria-hidden","true");
  let home=null, key="", over=null, queued=0, lastPage=null, gesture=null;
  const ease="cubic-bezier(.2,.75,.25,1)";
  const bounce="cubic-bezier(.22,1.32,.36,1)";
  const moving=new WeakMap();
  function stop(node){
    moving.get(node)?.cancel();
    moving.delete(node);
  }
  function animate(node,steps,duration,easing=ease){
    stop(node);
    if(reduced()||!node.animate)return;
    const fx=node.animate(steps,{duration,easing});
    moving.set(node,fx);
    fx.onfinish=()=>{if(moving.get(node)===fx)moving.delete(node);};
  }
  function move(target,hop){
    if(!target||!target.offsetWidth)return;
    // Retarget from the presentation position if the next touch arrives mid-hop.
    const rect=bird.getBoundingClientRect(), frame=stage.getBoundingClientRect();
    const x=target.offsetLeft+target.offsetWidth/2-bird.offsetWidth/2;
    const dx=rect.left-frame.left-x, dy=rect.top-frame.top-bird.offsetTop;
    bird.style.transform="translateX("+x+"px)";
    stop(bird);
    if(!hop||reduced())return;
    const h=Math.min(32,Math.max(10,bird.offsetTop+1),12+Math.abs(dx)*.12);
    const tilt=dx<0?9:-9;
    animate(bird,[
      {transform:"translate("+(x+dx)+"px,"+dy+"px)"},
      {transform:"translate("+(x+dx*.5)+"px,-"+h+"px) rotate("+tilt+"deg)",offset:.44},
      {transform:"translate("+x+"px,2px) scale(1.09,.84)",offset:.78},
      {transform:"translate("+x+"px,-2px) scale(.99,1.04)",offset:.91},
      {transform:"translateX("+x+"px)"}
    ],Math.min(420,265+Math.abs(dx)*.44),"linear");
    const face=target.querySelector(".tile");
    animate(face,[{transform:"translateY(-4px)"},{transform:"translateY(2px) scaleY(.96)",offset:.69},
      {transform:"translateY(-5px)",offset:.86},{}],340,"ease-out");
  }
  function positionNav(slide){
    const current=nav.querySelector("[aria-current]");
    if(!current||!current.offsetWidth)return;
    const old=marker.getBoundingClientRect();
    const first=!marker.isConnected;
    if(first)nav.prepend(marker);
    const x=current.offsetLeft,y=current.offsetTop;
    marker.style.width=current.offsetWidth+"px";
    marker.style.height=current.offsetHeight+"px";
    marker.style.transform="translate("+x+"px,"+y+"px)";
    stop(marker);
    if(slide&&!first){
      const rect=marker.getBoundingClientRect();
      animate(marker,[{transform:"translate("+(x+old.left-rect.left)+"px,"+(y+old.top-rect.top)+"px)"},{}],320,bounce);
    }
  }
  function switchPage(next,previous){
    if(next===previous)return;
    positionNav(true);
    const delta=pages.indexOf(next)>pages.indexOf(previous)?1:-1;
    for(const panel of [$(next),$("compose"),$("home-info")]){
      if(!panel.hidden){
        const step=wide.matches?"0,"+delta*9+"px":delta*8+"px,0";
        animate(panel,[{opacity:.55,transform:"translate("+step+")"},{opacity:1,transform:"none"}],210);
      }
    }
    const active=$("nav-"+next).querySelector("svg");
    animate(active,[{transform:"scale(.9)"},{transform:"translateY(-4px) scale(1.15)",offset:.5},{}],285);
  }
  function tile(name,art,tone,select,value){
    const b=button("agent-tile",name,()=>{
      if(value===undefined){
        highlight(b,true);
        setTimeout(()=>{if(b.isConnected&&!over)rest();},440);
      }
      select();
    });
    b.dataset.tone=tone;
    if(value!==undefined)b.dataset.agent=value;
    const face=el("span","tile");
    face.append(icon(art));b.prepend(face);
    label(b,name);
    b.onpointerenter=e=>{
      if(e.pointerType==="mouse"&&!gesture){over=b;highlight(b,true);}
    };
    b.onfocus=()=>{if(b.matches(":focus-visible"))highlight(b,true);};
    return b;
  }
  function highlight(target,hop){
    if(!target)return;
    for(const item of tray.children){
      item.classList.toggle("lift",item===target);
      item.classList.toggle("near",item===target.previousElementSibling||item===target.nextElementSibling);
    }
    move(target,hop);
  }
  function reveal(hop){
    if(!home||!home.offsetWidth)return;
    const left=home.offsetLeft, right=left+home.offsetWidth;
    const box=stage.parentElement;
    if(left<box.scrollLeft||right>box.scrollLeft+box.clientWidth){
      box.scrollTo({left:(left+right-box.clientWidth)/2,behavior:hop&&!reduced()?"smooth":"instant"});
    }
  }
  function selectedAgent(hop=true){
    const value=$("worker").value;
    if(hop)animate($("worker"),[{transform:"scale(.95)"},{transform:"scale(1.04)",offset:.6},{}],215);
    for(const b of tray.querySelectorAll("[data-agent]")){
      const match=b.dataset.agent===value;
      b.setAttribute("aria-pressed",String(match));
      if(match)home=b;
    }
    reveal(hop);
    highlight(home,hop);
  }
  function layout(){
    cancelAnimationFrame(queued);
    queued=requestAnimationFrame(()=>{
      positionNav(false);
      if(lastPage==="today"){scrubMode();reveal(false);move(over||home,false);}
    });
  }
  function sync(){
    const stamp=JSON.stringify([state.workers,language]);
    const changed=key!==stamp;
    const showHome=lastPage!==view&&view==="today";
    if(changed){
      key=stamp;over=home=gesture=null;
      const keys=[];
      const styles={codex:["terminal","blue"],claude:["pen","coral"],ollama:["stack","mint"]};
      const choose=id=>{
        $("worker").value=id;
        $("worker").dispatchEvent(new Event("change",{bubbles:true}));
      };
      for(const w of state.workers){
        const [art,tone]=styles[w.engine]||["adapter",["violet","sky","mint","coral"][keys.length%4]];
        keys.push(tile(w.name,art,tone,()=>choose(w.name),w.name));
      }
      if(keys.length>1)keys.push(tile(tr("智能选择","Auto"),"magic","night",()=>choose(":auto"),":auto"));
      if(!keys.length){
        for(const [i,[art,tone]] of [["time","blue"],["memory","coral"],["goals","mint"],["today","night"]].entries()){
          const item=$("shortcuts").children[i];
          const caption=zh()?item.textContent:["Alert","Save","Goal","Brief"][i];
          const action=tile(caption,art,tone,()=>item.click());
          label(action,item.textContent);keys.push(action);
        }
        home=keys[0];
      }
      keys.push(tile(tr("图谱","Graph"),"graph","gold",()=>$("graph-open").click()));
      tray.replaceChildren(...keys);
      tray.setAttribute("aria-label",state.workers.length?tr("选择执行器或打开图谱","Choose an agent or open Graph"):tr("快捷操作","Quick actions"));
      $("shortcuts").hidden=!state.workers.length;
    }
    if(view==="today"&&(changed||showHome||(state.workers.length&&home?.dataset.agent!==$("worker").value))){
      scrubMode();selectedAgent(false);
    }
    if(!marker.isConnected||lastPage===null)positionNav(false);
    lastPage=view;
  }
  function clear(){
    key="";over=home=lastPage=gesture=null;
    stop(bird);stop(marker);
    tray.replaceChildren();
  }
  function rest(){
    over=null;
    if(home&&!home.classList.contains("lift"))highlight(home,true);
  }
  // Slide across the visible agents and release on one to select it. Long
  // docks keep native horizontal scrolling. A gesture can never open a tool.
  function scrubMode(){
    const rail=stage.parentElement;
    tray.classList.toggle("scrub",rail.clientWidth>0&&rail.scrollWidth<=rail.clientWidth);
  }
  function hit(e){
    return document.elementFromPoint(e.clientX,e.clientY)?.closest("#agent-dock [data-agent]");
  }
  tray.addEventListener("pointerdown",e=>{
    if(!e.isPrimary||e.button!==0||!tray.classList.contains("scrub")||!hit(e))return;
    gesture={id:e.pointerId,x:e.clientX,y:e.clientY,active:false};
  });
  tray.addEventListener("pointermove",e=>{
    if(gesture?.id!==e.pointerId)return;
    if(!gesture.active){
      if(Math.abs(e.clientX-gesture.x)<8)return;
      if(Math.abs(e.clientY-gesture.y)>Math.abs(e.clientX-gesture.x)){gesture=null;return;}
      gesture.active=true;
      tray.setPointerCapture(e.pointerId);
    }
    const b=hit(e);
    if(b&&over!==b){over=b;highlight(b,true);}
  });
  tray.addEventListener("pointerup",e=>{
    if(gesture?.id!==e.pointerId)return;
    const next=gesture.active&&hit(e), active=gesture.active;
    gesture=null;
    if(active){
      over=null;
      if(next){
        // Release commits only once. The browser's synthesized click targets
        // the capturing tray, not the original button.
        next.click();
      }else rest();
    }
  });
  tray.addEventListener("pointercancel",()=>{gesture=null;rest();});
  stage.addEventListener("pointerleave",()=>{if(!gesture?.active){gesture=null;rest();}});
  stage.addEventListener("pointercancel",rest);
  tray.addEventListener("focusout",e=>{if(!tray.contains(e.relatedTarget))rest();});
  const select=document.getElementById("worker");
  select.addEventListener("change",()=>selectedAgent());
  if(window.ResizeObserver){
    const observer=new ResizeObserver(layout);
    observer.observe(nav);observer.observe(stage);
  }
  window.addEventListener("resize",layout);
  matchMedia("(prefers-reduced-motion: reduce)").addEventListener("change",layout);
  return {sync,clear,switchPage,animate};
})();
