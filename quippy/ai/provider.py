"""Optional local AI provider and local voice-cloning TTS hook with deterministic fallback (Phase 13)."""

from __future__ import annotations

import array
import base64
import hashlib
import tempfile
from functools import lru_cache
import io
import json
import logging
import math
import re
import unicodedata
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
    "reference_states": {},
}

# Stock speakers and authorized, explicitly synthetic game narrators.
NARRATOR_PRESETS = {"quipity": "alba", "sidekick": "marius"}
REFERENCE_NARRATORS: dict[str, str] = {}

_REFERENCE_DIR = None
_REFERENCE_LOCK = threading.Lock()

@lru_cache(maxsize=4)
def _decode_private_reference(voice: str, encoded: str) -> Path | None:
    """Decode server-only compressed excerpts once, never serve or log them."""
    global _REFERENCE_DIR
    try:
        compressed = base64.b64decode(encoded, validate=True)
        if not 1000 <= len(compressed) <= 300_000:
            return None
        with _REFERENCE_LOCK:
            if _REFERENCE_DIR is None:
                _REFERENCE_DIR = tempfile.TemporaryDirectory(prefix="quippy-narrators-")
            digest = hashlib.sha256(compressed).hexdigest()[:16]
            path = Path(_REFERENCE_DIR.name) / f"{voice}-{digest}.wav"
            if not path.is_file():
                partial = path.with_suffix(".tmp.wav")
                try:
                    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", "pipe:0",
                                    "-t", "12", "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", str(partial)],
                                   input=compressed, check=True, capture_output=True, timeout=20)
                    os.replace(partial, path)
                finally:
                    partial.unlink(missing_ok=True)
            return path
    except (OSError, ValueError, subprocess.SubprocessError):
        _LOG.warning("Private reference for narrator %s could not be decoded", voice)
        return None


def resolve_narrator_reference(voice: str, base_dir: Path | None = None) -> Path | None:
    if voice not in REFERENCE_NARRATORS:
        return None
    override = os.environ.get(f"QUIPPY_{voice.upper()}_REFERENCE_PATH", "").strip()
    if override:
        path = Path(override).expanduser()
        return path if path.is_file() else None
    prefix = f"QUIPPY_{voice.upper()}_REFERENCE_B64_"
    parts = sorted((key, value) for key, value in os.environ.items() if key.startswith(prefix) and key[len(prefix):].isdigit())
    if parts:
        expected = [f"{prefix}{i:02d}" for i in range(1, len(parts) + 1)]
        if [key for key, _ in parts] != expected:
            return None
        return _decode_private_reference(voice, "".join(value for _, value in parts))
    roots = ([base_dir / "quippy", base_dir] if base_dir else [])
    roots.append(Path(__file__).resolve().parent.parent)
    for root in roots:
        path = root / "assets" / "narrator_refs" / REFERENCE_NARRATORS[voice]
        if path.is_file():
            return path
    return None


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
    from . import native_voice
    if native_voice.configured():
        return native_voice.ready()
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
    """Gentle pitch lift with slower delivery to preserve articulation.

    Use a stock speaker, with no source-song audio in the pipeline. Fail open
    on platforms without FFmpeg. All processing is in memory before caching.
    """
    try:
        with wave.open(io.BytesIO(wav_bytes), "rb") as source:
            sr = source.getframerate()
            if source.getnframes() < sr // 10:
                return wav_bytes
        ratio = 2 ** (0.5 / 12)
        shifted = round(sr * ratio)
        tempo = 0.96 * sr / shifted
        filters = (
            f"asetrate={shifted},aresample={sr},atempo={tempo:.8f},"
            "equalizer=f=3200:t=q:w=0.9:g=1.0,alimiter=limit=0.94:level=0"
        )
        result = subprocess.run(
            ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin",
             "-threads", "1", "-filter_threads", "1", "-i", "pipe:0", "-af", filters, "-f", "s16le", "-ac", "1",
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


_SLANG = {"lmao": "laughing my head off", "lmfao": "laughing my head off", "idk": "I don't know",
          "omg": "oh my god", "btw": "by the way", "tbh": "to be honest", "ngl": "not gonna lie"}


def _speakable(text: str) -> str:
    """Turn things a small TTS model garbles into plain words."""
    text = re.sub(r"(?:https?://|www\.)\S+", "a link", text)
    stripped = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200D\u20E3]", " ", text)
    if not re.search(r"\w", stripped) and stripped != text:
        return "Some emojis."
    text = stripped.replace("→", " to ").replace("•", ", ").replace("·", ", ")
    letters = [c for c in text if c.isalpha()]
    if len(text.split()) >= 3 and len(letters) >= 8 and all(c.isupper() for c in letters):
        text = text.lower()
        text = text[:1].upper() + text[1:]
        text = re.sub(r"\bi\b", "I", text)
    text = re.sub(r"\bw/(?=\s)", "with", text)
    text = text.replace("&", " and ").replace("%", " percent")
    text = re.sub(r"#(?=[A-Za-z])", "hashtag ", text)
    text = re.sub(r"@(?=[A-Za-z])", "at ", text)
    text = re.sub(r"\b(" + "|".join(_SLANG) + r")\b", lambda m: _SLANG[m.group().lower()], text, flags=re.I)
    # "noooooooo" and "xxxxxxxx" otherwise run on or cut off.
    return re.sub(r"([A-Za-z])\1{3,}", r"\1\1\1", text)


