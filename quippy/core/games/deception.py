from .session import Session, Counter, tally, card


class Context(Session):
    mode_id = "context_collapse"
    display_name = "Context Collapse"
    description = "Invent the missing question, then find the real conversation."
    cases = [
        (
            "I put it in the oven and everyone started screaming.",
            "Where did you leave the birthday cake?",
            "It was an ice cream cake.",
        ),
        (
            "She has been circling the airport since Tuesday.",
            "Has the lost pigeon returned?",
            "The rescue club wants its mascot back.",
        ),
        (
            "Only if the mayor agrees to wear the helmet.",
            "Can we test the new bike lane?",
            "The ceremonial bicycle is ten feet tall.",
        ),
    ]
    bluff = False

    def begin(self):
        self.rng.shuffle(self.ids)
        self.turn = 0
        self.round_start()

    def round_start(self):
        self.prompt, self.truth, self.reason = self.cases[self.turn]
        self.scene("Missing entry", self.prompt, 25)
        self.everyone(
            "Write a plausible answer" if self.bluff else "Invent a question",
            self.prompt,
            ["Submit"],
            text=True,
        )
        self.owners = {}
        self.flags = {}
        self.defences = {}

    def ballot(self):
        self.scene(
            "Secret ballot", self.prompt, 22, [card(x, self.defences.get(x, "")) for x in self.entries]
        )
        for p in self.ids:
            if p not in self.owners[self.truth]:
                self.ask(
                    p,
                    "Find the genuine entry",
                    "Your own entries are excluded.",
                    [x for x in self.entries if p not in self.owners[x]],
                )

    def finish_stage(self):
        if self.stage_title == "Missing entry":
            unique = {self.truth.casefold(): self.truth}
            self.owners = {self.truth: []}
            for p, x in self.submissions.items():
                key = unique.setdefault(x.casefold(), x)
                self.owners.setdefault(key, []).append(p)
            self.entries = list(unique.values())
            self.rng.shuffle(self.entries)
            if not self.bluff or len(self.entries) < 2:
                return self.ballot()
            self.scene("Suspicion", self.prompt, 15, [card(x, "") for x in self.entries])
            for p in self.ids:
                self.ask(
                    p,
                    "Flag one entry",
                    "Who needs to explain?",
                    [x for x in self.entries if p not in self.owners[x]],
                )
        elif self.stage_title == "Suspicion":
            self.flags = self.locked.copy()
            counts = Counter(self.flags.values())
            self.spot = sorted(self.entries, key=lambda x: -counts[x])[:2]
            self.scene(
                "Defend the answer",
                "Everyone writes a possible explanation.",
                22,
                [card(x, "Why would that be true?") for x in self.spot],
            )
            for i, p in enumerate(self.ids):
                entry = next((x for x in self.spot if p in self.owners[x]), self.spot[i % 2])
                self.ask(p, "Why is this plausible?", entry, ["Send defence"], text=True)
        elif self.stage_title == "Defend the answer":
            for x in self.spot:
                line = (
                    self.reason
                    if x == self.truth
                    else next(
                        (self.submissions[p] for p in self.owners[x] if p in self.submissions),
                        "The original records give very little detail.",
                    )
                )
                self.defences[x] = line[:100]
            self.scene(
                "Challenge or endorse",
                "Review the explanations.",
                12,
                [card(x, self.defences[x]) for x in self.spot],
            )
            self.everyone(
                "Before the ballot",
                "Double down to risk one extra point.",
                ["Challenge", "Endorse", "Double down"],
            )
        elif self.stage_title == "Challenge or endorse":
            self.wagers = self.locked.copy()
            self.lean = tally(self.wagers.values())
            self.ballot()
            self.rows.append(card("Audience reaction", self.lean))
        elif self.stage_title == "Secret ballot":
            counts = Counter(self.locked.values())
            for p, x in self.locked.items():
                bonus = int(self.bluff and getattr(self, "wagers", {}).get(p) == "Double down")
                self.points[p] += 2 + bonus if x == self.truth else -bonus
                if x != self.truth:
                    self.points.update(self.owners[x])
            self.points.update(self.owners[self.truth])
            changed = sum(self.flags.get(p) == x for p, x in self.locked.items())
            recap = f" · {changed} voted for an entry they flagged" if self.bluff else ""
            self.scene(
                "Original entry",
                self.truth + " · " + self.prompt + " · " + self.reason + recap,
                9,
                [
                    card(
                        x,
                        ", ".join(self.name(p) for p in self.owners[x]) or "House",
                        f"{counts[x]} votes",
                    )
                    for x in self.entries
                ],
            )
        else:
            self.turn += 1
            if self.turn < len(self.cases):
                self.round_start()
            else:
                self.done(
                    "Final cut",
                    "Two points for finding the truth and one for each player fooled.",
                    self.rows,
                )


