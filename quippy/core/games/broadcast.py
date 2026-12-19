from .session import Session, card, Counter


class Bulletin(Session):
    mode_id = "quippy_news"
    display_name = "Quippy News Network"
    description = "Choose the next feed and correct the headline before sign-off."
    roles = ["Anchor", "Reporter", "Producer", "Witness", "Weather", "Expert"]

    def begin(self):
        self.rng.shuffle(self.ids)
        self.anchor, self.reporter, self.producer = self.ids[:3]
        self.scene("Live from City Hall", "The mayor has appointed a duck as transport chief.", 30)
        self.jobs = {p: self.roles[i % 6] + " " + str(1 + i // 6) for i, p in enumerate(self.ids)}
        for p in self.ids:
            self.ask(
                p, self.jobs[p], self.prompt_text + " Write a short segment.", ["File story"], text=True
            )

    def finish_stage(self):
        if self.stage == 1:
            self.desk = self.audience_pick()
            self.segments = {
                self.jobs[p]: self.submissions.get(p, "Connection lost.") for p in self.ids
            }
            self.scene("Control room", "Producer, call one interruption.", 12)
            self.ask(
                self.producer,
                "Choose an interruption",
                "One break before sign-off.",
                ["Emergency weather", "Expert analysis", "Commercial"],
            )
        elif self.stage == 2:
            self.breaking = self.locked.get(self.producer, "Commercial")
            self.scene(
                "Take live",
                "Anchor, select the lead feed.",
                15,
                [card(k, v) for k, v in self.segments.items()],
            )
            self.ask(self.anchor, "Choose a feed", self.breaking, self.segments)
        elif self.stage == 3:
            self.lead = self.locked.get(self.anchor, self.jobs[self.reporter])
            self.scene(
                "Correction", self.desk + " · The appointee is a goose. Update the headline.", 18
            )
            self.ask(self.anchor, "Correction", "Include the word goose.", ["Take live"], text=True)
        elif self.stage == 4:
            line = self.submissions.get(self.anchor, "")
            if "goose" not in line.lower():
                line = "Correction: the new chief is a goose."
            self.running = [
                (self.lead, self.segments.pop(self.lead)),
                (
                    self.breaking,
                    {
                        "Emergency weather": "Feathers expected after noon.",
                        "Expert analysis": "Our analyst predicts delays at the pond.",
                        "Commercial": "This bulletin is sponsored by bread.",
                    }[self.breaking],
                ),
                *self.segments.items(),
                ("Correction · DUCK → GOOSE", line),
            ]
            self.index = 0
            self.play()
        else:
            self.index += 1
            if self.index < len(self.running):
                self.play()
            else:
                self.done(
                    "Off air", "All filed segments included.", [card(k, x) for k, x in self.running]
                )

    def play(self):
        k, x = self.running[self.index]
        self.scene("ON AIR · " + k, x, max(4, len(x) // 14))

    def _narration_lines(self):
        if self.stage_title.startswith("ON AIR"):
            return [self.prompt_text]
        return super()._narration_lines()


class Press(Session):
    mode_id = "breaking_news"
    display_name = "Breaking News"
    description = "Publish early or verify the next source. Protect both reach and credibility."
    cases = [
        (
            "A goat has won the town election.",
            [
                "A voter reports a goat victory.",
                "The returning officer confirms the result.",
                "The official register lists Mayor Clover.",
            ],
            True,
        ),
        (
            "The library is sinking.",
            [
                "A photograph shows books underwater.",
                "The image has a film crew in the corner.",
                "The library confirms it is a movie set.",
            ],
            False,
        ),
        (
            "A tram has reached the beach.",
            [
                "A rider posts a photo of sand.",
                "The route map shows an extension.",
                "Transit confirms the first coastal run.",
            ],
            True,
        ),
    ]

    def begin(self):
        self.turn = 0
        self.reach = Counter()
        self.trust = Counter()
        self.start_case()

    def start_case(self):
        self.headline, self.sources, self.true = self.cases[self.turn]
        self.editions = {}
        self.verified = set()
        self.step_num = 0
        self.history = []
        self.news()

    def news(self):
        self.scene(
            "Edition " + str(self.step_num + 1),
            self.headline,
            16,
            [card(f"Source {i+1}", x) for i, x in enumerate(self.sources[: self.step_num + 1])]
            + self.history,
        )
        for p in self.ids:
            items = ["Wait"]
            if p not in self.verified:
                items.append("Verify")
            if p in self.editions:
                items += ["Correct", "Withdraw"]
            else:
                items += ["Publish as true", "Publish as false"]
            tip = (
                " · "
                + (
                    "Independent source supports it."
                    if self.true
                    else "Independent source disputes it."
                )
                if p in self.verified
                else ""
            )
            self.ask(
                p,
                "News desk",
                f"Reach +{6-self.step_num*2}. Correct +3 trust, wrong −6. Correction costs 2 reach. Withdrawal loses the story."
                + tip,
                items,
            )

    def finish_stage(self):
        if self.stage_title == "Fact check":
            self.turn += 1
            if self.turn < len(self.cases):
                self.start_case()
            else:
                self.done(
                    "Press closed",
                    "Reach and credibility",
                    [
                        card(self.name(p), f"Reach {self.reach[p]} · Trust {self.trust[p]}")
                        for p in self.ids
                    ],
                )
            return
        for p, x in self.locked.items():
            if x == "Wait":
                continue
            if x == "Verify":
                self.verified.add(p)
                continue
            if x == "Withdraw":
                self.editions.pop(p)
            elif x == "Correct":
                previous, reach = self.editions[p]
                self.editions[p] = (not previous, max(0, reach - 2))
            else:
                self.editions[p] = (x == "Publish as true", 6 - self.step_num * 2)
            self.history.append(card(self.name(p), x, f"Edition {self.step_num+1}"))
        self.step_num += 1
        if self.step_num < 3:
            return self.news()
        for p, (value, reach) in self.editions.items():
            self.trust[p] += 3 if value == self.true else -6
            self.reach[p] += reach
        self.scene("Fact check", self.sources[-1], 9, self.history)
