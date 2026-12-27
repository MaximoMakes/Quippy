from .session import Session, card, tally, Counter


class Doodle(Session):
    mode_id = "doodle_duel"
    display_name = "Doodle Duel"
    description = "Transform a friend's drawing with five strokes. Guess both prompts."
    max_players = 16
    duration = "4–8 min"
    objects = "toaster cactus bicycle duck shoe teapot banana umbrella castle rocket whale clock chair guitar robot snail".split()
    purposes = [
        "ambulance",
        "wedding cake",
        "pirate ship",
        "fire engine",
        "lighthouse",
        "disco",
        "satellite",
        "submarine",
    ]

    def begin(self):
        self.subject = dict(zip(self.ids, self.rng.sample(self.objects, len(self.ids))))
        self.job = {p: self.rng.choice(self.purposes) for p in self.ids}
        self.scene("In the studio", "Sketch the secret subject on your phone.", 35)
        for p in self.ids:
            self.ask(p, "Draw a " + self.subject[p], "Keep it recognisable.", ["Pass drawing"], draw=20)

    def layers(self, p):
        return [self.original.get(p, []), self.overlay.get(self.rotate(p), [])]

    def finish_stage(self):
        if self.stage == 1:
            self.original = self.submissions.copy()
            self.overlay = {}
            self.scene("Five strokes", "Give the drawing a new job.", 30)
            for p in self.ids:
                source = self.rotate(p, -1)
                self.ask(
                    p,
                    "Turn it into a " + self.job[source],
                    "Five orange strokes. Undo restores one.",
                    ["Pass drawing"],
                    draw=5,
                    art=self.layers(source),
                )
        elif self.stage == 2:
            self.overlay = self.submissions.copy()
            self.scene("Two guesses", "What was it, and what does it do now?", 25)
            for p in self.ids:
                self.ask(
                    p,
                    "Guess both prompts",
                    "Write the object and new job.",
                    ["Lock guesses"],
                    text=True,
                    art=self.layers(self.rotate(p, -2)),
                )
        elif self.stage == 3:
            self.guesses = self.submissions.copy()
            self.index = 0
            self.show()
        elif self.stage % 2 == 0:
            p = self.ids[self.index]
            q = self.rotate(p)
            guess = self.guesses.get(self.rotate(q), "").casefold()
            for owner, word in [(p, self.subject[p]), (q, self.job[p])]:
                self.points[owner] += int(word in guess)
            self.scene(self.subject[p] + " → " + self.job[p], self.name(p) + " & " + self.name(q), 5)
            self.art = self.layers(p)
        else:
            self.index += 1
            if self.index < len(self.ids):
                self.show()
            else:
                self.done(
                    "Gallery",
                    "One recognition point per prompt named in the guess.",
                    [dict(card(self.subject[p], self.job[p]), art=self.layers(p)) for p in self.ids],
                )

    def show(self):
        p = self.ids[self.index]
        self.scene(
            "Before & after", "Guess: " + self.guesses.get(self.rotate(p, 2), "The room decides"), 7
        )
        self.art = self.layers(p)

    def public(self):
        return dict(super().public(), replay=self.stage_title == "Before & after")


