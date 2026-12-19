from .session import Session, card, Counter, tally


class Court(Session):
    mode_id = "court_of_quippy"
    display_name = "The Court of Quippy"
    description = "Use one objection to force a five-word argument before a secret verdict."
    duration = "3–8 min"
    cases = [
        "Does a diagonal sandwich cut warrant compensation?",
        "Should a ghost pay rent?",
        "Can a duck own a boat?",
        "Is a hot dog a passport?",
        "Does an office plant deserve holiday pay?",
        "Can a pigeon reserve a bench?",
    ]

    def begin(self):
        self.rng.shuffle(self.ids)
        pairs = [(self.ids[i], self.ids[(i + 1) % len(self.ids)]) for i in range(0, len(self.ids), 2)]
        # Leave at least one juror per case. An odd player gets the next opening.
        width = max(1, len(self.ids) // 3)
        self.rounds = [list(enumerate(pairs))[i : i + width] for i in range(0, len(pairs), width)]
        self.history = []
        self.trial()

    def trial(self):
        self.docket = self.rounds.pop(0)
        self.counsel = {}
        self.record = {}
        self.scene("Opening arguments", " · ".join(self.cases[i] for i, _ in self.docket), 30)
        for i, pair in self.docket:
            for j, p in enumerate(pair):
                side = ("For", "Against")[j]
                self.counsel[p] = (i, pair[1 - j], side)
                self.ask(p, side, self.cases[i], ["Submit argument"], text=True)

    def handle_player_command(self, p, cmd, data):
        if (
            cmd == "action"
            and self.stage_title == "Five words"
            and len(str(data.get("text", "")).split()) != 5
        ):
            from ..types import CommandResult

            return CommandResult(False, "Exactly five words, please.", "INVALID_TEXT")
        return super().handle_player_command(p, cmd, data)

    def jury(self):
        self.scene(
            "Jury",
            "Consider the arguments for your case.",
            20,
            [
                card(self.cases[i], " · ".join(c["title"] + " — " + c["text"] for c in self.record[i]))
                for i, _ in self.docket
            ],
        )
        self.panels = {}
        jurors = [p for p in self.ids if p not in self.counsel]
        for j, p in enumerate(jurors):
            i = self.docket[j % len(self.docket)][0]
            self.panels[p] = i
            self.ask(p, "One anonymous verdict", self.cases[i], ["For", "Against"], rows=self.record[i])

    def finish_stage(self):
        if self.stage_title == "Opening arguments":
            exhibit = self.audience_pick()
            for i, pair in self.docket:
                self.record[i] = [
                    card(side, self.submissions.get(p, "No argument"))
                    for p, side in zip(pair, ("For", "Against"))
                ]
                self.record[i].append(card("Exhibit A", exhibit))
            self.scene("Objection", "Demand a five-word restatement.", 12, [card("Exhibit A", exhibit)])
            for p, (i, _, _) in self.counsel.items():
                self.ask(p, "Object once", self.cases[i], ["Object", "Allow"], rows=self.record[i])
        elif self.stage_title == "Objection":
            objectors = [p for p, x in self.locked.items() if x == "Object"]
            if not objectors:
                return self.jury()
            self.scene("Five words", "Only five words will be admitted.", 18)
            for p in objectors:
                i, other, _ = self.counsel[p]
                self.ask(
                    other,
                    "Restate",
                    "Use exactly five words.",
                    ["Restate"],
                    text=True,
                    rows=self.record[i],
                )
        elif self.stage_title == "Five words":
            for p, x in self.submissions.items():
                i, _, side = self.counsel[p]
                self.record[i].append(card(side + " · restated", x))
            self.jury()
        elif self.stage_title == "Jury":
            for i, _ in self.docket:
                votes = Counter(x for p, x in self.locked.items() if self.panels[p] == i)
                verdict = (
                    "Hung jury" if votes["For"] == votes["Against"] else votes.most_common(1)[0][0]
                )
                self.history.append(card(self.cases[i], verdict + " · " + tally(votes.elements())))
            self.scene(
                "Verdicts",
                "Sentence: one month of community sandwich service.",
                7,
                self.history[-len(self.docket) :],
            )
        elif self.rounds:
            self.trial()
        else:
            self.done("Court adjourned", "The gavel needs a holiday.", self.history)


class Defendant(Session):
    mode_id = "the_defendant"
    display_name = "The Defendant"
    description = "Test a single account against exhibits and compare two anonymous ballots."

    def begin(self):
        self.rng.shuffle(self.ids)
        self.advocates = self.ids[:2]
        self.jury = self.ids[2:]
        self.scene("The missing crown", "Did the defendant steal the parade crown?", 40)
        self.ask(
            self.ids[0],
            "Defendant · defend yourself",
            "You put the crown in a bakery van on the mayor’s orders. Explain why.",
            ["Testify"],
            text=True,
        )
        self.ask(
            self.ids[1],
            "Prosecution",
            "CCTV shows the defendant loading the crown into a van.",
            ["Accuse"],
            text=True,
        )

    def ballot(self, title):
        self.scene(title, "Vote anonymously.", 18, self.record)
        for p in self.jury:
            self.ask(p, title, "Did they steal it?", ["Guilty", "Not guilty"])

    def finish_stage(self):
        if self.stage == 1:
            self.record = [
                card(role, self.submissions.get(p, "No statement"))
                for p, role in zip(self.advocates, ["Defence", "Prosecution"])
            ]
            self.ballot("Initial lean")
        elif self.stage == 2:
            self.initial = tally(self.locked.values())
            self.scene("Discovery", "Select one lead.", 18, self.record)
            self.evidence = {
                "Witness": "The baker says the mayor booked a delivery.",
                "Inspect video": "The van had a hired driver.",
                "Clarify order": "The mayor’s order mentions a crown cake.",
            }
            for p in self.jury:
                self.ask(p, "Request evidence", "Most requested lead opens.", self.evidence)
        elif self.stage == 3:
            key = Counter(self.locked.values()).most_common(1)
            self.record.append(card("Exhibit", self.evidence[key[0][0] if key else "Witness"]))
            self.scene("Challenge", "Each side may cite one contradiction.", 25, self.record)
            for p in self.advocates:
                self.ask(
                    p, "Challenge a statement", "Quote the disputed detail.", ["Challenge"], text=True
                )
        elif self.stage == 4:
            self.record.extend(card("Challenge", x) for x in self.submissions.values())
            self.ballot("Final verdict")
        else:
            self.done(
                "Verdict",
                "The mayor ordered a crown cake. The defendant sent the actual crown by mistake.",
                [card("Initial lean", self.initial), card("Final verdict", tally(self.locked.values()))]
                + self.record,
            )


class Chain(Session):
    max_players = 8
    mode_id = "chain_reaction"
    display_name = "Chain Reaction"
    description = "Write one consequence at a time, then reconstruct the first mistake."

    def begin(self):
        self.rng.shuffle(self.ids)
        self.chain = [
            self.rng.choice(
                [
                    "The office coffee machine ran dry.",
                    "A librarian cancelled Tuesday.",
                    "A bus driver adopted a duck.",
                ]
            )
        ]
        self.turn = 0
        self.link()

    def link(self):
        self.tag = self.rng.choice(
            ["sudden fame", "an unexpected profit", "a national holiday", "a minor flood"]
        )
        self.scene("Link " + str(self.turn + 1), "Only the next writer can see the last event.", 22)
        self.ask(
            self.ids[self.turn],
            "Because of this…",
            self.chain[-1] + " Cause " + self.tag + ".",
            ["Add consequence"],
            text=True,
        )

    def finish_stage(self):
        if self.turn < len(self.ids):
            self.chain.append(
                "So "
                + self.submissions.get(self.ids[self.turn], "the incident led to " + self.tag + ".")
            )
            self.turn += 1
            if self.turn < len(self.ids):
                return self.link()
            self.scene("Work backwards", self.chain[-1], 22)
            for p in self.ids[1:]:
                self.ask(p, "What started this?", self.chain[-1], ["Guess"], text=True)
        elif self.stage_title == "Work backwards":
            self.guesses = [card("Guess", v) for v in self.submissions.values()]
            self.cursor = 0
            self.play()
        elif self.stage_title.startswith("Domino"):
            self.cursor += 1
            if self.cursor < len(self.chain):
                return self.play()
            self.scene("Turning point", "Which decision changed everything?", 20)
            self.everyone("Choose a link", "Vote for a cause.", self.chain[1:])
        else:
            top = Counter(self.locked.values()).most_common(1)
            self.done(
                "It all went wrong",
                top[0][0] if top else self.chain[-1],
                [card(str(i), x) for i, x in enumerate(self.chain)] + self.guesses,
            )

    def play(self):
        self.scene(
            "Domino " + str(self.cursor),
            self.chain[self.cursor],
            max(4, len(self.chain[self.cursor]) // 14),
            self.guesses if self.cursor == 0 else [],
        )
