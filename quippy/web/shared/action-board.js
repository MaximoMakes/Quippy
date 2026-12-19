// Structured, escaped DOM for action-based games. Server owns all actions.
const element = (tag, cls, text) => {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = String(text);
  return e;
};
function meters(board) {
  const grid=element("div","action-meters");
  for (const m of board.meters||[]) {
    const panel=element("article","action-meter");
    panel.append(element("small","",m.label),element("strong","",m.value+(m.unit||"")));
    if(Number.isFinite(m.max)&&m.max>0){
      const track=element("div","action-track"),fill=element("i","");
      fill.style.width=Math.max(0,Math.min(100,100*m.value/m.max))+"%";
      if(m.value/m.max<.25)fill.className="danger";
      track.append(fill);panel.append(track);
    }
    grid.append(panel);
  }
  return grid;
}
function cards(board) {
  const grid=element("div","action-cards");
  for (const c of board.cards||[]) {
    const panel=element("article","action-card");
    if(c.status)panel.append(element("small","action-status",c.status));
    panel.append(element("strong","",c.title),element("p","",c.text));
    if(c.art)panel.append(painting(c.art));
    grid.append(panel);
  }
  return grid;
}
function button(label, detail, onClick) {
  const el=element("button","action-button");
  el.type="button";
  el.append(element("strong","",label));
  if(detail)el.append(element("small","",detail));
  el.onclick=onClick;
  return el;
}
function selector(label, items) {
  const wrapper=element("label","action-field",label),sel=element("select");
  for(const item of items) {
    const opt=element("option","",item.label);opt.value=item.value;sel.append(opt);
  }
  wrapper.append(sel);
  return [wrapper,sel];
}
export function renderActionControls(root, board, submit, isDisabled) {
  const focusId=root.contains(document.activeElement)?document.activeElement.dataset.actionId:null;
  root.replaceChildren();
  root.dataset.kind=board.kind||"generic";
  // The phone's action comes first; private reference cards remain below.
  const reference=element("div","action-reference");reference.append(meters(board),cards(board));
  if(!board.kind)root.append(reference);
  const extra=board.kind==="studio"?studioInput(root,board):{};
  const actions=element("div","action-controls"),choices=board.choices||[];
  if(!choices.length) {
    actions.append(element("p","action-wait","No action available. Watch the board for updates."));
  } else if(choices[0].fields?.length===3) {
    const picks=[];
    ["Suspect","Motive","Location"].forEach((label,i)=>{
      const items=[...new Set(choices.map(c=>c.fields[i]))].map(value=>({label:value,value}));
      const [wrap,sel]=selector(label,items);picks.push(sel);actions.append(wrap);
    });
    actions.append(button("Submit reconstruction","",()=>{
      const choice=choices.find(c=>c.fields.every((x,i)=>x===picks[i].value));
      if(choice)submit(choice.id);
    }));
  } else if(choices.length>20 && !board.kind) {
    const [wrap,sel]=selector("Choose an action",choices.map(c=>({value:c.id,label:c.title+" — "+c.detail})));
    actions.append(wrap,button("Confirm action","",()=>submit(sel.value)));
  } else {
    const grouped=new Map();
    for(const c of choices){
      const match=c.id.match(/^(\d+):[012]:\d+$/);
      const group=c.group??(board.kind?"":match&&!c.fields?"Order #"+match[1]:"");
      if(!grouped.has(group))grouped.set(group,[]);
      grouped.get(group).push(c);
    }
    for(const [name,opts] of grouped){
      const section=element("div","action-choice-group");
      if(name)section.append(element("h3","",name));
      if(board.kind==="kitchen"&&name.startsWith("Ticket ")){
        const fact=board.cards?.find(c=>c.title===name.replace("Ticket ",""));
        if(fact)section.append(element("p","station-fact",fact.text));
      }
      const options=element("div","action-options");
      for(const c of opts){const b=button(c.title,c.detail,()=>submit(c.id,extra));b.dataset.actionId=c.id;options.append(b);}
      section.append(options);actions.append(section);
    }
  }
  root.append(actions);
  if(board.kind)root.append(reference);
  setActionDisabled(root,isDisabled);
  if(focusId&&!isDisabled){const b=[...root.querySelectorAll("button")].find(x=>x.dataset.actionId===focusId);b?.focus({preventScroll:true});}
}
export function setActionDisabled(root,disabled) {
  root.querySelectorAll("button, select, textarea").forEach(e=>e.disabled=!!disabled);
}
export function renderActionShow(root,s) {
  const board=s.actionBoard;
  const shell=element("section","action-show");
  shell.dataset.kind=board.kind||"generic";
  const lead=element("header","action-show-heading");
  lead.append(element("div","eyebrow",s.modeName+" · ROUND "+s.roundNum+" / "+s.totalRounds));
  const result=["reveal","scoreboard","winner_celebration"].includes(s.phase);
  lead.append(element("h1","",result?s.resultTitle||board.title:board.title),element("p","",result?s.resultNote||board.description:board.description));
  if(board.kind==="cinema"&&board.caption){
    const shot=element("div","cinema-shot");
    lead.querySelector("p")?.remove();
    shot.dataset.cue=board.cue;
    shot.dataset.beat=board.beat;
    const prior=root.querySelector(".cinema-shot");
    if(prior&&prior.dataset.beat!==board.beat&&!s.paused)shot.classList.add("fresh-beat");
    if(!["credits","secret objectives"].includes(board.cue))shot.append(filmSet(board));
    shot.append(element("div","cinema-caption",board.caption),cards(board));
    shell.append(lead,shot);
  } else if(board.kind==="kitchen"&&board.tickets){
    shell.append(lead,meters(board));
    const rail=element("div","kitchen-rail");
    const previous=root.querySelector(".kitchen-rail");
    rail.dataset.phase=String(s.phaseSerial);
    if(s.roundNum===3)lead.append(element("strong","",board.express?"Express lift available":"Express lift used"));
    for(const [i,name] of ["Kitchen","Packing","Dispatch","Delivered"].entries()){
      const lane=element("section","kitchen-lane");lane.append(element("h2","",name));
      for(const t of board.tickets.filter(t=>t.stage===i)){
        const receipt=element("article","kitchen-ticket","Order "+t.id);
        receipt.dataset.ticket=t.id;
        const priorTicket=previous?.querySelector('[data-ticket="'+t.id+'"]');
        if(previous&&!s.paused&&(!priorTicket||priorTicket.dataset.station!==String(i)))receipt.classList.add("fresh-ticket");
        receipt.dataset.station=i;
        if(t.rush)receipt.append(element("small","",t.rush));
        if(t.transit)receipt.append(element("small","","In transit"));
        if(t.returned){
          receipt.append(element("small","",t.returned+" · "+(board.practice?"Practice":"Recover 40")));
          receipt.dataset.returnRev=t.returnRev;
          const old=previous?.querySelector('[data-ticket="'+t.id+'"]');
          // Keep the original start across timer refreshes. Rejoins settle immediately.
          if(old && previous.dataset.phase===rail.dataset.phase && t.rev===t.returnRev &&
              !s.paused && !matchMedia("(prefers-reduced-motion: reduce)").matches){
            const start=old.dataset.returnRev===String(t.returnRev)?old.dataset.start:performance.now();
            const elapsed=performance.now()-Number(start);
            if(start!=null && elapsed<1300){
              receipt.dataset.start=start;
              const lift=element("div","return-lift","🍽️  😳");
              lift.setAttribute("aria-hidden","true");
              lift.style.setProperty("--elapsed",(-elapsed)+"ms");
              receipt.append(lift);
            }
          }
        }
        lane.append(receipt);
      }
      rail.append(lane);
    }
    shell.append(rail);
  } else if(board.kind==="company"){
    const previous=root.querySelector(".action-show");
    shell.dataset.phase=s.phaseSerial;
    if(result&&previous&&previous.dataset.phase!==String(s.phaseSerial)&&!s.paused)shell.classList.add("fresh-invoice");
    shell.append(lead,meters(board),headquarters(board),cards(board));
  } else if(board.kind==="studio"){
    const key=[s.room,s.mode,s.phaseSerial].join("/");
    const last=root.querySelector(".action-show");
    shell.dataset.scene=key;
    shell.dataset.game=s.mode;
    shell.append(lead);
    if(board.art){
      const old=last?.dataset.scene===key&&last.querySelector("canvas");
      shell.append(old||painting(board.art,board.replay&&last&&!s.paused));
    }
    shell.append(cards(board));
    if(last&&last.dataset.scene!==key&&!s.paused)shell.classList.add("scene-cut");
  } else shell.append(lead,meters(board),cards(board));
  if(board.progress&&!result)shell.append(element("p","action-progress",board.progress));
  root.replaceChildren(shell);
}

