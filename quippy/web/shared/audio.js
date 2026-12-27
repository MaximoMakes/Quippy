/**
 * Phase 10 + Custom Voice + Phase Music + Answer Narration:
 * Web Audio API 3-channel mixer (procedural phase music, sfx, narrator) + subtitles.
 * Supports built-in narrator personalities, user-recorded "My Voice" cues,
 * Pocket TTS / local TTS synthesis, and sequential player answer narration.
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
  sidekick: {
    lobby: "Hey, everyone. I'm Sidekick. My job is to read the jokes. Yours is to make me regret taking this job.",
    intro: "New round. New opportunities to make questionable choices. Let's get into it.",
    answering: "Think of something funny. Overthinking it is technically my department.",
    voting: "Two answers. One decision. This is where the scientific method breaks down.",
    reveal: "Well, the results are in. That was certainly a decision.",
    landslide: "Unanimous. Apparently we have discovered the optimal joke.",
    final: "One last prompt. Big fella, this is your moment.",
    winner: "Congratulations! You have officially outperformed everyone at being ridiculous.",
  },
  rfk: {"lobby": "Welcome to Quippy. Let's see what this room can come up with.", "intro": "A fresh challenge. Pay attention to the details.", "answering": "You have time to make a good decision. Or a very funny one.", "voting": "The decision is yours. Cast your vote.", "reveal": "Here is how the room decided.", "landslide": "Well, that is a remarkably decisive result.", "final": "One last challenge remains.", "winner": "Congratulations to our champion. And thank you for playing."},
  quipity: {
    lobby: "Oh, hello there! I'm Quipity. Come on in. We're going to have such a wonderfully silly time!",
    intro: "Ready for a little mischief? Here comes the next round!",
    answering: "Think of something funny! Something a little unexpected. Go on!",
    voting: "Ooh! Which one tickles your funny bone? You decide!",
    reveal: "And the winner is... oh, how delightful!",
    landslide: "Oh my! A clean sweep. You absolute menace!",
    final: "One more little challenge. Make me laugh!",
    winner: "Ta-da! Our champion of chaos. Aren't you clever!",
  },
  gamer: {
    lobby: "Welcome, everybody! Tonight's challenge is to make the most ridiculous joke imaginable.",
    intro: "Okay. Here we go. This is going to get interesting.",
    answering: "Think carefully. Or don't. The chaos is entirely up to you.",
    voting: "Oh boy. Let's see what you came up with.",
    reveal: "And the moment of truth is here.",
    landslide: "What an absolutely ridiculous clean sweep!",
    final: "One last challenge. Everything is on the line.",
    winner: "Incredible. Give it up for our champion!",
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
  final_voting: "voting",
  final_reveal: "reveal",
  winner_celebration: "winner",
};

const MUSIC_THEMES = {
  lobby: {
    stepMs: 280,
    wave: "triangle",
    notes: [261.63, 329.63, 392.0, 493.88, 349.23, 440.0, 523.25, 440.0],
    bass: [130.81, 0, 174.61, 0, 196.0, 0, 130.81, 0],
  },
  introduction: {
    stepMs: 230,
    wave: "triangle",
    notes: [329.63, 392.0, 523.25, 659.25, 587.33, 493.88, 523.25, 0],
    bass: [130.81, 130.81, 196.0, 196.0],
  },
  answering: {
    stepMs: 240,
    urgentStepMs: 175,
    wave: "sine",
    notes: [392.0, 440.0, 493.88, 440.0, 392.0, 329.63, 349.23, 392.0],
    bass: [196.0, 0, 146.83, 0, 164.81, 0, 146.83, 0],
  },
  voting: {
    stepMs: 260,
    urgentStepMs: 185,
    wave: "triangle",
    notes: [293.66, 349.23, 440.0, 349.23, 329.63, 392.0, 493.88, 392.0],
    bass: [146.83, 0, 164.81, 0, 174.61, 0, 196.0, 0],
  },
  reveal: {
    stepMs: 220,
    wave: "triangle",
    notes: [523.25, 659.25, 783.99, 659.25, 587.33, 698.46, 880.0, 783.99],
    bass: [130.81, 0, 196.0, 0, 174.61, 0, 196.0, 0],
  },
  celebration: {
    stepMs: 200,
    wave: "triangle",
    notes: [523.25, 659.25, 783.99, 1046.5, 783.99, 880.0, 1046.5, 0],
    bass: [130.81, 196.0, 261.63, 196.0],
  },
};

function themeForPhase(phase) {
  if (phase === "answering" || phase === "final_answering") return MUSIC_THEMES.answering;
  if (phase === "voting" || phase === "final_voting") return MUSIC_THEMES.voting;
  if (phase === "reveal" || phase === "final_reveal") return MUSIC_THEMES.reveal;
  if (phase === "best_quip" || phase === "winner_celebration") return MUSIC_THEMES.celebration;
  if (phase === "introduction" || phase === "scoreboard") return MUSIC_THEMES.introduction;
  return MUSIC_THEMES.lobby;
}

function normalizeForSpeech(text) {
  return String(text || "")
    .replace(/_+/g, " blank ")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, 400);
}

// One retry and a hard deadline, so a stalled request cannot freeze narration.
async function requestSpeech(body) {
  for (let attempt = 0; attempt < 2; attempt += 1) {
    try {
      const res = await fetch("/api/voice/speak", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body), signal: AbortSignal.timeout?.(20000),
      });
      if (res.ok && (res.headers.get("content-type") || "").startsWith("audio/")) return res;
      if (res.status >= 400 && res.status < 500) return res;
    } catch (err) {
      if (attempt || err.name === "TimeoutError") throw err;
    }
    if (!attempt) await new Promise((r) => setTimeout(r, 700));
  }
  return new Response(null, { status: 503 });
}

function chunkTextForSpeech(text, maxLen = 180) {
  const clean = normalizeForSpeech(text);
  if (!clean) return [];
  if (clean.length <= maxLen) return [clean];
  const chunks = [];
  let rest = clean;
  while (rest.length > maxLen) {
    let split = rest.lastIndexOf(". ", maxLen);
    if (split < 40) split = rest.lastIndexOf(", ", maxLen);
    if (split < 40) split = rest.lastIndexOf(" ", maxLen);
    if (split < 20) split = maxLen;
    chunks.push(rest.slice(0, split + 1).trim());
    rest = rest.slice(split + 1).trim();
  }
  if (rest) chunks.push(rest);
  return chunks;
}

export class QuippyAudio {
  constructor({ onSubtitle, onClip } = {}) {
    this.ctx = null;
    this.enabled = false;
    this.muted = false;
    this.musicMuted = false;
    this.readAnswersEnabled = localStorage.getItem("quippy_read_answers") !== "0";
    const savedPers = localStorage.getItem("quippy_narrator");
    this.personality = (savedPers && (NARRATOR_LINES[savedPers] || savedPers === "duo")) ? savedPers : "custom";
    this.onSubtitle = onSubtitle || (() => {});
    this.onClip = onClip || (() => {});
    this.soundtrack = localStorage.getItem("quippy_soundtrack") || "classic";
    this.musicGain = 0.16;
    this.sfxGain = 0.5;
    this.narratorGain = 0.9;
    this._lastPhase = null;
    this._lastTickSec = null;
    this._activeVoiceEl = null;
    this._activeSourceNode = null;
    this._ducked = false;
    this._musicGainNode = null;
    this._narratorGainNode = null;
    this._musicTimer = null;
    this._musicStep = 0;
    this._musicUrgent = false;
    this._speechSeqToken = 0;
    this._cuePromise = Promise.resolve();
    this._speechPrimed = false;
    this._voices = [];
    this._voiceSession = {};

    if ("speechSynthesis" in window) {
      try {
        this._voices = window.speechSynthesis.getVoices() || [];
        window.speechSynthesis.onvoiceschanged = () => {
          try { this._voices = window.speechSynthesis.getVoices() || []; } catch {}
        };
      } catch {}
    }
  }

  enable() {
    if (!this.ctx) {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (AC) {
        this.ctx = new AC();
        this._musicGainNode = this.ctx.createGain();
        this._musicGainNode.gain.value = this._targetMusicGain();
        this._musicGainNode.connect(this.ctx.destination);

        this._narratorGainNode = this.ctx.createGain();
        this._narratorGainNode.gain.value = this.narratorGain;
        this._narratorGainNode.connect(this.ctx.destination);
      }
    }
    if (this.ctx && this.ctx.state === "suspended") {
      this.ctx.resume().catch(() => {});
    }

    // Prime browser speechSynthesis within user gesture so later async speak() works
    if (!this._speechPrimed && "speechSynthesis" in window) {
      this._speechPrimed = true;
      try {
        window.speechSynthesis.resume();
        this._voices = window.speechSynthesis.getVoices() || this._voices;
        const prime = new SpeechSynthesisUtterance("");
        prime.volume = 0;
        window.speechSynthesis.speak(prime);
      } catch {}
    }

    this.enabled = true;
    this._syncVoiceSession();
    this._updateMusicGain();
    this._startMusicLoop();
  }

  _targetMusicGain() {
    if (!this.enabled || this.muted || this.musicMuted) return 0;
    return this._ducked ? this.musicGain * 0.16 : this.musicGain;
  }

  _updateMusicGain() {
    if (!this.ctx || !this._musicGainNode) return;
    const now = this.ctx.currentTime;
    this._musicGainNode.gain.cancelScheduledValues(now);
    this._musicGainNode.gain.setTargetAtTime(this._targetMusicGain(), now, 0.08);
  }

  _setDucked(d) {
    this._ducked = d;
    this._updateMusicGain();
  }

  setMuted(m) {
    this.muted = m;
    if (m) this.cancelSpeech();
    this._syncVoiceSession();
    this._updateMusicGain();
  }

  setMusicMuted(m) {
    this.musicMuted = m;
    this._updateMusicGain();
  }

  setReadAnswersEnabled(enabled) {
    this.readAnswersEnabled = Boolean(enabled);
    try { localStorage.setItem("quippy_read_answers", this.readAnswersEnabled ? "1" : "0"); } catch {}
    if (!this.readAnswersEnabled) {
      this.cancelSpeech();
    }
  }

  setPersonality(p) {
    if (NARRATOR_LINES[p] || p === "duo") {
      if (p !== this.personality) this.cancelSpeech();
      this.personality = p;
      try { localStorage.setItem("quippy_narrator", p); } catch {}
      this._syncVoiceSession();
    }
  }

  cancelSpeech() {
    this._speechSeqToken += 1;
    const finish = this._activePlaybackDone;
    if (this._activeSourceNode) {
      try {
        this._activeSourceNode.onended = null;
        this._activeSourceNode.stop();
        this._activeSourceNode.disconnect();
      } catch {}
      this._activeSourceNode = null;
    }
    if (this._activeVoiceEl) {
      try {
        this._activeVoiceEl.onended = null;
        this._activeVoiceEl.onerror = null;
        this._activeVoiceEl.pause();
      } catch {}
      this._activeVoiceEl = null;
    }
    if ("speechSynthesis" in window) {
      try { window.speechSynthesis.cancel(); } catch {}
    }
    if (finish) finish(false);
    this._setDucked(false);
  }

  _startMusicLoop() {
    if (this._musicTimer) return;
    const stepFn = () => {
      this._musicTimer = null;
      if (!this.enabled) return;
      const base = themeForPhase(this._lastPhase || "lobby");
      const theme = this.soundtrack === "arcade" ? {...base,wave:"square",stepMs:base.stepMs*.85,notes:base.notes.map(n=>n*1.5)} :
        this.soundtrack === "late-night" ? {...base,wave:"sine",stepMs:base.stepMs*1.35,notes:base.notes.map(n=>n*.75)} : base;
      const interval = (this._musicUrgent && theme.urgentStepMs) ? theme.urgentStepMs : theme.stepMs;

      if (this.ctx && this._musicGainNode && !this.muted && !this.musicMuted) {
        const now = this.ctx.currentTime;
        const note = theme.notes[this._musicStep % theme.notes.length];
        const bass = theme.bass[this._musicStep % theme.bass.length];
        if (note > 0) {
          this._playMusicVoice(note * (this._musicUrgent ? 1.05946 : 1), theme.wave, 0.16, 0.35, now);
        }
        if (bass > 0) {
          this._playMusicVoice(bass, "sine", 0.22, 0.45, now);
        }
        this._musicStep += 1;
      }
      this._musicTimer = setTimeout(stepFn, interval);
    };
    this._musicTimer = setTimeout(stepFn, 150);
  }

  _playMusicVoice(freq, type, dur, vol, startTime) {
    try {
      const osc = this.ctx.createOscillator();
      const gain = this.ctx.createGain();
      osc.type = type;
      osc.frequency.setValueAtTime(freq, startTime);
      gain.gain.setValueAtTime(0.001, startTime);
      gain.gain.linearRampToValueAtTime(vol, startTime + 0.015);
      gain.gain.exponentialRampToValueAtTime(0.001, startTime + dur);
      osc.connect(gain);
      gain.connect(this._musicGainNode);
      osc.start(startTime);
      osc.stop(startTime + dur + 0.02);
    } catch {}
  }

  async _playAudioResponse(res, token = this._speechSeqToken) {
    const buf = await res.arrayBuffer();
    if (token !== this._speechSeqToken || !buf || buf.byteLength === 0) return false;

    // Prefer Web Audio API buffer playback (immune to HTMLAudioElement autoplay blocks once ctx is unlocked)
    if (this.ctx && this._narratorGainNode) {
      try {
        if (this.ctx.state === "suspended") await this.ctx.resume().catch(() => {});
        const decoded = await this.ctx.decodeAudioData(buf.slice(0));
        if (token !== this._speechSeqToken) return false;
        const finished = await new Promise((resolve) => {
          if (this._activeSourceNode) {
            try { this._activeSourceNode.stop(); } catch {}
          }
          const src = this.ctx.createBufferSource();
          src.buffer = decoded;
          src.connect(this._narratorGainNode);
          this._activeSourceNode = src;
          this._setDucked(true);
          let settled = false;
          const done = (ok = true) => {
            if (settled) return;
            settled = true;
            clearTimeout(guard);
            src.onended = null;
            try { src.disconnect(); } catch {}
            if (this._activePlaybackDone === done) this._activePlaybackDone = null;
            if (this._activeSourceNode === src) this._activeSourceNode = null;
            this._setDucked(false);
            resolve(ok);
          };
          // Natural end drives playback; a watchdog is a failure, not success.
          const guard = setTimeout(() => { try { src.stop(); } catch {} done(false); },
            Math.ceil((decoded.duration || 10) * 1000) + 15000);
          this._activePlaybackDone = done;
          src.onended = () => done(true);
          try { src.start(0); } catch { done(false); }
        });
        if (finished && token === this._speechSeqToken) {
          try { this.onClip(buf, res.headers.get("content-type") || "audio/wav"); } catch {}
          return true;
        }
        return false;
      } catch {}
    }

    // Fallback to HTMLAudioElement
    const ctype = (res.headers.get("content-type") || "audio/mpeg").split(";")[0];
    const blob = new Blob([buf], { type: ctype });
    const played = token === this._speechSeqToken && await this._playAudioBlob(blob);
    if (played && token === this._speechSeqToken) {
      try { this.onClip(buf, ctype); } catch {}
    }
    return played;
  }

  _playAudioBlob(blob) {
    return new Promise((resolve) => {
      const url = URL.createObjectURL(blob);
      if (this._activeVoiceEl) {
        try { this._activeVoiceEl.pause(); } catch {}
      }
      const el = new Audio(url);
      el.volume = this.narratorGain;
      this._activeVoiceEl = el;
      this._setDucked(true);
      let settled = false;
      const done = (ok = true) => {
        if (settled) return;
        settled = true;
        clearTimeout(guard);
        if (this._activePlaybackDone === done) this._activePlaybackDone = null;
        if (this._activeVoiceEl === el) this._activeVoiceEl = null;
        this._setDucked(false);
        URL.revokeObjectURL(url);
        resolve(ok);
      };
      const guard = setTimeout(() => { el.pause(); done(false); }, 120000);
      this._activePlaybackDone = done;
      el.onended = () => done(true);
      el.onerror = () => done(false);
      el.play().catch(() => done(false));
    });
  }

  _pickVoice() {
    if (!this._voices.length && "speechSynthesis" in window) {
      try { this._voices = window.speechSynthesis.getVoices() || []; } catch {}
    }
    return this._voices.find((v) => /^en/i.test(v.lang)) || this._voices[0] || null;
  }

  async _speakBrowser(line) {
    if (!this.enabled || this.muted || !("speechSynthesis" in window)) return;
    const chunks = chunkTextForSpeech(line, 180);
    const token=this._speechSeqToken;
    for (const chunk of chunks) {
      if (!this.enabled || this.muted || token!==this._speechSeqToken) return;
      await new Promise((resolve) => {
        let settled = false;
        let guard = null;
        const done = () => {
          if (settled) return;
          settled = true;
          if (guard) clearTimeout(guard);
          this._setDucked(false);
          resolve();
        };
        try {
          if (window.speechSynthesis.speaking || window.speechSynthesis.pending) {
            window.speechSynthesis.cancel();
          }
          setTimeout(() => {
            if (settled || !this.enabled || this.muted || token !== this._speechSeqToken) {
              done();
              return;
            }
            try { window.speechSynthesis.resume(); } catch {}
            const u = new SpeechSynthesisUtterance(chunk);
            const v = this._pickVoice();
            if (v) u.voice = v;
            u.volume = this.narratorGain;
            u.rate = 1.02;
            this._setDucked(true);
            const estMs = Math.min(14000, Math.max(2500, chunk.length * 95 + 1500));
            guard = setTimeout(done, estMs);
            u.onend = done;
            u.onerror = done;
            window.speechSynthesis.speak(u);
          }, 50);
        } catch {
          done();
        }
      });
    }
  }

  setVoiceSession(room, token, preview = false) {
    this._previewSession = preview;
    this._voiceSession = room && token ? { room, token } : {};
    this._syncVoiceSession();
  }

  setSoundtrack(value) {
    if (!["classic","arcade","late-night"].includes(value)) return;
    this.soundtrack = value;
    localStorage.setItem("quippy_soundtrack",value);
  }

  _serverVoice() {
    if (this.personality === "duo") return "sidekick";
    if (["gamer", "rfk"].includes(this.personality)) return "quipity";
    return ["custom", "quipity", "sidekick"].includes(this.personality) ? this.personality : null;
  }

  _syncVoiceSession() {
    if (!this._voiceSession.room || this._previewSession) return;
    const payload = { ...this._voiceSession, voice: this.personality === "duo" ? "duo" : this._serverVoice() || "browser", pace: this.enabled && !this.muted };
    // Serialize updates so a quick selector change cannot leave the wrong prefetch voice.
    this._voiceSync = (this._voiceSync || Promise.resolve()).catch(() => {}).then(() =>
      fetch("/api/voice/session", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(payload)}).catch(() => {})
    );
  }

  async speakText(text, seqToken = null, speaker = null) {
    const raw = String(text || "").trim().slice(0, 400);
    const spoken = normalizeForSpeech(raw);
    if (!spoken) return;
    if (seqToken !== null && seqToken !== this._speechSeqToken) return;
    this.onSubtitle(raw);
    if (!this.enabled || this.muted) return;

    const personality = this.personality;
    const voice = speaker || this._serverVoice();
    if (!voice) {
      await this._speakBrowser(spoken);
      return;
    }
    const token = seqToken === null ? this._speechSeqToken : seqToken;
    try {
      const ttsRes = await requestSpeech({ text: spoken, voice, ...this._voiceSession });
      if (token !== this._speechSeqToken || this.muted || this.personality !== personality) return;
      if (ttsRes.ok && (ttsRes.headers.get("content-type") || "").startsWith("audio/")) {
        const played = await this._playAudioResponse(ttsRes, token);
        if (played) return;
      }
    } catch {}

    if (token !== this._speechSeqToken || this.muted || this.personality !== personality) return;
    const label = voice === "custom" ? "My Voice" : voice === "quipity" ? "Quipity" : voice === "sidekick" ? "Sidekick" : voice === "rfk" ? "RFK Jr. (AI voice)" : "Markiplier (AI voice)";
    console.warn(label + " synthesis unavailable. Check the Quippy server and voice setup.");
    if("speechSynthesis" in window){
      this.onSubtitle(raw + " [device voice fallback]");
      await this._speakBrowser(spoken);
    } else this.onSubtitle(raw + " [" + label + " unavailable — check voice setup]");
  }

  async speakSequence(lines, { delayMs = 220, waitForCue = false } = {}) {
    if (!this.enabled || this.muted || !this.readAnswersEnabled) return;
    const items = (lines || []).map((l) => String(l || "").trim()).filter(Boolean);
    if (!items.length) return;

    const priorCue = waitForCue ? this._cuePromise : Promise.resolve();
    this._speechSeqToken += 1;
    const token = this._speechSeqToken;

    if (waitForCue) {
      await Promise.race([
        priorCue.catch(() => {}),
        new Promise((r) => setTimeout(r, 12000)),
      ]);
      if (token !== this._speechSeqToken || !this.enabled || this.muted || !this.readAnswersEnabled) return;
    } else {
      this.cancelSpeech();
    }

    const activeToken = this._speechSeqToken;
    for (let i = 0; i < items.length; i += 1) {
      if (activeToken !== this._speechSeqToken || !this.enabled || this.muted || !this.readAnswersEnabled) {
        return;
      }
      await this.speakText(items[i], activeToken);
      if (i + 1 < items.length && delayMs > 0) {
        await new Promise((r) => setTimeout(r, delayMs));
      }
    }
  }

  async playNarratorCue(cue, fallbackText = "", token = this._speechSeqToken) {
    const personality = this.personality;
    const bank = NARRATOR_LINES[personality === "duo" ? "sidekick" : personality] || NARRATOR_LINES.custom;
    const line = fallbackText || bank[cue] || "";
    if (token !== this._speechSeqToken) return;
    if (line) this.onSubtitle(line);
    if (!this.enabled || this.muted) return;

    const voice = this._serverVoice();
    const p = (async () => {
      if (voice === "custom" && cue !== "answering") {
        try {
          const res = await fetch(`/api/voice/cues/${encodeURIComponent(cue)}?t=${Date.now()}`, { cache: "no-store" });
          if (token !== this._speechSeqToken) return;
          if (res.ok && (res.headers.get("content-type") || "").startsWith("audio/")) {
            const played = await this._playAudioResponse(res, token);
            if (played) return;
          }
        } catch {
          this._setDucked(false);
        }

      }
      if (token !== this._speechSeqToken) return;
      if (voice) {
        if (line) {
          try {
            const ttsRes = await requestSpeech({ text: normalizeForSpeech(line), cue, voice, ...this._voiceSession });
            if (token !== this._speechSeqToken || this.personality !== personality || this.muted) return;
            if (ttsRes.ok && (ttsRes.headers.get("content-type") || "").startsWith("audio/")) {
              const played = await this._playAudioResponse(ttsRes, token);
              if (played) return;
            }
          } catch {
            this._setDucked(false);
          }
        }
      }

      if (token !== this._speechSeqToken) return;
      if (voice) {
        if (line && this.personality === personality) {
          this.onSubtitle(line + " [device voice fallback]");
          await this._speakBrowser(line);
        }
        return;
      }
      if (line) await this._speakBrowser(line);
    })();

    this._cuePromise = p.catch(() => {});
    await this._cuePromise;
  }

  async narratePhase(phase, lines, landslide = false, reaction = "", modeCue = true) {
    this.cancelSpeech();
    const token = this._speechSeqToken;
    const cue = landslide && (phase === "reveal" || phase === "final_reveal") ? "landslide" : PHASE_TO_CUE[phase];
    if (cue && modeCue) await this.playNarratorCue(cue, "", token);
    for (const [i,line] of lines.entries()) {
      if (token !== this._speechSeqToken || !this.enabled || this.muted || !this.readAnswersEnabled) return;
      await this.speakText(line, token, this.personality === "duo" && i % 2 === 1 ? "quipity" : null);
      await new Promise(resolve => setTimeout(resolve, 320));
    }
    if (reaction && token === this._speechSeqToken && this.readAnswersEnabled) {
      await this.speakText(reaction, token, this.personality === "duo" ? "quipity" : null);
    }
  }

  async completePhase(serial) {
    if (!this._voiceSession.room || !Number.isInteger(serial)) return;
    try {
      await fetch("/api/voice/complete", {method:"POST", headers:{"Content-Type":"application/json"},
        body:JSON.stringify({...this._voiceSession, serial})});
    } catch {}
  }

  async testVoice() {
    this.enable();
    this.cancelSpeech();
    const token = this._speechSeqToken;
    await this.playNarratorCue("lobby", "", token);
    for (const line of ["Question: What is your dog thinking about?",
      "Option A: Three raccoons in a trench coat.",
      "Option B: A suspiciously sophisticated refrigerator."]) {
      if (token !== this._speechSeqToken) return;
      await this.speakText(line, token);
    }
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

  onTimerTick(secs, activeTimedPhase = false) {
    const urgent = activeTimedPhase && secs > 0 && secs <= 5;
    this._musicUrgent = urgent;
    if (!urgent) {
      this._lastTickSec = null;
      return;
    }
    if (secs !== this._lastTickSec) {
      this._lastTickSec = secs;
      this.playTone(secs === 1 ? 880 : 660, 0.08, "triangle", 0.22);
    }
  }

  onPhaseChange(phase, extra = {}) {
    if (phase === this._lastPhase) return;
    this._lastPhase = phase;
    this._musicStep = 0;
    this._musicUrgent = false;
    this._lastTickSec = null;
    this.cancelSpeech();

    let cue = PHASE_TO_CUE[phase];
    if ((phase === "reveal" || phase === "final_reveal") && extra.landslide) cue = "landslide";
    if (cue && !extra.managed) {
      this.playNarratorCue(cue);
    }
    if ((phase === "reveal" || phase === "final_reveal") && extra.landslide) {
      this.playTone(523.25, 0.12, "triangle", 0.3);
      setTimeout(() => this.playTone(659.25, 0.12, "triangle", 0.3), 110);
      setTimeout(() => this.playTone(783.99, 0.22, "triangle", 0.35), 220);
    } else if (phase === "answering" || phase === "voting" || phase === "final_answering" || phase === "final_voting") {
      this.playTone(440, 0.1, "sine", 0.2);
    } else if (phase === "winner_celebration") {
      this.playTone(523.25, 0.14, "triangle", 0.3);
      setTimeout(() => this.playTone(659.25, 0.14, "triangle", 0.3), 120);
      setTimeout(() => this.playTone(783.99, 0.14, "triangle", 0.3), 240);
      setTimeout(() => this.playTone(1046.5, 0.28, "triangle", 0.35), 360);
    }
  }
}
