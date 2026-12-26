// Live reactions from phones, plus confetti for winners.
export const REACTIONS = ["😂", "🔥", "💀", "👏", "🍅"];
const still = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
function fly(emoji, name, up) {
  if (document.querySelectorAll(".fx").length > 90) return;
  const el = document.createElement("span");
  el.className = "fx";
  el.textContent = emoji;
  if (name) { const tag = document.createElement("small"); tag.textContent = name; el.append(tag); }
  el.style.cssText = `position:fixed;left:${5 + Math.random() * 88}vw;${up ? "bottom" : "top"}:-10px;z-index:99;pointer-events:none;text-align:center;font-size:${up ? 3.5 : 2}rem`;
  el.querySelector("small")?.setAttribute("style", "display:block;font-size:.85rem;font-weight:800");
  document.body.append(el);
  el.animate([{ transform: "translateY(0) rotate(0)", opacity: 1 }, { transform: `translateY(${up ? -75 : 105}vh) rotate(${Math.random() * 90 - 45}deg)`, opacity: 0 }],
    { duration: 2200 + Math.random() * 1200, easing: "ease-out", fill: "forwards" }).onfinish = () => el.remove();
}
export const floatReaction = (emoji, name) => { if (!still()) fly(emoji, name, true); };
let celebrated = "";
export function celebrate(state) {
  const key = `${state.room}/${state.phaseSerial}`;
  if (still() || key === celebrated || !/winner|wipeout/i.test(state.resultTitle || "") || state.phase !== "reveal") return;
  celebrated = key;
  for (let i = 0; i < 60; i++) setTimeout(() => fly(["🎉", "✨", "🎊", "⭐"][i % 4], "", false), i * 25);
}
export function reactionBar(socket) {
  if (document.getElementById("reactBar")) return;
  const bar = document.createElement("div");
  bar.id = "reactBar";
  bar.style.cssText = "position:fixed;left:0;right:0;bottom:0;display:flex;justify-content:center;gap:8px;padding:8px 8px calc(8px + env(safe-area-inset-bottom));z-index:50";
  for (const emoji of REACTIONS) {
    const b = document.createElement("button");
    b.type = "button"; b.textContent = emoji; b.setAttribute("aria-label", "React " + emoji);
    b.style.cssText = "width:56px;height:52px;padding:0;font-size:1.6rem";
    b.onclick = () => socket.send("react", { emoji });
    bar.append(b);
  }
  document.body.style.paddingBottom = "80px";
  document.body.append(bar);
}