def prepare_spoken_text(text: str) -> str:
    """Improve pronunciation without rewriting player jokes or screen text."""
    text = unicodedata.normalize("NFKC", text)
    text = text.translate(str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "—": ", ", "–": ", ", "…": ". "}))
    text = re.sub(r"_+", " blank ", text)
    text = _speakable(text)
    # Pronunciation aliases apply only to well-known game/technical terms.
    aliases = {"Quippy": "Kwippy", "Quipity": "Kwipity", "QNN": "Q N N",
               "AI": "A I", "CPU": "C P U", "GPU": "G P U", "QR": "Q R",
               "LOL": "L O L"}
    text = re.sub(r"\b(?:" + "|".join(aliases) + r")\b", lambda m: aliases[m.group()], text)
    text = re.sub(r"\bOption ([AB]):", r"Option \1. ", text)
    text = re.sub(r"\s+\|\s+", ". ", text)
    text = re.sub(r"([!?.,])\1{2,}", r"\1", text)
    text = re.sub(r"\s+", " ", text).strip()
    if text and text[-1].isalnum():
        text += "."
    return text


def _speech_temperature() -> float:
    try:
        v = float(os.environ.get("QUIPPY_TTS_TEMPERATURE", "0.20"))
        return v if math.isfinite(v) and .01 <= v <= .7 else .20
    except ValueError:
        return .20


def _speech_steps() -> int:
    try:
        return max(1,min(4,int(os.environ.get("QUIPPY_TTS_DECODE_STEPS","2"))))
    except ValueError:
        return 2


def _plausible_speech(wav: bytes, text: str) -> bool:
    """Cheap waveform guard; cannot establish pronunciation accuracy."""
    try:
        with wave.open(io.BytesIO(wav), "rb") as source:
            duration=source.getnframes()/source.getframerate()
            raw=source.readframes(source.getnframes())
        limit=max(3.5,len(text)/5+1.5,len(text.split())*1.1+1.5)
        if not .16<=duration<=limit:
            return False
        pcm=array.array("h",raw)
        return bool(pcm) and max(abs(x) for x in pcm)>=100
    except (wave.Error,EOFError,ValueError,ZeroDivisionError):
        return False


def _native_clip_ok(wav: bytes, text: str) -> bool:
    """Reject likely early EOS, truncated PCM and effectively silent speech."""
    if not _plausible_speech(wav, text):
        return False
    try:
        with wave.open(io.BytesIO(wav), "rb") as source:
            if source.getnchannels() != 1 or source.getsampwidth() != 2:
                return False
            frames, rate = source.getnframes(), source.getframerate()
            pcm = array.array("h", source.readframes(frames))
        if len(pcm) != frames:
            return False
        # Very fast speech can be valid; use a deliberately conservative floor.
        words = len(re.findall(r"\b[\w']+\b", text))
        minimum = max(.16, (words-1)*.105, len(text)*.017)
        if frames / rate < minimum:
            return False
        # Silence padding cannot make a truncated line pass the duration test.
        window = max(1, rate // 20)
        active = sum(1 for i in range(0, len(pcm), window)
                     if max(abs(x) for x in pcm[i:i+window]) >= 180)
        return active * .05 >= max(.10, minimum * .45)
    except (wave.Error, EOFError, ValueError, ZeroDivisionError):
        return False


def _native_chunks(text: str, limit: int = 115) -> list[str]:
    """Split at sentence/punctuation boundaries, never within a word."""
    chunks = []
    rest = text.strip()
    while len(rest) > limit:
        prefix = rest[:limit+1]
        boundaries = list(re.finditer(r"[.!?;,:](?:\s+|$)", prefix))
        end = boundaries[-1].end() if boundaries and boundaries[-1].end() >= limit//3 else prefix.rfind(" ")
        if end < 1:
            end = rest.find(" ", limit)
            if end < 1:
                break
        chunks.append(rest[:end].strip())
        rest = rest[end:].strip()
    if rest:
        chunks.append(rest)
    return chunks


def _join_native_clips(clips: list[bytes]) -> bytes:
    if len(clips) == 1:
        return clips[0]
    output = io.BytesIO()
    with wave.open(output, "wb") as target:
        rate = None
        for i, clip in enumerate(clips):
            with wave.open(io.BytesIO(clip), "rb") as source:
                if rate is None:
                    rate = source.getframerate()
                    target.setnchannels(1)
                    target.setsampwidth(2)
                    target.setframerate(rate)
                if source.getframerate() != rate or source.getsampwidth() != 2 or source.getnchannels() != 1:
                    raise ValueError("Incompatible speech clip")
                if i:
                    target.writeframes(b"\0\0" * int(rate * .14))
                target.writeframes(source.readframes(source.getnframes()))
    return output.getvalue()


def _native_speech(text, speaker):
    from . import native_voice
    clips = []
    for chunk in _native_chunks(text):
        # Retry only abnormal generations. Avoid endless synthesis on a small CPU.
        audio = native_voice.synthesize(chunk, speaker)
        if audio and _native_clip_ok(audio[0], chunk):
            clips.append(audio[0])
            continue
        _LOG.warning("Native narrator clip was incomplete or invalid; retrying once")
        audio = native_voice.synthesize(chunk, speaker)
        if not audio or not _native_clip_ok(audio[0], chunk):
            return None
        clips.append(audio[0])
    try:
        return (_join_native_clips(clips), "audio/wav") if clips else None
    except (wave.Error, ValueError, EOFError):
        return None


def _shape_reference_voice(wav_bytes: bytes, voice: str) -> bytes:
    """Gentle articulation polish, not fabricated disfluencies or vocal damage."""
    if voice != "rfk":
        return wav_bytes
    try:
        with wave.open(io.BytesIO(wav_bytes), "rb") as source:
            rate = source.getframerate()
        result = subprocess.run(
            ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin",
             "-threads", "1", "-filter_threads", "1", "-i", "pipe:0",
             "-af", "atempo=0.90,equalizer=f=1800:t=q:w=0.9:g=1.5,alimiter=limit=0.94:level=0",
             "-f", "s16le", "-ac", "1", "-ar", str(rate), "pipe:1"],
            input=wav_bytes, capture_output=True, timeout=8, check=True)
        if not result.stdout or len(result.stdout)%2:
            return wav_bytes
        out = io.BytesIO()
        with wave.open(out, "wb") as target:
            target.setnchannels(1)
            target.setsampwidth(2)
            target.setframerate(rate)
            target.writeframes(result.stdout)
        return out.getvalue()
    except (OSError, subprocess.SubprocessError, wave.Error):
        return wav_bytes


