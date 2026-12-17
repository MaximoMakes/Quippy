"""Classic Quippy & Last Lash deterministic state machine (Phase 1 & Phase 6)."""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any

from .clock import Clock, MonotonicClock
from .mode import GameMode
from .types import (
    ANSWER_PRESETS_MS,
    AUDIENCE_BONUS,
    AVATAR_HEX,
    BEST_QUIP_MS,
    FINAL_ANSWER_PRESETS_MS,
    FINAL_REVEAL_MS,
    FINAL_VOTE_PRESETS_MS,
    INTRO_MS,
    NO_ANSWER_DEFAULTS,
    REVEAL_MS,
    TIMER_LABELS,
    VOTE_PRESETS_MS,
    CommandResult,
    MatchId,
    Phase,
    PlayerId,
    PlayerState,
    RoomCode,
    SpectatorId,
    SpectatorState,
)


@dataclass
class Matchup:
    id: MatchId
    prompt: str
    player_a: PlayerId
    player_b: PlayerId
    ans_a: str | None = None
    ans_b: str | None = None
    swap_display: bool = False  # Randomizes A/B presentation order
    hidden_a: bool = False
    hidden_b: bool = False
    votes_a: set[PlayerId] = field(default_factory=set)
    votes_b: set[PlayerId] = field(default_factory=set)
    votes_abstain: set[PlayerId] = field(default_factory=set)
    aud_votes_a: set[SpectatorId] = field(default_factory=set)
    aud_votes_b: set[SpectatorId] = field(default_factory=set)
    aud_votes_abstain: set[SpectatorId] = field(default_factory=set)
    landslide: bool = False
    aud_winner: str = ""
    points_a: int = 0
    points_b: int = 0
    scored: bool = False

    def has_voted(self, pid: PlayerId) -> bool:
        return pid in self.votes_a or pid in self.votes_b or pid in self.votes_abstain

    def has_audience_voted(self, sid: SpectatorId) -> bool:
        return (
            sid in self.aud_votes_a
            or sid in self.aud_votes_b
            or sid in self.aud_votes_abstain
        )

    def display_answers(self) -> tuple[str, str]:
        a_txt = "[removed by host]" if self.hidden_a else (self.ans_a or "")
        b_txt = "[removed by host]" if self.hidden_b else (self.ans_b or "")
        return (b_txt, a_txt) if self.swap_display else (a_txt, b_txt)

    def map_display_pick(self, pick: str) -> str:
        """Maps client-facing 'A'/'B' to internal 'A'/'B' respecting swap_display."""
        if pick not in ("A", "B"):
            return pick
        if self.swap_display:
            return "B" if pick == "A" else "A"
        return pick


@dataclass
class FinalEntry:
    author: PlayerId
    answer: str | None = None
    hidden: bool = False
    votes: list[PlayerId] = field(default_factory=list)  # Three vote credits may stack.
    aud_votes: set[SpectatorId] = field(default_factory=set)
    aud_favorite: bool = False
    points_earned: int = 0


@dataclass
class QuipRecord:
    prompt: str
    answer: str
    author: PlayerId
    votes: int
    total_voters: int
    landslide: bool
    points_earned: int
    round_num: int
    is_final: bool

    @property
    def ratio(self) -> float:
        return self.votes / self.total_voters if self.total_voters > 0 else 0.0


@dataclass
class ClassicSettings:
    total_rounds: int = 3
    timer_mode: int = 1  # 0=Short, 1=Normal, 2=Relaxed
    max_answer_length: int = 120
    anonymous_results: bool = False
    auto_advance_reveal: bool = True
    include_intro: bool = True
    min_players: int = 3
    landslide_multiplier: int = 2
    audience_bonus: int = AUDIENCE_BONUS
    fast_paced: bool = False


