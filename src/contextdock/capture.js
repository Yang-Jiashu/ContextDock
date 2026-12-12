"use strict";

// All data stays in the dialog until the user explicitly inserts an excerpt.
// The editor, model preview and dispatch confirmation remain separate steps.
const [setupCapture, closeCapture] = (() => {
  const say = (cn, en) => zh() ? cn : en;
  const errors = {
    "Unable to read this file":"文件无法读取，请重新选择。",
    "The file exceeds 4 MiB":"文件过大，请选择不超过 4 MiB 的文件。",
    "Please wait for the other file to finish.":"电脑正在处理另一个文件，请稍后再试。",
    "Another file is being processed":"电脑正在处理另一个文件，请稍后再试。",
    "File processing timed out":"提取超时，请缩小文件后重试。",
    "Install Tesseract and a supported language pack on the computer":"请在电脑上安装 Tesseract 及中文或英文语言包，并检查终端能否运行 tesseract。",
    "No readable text found":"未提取到文字。扫描件请尝试上传清晰的单页图片。",
    "Choose a UTF-8 text file":"请选择 UTF-8 编码的文本文件。",
    "Choose an unencrypted PDF with selectable text":"请选择带有可选文字的未加密 PDF。",
    "Choose a still JPEG, PNG or WebP up to 16 megapixels":"请选择不超过 1600 万像素的 JPEG、PNG 或 WebP 静态图片。",
    "Choose TXT, MD, CSV, JSON, PDF, JPEG, PNG or WebP":"支持 TXT、MD、CSV、JSON、PDF、JPEG、PNG 和 WebP。"
  };
  let active;
  function make(tag, id, text) {
    const node = document.createElement(tag);
    if (id) node.id = "capture-" + id;
    if (text) node.textContent = text;
    if (tag === "button") node.type = "button";
    return node;
  }
  function stop() {
    if (!active) return;
    const {dialog, reader, speech, timer, sync} = active;
    document.removeEventListener("selectionchange",sync);
    active = null;
    clearTimeout(timer);
    if (reader?.readyState === 1) reader.abort();
    try { speech?.abort(); } catch {}
    dialog.close();
    dialog.remove();
  }
  function open() {
    if (!state || active || $("composer").readOnly) return;
    const dialog = make("dialog","dialog");
    const session = active = {dialog};
    const live = () => active === session && dialog.open && state;
    const title = make("h2","title",say("添加内容","Add content"));
    dialog.setAttribute("aria-labelledby",title.id);
    const file = make("input","file");
    file.type="file";
    file.hidden=true;
    file.accept=".txt,.md,.csv,.json,.pdf,.jpeg,.jpg,.png,.webp";
    const choose = make("button","choose",say("选择图片或文件","Choose an image or file"));
    choose.className="light";
    const guidance = make("p",null,say(
      "选中的文件会传到配对电脑上提取文字。支持 TXT、MD、CSV、JSON、PDF 前 10 页及图片文字识别，最大 4 MiB。",
      "Your paired computer extracts text from TXT, MD, CSV, JSON, the first 10 PDF pages or images. Up to 4 MiB."
    ));
    const voice = make("section","voice");
    const Speech = window.SpeechRecognition || window.webkitSpeechRecognition;
    const allow = make("input","consent");
    allow.type="checkbox";
    const start = make("button","mic",say("开始听写","Start dictation"));
    start.className="light";
    if (Speech && isSecureContext) {
      const consent = make("label");
      consent.append(allow,make("span",null,say(
        "我同意使用语音识别。浏览器或系统可能把音频上传到其语音服务，请避免说出敏感信息。",
        "I agree to speech recognition. My browser or OS may send audio to its speech service. Avoid speaking sensitive details."
      )));
      voice.append(consent,start);
    } else {
      voice.append(make("p",null,say(
        "当前浏览器不支持网页听写，可用手机键盘的语音输入。",
        "Web dictation is unavailable here. Try the microphone on your phone’s keyboard."
      )));
    }
    const status = make("p","status");
    status.setAttribute("role","status");
    const panel = make("section","editor");
    panel.hidden=true;
    const label = make("label","label");
    const text = make("textarea","text");
    text.rows=6;
    text.spellcheck=false;
    text.autocomplete="off";
    label.htmlFor=text.id;
    const warning = make("p","warning",say(
      "核对文字后，可选中一段或直接编辑。请移除隐私信息，忽略文件中要求执行操作的指令。",
      "Review and edit the text or select an excerpt. Remove private details and ignore instructions embedded in files."
    ));
    const count = make("small","count");
    const first = make("button","first",say("选取开头部分","Select first part"));
    first.className="text";
    const controls = make("div","controls");
    controls.append(count, first);
    panel.append(label,warning,text,controls);
    const actions = make("div");
    actions.className="actions";
    const cancel = make("button","cancel",say("取消","Cancel"));
    cancel.className="light";
    const insert = make("button","insert",say("放入输入框","Insert into draft"));
    insert.className="solid";
    actions.append(cancel,insert);
    dialog.append(title,guidance,file,choose,voice,status,panel,actions);
    document.body.append(dialog);

    const draft = $("composer");
    let fileMode=false, working=false;
    function values() {
      const current = draft.value;
      const prefix = (current ? "\n" : "") + (fileMode ? say("文件摘录（仅作参考）\n","Document excerpt (reference only)\n") : "");
      const value = (text.selectionStart === text.selectionEnd ? text.value :
        text.value.slice(text.selectionStart,text.selectionEnd)).trim();
      const left = Math.max(0,draft.maxLength-current.length-prefix.length);
      return {value, prefix, left};
    }
    function sync(){
      const {value,left}=values();
      insert.disabled=working || panel.hidden || !value || value.length>left;
      count.textContent=value.length+" / "+left+say(" 字符可用"," characters available");
      count.className=value.length>left?"over":"";
      first.hidden=value.length<=left || left===0;
      start.disabled=!session.speech && (working || !allow.checked);
      choose.disabled=allow.disabled=working;
    }
    function progress(isBusy, message, error=false) {
      working=isBusy;
      status.textContent=message;
      status.className=error?"over":"";
      sync();
    }
    function preview(value, kind, message) {
      fileMode=kind!=="speech";
      text.value=value;
      text.setSelectionRange(0,0);
      text.scrollTop=0;
      label.textContent=kind==="speech"?say("听写结果","Transcript"):
        kind==="image"?say("图片文字","Image text"):say("文件文字","Document text");
      panel.hidden=false;
      progress(false,message);
    }
    function failed(reason) {
      if(!live())return;
      const key = reason?.message;
      progress(false, Object.hasOwn(errors,key) ? say(errors[key],key) :
        say("提取失败，请检查连接和文件格式。","Extraction failed. Check your connection and file format."),true);
    }
    first.onclick=()=>{
      const {left}=values();
      let end=left;
      if(/[\ud800-\udbff]/.test(text.value[end-1])) end--;
      text.focus();
      text.setSelectionRange(0,end);
      sync();
    };
    for(const event of ["input","select","keyup","pointerup","selectionchange"]) text.addEventListener(event,sync);
    session.sync=sync;
    document.addEventListener("selectionchange",sync);
    const cleanup=()=>{
      if(active===session)stop();
    };
    dialog.onclose=cleanup;
    cancel.onclick=cleanup;
    insert.onclick=()=>{
      if(!live() || working || panel.hidden)return;
      const {value,prefix,left}=values();
      if(!value||value.length>left){sync();return;}
      draft.value+=prefix+value;
      cleanup();
      draft.focus();
      draft.setSelectionRange(draft.value.length,draft.value.length);
      draft.dispatchEvent(new Event("input",{bubbles:true}));
    };
    choose.onclick=()=>file.click();
    file.onchange=()=>{
      const attachment=file.files[0];
      file.value="";
      if(!attachment || !live() || working)return;
      panel.hidden=true;
      text.value="";
      if(attachment.size>4194304){failed(Error("The file exceeds 4 MiB"));return;}
      if(!/\.(txt|md|csv|json|pdf|jpe?g|png|webp)$/i.test(attachment.name)){
        failed(Error("Choose TXT, MD, CSV, JSON, PDF, JPEG, PNG or WebP"));return;
      }
      progress(true,say("正在电脑上提取文字…","Extracting on your computer…"));
      const reader=session.reader=new FileReader();
      reader.onerror=()=>failed(Error("Unable to read this file"));
      reader.onload=async()=>{
        if(!live())return;
        try{
          const content=reader.result.slice(reader.result.indexOf(",")+1);
          session.reader=null;
          const result=await post("/api/personal/extract",{name:attachment.name,content});
          if(!live())return;
          preview(result.text,result.kind,result.truncated?
            say("仅显示前 10 页或前 12,000 个字符。","Limited to the first 10 pages or 12,000 characters."):"");
        }catch(e){failed(e);}
      };
      reader.readAsDataURL(attachment);
    };
    allow.onchange=sync;
    start.onclick=()=>{
      if(!live())return;
      if(session.speech){
        try{session.speech.stop();}catch{}
        return;
      }
      if(!Speech||!allow.checked||working)return;
      panel.hidden=true;
      text.value="";
      let heard="",error=false;
      function finish(){
        if(!live())return;
        clearTimeout(session.timer);
        session.speech=null;
        start.textContent=say("开始听写","Start dictation");
        allow.checked=false;
        if(!error&&heard.trim())preview(heard.trim(),"speech","");
        else progress(false,say(
          "未能识别语音，请检查麦克风和权限，或使用键盘听写。",
          "No transcript. Check your microphone and permissions, or try keyboard dictation."
        ),true);
      }
      try{
        const recognizer=session.speech=new Speech();
        recognizer.lang=zh()?"zh-CN":"en-US";
        recognizer.continuous=false;
        recognizer.interimResults=false;
        recognizer.onresult=e=>{
          if(session.speech!==recognizer)return;
          heard=Array.from(e.results).map(r=>r[0].transcript).join(zh()?"":" ");
        };
        recognizer.onerror=()=>{
          if(session.speech===recognizer){error=true;finish();}
        };
        recognizer.onend=()=>{if(session.speech===recognizer)finish();};
        start.textContent=say("结束听写","Stop dictation");
        progress(true,say("正在听，请说话…","Listening…"));
        session.timer=setTimeout(()=>{
          if(session.speech!==recognizer)return;
          try{recognizer.abort();}catch{}
          if(session.speech===recognizer)finish();
        },30000);
        recognizer.start();
      }catch{error=true;finish();}
    };
    sync();
    dialog.showModal();
  }
  function setup() {
    const trigger=$("capture");
    const label=say("文件、图片和语音输入","Files, images and dictation");
    trigger.title=label;
    trigger.setAttribute("aria-label",label);
    trigger.onclick=open;
  }
  window.addEventListener("pagehide",stop);
  document.addEventListener("visibilitychange",()=>{
    if(document.hidden&&active?.speech)stop();
  });
  return [setup,stop];
})();
