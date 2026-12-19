"""Phase 7 Original Game Modes (independently testable GameMode implementations)."""

from __future__ import annotations

import random
import re
import base64
import binascii
import struct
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
        self.phase_serial = 0
        self.narration_enabled = False
        self.narration_until_ms = 0
        self.narration_remaining_ms = 0
        self.narration_min_end_ms = 0
        self.stage = 0
        self.stage_title = ""
        self.vote_title = "Choose your favourite"
        self.result_title = ""
        self.result_note = ""
        self.round_players = []
        self.no_points = False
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
        if self.narration_until_ms:
            return self.narration_remaining_ms
        now = self.pause_began_ms if self.paused else self.clock.now_ms()
        return max(0, self.phase_end_ms - now)

    def _set_phase(self, phase: Phase, duration_ms: int) -> None:
        self.phase = phase
        self.paused = False
        now = self.clock.now_ms()
        self.phase_start_ms = now
        self.phase_duration_ms = max(1, duration_ms)
        self.phase_end_ms = now + duration_ms
        self.phase_serial += 1
        self.narration_until_ms = 0
        self.narration_min_end_ms = 0
        self.narration_remaining_ms = 0
        if self.narration_enabled and phase in (Phase.ANSWERING, Phase.VOTING, Phase.REVEAL):
            self.narration_remaining_ms = duration_ms
            hold_ms = (420_000 if self.mode_id=="absolute_cinema" and phase==Phase.VOTING or self.mode_id=="chain_reaction" and phase==Phase.REVEAL
                       else 180_000 if phase==Phase.VOTING else 60_000)
            self.narration_until_ms = now + hold_ms
        self._bump()

    def set_narration_enabled(self, enabled):
        self.narration_enabled = enabled
        if not enabled:
            self.complete_narration(self.phase_serial, grace=False)

    def complete_narration(self, serial, *, grace=True):
        if serial != self.phase_serial or not self.narration_until_ms:
            return False
        now = self.pause_began_ms if self.paused else self.clock.now_ms()
        self.phase_end_ms = now + self.narration_remaining_ms
        self.narration_until_ms = 0
        self.narration_remaining_ms = 0
        self.narration_min_end_ms = now + (1500 if grace else 0)
        self._bump()
        return True

    def set_player_connected(self, pid, connected):
        if pid in self.players:
            self.players[pid].connected = connected and not self.players[pid].banned
            if not connected and self.players[pid].is_host:
                candidates = self.connected_players()
                if candidates:
                    self.players[pid].is_host = False
                    candidates[0].is_host = True
            self._bump()

    def _writers(self):
        return [p for p in self.connected_players() if p.id in self.round_players]

    def _voters(self):
        return [p for p in self._writers() if self._options(p.id)]

    def _option(self, pid, sub):
        return {"id": pid, "text": str(sub)}

    def _options(self, player_id):
        return [self._option(pid, sub) for pid, sub in self.submissions.items() if pid != player_id]

    def _answer_prompt(self, player_id):
        return self.prompt_text

    def _after_answers(self):
        self._set_phase(Phase.VOTING, self.vote_ms)

    def _narration_lines(self):
        if self.phase == Phase.ANSWERING:
            return [self.stage_title or self.prompt_text]
        if self.phase == Phase.VOTING:
            return [self.vote_title] + [f"Option {i+1}: {o['text']}" for i,o in enumerate(self._options(None)) if o.get("text") and not o.get("drawing")][:12]
        if self.phase == Phase.REVEAL:
            return [self.result_title or "The results are in.", self.result_note] if self.result_note else [self.result_title or "The results are in."]

    def add_player(self, name: str, player_id: PlayerId | None = None) -> tuple[PlayerState | None, str | None]:
        clean = " ".join(name.strip().split())[:16]
        if not clean:
            return None, "Type a name first."
        if len(self.players)>=self.max_players:
            return None,"Room is full."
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
        if len(self.connected_players()) < self.min_players:
            self._set_phase(Phase.WINNER_CELEBRATION, 0)
            return
        self.round_num += 1
        self.stage = 0
        self.result_title = ""
        self.result_note = ""
        self.round_players = [p.id for p in self.connected_players()]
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
            results.append({**self._option(pid,sub), "author": self.players[pid].name, "votes": vc, "points": pts})
        self.last_results = sorted(results, key=lambda r: -r["points"])
        if self.last_results and self.last_results[0]["votes"]:
            top = self.last_results[0]["votes"]
            winners = [r["author"] for r in self.last_results if r["votes"] == top]
            self.result_title = " & ".join(winners) + (" share the win!" if len(winners)>1 else " wins the round!")
        else:
            self.result_title = "No votes this round."
        self._set_phase(Phase.REVEAL, self.reveal_ms)

    def tick(self) -> list[dict[str, Any]]:
        if self.paused:
            return []
        now = self.clock.now_ms()
        if self.narration_until_ms:
            if now >= self.narration_until_ms:
                self.complete_narration(self.phase_serial, grace=False)
            else:
                return []
        if now < self.narration_min_end_ms:
            return []
        active = self._writers()
        if self.phase == Phase.ANSWERING:
            if all(p.id in self.submissions for p in active) or now >= self.phase_end_ms:
                for p in active:
                    if p.id not in self.submissions:
                        self.submissions[p.id] = "[no submission]"
                self._after_answers()
        elif self.phase == Phase.VOTING:
            voters = self._voters()
            if (not voters or all(p.id in self.votes for p in voters)) or now >= self.phase_end_ms:
                self._score_round()
        elif self.phase == Phase.REVEAL and now >= self.phase_end_ms:
            if self.round_num < self.total_rounds:
                self._set_phase(Phase.SCOREBOARD, 0)
            else:
                self._set_phase(Phase.WINNER_CELEBRATION, 0)
        return []

    def handle_player_command(self, player_id: PlayerId, cmd_type: str, payload: dict[str, Any]) -> CommandResult:
        if player_id not in self.players or not self.players[player_id].connected:
            return CommandResult(False, "Player not found.", "UNKNOWN_PLAYER")
        if cmd_type in ("answer", "vote"):
            if "serial" in payload and payload["serial"] != self.phase_serial:
                return CommandResult(False, "This stage has changed.", "STALE_PHASE")
            if self.paused:
                return CommandResult(False, "Game is paused.", "INVALID_PHASE")
            if not self.narration_until_ms and self.clock.now_ms()>=self.phase_end_ms:
                return CommandResult(False,"The timer has ended.","INVALID_PHASE")
        if cmd_type == "answer":
            if self.phase != Phase.ANSWERING or player_id not in {p.id for p in self._writers()}:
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
            if player_id not in {p.id for p in self._voters()}:
                return CommandResult(False, "You cannot vote in this round.", "NOT_ELIGIBLE")
            if target != "ABSTAIN" and target not in {o["id"] for o in self._options(player_id)}:
                return CommandResult(False, "Invalid vote target.", "INVALID_PICK")
            self.votes[player_id] = target
            self._bump()
            return CommandResult(True)
        return CommandResult(False, f"Unsupported command: {cmd_type}", "UNKNOWN_COMMAND")

    def handle_spectator_command(self, spectator_id: SpectatorId, cmd_type: str, payload: dict[str, Any]) -> CommandResult:
        if cmd_type == "vote" and self.phase == Phase.VOTING and spectator_id in self.spectators and str(payload.get("target")) in {o["id"] for o in self._options(None)}:
            if spectator_id in self.spec_votes:
                return CommandResult(False,"Already voted.","DUPLICATE_VOTE")
            self.spec_votes[spectator_id] = str(payload.get("target", "ABSTAIN"))
            self._bump()
            return CommandResult(True)
        return CommandResult(False, "Cannot vote now.", "INVALID_PHASE")

    def handle_host_command(self, actor_id: str, cmd_type: str, payload: dict[str, Any]) -> CommandResult:
        if actor_id != "__host__":
            p = self.players.get(PlayerId(actor_id))
            if not p or not p.is_host:
                return CommandResult(False, "Host privileges required.", "FORBIDDEN")
        if cmd_type in ("kick_player","ban_player"):
            pid=PlayerId(str(payload.get("player_id","")))
            p=self.players.get(pid)
            if not p:
                return CommandResult(False,"Unknown player.","UNKNOWN_PLAYER")
            # Preserve in-progress submission attribution, but remove the player from eligibility.
            if self.phase==Phase.LOBBY:
                self.players.pop(pid)
                self.player_order.remove(pid)
                if p.is_host and self.connected_players():
                    self.connected_players()[0].is_host=True
                self._bump()
            else:
                p.banned=True
                self.set_player_connected(pid,False)
            return CommandResult(True)
        if cmd_type == "start":
            if self.phase != Phase.LOBBY:
                return CommandResult(False,"Game already in progress.","INVALID_PHASE")
            if len(self.connected_players()) < self.min_players:
                return CommandResult(False, f"Need at least {self.min_players} players.", "NOT_ENOUGH_PLAYERS")
            self.round_num = 0
            for pl in self.players.values():
                pl.score = pl.total_votes = 0
            self._begin_round()
            return CommandResult(True)
        if cmd_type == "next_round" and self.phase == Phase.SCOREBOARD:
            self._begin_round()
            return CommandResult(True)
        if cmd_type == "configure" and self.phase == Phase.LOBBY:
            if "total_rounds" in payload and not self.no_points:
                self.total_rounds = max(1,min(10,int(payload["total_rounds"])))
            if "timer_mode" in payload:
                timer = max(0,min(2,int(payload["timer_mode"])))
                self.answer_ms = (35_000,60_000,90_000)[timer]
                self.vote_ms = (12_000,25_000,40_000)[timer]
            self._bump()
            return CommandResult(True)
        if cmd_type == "skip_phase":
            self.paused=False
            self.complete_narration(self.phase_serial, grace=False)
            self.narration_min_end_ms = 0
            self.phase_end_ms = self.clock.now_ms()
            self.tick()
            return CommandResult(True)
        if cmd_type == "extend_time" and self.phase in (Phase.ANSWERING,Phase.VOTING,Phase.REVEAL):
            ms=max(1000,min(120000,int(payload.get("ms",15000))))
            self.phase_end_ms+=ms
            self.phase_duration_ms+=ms
            if self.narration_until_ms:self.narration_remaining_ms+=ms
            self._bump()
            return CommandResult(True)
        if cmd_type in ("end_game","cancel_game") and self.phase!=Phase.LOBBY:
            self._set_phase(Phase.WINNER_CELEBRATION,0)
            return CommandResult(True)
        if cmd_type == "return_lobby":
            self.round_num = 0
            self.round_players.clear()
            self.submissions.clear()
            self.votes.clear()
            self.spec_votes.clear()
            self.last_results.clear()
            self._set_phase(Phase.LOBBY, 0)
            return CommandResult(True)
        if cmd_type == "pause":
            if self.paused: return CommandResult(True)
            self.paused = True
            self.pause_began_ms = self.clock.now_ms()
            self._bump()
            return CommandResult(True)
        if cmd_type == "resume":
            if self.paused:
                delta = self.clock.now_ms() - self.pause_began_ms
                self.phase_start_ms += delta
                self.phase_end_ms += delta
                if self.narration_min_end_ms:
                    self.narration_min_end_ms += delta
                if self.narration_until_ms:
                    self.narration_until_ms += delta
                self.paused = False
                self._bump()
            return CommandResult(True)
        return CommandResult(False, f"Unsupported host command: {cmd_type}", "UNKNOWN_COMMAND")

    def project_for_player(self, player_id: PlayerId) -> dict[str, Any]:
        p = self.players[player_id]
        screen = "hold"
        if self.phase == Phase.LOBBY:
            screen = "waiting"
        elif self.phase == Phase.ANSWERING and player_id in {p.id for p in self._writers()} and player_id not in self.submissions:
            screen = "answer"
        elif self.phase == Phase.VOTING and player_id in {p.id for p in self._voters()} and player_id not in self.votes:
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
            "prompt": self._answer_prompt(player_id) if screen == "answer" else self.vote_title if screen == "modeVote" else self.prompt_text,
            "writingRole": self.stage_title,
            "phaseSerial": self.phase_serial,
            "narrating": bool(self.narration_until_ms),
            "paused": self.paused,
            "maxAnswerLength": 200,
            "note": "Locked in. Watch the main screen.",
        }
        if self.mode_id in ("terrible_investments", "absolute_cinema"):
            out["stageSteps"] = ["Pitch", "Sabotage", "Rescue"] if self.mode_id == "terrible_investments" else list(self.ACTS)
            out["stageIndex"] = self.stage
        if screen == "modeVote":
            out["options"] = self._options(player_id)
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
            "phaseSerial": self.phase_serial,
            "narrating": bool(self.narration_until_ms),
            "paused": self.paused,
            "extraMode": True,
            "stageSteps": ["Pitch", "Sabotage", "Rescue"] if self.mode_id == "terrible_investments" else list(self.ACTS) if self.mode_id == "absolute_cinema" else [],
            "stageIndex": self.stage,
            "stageTitle": self.stage_title,
            "voteTitle": self.vote_title,
            "resultTitle": self.result_title,
            "resultNote": self.result_note,
            "noPoints": self.no_points,
            "answeredCount": sum(p.id in self.submissions for p in self._writers()),
            "totalWriters": len(self._writers()),
            "votesSubmitted": len(self.votes),
            "eligibleVoters": len(self._voters()),
            "options": self._options(None) if self.phase == Phase.VOTING else [],
            "narrationLines": self._narration_lines() or [],
            "players": [
                {"id": p.id, "name": p.name, "color": p.avatar_color, "score": p.score, "connected": p.connected, "host": p.is_host}
                for p in self.players.values()
            ],
            "results": self.last_results if self.phase in (Phase.REVEAL, Phase.SCOREBOARD, Phase.WINNER_CELEBRATION) else [],
        }

    def project_for_host(self) -> dict[str, Any]:
        d = self.project_for_presentation()
        d["role"] = "host"
        d["playerStatuses"] = [
            {"id":p.id,"name":p.name,"connected":p.connected,"host":p.is_host,"score":p.score,
             "status":"disconnected" if not p.connected else "ready" if self.phase==Phase.LOBBY else
                      ("answered" if p.id in self.submissions else "writing" if p.id in {w.id for w in self._writers()} else "waiting") if self.phase==Phase.ANSWERING else
                      ("voted" if p.id in self.votes else "voting" if p.id in {v.id for v in self._voters()} else "waiting") if self.phase==Phase.VOTING else "waiting"}
            for p in self.players.values()
        ]
        d["settings"]={"total_rounds":self.total_rounds}
        return d


