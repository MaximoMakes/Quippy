// Studio dressing: curtains, marquee, title bumpers and a walk to centre stage.
const CSS = `body.gs{background:radial-gradient(ellipse at 50% 115%,#ffb30055,#0000 55%),radial-gradient(ellipse at 50% -10%,#3b5bff,#150b45 60%,#07031c)!important}
.curtain{position:fixed;top:0;bottom:0;width:4.5vw;z-index:30;pointer-events:none;background:repeating-linear-gradient(90deg,#5c0614,#c1172f 18px,#5c0614 36px);box-shadow:0 0 30px #000}
.curtain.l{left:0;border-radius:0 0 70% 0}.curtain.r{right:0;border-radius:0 0 0 70%}
.gs main,.gs header{margin-inline:5vw}
#bulbs{position:fixed;inset:0 0 auto;height:12px;z-index:45;background:radial-gradient(circle,#fff6b0 3px,#ffb300 5px,#0000 6px) 0 0/28px 12px;animation:chase .5s steps(2) infinite}@keyframes chase{to{background-position:28px 0}}
.gs .action-show-heading h1{color:#ffe45c!important;text-transform:uppercase;font-weight:900;text-shadow:0 4px 0 #a3360a,0 0 26px #ffb300}
.gs .action-card{background:linear-gradient(#2946c9,#101a66)!important;border:3px solid #ffd93d!important;border-radius:14px;box-shadow:0 0 18px #ffb30066,inset 0 0 20px #0006;animation:flip .5s backwards}
.gs .action-card:nth-child(2){animation-delay:.25s}.gs .action-card:nth-child(3){animation-delay:.5s}.gs .action-card:nth-child(n+4){animation-delay:.75s}@keyframes flip{from{transform:rotateX(90deg)}}
#bumper,#walk{position:fixed;inset:0;z-index:60;display:flex;flex-direction:column;align-items:center;justify-content:center;pointer-events:none;text-align:center;font:900 clamp(2.5rem,7vw,6rem) system-ui;color:#ffe45c;text-shadow:0 5px 0 #a3360a}
#bumper{background:repeating-conic-gradient(from 0deg,#2a1680 0 10deg,#1b0d5c 10deg 20deg)}
#walk{background:radial-gradient(ellipse 30% 70% at 50% 55%,#fff8,#000000e6 75%)}
#walk .who{animation:strut 1.2s ease-out}#walk .who>*{transform:scale(3.2);margin:70px 70px 110px}
@keyframes strut{from{transform:translate(-45vw,35vh) scale(.3)}25%,75%{translate:0 -20px}}
@media(prefers-reduced-motion:reduce){#bulbs,#walk .who,.gs .action-card{animation:none}}`;
const TITLES = { answering: "Contestants, ready!", voting: "Time to vote!", reveal: "And the winner is…" };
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
  return (s) => {
    // Sample on one game first.
    const on = s.mode === "court_of_quippy";
    document.body.classList.toggle("gs", on);
    if (on && !document.getElementById("bulbs")) {
      for (const [id, className] of [["bulbs", ""], ["", "curtain l"], ["", "curtain r"]])
        document.body.append(Object.assign(document.createElement("div"), { id, className }));
    }
    if (!on) { document.querySelectorAll("#bulbs,.curtain").forEach((e) => e.remove()); clear(); return; }
    const next = `${s.phase}/${s.phaseSerial}`;
    if (next === key) return;
    key = next;
    clear();
    if (!TITLES[s.phase]) return;
    overlay("bumper", TITLES[s.phase]);
    if (s.phase === "reveal") noise(30, 0.045, 0.08, 220);
    timers.push(setTimeout(() => {
      document.getElementById("bumper")?.remove();
      const pod = document.querySelector("#podiums .pod.win");
      if (s.phase !== "reveal" || !pod) return;
      const walk = overlay("walk", "");
      const who = pod.querySelector(".who").cloneNode(true);
      who.className = "who";
      walk.append(who, `Come on up, ${pod.dataset.name}!`);
      noise(140, 0.022, 0.09, 1500);
      timers.push(setTimeout(clear, 3500));
    }, 1400));
  };
}
