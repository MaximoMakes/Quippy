"""Show modes reusing Classic's authoritative lifecycle and narration."""
from .classic import ClassicGame, FinalEntry
from .types import Phase, PlayerId, CommandResult, ANSWER_PRESETS_MS

class CourtGame(ClassicGame):
    mode_id = "court_of_quippy"
    display_name = "The Court of Quippy"
    description = "Prosecution versus defence in ridiculous fictional cases."
    CASES = ("teaching a toaster to demand a salary", "smuggling rubber ducks into a fancy restaurant",
             "declaring a cardboard box an independent country", "training pigeons to deliver complaints",
             "replacing the town clocks with sundials")
    def is_final_round(self):
        return False
    def _start_round(self):
        super()._start_round()
        if self.phase not in (Phase.INTRODUCTION, Phase.ANSWERING):
            return
        for i,m in enumerate(self.matchups):
            others = [p.name for p in self.connected_players() if p.id not in (m.player_a,m.player_b)]
            accused = self.rng.choice(others) if others else "a fictional citizen"
            m.prompt = f"Fictional case: {accused} is accused of {self.CASES[i%len(self.CASES)]}. Which argument wins?"
    def _set_phase(self, new_phase, duration_ms):
        super()._set_phase(new_phase,duration_ms)
        if new_phase==Phase.ANSWERING:
            # The argument clock is authoritative even if the announcer is delayed.
            self.complete_narration(self.phase_serial,grace=False)
    def _cmd_answer(self, p, payload):
        m = self._next_unanswered(p.id)
        if self.phase == Phase.ANSWERING and (not m or payload.get("serial") != self.phase_serial or payload.get("assignment") != m.id):
            return CommandResult(False, "This argument is already locked or the case has changed.", "STALE_PROMPT")
        result = super()._cmd_answer(p, payload)
        if result.ok and self._all_answered() and not self.paused:
            # Completed arguments must never be held hostage by a delayed voice cue.
            self._start_voting()
        return result
    def project_for_player(self, player_id):
        out = super().project_for_player(player_id)
        if out["screen"] == "answer":
            m = self._next_unanswered(player_id)
            if m:
                out["assignment"] = m.id
                out["writingRole"] = "DEFENCE — argue for acquittal" if m.player_a == player_id else "PROSECUTION — argue for conviction"
        if out["screen"] == "vote":
            m = self.matchups[self.current_matchup_idx]
            out.update(roleA="PROSECUTION" if m.swap_display else "DEFENCE",roleB="DEFENCE" if m.swap_display else "PROSECUTION")
        return out
    def project_for_presentation(self):
        out = super().project_for_presentation()
        out["modeName"] = self.display_name
        if "matchup" in out:
            m = self.matchups[self.current_matchup_idx]
            out["matchup"].update(roleA="PROSECUTION" if m.swap_display else "DEFENCE",roleB="DEFENCE" if m.swap_display else "PROSECUTION")
        return out

