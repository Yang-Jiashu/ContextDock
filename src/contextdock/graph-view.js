"use strict";

// Local SVG renderer. The accessible list and the canvas share the same IDs.
// The viewport never decides which records may enter a draft.
function graphScene(inspect) {
  const box=$("map-viewport"), canvas=$("map-canvas");
  const glyph={goal:"goals",todo:"todos",turn:"chat",thread:"list",memory:"memory",case:"graph",signal:"list"};
  let points=[],edges=[],group,scene,width,height,scale=1,x=0,y=0;
  let moving=null,ignore=false;
  const fingers=new Map();
  let frame=0,target=null,lastPaint=0,dragFrame=0,layoutDirty=false;
  function svg(tag,parent,attrs={}){
    const node=document.createElementNS("http://www.w3.org/2000/svg",tag);
    for(const [k,v] of Object.entries(attrs))node.setAttribute(k,v);
    parent.append(node);return node;
  }
  function transform(){
    group?.setAttribute("transform","translate("+x+" "+y+") scale("+scale+")");
    const level=target?.scale??scale;
    $("map-zoom-out").disabled=level<=.45;
    $("map-zoom-in").disabled=level>=3.5;
  }
  function interrupt(){
    cancelAnimationFrame(frame);
    frame=0;target=null;
  }
  // New input starts at the displayed transform, never at the previous endpoint.
  // Restore dragged positions in the same frames as the camera, without solving
  // the force layout again for every press of Fit.
  function travel(to,restore=false){
    // A trackpad may deliver new deltas before each animation callback.
    // Continue from the last paint so a continuous scroll cannot starve it.
    const now=performance.now(),start=frame?Math.max(lastPaint,now-32):now;
    interrupt();
    // Read at gesture time. WebKit can retain the previous value on a media
    // query created before the system motion preference changed.
    const reduced=matchMedia("(prefers-reduced-motion: reduce)").matches;
    const origin={x,y,scale};
    const displaced=restore?points.filter(p=>p.x!==p.homeX||p.y!==p.homeY)
      .map(p=>({p,x:p.x,y:p.y})):[];
    target=to;
    function step(now){
      lastPaint=now;
      const t=reduced?1:Math.min(1,Math.max(0,now-start)/(restore?270:190));
      const blend=Math.pow(1-t,3);
      const mix=(a,b)=>b+(a-b)*blend;
      scale=mix(origin.scale,to.scale);
      x=mix(origin.x,to.x);y=mix(origin.y,to.y);
      for(const item of displaced){
        item.p.x=mix(item.x,item.p.homeX);item.p.y=mix(item.y,item.p.homeY);
      }
      if(displaced.length)position();
      transform();
      if(t<1)frame=requestAnimationFrame(step);
      else{frame=0;target=null;}
    }
    if(reduced)step(start);
    else frame=requestAnimationFrame(step);
  }
  function magnify(view,factor,cx,cy){
    const next=Math.max(.45,Math.min(3.5,view.scale*factor));
    return {x:cx-(cx-view.x)*next/view.scale,y:cy-(cy-view.y)*next/view.scale,scale:next};
  }
  function zoom(factor,cx=width/2,cy=height/2){
    if(!group||moving)return;
    travel(magnify(target||{x,y,scale},factor,cx,cy));
  }
  function reset(){
    if(group&&!moving)travel({x:0,y:0,scale:1},true);
  }
  function reveal(p,center=false){
    if(!p||moving)return;
    const view=target||{x,y,scale},px=p.x*view.scale+view.x,py=p.y*view.scale+view.y;
    const pad=(p.r+6)*view.scale;
    if(center||px<pad||px>width-pad||py<pad||py>height-pad-18*view.scale)
      travel({x:width/2-p.x*view.scale,y:height/2-p.y*view.scale,scale:view.scale});
  }
  // Start with distances along actual links, then relax the points in two
  // dimensions. Try a few reproducible rotations to avoid overlapping labels.
  function layout(w,h){
    const n=points.length;
    const dist=points.map(a=>points.map(b=>a===b?0:Infinity));
    for(const {a,b} of edges)dist[a.i][b.i]=dist[b.i][a.i]=1;
    for(let k=0;k<n;k++)for(let i=0;i<n;i++)for(let j=0;j<n;j++)
      dist[i][j]=Math.min(dist[i][j],dist[i][k]+dist[k][j]);
    let best=Infinity,coords;
    const pairs=[];
    for(const a of points)for(const b of points)if(a.i<b.i)pairs.push([a,b,dist[a.i][b.i]]);
    const side=(a,b,c)=>(b.x-a.x)*(c.y-a.y)-(b.y-a.y)*(c.x-a.x);
    for(let run=0;run<(n===1?1:n<=10?28:12);run++){
      for(const p of points){
        const angle=(run+1)*2.39996*p.i+.8*run;
        p.x=w/2+Math.cos(angle)*w*.45;p.y=h/2+Math.sin(angle)*h*.45;
      }
      for(let iter=0;iter<100;iter++){
        for(const p of points){p.dx=(w/2-p.x)*.02;p.dy=(h/2-p.y)*.02;}
        for(const [a,b,d] of pairs){
          const dx=a.x-b.x,dy=a.y-b.y,len=Math.hypot(dx,dy)||1;
          const force=(1.68*d-len)/len/(d*d);
          a.dx+=dx*force;b.dx-=dx*force;a.dy+=dy*force;b.dy-=dy*force;
        }
        for(const p of points){
          const rate=.4/Math.sqrt(n);
          p.x=Math.max(0,Math.min(w,p.x+p.dx*rate));
          p.y=Math.max(0,Math.min(h,p.y+p.dy*rate));
        }
      }
      // Reflect the layout when it makes the reading direction more natural.
      const forward=edges.filter(e=>e.a.node.kind!=="thread");
      if(forward.reduce((sum,e)=>sum+e.b.x-e.a.x,0)<0)for(const p of points)p.x=w-p.x;
      let cost=0;
      for(const [a,b,d] of pairs){
        const dx=Math.abs(a.x-b.x),dy=Math.abs(a.y-b.y),r=Math.hypot(dx,dy);
        cost+=(r-1.6*d)**2/(d*d)+200*Math.max(0,1.14-Math.max(dx,dy))**2;
      }
      for(const {a,b} of edges){
        if(a.node.kind!=="thread")cost+=Math.max(0,a.x-b.x)*.75;
        for(const {a:c,b:d} of edges){
          if(side(a,b,c)*side(a,b,d)<0&&side(c,d,a)*side(c,d,b)<0)cost+=12;
        }
        const dx=b.x-a.x,dy=b.y-a.y;
        for(const p of points)if(p!==a&&p!==b){
          const t=((p.x-a.x)*dx+(p.y-a.y)*dy)/(dx*dx+dy*dy||1);
          if(t>0&&t<1)cost+=25*Math.max(0,.68-Math.hypot(p.x-a.x-t*dx,p.y-a.y-t*dy))**2;
        }
      }
      if(cost<best){best=cost;coords=points.map(p=>[p.x,p.y]);}
    }
    for(const p of points)[p.x,p.y]=coords[p.i];
  }
  function fit(){
    if(!points.length||!box.clientWidth||!box.clientHeight)return;
    pause();ignore=false;
    width=box.clientWidth;height=box.clientHeight;
    const mobile=width<540;
    const dx=mobile?107:170,dy=mobile?87:113;
    const density=Math.min(1,Math.sqrt(width*height/(points.length*dx*dy*1.72)));
    const w=Math.min((width/density-dx)/dx,Math.max(0,points.length-1)*2.25);
    const h=Math.min((height/density-dy)/dy,Math.max(0,points.length-1)*1.8);
    layout(Math.max(w,.3),Math.max(h,.3));
    for(const p of points){
      p.homeX=p.x=(p.x-w/2)*dx*density+width/2;
      p.homeY=p.y=(p.y-h/2)*dy*density+height/2-(mobile?8:12);
      p.r=(p.node.kind==="goal"?29:p.node.kind==="todo"?21:23)*(mobile ? .78 : 1)*density;
    }
    for(const p of points)drawNode(p,mobile,density);
    x=y=0;scale=1;position();transform();highlight();
  }
  function drawNode(p,mobile,density){
    const {g,node,r}=p;
    const compact=mobile||density<.86;
    g.replaceChildren();
    svg("title",g).textContent=scene.describe(node)+" · "+node.text;
    const nearest=Math.min(...points.filter(q=>q!==p).map(q=>Math.hypot(q.x-p.x,q.y-p.y)));
    svg("circle",g,{class:"map-hit",r:Math.min(Math.max(r+10,22),nearest/2),fill:"transparent"});
    p.halo=svg("circle",g,{r:r+9,"pointer-events":"none",class:"map-halo","fill-opacity":.22});
    p.ring=svg("circle",g,{r:r+4,class:"map-ring","stroke-width":1.6});
    svg("circle",g,{class:"map-disc",r,"stroke-width":1.25});
    const s=r*1.02;
    svg("use",g,{href:"#i-"+(node.done?"send":glyph[node.kind]),width:s,height:s,x:-s/2,y:-s/2,"stroke-width":1.9});
    const name=node.kind==="turn"&&node.agent?node.agent+" · "+node.id.split(":")[1]:node.text.trim().replace(/\s+/gu," ");
    const available=Math.min(...points.filter(q=>q!==p&&Math.abs(q.y-p.y)<r*2+32).map(q=>Math.abs(p.x-q.x)));
    const max=Math.min(available-8,2*Math.min(p.x,width-p.x)-8,(mobile?110:202)*density);
    const size=(compact?12.5:14)*Math.max(.9,density);
    const text=svg("text",g,{"text-anchor":"middle",y:r+(compact?18:23),class:"map-caption","font-size":size,"font-weight":600,"stroke-width":5,"paint-order":"stroke"});
    const chars=Array.from(name);
    let low=Math.min(chars.length,2),high=Math.min(chars.length,26);
    const label=len=>chars.slice(0,len).join("")+(len<chars.length?"…":"");
    text.textContent=label(high);
    if(text.getComputedTextLength()>max){
      while(low<high){
        const len=Math.ceil((low+high)/2);
        text.textContent=label(len);
        if(text.getComputedTextLength()>max)high=len-1;
        else low=len;
      }
      text.textContent=label(low);
    }
    p.labelWidth=text.getComputedTextLength();
    p.tick=svg("g",g,{class:"map-order",transform:"translate("+r*.8+" "+(-r*.8)+")","aria-hidden":"true"});
    svg("circle",p.tick,{r:10,"stroke-width":2});
    p.order=svg("text",p.tick,{"text-anchor":"middle",y:4,"font-size":12,"font-weight":700});
  }
  function position(){
    for(const p of points)p.g.setAttribute("transform","translate("+p.x+" "+p.y+")");
    for(const edge of edges){
      const {a,b,line,tip}=edge;
      const dx=b.x-a.x,dy=b.y-a.y,dir=Math.atan2(dy,dx);
      const bend=Math.min(26,Math.hypot(dx,dy)*.09);
      const cx=a.x+dx/2+Math.sin(dir)*bend,cy=a.y+dy/2-Math.cos(dir)*bend;
      const end=Math.atan2(b.y-cy,b.x-cx);
      // Stop an incoming arrow below a label instead of drawing its tip under text.
      let gap=b.r+8;
      if(Math.sin(end)<-.32&&Math.abs((b.r+18)/Math.tan(end))<b.labelWidth/2+6){
        gap=Math.min((b.r+32)/-Math.sin(end),Math.max(gap,Math.hypot(dx,dy)-a.r-12));
      }
      const tx=b.x-Math.cos(end)*gap,ty=b.y-Math.sin(end)*gap;
      edge.x=(a.x+cx*2+b.x)/4;edge.y=(a.y+cy*2+b.y)/4;
      line.setAttribute("d","M"+a.x+" "+a.y+"Q"+cx+" "+cy+" "+tx+" "+ty);
      tip.setAttribute("transform","translate("+tx+" "+ty+") rotate("+end*180/Math.PI+")");
    }
    captions();
  }
  // Reserve the area occupied by node labels before adding relationship labels.
  function captions(){
    const occupied=[];
    for(const p of points){
      occupied.push([p.x,p.y,p.r+12,p.r+12],[p.x,p.y+p.r+18,p.labelWidth/2+4,11]);
    }
    for(const e of edges){
      const {x,y}=e,hw=e.width/2;
      const room=e.bright&&occupied.every(([cx,cy,w,h])=>Math.abs(cx-x)>hw+w||Math.abs(cy-y)>12+h);
      e.caption.setAttribute("visibility",room?"visible":"hidden");
      if(room){
        e.caption.setAttribute("transform","translate("+x+" "+y+")");
        occupied.push([x,y,hw,12]);
      }
    }
  }
  function highlight(){
    const {id,path,picks}=scene;
    const order=[...picks.keys()];
    for(const p of points){
      const active=id===p.node.id,onPath=path.includes(p.node.id);
      p.ring.setAttribute("opacity",active||onPath?1:0);
      p.halo.setAttribute("opacity",active?1:0);
      p.order.textContent=order.indexOf(p.node.id)+1||"";
      p.tick.setAttribute("visibility",picks.has(p.node.id)?"visible":"hidden");
      p.g.setAttribute("aria-pressed",String(active));
      // Keep the disc opaque so a dimmed edge never shows through its glyph.
      p.g.classList.toggle("map-muted",path.length>1&&!onPath);
    }
    for(const edge of edges){
      const {a,b,line,tip}=edge;
      const i=path.indexOf(a.node.id),j=path.indexOf(b.node.id);
      const lit=i>=0&&j>=0&&Math.abs(i-j)===1;
      const bright=path.length<2&&(id===a.node.id||id===b.node.id);
      const c=lit?"var(--map-route)":bright?"var(--map-sage)":"var(--map-edge)";
      line.setAttribute("stroke",c);
      line.setAttribute("stroke-width",lit?2.7:bright?1.95:1.4);
      line.setAttribute("opacity",lit ? 1 : bright ? .93 : path.length>1 ? .28 : .76);
      tip.setAttribute("fill",c);
      tip.setAttribute("opacity",path.length>1&&!lit ? .28 : 1);
      edge.bright=bright||lit;
      edge.caption.setAttribute("fill",lit?"var(--map-amber)":"var(--map-label)");
    }
    captions();
  }
  function pause(){
    interrupt();
    if(dragFrame)paint();
    else if(group)transform();
    fingers.clear();moving=null;
  }
  function clear(){
    pause();
    observer.disconnect();canvas.replaceChildren();group=scene=null;
    points=[];edges=[];ignore=false;
  }
  function update(data){
    // Refocusing can reorder the same records. Keep their layout and any
    // manual adjustments if the visible records and links are unchanged.
    const visible=data.edges.filter(e=>data.ids.includes(e.source)&&data.ids.includes(e.target));
    if(scene&&points.length===data.ids.length&&points.every(p=>data.ids.includes(p.node.id)&&
      data.nodes.get(p.node.id).revision===p.node.revision)&&edges.length===visible.length&&
      visible.every((e,i)=>e.source===edges[i].a.node.id&&e.target===edges[i].b.node.id&&e.kind===edges[i].kind)){
      const changed=scene.id!==data.id;
      scene=data;highlight();
      if(changed)reveal(points.find(p=>p.node.id===data.id));
      return;
    }
    clear();scene=data;
    group=svg("g",canvas);
    points=scene.ids.map((id,i)=>({node:scene.nodes.get(id),i}));
    const index=new Map(points.map(p=>[p.node.id,p]));
    for(const {source,target,kind} of visible){
      const a=index.get(source),b=index.get(target);
      const line=svg("path",group);
      if(kind==="semantic")line.setAttribute("stroke-dasharray","8 4 2 4");
      if(kind==="used")line.setAttribute("stroke-dasharray","5 5");
      if(kind==="related")line.setAttribute("stroke-dasharray","2 5");
      edges.push({a,b,line,kind,tip:svg("path",group,{d:kind==="related"?"":"M0 0L-8 -4L-8 4Z"})});
    }
    for(const e of edges){
      e.caption=svg("g",group,{class:"map-relation","pointer-events":"none","aria-hidden":"true"});
      const text=svg("text",e.caption,{"text-anchor":"middle",y:4,"font-size":12,"font-weight":550});
      text.textContent=scene.relation(e.kind);
      e.width=text.getComputedTextLength()+18;
      const bg=svg("rect",e.caption,{x:-e.width/2,y:-12,width:e.width,height:24,rx:7,"stroke-width":1});
      e.caption.prepend(bg);
    }
    for(const p of points){
      const {id,text}=p.node;
      p.g=svg("g",group,{"data-node":id,class:"map-"+p.node.kind,role:"button",tabindex:0,"aria-label":scene.describe(p.node)+" · "+text});
      p.g.onclick=e=>{if(!ignore||e.detail===0)inspect(id);};
      p.g.onkeydown=e=>{
        if(e.key==="Enter"||e.key===" "){e.preventDefault();inspect(id);}
        if(e.ctrlKey||e.metaKey||e.altKey)return;
        if(["+","=","-","0"].includes(e.key)){
          e.preventDefault();
          if(e.key==="0")reset();
          else zoom(e.key==="-"?1/1.24:1.24,p.x*scale+x,p.y*scale+y);
        }
      };
      p.g.onfocus=()=>{
        if(!fingers.size&&p.g.matches(":focus-visible"))reveal(p);
      };
    }
    fit();observer.observe(box);
  }
  const observer=new ResizeObserver(()=>{
    if(width!==box.clientWidth||height!==box.clientHeight)fit();
  });
  box.addEventListener("wheel",e=>{
    e.preventDefault();
    const r=box.getBoundingClientRect();
    const delta=e.deltaY*(e.deltaMode===1?16:e.deltaMode===2?height:1);
    const power=Math.min(.28,Math.max(-.28,-delta*(e.ctrlKey ? .01 : .002)));
    if(power)zoom(Math.exp(power),e.clientX-r.left,e.clientY-r.top);
  },{passive:false});
  // High-frequency pointer streams can arrive several times per display
  // frame. Update geometry once per frame and flush the last move on release.
  function paint(){
    cancelAnimationFrame(dragFrame);dragFrame=0;
    if(layoutDirty)position();
    layoutDirty=false;
    transform();
  }
  let bounds;
  function touch(){
    const [a,b]=fingers.values();
    return {cx:(a.clientX+(b||a).clientX)/2-bounds.left,cy:(a.clientY+(b||a).clientY)/2-bounds.top,
      span:b?Math.hypot(a.clientX-b.clientX,a.clientY-b.clientY):0};
  }
  box.onpointerdown=e=>{
    if(!group||e.button!==0||fingers.size>=2)return;
    interrupt();transform();
    bounds=box.getBoundingClientRect();
    const node=e.target.closest("[data-node]");
    (node||box).setPointerCapture(e.pointerId);
    fingers.set(e.pointerId,e);
    ignore=fingers.size>1;
    moving={...touch(),point:!ignore&&points.find(p=>p.g===node)};
  };
  box.onpointermove=e=>{
    if(!moving||!fingers.has(e.pointerId))return;
    fingers.set(e.pointerId,e);
    const next=touch(),dx=next.cx-moving.cx,dy=next.cy-moving.cy;
    if(!ignore&&Math.hypot(dx,dy)<5)return;
    ignore=true;
    if(moving.point){
      moving.point.x+=dx/scale;moving.point.y+=dy/scale;layoutDirty=true;
    }else{
      x+=dx;y+=dy;
      if(moving.span&&next.span)
        ({x,y,scale}=magnify({x,y,scale},next.span/moving.span,next.cx,next.cy));
    }
    if(!dragFrame)dragFrame=requestAnimationFrame(paint);
    moving={...next,point:moving.point};
  };
  box.onpointerup=box.onpointercancel=box.onlostpointercapture=e=>{
    if(fingers.delete(e.pointerId)){
      if(dragFrame)paint();
      moving=fingers.size?touch():null;
    }
  };
  $("map-zoom-in").onclick=()=>zoom(1.24);
  $("map-zoom-out").onclick=()=>zoom(1/1.24);
  $("map-fit").onclick=reset;
  return {update,clear,pause,center:id=>reveal(points.find(p=>p.node.id===id),true)};
}
