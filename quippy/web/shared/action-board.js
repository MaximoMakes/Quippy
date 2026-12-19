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
      for(const c of opts){const b=button(c.title,c.detail,()=>submit(c.id));b.dataset.actionId=c.id;options.append(b);}
      section.append(options);actions.append(section);
    }
  }
  root.append(actions);
  if(board.kind)root.append(reference);
  setActionDisabled(root,isDisabled);
  if(focusId&&!isDisabled){const b=[...root.querySelectorAll("button")].find(x=>x.dataset.actionId===focusId);b?.focus({preventScroll:true});}
}
export function setActionDisabled(root,disabled) {
  root.querySelectorAll("button, select").forEach(e=>e.disabled=!!disabled);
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
    shot.append(element("div","cinema-caption",board.caption),cards(board));
    shell.append(lead,shot);
  } else if(board.kind==="kitchen"&&board.tickets){
    shell.append(lead,meters(board));
    const rail=element("div","kitchen-rail");
    for(const [i,name] of ["Kitchen","Packing","Dispatch","Delivered"].entries()){
      const lane=element("section","kitchen-lane");lane.append(element("h2","",name));
      for(const t of board.tickets.filter(t=>t.stage===i)){
        const receipt=element("article","kitchen-ticket","Order "+t.id);
        if(t.rush)receipt.append(element("small","","RUSH"));
        if(t.returned&&i!==3)receipt.append(element("small","","RETURN"));
        lane.append(receipt);
      }
      rail.append(lane);
    }
    shell.append(rail);
  } else shell.append(lead,meters(board),cards(board));
  if(board.progress&&!result)shell.append(element("p","action-progress",board.progress));
  root.replaceChildren(shell);
}
