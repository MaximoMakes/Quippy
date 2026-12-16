"""Phase 7 Original Game Modes (independently testable GameMode implementations)."""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any

from .clock import Clock, MonotonicClock
from .mode import GameMode
from .types import (
    AVATAR_HEX,
    CommandResult,
    Phase,
    PlayerId,
    PlayerState,
    RoomCode,
    SpectatorId,
    SpectatorState,
)


class _BasePartyMode(GameMode):
    """Shared lobby, membership, timer, and host lifecycle for Phase 7 modes."""

    min_players = 3
    max_players = 64

    def __init__(
        self,
        room_code: RoomCode,
        clock: Clock | None = None,
        seed: int | None = None,
        answer_ms: int = 60_000,
        vote_ms: int = 25_000,
        reveal_ms: int = 7_000,
    ) -> None:
        self.room_code = room_code
        self.clock: Clock = clock or MonotonicClock()
        self.rng = random.Random(seed)
        self.answer_ms = answer_ms
        self.vote_ms = vote_ms
        self.reveal_ms = reveal_ms

        self.phase: Phase = Phase.LOBBY
        self.state_version: int = 1
        self.round_num: int = 0
        self.total_rounds: int = 2
        self.phase_start_ms: int = self.clock.now_ms()
        self.phase_end_ms: int = self.phase_start_ms
        self.phase_duration_ms: int = 1
        self.paused: bool = False
        self.pause_began_ms: int = 0

        self.players: dict[PlayerId, PlayerState] = {}
        self.player_order: list[PlayerId] = []
        self.spectators: dict[SpectatorId, SpectatorState] = {}
        self._next_color_idx: int = 0
        self._next_id_seq: int = 1
        self.submissions: dict[PlayerId, Any] = {}
        self.votes: dict[PlayerId, Any] = {}
        self.spec_votes: dict[SpectatorId, Any] = {}
        self.prompt_text: str = ""
        self.last_results: list[dict[str, Any]] = []

    def get_phase(self) -> Phase:
        return self.phase

    def _bump(self) -> None:
        self.state_version += 1

    def remaining_ms(self) -> int:
        if self.phase in (Phase.LOBBY, Phase.SCOREBOARD, Phase.WINNER_CELEBRATION):
            return 0
        now = self.pause_began_ms if self.paused else self.clock.now_ms()
        return max(0, self.phase_end_ms - now)

    def _set_phase(self, phase: Phase, duration_ms: int) -> None:
        self.phase = phase
        self.paused = False
        now = self.clock.now_ms()
        self.phase_start_ms = now
        self.phase_duration_ms = max(1, duration_ms)
        self.phase_end_ms = now + duration_ms
        self._bump()

    def add_player(self, name: str, player_id: PlayerId | None = None) -> tuple[PlayerState | None, str | None]:
        clean = " ".join(name.strip().split())[:16]
        if not clean:
            return None, "Type a name first."
        if self.phase != Phase.LOBBY:
            return None, "Game already in progress."
        for p in self.players.values():
            if p.name.lower() == clean.lower():
                return None, "That name is taken."
        pid = player_id or PlayerId(f"p_{self._next_id_seq}")
        self._next_id_seq += 1
        cidx = self._next_color_idx % len(AVATAR_HEX)
        self._next_color_idx += 1
        ps = PlayerState(
            id=pid,
            name=clean,
            color_idx=cidx,
            avatar_color=AVATAR_HEX[cidx],
            is_host=not any(p.is_host for p in self.players.values()),
            connected=True,
            last_seen_ms=self.clock.now_ms(),
            joined_ms=self.clock.now_ms(),
        )
        self.players[pid] = ps
        self.player_order.append(pid)
        self._bump()
        return ps, None

    def add_spectator(self, name: str, spectator_id: SpectatorId | None = None) -> tuple[SpectatorState | None, str | None]:
        clean = " ".join(name.strip().split())[:16] or "Spectator"
        sid = spectator_id or SpectatorId(f"s_{self._next_id_seq}")
        self._next_id_seq += 1
        ss = SpectatorState(id=sid, name=clean, connected=True, last_seen_ms=self.clock.now_ms())
        self.spectators[sid] = ss
        self._bump()
        return ss, None

    def connected_players(self) -> list[PlayerState]:
        return [self.players[pid] for pid in self.player_order if pid in self.players and self.players[pid].connected]

    def _begin_round(self) -> None:
        self.round_num += 1
        self.submissions.clear()
        self.votes.clear()
        self.spec_votes.clear()
        self.last_results.clear()
        self._setup_round_prompt()
        self._set_phase(Phase.ANSWERING, self.answer_ms)

    def _setup_round_prompt(self) -> None:
        self.prompt_text = f"Round {self.round_num}"

    def _score_round(self) -> None:
        counts: dict[str, int] = {}
        for v in self.votes.values():
            key = str(v)
            counts[key] = counts.get(key, 0) + 1
        results = []
        for pid, sub in self.submissions.items():
            vc = counts.get(pid, 0)
            pts = vc * 150
            if pid in self.players:
                self.players[pid].score += pts
                self.players[pid].total_votes += vc
            results.append({"author": self.players[pid].name, "text": str(sub), "votes": vc, "points": pts})
        self.last_results = sorted(results, key=lambda r: -r["points"])
        self._set_phase(Phase.REVEAL, self.reveal_ms)

    def tick(self) -> list[dict[str, Any]]:
        if self.paused:
            return []
        now = self.clock.now_ms()
        active = self.connected_players()
        if self.phase == Phase.ANSWERING:
            if (active and all(p.id in self.submissions for p in active)) or now >= self.phase_end_ms:
                for p in active:
                    if p.id not in self.submissions:
                        self.submissions[p.id] = "[no submission]"
                self._set_phase(Phase.VOTING, self.vote_ms)
        elif self.phase == Phase.VOTING:
            if (active and all(p.id in self.votes for p in active)) or now >= self.phase_end_ms:
                self._score_round()
        elif self.phase == Phase.REVEAL and now >= self.phase_end_ms:
            if self.round_num < self.total_rounds:
                self._set_phase(Phase.SCOREBOARD, 0)
            else:
                self._set_phase(Phase.WINNER_CELEBRATION, 0)
        return []

    def handle_player_command(self, player_id: PlayerId, cmd_type: str, payload: dict[str, Any]) -> CommandResult:
        if player_id not in self.players:
            return CommandResult(False, "Player not found.", "UNKNOWN_PLAYER")
        if cmd_type == "answer":
            if self.phase != Phase.ANSWERING:
                return CommandResult(False, "Not in answering phase.", "INVALID_PHASE")
            if player_id in self.submissions:
                return CommandResult(False, "Already submitted.", "DUPLICATE_SUBMISSION")
            text = str(payload.get("text", "")).strip()
            if not text:
                return CommandResult(False, "Write something first.", "EMPTY_ANSWER")
            self.submissions[player_id] = text[:200]
            self._bump()
            return CommandResult(True)
        if cmd_type == "vote":
            if self.phase != Phase.VOTING:
                return CommandResult(False, "Not in voting phase.", "INVALID_PHASE")
            if player_id in self.votes:
                return CommandResult(False, "Already voted.", "DUPLICATE_VOTE")
            target = str(payload.get("target", ""))
            if target == player_id:
                return CommandResult(False, "Cannot vote for yourself.", "SELF_VOTE_FORBIDDEN")
            if target != "ABSTAIN" and target not in self.submissions:
                return CommandResult(False, "Invalid vote target.", "INVALID_PICK")
            self.votes[player_id] = target
            self._bump()
            return CommandResult(True)
        return CommandResult(False, f"Unsupported command: {cmd_type}", "UNKNOWN_COMMAND")

    def handle_spectator_command(self, spectator_id: SpectatorId, cmd_type: str, payload: dict[str, Any]) -> CommandResult:
        if cmd_type == "vote" and self.phase == Phase.VOTING:
            self.spec_votes[spectator_id] = str(payload.get("target", "ABSTAIN"))
            self._bump()
            return CommandResult(True)
        return CommandResult(False, "Cannot vote now.", "INVALID_PHASE")

    def handle_host_command(self, actor_id: str, cmd_type: str, payload: dict[str, Any]) -> CommandResult:
        if actor_id != "__host__":
            p = self.players.get(PlayerId(actor_id))
            if not p or not p.is_host:
                return CommandResult(False, "Host privileges required.", "FORBIDDEN")
        if cmd_type == "start":
            if len(self.connected_players()) < self.min_players:
                return CommandResult(False, f"Need at least {self.min_players} players.", "NOT_ENOUGH_PLAYERS")
            self.round_num = 0
            for pl in self.players.values():
                pl.score = 0
            self._begin_round()
            return CommandResult(True)
        if cmd_type == "next_round" and self.phase == Phase.SCOREBOARD:
            self._begin_round()
            return CommandResult(True)
        if cmd_type == "skip_phase":
            self.phase_end_ms = self.clock.now_ms()
            self.tick()
            return CommandResult(True)
        if cmd_type == "return_lobby":
            self.round_num = 0
            self._set_phase(Phase.LOBBY, 0)
            return CommandResult(True)
        if cmd_type == "pause":
            self.paused = True
            self.pause_began_ms = self.clock.now_ms()
            self._bump()
            return CommandResult(True)
        if cmd_type == "resume":
            if self.paused:
                delta = self.clock.now_ms() - self.pause_began_ms
                self.phase_start_ms += delta
                self.phase_end_ms += delta
                self.paused = False
                self._bump()
            return CommandResult(True)
        return CommandResult(False, f"Unsupported host command: {cmd_type}", "UNKNOWN_COMMAND")

    def project_for_player(self, player_id: PlayerId) -> dict[str, Any]:
        p = self.players[player_id]
        screen = "hold"
        if self.phase == Phase.LOBBY:
            screen = "waiting"
        elif self.phase == Phase.ANSWERING and player_id not in self.submissions:
            screen = "answer"
        elif self.phase == Phase.VOTING and player_id not in self.votes:
            screen = "modeVote"
        elif self.phase == Phase.SCOREBOARD and p.is_host:
            screen = "roundEnd"
        elif self.phase == Phase.WINNER_CELEBRATION and p.is_host:
            screen = "podium"

        out: dict[str, Any] = {
            "role": "player",
            "mode": self.mode_id,
            "room": self.room_code,
            "phase": self.phase.value,
            "screen": screen,
            "state_version": self.state_version,
            "player_id": p.id,
            "name": p.name,
            "host": p.is_host,
            "score": p.score,
            "roundNum": self.round_num,
            "rounds": self.total_rounds,
            "secs": self.remaining_ms() // 1000,
            "totalSecs": max(1, self.phase_duration_ms // 1000),
            "prompt": self.prompt_text,
        }
        if screen == "modeVote":
            out["options"] = [
                {"id": pid, "text": str(sub)}
                for pid, sub in self.submissions.items()
                if pid != player_id
            ]
        return out

    def project_for_spectator(self, spectator_id: SpectatorId) -> dict[str, Any]:
        return {
            "role": "spectator",
            "mode": self.mode_id,
            "room": self.room_code,
            "phase": self.phase.value,
            "screen": "hold",
            "state_version": self.state_version,
            "secs": self.remaining_ms() // 1000,
            "note": f"Watching {self.display_name}",
        }

    def project_for_presentation(self) -> dict[str, Any]:
        return {
            "role": "presentation",
            "mode": self.mode_id,
            "modeName": self.display_name,
            "room": self.room_code,
            "phase": self.phase.value,
            "state_version": self.state_version,
            "roundNum": self.round_num,
            "totalRounds": self.total_rounds,
            "secs": self.remaining_ms() // 1000,
            "totalSecs": max(1, self.phase_duration_ms // 1000),
            "prompt": self.prompt_text,
            "players": [
                {"id": p.id, "name": p.name, "color": p.avatar_color, "score": p.score, "connected": p.connected, "host": p.is_host}
                for p in self.players.values()
            ],
            "results": self.last_results if self.phase in (Phase.REVEAL, Phase.SCOREBOARD, Phase.WINNER_CELEBRATION) else [],
        }

    def project_for_host(self) -> dict[str, Any]:
        d = self.project_for_presentation()
        d["role"] = "host"
        return d


class TheDefendantGame(_BasePartyMode):
    mode_id = "the_defendant"
    display_name = "The Defendant"
    description = "One player stands trial for a ridiculous fictional crime while everyone invents alibis and verdicts."

    CRIMES = (
        "illegally replacing every office chair with a bouncy ball",
        "teaching a raccoon to file corporate taxes",
        "stealing 400 traffic cones to build a backyard maze",
        "renaming all neighborhood Wi-Fi networks to 'Printer_Offline'",
    )

    def _setup_round_prompt(self) -> None:
        active = self.connected_players()
        defendant = active[(self.round_num - 1) % len(active)] if active else None
        crime = self.rng.choice(self.CRIMES)
        name = defendant.name if defendant else "Someone"
        self.prompt_text = f"COURT IN SESSION: {name} is accused of {crime}. Write your best legal defense or witness testimony!"


class TerribleInvestmentsGame(_BasePartyMode):
    mode_id = "terrible_investments"
    display_name = "Terrible Investments"
    description = "Pitch terrible fictional startups and invest fake venture capital in the funniest ideas."

    CATEGORIES = (
        "Smart Kitchen Appliance for Pets",
        "Subscription Box for Mild Inconveniences",
        "Luxury Fitness App for Couch Potatoes",
        "Eco-Friendly Alternative to Homework",
    )

    def _setup_round_prompt(self) -> None:
        cat = self.rng.choice(self.CATEGORIES)
        self.prompt_text = f"SHARK PITCH — Category: {cat}. Invent a startup name and 1-sentence pitch!"


class CertifiedLiarGame(_BasePartyMode):
    mode_id = "certified_liar"
    display_name = "Certified Liar"
    description = "Invent believable fake answers to weird trivia and spot the one verified truth."

    DEFAULT_TRIVIA = (
        ("What is the official national animal of Scotland?", "Unicorn"),
        ("In Switzerland, it is illegal to own just one of which pet?", "Guinea pig"),
        ("What was bubble wrap originally invented to be in 1957?", "Textured wallpaper"),
    )

    def __init__(self, room_code: RoomCode, trivia: list[tuple[str, str]] | None = None, **kwargs: Any) -> None:
        self.trivia_pool = list(trivia or self.DEFAULT_TRIVIA)
        self.correct_answer: str = ""
        super().__init__(room_code, **kwargs)

    def _setup_round_prompt(self) -> None:
        q, a = self.rng.choice(self.trivia_pool)
        self.prompt_text = q
        self.correct_answer = a

    def _score_round(self) -> None:
        counts: dict[str, int] = {}
        for v in self.votes.values():
            counts[str(v)] = counts.get(str(v), 0) + 1
        # Reward players who guessed "__TRUTH__" (+300) and players who fooled others (+200 per fool)
        results = [{"author": "VERIFIED TRUTH", "text": self.correct_answer, "votes": counts.get("__TRUTH__", 0), "points": 0, "isTruth": True}]
        for pid, v in self.votes.items():
            if v == "__TRUTH__" and pid in self.players:
                self.players[pid].score += 300
        for pid, sub in self.submissions.items():
            fooled = counts.get(pid, 0)
            pts = fooled * 200
            if pid in self.players:
                self.players[pid].score += pts
            results.append({"author": self.players[pid].name, "text": str(sub), "votes": fooled, "points": pts, "isTruth": False})
        self.last_results = results
        self._set_phase(Phase.REVEAL, self.reveal_ms)

    def handle_player_command(self, player_id: PlayerId, cmd_type: str, payload: dict[str, Any]) -> CommandResult:
        if cmd_type == "vote" and self.phase == Phase.VOTING and str(payload.get("target", "")) == "__TRUTH__":
            if player_id in self.votes:
                return CommandResult(False, "Already voted.", "DUPLICATE_VOTE")
            self.votes[player_id] = "__TRUTH__"
            self._bump()
            return CommandResult(True)
        return super().handle_player_command(player_id, cmd_type, payload)

    def project_for_player(self, player_id: PlayerId) -> dict[str, Any]:
        d = super().project_for_player(player_id)
        if d.get("screen") == "modeVote":
            opts = list(d.get("options", []))
            opts.append({"id": "__TRUTH__", "text": self.correct_answer})
            self.rng.Random(self.round_num).shuffle(opts) if hasattr(self.rng, "Random") else random.Random(self.round_num).shuffle(opts)
            d["options"] = opts
        return d


class AbsoluteCinemaGame(_BasePartyMode):
    mode_id = "absolute_cinema"
    display_name = "Absolute Cinema"
    description = "Write chaotic movie scenes and vote on the most cinematic disaster."

    SEEDS = (
        "INT. SUBWAY CAR - MIDNIGHT. The raccoon opens the briefcase...",
        "EXT. VOLCANO RIM - DAWN. 'I told you not to bring the tuba,' she whispered...",
        "INT. GROCERY AISLE 4 - NOON. Everyone froze when the cereal box spoke...",
    )

    def _setup_round_prompt(self) -> None:
        self.prompt_text = f"CONTINUE THE SCRIPT: {self.rng.choice(self.SEEDS)}"


class BreakingNewsGame(_BasePartyMode):
    mode_id = "breaking_news"
    display_name = "Breaking News"
    description = "Write absurd parody headlines and live field-correspondent quotes."

    ANCHORS = (
        "BREAKING: Local mayor declares Tuesday 'Optional' after...",
        "LIVE UPDATE: Scientists baffled as every pigeon in town begins...",
        "TRAFFIC ALERT: Highway 9 closed indefinitely due to...",
    )

    def _setup_round_prompt(self) -> None:
        self.prompt_text = f"NEWS DESK: Complete the chyron — {self.rng.choice(self.ANCHORS)}"


class DoodleDuelGame(_BasePartyMode):
    mode_id = "doodle_duel"
    display_name = "Doodle Duel"
    description = "Draw bizarre prompts on your phone canvas and vote on the best masterpiece."

    DOODLE_PROMPTS = (
        "A giraffe trying to parallel park",
        "An angry toaster",
        "A penguin wearing a tuxedo to the gym",
        "A wizard who forgot their glasses",
    )

    def _setup_round_prompt(self) -> None:
        self.prompt_text = f"DRAW THIS: {self.rng.choice(self.DOODLE_PROMPTS)}"

    def handle_player_command(self, player_id: PlayerId, cmd_type: str, payload: dict[str, Any]) -> CommandResult:
        if cmd_type == "answer":
            if self.phase != Phase.ANSWERING:
                return CommandResult(False, "Not in drawing phase.", "INVALID_PHASE")
            if player_id in self.submissions:
                return CommandResult(False, "Already submitted.", "DUPLICATE_SUBMISSION")
            data = str(payload.get("drawing", payload.get("text", ""))).strip()
            if not data or len(data) > 150_000:
                return CommandResult(False, "Invalid or oversized drawing.", "INVALID_DRAWING")
            self.submissions[player_id] = data
            self._bump()
            return CommandResult(True)
        return super().handle_player_command(player_id, cmd_type, payload)


class AbsoluteChaosGame(_BasePartyMode):
    mode_id = "absolute_chaos"
    display_name = "Absolute Chaos"
    description = "A mixed-mode party playlist cycling through mechanics and modifiers."

    CHAOS_PROMPTS = (
        "CHAOS ROUND (Courtroom): Defend a flamingo accused of tax fraud!",
        "CHAOS ROUND (Startup): Pitch a dating app for ghosts!",
        "CHAOS ROUND (News): Write a breaking headline about a rogue Roomba!",
    )

    def _setup_round_prompt(self) -> None:
        self.prompt_text = self.rng.choice(self.CHAOS_PROMPTS)


ALL_EXTRA_MODES: tuple[type[GameMode], ...] = (
    TheDefendantGame,
    TerribleInvestmentsGame,
    CertifiedLiarGame,
    AbsoluteCinemaGame,
    BreakingNewsGame,
    DoodleDuelGame,
    AbsoluteChaosGame,
)