class TheDefendantGame(_BasePartyMode):
    mode_id = "the_defendant"
    display_name = "The Defendant"
    description = "Prosecutor and defendant face surprise jury exhibits, cross-examine the case, then await a neutral verdict."
    STEPS = ["File the case", "Cross-examination", "Jury verdict"]
    CRIMES = (
        "replacing every office chair with a bouncy ball",
        "teaching a raccoon to file corporate taxes",
        "stealing the town's entire supply of spoons",
        "renaming all neighborhood Wi-Fi networks to Printer Offline",
        "selling the moon at a garage sale",
        "declaring the office microwave a national monument",
        "opening a hotel exclusively for garden gnomes",
        "installing a disco ball in the town library",
    )

    def _setup_round_prompt(self):
        n = len(self.round_players)
        self.defendant = self.round_players[(self.round_num - 1) % n]
        self.prosecutor = self.round_players[self.round_num % n]
        self.case = f"{self.players[self.defendant].name} is accused of {self.CRIMES[(self.round_num-1)%len(self.CRIMES)]}."
        self.prompt_text = self.case
        self.stage_title = "File the case"
        self.vote_title = "Jury: guilty or not guilty?"
        self.evidence = {}
        self.rebuttals = {}

    def _writers(self):
        players = super()._writers()
        return [p for p in players if p.id in (self.defendant, self.prosecutor)] if self.stage == 1 else players

    def _jurors(self):
        return [p for p in super()._writers() if p.id not in (self.defendant, self.prosecutor)]

    def _voters(self):
        return self._jurors()

    def _answer_prompt(self, pid):
        if self.stage == 0:
            role = ("DEFENDANT: Write your alibi." if pid == self.defendant else
                    "PROSECUTOR: Write an opening accusation." if pid == self.prosecutor else
                    "JUROR: Invent a bizarre physical exhibit found at the scene. Stay neutral until the verdict.")
            return self.case + "\n" + role
        other = self.prosecutor if pid == self.defendant else self.defendant
        exhibits = " | ".join(v for p,v in self.evidence.items() if p not in (self.defendant,self.prosecutor))
        return (self.case + f"\nOpposing argument: {self.evidence.get(other, '[absent]')}\n"
                f"Jury exhibits: {exhibits or '[none]'}\n"
                + ("Explain away the evidence in your closing defence." if pid == self.defendant else "Connect the evidence to the crime in your closing prosecution."))

    def _after_answers(self):
        if self.stage == 0:
            self.evidence = {p: self.submissions.get(p,"[no submission]") for p in self.round_players}
            self.stage = 1
            self.stage_title = "Cross-examination"
            self.prompt_text = "The jury has submitted surprise exhibits. Both sides must explain them."
            self.submissions.clear()
            self._set_phase(Phase.ANSWERING, min(self.answer_ms, 45_000))
        else:
            self.rebuttals = dict(self.submissions)
            self.stage = 2
            self.stage_title = "Jury verdict"
            self.prompt_text = self.case
            self._set_phase(Phase.VOTING, self.vote_ms)

    def _options(self, player_id):
        return [{"id":"guilty","text":"GUILTY"}, {"id":"not_guilty","text":"NOT GUILTY"}]

    def _dossier(self):
        rows = []
        for pid in (self.defendant, self.prosecutor):
            rows.append({"id":pid,"author":self.players[pid].name,
                         "label":"Defence" if pid==self.defendant else "Prosecution",
                         "text":self.evidence.get(pid,"[no submission]"),
                         "parts":[self.evidence.get(pid,"[no submission]"),self.rebuttals.get(pid,"[awaiting closing]")],
                         "labels":["Opening argument","Closing argument"]})
        for pid,text in self.evidence.items():
            if pid not in (self.defendant,self.prosecutor):
                rows.append({"id":pid,"author":self.players[pid].name,"label":"Jury exhibit","text":text})
        return rows

    def _score_round(self):
        guilty = sum(v=="guilty" for v in self.votes.values())
        innocent = sum(v=="not_guilty" for v in self.votes.values())
        self.result_title = "GUILTY!" if guilty > innocent else "NOT GUILTY!" if innocent > guilty else "MISTRIAL!"
        winner = self.prosecutor if guilty > innocent else self.defendant if innocent > guilty else None
        self.result_note = f"{guilty} guilty · {innocent} not guilty. " + (f"{self.players[winner].name} wins the case." if winner else "No majority, so neither side wins.")
        self.last_results = self._dossier()
        for row in self.last_results:
            pid = row["id"]
            pts = 300 if winner == pid and self.rebuttals.get(pid) not in (None,"[no submission]") else 0
            if pid not in (self.defendant,self.prosecutor) and row["text"]!="[no submission]" and self.votes.get(pid) in ("guilty","not_guilty"):
                pts = 75
            self.players[pid].score += pts
            row.update(points=pts, votes=0)
        self._set_phase(Phase.REVEAL,self.reveal_ms)

    def _narration_lines(self):
        if self.phase == Phase.ANSWERING:
            return [self.case,"File your opening argument or jury exhibit."] if self.stage == 0 else [self.prompt_text] + [f"Exhibit: {v}" for p,v in self.evidence.items() if p not in (self.defendant,self.prosecutor)][:8]
        if self.phase == Phase.VOTING:
            return [self.case] + [f"{r['label']}: " + " ".join(r.get("parts",[r["text"]])) for r in self._dossier()][:16] + ["Jurors only, render your verdict."]
        return super()._narration_lines()

    def project_for_player(self, pid):
        out = super().project_for_player(pid)
        out.update(stageSteps=self.STEPS,stageIndex=self.stage)
        if self.phase == Phase.VOTING:
            out["evidence"] = self._dossier()
            if pid in (self.defendant,self.prosecutor):
                out["note"] = "You have made your case. Only the jury decides."
        elif self.phase == Phase.ANSWERING and self.stage == 1 and pid not in (self.defendant,self.prosecutor):
            out["note"] = "Both sides are responding to your exhibits. Prepare your verdict!"
        return out

    def project_for_presentation(self):
        out = super().project_for_presentation()
        out.update(stageSteps=self.STEPS,stageIndex=self.stage)
        if self.phase == Phase.VOTING:
            out["evidence"] = self._dossier()
        return out


