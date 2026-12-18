"""Three original social games built on the authoritative party-room lifecycle."""
from __future__ import annotations

import re

from .modes_extra import _BasePartyMode
from .types import CommandResult, Phase


def _normalized(value):
    return re.sub(r"[^\w]", "", value.casefold())


class BluffBattleGame(_BasePartyMode):
    mode_id = "bluff_battle"
    display_name = "Bluff Battle"
    description = "Plant a counterfeit answer, spot the real fact, and earn points for fooling other players."
    max_players = 16
    QUESTIONS = (
        ("How many hearts does an octopus have?", "Three", ("3",)),
        ("What is the chemical symbol for gold?", "Au", ()),
        ("Which planet has the hottest average surface temperature?", "Venus", ()),
        ("What is the capital of Australia?", "Canberra", ()),
        ("What is the smallest prime number?", "Two", ("2",)),
        ("What gas makes up most of Earth's atmosphere?", "Nitrogen", ("n2",)),
        ("Which planet has the shortest day?", "Jupiter", ()),
        ("What is the largest organ of the human body?", "Skin", ("the skin",)),
        ("How many dots appear on all six faces of a standard die?", "Twenty-one", ("21", "twenty one")),
        ("What is the chemical symbol for tungsten?", "W", ()),
        ("How many sides does a dodecagon have?", "Twelve", ("12",)),
        ("Which continent has the largest desert on Earth?", "Antarctica", ()),
        ("What is a group of crows traditionally called?", "A murder", ("murder",)),
        ("How many keys does a standard full-size piano have?", "Eighty-eight", ("88", "eighty eight")),
        ("What is the Roman numeral for 500?", "D", ()),
        ("Which letter does not occur in the names of any US states?", "Q", ()),
        ("What is the collective term for the bones in your wrist?", "Carpals", ("carpal bones",)),
        ("In a standard deck of cards, how many cards are red?", "Twenty-six", ("26", "twenty six")),
        ("Which SI unit measures electrical resistance?", "Ohm", ("ohms",)),
        ("Which animal is on the Canadian five-cent coin?", "Beaver", ("a beaver", "the beaver")),
        ("Which letter represents potassium on the periodic table?", "K", ()),
    )

    def _setup_round_prompt(self):
        if self.round_num == 1 or not getattr(self, "_questions", []):
            self._questions = list(self.QUESTIONS)
            self.rng.shuffle(self._questions)
        self.prompt_text, self.truth, aliases = self._questions.pop()
        self.truth_keys = {_normalized(x) for x in (self.truth, *aliases)}
        self.entries = []
        self.known = set()
        self.stage_title = "Counterfeit the fact"
        self.vote_title = "Which answer is genuinely correct?"

    def _answer_prompt(self, pid):
        return self.prompt_text + "\nInvent a convincing wrong answer. If you know the actual fact, enter it to lock in your truth points."

    def _after_answers(self):
        grouped = {}
        for pid, text in self.submissions.items():
            if text == "[no submission]":
                continue
            key = _normalized(text)
            if key in self.truth_keys:
                self.known.add(pid)
                continue
            if key:
                item = grouped.setdefault(key, {"text": text, "authors": []})
                item["authors"].append(pid)
        self.entries = [{"text": self.truth, "authors": [], "truth": True}, *grouped.values()]
        self.rng.shuffle(self.entries)
        for i, item in enumerate(self.entries):
            item["id"] = f"b{i}"
        for pid in self.known:
            self.votes[pid] = next(e["id"] for e in self.entries if e.get("truth"))
        self.stage_title = "Spot the genuine fact"
        self._set_phase(Phase.VOTING, self.vote_ms)

    def _options(self, pid):
        return [{"id": e["id"], "text": e["text"]} for e in self.entries if pid not in e["authors"]] if getattr(self, "entries", None) else []

    def _score_round(self):
        self.last_results = []
        for e in self.entries:
            count = sum(v == e["id"] for v in self.votes.values())
            truth = e.get("truth", False)
            authors = e["authors"]
            pts = 200 * count if truth else 100 * count // max(1, len(authors))
            if truth:
                for pid, vote in self.votes.items():
                    if vote == e["id"]:
                        self.players[pid].score += 200
            else:
                for pid in authors:
                    self.players[pid].score += pts
                    self.players[pid].total_votes += count
            self.last_results.append({"id": e["id"], "text": e["text"], "author": "The real answer" if truth else " & ".join(self.players[p].name for p in authors),
                                      "votes": count, "points": 200 if truth else pts, "isTruth": truth,
                                      "label": "REAL FACT · 200 per correct player" if truth else f"BLUFF · {pts} per author"})
        self.last_results.sort(key=lambda e: (not e["isTruth"], -e["votes"]))
        self.result_title = f"The real answer was: {self.truth}"
        self.result_note = "200 points for finding the truth. Each successful bluff earns 100 points, shared by matching authors."
        self._set_phase(Phase.REVEAL, self.reveal_ms)

    def _narration_lines(self):
        if self.phase == Phase.ANSWERING:
            return ["Counterfeit the fact. " + self.prompt_text]
        if self.phase == Phase.REVEAL:
            return [self.result_title] + [f"{r['author']} fooled {r['votes']} players with {r['text']}." for r in self.last_results if not r["isTruth"] and r["votes"]][:8]
        return super()._narration_lines()