class Hive(Session):
    mode_id = "hive_mind"
    display_name = "Hive Mind"
    description = "Predict a friend's choice, then let them reveal the surprise."
    max_players = 16
    deck = [
        ("One free hour?", ["Nap", "Walk", "Game", "Snack"]),
        ("Dream travel?", ["Train", "Boat", "Airship", "Teleport"]),
        ("Pick a superpower", ["Flight", "Freeze time", "Invisibility", "Speak cat"]),
        ("Choose a mascot", ["Duck", "Fox", "Sloth", "Shark"]),
        ("A day off?", ["Museum", "Beach", "Concert", "Library"]),
        ("Spend a windfall", ["Espresso machine", "Skis", "Laptop", "Robot parts"]),
        ("Worst roommate habit", ["Dish tower", "3am blender", "Borrows socks", "Speakerphone"]),
        ("Survive a zombie week in", ["Supermarket", "Castle", "Cruise ship", "Library"]),
        ("Secretly rehearses", ["Award speech", "Comeback", "Interview", "Villain laugh"]),
        ("First thing to sell their soul for", ["Free flights", "Perfect sleep", "No emails", "Endless fries"]),
        ("Gets banned from a museum for", ["Touching", "Narrating", "Snacking", "Posing"]),
        ("Pick a suspicious hobby", ["Ferret racing", "Extreme ironing", "Cheese diary", "Pigeon PR"]),
        ("Starting a cult about", ["Soup", "Naps", "Spreadsheets", "Geese"]),
        ("In a heist they are the", ["Planner", "Driver", "Distraction", "Snack person"]),
        ("Hill they will die on", ["Pineapple pizza", "Oxford comma", "Cats rule", "Socks in bed"]),
        ("Text they dread", ["We need to talk", "Call me", "Is this you?", "Quick favour"]),
        ("Would be famous for", ["A meltdown", "A recipe", "A dance", "A lawsuit"]),
        ("Desert island item", ["Hammock", "Hot sauce", "Ukulele", "Volleyball"]),
        ("Unforgivable movie crime", ["Spoilers", "Phone glow", "Loud chips", "Explaining plot"]),
        ("Boss fight they'd lose", ["Self-checkout", "Printer", "Fitted sheet", "Parallel parking"]),
    ]

    def begin(self):
        self.turn = 0
        self.matches = Counter()
        self.rng.shuffle(self.ids)
        self.question(0)

    def question(self, offset):
        self.offset = offset
        self.subject = self.ids[self.turn]
        self.prompt, self.items = self.deck[(self.turn + offset) % len(self.deck)]
        self.scene(self.name(self.subject) + " decides", self.prompt, 15)
        self.ask(
            self.subject,
            self.prompt,
            "Only you can see your choice.",
            self.items + (["Replace question"] if not offset else []) + ["Pass"],
        )

    def accept(self, p, item, value):
        if item == "Replace question":
            self.question(1)
        else:
            super().accept(p, item, value)

    def advance(self):
        self.turn += 1
        if self.turn < len(self.ids):
            self.question(0)
        else:
            self.done(
                "Read the room",
                "One point per match.",
                [card(self.name(p), f"{n} friends knew their choice") for p, n in self.matches.items()],
            )

    def finish_stage(self):
        if self.stage_title.endswith(" decides"):
            self.secret = self.locked.get(self.subject, "Pass")
            if self.secret == "Pass":
                return self.advance()
            self.scene("Predict", self.name(self.subject) + " · " + self.prompt, 18)
            for p in self.ids:
                if p != self.subject:
                    self.ask(
                        p,
                        self.prompt,
                        "Predict "
                        + self.name(self.subject)
                        + " or pass. Optional reasons are shown anonymously.",
                        self.items + ["Pass"],
                        text="optional",
                    )
        elif self.stage_title == "Predict":
            self.picks = self.locked.copy()
            self.distribution = [
                card(x, "● " * list(self.picks.values()).count(x) or "No guesses") for x in self.items
            ]
            reasons = [
                card("A friend says", x)
                for p, x in self.submissions.items()
                if self.picks[p] != "Pass" and x
            ]
            self.rng.shuffle(reasons)
            self.distribution.extend(reasons)
            self.scene("Make your case", "Why did you pick that?", 15, self.distribution)
            self.ask(self.subject, "Ready?", "Reveal when the room has made its case.", ["Reveal"])
        elif self.stage_title == "Make your case":
            correct = [p for p, x in self.picks.items() if x == self.secret]
            self.matches[self.subject] = len(correct)
            self.points.update(correct)
            self.scene(
                self.name(self.subject) + " chose " + self.secret,
                f"{len(correct)} correct" if correct else "Nobody saw that coming!",
                6,
                self.distribution,
            )
        else:
            self.advance()


