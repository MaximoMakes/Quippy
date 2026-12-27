// Game-show set for the TV: an announcer and one podium per contestant.
const LINES = {
  lobby: ["Contestants, come on down!", "Fresh faces at the podiums. Poor choices to follow."],
  answering: ["Hands on your phones. Go!", "Impress me. It has happened once before."],
  voting: ["Time to judge your friends!", "Vote with your heart. Or your grudge."],
  reveal: ["And the room has spoken!", "Somebody step into the spotlight!"],
  winner_celebration: ["What a show! Take a bow.", "Champions are made. Tonight, so was that."],
};
const CSS = `body{padding-bottom:170px!important}
#set{position:fixed;inset:auto 0 0;height:160px;display:flex;align-items:flex-end;gap:14px;padding:0 16px;z-index:40;pointer-events:none;background:linear-gradient(#0000,#000a 35%)}
#host{width:220px;text-align:center}#bubble{background:#fff;color:#17102d;border-radius:14px;padding:6px 10px;font:800 .85rem system-ui;margin-bottom:6px}
#face{width:56px;height:60px;margin:auto;border-radius:45%;background:#f2c29b;border-top:16px solid #3b2460;position:relative}
#face:before{content:"• •";position:absolute;inset:6px 0 auto;color:#17102d;font:900 1.3rem system-ui}
#face i{position:absolute;left:18px;bottom:9px;width:20px;height:4px;border-radius:9px;background:#7a1f35}
#host.talk #face i{animation:talk .22s infinite alternate}@keyframes talk{to{height:15px}}
#host b{display:block;color:#ffd93d;font:900 .8rem system-ui;letter-spacing:.08em;padding:2px}
#podiums{flex:1;display:flex;justify-content:center;align-items:flex-end;gap:10px}
.pod{flex:0 1 130px;min-width:0;text-align:center;color:#fff;transition:transform .5s;animation:walk 1s ease-out}
@keyframes walk{from{transform:translateX(60vw)}}
.pod .who{height:52px;display:flex;justify-content:center;align-items:flex-end}
.pod .box{background:linear-gradient(#5b3fa8,#241454);border:3px solid #ffd93d;border-bottom:0;border-radius:12px 12px 0 0;padding:6px 4px 10px;font:800 .9rem system-ui;overflow:hidden;white-space:nowrap}
.pod .box strong{display:block;font-size:1.4rem;color:#ffd93d}
.pod.ready .box{border-color:#5dff9b;box-shadow:0 0 18px #5dff9b}
.pod.win{transform:translateY(-22px) scale(1.12)}.pod.win .box{box-shadow:0 0 36px 8px #ffd93d}
.pod.win .who:before{content:"👑";font-size:1.6rem}.pod.cheer .who{animation:hop .4s}@keyframes hop{50%{transform:translateY(-18px)}}
#set.lobby{right:auto;width:56vw;background:none}#set.lobby .pod{animation-duration:.6s}
.action-card{min-height:0!important;align-self:start}.action-show .action-show-heading::before{font-size:2.2rem!important}
@media(prefers-reduced-motion:reduce){.pod,.pod .who,#face i{animation:none!important;transition:none}}`;
export function createStage(avatarHtml) {
  document.head.append(Object.assign(document.createElement("style"), { textContent: CSS }));
  const set = document.createElement("div");
  set.id = "set";
  set.innerHTML = '<div id="host" aria-hidden="true"><div id="bubble"></div><div id="face"><i></i></div><b>CHIP VANTAGE</b></div><div id="podiums"></div>';
  document.body.append(set);
  const host = set.firstElementChild, row = set.lastElementChild, pods = new Map(), before = new Map();
  let key = "", line = "", quiet, winners = new Set();
  const talk = (text) => {
    host.classList.add("talk");
    clearTimeout(quiet);
    quiet = setTimeout(() => host.classList.remove("talk"), Math.min(6000, 600 + text.length * 60));
  };
  return {
    talk,
    line: () => line,
    cheer(name) {
      for (const pod of pods.values()) if (pod.dataset.name === name) { pod.classList.remove("cheer"); void pod.offsetWidth; pod.classList.add("cheer"); }
    },
    update(s) {
      const players = s.players || [];
      set.classList.toggle("lobby", s.phase === "lobby");
      if (`${s.phase}/${s.phaseSerial}` !== key) {
        key = `${s.phase}/${s.phaseSerial}`;
        const bank = LINES[s.phase.replace("final_", "")];
        line = bank ? bank[(s.phaseSerial || 0) % bank.length] : "";
        if (line) { set.querySelector("#bubble").textContent = line; talk(line); }
        // Whoever gained the most since the last scene steps into the spotlight.
        const gains = players.map((p) => [p.id, p.score - (before.get(p.id) ?? p.score)]);
        const top = Math.max(0, ...gains.map((g) => g[1]));
        if (top) winners = new Set(gains.filter((g) => g[1] === top).map((g) => g[0]));
        else if (s.phase === "answering") winners = new Set();
        players.forEach((p) => before.set(p.id, p.score));
      }
      for (const [id, pod] of pods) if (!players.some((p) => p.id === id)) { pod.remove(); pods.delete(id); }
      for (const p of players) {
        let pod = pods.get(p.id);
        if (!pod) {
          pod = document.createElement("div");
          pod.innerHTML = '<div class="who"></div><div class="box"><span></span><strong></strong></div>';
          pod.querySelector(".who").innerHTML = avatarHtml(p.name, p.color, p.customAvatar, 46);
          pod.dataset.name = p.name;
          pod.className = "pod";
          pods.set(p.id, pod);
          row.append(pod);
        }
        pod.querySelector("span").textContent = p.name;
        pod.querySelector("strong").textContent = p.score;
        pod.classList.toggle("ready", s.phase === "answering" && !!s.readyIds?.includes(p.id));
        pod.classList.toggle("win", winners.has(p.id));
      }
    },
  };
}