class TheImpostorGame(_BasePartyMode):
    mode_id = "the_impostor"
    display_name = "The Impostor"
    description = "One player knows only the category. Exchange clues, expose the impostor, and survive their final guess."
    max_players = 16
    WORDS = (
        ("Places", "Airport"), ("Places", "Library"), ("Places", "Aquarium"),
        ("Things", "Toaster"), ("Things", "Umbrella"), ("Things", "Elevator"),
        ("Food", "Popcorn"), ("Food", "Pancakes"), ("Food", "Spaghetti"),
        ("Activities", "Bowling"), ("Activities", "Camping"), ("Activities", "Karaoke"),
        ("Animals", "Penguin"), ("Animals", "Octopus"), ("Animals", "Giraffe"),
        ("Things", "Microscope"), ("Places", "Laundromat"), ("Activities", "Skiing"),
    )
    STEPS = ["Secret clues", "Second clue", "Suspect ballot", "Final guess"]

    def _setup_round_prompt(self):
        if self.round_num == 1 or not getattr(self, "_words", []):
            self._words = list(self.WORDS)
            self.rng.shuffle(self._words)
            self._impostors = []
        candidates = [p for p in self.round_players if p not in self._impostors]
        if not candidates:
            self._impostors = []
            candidates = self.round_players
        self.impostor = self.rng.choice(candidates)
        self._impostors.append(self.impostor)
        self.category, self.secret = self._words.pop()
        self.clues = {}
        self.second_clues = {}
        self.suspect_votes = {}
        self.prompt_text = f"Category: {self.category}. Write one subtle clue."
        self.stage_title = "Secret clues"
        self.vote_title = "Who is bluffing about knowing the word?"

    def _writers(self):
        writers = super()._writers()
        return [p for p in writers if p.id == self.impostor] if self.stage == 2 else writers

    def _answer_prompt(self, pid):
        if self.stage == 2:
            recap=" | ".join(f"{self.players[p].name}: {self.clues[p]} / {self.second_clues[p]}" for p in self.clues)
            return f"Final guess — category: {self.category}.\nClues: {recap}\nWhat was the secret word? One shot."
        if self.stage == 1:
            recap=" | ".join(f"{self.players[p].name}: {c}" for p,c in self.clues.items())
            role="YOU ARE THE IMPOSTOR" if pid==self.impostor else f"SECRET WORD: {self.secret.upper()}"
            return f"{role}\nFirst clues: {recap}\nWrite one NEW clue describing how someone might encounter the word. Do not repeat a clue."
        if pid == self.impostor:
            return f"YOU ARE THE IMPOSTOR.\nCategory: {self.category}. Blend in with a vague clue. Do not reveal your role."
        return f"YOU KNOW THE WORD: {self.secret.upper()}\nWrite a subtle clue without revealing the word itself."

    def handle_player_command(self, pid, cmd_type, payload):
        if cmd_type == "answer" and self.phase == Phase.ANSWERING and self.stage in (0,1) and pid != self.impostor:
            word = _normalized(str(payload.get("text", "")))
            if _normalized(self.secret) in word:
                return CommandResult(False, "Don't include the secret word itself.", "SECRET_WORD")
        if cmd_type=="answer" and self.phase==Phase.ANSWERING and self.stage==1 and _normalized(str(payload.get("text",""))) in {_normalized(c) for c in self.clues.values()}:
            return CommandResult(False,"Give a different clue.","REPEATED_CLUE")
        return super().handle_player_command(pid, cmd_type, payload)

    def _options(self, pid):
        if self.stage != 1:
            return []
        return [{"id": p, "text": clue+" / "+self.second_clues.get(p,"[no clue]"), "label": self.players[p].name}
                for p, clue in self.clues.items() if p != pid]

    def _after_answers(self):
        if self.stage == 0:
            self.clues = {p: self.submissions.get(p, "[no clue]") for p in self.round_players}
            self.stage = 1
            self.stage_title = "Second clue"
            self.prompt_text = "Now that you have seen the first clues, give a NEW clue about where or how you might encounter the word."
            self.submissions.clear()
            self._set_phase(Phase.ANSWERING, min(self.answer_ms,35_000))
            return
        if self.stage == 1:
            self.second_clues = {p:self.submissions.get(p,"[no clue]") for p in self.round_players}
            self.stage_title = "Suspect ballot"
            self._set_phase(Phase.VOTING,self.vote_ms)
            return
        guess = self.submissions.get(self.impostor, "")
        guessed = _normalized(guess) == _normalized(self.secret)
        counts = {p: sum(v == p for v in self.suspect_votes.values()) for p in self.round_players}
        highest = max(counts.values(), default=0)
        caught = highest > 0 and counts[self.impostor] == highest and sum(n == highest for n in counts.values()) == 1
        self.last_results = []
        for p in self.round_players:
            if p == self.impostor:
                points = (0 if caught else 250) + (200 if guessed else 0)
            else:
                points = 150 if self.suspect_votes.get(p) == self.impostor else 0
            self.players[p].score += points
            self.last_results.append({"id": p, "text": self.clues[p]+" / "+self.second_clues.get(p,"[no clue]"), "author": self.players[p].name,
                                      "votes": counts[p], "points": points, "isImpostor": p == self.impostor,
                                      "label": "IMPOSTOR" if p == self.impostor else "INSIDER"})
        self.last_results.sort(key=lambda e: (not e["isImpostor"], -e["votes"]))
        self.result_title = f"{self.players[self.impostor].name} was the impostor! Word: {self.secret}."
        display_guess = guess if guess and guess != "[no submission]" else "No guess"
        self.result_note = ("Caught by the room." if caught else "Escaped the vote.") + f" Final guess: {display_guess}. " + ("Correct!" if guessed else "Incorrect.")
        self._set_phase(Phase.REVEAL, self.reveal_ms)

    def _score_round(self):
        self.suspect_votes = dict(self.votes)
        self.stage = 2
        # All players now see the role reveal, but the secret isn't broadcast.
        self.stage_title = "Final guess"
        self.prompt_text = f"{self.players[self.impostor].name} was the impostor. One last chance to name the word! Category: {self.category}."
        self.submissions.clear()
        self._set_phase(Phase.ANSWERING, min(self.answer_ms, 25_000))

    def project_for_player(self, pid):
        out = super().project_for_player(pid)
        out["stageSteps"] = self.STEPS
        out["stageIndex"] = 3 if self.stage == 2 else 2 if self.phase == Phase.VOTING else self.stage
        if self.phase == Phase.ANSWERING and self.stage == 2 and pid != self.impostor:
            out["note"] = "The impostor is guessing. Keep the secret!"
        return out

    def project_for_presentation(self):
        out = super().project_for_presentation()
        out["stageSteps"] = self.STEPS
        out["stageIndex"] = 3 if self.stage == 2 else 2 if self.phase == Phase.VOTING else self.stage
        return out

    def _narration_lines(self):
        if self.phase == Phase.ANSWERING:
            return [self.prompt_text]
        if self.phase == Phase.VOTING:
            return [self.vote_title] + [f"{self.players[p].name} said: {clue}, then {self.second_clues.get(p,'[no clue]')}" for p, clue in self.clues.items()]
        return super()._narration_lines()


