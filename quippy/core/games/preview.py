"""Shared runtime for opt-in 7.0 rules. No inference on the action path."""
from ..modes_action import ActionGame
from ..types import Phase


class PreviewGame(ActionGame):
    ruleset = "7.0-preview"
    no_points = True
    board_kind = ""
    intermission_ms = 6000

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.no_points = True

    def _set_phase(self, phase, duration_ms):
        # Narration is an enhancement, never a prerequisite for advancing.
        super()._set_phase(phase, duration_ms)
        self.complete_narration(self.phase_serial, grace=False)
        if phase == Phase.SCOREBOARD:
            self.phase_end_ms = self.clock.now_ms() + self.intermission_ms

    def _begin_round(self):
        # Once a preview starts, preserve the crew for subsequent shifts. A
        # disconnected player keeps their identity and can rejoin a later shift.
        if self.round_num and self.connected_players() and len(self.connected_players()) < self.min_players:
            self.round_num += 1
            self.stage = 0
            self.result_title = self.result_note = ""
            self.round_players = [p for p in self.player_order if not self.players[p].banned]
            if len(self.round_players) < self.min_players:
                self._set_phase(Phase.WINNER_CELEBRATION,0)
                return
            self.submissions.clear()
            self.votes.clear()
            self.spec_votes.clear()
            self.last_results.clear()
            self._setup_round_prompt()
            self._set_phase(Phase.ANSWERING,self.action_ms)
            return
        return super()._begin_round()

    def tick(self):
        if self.phase == Phase.SCOREBOARD:
            if not self.paused and self.clock.now_ms() >= self.phase_end_ms:
                self._begin_round()
            return []
        return super().tick()

    def project_for_player(self, pid):
        out = super().project_for_player(pid)
        out["ruleset"] = self.ruleset
        if out.get("action"):
            out["action"]["kind"] = self.board_kind
        return out

    def project_for_presentation(self):
        out = super().project_for_presentation()
        out["ruleset"] = self.ruleset
        if out.get("actionBoard"):
            out["actionBoard"]["kind"] = self.board_kind
        return out

    def project_for_spectator(self, sid):
        out = super().project_for_spectator(sid)
        out["ruleset"] = self.ruleset
        if out.get("action"):
            out["action"]["kind"] = self.board_kind
        return out

    def _narration_lines(self):
        if self.phase == Phase.ANSWERING:
            return []
        return super()._narration_lines()
