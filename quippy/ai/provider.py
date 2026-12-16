"""Optional local AI provider interface with deterministic non-AI fallback (Phase 13)."""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class AIProviderStatus:
    enabled: bool
    provider_name: str
    available: bool
    model: str | None = None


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