class ChainReactionGame(_BasePartyMode):
    mode_id = "chain_reaction"
    display_name = "Chain Reaction"
    description = "A four-person blind relay: write stories one beat at a time, then identify which opening led to your mystery ending."
    min_players = 4
    max_players = 8
    STEPS = ["Opening", "Escalation", "Twist", "Ending", "Reconstruct"]
    SEEDS = (
        "The elevator opens onto a beach.", "The mayor holds a press conference in a tiny hat.",
        "A package arrives with your name and tomorrow's date.", "The vending machine offers impossible items.",
        "A wedding guest brings a suspiciously large briefcase.", "A school assembly is interrupted by a talking pigeon.",
        "The restaurant menu includes an unexplained button.", "The museum's newest exhibit has gone missing.",
        "Your first day at a very unusual job begins.", "Someone replaces the town clock with a karaoke machine.",
        "A bus driver announces a completely unexpected destination.", "An astronaut finds a note taped to the airlock.",
    )
    INSTRUCTIONS = ("Write the first event after this opening.", "Make the previous development escalate.",
                    "Add a completely unexpected twist.", "Deliver a memorable ending.")

    def _setup_round_prompt(self):
        seeds = self.rng.sample(self.SEEDS, len(self.round_players))
        self.chains = [[seed] for seed in seeds]
        self.puzzles = {}
        self._set_beat()

    def _chain_index(self, pid):
        return (self.round_players.index(pid) - self.stage) % len(self.round_players)

    def _set_beat(self):
        self.stage_title = self.STEPS[self.stage]
        self.prompt_text = f"Beat {self.stage + 1} of 4: {self.STEPS[self.stage]}. Each writer can see only the last line."
        self.vote_title = "Which opening led to your mystery ending?"

    def _answer_prompt(self, pid):
        return f"Previous line: {self.chains[self._chain_index(pid)][-1]}\n{self.INSTRUCTIONS[self.stage]}"

    def _after_answers(self):
        for pid in self.round_players:
            self.chains[self._chain_index(pid)].append(self.submissions.get(pid, "[beat missing]")[:120])
        if self.stage < 3:
            self.stage += 1
            self.submissions.clear()
            self._set_beat()
            self._set_phase(Phase.ANSWERING, self.answer_ms)
        else:
            self.stage = 4
            # Each player gets a chain whose opening they never saw. Offset two is
            # the chain where they contributed the twist, not its opening or ending.
            n = len(self.round_players)
            for i,pid in enumerate(self.round_players):
                target=(i-2)%n
                choices=[j for j in range(n) if j!=i]
                self.rng.shuffle(choices)
                self.puzzles[pid]=(target,choices)
            self.prompt_text = "You have a mystery ending. Trace it back to the original opening."
            self.stage_title = "Reconstruct"
            self._set_phase(Phase.VOTING, self.vote_ms)

    def _options(self,pid):
        if not self.puzzles:
            return []
        if pid is None:
            # The shared screen shows endings only; never show their matched openings before the reveal.
            return [{"id":f"ending{i}","text":chain[-1],"label":f"Mystery ending {i+1}"} for i,chain in enumerate(self.chains)]
        _,choices=self.puzzles.get(pid,(None,[]))
        return [{"id":f"chain{i}","text":self.chains[i][0]} for i in choices]

    def _score_round(self):
        self.last_results = []
        correct = {pid for pid,(target,_) in self.puzzles.items() if self.votes.get(pid)==f"chain{target}"}
        for i,chain in enumerate(self.chains):
            solver=self.round_players[(i+2)%len(self.round_players)]
            matched=solver in correct
            points=200 if matched else 0
            self.players[solver].score += points
            writers = [self.players[self.round_players[(i + stage) % len(self.round_players)]].name for stage in range(4)]
            self.last_results.append({"id":f"chain{i}","text":f"Chain {i+1}","parts":chain,"labels":["Setup",*self.STEPS[:4]],
                                      "author":self.players[solver].name,"label":("SOLVED" if matched else "UNSOLVED")+" · "+" → ".join(writers),
                                      "votes":int(matched),"points":points})
        self.result_title=f"{len(correct)} of {len(self.chains)} stories reconstructed!"
        self.result_note="200 points for matching your mystery ending to its original opening. Here are the complete four-writer stories."
        self._set_phase(Phase.REVEAL, self.reveal_ms)

    def project_for_player(self, pid):
        out = super().project_for_player(pid)
        out["stageSteps"] = self.STEPS
        out["stageIndex"] = self.stage
        out["maxAnswerLength"] = 120
        if out["screen"]=="modeVote":
            index,_=self.puzzles[pid]
            out["evidence"]=[{"label":"Mystery ending","text":self.chains[index][-1]}]
        return out

    def project_for_presentation(self):
        out = super().project_for_presentation()
        out["stageSteps"] = self.STEPS
        out["stageIndex"] = self.stage
        return out

    def _narration_lines(self):
        if self.phase == Phase.VOTING:
            return [self.vote_title, "Choose the original opening that matches your assigned ending."]
        if self.phase == Phase.REVEAL:
            return [self.result_title] + [line for i,chain in enumerate(self.chains) for line in [f"Chain {i+1}.",*chain]]
        return super()._narration_lines()


ALL_NEW_MODES = [BluffBattleGame, TheImpostorGame, ChainReactionGame]
