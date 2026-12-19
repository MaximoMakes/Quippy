// No server-side media jobs. Audio is captured only after playback, in browser RAM.
const esc = value => String(value??"").replace(/[&<>"']/g, c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
export class HighlightReel {
  constructor(){this.clear();}
  clear(){this.clips=[];this.bytes=0;this.frames=[];this.seen=new Set();}
  observe(s){
    if (s.phase==="lobby" && this.lastPhase!=="lobby") this.clear();
    this.lastPhase=s.phase;
    if (!["reveal","final_reveal","best_quip"].includes(s.phase)) return;
    const key=[s.room,s.roundNum,s.phase,s.matchup?.index,s.phaseSerial].join(":");
    if(this.seen.has(key)) return;
    this.seen.add(key);
    const m=s.matchup;
    if(m) this.frames.push({title:m.prompt,lines:[m.a,m.b].filter(Boolean)});
    else if(s.bestQuip) this.frames.push({title:s.bestQuip.prompt,lines:[s.bestQuip.answer]});
    else if(s.actionBoard?.caption&&s.allowCapture)this.frames.push({title:s.resultTitle,lines:[s.actionBoard.caption]});
    else if(s.extraMode)this.frames.push({title:s.resultTitle||s.prompt,lines:(s.results||[]).map(e=>e.parts?.join(" | ")||e.text).filter(Boolean)});
    else this.frames.push({title:s.finalPrompt,lines:(s.finalEntries||[]).map(e=>e.text)});
    if(this.frames.length>(s.allowCapture?60:30))this.frames.shift();
  }
  clip(buf,type,text){
    if(!(buf instanceof ArrayBuffer)||buf.byteLength>2*1024*1024)return;
    const mime=String(type).split(";")[0];
    if(!["audio/wav","audio/mpeg","audio/ogg","audio/webm","audio/mp4","audio/x-wav"].includes(mime))return;
    this.clips.push({blob:new Blob([buf],{type:mime}),text:String(text).slice(0,400)});
    this.bytes+=buf.byteLength;
    while(this.bytes>16*1024*1024||this.clips.length>40)this.bytes-=this.clips.shift().blob.size;
  }
  async download(){
    const data=await Promise.all(this.clips.map(async c=>{
      const src=await new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(r.result);r.onerror=reject;r.readAsDataURL(c.blob);});
      return '<article><p>'+esc(c.text)+'</p><audio controls preload="none" src="'+esc(src)+'"></audio></article>';
    }));
    const frames=this.frames.map(f=>'<article><h2>'+esc(f.title)+'</h2>'+f.lines.map(l=>'<p>'+esc(l)+'</p>').join("")+'</article>');
    const html='<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Quippy Highlights</title><style>body{max-width:800px;margin:auto;background:#30283e;color:#fff8ea;font:18px system-ui;padding:24px}article{padding:16px;margin:12px 0;background:#4a405b;border-radius:12px}audio{width:100%}h1,h2{color:#f1d98e}</style><h1>QUIPPY! Highlight reel</h1><h2>Memorable matchups</h2>'+frames.join("")+'<h2>Original narration clips</h2>'+data.join("");
    const url=URL.createObjectURL(new Blob([html],{type:"text/html"}));
    const a=document.createElement("a");a.href=url;a.download="quippy-highlights.html";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
}
export class ShowCommentary {
  constructor(){this.lastWinner="";this.streak=0;this.leader="";this.lastKey="";this.callback="";this.usedCallback=false;}
  reaction(s){
    if(s.phase==="lobby"){this.lastWinner="";this.streak=0;this.leader="";this.lastKey="";this.callback="";this.usedCallback=false;return "";}
    if(s.phase==="introduction"&&s.roundNum>1&&this.callback&&!this.usedCallback){
      this.usedCallback=true;return "Let's see if anyone can top this one from earlier: "+this.callback;
    }
    if(s.phase==="reveal"&&s.extraMode){
      const key=[s.room,s.mode,s.roundNum,s.phaseSerial].join(":");
      if(this.lastKey===key)return "";
      this.lastKey=key;
      const leaders=[...(s.players||[])].sort((a,b)=>b.score-a.score);
      const leader=leaders[0]?.id;
      const changed=this.leader&&leader&&leader!==this.leader;
      this.leader=leader;
      if(changed&&!s.noPoints)return "A comeback! The scoreboard just got interesting.";
      if(s.mode==="the_defendant")return s.resultTitle==="GUILTY!"?"Order in the court. That evidence was certainly something.":"The courtroom will never financially recover from this.";
      if(s.mode==="terrible_investments")return "I am legally obligated to say that was not a real investment.";
      if(s.mode==="certified_liar")return "Reality remains considerably stranger than fiction.";
      if(s.mode==="doodle_duel")return "I expect the museum to call any minute now.";
      if(s.mode==="absolute_cinema")return "That is a wrap. Please do not ask about the budget.";
      return "";
    }
    if(s.phase!=="reveal"||!s.matchup)return "";
    const m=s.matchup,key=[s.roundNum,m.index,s.phaseSerial].join(":");
    if(this.lastKey===key)return "";
    this.lastKey=key;
    if(m.votesA===m.votesB){this.streak=0;return m.votesA?"Well, that split the room right down the middle.":"";}
    const name=m.votesA>m.votesB?m.authorA:m.authorB;
    const joke=String(m.votesA>m.votesB?m.a:m.b).trim();
    if(!this.usedCallback&&m.landslide&&joke.length<=120&&!joke.startsWith("[")&&!joke.startsWith("data:"))this.callback=joke;
    this.streak=name===this.lastWinner&&name!=="Anonymous"?this.streak+1:1;
    this.lastWinner=name;
    const leader=[...(s.players||[])].sort((a,b)=>b.score-a.score)[0]?.id;
    const changed=this.leader&&leader&&leader!==this.leader;this.leader=leader;
    if(this.streak===3)return "Three in a row! Somebody is on a roll.";
    if(changed)return "A comeback! The scoreboard just got interesting.";
    if(m.landslide)return "I think we may have underestimated this room.";
    return "";
  }
}