// Normalised, bounded paths keep the two authors independent of screen density.
function painting(layers, replay=false){
  const canvas=element("canvas","studio-ink");
  canvas.width=720;canvas.height=480;
  canvas.setAttribute("aria-label","Original drawing in dark ink, additions in orange");
  const ctx=canvas.getContext("2d");
  function paint(time=5000){
    ctx.clearRect(0,0,720,480);
    ctx.lineWidth=7;ctx.lineCap=ctx.lineJoin="round";
    let ink=false;
    layers.forEach((lines,i)=>{
      const progress=Math.min(1,Math.max(0,(time-(i?3000:0))/2000));
      let left=Math.ceil(progress*lines.reduce((n,l)=>n+l.length,0));
      ctx.strokeStyle=i?"#c34b09":"#152738";
      for(const line of lines){
        if(left<=0)break;
        ink=true;ctx.beginPath();
        ctx.moveTo(line[0][0]*.72,line[0][1]*.48);
        for(const [x,y] of line.slice(0,left))ctx.lineTo(x*.72+.01,y*.48);
        ctx.stroke();left-=line.length;
      }
    });
    if(!ink&&time===5000){
      ctx.font="28px sans-serif";ctx.fillStyle="#545454";ctx.textAlign="center";
      ctx.fillText("Blank sheet",360,240);
    }
  }
  canvas.paint=paint;
  if(replay&&!matchMedia("(prefers-reduced-motion: reduce)").matches){
    const start=performance.now();
    const frame=now=>{
      if(!canvas.isConnected)return;
      paint(Math.min(5000,now-start));
      if(now-start<5000)requestAnimationFrame(frame);
    };
    requestAnimationFrame(frame);
  }else paint();
  return canvas;
}
function studioInput(root,board){
  const key="quippy-studio:"+board.draft;
  let saved;
  try{saved=JSON.parse(sessionStorage.getItem(key))}catch{}
  const store=value=>{try{sessionStorage.setItem(key,JSON.stringify(value))}catch{}};
  const payload={};
  if(board.art&&!board.draw){
    const picture=painting(board.art);
    root.append(picture);
    if(board.art[1]?.length){
      let before=false;
      root.append(button("Before / after","",()=>{before=!before;picture.paint(before?2000:5000)}));
    }
  }
  if(board.write){
    const box=element("textarea","studio-text");
    box.maxLength=160;box.rows=3;box.placeholder=board.write==="optional"?"Optional reason":board.title;
    box.setAttribute("aria-label",board.title);
    payload.text=box.value=typeof saved==="string"?saved:"";
    box.oninput=()=>store(payload.text=box.value);
    root.append(box);
  }
  if(board.draw){
    const paths=payload.paths=Array.isArray(saved)?saved:[];
    const canvas=painting(board.art?[board.art[0],paths]:[paths]);
    const undo=button("Undo","",()=>{paths.pop();refresh()});
    const count=element("strong","studio-count");
    const refresh=()=>{canvas.paint();count.textContent=(board.draw-paths.length)+" strokes left";store(paths)};
    let pointer=null;
    const start=performance.now();
    function move(e){
      if(pointer!==e.pointerId)return;
      const line=paths.at(-1),r=canvas.getBoundingClientRect();
      const norm=x=>Math.max(0,Math.min(1000,Math.round(x*1000)));
      if(line&&line.length<96)line.push([norm((e.clientX-r.left)/r.width),norm((e.clientY-r.top)/r.height),Math.min(120000,Math.round(performance.now()-start))]);
      canvas.paint();
    }
    canvas.style.touchAction="none";
    canvas.onpointerdown=e=>{
      if(pointer!==null||paths.length>=board.draw||root.querySelector("button:disabled"))return;
      pointer=e.pointerId;canvas.setPointerCapture(pointer);paths.push([]);move(e);refresh();
    };
    canvas.onpointermove=move;
    canvas.onlostpointercapture=()=>{pointer=null;refresh()};
    root.append(canvas,count,undo);refresh();
  }
  return payload;
}