class Bluff(Context):
    mode_id = "bluff_battle"
    display_name = "Bluff Battle"
    description = "Write a counterfeit entry and defend it under questioning."
    bluff = True
    cases = [
        (
            "What does a pluviometer measure?",
            "Rainfall",
            "A calibrated container collects precipitation over a fixed period.",
        ),
        (
            "What is a group of flamingos called?",
            "A flamboyance",
            "The name reflects the bright colours and displays of the birds.",
        ),
        (
            "What is a biblioklept?",
            "A book thief",
            "Greek roots combine a book with the act of stealing.",
        ),
    ]


class Claims(Session):
    mode_id = "certified_liar"
    display_name = "Certified Liar"
    description = "Buy a clue, inspect group confidence and revise one wager."
    claims = [
        (
            "Venus takes longer to turn once on its axis than to orbit the Sun.",
            "True",
            "Its orbit takes about 225 Earth days.",
            "One rotation takes about 243 Earth days.",
            "https://science.nasa.gov/venus/facts/",
        ),
        (
            "Mars has just one moon.",
            "False",
            "One is called Phobos.",
            "Mars has two moons, Phobos and Deimos.",
            "https://science.nasa.gov/mars/facts/",
        ),
        (
            "Mercury is the hottest planet on average.",
            "False",
            "A thick atmosphere can trap heat.",
            "Venus has the highest average surface temperature.",
            "https://science.nasa.gov/venus/facts/",
        ),
    ]

    def begin(self):
        self.turn = 0
        self.chips = dict.fromkeys(self.ids, 10)
        self.streak = Counter()
        self.start_claim()

    def start_claim(self):
        self.claim, self.correct, self.clue, self.explanation, self.source = self.claims[self.turn]
        self.scene("True?", self.claim, 15)
        self.everyone("Investigate", self.claim, ["Buy clue · 1", "Keep chips"])

    def stake(self, title, rows=()):
        self.scene(title, self.claim, 18, rows)
        for p in self.ids:
            self.ask(
                p,
                f"{self.chips[p]} chips",
                self.claim + (" · " + self.clue if p in self.informed else ""),
                ["Walk"]
                + [f"{x} {n}" for x in ("True", "False") for n in (1, 2) if n <= self.chips[p]],
            )

    def finish_stage(self):
        if self.stage_title == "True?":
            self.informed = {p for p, x in self.locked.items() if x.startswith("Buy") and self.chips[p]}
            for p in self.informed:
                self.chips[p] -= 1
            self.stake("Commit")
        elif self.stage_title == "Commit":
            self.initial = self.locked.copy()
            self.stake("Final adjustment", [card("Room confidence", tally(self.initial.values()))])
        elif self.stage_title == "Final adjustment":
            final = {**self.initial, **self.locked}
            for p, x in final.items():
                if x == "Walk":
                    continue
                right = x.startswith(self.correct)
                self.streak[p] = self.streak[p] + 1 if right else 0
                self.chips[p] += int(x[-1]) * (1 if right else -1) + int(self.streak[p] >= 2)
            changed = sum(self.initial.get(p) != x for p, x in final.items())
            self.scene(
                self.correct,
                self.explanation,
                12,
                [card("Source", self.source), card("Adjustments", str(changed))],
            )
        else:
            self.turn += 1
            if self.turn < len(self.claims):
                self.start_claim()
            else:
                self.points.update(self.chips)
                self.done("Final chips", "Streak bonus capped at one chip.", self.rows)
