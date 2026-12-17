"""Optional local AI provider and local voice-cloning TTS hook with deterministic fallback (Phase 13)."""

from __future__ import annotations

import array
import io
import json
import logging
import importlib.util
import os
import random
import subprocess
import threading
import urllib.request
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol


@dataclass(frozen=True)
class AIProviderStatus:
    enabled: bool
    provider_name: str
    available: bool
    model: str | None = None


@dataclass(frozen=True)
class LocalVoiceTTSConfig:
    tts_url: str = ""
    voice_id: str = "custom"
    timeout_sec: float = 8.0

    @classmethod
    def from_env(cls) -> LocalVoiceTTSConfig:
        return cls(
            tts_url=os.environ.get("QUIPPY_TTS_URL", "").strip(),
            voice_id=os.environ.get("QUIPPY_TTS_VOICE_ID", "custom").strip() or "custom",
        )

    @property
    def is_configured(self) -> bool:
        return bool(self.tts_url)


_LOG = logging.getLogger(__name__)
_POCKET_LOCK = threading.Lock()
_POCKET_CACHE: dict[str, Any] = {
    "model": None,
    "state_path": None,
    "voice_state": None,
    "preset_states": {},
}

# Stock Pocket TTS speaker, not a recording or clone of a real creator.
NARRATOR_PRESETS = {"gamer": "javert", "quipity": "alba", "sidekick": "marius"}


def resolve_voice_state_path(base_dir: Path | None = None) -> Path | None:
    """Locate my_voice.safetensors from QUIPPY_VOICE_STATE_PATH or bundled assets."""
    env_path = os.environ.get("QUIPPY_VOICE_STATE_PATH", "").strip()
    if env_path:
        p = Path(env_path)
        return p if p.is_file() else None

    candidates: list[Path] = []
    if base_dir is not None:
        candidates.append(base_dir / "quippy" / "assets" / "default_voice_cues" / "my_voice.safetensors")
        candidates.append(base_dir / "assets" / "default_voice_cues" / "my_voice.safetensors")
    candidates.append(
        Path(__file__).resolve().parent.parent / "assets" / "default_voice_cues" / "my_voice.safetensors"
    )
    for cand in candidates:
        if cand.is_file():
            return cand
    return None


def resolve_reference_voice_path(base_dir: Path | None = None) -> Path | None:
    override = os.environ.get("QUIPPY_VOICE_REFERENCE_PATH", "").strip()
    if override:
        path = Path(override).expanduser()
        return path if path.is_file() else None
    roots = ([base_dir / "quippy", base_dir] if base_dir else [])
    roots.append(Path(__file__).resolve().parent.parent)
    for root in roots:
        path = root / "assets" / "default_voice_cues" / "reference_voice.wav"
        if path.is_file():
            return path
    return None


def resolve_voice_prompt_path(base_dir: Path | None = None) -> Path | None:
    if os.environ.get("QUIPPY_VOICE_STATE_PATH", "").strip():
        return resolve_voice_state_path(base_dir)
    reference = resolve_reference_voice_path(base_dir)
    if reference is not None or os.environ.get("QUIPPY_VOICE_REFERENCE_PATH", "").strip():
        return reference
    return resolve_voice_state_path(base_dir)


def is_pocket_tts_ready(base_dir: Path | None = None) -> bool:
    """Configuration hint; does not guarantee that model weights are accessible."""
    try:
        return resolve_voice_prompt_path(base_dir) is not None and importlib.util.find_spec("pocket_tts") is not None
    except (ImportError, ValueError):
        return False


def _pcm_to_wav_bytes(samples: Any, sample_rate: int = 24000) -> bytes:
    """Convert a 1D float/int tensor, ndarray, or sequence into 16-bit mono WAV bytes."""
    if hasattr(samples, "detach"):
        samples = samples.detach().cpu().numpy()
    if hasattr(samples, "tolist"):
        raw = samples.tolist()
    else:
        raw = list(samples)

    pcm = array.array("h")
    for v in raw:
        fv = float(v)
        if fv > 1.0:
            fv = 1.0
        elif fv < -1.0:
            fv = -1.0
        pcm.append(int(fv * 32767.0))

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(int(sample_rate) or 24000)
        wf.writeframes(pcm.tobytes())
    return buf.getvalue()


def _shape_quipity(wav_bytes: bytes) -> bytes:
    """Bright, playful fictional announcer: pitch up two semitones, near-original pace.

    Use a stock speaker, with no source-song audio in the pipeline. Fail open
    on platforms without FFmpeg. All processing is in memory before caching.
    """
    try:
        with wave.open(io.BytesIO(wav_bytes), "rb") as source:
            sr = source.getframerate()
            if source.getnframes() < sr // 10:
                return wav_bytes
        ratio = 2 ** (2 / 12)
        shifted = round(sr * ratio)
        tempo = 1.025 * sr / shifted
        filters = (
            f"asetrate={shifted},aresample={sr},atempo={tempo:.8f},"
            "equalizer=f=3200:t=q:w=0.9:g=1.8,alimiter=limit=0.94:level=0"
        )
        result = subprocess.run(
            ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin",
             "-i", "pipe:0", "-af", filters, "-f", "s16le", "-ac", "1",
             "-ar", str(sr), "pipe:1"],
            input=wav_bytes, capture_output=True, timeout=8, check=True,
        )
        raw = result.stdout
        if not raw or len(raw) % 2:
            return wav_bytes
        out = io.BytesIO()
        with wave.open(out, "wb") as target:
            target.setnchannels(1)
            target.setsampwidth(2)
            target.setframerate(sr)
            target.writeframes(raw)
        return out.getvalue()
    except (OSError, subprocess.SubprocessError, wave.Error):
        _LOG.debug("Quipity voice shaping unavailable; using stock voice")
        return wav_bytes


