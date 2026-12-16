/**
 * Phase 10: Web Audio API 3-channel mixer (music, sfx, narrator) + subtitles.
 * Works 100% offline with zero external audio dependencies.
 */
const NARRATOR_LINES = {
  professional: {
    lobby: "Welcome to Quippy! Scan the QR code to join the lobby.",
    answering: "Prompts are out. Give us your funniest answers!",
    voting: "Time to vote! Pick the sharpest quip on the screen.",
    reveal_landslide: "A total landslide! Unanimous crowd favorite!",
    winner_celebration: "And there is your champion! What a match!",
  },
  disappointed: {
    lobby: "Oh, we're doing this again. Fine. Join the room.",
    answering: "Try to actually be funny this time. Clock is ticking.",
    voting: "Please pick the least terrible option.",
    reveal_landslide: "Wow, one of you actually tried. Landslide.",
    winner_celebration: "Congratulations, I suppose. Someone won.",
  },
  corporate: {
    lobby: "Onboarding stakeholders into the comedy synergy room.",
    answering: "Please submit your Q4 humorous deliverables.",
    voting: "Let's align on the highest-ROI quip.",
    reveal_landslide: "Unanimous executive buy-in! Synergy achieved!",
    winner_celebration: "Promoted to Chief Comedy Officer!",
  },
  unhinged: {
    lobby: "EVERYBODY GET IN HERE! CHAOS AWAITS!",
    answering: "TYPE LIKE YOUR LIFE DEPENDS ON IT!!",
    voting: "CHOOSE! NO MERCY! ONLY ONE SURVIVES!",
    reveal_landslide: "TOTAL ANNIHILATION! LANDSLIDE VICTORY!!",
    winner_celebration: "BOW BEFORE THE SUPREME CHAMPION OF COMEDY!!",
  },
  reggie: {
    lobby: "Toronto's finest questionable game show is live! Jump in!",
    answering: "Alright folks, cook up something spicy.",
    voting: "Let's see who actually brought the heat.",
    reveal_landslide: "Clean sweep! Not even close, baby!",
    winner_celebration: "That's a wrap! Take a bow, legend!",
  },
};

export class QuippyAudio {
  constructor({ onSubtitle } = {}) {
    this.ctx = null;
    this.enabled = false;
    this.muted = false;
    this.personality = "professional";
    this.onSubtitle = onSubtitle || (() => {});
    this.musicGain = 0.25;
    this.sfxGain = 0.5;
    this.narratorGain = 0.8;
    this._lastPhase = null;
  }

  enable() {
    if (!this.ctx) {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (AC) this.ctx = new AC();
    }
    if (this.ctx && this.ctx.state === "suspended") {
      this.ctx.resume().catch(() => {});
    }
    this.enabled = true;
  }

  setMuted(m) {
    this.muted = m;
  }

  setPersonality(p) {
    if (NARRATOR_LINES[p]) this.personality = p;
  }

  playTone(freq = 520, dur = 0.12, type = "sine", vol = 0.2) {
    if (!this.enabled || this.muted || !this.ctx) return;
    try {
      const osc = this.ctx.createOscillator();
      const gain = this.ctx.createGain();
      osc.type = type;
      osc.frequency.value = freq;
      gain.gain.setValueAtTime(vol * this.sfxGain, this.ctx.currentTime);
      gain.gain.exponentialRampToValueAtTime(0.001, this.ctx.currentTime + dur);
      osc.connect(gain);
      gain.connect(this.ctx.destination);
      osc.start();
      osc.stop(this.ctx.currentTime + dur);
    } catch {}
  }

  onPhaseChange(phase, extra = {}) {
    if (phase === this._lastPhase) return;
    this._lastPhase = phase;
    const bank = NARRATOR_LINES[this.personality] || NARRATOR_LINES.professional;
    let key = phase;
    if (phase === "reveal" && extra.landslide) key = "reveal_landslide";
    const line = bank[key];
    if (line) {
      this.onSubtitle(line);
      if (this.enabled && !this.muted && "speechSynthesis" in window) {
        try {
          window.speechSynthesis.cancel();
          const u = new SpeechSynthesisUtterance(line);
          u.volume = this.narratorGain;
          window.speechSynthesis.speak(u);
        } catch {}
      }
    }
    if (phase === "reveal" && extra.landslide) {
      this.playTone(523.25, 0.12, "triangle", 0.3);
      setTimeout(() => this.playTone(659.25, 0.12, "triangle", 0.3), 110);
      setTimeout(() => this.playTone(783.99, 0.22, "triangle", 0.35), 220);
    } else if (phase === "answering" || phase === "voting") {
      this.playTone(440, 0.1, "sine", 0.2);
    }
  }
}
