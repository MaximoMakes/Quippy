from .session import Session, card, tally, Counter


class Alibi(Session):
    mode_id = "the_impostor"
    display_name = "The Impostor"
    min_players = 4
    description = "Commit to a location and a witness before the building logs open."
    duration = "5–9 min"
    rooms = ["Gallery", "Kitchen", "Office"]

    def begin(self):
        self.rng.shuffle(self.ids)
        self.spy = self.rng.choice(self.ids)
        crew = [p for p in self.ids if p != self.spy]
        self.detective = crew[0] if len(self.ids) >= 6 else None
        self.witness = crew[1] if len(self.ids) >= 7 else None
        self.notebooks = {}
        self.location = {p: self.rooms[(i // 2) % 3] for i, p in enumerate(self.ids)}
        if len(self.ids) % 2:
            self.location[self.ids[-1]] = self.location[self.ids[-2]]
        self.scene("The microwave portrait", "Where were you when the mayor’s portrait vanished?", 30)
        for p in self.ids:
            place = self.location[p]
            peers = [self.name(q) for q in self.ids if q != p and self.location[q] == place]
            clue = (
                "Impostor · You switched the frame. Invent an alibi."
                if p == self.spy
                else f"Check the {place} lights. Seen there: " + ", ".join(peers)
            )
            if p == self.detective:
                clue += " · Detective: your cross-check verifies one location privately."
            if p == self.witness:
                seen = self.rotate(p)
                clue += f" · Witness: {self.name(seen)} was in the {self.location[seen]}."
            self.notebooks[p] = clue
            self.ask(p, "10:15 · Your notebook", clue, self.rooms)

    def private(self, p):
        out = super().private(p)
        if self.stage > 1 and p in self.notebooks:
            out["cards"] = [card("Your notebook", self.notebooks[p])] + out["cards"]
        return out

    def finish_stage(self):
        if self.stage == 1:
            self.claims = self.locked.copy()
            self.scene("Encounter", "Who else was there?", 18)
            for p in self.ids:
                self.ask(
                    p,
                    self.claims.get(p, "No location"),
                    "Commit before the logs open.",
                    [self.name(q) for q in self.ids if q != p],
                )
        elif self.stage == 2:
            self.encounters = self.locked.copy()
            self.statements = [
                card(self.name(p), self.claims.get(p, "?") + " with " + self.encounters.get(p, "?"))
                for p in self.ids
            ]
            self.statements.append(card("Door counters", tally(self.location.values())))
            self.scene("Cross-check", "Ask one person to verify an encounter.", 18, self.statements)
            for p in self.ids:
                self.ask(
                    p,
                    "Question a witness",
                    "Who should confirm seeing you?",
                    [self.name(q) for q in self.ids if q != p],
                )
        elif self.stage == 3:
            self.requests = self.locked.copy()
            if self.detective in self.requests:
                target = next(p for p in self.ids if self.name(p) == self.requests[self.detective])
                self.notebooks[
                    self.detective
                ] += f" · Verified {self.name(target)} at {self.location[target]}."
            self.scene("Witness replies", "Answer the requests in your notebook.", 20, self.statements)
            for p in self.ids:
                names = [self.name(q) for q, x in self.requests.items() if x == self.name(p)]
                if names:
                    self.ask(
                        p, "Did you see them?", ", ".join(names), ["All", "Some", "None", "Unsure"]
                    )
        elif self.stage == 4:
            self.statements.extend(
                card(
                    self.name(p)
                    + " saw "
                    + ", ".join(self.name(q) for q, x in self.requests.items() if x == self.name(p)),
                    reply,
                )
                for p, reply in self.locked.items()
            )
            self.scene("Secret accusation", "Who switched the portrait?", 20, self.statements)
            for p in self.ids:
                self.ask(p, "Accuse", "Lock privately.", [self.name(q) for q in self.ids if q != p])
        elif self.stage == 5:
            self.votes_cast = Counter(self.locked.values())
            for p in self.ids:
                other = next((q for q in self.ids if self.name(q) == self.encounters.get(p)), None)
                if other and self.claims.get(p) != self.claims.get(other):
                    self.statements.append(
                        card("Conflicting locations", self.name(p) + " and " + self.name(other))
                    )
            self.scene("Last word", "The impostor can explain a discrepancy.", 18, self.statements)
            self.ask(self.spy, "Explain yourself", "Make it believable.", ["Explain"], text=True)
        else:
            name = self.name(self.spy)
            rank = self.votes_cast.most_common()
            caught = bool(rank and rank[0][0] == name and (len(rank) == 1 or rank[0][1] > rank[1][1]))
            self.done(
                "Caught" if caught else "Escaped",
                name + " switched the portrait. " + self.submissions.get(self.spy, "No comment."),
                self.statements + [card("Accusations", tally(self.votes_cast.elements()))],
            )


class Museum(Session):
    mode_id = "loose_ends"
    display_name = "Loose Ends"
    max_players = 10
    duration = "10–15 min"
    description = "Correct a museum clock and connect the evidence before accusing a thief."
    facts = [
        ("Receipt", "The duck was still in its case at the 14:05 sale."),
        ("Photo", "The camera caught the theft at 14:14 on its display."),
        ("Clock", "The camera runs five minutes fast."),
        ("Gate", "Ari left at 14:07. Kit arrived at 14:11."),
        ("Roster", "Ari, Kit and Lou were the only badge holders."),
        ("Log", "Lou was inside from 14:00 until 14:20."),
        ("Map", "The case is behind a badge gate."),
        ("Lock", "No forced entry or loaned badges."),
        ("Guard", "The museum clock and gate agree."),
        ("Exhibit", "The camera points at the golden duck."),
    ]
    suspects = ["Ari", "Kit", "Lou"]

    @staticmethod
    def candidates(minute):
        return [
            p
            for p, start, end in [("Ari", 0, 7), ("Kit", 11, 30), ("Lou", 0, 20)]
            if start <= minute <= end
        ]

    def begin(self):
        self.scene(
            "Missing gold", "Pin your private museum records. All records open when time runs out.", 30
        )
        for i, p in enumerate(self.ids):
            self.ask(
                p,
                "Evidence folder",
                " · ".join(x[1] for x in self.facts[i :: len(self.ids)]),
                ["Pin records"],
            )

    def accept(self, p, item, value):
        if self.stage == 1:
            self.rows.extend(card(*x) for x in self.facts[self.ids.index(p) :: len(self.ids)])
        super().accept(p, item, value)

    def finish_stage(self):
        if self.stage == 1:
            self.board = [card(*x) for x in self.facts]
            self.scene("Two enquiries", "The most requested check runs first.", 25, self.board)
            self.checks = {
                "Interview guard": "Nobody entered without a badge.",
                "Check clock": "Subtract five from the photo time.",
                "Inspect gate": "Only one person was present at 14:09.",
            }
            self.everyone("Spend a check", "Discuss your choice.", self.checks)
        elif self.stage in (2, 3):
            choice = Counter(self.locked.values()).most_common(1)
            key = choice[0][0] if choice else next(iter(self.checks))
            self.board.append(card(key, self.checks.pop(key)))
            if self.stage == 2:
                self.scene("Last enquiry", "One check left.", 20, self.board)
                self.everyone("Last check", "Vote for a lead.", self.checks)
            else:
                self.scene(
                    "Connect the timeline", "Which records correct the theft time?", 25, self.board
                )
                self.everyone(
                    "Link evidence",
                    "Choose a pair.",
                    ["Receipt + map", "Photo + clock", "Gate + roster"],
                )
        elif self.stage == 4:
            self.links = self.locked.copy()
            self.scene("Final accusation", "Whose badge could open the case?", 25, self.board)
            self.everyone(
                "Who and when?",
                "Your evidence link counts.",
                [p + " at 14:" + m for p in self.suspects for m in ["04", "09", "14"]],
            )
        else:
            answer = self.candidates(14 - 5)[0] + " at 14:09"
            solved = sum(
                x == answer and self.links.get(p) == "Photo + clock" for p, x in self.locked.items()
            )
            self.done(
                "Case closed" if solved * 2 > len(self.ids) else "The duck escaped",
                f"{answer}. {solved} complete evidence chains.",
                [
                    card("Photo → clock", "14:14 minus five minutes = 14:09"),
                    card("Gate → log", "Ari had left. Kit had yet to arrive. Only Lou remained."),
                ],
            )


class Machine(Session):
    mode_id = "black_box"
    display_name = "Black Box"
    min_players = 2
    description = "Spend credits on experiments, then predict three unseen results."
    rules = ["Striped blue", "Heavy metal", "Wood", "Different material from previous"]
    objects = [
        (c, w, m, s)
        for c in ("Striped blue", "Dotted gold")
        for w in ("Heavy", "Light")
        for m in ("Metal", "Wood")
        for s in ("cube", "cone")
    ]

    @staticmethod
    def passes(rule, x, prev):
        return (x[0] == "Striped blue", x[1:3] == ("Heavy", "Metal"), x[2] == "Wood", x[2] != prev[2])[
            rule
        ]

    def begin(self):
        self.rule = self.rng.randrange(4)
        self.pool = self.objects[:]
        self.rng.shuffle(self.pool)
        # A wooden reference separates "wood" from "different material" on test one.
        self.previous = next(x for x in self.pool if x[2] == "Wood")
        self.pool.remove(self.previous)
        self.final = self.pool[:3]
        self.pool = self.pool[3:]
        self.log = [card("Previous object", " ".join(self.previous))]
        self.credits = dict.fromkeys(self.ids, 2)
        self.turn = 0
        self.propose()

    def propose(self):
        self.scene(
            "Lab · " + str(self.turn + 1),
            "Propose a test for one credit. Predictions are always free.",
            15,
            self.log,
        )
        for p in self.ids:
            self.ask(
                p,
                f"{self.credits[p]} credits",
                "Possible rules: " + " / ".join(self.rules),
                ["Save"] + ([" ".join(x) for x in self.pool] if self.credits[p] else []),
            )

    def predict(self):
        self.scene("Final test" if self.turn >= 5 else "Predict", " ".join(self.current), 15, self.log)
        self.everyone("Pass or fail?", self.prompt_text, ["PASS", "FAIL"])
        if self.turn < 5:
            for task in self.tasks.values():
                task[
                    "description"
                ] += " · Challenge a rule if this experiment will contradict it. Correct challenges earn one point, incorrect ones cost one."
                for rule in self.rules:
                    for prediction in ("PASS", "FAIL"):
                        task["choices"].append(
                            dict(
                                id=str(len(task["choices"])),
                                title=prediction + " · Challenge " + rule,
                                detail="Risk one point",
                                group="Challenge a theory",
                            )
                        )

    def finish_stage(self):
        if self.stage_title.startswith("Lab"):
            proposed = [p for p, x in self.locked.items() if x != "Save"]
            self.scientist = self.rng.choice(proposed) if proposed else None
            if proposed:
                self.credits[self.scientist] -= 1
                self.current = next(x for x in self.pool if " ".join(x) == self.locked[self.scientist])
            else:
                self.current = self.pool[0]
            self.pool.remove(self.current)
            self.predict()
        elif self.stage_title in ("PASS", "FAIL"):
            if self.turn == 8:
                self.done("Inside the box", self.rules[self.rule], self.log)
            elif self.turn >= 5:
                self.current = self.final[self.turn - 5]
                self.predict()
            else:
                self.propose()
        else:
            results = [self.passes(i, self.current, self.previous) for i in range(4)]
            outcome = "PASS" if results[self.rule] else "FAIL"
            for p, x in self.locked.items():
                predicted, _, challenge = x.partition(" · Challenge ")
                self.points[p] += int(predicted == outcome) * (2 if self.turn >= 5 else 1)
                if challenge:
                    self.points[p] += (
                        1 if results[self.rules.index(challenge)] != results[self.rule] else -1
                    )
            if self.turn < 5 and self.scientist and sum(results) == 2:
                self.points[self.scientist] += 1
            self.previous = self.current
            self.log.append(card(" ".join(self.current), outcome))
            self.turn += 1
            self.scene(outcome, " ".join(self.current), 4, self.log[-2:])