def synthesize_pocket_tts(
    text: str,
    voice_state_path: Path | None = None,
    base_dir: Path | None = None,
    voice: str = "custom",
) -> tuple[bytes, str] | None:
    """Synthesize with the custom voice or an allowlisted stock speaker."""
    clean = text.strip()[:500]
    if not clean:
        return None
    preset = NARRATOR_PRESETS.get(voice)
    if voice != "custom" and preset is None:
        return None
    state_path = None if preset else (voice_state_path or resolve_voice_prompt_path(base_dir=base_dir))
    if not preset and (state_path is None or not state_path.is_file()):
        _LOG.warning("Custom voice source is missing; check QUIPPY_VOICE_STATE_PATH and QUIPPY_VOICE_REFERENCE_PATH")
        return None

    try:
        from pocket_tts import TTSModel
    except Exception:
        _LOG.exception("Pocket TTS could not be imported; check voice dependencies")
        return None

    resolved_str = str(state_path.resolve()) if state_path else ""
    try:
        with _POCKET_LOCK:
            model = _POCKET_CACHE["model"]
            if model is None:
                threads = os.environ.get("QUIPPY_TTS_THREADS", "").strip()
                if threads.isdigit() and 1 <= int(threads) <= 32:
                    import torch
                    torch.set_num_threads(int(threads))
                model = TTSModel.load_model()
                _POCKET_CACHE["model"] = model
                _POCKET_CACHE["preset_states"] = {}
                _POCKET_CACHE["state_path"] = None
                _POCKET_CACHE["voice_state"] = None
            if preset:
                states = _POCKET_CACHE.setdefault("preset_states", {})
                if preset not in states:
                    states[preset] = model.get_state_for_audio_prompt(preset)
                voice_state = states[preset]
            else:
                stat = state_path.stat()
                state_key = (resolved_str, stat.st_mtime_ns, stat.st_size)
                if _POCKET_CACHE["state_path"] != state_key or _POCKET_CACHE["voice_state"] is None:
                    _POCKET_CACHE["voice_state"] = model.get_state_for_audio_prompt(resolved_str)
                    _POCKET_CACHE["state_path"] = state_key
                voice_state = _POCKET_CACHE["voice_state"]
            audio = model.generate_audio(voice_state, clean)
            sr = getattr(model, "sample_rate", 24000)
        wav_bytes = _pcm_to_wav_bytes(audio, sample_rate=sr)
        if voice == "quipity":
            wav_bytes = _shape_quipity(wav_bytes)
        return wav_bytes, "audio/wav"
    except Exception:
        _LOG.exception("Voice synthesis failed for %s", preset or state_path.name)
        return None


def synthesize_voice_tts(
    text: str, config: LocalVoiceTTSConfig | None = None
) -> tuple[bytes, str] | None:
    """Call an optional local voice-cloning TTS endpoint (OpenAI-compatible /v1/audio/speech).

    Returns (audio_bytes, content_type) on success, or None when unconfigured/unavailable.
    """
    cfg = config or LocalVoiceTTSConfig.from_env()
    if not cfg.is_configured or not text.strip():
        return None

    payload = json.dumps(
        {
            "model": "xtts-v2",
            "input": text.strip()[:500],
            "voice": cfg.voice_id,
            "response_format": "wav",
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        cfg.tts_url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=cfg.timeout_sec) as resp:
            ctype = resp.headers.get("Content-Type", "audio/wav")
            data = resp.read()
            if data:
                return data, ctype
    except Exception:
        return None
    return None


def synthesize_speech(
    text: str,
    base_dir: Path | None = None,
    config: LocalVoiceTTSConfig | None = None,
    voice: str = "custom",
) -> tuple[bytes, str] | None:
    """Try Pocket TTS, then the configured external endpoint for custom voice only."""
    pocket = synthesize_pocket_tts(text, base_dir=base_dir, voice=voice)
    if pocket is not None:
        return pocket
    return synthesize_voice_tts(text, config=config) if voice == "custom" else None


class LocalAIProvider(Protocol):
    def status(self) -> AIProviderStatus: ...

    def generate_prompt(self, theme: str = "everyday") -> str: ...

    def generate_bot_answer(self, prompt: str, persona: str = "Reggie") -> str: ...


class DeterministicFallbackProvider:
    """Zero-dependency non-AI fallback used when local AI is disabled or offline."""

    _PROMPTS = (
        "Something you should never say to a customs officer: _____",
        "A terrible name for a luxury yacht: _____",
        "What your smart fridge is thinking about you: _____",
    )
    _QUIPS = (
        "Three raccoons in a trench coat",
        "An expired coupon for Olive Garden",
        "Suspiciously warm mayonnaise",
        "A PowerPoint presentation about my feelings",
    )

    def __init__(self, seed: int = 0) -> None:
        self.rng = random.Random(seed)

    def status(self) -> AIProviderStatus:
        return AIProviderStatus(
            enabled=False,
            provider_name="deterministic-fallback",
            available=True,
            model=None,
        )

    def generate_prompt(self, theme: str = "everyday") -> str:
        return self.rng.choice(self._PROMPTS)

    def generate_bot_answer(self, prompt: str, persona: str = "Reggie") -> str:
        return f"{self.rng.choice(self._QUIPS)} [{persona} AI]"
