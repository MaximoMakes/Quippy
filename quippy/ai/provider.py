"""Optional local AI provider and local voice-cloning TTS hook with deterministic fallback (Phase 13)."""

from __future__ import annotations

import json
import os
import random
import urllib.request
from dataclasses import dataclass
from typing import Protocol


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
