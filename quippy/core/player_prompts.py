"""Classic Quippy with one anonymous player-authored question per round."""
from __future__ import annotations

from .classic import ClassicGame, Matchup, FinalEntry
from .types import CommandResult, Phase, PlayerId, MatchId, INTRO_MS, ANSWER_PRESETS_MS

PROMPT_LIMIT = 180
FALLBACK_PROMPTS = (
    "The worst thing to hear from your dentist: _____",
    "A truly terrible name for a new restaurant: _____",
    "What your phone says about you when you're asleep: _____",
    "An unusual reason to be late for school: _____",
)

class PlayerPromptGame(ClassicGame):
    mode_id = "player_prompts"
    display_name = "Quippy: Player Prompts"
    description = "Classic Quippy, except everyone writes the prompts. No answering your own question in regular rounds."

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.written_prompts: dict[PlayerId, str] = {}
        self.prompt_authors: dict[MatchId, PlayerId] = {}
        self.prompt_writers: set[PlayerId] = set()

    def _start_round(self):
        active = self.connected_players()
        if len(active) < 3:
            if self.round_num:
                self._finish_game()
            else:
                self._set_phase(Phase.LOBBY, 0)
            return
        self.round_num += 1
        self.written_prompts.clear()
        self.prompt_authors.clear()
        self.prompt_writers = {p.id for p in active}
        self.matchups = []
        self.final_entries = []
        self.final_prompt = ""
        self.current_matchup_idx = 0
        self._set_phase(Phase.PROMPT_WRITING, ANSWER_PRESETS_MS[self.settings.timer_mode])

    def _finish_prompt_writing(self):
        active = [p for p in self.connected_players() if p.id in self.prompt_writers]
        if len(active) < 3:
            self._finish_game()
            return
        if self.is_final_round():
            submitted = [self.written_prompts[p.id] for p in active if p.id in self.written_prompts]
            self.final_prompt = self.rng.choice(submitted or FALLBACK_PROMPTS)
            self.final_entries.extend(FinalEntry(author=p.id) for p in active)
            self.rng.shuffle(self.final_entries)
            self.final_voters.clear()
            self.final_aud_voters.clear()
            next_phase, duration = Phase.FINAL_ANSWERING, self._final_answer_ms()
        else:
            pairs = self._build_ring_pairs(active)
            # Ring pair i answers the question written by the third vertex.
            # This uses every prompt once and gives every player two answers.
            for i, (a,b) in enumerate(pairs):
                author = pairs[(i+2) % len(pairs)][0]
                mid = MatchId(f"r{self.round_num}_m{i}")
                prompt = self.written_prompts.get(author)
                if not prompt:
                    prompt = FALLBACK_PROMPTS[i % len(FALLBACK_PROMPTS)]
                else:
                    self.prompt_authors[mid] = author
                self.matchups.append(Matchup(id=mid, prompt=prompt, player_a=a, player_b=b,
                    swap_display=bool(self.rng.randint(0,1))))
            next_phase, duration = Phase.ANSWERING, self._answer_ms()
        if self.settings.include_intro:
            self._set_phase(Phase.INTRODUCTION, INTRO_MS)
        else:
            self._set_phase(next_phase, duration)

    def tick(self):
        if self.phase != Phase.PROMPT_WRITING:
            return super().tick()
        if not self.paused:
            active = {p.id for p in self.connected_players()} & self.prompt_writers
            if self.clock.now_ms() >= self.phase_end_ms or (active and active <= self.written_prompts.keys()):
                self._finish_prompt_writing()
        events = list(self.pending_events)
        self.pending_events.clear()
        return events

    def handle_player_command(self, player_id, cmd_type, payload):
        if cmd_type != "write_prompt":
            return super().handle_player_command(player_id, cmd_type, payload)
        if self.phase != Phase.PROMPT_WRITING:
            return CommandResult(False, "Not writing prompts right now.", "INVALID_PHASE")
        if player_id not in self.prompt_writers or player_id not in self.players or not self.players[player_id].connected:
            return CommandResult(False, "Not participating this round.", "NOT_ELIGIBLE")
        if player_id in self.written_prompts:
            return CommandResult(False, "Your prompt is already locked in.", "DUPLICATE_SUBMISSION")
        if payload.get("serial") != self.phase_serial:
            return CommandResult(False, "That prompt-writing round has ended.", "STALE_PROMPT")
        raw = payload.get("text")
        if not isinstance(raw, str):
            return CommandResult(False, "Enter a text prompt.", "INVALID_PROMPT")
        text = " ".join(raw.split())
        if not text or len(text) > PROMPT_LIMIT:
            return CommandResult(False, f"Write a prompt of 1–{PROMPT_LIMIT} characters.", "INVALID_PROMPT")
        self.written_prompts[player_id] = text
        self._bump()
        self._emit("prompt_submitted", player_id=player_id)
        return CommandResult(True)

    def handle_host_command(self, actor_id, cmd_type, payload):
        if cmd_type == "skip_phase" and self.phase == Phase.PROMPT_WRITING:
            if actor_id != "__host__" and not getattr(self.players.get(PlayerId(actor_id)), "is_host", False):
                return CommandResult(False, "Host privileges required.", "FORBIDDEN")
            self._finish_prompt_writing()
            return CommandResult(True)
        result = super().handle_host_command(actor_id, cmd_type, payload)
        if result.ok and cmd_type == "return_lobby":
            self.written_prompts.clear()
            self.prompt_authors.clear()
            self.prompt_writers.clear()
        return result

    def _screen_for_player(self, p):
        if self.phase == Phase.PROMPT_WRITING:
            return "writePrompt" if p.id in self.prompt_writers and p.id not in self.written_prompts else "hold"
        return super()._screen_for_player(p)

    def _hold_note_player(self, p):
        if self.phase == Phase.PROMPT_WRITING:
            return "Prompt locked in! Waiting for everyone else."
        return super()._hold_note_player(p)

    def project_for_player(self, player_id):
        out = super().project_for_player(player_id)
        if self.phase == Phase.PROMPT_WRITING:
            out["maxPromptLength"] = PROMPT_LIMIT
            out["finalRound"] = self.is_final_round()
        return out

    def project_for_presentation(self):
        out = super().project_for_presentation()
        if self.phase == Phase.PROMPT_WRITING:
            active = {p.id for p in self.connected_players()} & self.prompt_writers
            out["promptCount"] = len(active & self.written_prompts.keys())
            out["promptTotal"] = len(active)
        return out

    def project_for_host(self):
        out = super().project_for_host()
        if self.phase == Phase.PROMPT_WRITING:
            for player in out["playerStatuses"]:
                if player["connected"]:
                    player["status"] = "prompt submitted" if player["id"] in self.written_prompts else "writing prompt"
        return out