// Only trusted drawing instructions are used to build these sets. Dialogue stays in text nodes.
function filmSet(board){
  const set=element("div","film-set");
  set.setAttribute("aria-hidden","true");
  set.dataset.shot=board.shot;
  set.dataset.film=board.beat.split(":")[0];
  const props={Sandwich:"🥪",Umbrella:"☂️",Keychain:"🔑",Teapot:"🫖","Rubber duck":"🦆","Alarm clock":"⏰",Scarf:"🧣",Plant:"🪴","Pizza box":"🍕",Glove:"🧤",Teacup:"☕",Spoon:"🥄",Stapler:"📎",Receipt:"🧾",Mug:"☕",Hat:"🎩",Compass:"🧭","Lunch bag":"🥡"};
  const actor=element("div","film-actor");
  const prop=element("div","film-prop",props[board.prop]||"◆");
  const lamp=element("div","film-lamp");
  set.append(lamp,actor,prop);
  return set;
}
function headquarters(board){
  const tower=element("div","company-tower");
  tower.setAttribute("aria-hidden","true");
  for(const m of board.meters||[]){
    const floor=element("div","company-floor");
    for(let i=0;i<10;i++)floor.append(element("i",i*10<m.value?"lit":""));
    tower.append(floor);
  }
  return tower;
}
