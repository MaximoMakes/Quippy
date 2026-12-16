/**
 * Phase 10 + Custom Voice: Web Audio API 3-channel mixer (music, sfx, narrator) + subtitles.
 * Supports built-in narrator personalities, user-recorded "My Voice" cues, and optional local TTS.
 */
const NARRATOR_LINES = {
  professional: {
    lobby: "Welcome to Quippy! Scan the QR code to join the lobby.",
    intro: "Get ready! A new round is about to begin.",
    answering: "Prompts are out. Give us your funniest answers!",
    voting: "Time to vote! Pick the sharpest quip on the screen.",
    reveal: "Let's see how everyone voted!",
    landslide: "A total landslide! Unanimous crowd favorite!",
    final: "The Last Lash! Everyone answers the final prompt!",
    winner: "And there is your champion! What a match!",
  },
  disappointed: {
    lobby: "Oh, we're doing this again. Fine. Join the room.",
    intro: "New round. Lower your expectations.",
    answering: "Try to actually be funny this time. Clock is ticking.",
    voting: "Please pick the least terrible option.",
    reveal: "Well, those were certainly choices.",
    landslide: "Wow, one of you actually tried. Landslide.",
    final: "Final round. Do try to wake up.",
    winner: "Congratulations, I suppose. Someone won.",
  },
  corporate: {
    lobby: "Onboarding stakeholders into the comedy synergy room.",
    intro: "Initiating next sprint of humor deliverables.",
    answering: "Please submit your Q4 humorous deliverables.",
    voting: "Let's align on the highest-ROI quip.",
    reveal: "Reviewing stakeholder consensus metrics.",
    landslide: "Unanimous executive buy-in! Synergy achieved!",
    final: "Final all-hands alignment round!",
    winner: "Promoted to Chief Comedy Officer!",
  },
  unhinged: {
    lobby: "EVERYBODY GET IN HERE! CHAOS AWAITS!",
    intro: "BRACE YOURSELVES! NEXT ROUND INCOMING!!",
    answering: "TYPE LIKE YOUR LIFE DEPENDS ON IT!!",
    voting: "CHOOSE! NO MERCY! ONLY ONE SURVIVES!",
    reveal: "THE CROWD HAS SPOKEN!!",
    landslide: "TOTAL ANNIHILATION! LANDSLIDE VICTORY!!",
    final: "THE FINAL SHOWDOWN!! NO HOLDING BACK!!",
    winner: "BOW BEFORE THE SUPREME CHAMPION OF COMEDY!!",
  },
  reggie: {
    lobby: "Toronto's finest questionable game show is live! Jump in!",
    intro: "Alright, new round—let's keep the momentum rolling.",
    answering: "Alright folks, cook up something spicy.",
    voting: "Let's see who actually brought the heat.",
    reveal: "Oh, let's see who got the votes!",
    landslide: "Clean sweep! Not even close, baby!",
    final: "Last Lash time—double points on the line!",
    winner: "That's a wrap! Take a bow, legend!",
  },
  custom: {
    lobby: "Welcome to Quippy! Grab your phones, scan the code on the screen, and get ready to prove you're actually funny.",
    intro: "New round starting now!",
    answering: "Time is ticking down—lock in your best answer before it's too late!",
    voting: "Time to vote!",
    reveal: "Ooh, that was a rough matchup...",
    landslide: "Unbelievable! That's a total landslide victory!",
    final: "Final round—The Last Lash!",
    winner: "Give it up for tonight's undisputed Quippy champion!",
  },
};

const PHASE_TO_CUE = {
  lobby: "lobby",
  introduction: "intro",
  answering: "answering",
  voting: "voting",
  reveal: "reveal",
  final_answering: "final",
  winner_celebration: "winner",
};

export class QuippyAudio {
  constructor({ onSubtitle } = {}) {
    this.ctx = null;
    this.enabled = false;
    this.muted = false;
    this.personality = localStorage.getItem("quippy_narrator") || "custom";
    this.onSubtitle = onSubtitle || (() => {});
    this.musicGain = 0.25;
    this.sfxGain = 0.5;
    this.narratorGain = 0.85;
    this._lastPhase = null;
    this._activeVoiceEl = null;
    this._ducked = false;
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
    if (m && this._activeVoiceEl) {
      try { this._activeVoiceEl.pause(); } catch {}
    }
  }

  setPersonality(p) {
    if (NARRATOR_LINES[p]) {
      this.personality = p;
      try { localStorage.setItem("quippy_narrator", p); } catch {}
    }
  }

  _speakBrowser(line) {
    if (!this.enabled || this.muted || !("speechSynthesis" in window)) return;
    try {
      window.speechSynthesis.cancel();
      const u = new SpeechSynthesisUtterance(line);
      u.volume = this.narratorGain;
      window.speechSynthesis.speak(u);
    } catch {}
  }

  async playNarratorCue(cue, fallbackText = "") {
    const bank = NARRATOR_LINES[this.personality] || NARRATOR_LINES.professional;
    const line = fallbackText || bank[cue] || "";
    if (line) this.onSubtitle(line);
    if (!this.enabled || this.muted) return;

    if (this.personality === "custom") {
      try {
        const res = await fetch(`/api/voice/cues/${encodeURIComponent(cue)}`, { cache: "no-store" });
        if (res.ok) {
          const blob = await res.blob();
          const url = URL.createObjectURL(blob);
          if (this._activeVoiceEl) {
            try { this._activeVoiceEl.pause(); } catch {}
          }
          const el = new Audio(url);
          el.volume = this.narratorGain;
          this._activeVoiceEl = el;
          this._ducked = true;
          el.onended = () => {
            this._ducked = false;
            URL.revokeObjectURL(url);
          };
          el.onerror = () => {
            this._ducked = false;
            URL.revokeObjectURL(url);
          };
          await el.play();
          return;
        }
      } catch {}

      // Try optional local voice-cloning TTS endpoint if configured
      if (line) {
        try {
          const ttsRes = await fetch("/api/voice/speak", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ text: line, cue }),
          });
          if (ttsRes.ok && (ttsRes.headers.get("content-type") || "").startsWith("audio/")) {
            const blob = await ttsRes.blob();
            const url = URL.createObjectURL(blob);
            const el = new Audio(url);
            el.volume = this.narratorGain;
            this._activeVoiceEl = el;
            el.onended = () => URL.revokeObjectURL(url);
            await el.play();
            return;
          }
        } catch {}
      }
    }

    if (line) this._speakBrowser(line);
  }

  playTone(freq = 520, dur = 0.12, type = "sine", vol = 0.2) {
    if (!this.enabled || this.muted || !this.ctx) return;
    try {
      const osc = this.ctx.createOscillator();
      const gain = this.ctx.createGain();
      osc.type = type;
      osc.frequency.value = freq;
      const duckScale = this._ducked ? 0.35 : 1.0;
      gain.gain.setValueAtTime(vol * this.sfxGain * duckScale, this.ctx.currentTime);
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
    let cue = PHASE_TO_CUE[phase];
    if (phase === "reveal" && extra.landslide) cue = "landslide";
    if (cue) {
      this.playNarratorCue(cue);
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
