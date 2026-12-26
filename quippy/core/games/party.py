"""Three write-or-draw games that build on what the other players made."""
from .session import Session, card


class Contest(Session):
    """Anonymous final ballot: 1 point a vote, 2 more for a clean sweep."""
    max_players = 12
    duration = "4–6 min"

    def audience_menu(self):
        return ()

    def private(self, p):
        out = super().private(p)
        if self.stage_title == "Vote" and out.get("choices") and not out["cards"][0].get("art"):
            out["cards"] = []  # The buttons already show every entry.
        return out

    def ballot(self, entries, art=False):
        self.entries = list(entries.items())
        self.rng.shuffle(self.entries)
        label = (lambda i, v: f"Exhibit {i}") if art else (lambda i, v: f"{i}. {v}")
        self.labels = {label(i, v): p for i, (p, v) in enumerate(self.entries, 1)}
        rows = [dict(card(label(i, v), ""), art=[v, []]) if art else card(label(i, v), "")
                for i, (p, v) in enumerate(self.entries, 1)]
        self.scene("Vote", "Which one destroys the room?", 25, rows)
        for voter in self.ids:
            items = [k for k, owner in self.labels.items() if owner != voter]
            if items:
                self.ask(voter, "Pick the winner", "Not your own.", items)

    def crown(self):
        won = [self.labels[x] for x in self.locked.values() if x in self.labels]
        for p in won:
            self.points[p] += 1
        if not won:
            return self.done("Silence.", "Nobody voted. Brutal.")
        best = max(won, key=won.count)
        eligible = sum(p != best for p in self.ids)
        sweep = won.count(best) == eligible and eligible > 1
        if sweep:
            self.points[best] += 2
        value = dict(self.entries)[best]
        line = value if isinstance(value, str) else f"{self.name(best)} drew it."
        if isinstance(value, str) and self.mode_id != "court_of_quippy":
            line = f"{self.name(best)}: {value}"
        rows = [] if isinstance(value, str) else [dict(card("Winning sketch", self.name(best)), art=[value, []])]
        self.done("TOTAL WIPEOUT!" if sweep else "We have a winner!", line, rows)

    def written(self, fallback):
        # Missing answers get a stock line so a slow phone never stalls the joke.
        return {p: self.submissions.get(p) or self.rng.choice(fallback) for p in self.ids}


class CursedNews(Contest):
    mode_id = "quippy_news"
    display_name = "Cursed Teleprompter"
    description = "Someone else's nonsense is on your teleprompter. Report it with a straight face."
    stories = ["Scientists confirm {} is now legal tender", "Town elects {} as mayor",
               "Nation runs out of {}", "Wedding ruined by {}", "Police baffled by {}"]

    def begin(self):
        self.scene("Feed the prompter", "Write a ridiculous thing. It will haunt someone.", 30)
        self.everyone("Name a ridiculous thing", "Example: a damp accordion", ["Send it"], text=True)

    def finish_stage(self):
        if self.stage == 1:
            things = self.written(["a haunted ham", "Gary's left shoe", "forty moist geese"])
            self.headline = {p: self.rng.choice(self.stories).format(things[self.rotate(p, -1)]) for p in self.ids}
            self.scene("Live on air", "Give the eyewitness quote.", 40)
            for p in self.ids:
                self.ask(p, self.headline[p], "What did the witness say?", ["Go live"], text=True)
        elif self.stage == 2:
            quotes = self.written(["No comment. I am mostly soup.", "I only came for the snacks."])
            self.ballot({p: f"{self.headline[p]}. “{quotes[p]}”" for p in self.ids})
        else:
            self.crown()


class PettyCourt(Contest):
    mode_id = "court_of_quippy"
    display_name = "Petty Court"
    description = "Accuse a friend of something tiny. They get six words to save themselves."

    def begin(self):
        self.scene("File a complaint", "What petty crime did they commit?", 30)
        for p in self.ids:
            self.ask(p, f"{self.name(self.rotate(p))} is guilty of…", "Keep it petty.", ["File it"], text=True)

    def finish_stage(self):
        if self.stage == 1:
            filed = self.written(["breathing with attitude", "replying “k”", "microwaving fish"])
            self.charge = {p: filed[self.rotate(p, -1)] for p in self.ids}
            self.alibi = {}
            self.scene("Six-word alibi", "Six words. No more. Good luck.", 35)
            for p in self.ids:
                self.ask(p, "Charge: " + self.charge[p], "Defend yourself in six words.", ["Plead"], text=True)
        elif self.stage == 2:
            pleas = self.written(["I plead the fifth slice.", "It was my evil twin."])
            self.ballot({p: f"{self.name(p)}, for {self.charge[p]}: “{' '.join(pleas[p].split()[:6])}”"
                         for p in self.ids})
        else:
            self.crown()


class Mugshot(Contest):
    mode_id = "the_defendant"
    display_name = "Worst Witness"
    description = "Give a useless description. Someone has to draw the suspect from it."

    def begin(self):
        self.scene("You saw something", "Describe the suspect. Be unhelpful.", 30)
        self.everyone("Describe the suspect", "Example: tall, furious, smells of Tuesday", ["Report"], text=True)

    def finish_stage(self):
        if self.stage == 1:
            seen = self.written(["mostly elbows", "a moustache with a man attached"])
            self.scene("Sketch artist", "Draw exactly what the witness said.", 60)
            for p in self.ids:
                self.ask(p, "Draw: " + seen[self.rotate(p, -1)], "No pressure. It's only evidence.",
                         ["Submit sketch"], draw=20)
        elif self.stage == 2:
            self.ballot({p: self.submissions.get(p, []) for p in self.ids}, art=True)
        else:
            self.crown()