class ClassicGame(GameMode):
    mode_id = "classic"
    display_name = "Classic Quippy"
    description = "Write witty answers to prompts, vote head-to-head, and survive The Last Lash."
    min_players = 3
    max_players = 64

    def __init__(
        self,
        room_code: RoomCode,
        prompts: list[str] | None = None,
        clock: Clock | None = None,
        seed: int | None = None,
        settings: ClassicSettings | None = None,
    ) -> None:
        self.room_code = room_code
        self.clock: Clock = clock or MonotonicClock()
        self.rng = random.Random(seed)
        self.settings = settings or ClassicSettings()

        self.phase: Phase = Phase.LOBBY
        self.state_version: int = 1
        self.round_num: int = 0
        self.current_matchup_idx: int = 0
        self.matchup_serial: int = 0
        self.phase_start_ms: int = self.clock.now_ms()
        self.phase_end_ms: int = self.phase_start_ms
        self.phase_duration_ms: int = 1
        self.paused: bool = False
        self.pause_began_ms: int = 0
        self.phase_serial = 0
        self.narration_enabled = False
        self.narration_until_ms = 0
        self.narration_remaining_ms = 0
        self.narration_min_end_ms = 0

        self.players: dict[PlayerId, PlayerState] = {}
        self.player_order: list[PlayerId] = []
        self.spectators: dict[SpectatorId, SpectatorState] = {}
        self.banned_names: set[str] = set()
        self._next_color_idx: int = 0
        self._next_id_seq: int = 1

        self.prompt_pool: list[str] = list(prompts or [])
        self._deck: list[str] = []
        self._used_prompts: set[str] = set()
        self._recent_pairs: set[frozenset[PlayerId]] = set()

        self.matchups: list[Matchup] = []
        self.final_prompt: str = ""
        self.final_entries: list[FinalEntry] = []
        self.final_voters: set[PlayerId] = set()
        self.final_aud_voters: set[SpectatorId] = set()
        self.best_quip: QuipRecord | None = None
        self.pending_events: list[dict[str, Any]] = []
        self.active_modifiers: list[str] = []

    def _bump(self) -> None:
        self.state_version += 1

    def _emit(self, event_type: str, **data: Any) -> None:
        self.pending_events.append({"type": event_type, "room": self.room_code, **data})

    def get_phase(self) -> Phase:
        return self.phase

    def _effective_now_ms(self) -> int:
        return self.pause_began_ms if self.paused else self.clock.now_ms()

    def remaining_ms(self) -> int:
        if self.phase in (Phase.LOBBY, Phase.SCOREBOARD, Phase.WINNER_CELEBRATION):
            return 0
        if self.narration_until_ms:
            return self.narration_remaining_ms
        return max(0, self.phase_end_ms - self._effective_now_ms())

    def set_narration_enabled(self, enabled: bool) -> None:
        self.narration_enabled = enabled
        if not enabled:
            self.complete_narration(self.phase_serial, grace=False)

    def complete_narration(self, serial: int, *, grace: bool = True) -> bool:
        if serial != self.phase_serial or not self.narration_until_ms:
            return False
        now = self._effective_now_ms()
        self.phase_end_ms = now + self.narration_remaining_ms
        self.narration_until_ms = 0
        self.narration_remaining_ms = 0
        self.narration_min_end_ms = now + (2500 if grace else 0)
        self._bump()
        return True

    # ------------------------------------------------------------------
    # Player & Spectator Membership
    # ------------------------------------------------------------------
    def add_player(
        self, name: str, player_id: PlayerId | None = None
    ) -> tuple[PlayerState | None, str | None]:
        clean = " ".join(name.strip().split())
        if not clean:
            return None, "Type a name first."
        clean = clean[:16]
        if clean.lower() in self.banned_names:
            return None, "You have been banned from this room."
        if self.phase != Phase.LOBBY:
            return None, "Game already in progress. Join as spectator."
        for p in self.players.values():
            if p.name.lower() == clean.lower():
                return None, "That name is taken."

        pid = player_id or PlayerId(f"p_{self._next_id_seq}")
        self._next_id_seq += 1
        cidx = self._next_color_idx % len(AVATAR_HEX)
        self._next_color_idx += 1
        is_host = self._get_host() is None
        now = self.clock.now_ms()
        ps = PlayerState(
            id=pid,
            name=clean,
            color_idx=cidx,
            avatar_color=AVATAR_HEX[cidx],
            is_host=is_host,
            connected=True,
            last_seen_ms=now,
            joined_ms=now,
        )
        self.players[pid] = ps
        self.player_order.append(pid)
        self._bump()
        self._emit("player_joined", player_id=pid, name=clean, is_host=is_host)
        return ps, None

    def add_spectator(
        self, name: str, spectator_id: SpectatorId | None = None
    ) -> tuple[SpectatorState | None, str | None]:
        clean = " ".join(name.strip().split())[:16] or "Spectator"
        if clean.lower() in self.banned_names:
            return None, "You have been banned from this room."
        sid = spectator_id or SpectatorId(f"s_{self._next_id_seq}")
        self._next_id_seq += 1
        now = self.clock.now_ms()
        ss = SpectatorState(
            id=sid, name=clean, connected=True, last_seen_ms=now, joined_ms=now
        )
        self.spectators[sid] = ss
        self._bump()
        self._emit("spectator_joined", spectator_id=sid, name=clean)
        return ss, None

    def set_player_connected(self, pid: PlayerId, connected: bool) -> None:
        p = self.players.get(pid)
        if not p:
            return
        p.connected = connected
        p.last_seen_ms = self.clock.now_ms()
        if not connected and p.is_host:
            self._ensure_host()
        self._bump()

    def set_spectator_connected(self, sid: SpectatorId, connected: bool) -> None:
        s = self.spectators.get(sid)
        if not s:
            return
        s.connected = connected
        s.last_seen_ms = self.clock.now_ms()
        self._bump()

    def remove_player(self, pid: PlayerId) -> None:
        p = self.players.pop(pid, None)
        if not p:
            return
        if pid in self.player_order:
            self.player_order.remove(pid)
        for m in self.matchups:
            m.votes_a.discard(pid)
            m.votes_b.discard(pid)
            m.votes_abstain.discard(pid)
        if p.is_host:
            self._ensure_host()
        self._bump()

    def _get_host(self) -> PlayerState | None:
        for pid in self.player_order:
            p = self.players.get(pid)
            if p and p.is_host:
                return p
        return None

    def _ensure_host(self) -> None:
        h = self._get_host()
        if h and h.connected:
            return
        for pid in self.player_order:
            p = self.players.get(pid)
            if p and p.connected:
                if h:
                    h.is_host = False
                p.is_host = True
                self._emit("host_transferred", new_host=pid)
                return

    def connected_players(self) -> list[PlayerState]:
        return [
            self.players[pid]
            for pid in self.player_order
            if pid in self.players and self.players[pid].connected
        ]

    # ------------------------------------------------------------------
    # Prompts & Pairing
    # ------------------------------------------------------------------
    def set_prompts(self, prompts: list[str]) -> None:
        self.prompt_pool = [p.strip() for p in prompts if p and p.strip()]
        self._deck.clear()
        self._bump()

    def _next_prompt(self) -> str:
        if not self._deck:
            available = [p for p in self.prompt_pool if p not in self._used_prompts]
            if not available:
                self._used_prompts.clear()
                available = list(self.prompt_pool)
            if not available:
                return "Write something funny about _____."
            self._deck = available
            self.rng.shuffle(self._deck)
        prompt = self._deck.pop()
        self._used_prompts.add(prompt)
        return prompt

    def _build_ring_pairs(self, active: list[PlayerState]) -> list[tuple[PlayerId, PlayerId]]:
        ids = [p.id for p in active]
        best_order = list(ids)
        if len(ids) >= 4:
            # Try several shuffles to minimize repeat pairings from prior rounds
            best_overlap = 10**9
            for _ in range(12):
                cand = list(ids)
                self.rng.shuffle(cand)
                overlap = sum(
                    1
                    for i in range(len(cand))
                    if frozenset((cand[i], cand[(i + 1) % len(cand)])) in self._recent_pairs
                )
                if overlap < best_overlap:
                    best_overlap = overlap
                    best_order = cand
                    if overlap == 0:
                        break
        else:
            self.rng.shuffle(best_order)

        pairs: list[tuple[PlayerId, PlayerId]] = []
        for i in range(len(best_order)):
            a = best_order[i]
            b = best_order[(i + 1) % len(best_order)]
            pairs.append((a, b))
            self._recent_pairs.add(frozenset((a, b)))
        return pairs

    # ------------------------------------------------------------------
    # Timing & Scoring Helpers
    # ------------------------------------------------------------------
    def _answer_ms(self) -> int:
        base = ANSWER_PRESETS_MS[self.settings.timer_mode]
        return max(15_000, base // 2) if self.settings.fast_paced else base

    def _vote_ms(self) -> int:
        base = VOTE_PRESETS_MS[self.settings.timer_mode]
        return max(8_000, base // 2) if self.settings.fast_paced else base

    def _final_answer_ms(self) -> int:
        return FINAL_ANSWER_PRESETS_MS[self.settings.timer_mode]

    def _final_vote_ms(self) -> int:
        return FINAL_VOTE_PRESETS_MS[self.settings.timer_mode]

    def is_final_round(self) -> bool:
        return self.settings.total_rounds >= 2 and self.round_num == self.settings.total_rounds

    def points_per_vote(self) -> int:
        if self.is_final_round():
            return max(200, min(self.round_num, 3) * 100)
        return min(max(1, self.round_num), 3) * 100

    def landslide_bonus(self) -> int:
        return self.points_per_vote() * self.settings.landslide_multiplier

    # ------------------------------------------------------------------
    # Phase Transitions
    # ------------------------------------------------------------------
    def _set_phase(self, new_phase: Phase, duration_ms: int) -> None:
        self.phase = new_phase
        self.paused = False
        self.pause_began_ms = 0
        now = self.clock.now_ms()
        self.phase_start_ms = now
        self.phase_duration_ms = max(1, duration_ms)
        self.phase_end_ms = now + duration_ms
        self.phase_serial += 1
        self.narration_until_ms = 0
        self.narration_remaining_ms = 0
        self.narration_min_end_ms = 0
        if self.narration_enabled and new_phase in (
            Phase.INTRODUCTION, Phase.ANSWERING, Phase.VOTING, Phase.REVEAL,
            Phase.FINAL_ANSWERING, Phase.FINAL_VOTING, Phase.FINAL_REVEAL, Phase.BEST_QUIP,
        ):
            self.narration_remaining_ms = duration_ms
            self.narration_until_ms = now + (300_000 if new_phase == Phase.FINAL_VOTING else 120_000)
        if new_phase in (Phase.VOTING, Phase.FINAL_VOTING):
            self.matchup_serial += 1
        self._bump()
        self._emit("phase_changed", phase=new_phase.value, round_num=self.round_num)

    def _start_round(self) -> None:
        active = self.connected_players()
        if len(active) < 2:
            if self.round_num > 0:
                self._finish_game()
            else:
                self._set_phase(Phase.LOBBY, 0)
            return

        self.round_num += 1
        if self.is_final_round():
            self.final_prompt = self._next_prompt()
            self.final_entries = [FinalEntry(author=p.id) for p in active]
            # Fix the anonymous display order before answers arrive so audio can be pre-rendered.
            self.rng.shuffle(self.final_entries)
            self.final_voters.clear()
            self.final_aud_voters.clear()
            if self.settings.include_intro:
                self._set_phase(Phase.INTRODUCTION, INTRO_MS)
            else:
                self._set_phase(Phase.FINAL_ANSWERING, self._final_answer_ms())
            return

        pairs = self._build_ring_pairs(active)
        self.matchups = []
        for idx, (pa, pb) in enumerate(pairs):
            self.matchups.append(
                Matchup(
                    id=MatchId(f"r{self.round_num}_m{idx}"),
                    prompt=self._next_prompt(),
                    player_a=pa,
                    player_b=pb,
                    swap_display=bool(self.rng.randint(0, 1)),
                )
            )
        self.current_matchup_idx = 0
        if self.settings.include_intro:
            self._set_phase(Phase.INTRODUCTION, INTRO_MS)
        else:
            self._set_phase(Phase.ANSWERING, self._answer_ms())

    def _start_voting(self) -> None:
        if not self.matchups:
            self._finish_game()
            return
        for m in self.matchups:
            if m.ans_a is None:
                m.ans_a = self.rng.choice(NO_ANSWER_DEFAULTS)
            if m.ans_b is None:
                m.ans_b = self.rng.choice(NO_ANSWER_DEFAULTS)
        self.current_matchup_idx = 0
        self._set_phase(Phase.VOTING, self._vote_ms())

    def _score_current_matchup(self) -> None:
        if not self.matchups or not (0 <= self.current_matchup_idx < len(self.matchups)):
            return
        m = self.matchups[self.current_matchup_idx]
        if m.scored:
            return
        m.scored = True

        multiplier = min(max(1, self.round_num), 3)
        va = len(m.votes_a)
        vb = len(m.votes_b)
        total = va + vb
        pool = 1000 * multiplier
        # A fixed matchup pool avoids giving larger rooms more scoring power.
        earn_a = (pool * va + total // 2) // total if total else 0
        earn_b = pool - earn_a if total else 0
        bonus_a = 100 * multiplier if va > vb else 0
        bonus_b = 100 * multiplier if vb > va else 0

        aud_a, aud_b = len(m.aud_votes_a), len(m.aud_votes_b)
        eligible = {p.id for p in self.connected_players() if p.id not in (m.player_a, m.player_b)}
        if eligible and (eligible <= m.votes_a or eligible <= m.votes_b):
            sweep_a = eligible <= m.votes_a and vb == 0 and (aud_a + aud_b == 0 or aud_a > aud_b)
            sweep_b = eligible <= m.votes_b and va == 0 and (aud_a + aud_b == 0 or aud_b > aud_a)
            m.landslide = sweep_a or sweep_b
            if sweep_a:
                bonus_a = 250 * multiplier
            elif sweep_b:
                bonus_b = 250 * multiplier

        if len(m.aud_votes_a) > len(m.aud_votes_b):
            m.aud_winner = "A"
            bonus_a += self.settings.audience_bonus
        elif len(m.aud_votes_b) > len(m.aud_votes_a):
            m.aud_winner = "B"
            bonus_b += self.settings.audience_bonus

        m.points_a = earn_a + bonus_a
        m.points_b = earn_b + bonus_b

        pa = self.players.get(m.player_a)
        pb = self.players.get(m.player_b)
        if pa:
            pa.score += m.points_a
            pa.regular_votes += va
            pa.audience_votes += len(m.aud_votes_a)
            pa.bonus_points += bonus_a
            pa.total_votes += va
        if pb:
            pb.score += m.points_b
            pb.regular_votes += vb
            pb.audience_votes += len(m.aud_votes_b)
            pb.bonus_points += bonus_b
            pb.total_votes += vb

        total_voters = va + vb
        self._consider_best_quip(
            m.prompt, m.ans_a or "", m.player_a, va, total_voters, m.landslide and va > 0, m.points_a, False
        )
        self._consider_best_quip(
            m.prompt, m.ans_b or "", m.player_b, vb, total_voters, m.landslide and vb > 0, m.points_b, False
        )
        self._emit(
            "matchup_scored",
            matchup_id=m.id,
            landslide=m.landslide,
            votes_a=va,
            votes_b=vb,
        )
        reveal_ms = REVEAL_MS if self.settings.auto_advance_reveal else 0
        self._set_phase(Phase.REVEAL, reveal_ms)

    def _start_final_voting(self) -> None:
        if not self.final_entries:
            self._finish_game()
            return
        for fe in self.final_entries:
            if fe.answer is None:
                fe.answer = self.rng.choice(NO_ANSWER_DEFAULTS)
        self.final_voters.clear()
        self.final_aud_voters.clear()
        self._set_phase(Phase.FINAL_VOTING, self._final_vote_ms())

    def _score_final_voting(self) -> None:
        if not self.final_entries:
            self._finish_game()
            return
        # Triple the round-one vote value for the shared finale.
        pts = 300

        best_aud = 0
        best_aud_count = 0
        for fe in self.final_entries:
            av = len(fe.aud_votes)
            if av > best_aud:
                best_aud = av
                best_aud_count = 1
            elif av == best_aud and av > 0:
                best_aud_count += 1

        total_votes_cast = 0
        top_votes = 0
        top_vote_count = 0
        for fe in self.final_entries:
            v = len(fe.votes)
            total_votes_cast += v
            if v > top_votes:
                top_votes = v
                top_vote_count = 1
            elif v == top_votes and v > 0:
                top_vote_count += 1

        for fe in self.final_entries:
            v = len(fe.votes)
            bonus = 0
            if best_aud > 0 and best_aud_count == 1 and len(fe.aud_votes) == best_aud:
                fe.aud_favorite = True
                bonus += self.settings.audience_bonus
            earned = v * pts + bonus
            fe.points_earned = earned
            author = self.players.get(fe.author)
            if author:
                author.score += earned
                author.regular_votes += v
                author.audience_votes += len(fe.aud_votes)
                author.bonus_points += bonus
                author.total_votes += v
            is_sweep = (
                top_votes >= 2
                and top_vote_count == 1
                and v == top_votes
                and v == total_votes_cast
            )
            self._consider_best_quip(
                self.final_prompt,
                fe.answer or "",
                fe.author,
                v,
                total_votes_cast,
                is_sweep,
                earned,
                True,
            )

        self._set_phase(Phase.FINAL_REVEAL, FINAL_REVEAL_MS)

    def _consider_best_quip(
        self,
        prompt: str,
        answer: str,
        author: PlayerId,
        votes: int,
        total_voters: int,
        landslide: bool,
        pts: int,
        is_final: bool,
    ) -> None:
        if votes <= 0:
            return
        cand = QuipRecord(
            prompt=prompt,
            answer=answer,
            author=author,
            votes=votes,
            total_voters=total_voters,
            landslide=landslide,
            points_earned=pts,
            round_num=self.round_num,
            is_final=is_final,
        )
        if self.best_quip is None:
            self.best_quip = cand
            return
        cur = self.best_quip
        if (cand.votes, cand.landslide, cand.ratio, cand.points_earned) > (
            cur.votes,
            cur.landslide,
            cur.ratio,
            cur.points_earned,
        ):
            self.best_quip = cand

    def _finish_game(self) -> None:
        if self.best_quip is not None:
            self._set_phase(Phase.BEST_QUIP, BEST_QUIP_MS)
        else:
            self._set_phase(Phase.WINNER_CELEBRATION, 0)

    def _advance_after_reveal(self) -> None:
        self.current_matchup_idx += 1
        if self.current_matchup_idx < len(self.matchups):
            self._set_phase(Phase.VOTING, self._vote_ms())
        elif self.round_num < self.settings.total_rounds:
            self._set_phase(Phase.SCOREBOARD, 0)
        else:
            self._finish_game()

    # ------------------------------------------------------------------
    # Completion Checks
    # ------------------------------------------------------------------
    def _all_answered(self) -> bool:
        if not self.matchups:
            return False
        active_writers = 0
        for m in self.matchups:
            pa = self.players.get(m.player_a)
            pb = self.players.get(m.player_b)
            if pa and pa.connected:
                active_writers += 1
                if m.ans_a is None:
                    return False
            if pb and pb.connected:
                active_writers += 1
                if m.ans_b is None:
                    return False
        return active_writers > 0

    def _all_voted(self) -> bool:
        if not self.matchups or not (0 <= self.current_matchup_idx < len(self.matchups)):
            return False
        m = self.matchups[self.current_matchup_idx]
        eligible = 0
        for p in self.players.values():
            if p.connected and p.id not in (m.player_a, m.player_b):
                eligible += 1
                if not m.has_voted(p.id):
                    return False
        # Fix baseline 2-player deadlock: if 0 eligible voters, advance immediately
        return True if eligible == 0 else eligible > 0

    def _all_final_answered(self) -> bool:
        if not self.final_entries:
            return False
        active = 0
        for fe in self.final_entries:
            p = self.players.get(fe.author)
            if p and p.connected:
                active += 1
                if fe.answer is None:
                    return False
        return active > 0

    def _all_final_voted(self) -> bool:
        if not self.final_entries:
            return False
        eligible = 0
        for p in self.players.values():
            if p.connected:
                eligible += 1
                if p.id not in self.final_voters:
                    return False
        return eligible > 0

    def _next_unanswered(self, pid: PlayerId) -> Matchup | None:
        for m in self.matchups:
            if m.player_a == pid and m.ans_a is None:
                return m
            if m.player_b == pid and m.ans_b is None:
                return m
        return None

    # ------------------------------------------------------------------
    # Tick (Authoritative Progression)
    # ------------------------------------------------------------------
    def tick(self) -> list[dict[str, Any]]:
        if self.paused:
            events = list(self.pending_events)
            self.pending_events.clear()
            return events

        now = self.clock.now_ms()
        if self.narration_until_ms:
            if now >= self.narration_until_ms:
                self.complete_narration(self.phase_serial, grace=False)
            else:
                events = list(self.pending_events)
                self.pending_events.clear()
                return events
        if now < self.narration_min_end_ms:
            events = list(self.pending_events)
            self.pending_events.clear()
            return events

        if self.phase == Phase.INTRODUCTION and now >= self.phase_end_ms:
            if self.is_final_round():
                self._set_phase(Phase.FINAL_ANSWERING, self._final_answer_ms())
            else:
                self._set_phase(Phase.ANSWERING, self._answer_ms())
        elif self.phase == Phase.ANSWERING:
            if self._all_answered() or now >= self.phase_end_ms:
                self._start_voting()
        elif self.phase == Phase.VOTING:
            if self._all_voted() or now >= self.phase_end_ms:
                self._score_current_matchup()
        elif self.phase == Phase.REVEAL:
            if self.settings.auto_advance_reveal and now >= self.phase_end_ms:
                self._advance_after_reveal()
        elif self.phase == Phase.FINAL_ANSWERING:
            if self._all_final_answered() or now >= self.phase_end_ms:
                self._start_final_voting()
        elif self.phase == Phase.FINAL_VOTING:
            if self._all_final_voted() or now >= self.phase_end_ms:
                self._score_final_voting()
        elif self.phase == Phase.FINAL_REVEAL and now >= self.phase_end_ms:
            self._finish_game()
        elif self.phase == Phase.BEST_QUIP and now >= self.phase_end_ms:
            self._set_phase(Phase.WINNER_CELEBRATION, 0)

        events = list(self.pending_events)
        self.pending_events.clear()
        return events

    # ------------------------------------------------------------------
    # Command Handlers
    # ------------------------------------------------------------------
    def handle_player_command(
        self, player_id: PlayerId, cmd_type: str, payload: dict[str, Any]
    ) -> CommandResult:
        p = self.players.get(player_id)
        if not p:
            return CommandResult(False, "Player not found.", "UNKNOWN_PLAYER")
        p.last_seen_ms = self.clock.now_ms()

        if cmd_type == "answer":
            return self._cmd_answer(p, payload)
        if cmd_type == "vote":
            return self._cmd_vote_player(p, payload)
        if cmd_type == "final_vote":
            return self._cmd_final_vote_player(p, payload)
        if cmd_type == "custom_avatar":
            if self.phase != Phase.LOBBY:
                return CommandResult(False, "Avatars can only be changed in the lobby.", "INVALID_PHASE")
            data = str(payload.get("data", "")).strip()
            if not data.startswith(("data:image/png;base64,", "data:image/jpeg;base64,", "data:image/webp;base64,")):
                return CommandResult(False, "Avatar must be a PNG, JPEG, or WebP image.", "INVALID_AVATAR")
            if len(data) > 250_000:
                return CommandResult(False, "Avatar image too large.", "PAYLOAD_TOO_LARGE")
            p.custom_avatar_data = data
            self._bump()
            return CommandResult(True)
        if cmd_type == "clear_avatar":
            if self.phase != Phase.LOBBY:
                return CommandResult(False, "Avatars can only be changed in the lobby.", "INVALID_PHASE")
            p.custom_avatar_data = None
            self._bump()
            return CommandResult(True)
        return CommandResult(False, f"Unsupported player command: {cmd_type}", "UNKNOWN_COMMAND")

    def handle_spectator_command(
        self, spectator_id: SpectatorId, cmd_type: str, payload: dict[str, Any]
    ) -> CommandResult:
        s = self.spectators.get(spectator_id)
        if not s:
            return CommandResult(False, "Spectator not found.", "UNKNOWN_SPECTATOR")
        s.last_seen_ms = self.clock.now_ms()

        if cmd_type == "vote":
            return self._cmd_vote_spectator(s, payload)
        if cmd_type == "final_vote":
            return self._cmd_final_vote_spectator(s, payload)
        return CommandResult(False, f"Unsupported spectator command: {cmd_type}", "UNKNOWN_COMMAND")

    def handle_host_command(
        self, actor_id: str, cmd_type: str, payload: dict[str, Any]
    ) -> CommandResult:
        # Authorization: either dedicated host token ("__host__") or current host player
        if actor_id != "__host__":
            p = self.players.get(PlayerId(actor_id))
            if not p or not p.is_host:
                return CommandResult(False, "Host privileges required.", "FORBIDDEN")

        if cmd_type == "start":
            if self.phase != Phase.LOBBY:
                return CommandResult(False, "Game already started.", "INVALID_PHASE")
            if len(self.connected_players()) < self.settings.min_players:
                return CommandResult(
                    False,
                    f"Need at least {self.settings.min_players} connected players.",
                    "NOT_ENOUGH_PLAYERS",
                )
            if not self.prompt_pool and self.mode_id == "classic":
                return CommandResult(False, "Enable at least 1 prompt first.", "NO_PROMPTS")
            for pl in self.players.values():
                pl.score = 0
                pl.regular_votes = 0
                pl.audience_votes = 0
                pl.bonus_points = 0
                pl.total_votes = 0
            self.best_quip = None
            self.round_num = 0
            self._recent_pairs.clear()
            self._start_round()
            return CommandResult(True)

        if cmd_type == "configure":
            if self.phase != Phase.LOBBY:
                return CommandResult(False, "Settings can only change in lobby.", "INVALID_PHASE")
            if "total_rounds" in payload:
                self.settings.total_rounds = max(1, min(10, int(payload["total_rounds"])))
            if "timer_mode" in payload:
                self.settings.timer_mode = max(0, min(len(TIMER_LABELS) - 1, int(payload["timer_mode"])))
            if "max_answer_length" in payload:
                self.settings.max_answer_length = max(40, min(240, int(payload["max_answer_length"])))
            if "anonymous_results" in payload:
                self.settings.anonymous_results = bool(payload["anonymous_results"])
            if "auto_advance_reveal" in payload:
                self.settings.auto_advance_reveal = bool(payload["auto_advance_reveal"])
            if "fast_paced" in payload:
                self.settings.fast_paced = bool(payload["fast_paced"])
            self._bump()
            return CommandResult(True)

        if cmd_type == "pause":
            if self.phase in (Phase.LOBBY, Phase.SCOREBOARD, Phase.WINNER_CELEBRATION):
                return CommandResult(False, "Cannot pause in this phase.", "INVALID_PHASE")
            if not self.paused:
                self.paused = True
                self.pause_began_ms = self.clock.now_ms()
                self._bump()
                self._emit("game_paused")
            return CommandResult(True)

        if cmd_type == "resume":
            if self.paused:
                delta = self.clock.now_ms() - self.pause_began_ms
                self.phase_start_ms += delta
                self.phase_end_ms += delta
                if self.narration_min_end_ms:
                    self.narration_min_end_ms += delta
                self.paused = False
                self.pause_began_ms = 0
                self._bump()
                self._emit("game_resumed")
            return CommandResult(True)

        if cmd_type == "extend_time":
            ms = max(1_000, min(120_000, int(payload.get("ms", 15_000))))
            self.phase_end_ms += ms
            if self.narration_until_ms:
                self.narration_remaining_ms += ms
            self.phase_duration_ms += ms
            self._bump()
            return CommandResult(True)

        if cmd_type == "skip_phase":
            if self.phase == Phase.INTRODUCTION:
                if self.is_final_round():
                    self._set_phase(Phase.FINAL_ANSWERING, self._final_answer_ms())
                else:
                    self._set_phase(Phase.ANSWERING, self._answer_ms())
            elif self.phase == Phase.ANSWERING:
                self._start_voting()
            elif self.phase == Phase.VOTING:
                self._score_current_matchup()
            elif self.phase == Phase.REVEAL:
                self._advance_after_reveal()
            elif self.phase == Phase.FINAL_ANSWERING:
                self._start_final_voting()
            elif self.phase == Phase.FINAL_VOTING:
                self._score_final_voting()
            elif self.phase == Phase.FINAL_REVEAL:
                self._finish_game()
            elif self.phase == Phase.BEST_QUIP:
                self._set_phase(Phase.WINNER_CELEBRATION, 0)
            else:
                return CommandResult(False, "Nothing to skip in this phase.", "INVALID_PHASE")
            return CommandResult(True)

        if cmd_type == "next_round":
            if self.phase != Phase.SCOREBOARD:
                return CommandResult(False, "Not at scoreboard.", "INVALID_PHASE")
            if len(self.connected_players()) < 2:
                return CommandResult(False, "Need at least 2 connected players.", "NOT_ENOUGH_PLAYERS")
            self._start_round()
            return CommandResult(True)

        if cmd_type == "end_game" or cmd_type == "cancel_game":
            if self.phase == Phase.LOBBY:
                return CommandResult(False, "Already in lobby.", "INVALID_PHASE")
            self._finish_game()
            return CommandResult(True)

        if cmd_type == "restart_round":
            if self.phase == Phase.LOBBY:
                return CommandResult(False, "No active round.", "INVALID_PHASE")
            self.round_num = max(0, self.round_num - 1)
            self._start_round()
            return CommandResult(True)

        if cmd_type == "return_lobby":
            self.paused = False
            self.matchups.clear()
            self.final_entries.clear()
            self.round_num = 0
            # Promote connected spectators if room allows
            for sid, spec in list(self.spectators.items()):
                if spec.connected and len(self.players) < self.max_players:
                    self.add_player(spec.name)
            self.spectators.clear()
            self._set_phase(Phase.LOBBY, 0)
            return CommandResult(True)

        if cmd_type == "kick_player":
            target = PlayerId(str(payload.get("player_id", "")))
            if target not in self.players:
                return CommandResult(False, "Player not found.", "UNKNOWN_PLAYER")
            self.remove_player(target)
            self._emit("player_kicked", player_id=target)
            return CommandResult(True)

        if cmd_type == "ban_player":
            target = PlayerId(str(payload.get("player_id", "")))
            pl = self.players.get(target)
            if not pl:
                return CommandResult(False, "Player not found.", "UNKNOWN_PLAYER")
            self.banned_names.add(pl.name.lower())
            self.remove_player(target)
            self._emit("player_banned", player_id=target)
            return CommandResult(True)

        if cmd_type == "transfer_host":
            target = PlayerId(str(payload.get("player_id", "")))
            pl = self.players.get(target)
            if not pl or not pl.connected:
                return CommandResult(False, "Target player is not connected.", "INVALID_TARGET")
            for other in self.players.values():
                other.is_host = False
            pl.is_host = True
            self._bump()
            self._emit("host_transferred", new_host=target)
            return CommandResult(True)

        if cmd_type == "hide_answer":
            mid = str(payload.get("matchup_id", ""))
            side = str(payload.get("side", ""))
            for m in self.matchups:
                if m.id == mid:
                    if side == "A":
                        m.hidden_a = True
                    elif side == "B":
                        m.hidden_b = True
                    self._bump()
                    return CommandResult(True)
            return CommandResult(False, "Matchup not found.", "UNKNOWN_MATCHUP")

        return CommandResult(False, f"Unknown host command: {cmd_type}", "UNKNOWN_COMMAND")

    def _cmd_answer(self, p: PlayerState, payload: dict[str, Any]) -> CommandResult:
        if self.phase not in (Phase.ANSWERING, Phase.FINAL_ANSWERING):
            return CommandResult(False, "Not in answering phase.", "INVALID_PHASE")
        text = str(payload.get("text", "")).strip()
        if not text:
            return CommandResult(False, "Write something first.", "EMPTY_ANSWER")
        text = text[: self.settings.max_answer_length]

        if self.phase == Phase.FINAL_ANSWERING:
            fe = next((e for e in self.final_entries if e.author == p.id), None)
            if not fe:
                return CommandResult(False, "Not participating in final round.", "NOT_ELIGIBLE")
            if fe.answer is not None:
                return CommandResult(False, "Answer already submitted.", "DUPLICATE_SUBMISSION")
            fe.answer = text
            self._bump()
            self._emit("answer_submitted", player_id=p.id, final=True)
            return CommandResult(True)

        m = self._next_unanswered(p.id)
        if not m:
            return CommandResult(False, "All prompts already answered.", "DUPLICATE_SUBMISSION")
        prompt_text = str(payload.get("prompt", ""))
        if prompt_text and prompt_text != m.prompt:
            return CommandResult(False, "Stale prompt submission.", "STALE_PROMPT")
        if m.player_a == p.id and m.ans_a is None:
            m.ans_a = text
        elif m.player_b == p.id and m.ans_b is None:
            m.ans_b = text
        else:
            return CommandResult(False, "Answer slot already filled.", "DUPLICATE_SUBMISSION")
        self._bump()
        self._emit("answer_submitted", player_id=p.id, final=False)
        return CommandResult(True)

    def _cmd_vote_player(self, p: PlayerState, payload: dict[str, Any]) -> CommandResult:
        if self.phase != Phase.VOTING or not (0 <= self.current_matchup_idx < len(self.matchups)):
            return CommandResult(False, "Not in voting phase.", "INVALID_PHASE")
        serial = int(payload.get("n", -1))
        if serial != self.matchup_serial:
            return CommandResult(False, "Stale matchup vote.", "STALE_VOTE")
        m = self.matchups[self.current_matchup_idx]
        if p.id in (m.player_a, m.player_b):
            return CommandResult(False, "Cannot vote on your own matchup.", "SELF_VOTE_FORBIDDEN")
        if m.has_voted(p.id):
            return CommandResult(False, "Already voted on this matchup.", "DUPLICATE_VOTE")
        raw_pick = str(payload.get("pick", "")).upper()
        if raw_pick not in ("A", "B", "ABSTAIN"):
            return CommandResult(False, "Invalid vote pick.", "INVALID_PICK")
        internal_pick = m.map_display_pick(raw_pick)
        if internal_pick == "A":
            m.votes_a.add(p.id)
        elif internal_pick == "B":
            m.votes_b.add(p.id)
        else:
            m.votes_abstain.add(p.id)
        self._bump()
        self._emit("vote_cast", player_id=p.id)
        return CommandResult(True)

    def _cmd_vote_spectator(self, s: SpectatorState, payload: dict[str, Any]) -> CommandResult:
        if self.phase != Phase.VOTING or not (0 <= self.current_matchup_idx < len(self.matchups)):
            return CommandResult(False, "Not in voting phase.", "INVALID_PHASE")
        serial = int(payload.get("n", -1))
        if serial != self.matchup_serial:
            return CommandResult(False, "Stale matchup vote.", "STALE_VOTE")
        m = self.matchups[self.current_matchup_idx]
        if m.has_audience_voted(s.id):
            return CommandResult(False, "Already voted on this matchup.", "DUPLICATE_VOTE")
        raw_pick = str(payload.get("pick", "")).upper()
        if raw_pick not in ("A", "B", "ABSTAIN"):
            return CommandResult(False, "Invalid vote pick.", "INVALID_PICK")
        internal_pick = m.map_display_pick(raw_pick)
        if internal_pick == "A":
            m.aud_votes_a.add(s.id)
        elif internal_pick == "B":
            m.aud_votes_b.add(s.id)
        else:
            m.aud_votes_abstain.add(s.id)
        self._bump()
        self._emit("audience_vote_cast", spectator_id=s.id)
        return CommandResult(True)

    def _cmd_final_vote_player(self, p: PlayerState, payload: dict[str, Any]) -> CommandResult:
        if self.phase != Phase.FINAL_VOTING or not self.final_entries:
            return CommandResult(False, "Not in final voting phase.", "INVALID_PHASE")
        serial = int(payload.get("n", -1))
        if serial != self.matchup_serial:
            return CommandResult(False, "Stale final vote.", "STALE_VOTE")
        if p.id in self.final_voters:
            return CommandResult(False, "Already voted in final round.", "DUPLICATE_VOTE")

        abstain = bool(payload.get("abstain", False))
        picks = payload.get("picks", [])
        if not abstain:
            if not isinstance(picks, list) or not 1 <= len(picks) <= 3:
                return CommandResult(False, "Distribute up to three vote credits or abstain.", "INVALID_PICK")
            # Validate the entire ballot before applying any credit.
            for raw_idx in picks:
                if type(raw_idx) is not int or not (0 <= raw_idx < len(self.final_entries)):
                    return CommandResult(False, "Invalid final vote index.", "INVALID_PICK")
                if self.final_entries[raw_idx].author == p.id:
                    return CommandResult(False, "Cannot vote for your own answer.", "SELF_VOTE_FORBIDDEN")
            for idx in picks:
                self.final_entries[idx].votes.append(p.id)

        self.final_voters.add(p.id)
        self._bump()
        self._emit("final_vote_cast", player_id=p.id)
        return CommandResult(True)

    def _cmd_final_vote_spectator(self, s: SpectatorState, payload: dict[str, Any]) -> CommandResult:
        if self.phase != Phase.FINAL_VOTING or not self.final_entries:
            return CommandResult(False, "Not in final voting phase.", "INVALID_PHASE")
        serial = int(payload.get("n", -1))
        if serial != self.matchup_serial:
            return CommandResult(False, "Stale final vote.", "STALE_VOTE")
        if s.id in self.final_aud_voters:
            return CommandResult(False, "Already voted in final round.", "DUPLICATE_VOTE")

        abstain = bool(payload.get("abstain", False))
        picks = payload.get("picks", [])
        if not abstain:
            if not isinstance(picks, list) or not picks or not isinstance(picks[0], int):
                return CommandResult(False, "Invalid final vote pick.", "INVALID_PICK")
            idx = picks[0]
            if not (0 <= idx < len(self.final_entries)):
                return CommandResult(False, "Invalid final vote index.", "INVALID_PICK")
            self.final_entries[idx].aud_votes.add(s.id)

        self.final_aud_voters.add(s.id)
        self._bump()
        return CommandResult(True)

    # ------------------------------------------------------------------
    # Role-Safe Projections (Never leak private prompts or interim votes)
    # ------------------------------------------------------------------
    def _screen_for_player(self, p: PlayerState) -> str:
        if self.phase == Phase.LOBBY:
            return "waiting"
        if self.phase == Phase.WINNER_CELEBRATION:
            return "podium" if p.is_host else "hold"
        if self.phase == Phase.BEST_QUIP:
            return "bestQuip" if p.is_host else "hold"
        if self.phase == Phase.SCOREBOARD:
            return "roundEnd" if p.is_host else "hold"
        if self.phase == Phase.ANSWERING:
            return "answer" if self._next_unanswered(p.id) is not None else "hold"
        if self.phase == Phase.FINAL_ANSWERING:
            fe = next((e for e in self.final_entries if e.author == p.id), None)
            return "answer" if (fe is not None and fe.answer is None) else "hold"
        if self.phase == Phase.VOTING and 0 <= self.current_matchup_idx < len(self.matchups):
            m = self.matchups[self.current_matchup_idx]
            if p.id not in (m.player_a, m.player_b) and not m.has_voted(p.id):
                return "vote"
            return "hold"
        if self.phase == Phase.FINAL_VOTING:
            return "finalVote" if p.id not in self.final_voters else "hold"
        return "hold"

    def project_for_player(self, player_id: PlayerId) -> dict[str, Any]:
        p = self.players[player_id]
        screen = self._screen_for_player(p)
        rem = self.remaining_ms()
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
            "audience": False,
            "color": p.avatar_color,
            "hasCustomAvatar": p.custom_avatar_data is not None,
            "score": p.score,
            "paused": self.paused,
            "phaseSerial": self.phase_serial,
            "narrating": bool(self.narration_until_ms),
            "roundNum": self.round_num,
            "rounds": self.settings.total_rounds,
            "timerMode": self.settings.timer_mode,
            "maxAnswerLength": self.settings.max_answer_length,
            "secs": rem // 1000,
            "totalSecs": max(1, self.phase_duration_ms // 1000),
            "modifiers": list(self.active_modifiers),
        }

        if screen == "waiting":
            out["customAvatar"] = p.custom_avatar_data
        elif screen == "answer":
            if self.phase == Phase.FINAL_ANSWERING:
                out["prompt"] = self.final_prompt
                out["finalRound"] = True
            else:
                m = self._next_unanswered(p.id)
                out["prompt"] = m.prompt if m else ""
                out["finalRound"] = False
                assigned = [match for match in self.matchups if p.id in (match.player_a, match.player_b)]
                out["promptTotal"] = len(assigned)
                out["promptNumber"] = 1 + sum(
                    (match.ans_a if match.player_a == p.id else match.ans_b) is not None
                    for match in assigned
                )
        elif screen == "vote" and 0 <= self.current_matchup_idx < len(self.matchups):
            m = self.matchups[self.current_matchup_idx]
            a_txt, b_txt = m.display_answers()
            out["prompt"] = m.prompt
            out["a"] = a_txt
            out["b"] = b_txt
            out["n"] = self.matchup_serial
        elif screen == "finalVote":
            opts = []
            for idx, fe in enumerate(self.final_entries):
                if fe.author == p.id:
                    continue
                opts.append({"idx": idx, "text": "[removed]" if fe.hidden else (fe.answer or "")})
            out["prompt"] = self.final_prompt
            out["options"] = opts
            out["maxPicks"] = 3 if opts else 0
            out["n"] = self.matchup_serial
        elif screen == "hold":
            out["note"] = self._hold_note_player(p)
        return out

    def _hold_note_player(self, p: PlayerState) -> str:
        if self.phase == Phase.INTRODUCTION:
            return f"Round {self.round_num} is starting!"
        if self.phase == Phase.SCOREBOARD:
            return "Scores are up! Waiting for the host to continue."
        if self.phase == Phase.WINNER_CELEBRATION:
            return "Check out the final podium!"
        if self.phase == Phase.BEST_QUIP:
            return "Look at the big screen for the Best Quip!"
        if self.phase in (Phase.ANSWERING, Phase.FINAL_ANSWERING):
            return "Answers are in. Waiting for everyone else."
        if self.phase == Phase.VOTING and 0 <= self.current_matchup_idx < len(self.matchups):
            m = self.matchups[self.current_matchup_idx]
            if p.id in (m.player_a, m.player_b):
                return "Your answer is up! No voting for yourself."
            return "Vote counted."
        if self.phase == Phase.FINAL_VOTING:
            return "Final votes counted! Waiting for everyone else."
        return "Watch the main screen."

    def project_for_spectator(self, spectator_id: SpectatorId) -> dict[str, Any]:
        s = self.spectators[spectator_id]
        screen = "hold"
        if self.phase == Phase.VOTING and 0 <= self.current_matchup_idx < len(self.matchups):
            m = self.matchups[self.current_matchup_idx]
            if not m.has_audience_voted(s.id):
                screen = "vote"
        elif self.phase == Phase.FINAL_VOTING and s.id not in self.final_aud_voters:
            screen = "finalVote"

        rem = self.remaining_ms()
        out: dict[str, Any] = {
            "role": "spectator",
            "mode": self.mode_id,
            "room": self.room_code,
            "phase": self.phase.value,
            "screen": screen,
            "state_version": self.state_version,
            "spectator_id": s.id,
            "name": s.name,
            "host": False,
            "audience": True,
            "paused": self.paused,
            "phaseSerial": self.phase_serial,
            "narrating": bool(self.narration_until_ms),
            "roundNum": self.round_num,
            "rounds": self.settings.total_rounds,
            "secs": rem // 1000,
            "totalSecs": max(1, self.phase_duration_ms // 1000),
        }
        if screen == "vote" and 0 <= self.current_matchup_idx < len(self.matchups):
            m = self.matchups[self.current_matchup_idx]
            a_txt, b_txt = m.display_answers()
            out["prompt"] = m.prompt
            out["a"] = a_txt
            out["b"] = b_txt
            out["n"] = self.matchup_serial
        elif screen == "finalVote":
            out["prompt"] = self.final_prompt
            out["options"] = [
                {"idx": idx, "text": "[removed]" if fe.hidden else (fe.answer or "")}
                for idx, fe in enumerate(self.final_entries)
            ]
            out["maxPicks"] = 1
            out["n"] = self.matchup_serial
        else:
            out["note"] = "Watch the big screen — voting is coming up!"
        return out

    def project_for_presentation(self) -> dict[str, Any]:
        rem = self.remaining_ms()
        players_pub = [
            {
                "id": p.id,
                "name": p.name,
                "color": p.avatar_color,
                "host": p.is_host,
                "connected": p.connected,
                "score": p.score,
                "hasCustomAvatar": p.custom_avatar_data is not None,
                "customAvatar": p.custom_avatar_data,
            }
            for pid in self.player_order
            if (p := self.players.get(pid)) is not None
        ]
        out: dict[str, Any] = {
            "role": "presentation",
            "mode": self.mode_id,
            "room": self.room_code,
            "phase": self.phase.value,
            "state_version": self.state_version,
            "paused": self.paused,
            "phaseSerial": self.phase_serial,
            "narrating": bool(self.narration_until_ms),
            "roundNum": self.round_num,
            "totalRounds": self.settings.total_rounds,
            "isFinalRound": self.is_final_round(),
            "secs": rem // 1000,
            "totalSecs": max(1, self.phase_duration_ms // 1000),
            "players": players_pub,
            "audienceCount": sum(1 for s in self.spectators.values() if s.connected),
            "modifiers": list(self.active_modifiers),
        }

        if self.phase == Phase.ANSWERING:
            done_count = sum(
                1
                for p in self.connected_players()
                if self._next_unanswered(p.id) is None
            )
            out["answeredCount"] = done_count
            out["totalWriters"] = len(self.connected_players())
        elif self.phase == Phase.FINAL_ANSWERING:
            done_count = sum(1 for fe in self.final_entries if fe.answer is not None)
            out["answeredCount"] = done_count
            out["totalWriters"] = len(self.final_entries)
            out["finalPrompt"] = self.final_prompt
        elif self.phase in (Phase.VOTING, Phase.REVEAL) and 0 <= self.current_matchup_idx < len(self.matchups):
            m = self.matchups[self.current_matchup_idx]
            a_txt, b_txt = m.display_answers()
            eligible = sum(
                1
                for p in self.connected_players()
                if p.id not in (m.player_a, m.player_b)
            )
            submitted = sum(
                1
                for p in self.connected_players()
                if p.id not in (m.player_a, m.player_b) and m.has_voted(p.id)
            )
            matchup_view: dict[str, Any] = {
                "index": self.current_matchup_idx + 1,
                "total": len(self.matchups),
                "prompt": m.prompt,
                "a": a_txt,
                "b": b_txt,
                "votesSubmitted": submitted,
                "eligibleVoters": eligible,
            }
            if self.phase == Phase.REVEAL:
                va_disp = len(m.votes_b) if m.swap_display else len(m.votes_a)
                vb_disp = len(m.votes_a) if m.swap_display else len(m.votes_b)
                pa = self.players.get(m.player_b if m.swap_display else m.player_a)
                pb = self.players.get(m.player_a if m.swap_display else m.player_b)
                pts_a_disp = m.points_b if m.swap_display else m.points_a
                pts_b_disp = m.points_a if m.swap_display else m.points_b
                def voter_labels(ids: set[PlayerId]) -> list[dict[str, str]]:
                    if self.settings.anonymous_results:
                        return []
                    return [
                        {"name": voter.name, "color": voter.avatar_color}
                        for pid in self.player_order
                        if pid in ids and (voter := self.players.get(pid)) is not None
                    ]

                matchup_view.update(
                    {
                        "votersA": voter_labels(m.votes_b if m.swap_display else m.votes_a),
                        "votersB": voter_labels(m.votes_a if m.swap_display else m.votes_b),
                        "votesA": va_disp,
                        "votesB": vb_disp,
                        "authorA": "Anonymous" if self.settings.anonymous_results else (pa.name if pa else "?"),
                        "authorB": "Anonymous" if self.settings.anonymous_results else (pb.name if pb else "?"),
                        "authorColorA": "#5eead4" if self.settings.anonymous_results else (pa.avatar_color if pa else "#4dabf7"),
                        "authorColorB": "#5eead4" if self.settings.anonymous_results else (pb.avatar_color if pb else "#4dabf7"),
                        "authorAvatarA": None if self.settings.anonymous_results else (pa.custom_avatar_data if pa else None),
                        "authorAvatarB": None if self.settings.anonymous_results else (pb.custom_avatar_data if pb else None),
                        "pointsA": pts_a_disp,
                        "pointsB": pts_b_disp,
                        "landslide": m.landslide,
                        "audWinner": (
                            ("B" if m.aud_winner == "A" else "A")
                            if (m.swap_display and m.aud_winner in ("A", "B"))
                            else m.aud_winner
                        ),
                    }
                )
            out["matchup"] = matchup_view
        elif self.phase in (Phase.FINAL_VOTING, Phase.FINAL_REVEAL):
            out["finalPrompt"] = self.final_prompt
            out["votesSubmitted"] = len(self.final_voters)
            out["eligibleVoters"] = len(self.connected_players())
            entries_view = []
            for fe in self.final_entries:
                item: dict[str, Any] = {
                    "text": "[removed]" if fe.hidden else (fe.answer or ""),
                }
                if self.phase == Phase.FINAL_REVEAL:
                    author = self.players.get(fe.author)
                    item["author"] = "Anonymous" if self.settings.anonymous_results else (author.name if author else "?")
                    item["votes"] = len(fe.votes)
                    item["points"] = fe.points_earned
                    item["audFavorite"] = fe.aud_favorite
                entries_view.append(item)
            out["finalEntries"] = entries_view
        elif self.phase == Phase.BEST_QUIP and self.best_quip is not None:
            bq = self.best_quip
            author = self.players.get(bq.author)
            out["bestQuip"] = {
                "prompt": bq.prompt,
                "answer": bq.answer,
                "author": author.name if author else "?",
                "authorColor": author.avatar_color if author else "#ffd23f",
                "authorAvatar": author.custom_avatar_data if author else None,
                "votes": bq.votes,
                "totalVoters": bq.total_voters,
                "points": bq.points_earned,
                "landslide": bq.landslide,
            }
        return out

    def project_for_host(self) -> dict[str, Any]:
        pres = self.project_for_presentation()
        pres["role"] = "host"
        pres["settings"] = {
            "total_rounds": self.settings.total_rounds,
            "timer_mode": self.settings.timer_mode,
            "max_answer_length": self.settings.max_answer_length,
            "anonymous_results": self.settings.anonymous_results,
            "auto_advance_reveal": self.settings.auto_advance_reveal,
            "fast_paced": self.settings.fast_paced,
        }
        player_statuses = []
        for pid in self.player_order:
            p = self.players.get(pid)
            if not p:
                continue
            status = "disconnected"
            if p.connected:
                if self.phase == Phase.LOBBY:
                    status = "ready"
                elif self.phase == Phase.ANSWERING:
                    status = "answered" if self._next_unanswered(p.id) is None else "writing"
                elif self.phase == Phase.FINAL_ANSWERING:
                    fe = next((e for e in self.final_entries if e.author == p.id), None)
                    status = "answered" if (fe and fe.answer is not None) else "writing"
                elif self.phase == Phase.VOTING and 0 <= self.current_matchup_idx < len(self.matchups):
                    m = self.matchups[self.current_matchup_idx]
                    if p.id in (m.player_a, m.player_b):
                        status = "in_matchup"
                    else:
                        status = "voted" if m.has_voted(p.id) else "voting"
                elif self.phase == Phase.FINAL_VOTING:
                    status = "voted" if p.id in self.final_voters else "voting"
                else:
                    status = "waiting"
            player_statuses.append(
                {
                    "id": p.id,
                    "name": p.name,
                    "host": p.is_host,
                    "connected": p.connected,
                    "score": p.score,
                    "status": status,
                }
            )
        pres["playerStatuses"] = player_statuses
        return pres
