// Shared, local game catalogue. The API remains authoritative about available modes.
export const MODE_ART = {
 classic:["QUIP!","Classic Quippy","The original comedy showdown — choose from the entire prompt collection.","speech","#655178","#f3d98b"],
 player_prompts:["YOUR TURN","Player Prompts","You write the questions. Everyone else brings the chaos.","pencil","#466b70","#e6cda0"],
 court_of_quippy:["THE COURT","The Court of Quippy","Absurd cases. Two arguments. One ridiculous verdict.","court","#542c31","#e7c38a"],
 context_collapse:["CONTEXT / COLLAPSE","Context Collapse","Three writers. One spectacular misunderstanding.","chain","#273756","#b9f2bc"],
 quippy_news:["QNN","Quippy News Network","Breaking news from an entirely fictional world.","news","#233b61","#ffb4a8"],
 the_defendant:["ON TRIAL","The Defendant","Two legal sides, surprise jury exhibits, rebuttals, and a neutral verdict.","court","#694535","#e7c38a"],
 terrible_investments:["BAD IDEAS","Terrible Investments","Pitch, sabotage, pivot, then split three chips among rival companies.","chart","#355e4c","#d4eda7"],
 certified_liar:["TRUE?","Certified Liar","Fact-check claims, build a streak, and spend only two high-stakes chips.","speech","#55466c","#f4bf9b"],
 absolute_cinema:["TAKE ONE","Absolute Cinema","Co-write three films and hear the host perform them.","film","#42405c","#ffcb83"],
 breaking_news:["EXTRA!","Breaking News","Race the deadline: exact word counts and mandatory keywords.","news","#493955","#ffc5c5"],
 doodle_duel:["DRAW!","Doodle Duel","Draw secret subjects and decode a rival’s mystery artwork.","pencil","#4b657a","#f9ddad"],
 absolute_chaos:["CHAOS!","Absolute Chaos","Four strategy games: minority rule, heist, lone wolf, and swarm.","chain","#634267","#e0c4fa"],
 bluff_battle:["BLUFF BATTLE","Bluff Battle","Plant phony facts, catch the real answer, fool the room.","speech","#142f50","#7ce3e6"],
 the_impostor:["IMPOSTOR","The Impostor","One undercover player. Two clue rounds, one suspect ballot, one last guess.","court","#3f2723","#ffbb66"],
 chain_reaction:["CHAIN REACTION","Chain Reaction","Four blind writers. Reconstruct the original opening from a mystery ending.","chain","#642843","#ffd1a1"]
};
const shapes={
 speech:'<path d="M12 16H88V58H52L37 76V58H12Z" fill="none" stroke="currentColor" stroke-width="5" stroke-linejoin="round"/><path d="M26 32H74M26 43H60" stroke="currentColor" stroke-width="4" stroke-linecap="round"/>',
 pencil:'<path d="M22 66L30 44 65 9 85 29 50 64 22 66Z" fill="none" stroke="currentColor" stroke-width="5"/><path d="M30 44L50 64M59 15L79 35M19 77H87" stroke="currentColor" stroke-width="4"/>',
 court:'<path d="M50 12L9 33H91Z M18 39V68M39 39V68M61 39V68M82 39V68M10 72H90M5 79H95" fill="none" stroke="currentColor" stroke-width="5" stroke-linejoin="round"/>',
 chain:'<rect x="6" y="11" width="48" height="35" rx="6" fill="none" stroke="currentColor" stroke-width="4"/><rect x="46" y="39" width="48" height="35" rx="6" fill="none" stroke="currentColor" stroke-width="4"/><path d="M17 23H43M17 33H36M58 51H83M58 61H77" stroke="currentColor" stroke-width="3"/>',
 news:'<rect x="10" y="12" width="80" height="62" rx="4" fill="none" stroke="currentColor" stroke-width="4"/><path d="M18 25H82M18 34H45V58H18ZM54 36H81M54 47H81M54 58H81" fill="none" stroke="currentColor" stroke-width="4"/>',
 chart:'<path d="M12 10V75H93M25 26L43 45 61 37 85 65M70 65H85V50" fill="none" stroke="currentColor" stroke-width="5" stroke-linejoin="round"/>',
 film:'<rect x="9" y="18" width="82" height="56" rx="4" fill="none" stroke="currentColor" stroke-width="4"/><path d="M9 30H91M25 18L34 30M47 18L56 30M69 18L78 30M40 40L64 53 40 66Z" fill="none" stroke="currentColor" stroke-width="4"/>'
};
export function modeInfo(id){return MODE_ART[id]||["QUIPPY","Quippy","Party game","speech","#655178","#f3d98b"];}
export function applyMode(id){const mode=Object.hasOwn(MODE_ART,id)?id:"classic";document.documentElement.dataset.gameMode=mode;return modeInfo(mode);}
export function mountGallery(root,select,modes,onChoose){
 const order=["classic","player_prompts","court_of_quippy","context_collapse","quippy_news"];
 root.replaceChildren();
 for(const m of [...modes].sort((a,b)=>(order.indexOf(a.id)<0?99:order.indexOf(a.id))-(order.indexOf(b.id)<0?99:order.indexOf(b.id)))){
  const [short,name,desc,icon,bg,ink]=modeInfo(m.id);
  const button=document.createElement("button");button.type="button";button.className="mode-tile";
  button.dataset.mode=m.id;button.style.setProperty("--tile-bg",bg);button.style.setProperty("--tile-ink",ink);
  button.setAttribute("aria-pressed","false");
  const art=document.createElement("div");art.className="mode-tile-art";
  art.innerHTML='<svg viewBox="0 0 100 88" aria-hidden="true">'+shapes[icon]+'</svg>';
  const title=document.createElement("strong");title.textContent=short;art.append(title);
  const info=document.createElement("div");info.className="mode-tile-info";
  const h=document.createElement("strong");h.textContent=m.name||name;
  const detail=document.createElement("span");detail.textContent=MODE_ART[m.id]?desc:m.description||desc;
  const count=document.createElement("small");count.textContent=(m.min_players||3)+"–"+(m.max_players||64)+" players";
  info.append(h,detail,count);button.append(art,info);
  button.onclick=()=>{select.value=m.id;syncGallery(root,m.id);onChoose?.(m.id);};
  root.append(button);
 }
 syncGallery(root,select.value);
}
export function syncGallery(root,id,disabled=false){
 for(const tile of root.querySelectorAll(".mode-tile")){tile.setAttribute("aria-pressed",String(tile.dataset.mode===id));tile.disabled=disabled;}
}
