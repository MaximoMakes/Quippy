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
    STEPS = ["Secret clues", "Suspect ballot", "Final guess"]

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
        self.suspect_votes = {}
        self.prompt_text = f"Category: {self.category}. Write one subtle clue."
        self.stage_title = "Secret clues"
        self.vote_title = "Who is bluffing about knowing the word?"

    def _writers(self):
        writers = super()._writers()
        return [p for p in writers if p.id == self.impostor] if self.stage == 1 else writers

    def _answer_prompt(self, pid):
        if self.stage == 1:
            return f"Final guess — category: {self.category}.\nWhat was the secret word? One shot."
        if pid == self.impostor:
            return f"YOU ARE THE IMPOSTOR.\nCategory: {self.category}. Blend in with a vague clue. Do not reveal your role."
        return f"YOU KNOW THE WORD: {self.secret.upper()}\nWrite a subtle clue without revealing the word itself."

    def handle_player_command(self, pid, cmd_type, payload):
        if cmd_type == "answer" and self.phase == Phase.ANSWERING and self.stage == 0 and pid != self.impostor:
            word = _normalized(str(payload.get("text", "")))
            if _normalized(self.secret) in word:
                return CommandResult(False, "Don't include the secret word itself.", "SECRET_WORD")
        return super().handle_player_command(pid, cmd_type, payload)

    def _options(self, pid):
        if self.stage != 0:
            return []
        return [{"id": p, "text": clue, "label": self.players[p].name}
                for p, clue in self.clues.items() if p != pid]

    def _after_answers(self):
        if self.stage == 0:
            self.clues = {p: self.submissions.get(p, "[no clue]") for p in self.round_players}
            self.stage_title = "Suspect ballot"
            self._set_phase(Phase.VOTING, self.vote_ms)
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
            self.last_results.append({"id": p, "text": self.clues[p], "author": self.players[p].name,
                                      "votes": counts[p], "points": points, "isImpostor": p == self.impostor,
                                      "label": "IMPOSTOR" if p == self.impostor else "INSIDER"})
        self.last_results.sort(key=lambda e: (not e["isImpostor"], -e["votes"]))
        self.result_title = f"{self.players[self.impostor].name} was the impostor! Word: {self.secret}."
        display_guess = guess if guess and guess != "[no submission]" else "No guess"
        self.result_note = ("Caught by the room." if caught else "Escaped the vote.") + f" Final guess: {display_guess}. " + ("Correct!" if guessed else "Incorrect.")
        self._set_phase(Phase.REVEAL, self.reveal_ms)

    def _score_round(self):
        self.suspect_votes = dict(self.votes)
        self.stage = 1
        # All players now see the role reveal, but the secret isn't broadcast.
        self.stage_title = "Final guess"
        self.prompt_text = f"{self.players[self.impostor].name} was the impostor. One last chance to name the word! Category: {self.category}."
        self.submissions.clear()
        self._set_phase(Phase.ANSWERING, min(self.answer_ms, 25_000))

    def project_for_player(self, pid):
        out = super().project_for_player(pid)
        out["stageSteps"] = self.STEPS
        out["stageIndex"] = 2 if self.stage == 1 else int(self.phase == Phase.VOTING)
        if self.phase == Phase.ANSWERING and self.stage == 1 and pid != self.impostor:
            out["note"] = "The impostor is guessing. Keep the secret!"
        return out

    def project_for_presentation(self):
        out = super().project_for_presentation()
        out["stageSteps"] = self.STEPS
        out["stageIndex"] = 2 if self.stage == 1 else int(self.phase == Phase.VOTING)
        return out

    def _narration_lines(self):
        if self.phase == Phase.ANSWERING:
            return [self.prompt_text]
        if self.phase == Phase.VOTING:
            return [self.vote_title] + [f"{self.players[p].name} said: {clue}" for p, clue in self.clues.items()]
        return super()._narration_lines()


class ChainReactionGame(_BasePartyMode):
    mode_id = "chain_reaction"
    display_name = "Chain Reaction"
    description = "A four-person blind relay: build stories one beat at a time, then vote for the wildest complete chain."
    min_players = 4
    max_players = 8
    STEPS = ["Opening", "Escalation", "Twist", "Ending"]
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
        self._set_beat()

    def _chain_index(self, pid):
        return (self.round_players.index(pid) - self.stage) % len(self.round_players)

    def _set_beat(self):
        self.stage_title = self.STEPS[self.stage]
        self.prompt_text = f"Beat {self.stage + 1} of 4: {self.STEPS[self.stage]}. Each writer can see only the last line."
        self.vote_title = "Which complete story took the best unexpected turn?"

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
            self.prompt_text = "See the entire story for the first time."
            self.stage_title = "The final cut"
            self._set_phase(Phase.VOTING, self.vote_ms)

    def _options(self, pid):
        return [{"id": f"chain{i}", "text": f"Chain {i+1}", "parts": chain, "labels": ["Setup", *self.STEPS]}
                for i, chain in enumerate(getattr(self, "chains", [])) if self.round_players[i] != pid]

    def _score_round(self):
        self.last_results = []
        for i, opt in enumerate(self._options(None)):
            pid = self.round_players[i]
            count = sum(v == opt["id"] for v in self.votes.values())
            points = 150 * count
            self.players[pid].score += points
            self.players[pid].total_votes += count
            writers = [self.players[self.round_players[(i + stage) % len(self.round_players)]].name for stage in range(4)]
            self.last_results.append({**opt, "author": self.players[pid].name, "label": "Written by " + " → ".join(writers),
                                      "votes": count, "points": points})
        self.last_results.sort(key=lambda e: -e["votes"])
        top = self.last_results[0]["votes"]
        winners = [e["text"] for e in self.last_results if e["votes"] == top]
        self.result_title = " & ".join(winners) + " wins!" if top else "No votes this round."
        self.result_note = "Every chain was written by four different players. Starting writers receive 150 points per vote."
        self._set_phase(Phase.REVEAL, self.reveal_ms)

    def project_for_player(self, pid):
        out = super().project_for_player(pid)
        out["stageSteps"] = self.STEPS
        out["stageIndex"] = self.stage
        out["maxAnswerLength"] = 120
        return out

    def project_for_presentation(self):
        out = super().project_for_presentation()
        out["stageSteps"] = self.STEPS
        out["stageIndex"] = self.stage
        return out

    def _narration_lines(self):
        if self.phase == Phase.VOTING:
            return [self.vote_title] + [line for i, chain in enumerate(self.chains) for line in [f"Chain {i+1}.", *chain]]
        return super()._narration_lines()


ALL_NEW_MODES = [BluffBattleGame, TheImpostorGame, ChainReactionGame]
