"""Typed identifiers, phases, commands, events, and role-safe projections."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, NewType

RoomCode = NewType("RoomCode", str)
PlayerId = NewType("PlayerId", str)
SpectatorId = NewType("SpectatorId", str)
MatchId = NewType("MatchId", str)
PromptId = NewType("PromptId", str)


class Role(str, Enum):
    HOST = "host"
    PLAYER = "player"
    SPECTATOR = "spectator"
    PRESENTATION = "presentation"


class Phase(str, Enum):
    LOBBY = "lobby"
    INTRODUCTION = "introduction"
    PROMPT_WRITING = "prompt_writing"
    ANSWERING = "answering"
    VOTING = "voting"
    REVEAL = "reveal"
    SCOREBOARD = "scoreboard"
    FINAL_ANSWERING = "final_answering"
    FINAL_VOTING = "final_voting"
    FINAL_REVEAL = "final_reveal"
    BEST_QUIP = "best_quip"
    WINNER_CELEBRATION = "winner_celebration"


@dataclass(frozen=True)
class CommandResult:
    ok: bool
    error: str | None = None
    code: str | None = None
    events: tuple[dict[str, Any], ...] = ()


@dataclass
class PlayerState:
    id: PlayerId
    name: str
    color_idx: int
    avatar_color: str
    is_host: bool = False
    connected: bool = True
    score: int = 0
    regular_votes: int = 0
    audience_votes: int = 0
    bonus_points: int = 0
    total_votes: int = 0
    custom_avatar_data: str | None = None
    last_seen_ms: int = 0
    joined_ms: int = 0
    banned: bool = False


@dataclass
class SpectatorState:
    id: SpectatorId
    name: str
    connected: bool = True
    last_seen_ms: int = 0
    joined_ms: int = 0


AVATAR_HEX = (
    "#ff6b6b",
    "#ffa94d",
    "#ffd43b",
    "#69db7c",
    "#38d9a9",
    "#4dabf7",
    "#9775fa",
    "#f783ac",
    "#ff8787",
    "#a9e34b",
    "#66d9e8",
    "#da77f2",
)

TIMER_LABELS = ("Short", "Normal", "Relaxed")
ANSWER_PRESETS_MS = (35_000, 60_000, 90_000)
VOTE_PRESETS_MS = (12_000, 20_000, 30_000)
FINAL_ANSWER_PRESETS_MS = (45_000, 75_000, 110_000)
FINAL_VOTE_PRESETS_MS = (20_000, 30_000, 45_000)

INTRO_MS = 3_500
REVEAL_MS = 6_000
FINAL_REVEAL_MS = 9_500
BEST_QUIP_MS = 8_500
AUDIENCE_BONUS = 100

NO_ANSWER_DEFAULTS = (
    "[panicked silence]",
    "[dropped their phone]",
    "[forgot how to type]",
    "[pleads the fifth]",
    "[staring blankly]",
)