def synthesize_pocket_tts(
    text: str,
    voice_state_path: Path | None = None,
    base_dir: Path | None = None,
    voice: str = "custom",
) -> tuple[bytes, str] | None:
    """Synthesize with the custom voice or an allowlisted stock speaker."""
    clean = prepare_spoken_text(text.strip()[:500])
    if not clean:
        return None
    preset = NARRATOR_PRESETS.get(voice)
    if voice != "custom" and preset is None and voice not in REFERENCE_NARRATORS:
        return None
    state_path = None if preset else (resolve_narrator_reference(voice, base_dir) if voice in REFERENCE_NARRATORS else (voice_state_path or resolve_voice_prompt_path(base_dir=base_dir)))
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
                    try:
                        torch.set_num_interop_threads(1)
                    except RuntimeError:
                        pass
                model = TTSModel.load_model(temp=_speech_temperature(), sampler_decode_steps=_speech_steps())
                _POCKET_CACHE["model"] = model
                _POCKET_CACHE["preset_states"] = {}
                _POCKET_CACHE["reference_states"] = {}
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
                if voice in REFERENCE_NARRATORS:
                    states = _POCKET_CACHE.setdefault("reference_states", {})
                    if voice not in states or states[voice][0] != state_key:
                        states[voice] = (state_key, model.get_state_for_audio_prompt(resolved_str))
                    voice_state = states[voice][1]
                elif _POCKET_CACHE["state_path"] != state_key or _POCKET_CACHE["voice_state"] is None:
                    _POCKET_CACHE["voice_state"] = model.get_state_for_audio_prompt(resolved_str)
                    _POCKET_CACHE["state_path"] = state_key
                if voice == "custom":
                    voice_state = _POCKET_CACHE["voice_state"]
            sr = getattr(model, "sample_rate", 24000)
            temperature = _speech_temperature()
            wav_bytes = None
            try:
                for attempt in range(2):
                    model.temp = temperature if attempt == 0 else min(temperature,.12)
                    audio = model.generate_audio(voice_state, clean, max_tokens=35, frames_after_eos=3, copy_state=True)
                    candidate = _pcm_to_wav_bytes(audio, sample_rate=sr)
                    if _plausible_speech(candidate, clean):
                        wav_bytes = candidate
                        break
                    _LOG.warning("Narrator %s produced abnormal audio (attempt %d)",voice,attempt+1)
            finally:
                model.temp = temperature
        if wav_bytes is None:
            return None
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
    from . import native_voice
    if native_voice.configured():
        speaker = ((resolve_reference_voice_path(base_dir) or resolve_voice_prompt_path(base_dir)) if voice == "custom" else
                   NARRATOR_PRESETS.get(voice) or resolve_narrator_reference(voice, base_dir))
        clean = prepare_spoken_text(text.strip()[:500])
        audio = _native_speech(clean, speaker) if clean and speaker else None
        if audio:
            return (_shape_quipity(audio[0]), audio[1]) if voice == "quipity" else (_shape_reference_voice(audio[0], voice), audio[1])
        # Never silently load PyTorch inside a constrained native deployment.
        return synthesize_voice_tts(text, config=config) if voice == "custom" else None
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
