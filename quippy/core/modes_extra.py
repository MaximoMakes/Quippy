"""Phase 7 Original Game Modes (independently testable GameMode implementations)."""

from __future__ import annotations

import random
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
            self.narration_until_ms = now + ((420_000 if self.mode_id in ("absolute_cinema", "chain_reaction") else 180_000) if phase == Phase.VOTING else 60_000)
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
            if (active and all(p.id in self.submissions for p in active)) or now >= self.phase_end_ms:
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
        if cmd_type == "vote" and self.phase == Phase.VOTING:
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
                      ("answered" if p.id in self.submissions else "writing" if p.id in self.round_players else "waiting") if self.phase==Phase.ANSWERING else
                      ("voted" if p.id in self.votes else "voting" if p.id in {v.id for v in self._voters()} else "waiting") if self.phase==Phase.VOTING else "waiting"}
            for p in self.players.values()
        ]
        d["settings"]={"total_rounds":self.total_rounds}
        return d


class TheDefendantGame(_BasePartyMode):
    mode_id = "the_defendant"
    display_name = "The Defendant"
    description = "One defendant writes an alibi, witnesses invent evidence, and the jury delivers a verdict."
    CRIMES = (
        "replacing every office chair with a bouncy ball",
        "teaching a raccoon to file corporate taxes",
        "stealing the town's entire supply of spoons",
        "renaming all neighborhood Wi-Fi networks to Printer Offline",
        "selling the moon at a garage sale",
        "declaring the office microwave a national monument",
    )
    def _setup_round_prompt(self):
        self.defendant = self.round_players[(self.round_num-1) % len(self.round_players)]
        self.stage_title = "The charge: alibi and evidence"
        self.vote_title = "Jury: guilty or not guilty?"
        self.prompt_text = f"{self.players[self.defendant].name} is accused of {self.CRIMES[(self.round_num-1)%len(self.CRIMES)]}."

    def _answer_prompt(self, pid):
        role = "You are the defendant. Write an outrageous alibi." if pid == self.defendant else "You are a witness. Invent one incriminating piece of evidence."
        return f"{self.prompt_text} {role}"

    def _voters(self):
        return [p for p in self._writers() if p.id != self.defendant]

    def _options(self, player_id):
        return [{"id":"guilty","text":"GUILTY"}, {"id":"not_guilty","text":"NOT GUILTY"}]

    def _dossier(self):
        result = []
        for pid, sub in self.submissions.items():
            result.append({"id":pid,"text":str(sub),"label":"Defendant's alibi" if pid==self.defendant else "Witness evidence", "author":self.players[pid].name})
        return sorted(result,key=lambda r:r["id"]!=self.defendant)

    def _score_round(self):
        guilty = sum(v=="guilty" for v in self.votes.values())
        innocent = sum(v=="not_guilty" for v in self.votes.values())
        convicted = guilty > innocent
        defendant = self.players[self.defendant]
        self.result_title = "GUILTY!" if convicted else "NOT GUILTY!" if guilty+innocent else "MISTRIAL!"
        self.result_note = f"{guilty} guilty, {innocent} not guilty. " + ("The prosecution wins." if convicted else f"{defendant.name} walks free." if guilty+innocent else "The jury did not return a verdict.")
        self.last_results = self._dossier()
        for row in self.last_results:
            pid = row["id"]
            pts = (200 if pid==self.defendant and not convicted and innocent else 100 if pid!=self.defendant and convicted and row["text"]!="[no submission]" else 0)
            self.players[pid].score += pts
            row.update(points=pts, votes=0)
        self._set_phase(Phase.REVEAL,self.reveal_ms)

    def _narration_lines(self):
        if self.phase == Phase.ANSWERING:
            return [self.prompt_text, "Defendant, prepare your alibi. Witnesses, submit your evidence."]
        if self.phase == Phase.VOTING:
            return [self.prompt_text]+[f"{r['label']}: {r['text']}" for r in self._dossier()][:16]+["Jury, render your verdict."]
        return super()._narration_lines()

    def project_for_player(self, pid):
        out=super().project_for_player(pid)
        if self.phase==Phase.VOTING:
            out["evidence"]=self._dossier()
            if pid==self.defendant:
                out["note"]="The jury is deliberating. Watch the verdict!"
        return out

    def project_for_presentation(self):
        out=super().project_for_presentation()
        if self.phase==Phase.VOTING:
            out["evidence"]=self._dossier()
        return out