class Chaos(Session):
    mode_id = "absolute_chaos"
    display_name = "Absolute Chaos"
    description = "Eight challenges. Bank before dark, steer together and balance a lift."
    duration = "4–6 min"
    games = [
        ("Pressure Cooker", "Tap Start, then Stop after about 3 seconds.", ["Start", "Stop"]),
        (
            "Shared Steering",
            "Steer a shared cart to lane +2. Each vote moves it one lane.",
            ["Left", "Straight", "Right"],
        ),
        ("Human Calculator", "Reach twice the player count together.", ["0", "1", "2", "3", "4"]),
        ("Last Light", "Bank before the lamp fades between seconds 5 and 10.", ["Bank"]),
        ("Elevator Capacity", "Balance the total load between two lifts.", ["A", "B"]),
        ("Wrong Answers Only", "Pick the opposite of the sign: LEFT.", ["Left", "Right"]),
        ("The Floor Is Missing", "Remember the route shown during the demo.", ["A", "B", "C"]),
        (
            "One More Button",
            "Bank or press for another point. A hidden shared limit breaks the box.",
            ["Press", "Bank"],
        ),
        (
            "Emergency Landing",
            "Set each instrument to its marked level. At least two thirds must align.",
            ["Low", "Level", "High"],
        ),
        ("Silent Orchestra", "Tap the four visible beats at seconds 2, 4, 6 and 8.", ["Tap beat"]),
    ]

    def begin(self):
        self.playlist = [0, 1, 2, 3, 4, 5, 6, 7]
        self.timing_light = False
        self.position = 0
        self.demo()

    def demo(self):
        self.index = self.playlist[self.position]
        self.title, self.rule, self.items = self.games[self.index]
        self.route = "".join(self.rng.choices("ABC", k=4))
        self.scene("Demo · " + self.title, self.rule + (" " + self.route if self.index == 6 else ""), 5)
        self.everyone(
            self.title,
            self.prompt_text,
            ["Practice tap"]
            + (
                ["Prefer timing-light challenges"]
                if self.position == 0 and not self.timing_light
                else []
            ),
        )

    def public(self):
        out = super().public()
        if self.index == 9 and self.stage_title == "Result":
            out["band"] = [taps for taps in self.beats.values() if taps]
        return out

    def private(self, p):
        out = super().private(p)
        if self.stage_title == self.title and self.index in (3, 9):
            elapsed = max(0, (self.phase_duration_ms - self.remaining_ms()) // 1000)
            out["description"] += f" · {elapsed}s elapsed"
        return out

    def finished(self):
        return not self.stage_title.startswith("Demo") and super().finished()

    def accept(self, p, item, value):
        if self.stage_title.startswith("Demo"):
            return super().accept(p, item, value)
        elapsed = self.clock.now_ms() - self.phase_start_ms
        if item == "Start":
            self.start[p] = elapsed
            return self.ask(p, "Pressure", "Stop after three seconds.", ["Stop"])
        if item == "Stop":
            value = elapsed - self.start[p]
        if self.index == 3:
            value = elapsed
        if self.index == 6:
            self.path[p] += item
            if len(self.path[p]) < 4:
                return self.ask(p, "Your route", self.path[p], self.items)
            value = self.path[p]
        if self.index == 9:
            self.beats[p].append(elapsed)
            count = len(self.beats[p])
            if count < 4:
                return self.ask(p, "Beat " + str(count + 1), f"Tap at second {2*(count+1)}", self.items)
            value = sum(
                abs(actual - expected) <= 850
                for actual, expected in zip(self.beats[p], range(2000, 9000, 2000))
            )
        if self.index == 7:
            if item == "Press":
                self.pot[p] += 1
                total = sum(self.pot.values())
                self.rows = [card("Shared presses", str(total))]
                if total >= self.limit:
                    for q in self.ids:
                        if q not in self.locked:
                            super().accept(q, "Burst", 0)
                else:
                    self.ask(p, "Bank " + str(self.pot[p]) + "?", "The box could burst.", self.items)
                return
            value = self.pot[p]
        super().accept(p, item, value)

    def finish_stage(self):
        n = len(self.ids)
        i = self.index
        if self.stage_title.startswith("Demo"):
            if not self.position and not self.timing_light:
                if "Prefer timing-light challenges" in self.locked.values():
                    self.playlist = [8, 1, 2, 5, 4, 6, 1, 7]
                    self.timing_light = True
                    return self.demo()
                elif self.rng.choice([True, False]):
                    self.playlist = [0, 1, 9, 4, 8, 6, 2, 7]
                i = self.index = self.playlist[0]
                self.title, self.rule, self.items = self.games[i]
            self.scene(self.title, self.rule, 12)
            self.beats = {p: [] for p in self.ids}
            self.gauges = {p: self.rng.choice(["Low", "Level", "High"]) for p in self.ids}
            self.start = {}
            self.path = dict.fromkeys(self.ids, "")
            self.pot = Counter()
            self.limit = self.rng.randint(n, 3 * n)
            self.dark = self.rng.randint(5000, 10000)
            self.target = self.rng.randint(2600, 3400)
            self.load = {p: self.rng.randint(1, 3) for p in self.ids}
            for p in self.ids:
                clue = self.rule
                if i == 4:
                    clue += f" Load {self.load[p]}"
                if i == 8:
                    clue += " Target: " + self.gauges[p]
                self.ask(p, self.title, clue, ["Start"] if i == 0 else self.items)
        elif self.stage_title == "Result":
            self.position += 1
            if self.position == 8:
                self.done("Controlled panic", "Eight challenges complete.")
            else:
                self.demo()
        else:
            picks = self.submissions
            lane = sum({"Left": -1, "Straight": 0, "Right": 1}.get(x, 0) for x in picks.values())
            total = sum(int(x) for x in picks.values()) if i == 2 else 0
            loads = [sum(self.load[p] for p, x in picks.items() if x == v) for v in "AB"]
            aligned = sum(self.gauges[p] == x for p, x in picks.items())
            note = [
                f"Target {self.target} ms",
                f"Lane {lane} / +2",
                f"Tower {total} / {2*n}",
                f"Dark at {self.dark} ms",
                f"Loads {loads} · within two wins",
                "Right",
                self.route,
                f"Box limit {self.limit}",
                f"{aligned}/{n} aligned",
                "Beats hit out of four",
            ][i]
            rows = []
            for p, x in picks.items():
                gain = [
                    lambda: abs(x - self.target) <= 900,
                    lambda: lane == 2,
                    lambda: total == 2 * n,
                    lambda: x // 1500 if x < self.dark else 0,
                    lambda: abs(loads[0] - loads[1]) <= 2,
                    lambda: x == "Right",
                    lambda: x == self.route,
                    lambda: x,
                    lambda: aligned * 3 >= n * 2,
                    lambda: x,
                ][i]()
                self.points[p] += int(gain)
                rows.append(card(self.name(p), str(x), f"+{int(gain)}"))
            self.scene("Result", note, 5, rows)
