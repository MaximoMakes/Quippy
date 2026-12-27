// Every game gets its own set, title cards and finale.
// [set, sky, deep, trim, writing, voting, reveal, winner walk-up, whole-cast finale, drum pitch]
const THEMES = {
  classic: ["curtain","#3b5bff","#150b45","#ffd93d","Think fast!","Head to head!","","{n} takes the crown!","Take a bow!",220],
  player_prompts: ["curtain","#c13cae","#2b0b3d","#8ff7ff","You write the show!","Your jokes, your jury!","","{n} runs this room!","Writers, take a bow!",260],
  court_of_quippy: ["curtain","#3b5bff","#150b45","#ffd93d","All rise!","The jury will decide!","The verdict is…","Approach the bench, {n}!","Court adjourned!",160],
  the_defendant: ["beams","#8a3b1d","#1d0b06","#ff8a5c","Sketch artists, ready!","Pick them out of the lineup!","The culprit is…","Step out of the lineup, {n}!","Case closed!",180],
  quippy_news: ["ticker","#b3122e","#12060c","#ffffff","We're live in 3… 2…","Viewers, phone in!","Story of the night…","{n}, your Pulitzer awaits!","That's the news!",500],
  breaking_news: ["ticker","#d21f1f","#200303","#ffe45c","BREAKING NEWS","Which story runs?","Just in…","{n} makes the front page!","Stop the presses!",420],
  absolute_cinema: ["curtain","#7a1020","#120307","#f4c542","Lights, camera…","The academy votes!","And the award goes to…","{n}, give your speech!","Roll the credits!",140],
  doodle_duel: ["frame","#1f8a70","#06231d","#ffb347","Brushes up!","Art critics, judge!","The masterpiece is…","Unveiling {n}!","Gallery closed!",350],
  bluff_battle: ["beams","#0f6b3c","#03190e","#ff7ad9","Poker faces on!","Call the bluff!","Cards on the table…","{n} fooled you all!","Everybody folds!",300],
  certified_liar: ["beams","#6b1d6b","#170517","#ffa0a0","Get your story straight!","Who's lying?","The truth is…","{n}, certified fibber!","Lie detectors off!",280],
  the_impostor: ["beams","#23306b","#02030c","#c59bff","Trust nobody.","Point the finger!","Unmasking…","{n} steps out of the shadows!","Suspects, step forward!",110],
  loose_ends: ["frame","#35556e","#08131c","#9ad1ff","Open the case file!","Connect the clues!","The answer was…","Detective {n}, front and centre!","The whole squad, step up!",170],
  black_box: ["grid","#0b5d4a","#01110d","#7dffb3","Experiment starting!","Record your theory!","Opening the box…","Eureka, {n}!","Lab team, take a bow!",600],
  disaster_department: ["grid","#8a5a00","#1a0f00","#ffcc00","ALARM! Stations!","Emergency vote!","Damage report…","Hero of the hour: {n}!","Survivors, assemble!",120],
  understaffed: ["ticker","#0d6e8c","#04202a","#ffd1f0","Clock in!","Staff meeting!","Performance review…","Employee of the month: {n}!","Shift over!",240],
  absolute_chaos: ["beams","#7b2ff7","#14032e","#ff5d73","CHAOS!","Choose your doom!","The dust settles…","{n} survived!","Everyone onto the stage!",200],
  chain_reaction: ["grid","#0b6e75","#021a1d","#6fe3e1","Light the fuse!","Pick a link!","Watch it go…","{n} set it off!","The whole chain, bow!",380],
  context_collapse: ["frame","#2e6b3a","#08160b","#b9f2bc","Forget the context!","Which makes less sense?","Put back together…","{n} broke reality!","Reality restored!",330],
  terrible_investments: ["ticker","#14641f","#031406","#8ee26b","Pitch the sharks!","Invest your pretend fortune!","Markets close at…","Tycoon {n}, step up!","Bankruptcy for all!",450],
  deal_room: ["curtain","#8a6a1f","#1c1303","#f4c97a","Open the briefcases!","Deal or betray?","The deal is…","{n} closed it!","Shake hands, everyone!",150],
  hive_mind: ["grid","#b57b00","#241600","#ffd93d","Think as one!","Read their minds!","The hive says…","Queen bee: {n}!","The swarm takes a bow!",520],
};
const CSS = `body.gs{background:radial-gradient(ellipse at 50% 115%,color-mix(in srgb,var(--trim) 35%,transparent),#0000 55%),radial-gradient(ellipse at 50% -10%,var(--sky),var(--deep) 65%,#05030f)!important}
.gs main,.gs header{margin-inline:5vw}
#decor{position:fixed;inset:0;z-index:30;pointer-events:none}
.decor-curtain #decor{background:linear-gradient(90deg,#000a,#0000 4.5vw calc(100% - 4.5vw),#000a),repeating-linear-gradient(90deg,#5c0614,#c1172f 18px,#5c0614 36px);mask:linear-gradient(90deg,#000 4.5vw,#0000 4.5vw calc(100% - 4.5vw),#000 0)}
.decor-ticker #decor{inset:0 0 auto;height:14px;background:repeating-linear-gradient(115deg,var(--trim) 0 24px,var(--sky) 24px 48px);animation:run 1s linear infinite}@keyframes run{to{background-position:200px 0}}
.decor-beams #decor{background:conic-gradient(from 150deg at 15% -5%,#0000,#fff3 12deg,#0000 24deg),conic-gradient(from 185deg at 85% -5%,#0000,#fff3 12deg,#0000 24deg);animation:sweep 3s ease-in-out infinite alternate}@keyframes sweep{to{transform:translateX(6vw)}}
.decor-grid #decor{background:linear-gradient(var(--trim) 1px,#0000 1px) 0 0/48px 48px,linear-gradient(90deg,var(--trim) 1px,#0000 1px) 0 0/48px 48px;opacity:.14}
.decor-frame #decor{border:18px ridge var(--trim);z-index:45}
.gs .action-show-heading h1{color:var(--trim)!important;text-transform:uppercase;font-weight:900;text-shadow:0 4px 0 #000a,0 0 26px var(--sky)}
.gs .action-card{background:linear-gradient(var(--sky),var(--deep))!important;border:3px solid var(--trim)!important;border-radius:14px;animation:flip .5s backwards}
.gs .action-card:nth-child(2){animation-delay:.25s}.gs .action-card:nth-child(n+3){animation-delay:.5s}@keyframes flip{from{transform:rotateX(90deg)}}
.gs .pod:not(.ready):not(.win) .box{border-color:var(--trim);background:linear-gradient(var(--sky),var(--deep))}.gs #face{border-top-color:var(--sky)}
#bumper,#walk{position:fixed;inset:0;z-index:60;display:flex;flex-direction:column;align-items:center;justify-content:center;pointer-events:none;text-align:center;padding:0 5vw;font:900 clamp(2.5rem,6vw,5.5rem) system-ui;color:var(--trim);text-shadow:0 5px 0 #000c}
#bumper{background:repeating-conic-gradient(var(--sky) 0 10deg,var(--deep) 10deg 20deg)}
#walk{background:radial-gradient(ellipse 45% 70% at 50% 55%,#fff6,#000000e8 75%)}
#walk .cast{display:flex;justify-content:center;flex-wrap:wrap}#walk .who{animation:strut 1.2s ease-out}#walk .who>*{transform:scale(3);margin:60px 55px 100px}
#walk .many .who>*{transform:scale(1.4);margin:16px}
body.roster{padding-bottom:64px!important}.roster .action-show{zoom:.75}.roster #set{height:56px}.roster #host{display:none}.roster .pod .who{display:none}
.roster .pod .box{display:flex;justify-content:center;align-items:center;gap:8px;padding:4px}.roster .pod .box strong{font-size:1rem}
@keyframes strut{from{transform:translate(-45vw,35vh) scale(.3)}25%,75%{translate:0 -20px}}
@media(prefers-reduced-motion:reduce){#decor,#walk .who,.gs .action-card{animation:none!important}}`;
export function createGameShow(audible) {
  document.head.append(Object.assign(document.createElement("style"), { textContent: CSS }));
  let key = "", ctx, timers = [];
  const clear = () => { timers.forEach(clearTimeout); timers = []; document.querySelectorAll("#bumper,#walk").forEach((e) => e.remove()); };
  const overlay = (id, text) => {
    const el = Object.assign(document.createElement("div"), { id });
    el.textContent = text;
    document.body.append(el);
    return el;
  };
  // Synthesised drumroll and applause, so there are no audio files to license.
  const noise = (hits, gap, length, freq) => {
    if (!audible()) return;
    ctx ||= new AudioContext();
    if (ctx.state !== "running") { ctx.resume(); return; }
    const buf = ctx.createBuffer(1, ctx.sampleRate * length, ctx.sampleRate), d = buf.getChannelData(0);
    for (let i = 0; i < d.length; i++) d[i] = (Math.random() * 2 - 1) * (1 - i / d.length) ** 2;
    const filter = new BiquadFilterNode(ctx, { type: "bandpass", frequency: freq }), gain = new GainNode(ctx, { gain: 0.25 });
    filter.connect(gain).connect(ctx.destination);
    for (let i = 0; i < hits; i++) {
      const src = new AudioBufferSourceNode(ctx, { buffer: buf });
      src.connect(filter);
      src.start(ctx.currentTime + i * gap + Math.random() * 0.02);
    }
  };
  const show = (theme, scored, reveal) => {
    const pods = [...document.querySelectorAll("#podiums .pod")];
    const winners = scored ? pods.filter((p) => p.classList.contains("win")) : [];
    const cast = winners.length ? winners : pods;
    if (!cast.length) return;
    const walk = overlay("walk", "");
    const row = Object.assign(document.createElement("div"), { className: cast.length > 3 ? "cast many" : "cast" });
    for (const pod of cast) row.append(pod.querySelector(".who").cloneNode(true));
    const line = winners.length ? theme[7].replace("{n}", winners.map((p) => p.dataset.name).join(" and ")) : theme[8];
    walk.append(row, line);
    noise(140, 0.022, 0.09, 1500);
    timers.push(setTimeout(clear, reveal ? 3500 : 5000));
  };
  return (s) => {
    const theme = THEMES[s.mode] || THEMES.classic;
    document.body.className = document.body.className.replace(/ ?\b(gs|decor-\w+)\b/g, "");
    document.body.classList.add("gs", "decor-" + theme[0]);
    ["--sky", "--deep", "--trim"].forEach((name, i) => document.body.style.setProperty(name, theme[i + 1]));
    if (!document.getElementById("decor")) document.body.append(Object.assign(document.createElement("div"), { id: "decor" }));
    // Board-heavy co-op games need the floor space: slim crew roster, no podium set.
    document.body.classList.toggle("roster", ["disaster_department", "understaffed"].includes(s.mode));
    const next = `${s.mode}/${s.phase}/${s.phaseSerial}`;
    if (next === key) return;
    key = next;
    clear();
    const phase = s.phase.replace("final_", "");
    // Head-to-head games reveal after every matchup, so their walk-up waits for the finale.
    const duel = s.mode === "classic" || s.mode === "player_prompts";
    if (phase === "winner_celebration") return show(theme, true, false);
    const text = theme[{ answering: 4, voting: 5, reveal: 6 }[phase]];
    if (!text) return;
    overlay("bumper", text);
    if (phase === "reveal") noise(30, 0.045, 0.08, theme[9]);
    timers.push(setTimeout(() => {
      document.getElementById("bumper")?.remove();
      if (phase === "reveal" && !duel) show(theme, true, true);
    }, 1400));
  };
}