class TerribleInvestmentsGame(_BasePartyMode):
    mode_id = "terrible_investments"
    display_name = "Terrible Investments"
    description = "Invent a doomed business, sabotage someone else's business, then rescue yours before investors vote."
    CATEGORIES = (
        "An appliance nobody asked for", "A subscription service for an everyday problem",
        "A luxury product with a disastrous flaw", "An app that makes a simple task harder",
        "A futuristic restaurant", "A service for inconvenienced ghosts",
    )
    def _setup_round_prompt(self):
        self.order = list(self.round_players)
        self.rng.shuffle(self.order)
        self.pitches = {}
        self.disasters = {}
        self.stage_title = "Stage 1 · The pitch"
        self.vote_title = "Invest in the most ingenious rescue"
        self.prompt_text = f"Invent a business: {self.rng.choice(self.CATEGORIES)}. Name it and describe what it does."

    def _answer_prompt(self,pid):
        if self.stage == 1:
            target = self.order[(self.order.index(pid)+1)%len(self.order)]
            return f"Your rival pitches: {self.pitches[target]} — invent one ridiculous obstacle that threatens their business."
        if self.stage == 2:
            return f"Your pitch: {self.pitches[pid]} | Disaster: {self.disasters[pid]} | How will you save your business?"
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
            self.prompt_text="One investment. Which founder rescued their doomed company most creatively?"
            return super()._after_answers()
        self.stage +=1
        self.submissions.clear()
        self._set_phase(Phase.ANSWERING,self.answer_ms)

    def _option(self,pid,sub):
        parts=[self.pitches.get(pid,""),self.disasters.get(pid,""),str(sub)]
        return {"id":pid,"text":f"Pitch: {parts[0]}. Disaster: {parts[1]}. Rescue: {parts[2]}","parts":parts,"labels":["Pitch","Disaster","Rescue"]}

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
    )

    def __init__(self,room_code, trivia=None, **kwargs):
        super().__init__(room_code,**kwargs)
        self.total_rounds=5
        self.deck=[]
        self.streaks={}
        # Keep the optional caller-supplied trivia API without exposing answers before the reveal.
        self.claims=list(self.CLAIMS)
        if trivia:
            self.claims.extend((f"{q} Answer: {a}.",True,"From the custom trivia collection.") for q,a in trivia)

    def _setup_round_prompt(self):
        if self.round_num==1:
            self.deck=[]
            self.streaks={}
        if not self.deck:
            self.deck=list(self.claims)
            self.rng.shuffle(self.deck)
        self.prompt_text,self.truth,self.explanation=self.deck.pop()
        self.vote_title=self.prompt_text
        self.stage_title="Truth detector · choose your confidence"

    def _begin_round(self):
        super()._begin_round()
        self._set_phase(Phase.VOTING,self.vote_ms)

    def _options(self,pid):
        return [{"id":"true_safe","text":"TRUE · 100 points"},{"id":"false_safe","text":"FALSE · 100 points"},
                {"id":"true_bold","text":"TRUE · risk 100 to earn 250"},{"id":"false_bold","text":"FALSE · risk 100 to earn 250"}]

    def _score_round(self):
        self.result_title="TRUE!" if self.truth else "FALSE!"
        self.result_note=self.explanation
        self.last_results=[]
        for p in self._voters():
            pick=self.votes.get(p.id,"ABSTAIN")
            correct=pick.startswith("true_" if self.truth else "false_")
            bold=pick.endswith("_bold")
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
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.total_rounds=1
        self.no_points=True

    def _setup_round_prompt(self):
        self.scripts=[{"seed":seed,"acts":[[],[],[]]} for seed in self.rng.sample(self.SEEDS,3)]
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
        return f"Film {self._script_index(pid)+1}: {script['seed']}"+(f" | Story so far: {prior}" if prior else "")+f" | Write {self.ACTS[self.stage].lower()} (one short line of dialogue or action)."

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
            parts=[script["seed"]]+[" ".join(act) for act in script["acts"]]
            opts.append({"id":str(i),"text":f"Film {i+1}","parts":parts,"labels":["Premise",*self.ACTS]})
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
                lines.append(f"Film {i+1}. {script['seed']}")
                for j,act in enumerate(script["acts"]):
                    lines.append(self.ACTS[j]+".")
                    lines.extend(act)
            lines.append(self.vote_title)
            return lines
        return super()._narration_lines()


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
        self.stage_title = "Draw the prompt"
        self.vote_title = "Vote for your favourite artwork"
        self.prompt_text = f"DRAW THIS: {self.rng.choice(self.DOODLE_PROMPTS)}"

    def _option(self,pid,sub):
        return {"id":pid,"text":"Drawing" if str(sub).startswith("data:image/png;base64,") else "No drawing","drawing":sub if str(sub).startswith("data:image/png;base64,") else None}

    def _options(self,player_id):
        return [o for o in super()._options(player_id) if o.get("drawing")]

    def _narration_lines(self):
        if self.phase==Phase.VOTING:
            return ["The gallery is open. Vote for your favourite drawing."]
        return super()._narration_lines()

    def handle_player_command(self, player_id: PlayerId, cmd_type: str, payload: dict[str, Any]) -> CommandResult:
        if cmd_type == "answer":
            if self.phase != Phase.ANSWERING or self.paused or player_id not in {p.id for p in self._writers()} or ("serial" in payload and payload["serial"]!=self.phase_serial):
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
