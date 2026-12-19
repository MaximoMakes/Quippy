"""Understaffed: independent station lanes, asymmetric facts, recoverable tickets."""

from .preview import PreviewGame
from ..modes_action import card, meter, option
from ..types import Phase


class UnderstaffedPreview(PreviewGame):
    mode_id = "understaffed"
    display_name = "Understaffed"
    description = "A chaotic kitchen where nobody has the whole order."
    board_kind = "kitchen"
    max_players = 8
    total_rounds_default = 3
    action_ms = 60_000
    intermission_ms = 9000
    duration = "4–6 min"
    instructions = "Kitchen knows the dish and event; Packing holds the pantry key; Dispatch knows the seal and destination. Talk or send a ticket signal. Deliver together!"
    STATIONS = ("Kitchen", "Packing", "Dispatch")
    RECIPES = (
        ("Bowl", ("Mushroom", "Pepper"), "Tub"),
        ("Star", ("Cheese", "Lime"), "Box"),
        ("Moon", ("Lime", "Mushroom"), "Bag"),
        ("Square", ("Pepper", "Cheese"), "Box"),
    )
    INGREDIENTS = ("Mushroom", "Pepper", "Cheese", "Lime")
    CONTAINERS = ("Tub", "Box", "Bag")
    SEALS = ("Striped", "Dotted", "Plain")
    PLACES = ("Roof", "Ballroom", "Loading bay")
    EVENTS = ("Wedding", "Retirement", "Birthday")

    def setup(self):
        self._open(self.round_num == 1)

    def _open(self, practice):
        if self.round_num == 1:
            self.total_score = self.total_delivered = self.total_recovered = 0
        self.roles = {pid: (i + self.round_num - 1) % 3 for i, pid in enumerate(self.round_players)}
        self.lanes = [[pid for pid in self.round_players if self.roles[pid] == r] for r in range(3)]
        self.routes = self.rng.sample(list(self.PLACES), 3)
        self.seals = self.rng.sample(list(self.SEALS), 3)
        self.tickets = []
        self.points = self.delivered = self.recovered = self.errors = 0
        self.report = "All stations ready."
        self.change_done = False
        self.investing = False
        if self.round_num == 1:
            self.upgrade = None
        self.training = practice
        self.reservations = {}
        self.lifts = int(self.round_num == 3) + int(self.upgrade == "Second lift")
        self.express = bool(self.lifts)
        self.pings = {}
        self.last_signal = {}
        self.stage_title = ("Guided opening", "Changed reservation", "Double booking")[
            self.round_num - 1
        ]
        self.prompt_text = "Follow the ticket rail. Share the facts on your phone; only your station can make its own decision."
        if practice:
            self._new_ticket(0)
            self.report = "Unscored practice · Share facts for #1. Host can skip this phase."
            return
        # One already-in-flight ticket for each player, then a small shared queue.
        for i, pid in enumerate(self.round_players):
            stage = self.roles[pid]
            self._new_ticket(stage, pid)
        for _ in range(2 + self.round_num):
            self._new_ticket(0)
        if self.round_num == 3:
            self.tickets[0]["event"] = 0
            self.tickets[1]["event"] = 2
            self.tickets[0]["rush"] = self.tickets[1]["rush"] = True

    def _begin_round(self):
        super()._begin_round()
        if self.phase == Phase.ANSWERING and self.training:
            self.phase_end_ms = self.clock.now_ms() + 20_000
            self.phase_duration_ms = 20_000

    def handle_host_command(self, actor_id, cmd_type, payload):
        paused_at = self.pause_began_ms if self.paused else None
        result = super().handle_host_command(actor_id, cmd_type, payload)
        if (
            result.ok
            and cmd_type == "resume"
            and paused_at is not None
            and self.phase == Phase.ANSWERING
        ):
            delta = self.clock.now_ms() - paused_at
            for ticket in self.tickets:
                ticket["rush_deadline"] += delta
                if ticket["ready_at"]:
                    ticket["ready_at"] += delta
            self.last_signal = {p: at + delta for p, at in self.last_signal.items()}
            self.pings = {k: (label, at + delta) for k, (label, at) in self.pings.items()}
        return result

    def _rush(self, t):
        if self.phase != Phase.ANSWERING or not t["rush"] or t["stage"] == 3:
            return ""
        now = self.pause_began_ms if self.paused else self.clock.now_ms()
        left = t["rush_deadline"] - now
        return f"+25 · {(left+999)//1000}s" if left > 0 else "Bonus expired"

    def _new_ticket(self, stage, starting_owner=None):
        i = len(self.tickets)
        owners = [lane[i % len(lane)] for lane in self.lanes]
        if starting_owner is not None:
            owners[stage] = starting_owner
        self.tickets.append(
            dict(
                id=i + 1,
                rev=0,
                stage=stage,
                dish=self.rng.randrange(4),
                event=self.rng.randrange(3),
                owners=owners,
                ingredients=[],
                container=None,
                mistakes=0,
                rush=bool(i % 3 == 2),
                changed=False,
                signal={},
                requests=set(),
                ready_at=0,
                delivered_to=None,
                rush_deadline=self.clock.now_ms() + 45_000,
            )
        )

    def _owner(self, t, station):
        primary = t["owners"][station]
        if self.players[primary].connected:
            return primary
        available = [p for p in self.lanes[station] if self.players[p].connected]
        if not available:
            available = [p.id for p in self._writers()]
        return available[(t["id"] - 1) % len(available)] if available else None

    def _mine(self, pid, station):
        return [t for t in self.tickets if t["stage"] < 3 and self._owner(t, station) == pid]

    def _active(self, pid):
        # At most one queued order per station per actor; warm start always uses
        # the direct lane assignment, not a shared race for a single button.
        result = []
        for r in range(3):
            own = [t for t in self._mine(pid, r) if t["stage"] == r]
            if own:
                result.append(own[0])
        return result

    def _choice(self, t, verb, val, title, detail):
        return {
            **option(f"{t['id']}:{t['rev']}:{verb}:{val}", title, detail),
            "group": f"Ticket #{t['id']} · {self.STATIONS[t['stage']]}",
            "ticketId": t["id"],
            "ticketRevision": t["rev"],
        }

    def choices(self, pid):
        if self.investing:
            if pid in self.submissions:
                return []
            return [option(k, k, v) for k, v in self.upgrades.items()]
        out = []
        for t in self._active(pid):
            if self.clock.now_ms() < t["ready_at"]:
                continue
            stage = t["stage"]
            if stage == 0:
                if len(t["ingredients"]) < 2:
                    for v in self.INGREDIENTS:
                        out.append(self._choice(t, "ingredient", v, v, "Add ingredient"))
                if t["ingredients"]:
                    out.append(self._choice(t, "undo", "1", "Undo", "Remove last ingredient"))
                if len(t["ingredients"]) == 2:
                    out.append(self._choice(t, "plate", "1", "Plate order", "Send to packing"))
            elif stage == 1:
                if t["container"] is None:
                    for v in self.CONTAINERS:
                        out.append(self._choice(t, "container", v, v, "Choose container"))
                else:
                    out.append(self._choice(t, "undo", "1", "Change container", "Before sealing"))
                    for v in self.SEALS:
                        out.append(self._choice(t, "seal", v, v, "Seal and send"))
            else:
                for v in self.PLACES:
                    reserved = self.reservations.get(t["id"]) == v
                    out.append(
                        self._choice(
                            t,
                            "route",
                            v,
                            v,
                            (
                                "Reserved · 1s"
                                if reserved and self.round_num == 3
                                else "3s to arrive" if self.round_num == 3 else "Send order"
                            ),
                        )
                    )
                if self.express:
                    for v in self.PLACES:
                        out.append(
                            self._choice(
                                t, "express", v, "Lift → " + v, "Instant · one use, check address"
                            )
                        )
        if not self.training:
            for t in self._mine(pid, 2):
                if t["stage"] < 2 and t["id"] not in self.reservations:
                    for place in self.PLACES:
                        out.append(
                            {
                                **self._choice(
                                    t,
                                    "reserve",
                                    place,
                                    f"#{t['id']} · Reserve {place}",
                                    "Check again before sending",
                                ),
                                "group": "Prepare a route",
                            }
                        )
                    break
        if self.clock.now_ms() - self.last_signal.get(pid, -4000) >= 750:
            for source, recipient, key, label in (
                (0, 2, "event", "event & dish"),
                (1, 0, "recipe", "recipe"),
                (2, 1, "seal", "seal"),
            ):
                for t in self.tickets:
                    if t["stage"] > recipient or key in t["signal"]:
                        continue
                    requested = key in t["requests"]
                    if self._owner(t, source) == pid:
                        verb = "signal"
                        title = ("Reply with " if requested else "Share ") + label
                    elif not requested and self._owner(t, recipient) == pid:
                        verb = "request"
                        title = "Ask for " + label
                    else:
                        continue
                    out.append(
                        {
                            **self._choice(
                                t,
                                verb,
                                key,
                                f"#{t['id']} · {title}",
                                f"{self.STATIONS[source]} → {self.STATIONS[recipient]}",
                            ),
                            "group": "Ticket messages",
                        }
                    )
        return out

    def take_action(self, pid, target):
        if self.investing:
            self.submissions[pid] = target
            return
        tid, rev, verb, val = target.split(":", 3)
        t = self.tickets[int(tid) - 1]
        dish, ingredients, container = self.RECIPES[t["dish"]]
        if verb == "reserve":
            self.reservations[t["id"]] = val
            return
        if verb == "request":
            t["requests"].add(val)
            self.last_signal[pid] = self.clock.now_ms()
            self.pings[t["id"]] = ("Help requested", self.clock.now_ms() + 4000)
            return
        if verb == "signal":
            t["requests"].discard(val)
            t["signal"][val] = {
                "event": f"{self.EVENTS[t['event']]} · {dish}",
                "recipe": f"{' → '.join(ingredients)} · {container}",
                "seal": self.seals[t["event"]],
            }[val]
            self.last_signal[pid] = self.clock.now_ms()
            self.pings[t["id"]] = (
                f"{self.STATIONS[self.roles[pid]]} sent a note",
                self.clock.now_ms() + 4000,
            )
            return
        elif verb == "ingredient":
            t["ingredients"].append(val)
        elif verb == "undo":
            if t["stage"] == 0:
                t["ingredients"].pop()
            else:
                t["container"] = None
        elif verb == "plate":
            if tuple(t["ingredients"]) == ingredients:
                t["stage"] = 1
                self.report = f"#{tid} plated. Packing, you're up!"
                if self.round_num >= 2 and not self.change_done:
                    self.change_done = True
                    t["original"] = t["event"]
                    t["event"] = (t["event"] + 1) % 3
                    t["changed"] = True
                    self.reservations.pop(t["id"], None)
                    t["signal"].pop("event", None)
                    t["signal"].pop("seal", None)
                    self.report = f"#{tid}: reservation changed! Kitchen has the new event."
            else:
                self._return(t, 0, "Wrong recipe")
        elif verb == "container":
            t["container"] = val
        elif verb == "seal":
            if t["container"] == container and val == self.seals[t["event"]]:
                t["stage"] = 2
                self.report = f"#{tid} sealed. Send to the right booking."
            else:
                self._return(t, 0, "Wrong container or seal")
        elif verb in ("route", "express"):
            if verb == "express":
                self.lifts -= 1
                self.express = bool(self.lifts)
            if (self.round_num == 3 or self.upgrade == "Second lift") and verb == "route":
                t["pending"] = val
                t["ready_at"] = self.clock.now_ms() + (
                    1000 if self.reservations.get(t["id"]) == val else 3000
                )
                self.report = f"#{tid} is on the way."
            else:
                self._deliver(t, val, self.clock.now_ms())
        t["rev"] += 1

    def tick(self):
        if self.phase == Phase.ANSWERING and not self.paused:
            for t in self.tickets:
                if "pending" in t and t["ready_at"] <= min(self.clock.now_ms(), self.phase_end_ms):
                    self._deliver(t, t.pop("pending"), t["ready_at"])
                    t["rev"] += 1
                    self._bump()
        return super().tick()

    def _deliver(self, t, address, arrival):
        if address != self.routes[t["event"]]:
            self._return(t, 1, "Wrong booking")
            return
        t["stage"] = 3
        t["delivered_to"] = address
        self.delivered += 1
        self.recovered += int(bool(t["mistakes"]))
        gain = 40 if t["mistakes"] else 100
        if t["rush"] and arrival < t["rush_deadline"]:
            gain += 25
        if self.training:
            gain = 0
        self.points += gain
        self.report = f"#{t['id']} reached the {self.EVENTS[t['event']]} at {address}! +{gain}"

    def _return(self, t, stage, reason):
        t["mistakes"] += 1
        t["return_rev"] = t["rev"] + 1
        self.errors += 1
        t["stage"] = stage
        t["ready_at"] = self.clock.now_ms() + (200 if self.upgrade == "Faster oven" else 1200)
        t["container"] = None
        if stage == 0:
            t["ingredients"] = []
        t["error"] = reason
        reward = "practice" if self.training else "recover 40 points"
        self.report = f"#{t['id']} RETURN · {reason} → {self.STATIONS[stage]} · {reward}"

    def _meters(self):
        return [
            meter("Delivered", self.delivered, f"/{len(self.tickets)}", len(self.tickets)),
            meter("Shift points", self.points),
            meter("Recoveries", self.recovered),
        ]

    def private(self, pid):
        if self.investing:
            return self.public()
        rows = []
        for r in range(3):
            for t in self._mine(pid, r):
                if t["stage"] > r and r != 0:
                    continue
                dish, ingredients, container = self.RECIPES[t["dish"]]
                notes = t["signal"]
                if r == 0:
                    fact = f"{dish} · {self.EVENTS[t['event']]}" + (
                        f" · Changed from {self.EVENTS[t['original']]}" if t["changed"] else ""
                    )
                    if t["stage"] == 0:
                        fact += f" | Tray: {' → '.join(t['ingredients']) or 'empty'}"
                    if self.upgrade == "Pantry display":
                        fact += " | Recipe: " + " → ".join(ingredients)
                    if "recipe" in notes:
                        fact += " | Packing: " + notes["recipe"]
                elif r == 1:
                    fact = "Pantry: " + dish + " = " + " → ".join(ingredients) + f" · {container}"
                    if t["container"]:
                        fact += " | Selected: " + t["container"]
                    if "seal" in notes:
                        fact += " | Dispatch: " + notes["seal"]
                else:
                    fact = (
                        "Seal needed: "
                        + self.seals[t["event"]]
                        + " | Map: "
                        + ", ".join(f"{e} → {d}" for e, d in zip(self.EVENTS, self.routes))
                    )
                    if t["id"] in self.reservations:
                        fact += " | Reserved: " + self.reservations[t["id"]]
                    if "event" in notes:
                        fact += " | Kitchen: " + notes["event"]
                status = "YOUR NEXT TASK" if t in self._active(pid) else "Share this fact"
                if t["mistakes"]:
                    fact += " | " + t["error"] + " · retry"
                if self._rush(t):
                    fact += " | " + self._rush(t)
                if "pending" in t:
                    fact += " | In transit"
                rows.append(card(f"#{t['id']} · {self.STATIONS[r]}", fact, status))
        return dict(
            title=self.STATIONS[self.roles[pid]],
            description=(
                "Unscored practice · Host can skip. Service starts with fresh tickets. "
                if self.training
                else ""
            )
            + "Your station’s facts are private. Send notes, talk, and hand off orders. A returned order is still worth points.",
            meters=self._meters(),
            cards=rows or [card("Waiting for handoff", "A teammate has your next ticket.")],
        )

    def public(self):
        if self.investing:
            return dict(
                title=self.stage_title,
                description=self.prompt_text,
                cards=[card(k, v) for k, v in self.upgrades.items()],
            )
        cards = [
            card(
                f"#{t['id']}" + (" · " + self._rush(t) if self._rush(t) else ""),
                ("Delivered" if t["stage"] == 3 else self.STATIONS[t["stage"]])
                + (" · RETURN" if t["mistakes"] and t["stage"] != 3 else "")
                + (" · changed" if t["changed"] and t["stage"] != 3 else "")
                + (
                    f" · {self.pings[t['id']][0]}"
                    if t["id"] in self.pings and self.clock.now_ms() < self.pings[t["id"]][1]
                    else ""
                ),
                "✓" if t["stage"] == 3 else f"Station {t['stage']+1}",
            )
            for t in self.tickets
        ]
        return dict(
            title=self.stage_title,
            description=(self.upgrade + " · " if self.upgrade else "") + self.report,
            meters=self._meters(),
            cards=cards,
            express=self.express,
            practice=self.training,
            tickets=[
                dict(
                    id=t["id"],
                    stage=t["stage"],
                    rush=self._rush(t),
                    rev=t["rev"],
                    returnRev=t.get("return_rev"),
                    transit="pending" in t,
                    returned=t.get("error") if t["stage"] < 3 else None,
                )
                for t in self.tickets
            ],
        )

    def _narration_lines(self):
        if self.phase == Phase.REVEAL:
            return [
                f"{self.delivered} orders delivered. {self.recovered} rescues. The printer has requested a holiday."
            ]
        return []

    def finished(self):
        if self.investing:
            return super().finished()
        return self.delivered == len(self.tickets) or not self._writers()

    def finish_stage(self):
        if self.training:
            theme = self.audience_pick()
            self._open(False)
            self.last_action.clear()
            self.report = "Full service is open! Fresh orders · +100 delivered, +40 recovered."
            self._stage(theme, "Clear the ticket rail. Share your station’s facts!", self.action_ms)
            return
        if not self.investing and self.round_num < 3 and self.points >= 40:
            self.investing = True
            self.upgrades = {
                "Save earnings": "Keep all points",
                "Pantry display": "Kitchen can read recipes",
                "Faster oven": "Returns ready after 0.2s",
            }
            if self.round_num == 2:
                self.upgrades["Second lift"] = "Two instant routes in the last shift"
            self._stage(
                "Upgrade vote",
                "Spend 40 points for one shift. Most votes wins. Ties save the money.",
                10000,
            )
            return
        self.upgrade = None
        if self.investing:
            from collections import Counter

            results = Counter(self.submissions.values()).most_common()
            if (
                results
                and results[0][0] != "Save earnings"
                and (len(results) == 1 or results[0][1] > results[1][1])
            ):
                self.upgrade = results[0][0]
                self.points -= 40
            self.investing = False
        self.total_score += self.points
        self.total_delivered += self.delivered
        self.total_recovered += self.recovered
        goal = len(self.round_players) + 1
        self._finish(
            "Shift complete" if self.delivered >= goal else "Service survived",
            f"Shift: {self.delivered}/{goal} target · {self.points} points. Total: {self.total_delivered} orders, {self.total_recovered} rescues, {self.total_score} points.",
        )
