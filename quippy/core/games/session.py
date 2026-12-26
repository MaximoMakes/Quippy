"""Timed scenes. Only public cards and the requesting player's task leave the room."""

from collections import Counter
from ..types import CommandResult, Phase
from ..modes_action import option, card
from .preview import PreviewGame


def tally(values):
    return " · ".join(f"{k} × {v}" for k, v in Counter(values).most_common()) or "No votes"


def valid_paths(paths, limit):
    return (
        type(paths) == list
        and 0 < len(paths) <= limit
        and all(
            type(line) == list
            and 1 <= len(line) <= 96
            and all(
                type(pt) == list
                and len(pt) == 3
                and all(type(x) == int for x in pt)
                and all(0 <= x <= 1000 for x in pt[:2])
                and 0 <= pt[2] <= 120000
                for pt in line
            )
            for line in paths
        )
    )


class Session(PreviewGame):
    total_rounds_default = 1
    action_ms = 20000

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("reveal_ms", 12000)
        super().__init__(*args, **kwargs)

    duration = "8–12 min"
    board_kind = "studio"
    instructions = "Read your phone. Lock your choice before the timer ends."

    def setup(self):
        self.ids = self.round_players[:]
        self.points = Counter()
        self.no_points = True
        self.tasks = {}
        self.rows = []
        self.art = None
        self.locked = {}
        self.begin()

    def name(self, p):
        return self.players[p].name

    def rotate(self, p, n=1):
        return self.ids[(self.ids.index(p) + n) % len(self.ids)]

    def scene(self, title, prompt, seconds=20, rows=()):
        self.tasks = {}
        self.last_action.clear()
        self.rows = list(rows)
        self.art = None
        self.locked = {}
        if self.stage == 0:
            # ActionGame opens the first phase immediately after setup.
            self.stage = 1
            self.stage_title = title
            self.prompt_text = prompt
            self.action_ms = seconds * 1000
        else:
            self._stage(title, prompt, seconds * 1000)

    def ask(self, p, title, clue, items=(), *, text=False, draw=0, art=None, rows=()):
        self.tasks[p] = dict(
            title=title,
            description=clue,
            cards=list(rows),
            choices=[option(str(i), v) for i, v in enumerate(items)],
            write=text,
            draw=draw,
            art=art,
        )

    def everyone(self, *args, **kwargs):
        for p in self.ids:
            self.ask(p, *args, **kwargs)

    def choices(self, p):
        return [] if p in self.locked else self.tasks.get(p, {}).get("choices", [])

    def handle_player_command(self, p, cmd, data):
        if cmd != "action":
            return super().handle_player_command(p, cmd, data)
        task = self.tasks.get(p, {}) if self.phase == Phase.ANSWERING else {}
        text = data.get("text", "")
        if task.get("write") and (
            not isinstance(text, str)
            or (task.get("write") != "optional" and not text.strip())
            or len(text) > 160
            or any(0xD800 <= ord(x) <= 0xDFFF for x in text)
        ):
            return CommandResult(False, "Enter 1–160 characters.", "INVALID_TEXT")
        if task.get("draw") and not valid_paths(data.get("paths"), task["draw"]):
            return CommandResult(False, "Draw at least one stroke.", "INVALID_DRAWING")
        self.input = (
            " ".join(text.split())
            if task.get("write")
            else data.get("paths") if task.get("draw") else None
        )
        try:
            return super().handle_player_command(p, cmd, data)
        finally:
            self.input = None

    def take_action(self, p, target):
        item = self.tasks[p]["choices"][int(target)]["title"]
        self.accept(p, item, self.input)

    def accept(self, p, item, value):
        self.locked[p] = item
        self.submissions[p] = value if value is not None else item

    def finished(self):
        return bool(self.tasks) and all(
            p in self.locked or not self.players[p].connected for p in self.tasks
        )

    def private(self, p):
        if p in self.tasks and p not in self.locked:
            out = self.tasks[p].copy()
            out["draft"] = f"{self.room_code}/{self.mode_id}/{p}/{self.phase_serial}"
            out["cards"] = out["cards"] + self.rows
            return out
        return dict(
            title=self.stage_title,
            description=("Locked in. " if p in self.locked else "") + self.prompt_text,
            cards=self.rows,
            art=self.art,
        )

    def public(self):
        return dict(title=self.stage_title, description=self.prompt_text, cards=self.rows, art=self.art)

    def done(self, title, note, rows=()):
        self.stage_title = title
        self.prompt_text = note
        self.art = None
        self.rows = list(rows)
        if self.points:
            self.no_points = False
            for p in self.ids:
                self.players[p].score += self.points[p] * 100
            self.rows.extend(
                card(self.name(p), f"{self.points[p]} point{'' if self.points[p] == 1 else 's'}")
                for p in sorted(self.ids, key=lambda p: -self.points[p])
            )
        self._finish(title, note)

    def _narration_lines(self):
        return [self.result_title, self.result_note] if self.phase == Phase.REVEAL else []