class RelayGame(ClassicGame):
    mode_id = "context_collapse"
    display_name = "Context Collapse"
    description = "Write a question, answer another, then invent a new question for a mysterious answer."
    TITLES = ("WRITE A QUESTION","ANSWER THIS QUESTION","REINVENT THE QUESTION")
    HELP = ("Write an original question.","Answer the question you received.","You only get the answer. Invent a different question that fits it.")
    FALLBACK = ("What happened at the party?","[speechless]","What did the toaster say?")
    BALLOT = "Which complete comedy chain is funniest?"
    LIMIT = 100
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.relay_order = []
        self.relay_stage = 0
        self.chains = []
        self.relay_done = set()
    def is_final_round(self):
        return True
    def _start_round(self):
        active = self.connected_players()
        if len(active) < 3:
            self._finish_game()
            return
        self.round_num += 1
        self.relay_order = [p.id for p in active]
        self.rng.shuffle(self.relay_order)
        self.chains = [["","",""] for _ in self.relay_order]
        self.relay_stage = 0
        self.relay_done = set()
        self.matchups = []
        self.final_entries = []
        self.final_voters.clear()
        self.final_aud_voters.clear()
        self.final_prompt = self.BALLOT
        self._set_phase(Phase.PROMPT_WRITING,ANSWER_PRESETS_MS[self.settings.timer_mode])
    def _chain_index(self, player):
        return (self.relay_order.index(player)-self.relay_stage)%len(self.relay_order)
    def _context(self,index):
        return self.chains[index][self.relay_stage-1] if self.relay_stage else ""
    def _format_chain(self,c):
        return f"Original question: {c[0]} | Answer: {c[1]} | New question: {c[2]}"
    def _next_stage(self):
        for c in self.chains:
            if not c[self.relay_stage]:
                c[self.relay_stage] = self.FALLBACK[self.relay_stage]
        if self.relay_stage < 2:
            self.relay_stage += 1
            self.relay_done.clear()
            self._set_phase(Phase.PROMPT_WRITING,ANSWER_PRESETS_MS[self.settings.timer_mode])
        else:
            self.final_entries.extend(FinalEntry(author=self.relay_order[(i+2)%len(self.relay_order)],answer=self._format_chain(c)) for i,c in enumerate(self.chains))
            self.rng.shuffle(self.final_entries)
            self._start_final_voting()
    def tick(self):
        if self.phase == Phase.PROMPT_WRITING:
            if not self.paused:
                active = {p.id for p in self.connected_players()} & set(self.relay_order)
                if active <= self.relay_done or self.clock.now_ms() >= self.phase_end_ms:
                    self._next_stage()
            events = list(self.pending_events)
            self.pending_events.clear()
            return events
        if self.phase == Phase.FINAL_REVEAL and self.round_num < self.settings.total_rounds:
            if not self.paused and self.narration_until_ms and self.clock.now_ms() >= self.narration_until_ms:
                self.complete_narration(self.phase_serial,grace=False)
            if not self.paused and not self.narration_until_ms and self.clock.now_ms() >= max(self.phase_end_ms,self.narration_min_end_ms):
                self._set_phase(Phase.SCOREBOARD,0)
            events = list(self.pending_events)
            self.pending_events.clear()
            return events
        return super().tick()
    def handle_player_command(self,player_id,cmd_type,payload):
        if cmd_type != "write_prompt":
            return super().handle_player_command(player_id,cmd_type,payload)
        if self.phase != Phase.PROMPT_WRITING or player_id not in self.relay_order or not getattr(self.players.get(player_id),"connected",False):
            return CommandResult(False,"Not writing right now.","INVALID_PHASE")
        if payload.get("serial") != self.phase_serial or player_id in self.relay_done:
            return CommandResult(False,"This stage is locked or has changed.","STALE_PROMPT")
        raw = payload.get("text")
        text = " ".join(raw.split()) if isinstance(raw,str) else ""
        if not text or len(text)>self.LIMIT:
            return CommandResult(False,f"Enter 1–{self.LIMIT} characters.","INVALID_PROMPT")
        self.chains[self._chain_index(player_id)][self.relay_stage] = text
        self.relay_done.add(player_id)
        self._bump()
        return CommandResult(True)
    def handle_host_command(self,actor_id,cmd_type,payload):
        if cmd_type=="skip_phase" and (self.phase==Phase.PROMPT_WRITING or (self.phase==Phase.FINAL_REVEAL and self.round_num<self.settings.total_rounds)):
            if actor_id!="__host__" and not getattr(self.players.get(PlayerId(actor_id)),"is_host",False):
                return CommandResult(False,"Host privileges required.","FORBIDDEN")
            if self.phase==Phase.PROMPT_WRITING:
                self._next_stage()
            else:
                self._set_phase(Phase.SCOREBOARD,0)
            return CommandResult(True)
        return super().handle_host_command(actor_id,cmd_type,payload)
    def _screen_for_player(self,p):
        if self.phase==Phase.PROMPT_WRITING:
            return "writePrompt" if p.id in self.relay_order and p.id not in self.relay_done else "hold"
        return super()._screen_for_player(p)
    def _hold_note_player(self,p):
        if self.phase==Phase.PROMPT_WRITING:
            return "Locked in. Waiting for the rest of the room!"
        return super()._hold_note_player(p)
    def _entry_parts(self, entry):
        if entry.hidden:
            return []
        index=(self.relay_order.index(entry.author)-2)%len(self.relay_order)
        return list(self.chains[index])
    def _cmd_final_vote_player(self,p,payload):
        if not payload.get("abstain") and (not isinstance(payload.get("picks"),list) or len(payload["picks"]) != 1):
            return CommandResult(False,"Choose exactly one chain.","INVALID_PICK")
        return super()._cmd_final_vote_player(p,payload)
    def project_for_player(self,player_id):
        out=super().project_for_player(player_id)
        if out["screen"]=="writePrompt":
            out.update(maxPromptLength=self.LIMIT,writeTitle=self.TITLES[self.relay_stage],writeHelp=self.HELP[self.relay_stage],
                writeContext=self._context(self._chain_index(player_id)),finalRound=False,
                relayStage=self.relay_stage)
        if self.phase==Phase.FINAL_VOTING:
            out["maxPicks"]=1
            out["ballotTitle"]="VOTE FOR THE FUNNIEST CHAIN" if self.mode_id=="context_collapse" else "CHOOSE THE TOP STORY"
            for option in out.get("options",[]):
                option["parts"]=self._entry_parts(self.final_entries[option["idx"]])
        return out
    def project_for_presentation(self):
        out=super().project_for_presentation()
        out.update(modeName=self.display_name,relayMode=True,relayStage=self.relay_stage)
        if self.phase in (Phase.FINAL_VOTING,Phase.FINAL_REVEAL):
            for item,entry in zip(out.get("finalEntries",[]),self.final_entries):
                item["parts"]=self._entry_parts(entry)
        if self.phase==Phase.PROMPT_WRITING:
            active={p.id for p in self.connected_players()} & set(self.relay_order)
            out.update(promptCount=len(active & self.relay_done),promptTotal=len(active),
                writeTitle=self.TITLES[self.relay_stage],writeHelp=self.HELP[self.relay_stage],isFinalRound=False)
        return out

class NewsGame(RelayGame):
    mode_id="quippy_news"
    display_name="Quippy News Network"
    description="Create absurd fictional headlines, eyewitness quotes and anchor sign-offs."
    TITLES=("WRITE A HEADLINE","EYEWITNESS REPORT","ANCHOR SIGN-OFF")
    HELP=("Invent an absurd fictional news headline.","Give a ridiculous eyewitness quote for this headline.","Finish the report with a news anchor's closing line.")
    FALLBACK=("Local toaster elected mayor of imaginary town","I saw the whole thing.","Back to you, studio.")
    BALLOT="Which fictional news report deserves the front page?"
    def _context(self,index):
        if self.relay_stage==2:
            return f"Headline: {self.chains[index][0]}\nEyewitness: {self.chains[index][1]}"
        return super()._context(index)
    def _format_chain(self,c):
        return f"Breaking news: {c[0]} | Eyewitness: {c[1]} | Anchor: {c[2]}"
