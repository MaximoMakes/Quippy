"""Versioned content schemas for prompts, trivia, and mod packs (Phase 8 & Phase 14)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class PromptEntry:
    id: str
    mode: str
    text: str
    category: str
    rating: str = "family"  # "family" or "mature"
    difficulty: int = 1
    enabled: bool = True
    weight: float = 1.0
    license: str = "CC0-1.0 / Original"
    source: str = "Quippy Core"

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "mode": self.mode,
            "text": self.text,
            "category": self.category,
            "rating": self.rating,
            "difficulty": self.difficulty,
            "enabled": self.enabled,
            "weight": self.weight,
            "license": self.license,
            "source": self.source,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PromptEntry:
        return cls(
            id=str(data["id"]),
            mode=str(data.get("mode", "classic")),
            text=str(data["text"]).strip(),
            category=str(data.get("category", "general")),
            rating=str(data.get("rating", "family")),
            difficulty=int(data.get("difficulty", 1)),
            enabled=bool(data.get("enabled", True)),
            weight=float(data.get("weight", 1.0)),
            license=str(data.get("license", "Original")),
            source=str(data.get("source", "Quippy")),
        )


@dataclass
class TriviaEntry:
    id: str
    question: str
    correct_answer: str
    decoy_hints: list[str] = field(default_factory=list)
    category: str = "weird_facts"
    rating: str = "family"
    verified: bool = True


@dataclass
class PackManifest:
    schema_version: int
    id: str
    name: str
    version: str
    author: str
    license: str
    description: str = ""
    modes: list[str] = field(default_factory=lambda: ["classic"])
    rating: str = "family"
    entries_count: int = 0
