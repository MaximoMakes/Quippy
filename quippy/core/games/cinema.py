"""Absolute Cinema: produce three collaborative shorts, then premiere them."""

from collections import Counter
from .preview import PreviewGame
from ..modes_action import card, option
from ..types import CommandResult, Phase


class CinemaPreview(PreviewGame):
    mode_id = "absolute_cinema"
    display_name = "Absolute Cinema"
    description = "Three crews swap films, disrupt the story, save the scene and bring back a line."
    board_kind = "cinema"
    max_players = 12
    total_rounds_default = 1
    action_ms = 15_000
    duration = "5–8 min"
    instructions = "Produce three films together. Your crew changes film each act. Keep the prop, explain the interruption, and bring an opening line back in the finale. Awards are optional; no scoreboard."
    ACTS = ("Casting", "Opening", "Interruption", "Rescue", "Final cut", "Premiere", "Awards")
    PREMISES = (
        (
            "Crime thriller",
            "The Last Espresso · The last coffee bean disappears from a locked café.",
            "Mug",
            "Receipt",
            "Keychain",
            "A barista confesses to a different crime",
            "The detective is wearing the coffee bean",
        ),
        (
            "Romantic comedy",
            "Love at First Lawsuit · Two lawyers accidentally sue each other.",
            "Receipt",
            "Scarf",
            "Teacup",
            "Their dates arrive together",
            "The judge announces an engagement",
        ),
        (
            "Psychological horror",
            "Tuesday Is Cancelled · Everyone wakes up to Wednesday for the second time.",
            "Alarm clock",
            "Hat",
            "Plant",
            "The calendar speaks",
            "Their reflections are a day ahead",
        ),
        (
            "Detective mystery",
            "A detective discovers a suspicious receipt.",
            "Sandwich",
            "Umbrella",
            "Keychain",
            "The police station becomes a game show",
            "The suspect is actually the landlord",
        ),
        (
            "Science-fiction",
            "A spaceship receives a poorly addressed parcel.",
            "Teapot",
            "Rubber duck",
            "Alarm clock",
            "The ship is mistaken for a restaurant",
            "The parcel demands a performance review",
        ),
        (
            "Romantic comedy",
            "Two strangers are locked inside a department store.",
            "Scarf",
            "Plant",
            "Pizza box",
            "A wedding rehearsal begins around them",
            "The doors only open for a dramatic confession",
        ),
        (
            "Historical drama",
            "A museum guide discovers a blank portrait.",
            "Glove",
            "Teacup",
            "Spoon",
            "The portrait becomes the new manager",
            "The museum hosts an emergency auction",
        ),
        (
            "Mockumentary",
            "An office holds its first annual inspection.",
            "Stapler",
            "Receipt",
            "Mug",
            "The inspector is a stage magician",
            "The staff must invent an award",
        ),
        (
            "Adventure",
            "A tour guide discovers a map to the wrong place.",
            "Hat",
            "Compass",
            "Lunch bag",
            "The expedition is mistaken for a talent contest",
            "The guide discovers a hidden snack bar",
        ),
    )
    DIRECTIONS = ("Deadpan", "Triumphant", "Overly dramatic")
    SETTINGS = ("After closing", "During a ceremony", "At the worst possible moment")
    SOUNDS = ("Applause", "A mysterious doorbell", "Complete silence")
    SHOTS = ("Close-up on the prop", "Wide shot of the room", "Dramatic freeze frame")
    FALLBACKS = {
        1: "I have a very bad feeling about this.",
        3: "This was absolutely part of the plan.",
        4: "And that is how we ended up here.",
    }

    def setup(self):
        self.consents = set()
        self.order = list(self.round_players)
        self.rng.shuffle(self.order)
        self.jobs = self._cast()
        self.missions = {
            p: self.rng.choice(
                [
                    "Defend the villain",
                    "Make someone suspicious",
                    "Foreshadow a disaster",
                    "Suggest a romance",
                ]
            )
            for p in self.order
        }
        self.films = []
        for genre, premise, *rest in self.rng.sample(self.PREMISES, 3):
            self.films.append(
                dict(
                    genre=genre,
                    premise=premise,
                    props=rest[:3],
                    interrupts=rest[3:],
                    prop=rest[0],
                    setting="",
                    opening=[],
                    rescue=[],
                    closing=[],
                    disruption=rest[3],
                    direction="Deadpan",
                    sound="Complete silence",
                    shot="Close-up on the prop",
                    callback=None,
                    lines=[],
                )
            )
        self.stage_title = self.ACTS[0]
        self.prompt_text = "Three films have been greenlit. Pick a prop or a production detail."
        self.beats = []
        self.beat_index = -1
        self.awards = []

    def _assignment(self, pid):
        pos = self.order.index(pid)
        return (pos % 3 + self.stage) % 3, pos // 3

    def _job(self, pid):
        return self.jobs.get((pid, self.stage), "award")

    def _cast(self):
        jobs = {}
        for crew in range(3):
            members = self.order[crew::3]
            for slot, pid in enumerate(members):
                jobs[pid, 0] = ("prop", "setting", "direction", "sound")[slot]
                jobs[pid, 2] = (
                    "disruption",
                    "interruption shot",
                    "interruption sound",
                    "interruption direction",
                )[slot]
            for turn, (stage, extras) in enumerate(
                (
                    (1, ["opening shot", "opening sound"]),
                    (3, ["rescue shot", "rescue sound", "rescue direction"]),
                    (4, ["callback", "closing shot", "closing sound"]),
                )
            ):
                # A fourth crew member co-writes the opening.
                writers = {members[turn % len(members)]}
                if stage == 1 and len(members) == 4:
                    writers.add(members[3])
                for pid in members:
                    jobs[pid, stage] = "line" if pid in writers else extras.pop(0)
        return jobs

    def _production_options(self, f, job):
        if job == "callback":
            return [f"{shot} · {r['text']}" for r in f["opening"] for shot in self.SHOTS[:2]]
        return {
            "prop": f["props"],
            "setting": self.SETTINGS,
            "direction": self.DIRECTIONS,
            "disruption": f["interrupts"],
            "sound": self.SOUNDS,
            "shot": self.SHOTS,
        }.get(job.split()[-1], ())

    def _line(self, pid, film, key, text):
        f = self.films[film]
        record = dict(id=f"{film}-{len(f['lines'])}", author=pid, kind=key, text=text)
        f["lines"].append(record)
        if key in ("opening", "rescue", "closing"):
            f[key].append(record)
        return record

    def choices(self, pid):
        if pid in self.submissions:
            return []
        if self.stage == 6:
            return [
                {
                    **option(r["id"], r["text"], self.players[r["author"]].name + " · " + r["kind"]),
                    "group": "Film " + str(i + 1),
                }
                for i, f in enumerate(self.films)
                for r in f["lines"]
                if r["author"] and r["author"] != pid and r["kind"] in ("opening", "rescue", "closing")
            ] + [option("pass", "No award", "Skip")]
        film, _ = self._assignment(pid)
        f = self.films[film]
        job = self._job(pid)
        choices = [
            option(str(i), v, job.capitalize()) for i, v in enumerate(self._production_options(f, job))
        ]
        if self.stage == 0:
            choices.append(
                option(
                    "consent",
                    "Withdraw export permission" if pid in self.consents else "Allow local film export",
                    "Optional · choose before your prop. Everyone must opt in.",
                )
            )
        return choices

    def take_action(self, pid, target):
        if target == "consent":
            self.consents.symmetric_difference_update({pid})
            return
        self.submissions[pid] = target

    def handle_player_command(self, pid, cmd_type, payload):
        if cmd_type == "answer":
            if (
                self.phase != Phase.ANSWERING
                or self.stage not in (1, 3, 4)
                or pid not in self.round_players
                or not self.players[pid].connected
                or self._job(pid) != "line"
            ):
                return CommandResult(False, "Not your writing task.", "INVALID_PHASE")
            if payload.get("serial") != self.phase_serial:
                return CommandResult(False, "This act has changed.", "STALE_PHASE")
            if self.paused or self.clock.now_ms() >= self.phase_end_ms:
                return CommandResult(False, "The timer has ended.", "INVALID_PHASE")
            if pid in self.submissions:
                return CommandResult(False, "Already submitted.", "DUPLICATE_SUBMISSION")
            raw = payload.get("text")
            if not isinstance(raw, str) or not raw.strip():
                return CommandResult(False, "Write a line first.", "EMPTY_ANSWER")
            self.submissions[pid] = " ".join(raw.split())[:100]
            self.revisions[pid] += 1
            self._bump()
            return CommandResult(True)
        return super().handle_player_command(pid, cmd_type, payload)

    def private(self, pid):
        if self.stage == 6:
            return dict(
                title="Awards",
                description="Give a single award to someone else's line, or pass. All ties share the spotlight.",
                cards=[],
            )
        film, _ = self._assignment(pid)
        f = self.films[film]
        rows = [
            card("Optional secret objective", self.missions[pid]),
            card(f"Film {film+1} · {f['genre']}", f["premise"]),
            card("Prop", f["prop"]),
        ]
        if self.stage >= 2:
            rows.extend(card("Opening", r["text"]) for r in f["opening"])
        if self.stage >= 3:
            rows.append(card("Interruption", f["disruption"]))
        if self.stage >= 4:
            rows.extend(card("Rescue", r["text"]) for r in f["rescue"])
        return dict(
            title=f"Film {film+1} · {self._job(pid).capitalize()}",
            description=self.prompt_text,
            cards=rows,
        )

    def _answer_prompt(self, pid):
        if (
            self.phase != Phase.ANSWERING
            or self.stage not in (1, 3, 4)
            or pid not in self.round_players
        ):
            return self.prompt_text
        b = self.private(pid)
        task = {
            1: "Write one opening line that uses or mentions the prop.",
            3: "Explain the interruption in character.",
            4: "Write a closing sentence that makes an opening line mean something new.",
        }[self.stage]
        return " | ".join([task] + [c["title"] + ": " + c["text"] for c in b["cards"]])

    def project_for_player(self, pid):
        out = super().project_for_player(pid)
        if (
            self.phase == Phase.ANSWERING
            and self.stage in (1, 3, 4)
            and pid in self.round_players
            and self._job(pid) == "line"
            and pid not in self.submissions
        ):
            out.update(
                screen="answer",
                prompt=self._answer_prompt(pid),
                maxAnswerLength=100,
                writingRole=self.ACTS[self.stage],
            )
            out.pop("action", None)
        return out

    def _stage_finish(self):
        for pid in self.order:
            film, _ = self._assignment(pid)
            f = self.films[film]
            job = self._job(pid)
            value = self.submissions.get(pid)
            if value is None:
                continue
            if job == "line":
                key = {1: "opening", 3: "rescue", 4: "closing"}[self.stage]
                self._line(pid, film, key, value)
            else:
                chosen = self._production_options(f, job)[int(value)]
                if job == "callback":
                    f["callback shot"], chosen = chosen.split(" · ", 1)
                f[job] = chosen
                self._line(pid, film, job, chosen)
        if self.stage in (1, 3, 4):
            key = {1: "opening", 3: "rescue", 4: "closing"}[self.stage]
            for i, f in enumerate(self.films):
                if not f[key]:
                    self._line(None, i, key, self.FALLBACKS[self.stage])

    def finish_stage(self):
        if self.stage == 6:
            counts = Counter(x for x in self.submissions.values() if x != "pass")
            top = max(counts.values(), default=0)
            self.awards = [r for f in self.films for r in f["lines"] if top and counts[r["id"]] == top]
            self.stage = 7
            self._finish(
                "That's a wrap!",
                (
                    "Audience awards for the lines that made the room laugh."
                    if top
                    else "Three films completed. No awards needed."
                ),
            )
            return
        if self.stage == 0:
            self.films[0]["interrupts"].append(self.audience_pick())
        self._stage_finish()
        if self.stage == 4:
            self.stage = 5
            for i, f in enumerate(self.films):
                callback = f["callback"] or f["opening"][0]["text"]
                # Every accepted line is an independent captioned beat; no truncation.
                sequences = [
                    (
                        "Title card",
                        f["genre"]
                        + " — "
                        + f["premise"]
                        + " Prop: "
                        + f["prop"]
                        + (". " + f["setting"] if f["setting"] else ""),
                        None,
                    )
                ]
                sequences += [("Opening", r["text"], r["author"]) for r in f["opening"]]
                sequences += [("Interruption · " + f["sound"], f["disruption"], None)]
                sequences += [
                    ("Rescue · " + f["direction"], r["text"], r["author"]) for r in f["rescue"]
                ]
                sequences += [("Final cut", r["text"], r["author"]) for r in f["closing"]]
                sequences += [("Callback", callback, None)]
                contributors = (
                    " · ".join(
                        self.players[pid].name
                        + " ("
                        + ", ".join(r["kind"] for r in f["lines"] if r["author"] == pid)
                        + ")"
                        for pid in dict.fromkeys(r["author"] for r in f["lines"] if r["author"])
                    )
                    or "The emergency writing crew"
                )
                sequences += [("Credits", contributors, None)]
                missions = [
                    self.players[p].name + " · " + self.missions[p]
                    for p in self.order
                    if self.order.index(p) % 3 == i
                ]
                sequences.append(("Secret objectives", " / ".join(missions), None))
                for j, (kind, line, author) in enumerate(sequences):
                    cue = kind.split(" · ")[0].lower()
                    prefix = "closing" if cue == "final cut" else cue
                    shot = f.get(prefix + " shot", f["shot"])
                    details = [shot] + [
                        f[prefix + " " + k] for k in ("direction", "sound") if prefix + " " + k in f
                    ]
                    self.beats.append(
                        dict(
                            cue=cue,
                            shot=shot,
                            details=details,
                            id=f"{i}:{j}",
                            film=i,
                            kind=kind,
                            text=line,
                            author=author,
                            ms=max(3500, len(line) * 65),
                        )
                    )
            self.beat_index = 0
            self._show_beat()
            return
        prompts = (
            "",
            "Write the opening or choose a production detail.",
            "Choose a disruption for the next act.",
            "Save the scene. Explain the interruption.",
            "Close the story and bring back the opening.",
        )
        durations = (15_000, 30_000, 15_000, 30_000, 25_000)
        self._stage(self.ACTS[self.stage + 1], prompts[self.stage + 1], durations[self.stage + 1])

    def _show_beat(self):
        beat = self.beats[self.beat_index]
        self.result_title = f"Film {beat['film']+1} · {beat['kind']}"
        self.result_note = beat["text"]
        self._set_phase(Phase.REVEAL, beat["ms"])

    def tick(self):
        if self.phase == Phase.REVEAL and self.stage == 5:
            if not self.paused and self.clock.now_ms() >= self.phase_end_ms:
                self.beat_index += 1
                if self.beat_index < len(self.beats):
                    self._show_beat()
                else:
                    self._stage(
                        "Awards",
                        "Pick one memorable line from someone else's contribution, or pass.",
                        25_000,
                    )
            return []
        return super().tick()

    def project_for_presentation(self):
        out = super().project_for_presentation()
        out["allowCapture"] = (
            self.phase != Phase.LOBBY
            and bool(self.round_players)
            and self.consents == set(self.round_players)
        )
        return out

    def public(self):
        if self.stage == 5:
            beat = self.beats[self.beat_index]
            return dict(
                title=self.result_title,
                description=self.result_note,
                beat=beat["id"],
                caption=beat["text"],
                cue=beat["cue"],
                prop=self.films[beat["film"]]["prop"],
                shot=beat["shot"],
                cards=[
                    card(
                        self.players[beat["author"]].name if beat["author"] else "On screen",
                        self.films[beat["film"]]["prop"],
                        " · ".join(beat["details"]),
                    )
                ],
            )
        if self.stage == 7:
            return dict(
                title=self.result_title,
                description=self.result_note,
                cards=[
                    card(r["text"], self.players[r["author"]].name, "Audience award")
                    for r in self.awards
                ]
                or [card("Credits", " · ".join(self.players[p].name for p in self.order))],
            )
        return dict(
            title=self.stage_title,
            description=self.prompt_text,
            cards=[
                card(f"Film {i+1} · {f['genre']}", f["premise"], "Prop: " + f["prop"])
                for i, f in enumerate(self.films)
            ],
        )

    def _narration_lines(self):
        if self.stage == 5 and self.phase == Phase.REVEAL:
            return [self.beats[self.beat_index]["text"]]
        return []