class TerribleInvestmentsGame(_BasePartyMode):
    mode_id = "terrible_investments"
    display_name = "Terrible Investments"
    description = "Build an absurd company across rounds. Sabotage rivals, pivot after market shocks, and fund businesses with real cash reserves."
    CATEGORIES = (
        "An appliance nobody asked for", "A subscription service for an everyday problem",
        "A luxury product with a disastrous flaw", "An app that makes a simple task harder",
        "A futuristic restaurant", "A service for inconvenienced ghosts",
    )
    MARKET_EVENTS = (
        ("Rent has doubled", 160), ("A bizarre recall has hit the market", 140),
        ("Customers have become obsessed with subscriptions", 90),
        ("The economy is buying absolutely everything", 60),
        ("An unexpected delivery crisis", 125),
    )
    def _setup_round_prompt(self):
        self.order = list(self.round_players)
        self.rng.shuffle(self.order)
        if self.round_num == 1:
            self.company_ledger = {p: {"pitch": "", "cash": 200} for p in self.players}
        self.market_event, self.operating_cost = self.rng.choice(self.MARKET_EVENTS)
        self.pitches = {}
        self.disasters = {}
        self.stage_title = "Stage 1 · The pitch"
        self.vote_title = "Allocate your 3 investment chips (max 2 per company)"
        self.prompt_text = f"Invent a business: {self.rng.choice(self.CATEGORIES)}. Name it and describe what it does." if self.round_num==1 else f"Market update: {self.market_event}. Operating cost: {self.operating_cost} credits. Evolve your company for the new market."

    def _answer_prompt(self,pid):
        if self.stage == 1:
            target = self.order[(self.order.index(pid)+1)%len(self.order)]
            return f"Your rival pitches: {self.pitches[target]} — invent one ridiculous obstacle that threatens their business."
        if self.stage == 2:
            return f"Your pitch: {self.pitches[pid]} | Disaster: {self.disasters[pid]} | How will you save your business?"
        if self.round_num > 1:
            ledger = self.company_ledger[pid]
            return f"{self.prompt_text} | Your previous company: {ledger['pitch'] or 'New venture'} | Cash reserve: {ledger['cash']} credits. Pitch a new product or pivot."
        return self.prompt_text

    def _after_answers(self):
        for pid in self.round_players:
            self.submissions.setdefault(pid, "[no submission]")
        if self.stage==0:
            self.pitches=dict(self.submissions)
            self.stage_title="Stage 2 · Sabotage a rival"
            self.prompt_text="Send a disastrous complication to another founder."
        elif self.stage==1:
            self.disasters={self.order[(i+1)%len(self.order)]:self.submissions[pid] for i,pid in enumerate(self.order)}
            self.stage_title="Stage 3 · Emergency rescue"
            self.prompt_text="Your company is in trouble. Pivot before the funding round!"
        else:
            self.stage_title="The investment round"
            self.prompt_text="Fund rival companies. Split 3 chips across at least two pitches; make sure they survive!"
            return super()._after_answers()
        self.stage +=1
        self.submissions.clear()
        self._set_phase(Phase.ANSWERING,self.answer_ms)

    def _option(self,pid,sub):
        parts=[self.pitches.get(pid,""),self.disasters.get(pid,""),str(sub)]
        ledger = self.company_ledger.get(pid, {"cash": 200})
        return {"id":pid,"text":f"Pitch: {parts[0]}. Disaster: {parts[1]}. Rescue: {parts[2]}","parts":parts,"labels":["Pitch","Disaster","Rescue"],
                "companyCash": ledger["cash"], "operatingCost": self.operating_cost}

    def handle_player_command(self, pid, cmd_type, payload):
        if cmd_type != "vote":
            return super().handle_player_command(pid,cmd_type,payload)
        if self.phase != Phase.VOTING or self.paused or (not self.narration_until_ms and self.clock.now_ms()>=self.phase_end_ms) or ("serial" in payload and payload["serial"] != self.phase_serial):
            return CommandResult(False,"Investment window closed.","INVALID_PHASE")
        if pid in self.votes:
            return CommandResult(False,"Budget already invested.","DUPLICATE_VOTE")
        if pid not in {p.id for p in self._voters()}:
            return CommandResult(False,"Not eligible to invest.","NOT_ELIGIBLE")
        allocation = payload.get("allocations")
        valid = {o["id"] for o in self._options(pid)}
        cap = 3 if len(valid) == 1 else 2
        if not isinstance(allocation,dict) or not allocation or any(k not in valid or type(v) is not int or not 1<=v<=cap for k,v in allocation.items()) or sum(allocation.values()) != 3:
            return CommandResult(False,"Allocate exactly 3 chips; at most 2 per rival.","INVALID_PICK")
        self.votes[pid] = dict(allocation)
        self._bump()
        return CommandResult(True)

    def _score_round(self):
        funding = {p:sum(v.get(p,0) for v in self.votes.values()) for p in self.submissions}
        top = max(funding.values(),default=0)
        self.last_results = []
        for pid,sub in self.submissions.items():
            backed = self.votes.get(pid,{})
            bonus = sum(chips*50 for target,chips in backed.items() if top and funding.get(target)==top)
            ledger = self.company_ledger[pid]
            # Investments pay operating costs before the next round. Insolvent
            # players can still play and receive a small recapitalization.
            capital = ledger["cash"] + funding[pid]*100 - self.operating_cost
            survived = capital >= 0
            ledger.update(pitch=self.pitches.get(pid,ledger["pitch"]),cash=max(50,capital))
            survival_bonus = min(100, ledger["cash"]//5) if self.round_num>1 and survived else 0
            pts = funding[pid]*100 + bonus + survival_bonus
            self.players[pid].score += pts
            self.players[pid].total_votes += funding[pid]
            self.last_results.append({**self._option(pid,sub),"author":self.players[pid].name,
                                      "votes":funding[pid],"points":pts,"label":f"{funding[pid]} chips · {ledger['cash']} cash · {bonus+survival_bonus} bonus",
                                      "companyCash":ledger["cash"],"survived":survived})
        self.last_results.sort(key=lambda r:-r["votes"])
        winners = [r["author"] for r in self.last_results if r["votes"]==top]
        self.result_title = " & ".join(winners)+" secured the most funding!" if top else "The market has collapsed!"
        self.result_note = f"Operating costs: {self.operating_cost}. Cash carries into the next round. Founders earn 100 per chip, backers 50 per chip in a top rival, and solvent companies earn a survival bonus from round two."
        self._set_phase(Phase.REVEAL,self.reveal_ms)

    def project_for_player(self,pid):
        out = super().project_for_player(pid)
        if out["screen"]=="modeVote":
            out.update(allocationBudget=3,allocationCap=min(3,2 if len(out["options"])>1 else 3),ballotHint=f"Market: {self.market_event}. Your reserve: {self.company_ledger[pid]['cash']} credits.")
        return out

    def _narration_lines(self):
        if self.phase==Phase.ANSWERING:
            return [self.prompt_text]
        if self.phase==Phase.VOTING:
            lines=[self.prompt_text]
            for opt in self._options(None)[:12]:
                lines.extend(f"{label}: {part}" for label,part in zip(opt["labels"],opt["parts"]))
            return lines
        return super()._narration_lines()


class CertifiedLiarGame(_BasePartyMode):
    mode_id = "certified_liar"
    display_name = "Certified Liar"
    description = "Spot true or fabricated claims, choose your confidence, and build a truth streak."
    CLAIMS = (
        ("An octopus has three hearts.", True, "Two pump blood toward the gills, and one pumps it through the body."),
        ("The Moon is larger than Earth.", False, "Earth's diameter is roughly four times the Moon's."),
        ("Water expands when it freezes.", True, "Ice is less dense than liquid water."),
        ("Sound travels through a perfect vacuum.", False, "Sound needs a medium such as air or water."),
        ("A leap year always occurs every four years.", False, "Century years must also be divisible by 400."),
        ("Venus is hotter at its surface than Mercury.", True, "Its dense atmosphere traps heat."),
        ("All prime numbers are odd.", False, "Two is a prime number."),
        ("The human heart has four chambers.", True, "Two atria and two ventricles."),
        ("A triangle can have two right angles in ordinary flat geometry.", False, "The angles have to add up to 180 degrees."),
        ("The Pacific Ocean is larger than the Atlantic Ocean.", True, "It is the largest ocean."),
        ("A square is also a rectangle.", True, "It has four right angles; equal sides do not disqualify it."),
        ("A kilogram of feathers weighs less than a kilogram of steel.", False, "They have the same mass."),
        ("The sum of the integers from one through ten is 55.", True, "Pair the ends: five pairs of eleven."),
        ("Every desert is hot.", False, "Deserts are defined by dryness, not temperature."),
        ("A light-year measures time.", False, "It measures the distance light travels in one year."),
        ("A single rotation of Venus takes longer than its orbit around the Sun.", True, "Venus spins extremely slowly."),
        ("A neutral atom has the same number of protons and electrons.", True, "Their electrical charges cancel."),
        ("The number zero is an odd integer.", False, "Zero is divisible by two."),
        ("A standard deck of cards has exactly 13 spades.", True, "Every suit has thirteen cards."),
        ("The sound from a thunderclap reaches you before the lightning flash.", False, "Light travels much faster than sound."),
        ("The equator crosses both South America and Africa.", True, "It passes through both continents."),
        ("Two negative real numbers multiplied together always give a negative result.", False, "The product is positive."),

    )

    def __init__(self,room_code, trivia=None, **kwargs):
        super().__init__(room_code,**kwargs)
        self.total_rounds=5
        self.deck=[]
        self.streaks={}
        self.chips={}
        # Keep the optional caller-supplied trivia API without exposing answers before the reveal.
        self.claims=list(self.CLAIMS)
        if trivia:
            self.claims.extend((f"{q} Answer: {a}.",True,"From the custom trivia collection.") for q,a in trivia)

    def _setup_round_prompt(self):
        if self.round_num==1:
            self.deck=[]
            self.streaks={}
            self.chips={p:2 for p in self.round_players}
        if not self.deck:
            self.deck=list(self.claims)
            self.rng.shuffle(self.deck)
        self.prompt_text,self.truth,self.explanation=self.deck.pop()
        self.vote_title=self.prompt_text
        self.stage_title="Truth detector · 2 high-stakes chips per game"

    def _begin_round(self):
        super()._begin_round()
        if self.phase==Phase.ANSWERING:
            self._set_phase(Phase.VOTING,self.vote_ms)

    def _options(self,pid):
        safe = [{"id":"true_safe","text":"TRUE · +100 if right"},{"id":"false_safe","text":"FALSE · +100 if right"}]
        bold = [{"id":"true_bold","text":"TRUE · spend chip: +250 / −100"},{"id":"false_bold","text":"FALSE · spend chip: +250 / −100"}]
        return safe + (bold if pid is None or self.chips.get(pid,0)>0 else [])

    def project_for_player(self,pid):
        out = super().project_for_player(pid)
        if out["screen"]=="modeVote":
            out["ballotHint"] = f"High-stakes chips remaining: {self.chips.get(pid,0)} / 2. Save them for facts you trust."
        return out

    def _score_round(self):
        self.result_title="TRUE!" if self.truth else "FALSE!"
        self.result_note=self.explanation
        self.last_results=[]
        for pid in self.round_players:
            p=self.players[pid]
            pick=self.votes.get(p.id,"ABSTAIN")
            correct=pick.startswith("true_" if self.truth else "false_")
            bold=pick.endswith("_bold")
            if bold:
                self.chips[p.id] = max(0,self.chips.get(p.id,0)-1)
            self.streaks[p.id]=self.streaks.get(p.id,0)+1 if correct else 0
            pts=(250 if bold else 100)+min(3,max(0,self.streaks[p.id]-1))*50 if correct else -min(100,p.score) if bold else 0
            p.score+=pts
            self.last_results.append({"author":p.name,"text":("Correct" if correct else "No guess" if pick=="ABSTAIN" else "Incorrect")+f" · streak {self.streaks[p.id]}","points":pts,"votes":0})
        self._set_phase(Phase.REVEAL,self.reveal_ms)

    def _narration_lines(self):
        if self.phase==Phase.VOTING:
            return [self.prompt_text,"True or false? Choose safe or bold confidence."]
        return super()._narration_lines()


class AbsoluteCinemaGame(_BasePartyMode):
    mode_id = "absolute_cinema"
    display_name = "Absolute Cinema"
    max_players = 12
    description = "Co-write three films in three acts. Hear every completed script performed by the host and award a favourite."
    SEEDS = (
        "On the last train home, a mysterious suitcase starts talking.",
        "At a luxury hotel, the elevator refuses to let anyone out.",
        "A supermarket announces a completely impossible new policy.",
        "Two rival chefs discover a secret ingredient.",
        "At an award ceremony, the wrong person wins everything.",
        "A space station receives a message from a very confused visitor.",
    )
    ACTS=("Opening scene","The plot twist","Grand finale")
    GENRES=("Noir detective film","Low-budget science fiction","Overdramatic romance","Disaster movie","Silent-era comedy","Mockumentary")
    MANDATES=(
        "Introduce a prop that should never be here.",
        "Reveal that a completely ordinary item has a secret.",
        "Resolve the conflict without introducing a new character.",
        "Include a dramatic misunderstanding.",
        "Give a background character the decisive line.",
        "Bring back a detail introduced earlier.",
    )
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.total_rounds=1
        self.no_points=True

    def _setup_round_prompt(self):
        genres=self.rng.sample(self.GENRES,3)
        self.scripts=[{"seed":seed,"genre":genre,"acts":[[],[],[]],"mandates":self.rng.sample(self.MANDATES,3)} for seed,genre in zip(self.rng.sample(self.SEEDS,3),genres)]
        self.order=list(self.round_players)
        self.rng.shuffle(self.order)
        self.stage_title=self.ACTS[0]
        self.prompt_text="Three films are in production. Write the opening scene on your phone."
        self.vote_title="Which finished film deserves the audience award?"

    def _script_index(self,pid):
        return (self.order.index(pid)+self.stage)%3

    def _answer_prompt(self,pid):
        script=self.scripts[self._script_index(pid)]
        prior=" / ".join(line for act in script["acts"][:self.stage] for line in act)
        return f"Film {self._script_index(pid)+1}: {script['genre']} — {script['seed']}"+(f" | Story so far: {prior}" if prior else "")+f" | Director's note: {script['mandates'][self.stage]} | Write {self.ACTS[self.stage].lower()} (one short line of dialogue or action)."

    def _after_answers(self):
        for pid in self.order:
            line=self.submissions.get(pid)
            if line and line!="[no submission]":
                self.scripts[self._script_index(pid)]["acts"][self.stage].append(str(line)[:100])
        for script in self.scripts:
            if not script["acts"][self.stage]:
                script["acts"][self.stage].append("A very awkward silence.")
        if self.stage==2:
            self.stage_title="The premiere"
            self.prompt_text="Lights, camera, action! The host performs all three films."
            return super()._after_answers()
        self.stage+=1
        self.stage_title=self.ACTS[self.stage]
        self.prompt_text=f"Pass the script. Write {self.stage_title.lower()}."
        self.submissions.clear()
        self._set_phase(Phase.ANSWERING,self.answer_ms)

    def _options(self,pid):
        opts=[]
        for i,script in enumerate(self.scripts):
            parts=[f"{script['genre']} — {script['seed']}"]+[" ".join(act) for act in script["acts"]]
            opts.append({"id":str(i),"text":f"Film {i+1}","genre":script["genre"],"label":f"Film {i+1} · {script['genre']}","parts":parts,"labels":["Premise",*self.ACTS]})
        return opts

    def _score_round(self):
        self.last_results=[]
        for o in self._options(None):
            count=sum(v==o["id"] for v in self.votes.values())
            self.last_results.append(dict(o,votes=count,author=o["text"],points=0))
        top=max(r["votes"] for r in self.last_results)
        names=[r["text"] for r in self.last_results if r["votes"]==top]
        self.result_title=(" & ".join(names)+" win the audience award!" if len(names)>1 else names[0]+" wins the audience award!") if top else "That's a wrap!"
        self._set_phase(Phase.REVEAL,self.reveal_ms)

    def project_for_player(self,pid):
        out=super().project_for_player(pid)
        if self.phase==Phase.ANSWERING:
            out["maxAnswerLength"]=100
        return out

    def _narration_lines(self):
        if self.phase==Phase.VOTING:
            lines=[]
            for i,script in enumerate(self.scripts):
                lines.append(f"Film {i+1}. A {script['genre']}. {script['seed']}")
                for j,act in enumerate(script["acts"]):
                    lines.append(self.ACTS[j]+".")
                    lines.extend(act)
            lines.append(self.vote_title)
            return lines
        return super()._narration_lines()


class BreakingNewsGame(_BasePartyMode):
    mode_id = "breaking_news"
    display_name = "Breaking News"
    description = "Race the newsroom deadline. Write a fictional headline that satisfies an exact editorial brief."
    BRIEFS = (
        ("Pigeons have taken over city hall", "pigeon", 7),
        ("The world's first underwater library opens", "library", 8),
        ("An office printer becomes mayor", "printer", 6),
        ("A bakery accidentally invents a new sport", "bread", 7),
        ("A very confused robot joins the orchestra", "robot", 8),
        ("A local aquarium starts a taxi service", "fish", 6),
        ("The city's new bus runs on compliments", "bus", 7),
        ("An imaginary zoo announces invisible animals", "zoo", 8),
    )

    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.total_rounds=4
        self.deck=[]

    def _setup_round_prompt(self):
        if self.round_num==1 or not self.deck:
            self.deck=list(self.BRIEFS)
            self.rng.shuffle(self.deck)
        lead,self.keyword,self.word_count=self.deck.pop()
        self.prompt_text=f"Fictional lead: {lead}. Write EXACTLY {self.word_count} words, including '{self.keyword}'."
        self.stage_title="Deadline desk"
        self.finishes=[]

    def _begin_round(self):
        super()._begin_round()
        if self.phase == Phase.ANSWERING:
            self.phase_duration_ms=min(self.answer_ms,35_000)
            self.phase_end_ms=self.clock.now_ms()+self.phase_duration_ms
            if self.narration_until_ms:self.narration_remaining_ms=self.phase_duration_ms

    def handle_player_command(self,pid,cmd_type,payload):
        if cmd_type=="answer":
            if self.narration_until_ms or self.clock.now_ms()>=self.phase_end_ms:
                return CommandResult(False,"Wait for the starter or the deadline has passed.","INVALID_PHASE")
            raw=payload.get("text","")
            words=re.findall(r"[\w]+(?:['’-][\w]+)*",raw.casefold()) if isinstance(raw,str) else []
            if not isinstance(raw,str) or len(raw.strip())>200 or len(words)!=self.word_count or self.keyword not in words:
                return CommandResult(False,f"Need exactly {self.word_count} words including '{self.keyword}'. You have {len(words)} words.","INVALID_HEADLINE")
        result=super().handle_player_command(pid,cmd_type,payload)
        if result.ok and cmd_type=="answer":
            self.finishes.append(pid)
        return result

    def _after_answers(self):
        self.last_results=[]
        for rank,pid in enumerate(self.finishes):
            pts=200 if rank==0 else 150 if rank==1 else 100
            self.players[pid].score+=pts
            self.last_results.append({"id":pid,"text":self.submissions[pid],"author":self.players[pid].name,"label":f"Published #{rank+1}","points":pts,"votes":0})
        self.result_title=f"{self.players[self.finishes[0]].name} broke the news!" if self.finishes else "Nobody made the deadline!"
        self.result_note=f"Exact brief: {self.word_count} words including '{self.keyword}'. First: 200, second: 150, all other valid headlines: 100."
        self._set_phase(Phase.REVEAL,self.reveal_ms)

    def project_for_player(self,pid):
        out=super().project_for_player(pid)
        if out["screen"]=="answer":
            out.update(headlineWords=self.word_count,headlineKeyword=self.keyword)
        return out

    def _narration_lines(self):
        if self.phase==Phase.ANSWERING:
            return [self.prompt_text,"Get ready. The deadline starts after this announcement."]
        if self.phase==Phase.REVEAL:
            return [self.result_title]+[r["text"] for r in self.last_results[:6]]
        return super()._narration_lines()


class DoodleDuelGame(_BasePartyMode):
    mode_id = "doodle_duel"
    display_name = "Doodle Duel"
    max_players = 16
    description = "Secret subjects, anonymous drawings. Decode a rival's illustration and score when yours is understood."
    DOODLE_PROMPTS = (
        "A giraffe trying to parallel park", "An angry toaster", "A penguin at the gym",
        "A wizard who lost their glasses", "A cat driving a bus", "A robot baking a cake",
        "A shark playing chess", "A snowman at the beach", "An octopus playing drums",
        "A cow on a skateboard", "A dinosaur in a bathtub", "A rabbit on a trampoline",
        "A duck at a laptop", "A bear riding a bicycle", "A frog in a crown",
        "A crab holding an umbrella", "A pizza wearing sunglasses", "A banana lifting weights",
    )

    def _setup_round_prompt(self):
        self.subjects = dict(zip(self.round_players,self.rng.sample(self.DOODLE_PROMPTS,len(self.round_players))))
        self.stage_title = "Secret drawing"
        self.vote_title = "Decode the anonymous drawing on your phone"
        self.prompt_text = "Everyone has a different secret subject. Draw without using words or letters."
        self.drawings = {}
        self.assignments = {}
        self.guess_options = {}

    def _answer_prompt(self,pid):
        return "SECRET SUBJECT: "+self.subjects[pid]+". Draw it without writing the answer."

    def _after_answers(self):
        self.drawings = {p:sub for p,sub in self.submissions.items() if str(sub).startswith("data:image/png;base64,")}
        # Fixed rotation across the round roster; skip absent pictures and never assign one's own.
        for i,pid in enumerate(self.round_players):
            others = [self.round_players[(i+j)%len(self.round_players)] for j in range(1,len(self.round_players))]
            target = next((p for p in others if p in self.drawings),None)
            if target is None:continue
            self.assignments[pid]=target
            truth=self.subjects[target]
            decoys=self.rng.sample([x for x in self.DOODLE_PROMPTS if x!=truth and x!=self.subjects[pid]],3)
            choices=[truth,*decoys]
            self.rng.shuffle(choices)
            self.guess_options[pid]=[{"id":str(self.DOODLE_PROMPTS.index(x)),"text":x} for x in choices]
        self.stage_title="Decode the art"
        self.prompt_text="Look at the drawing on your phone. Which secret subject did the artist receive?"
        self._set_phase(Phase.VOTING,self.vote_ms)

    def _options(self,pid):
        if pid is None:
            return [{"id":f"art{i}","text":"Drawing","drawing":sub} for i,sub in enumerate(self.drawings.values())]
        return self.guess_options.get(pid,[])

    def project_for_player(self,pid):
        out=super().project_for_player(pid)
        if out["screen"]=="modeVote":
            out["evidence"]=[{"label":"Your mystery drawing","text":"Guess its original subject.","drawing":self.drawings[self.assignments[pid]]}]
        return out

    def _score_round(self):
        correct={p for p,v in self.votes.items() if p in self.assignments and v==str(self.DOODLE_PROMPTS.index(self.subjects[self.assignments[p]]))}
        self.last_results=[]
        for pid in self.round_players:
            decoded=sum(p in correct and target==pid for p,target in self.assignments.items())
            points=200*(pid in correct)+100*decoded
            self.players[pid].score+=points
            self.last_results.append({"id":pid,"text":self.subjects[pid],"drawing":self.drawings.get(pid),
                                      "author":self.players[pid].name,"label":f"{self.subjects[pid]} · {decoded} decoded",
                                      "points":points,"votes":decoded})
        self.result_title=f"{len(correct)} drawings correctly decoded!"
        self.result_note="200 points for decoding your assigned drawing; 100 each time another player decodes yours."
        self._set_phase(Phase.REVEAL,self.reveal_ms)

    def _narration_lines(self):
        if self.phase==Phase.VOTING:
            return ["Decode the mystery drawing on your phone. Choose the original secret subject."]
        return super()._narration_lines()

    def handle_player_command(self, player_id: PlayerId, cmd_type: str, payload: dict[str, Any]) -> CommandResult:
        if cmd_type == "answer":
            if self.phase != Phase.ANSWERING or self.paused or (not self.narration_until_ms and self.clock.now_ms()>=self.phase_end_ms) or player_id not in {p.id for p in self._writers()} or ("serial" in payload and payload["serial"]!=self.phase_serial):
                return CommandResult(False, "Not in drawing phase.", "INVALID_PHASE")
            if player_id in self.submissions:
                return CommandResult(False, "Already submitted.", "DUPLICATE_SUBMISSION")
            data = str(payload.get("drawing", payload.get("text", ""))).strip()
            try:
                prefix="data:image/png;base64,"
                if not data.startswith(prefix) or len(data)>150_000:
                    raise ValueError()
                decoded=base64.b64decode(data[len(prefix):],validate=True)
                if not decoded.startswith(b"\x89PNG\r\n\x1a\n") or decoded[12:16]!=b"IHDR":
                    raise ValueError()
                w,h=struct.unpack(">II",decoded[16:24])
                if not (1<=w<=720 and 1<=h<=720):
                    raise ValueError()
            except (ValueError,binascii.Error,struct.error):
                return CommandResult(False, "Invalid or oversized PNG drawing.", "INVALID_DRAWING")
            self.submissions[player_id] = data
            self._bump()
            return CommandResult(True)
        return super().handle_player_command(player_id, cmd_type, payload)


class AbsoluteChaosGame(_BasePartyMode):
    mode_id = "absolute_chaos"
    display_name = "Absolute Chaos"
    description = "Four unpredictable strategy challenges: minority rule, bank heist, lone wolf, and swarm."
    GAMES = (
        ("Minority rules","Pick a door. The smallest non-empty group wins 200; ties earn nothing.",("Red door","Blue door","Green door")),
        ("Bank heist","Bank 100 safely, or steal 350. If more than one player steals, every thief gets zero.",("Bank 100","Steal 350")),
        ("Lone wolf","Choose a hiding spot. Each player who is alone at their spot earns 250.",("Attic","Basement","Garden","Roof")),
        ("Swarm","Find the crowd! The largest unique group wins 200 each; ties earn nothing.",("Pizza party","Secret bunker","Moon base")),
    )

    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.total_rounds=4
        self.deck=[]

    def _setup_round_prompt(self):
        if self.round_num==1 or not self.deck:
            self.deck=list(range(len(self.GAMES)))
            self.rng.shuffle(self.deck)
        self.challenge=self.deck.pop()
        self.stage_title,self.prompt_text,self.choices=self.GAMES[self.challenge]
        self.vote_title=self.stage_title+" — "+self.prompt_text

    def _begin_round(self):
        super()._begin_round()
        if self.phase==Phase.ANSWERING:
            self._set_phase(Phase.VOTING,min(self.vote_ms,20_000))

    def _options(self,pid):
        return [{"id":str(i),"text":c} for i,c in enumerate(self.choices)] if hasattr(self,"choices") else []

    def _score_round(self):
        counts={str(i):sum(v==str(i) for v in self.votes.values()) for i in range(len(self.choices))}
        nonzero=[n for n in counts.values() if n]
        winning=set()
        if self.challenge in (0,3) and nonzero:
            extreme=(min if self.challenge==0 else max)(nonzero)
            candidates=[k for k,v in counts.items() if v==extreme]
            if len(candidates)==1:winning=set(candidates)
        elif self.challenge==2:
            winning={k for k,v in counts.items() if v==1}
        self.last_results=[]
        for pid in self.round_players:
            choice=self.votes.get(pid)
            pts=(100 if choice=="0" else 350 if choice=="1" and counts["1"]==1 else 0) if self.challenge==1 else (250 if self.challenge==2 else 200) if choice in winning else 0
            self.players[pid].score+=pts
            label=self.choices[int(choice)] if choice in counts else "No choice"
            self.last_results.append({"id":pid,"text":label,"author":self.players[pid].name,"label":f"{counts.get(choice,0)} chose this","points":pts,"votes":0})
        self.last_results.sort(key=lambda r:-r["points"])
        self.result_title="The chaos has spoken!"
        self.result_note=" · ".join(f"{c}: {counts[str(i)]}" for i,c in enumerate(self.choices))
        self._set_phase(Phase.REVEAL,self.reveal_ms)


ALL_EXTRA_MODES: tuple[type[GameMode], ...] = (
    TheDefendantGame,
    TerribleInvestmentsGame,
    CertifiedLiarGame,
    AbsoluteCinemaGame,
    BreakingNewsGame,
    DoodleDuelGame,
    AbsoluteChaosGame,
)
