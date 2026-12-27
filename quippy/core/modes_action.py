"""Action-first party games. Server-authoritative private information, bounded state,
and deterministic, cheap simulations; no model inference in the game loop."""
from __future__ import annotations

from collections import Counter
from itertools import product
from typing import Any

from .modes_extra import _BasePartyMode
from .types import CommandResult, Phase


def option(key, title, detail=""):
    return {"id": str(key), "title": title, "detail": detail}


def meter(label, value, unit="", maximum=None):
    return {"label": label, "value": value, "unit": unit, "max": maximum}


def card(title, text, status=""):
    return {"title": title, "text": text, "status": status}


class ActionGame(_BasePartyMode):
    """Shared transport and lifecycle, not shared gameplay. All actions are
    scoped to a phase and a monotonically increasing per-player revision."""
    max_players = 12
    total_rounds_default = 3
    action_ms = 40_000
    instructions = ""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.total_rounds = self.total_rounds_default
        self.action_ms = self.answer_ms if "answer_ms" in kwargs else self.action_ms
        self.revisions = {}
        self.deadline_message = ""
        self.last_action = {}

    def _setup_round_prompt(self):
        self.revisions = {pid: 0 for pid in self.round_players}
        self.last_action = {}
        self.setup()

    def setup(self):
        raise NotImplementedError

    def _begin_round(self):
        super()._begin_round()
        if self.phase == Phase.ANSWERING:
            self.phase_duration_ms = self.action_ms
            self.phase_end_ms = self.clock.now_ms() + self.action_ms
            if self.narration_until_ms:
                self.narration_remaining_ms = self.action_ms
                # Don't hold an interactive game for a stalled audio worker.
                self.narration_until_ms = self.clock.now_ms() + 12_000

    def _set_phase(self, phase, duration_ms):
        super()._set_phase(phase, duration_ms)
        if self.narration_until_ms:
            self.narration_until_ms = self.clock.now_ms() + 12_000

    def _stage(self, title, prompt, ms=None):
        self.stage += 1
        self.stage_title = title
        self.prompt_text = prompt
        self.submissions.clear()
        self._set_phase(Phase.ANSWERING, ms or self.action_ms)

    def _finish(self, title, note, results=()):
        self.result_title, self.result_note = title, note
        self.last_results = list(results)
        self._set_phase(Phase.REVEAL, self.reveal_ms)

    def _options(self, player_id):
        return []

    def choices(self, pid):
        return []

    def take_action(self, pid, target):
        self.submissions[pid] = target

    def finish_stage(self):
        raise NotImplementedError

    def finished(self):
        return all(p.id in self.submissions for p in self._writers())

    def handle_player_command(self, pid, cmd_type, payload):
        if cmd_type != "action":
            if cmd_type in ("answer", "vote"):
                return CommandResult(False, "Use the game controls.", "UNKNOWN_COMMAND")
            return super().handle_player_command(pid, cmd_type, payload)
        if pid not in self.players or not self.players[pid].connected or pid not in self.round_players:
            return CommandResult(False, "Not an active player.", "NOT_ELIGIBLE")
        if (self.phase != Phase.ANSWERING or self.paused or self.narration_until_ms
                or self.clock.now_ms() >= self.phase_end_ms):
            return CommandResult(False, "The controls are not active.", "INVALID_PHASE")
        if payload.get("serial") != self.phase_serial or payload.get("revision") != self.revisions[pid]:
            return CommandResult(False, "That control has changed. Try again.", "STALE_PHASE")
        target = payload.get("target")
        if not isinstance(target, str) or target not in {x["id"] for x in self.choices(pid)}:
            return CommandResult(False, "That action is no longer available.", "INVALID_PICK")
        now = self.clock.now_ms()
        if pid in self.last_action and now - self.last_action[pid] < 250:
            return CommandResult(False, "Wait a moment before your next action.", "RATE_LIMIT")
        self.take_action(pid, target)
        self.revisions[pid] += 1
        self.last_action[pid] = now
        self._bump()
        return CommandResult(True)

    def handle_spectator_command(self, *args):
        return CommandResult(False, "Spectators can watch the public board.", "NOT_ELIGIBLE")

    def handle_host_command(self, actor_id, cmd_type, payload):
        result = super().handle_host_command(actor_id, cmd_type, payload)
        if result.ok and cmd_type == "configure" and "timer_mode" in payload:
            self.action_ms = self.answer_ms
        return result

    def tick(self):
        if self.phase != Phase.ANSWERING:
            return super().tick()
        if self.paused:
            return []
        now = self.clock.now_ms()
        if self.narration_until_ms:
            if now < self.narration_until_ms:
                return []
            self.complete_narration(self.phase_serial, grace=False)
        if now < self.narration_min_end_ms:
            return []
        if self.finished() or now >= self.phase_end_ms:
            self.finish_stage()
        return []

    def private(self, pid):
        return {"title": self.stage_title, "description": self.prompt_text}

    def public(self):
        return {"title": self.stage_title, "description": self.prompt_text}

    def project_for_player(self, pid):
        out = super().project_for_player(pid)
        out["gameInstructions"]=self.instructions
        if self.phase == Phase.ANSWERING and pid in self.round_players:
            out.update(screen="action", action={**self.private(pid), "choices": self.choices(pid),
                       "revision": self.revisions[pid]}, note="")
        elif self.phase == Phase.REVEAL or (self.no_points and self.phase in (Phase.SCOREBOARD,Phase.WINNER_CELEBRATION) and not self.players[pid].is_host):
            out.update(screen="action", action={**self.public(), "title": self.result_title,
                       "description": self.result_note, "choices": [], "revision": self.revisions.get(pid, 0)})
        return out

    def project_for_presentation(self):
        out = super().project_for_presentation()
        out["gameInstructions"]=self.instructions
        if self.phase != Phase.LOBBY:
            out["actionBoard"] = self.public()
            out["readyIds"] = list(self.submissions)
            if self.no_points:
                out["teamGame"]=True
            if self.mode_id != "understaffed":
                out["actionBoard"]["progress"] = f"{sum(p.id in self.submissions for p in self._writers())}/{len(self._writers())} ready"
        return out

    def project_for_host(self):
        out=super().project_for_host()
        if self.phase==Phase.ANSWERING:
            for p in out["playerStatuses"]:
                if p["status"]=="writing":p["status"]="working"
                elif p["status"]=="answered":p["status"]="ready"
        return out

    def project_for_spectator(self, sid):
        out = super().project_for_spectator(sid)
        if self.phase != Phase.LOBBY:
            out.update(screen="action", action={**self.public(), "choices": []})
        return out

    def _narration_lines(self):
        if self.phase == Phase.ANSWERING:
            return [self.stage_title + ". " + self.prompt_text]
        if self.phase == Phase.REVEAL:
            return [self.result_title, self.result_note]
        return []


class DisasterDepartmentGame(ActionGame):
    mode_id = "disaster_department"
    display_name = "Disaster Department"
    description = "Operate different departments, balance the company budget, and survive a chain of increasingly absurd emergencies."
    max_players = 8
    total_rounds_default = 5
    action_ms = 30_000
    instructions = "Talk to the other departments. Every repair has a cost. Keep cash, safety and reputation above zero."
    ROLES = ("Engineering", "Finance", "Public relations", "Logistics")
    CRISES = (
        ("The vending machines have formed a union", (4, 12, 17)),
        ("Every elevator now plays competitive jazz", (5, 16, 12)),
        ("The warehouse is full of inflatable furniture", (10, 15, 10)),
        ("An intern ordered twelve thousand rubber ducks", (14, 9, 14)),
        ("The office thermostat demands a promotion", (7, 17, 12)),
        ("A photocopier is printing fake expense reports", (13, 8, 15)),
        ("The customer support chatbot only speaks in riddles", (8, 10, 19)),
        ("The delivery drones have begun a synchronized dance", (10, 15, 10)),
    )
    ACTIONS = {
        "Engineering": (("repair", "Repair equipment", "Cash −8 · Safety +19", (-8,19,0)),
                        ("patch", "Quick patch", "Cash −2 · Safety +9 · Reputation −3", (-2,9,-3))),
        "Finance": (("loan", "Emergency loan", "Cash +18 · Reputation −7", (18,0,-7)),
                    ("audit", "Audit expenses", "Cash +9 · Safety −3", (9,-3,0))),
        "Public relations": (("apologize", "Public apology", "Cash −5 · Reputation +19", (-5,0,19)),
                             ("spin", "Optimistic press release", "Safety −5 · Reputation +10", (0,-5,10))),
        "Logistics": (("reroute", "Reroute the supply chain", "Cash −4 · Safety +10 · Reputation +8", (-4,10,8)),
                      ("liquidate", "Sell surplus stock", "Cash +11 · Safety −4 · Reputation −3", (11,-4,-3))),
    }

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.no_points = True
        self.health = [0,0,0]

    def setup(self):
        if self.round_num == 1:
            self.health = [65,65,65]
            self.crises = self.rng.sample(self.CRISES, len(self.CRISES))
            self.survived = 0
        self.roles = {p: self.ROLES[(i+self.round_num-1)%4] for i,p in enumerate(self.round_players)}
        self.crisis, self.damage = self.crises[(self.round_num-1)%len(self.crises)]
        self.stage_title = f"Crisis {self.round_num}: {self.crisis}"
        self.prompt_text = "Coordinate a response. Every department gets one decision."
        self.report = []

    def choices(self, pid):
        if pid in self.submissions:
            return []
        return [option(k, t, d) for k,t,d,_ in self.ACTIONS[self.roles[pid]]]

    def private(self, pid):
        role = self.roles[pid]
        # Different departments see different forecasts; they must communicate.
        idx = {"Finance":0,"Engineering":1,"Public relations":2,"Logistics":1}[role]
        return {"title":role, "description":f"Private forecast: {('cash','safety','reputation')[idx]} will fall by {self.damage[idx]} before your response. Discuss with the team.",
                "meters":self._meters(), "cards":[card("Incident",self.crisis)]}

    def _meters(self):
        return [meter(k,v,"/100",100) for k,v in zip(("Cash","Safety","Reputation"),self.health)]

    def public(self):
        return {"title":self.stage_title,"description":self.prompt_text,"meters":self._meters(),
                "cards":self.report or [card(self.players[p].name, self.roles[p], "Ready" if p in self.submissions else "Responding") for p in self.round_players]}

    def finish_stage(self):
        delta = [-d for d in self.damage]
        # Normalize larger teams: all contributions count, but no trivial eight-player boost.
        counts = Counter(self.roles.values())
        for p in self.round_players:
            action = self.submissions.get(p)
            match = next((x for x in self.ACTIONS[self.roles[p]] if x[0]==action),None)
            if match:
                self.report.append(card(self.roles[p],match[1],self.players[p].name))
                for i,d in enumerate(match[3]):
                    delta[i] += d / counts[self.roles[p]]
            else:
                self.report.append(card(self.roles[p],"No response",self.players[p].name))
        self.health = [max(0,min(100,round(v+d))) for v,d in zip(self.health,delta)]
        if min(self.health)>0:
            self.survived += 1
        else:
            self.total_rounds = self.round_num
        title = "Company survived the incident!" if min(self.health)>0 else "Company collapsed!"
        self._finish(title, f"{self.survived} crises survived. " + ", ".join(f"{k} {v}/100" for k,v in zip(("cash","safety","reputation"),self.health)))

    def handle_host_command(self, actor_id, cmd_type, payload):
        if cmd_type == "start" and self.phase == Phase.LOBBY and (actor_id=="__host__" or (actor_id in self.players and self.players[actor_id].is_host)):
            self.total_rounds = self.total_rounds_default
        return super().handle_host_command(actor_id,cmd_type,payload)


class LooseEndsGame(ActionGame):
    mode_id = "loose_ends"
    display_name = "Loose Ends"
    description = "Investigate a fictional mystery by sharing private evidence, then reconstruct the suspect, motive and location."
    min_players = 3
    max_players = 10
    action_ms = 35_000
    instructions = "Share evidence or keep it private. Solve all three parts of the case for a bonus."
    SUSPECTS = ("The curator", "The janitor", "The magician", "The pastry chef")
    MOTIVES = ("A publicity stunt", "A lost bet", "A mistaken delivery")
    PLACES = ("The archive", "The rooftop", "The cafeteria")
    CASES = ("The museum's golden rubber duck vanished.", "The mayor's ceremonial hat was replaced by a turnip.",
             "The city's prize-winning plant disappeared.", "Someone swapped an award trophy for a garden gnome.",
             "A valuable collection of novelty mugs went missing.")

    def setup(self):
        self.case = self.rng.choice(self.CASES)
        self.solution = tuple(self.rng.randrange(len(xs)) for xs in (self.SUSPECTS,self.MOTIVES,self.PLACES))
        # Each line excludes one candidate in exactly one dimension; all exclusions uniquely determine the answer.
        clues = []
        for axis, values in enumerate((self.SUSPECTS,self.MOTIVES,self.PLACES)):
            for i,label in enumerate(values):
                if i != self.solution[axis]:
                    clues.append((axis, i, (f"Security footage clears {label.lower()}.",f"Records rule out {label.lower()}.",f"A search ruled out {label.lower()}.")[axis]))
        self.rng.shuffle(clues)
        self.evidence = {pid:[] for pid in self.round_players}
        for i, clue in enumerate(clues):
            self.evidence[self.round_players[i%len(self.round_players)]].append(clue)
        # Extra players get duplicate evidence rather than empty turns.
        for i,pid in enumerate(self.round_players):
            if not self.evidence[pid]:
                self.evidence[pid].append(clues[i%len(clues)])
        self.revealed = []
        self.shared = set()
        self.stage_title = "Investigate"
        self.prompt_text = self.case + " Share your evidence or keep it secret."
        self.report = []

    def choices(self, pid):
        if pid in self.submissions:
            return []
        if self.stage == 0:
            return [option("share","Publish all your evidence","Everyone can now use your clues."), option("hide","Keep evidence private","Try to beat the other detectives.")]
        return [{**option(f"{a}:{b}:{c}",self.SUSPECTS[a],f"{self.MOTIVES[b]} · {self.PLACES[c]}"), "fields":[self.SUSPECTS[a],self.MOTIVES[b],self.PLACES[c]]}
                for a,b,c in product(range(4),range(3),range(3))]

    def private(self,pid):
        return {"title":self.stage_title,"description":self.case + (" · Confer with the group." if self.stage==0 else " · Choose the complete reconstruction."),
                "cards":[card("Your evidence",x[2]) for x in self.evidence[pid]]+[card("Public evidence",x[2]) for x in self.revealed]}

    def public(self):
        return {"title":self.stage_title,"description":self.case,
                "cards":self.report or [card("Recovered evidence",x[2]) for x in self.revealed] or [card("Case file","Private evidence is on your phones.")],
                "meters":[meter("Evidence published",len(self.revealed),"/7",7)]}

    def finish_stage(self):
        if self.stage == 0:
            self.shared = {p for p,v in self.submissions.items() if v=="share"}
            self.revealed = list(dict.fromkeys(x for p in self.round_players if p in self.shared for x in self.evidence[p]))
            self._stage("Reconstruct the crime", self.case+" Identify the suspect, motive and location.",45_000)
            return
        a,b,c = self.solution
        truth = f"{self.SUSPECTS[a]} · {self.MOTIVES[b]} · {self.PLACES[c]}"
        self.report = [card("Case solved",truth)]
        results=[]
        for p in self.round_players:
            guess = self.submissions.get(p)
            correct = sum(int(x)==y for x,y in zip(guess.split(":"),self.solution)) if guess else 0
            points = 100*correct + (150 if correct==3 else 0) + (30 if p in self.shared else 0)
            self.players[p].score += points
            label = f"{correct}/3 correct · +{points} points"
            self.report.append(card(self.players[p].name,label))
            results.append({"id":p,"author":self.players[p].name,"text":label,"points":points,"votes":0})
        self._finish("The truth is out",truth,results)


class DealRoomGame(ActionGame):
    mode_id = "deal_room"
    display_name = "The Deal Room"
    description = "A volatile market, secret asset objectives, simultaneous sealed auctions and negotiated asset transfers."
    max_players = 10
    total_rounds_default = 4
    instructions = "Buy, sell and bid on ridiculous assets. Your private objective makes one kind of asset more valuable at the end."
    ASSETS = ("Potato farms","Luxury cardboard","Moon real estate")
    action_ms = 30_000

    def setup(self):
        if self.round_num == 1:
            self.cash = {p:100 for p in self.players}
            self.holdings = {p:[1,1,1] for p in self.players}
            self.goals = {p:self.rng.randrange(3) for p in self.players}
            self.prices = [15,22,30]
        if self.round_num==1:
            self.next_event=(self.rng.randrange(3),self.rng.choice((-8,-5,6,10)))
        self.event_asset,change = self.next_event
        self.next_event=(self.rng.randrange(3),self.rng.choice((-8,-5,6,10)))
        self.prices[self.event_asset] = max(5,self.prices[self.event_asset]+change)
        self.event = f"{self.ASSETS[self.event_asset]} {'surge' if change>0 else 'crash'} {abs(change)} credits."
        self.auction = self.rng.randrange(3)
        self.report = []
        self.stage_title = "Trading floor"
        self.prompt_text = self.event+" Buy or sell a share, or hold your cash."

    def choices(self,pid):
        if pid in self.submissions:
            return []
        if self.stage==0:
            opts=[option("hold","Hold","Make no market trade.")]
            for i,a in enumerate(self.ASSETS):
                if self.cash[pid]>=self.prices[i]:
                    opts.append(option(f"buy:{i}",f"Buy {a}",f"Pay {self.prices[i]} credits"))
                if self.holdings[pid][i]>0:
                    opts.append(option(f"sell:{i}",f"Sell {a}",f"Receive {self.prices[i]} credits"))
            return opts
        if self.stage==1:
            # Negotiations happen verbally. Reciprocal choices execute simultaneously.
            opts=[option("pass","Pass","Keep your current portfolio.")]
            for other in self.round_players:
                if other==pid or not self.players[other].connected:
                    continue
                for i,a in enumerate(self.ASSETS):
                    if self.holdings[pid][i]>0 and self.cash[other]>=self.prices[i]:
                        opts.append(option(f"offer:{other}:{i}",f"Offer {a} to {self.players[other].name}",f"{self.prices[i]} credits if they accept"))
                    if self.holdings[other][i]>0 and self.cash[pid]>=self.prices[i]:
                        opts.append(option(f"accept:{other}:{i}",f"Buy {a} from {self.players[other].name}",f"{self.prices[i]} credits if they offer"))
            return opts
        return [option("pass","Pass","Save your money.")] + [
            option(f"bid:{n}",f"Bid {n} credits",f"One share of {self.ASSETS[self.auction]}")
            for n in sorted({max(5,self.prices[self.auction]+d) for d in (-8,0,8,16)}) if self.cash[pid]>=n]

    def _market(self):
        return [meter(a,n," credits") for a,n in zip(self.ASSETS,self.prices)]

    def private(self,pid):
        info=[card("Secret objective",f"Each {self.ASSETS[self.goals[pid]]} share earns +12 credits at game end."),
              card("Your portfolio"," · ".join(f"{n} {a}" for a,n in zip(self.ASSETS,self.holdings[pid])))]
        if self.round_num<self.total_rounds and self.goals[pid]==self.next_event[0]:
            info.append(card("Private analyst tip",f"{self.ASSETS[self.next_event[0]]} {'rise' if self.next_event[1]>0 else 'fall'} next round."))
        return {"title":self.stage_title,"description":self.prompt_text,
                "meters":[meter("Cash",self.cash[pid]," credits")]+self._market(),"cards":info}

    def public(self):
        return {"title":self.stage_title,"description":self.prompt_text,"meters":self._market(),
                "cards":self.report or [card("Market bulletin",self.event)]}

    def finish_stage(self):
        if self.stage==0:
            for p,v in self.submissions.items():
                if v=="hold":continue
                action,raw=v.split(":");i=int(raw);amount=self.prices[i]
                direction=1 if action=="buy" else -1
                self.cash[p]-=direction*amount;self.holdings[p][i]+=direction
            self._stage("Private deals","Negotiate out loud, then select matching offers. Unmatched offers expire.")
            return
        if self.stage==1:
            for p,v in self.submissions.items():
                if not v.startswith("offer:"): continue
                _,other,raw=v.split(":");i=int(raw)
                if self.submissions.get(other)!=f"accept:{p}:{i}":continue
                self.cash[p]+=self.prices[i];self.cash[other]-=self.prices[i]
                self.holdings[p][i]-=1;self.holdings[other][i]+=1
                self.report.append(card("Deal executed",f"{self.players[p].name} → {self.players[other].name}: {self.ASSETS[i]}"))
            self._stage("Sealed auction",f"Bid privately on one share of {self.ASSETS[self.auction]}. Highest bid pays their own bid and wins.")
            return
        bids=[(int(v.split(":")[1]),p) for p,v in self.submissions.items() if v.startswith("bid:")]
        if bids:
            best=max(n for n,_ in bids)
            winner=self.rng.choice([p for n,p in bids if n==best])
            self.cash[winner]-=best;self.holdings[winner][self.auction]+=1
            self.report.append(card("Auction winner",f"{self.players[winner].name} paid {best} credits for {self.ASSETS[self.auction]}."))
        else:
            self.report.append(card("Auction closed","No bidders."))
        results=[]
        for p in self.players:
            wealth=self.cash[p]+sum(n*price for n,price in zip(self.holdings[p],self.prices))
            if self.round_num==self.total_rounds:
                wealth+=12*self.holdings[p][self.goals[p]]
            self.players[p].score=wealth
            self.report.append(card(self.players[p].name,f"{wealth} credits",f"{self.cash[p]} cash"))
            results.append({"id":p,"author":self.players[p].name,"text":f"Portfolio: {wealth} credits","points":wealth,"votes":0})
        self._finish("Market closed","Portfolio wealth determines the ranking. Secret asset bonuses apply at the final close.",results)


class BlackBoxGame(ActionGame):
    mode_id = "black_box"
    display_name = "Black Box"
    description = "Run limited experiments on a mysterious machine, compare public results and deduce its secret rule."
    min_players = 2
    max_players = 12
    action_ms = 55_000
    instructions = "Every experiment is public. You get four tests and one guess per machine."
    COLORS = ("Red","Blue","Green")
    SHAPES = ("Circle","Square","Triangle")
    RULES = (
        ("Red inputs",lambda a,b:a==0),
        ("Blue inputs",lambda a,b:a==1),
        ("Circles",lambda a,b:b==0),
        ("Triangles",lambda a,b:b==2),
        ("Red circles or blue squares or green triangles",lambda a,b:a==b),
        ("Everything except matching color and shape indices",lambda a,b:a!=b),
        ("Blue or square, but not both",lambda a,b:(a==1)!=(b==1)),
        ("Red or triangle",lambda a,b:a==0 or b==2),
    )

    def setup(self):
        if self.round_num==1 or not self.rule_deck:
            self.rule_deck=self.rng.sample(range(len(self.RULES)),len(self.RULES))
        self.rule = self.rule_deck.pop()
        self.tests = {}
        self.used = Counter()
        self.stage_title = "Experiment chamber"
        self.prompt_text = "Select inputs to discover the hidden rule. Lock in exactly one hypothesis."
        self.report=[]

    def choices(self,pid):
        if pid in self.submissions:return []
        opts=[]
        if self.used[pid]<4:
            opts=[option(f"test:{a}:{b}",f"Test {self.COLORS[a]} {self.SHAPES[b]}",f"{4-self.used[pid]} tests left")
                  for a,b in product(range(3),range(3)) if (a,b) not in self.tests]
        return opts+[option(f"guess:{i}",name,"Lock hypothesis (irreversible)") for i,(name,_) in enumerate(self.RULES)]

    def take_action(self,pid,target):
        parts=target.split(":")
        if parts[0]=="test":
            a,b=map(int,parts[1:])
            self.tests[(a,b)]=self.RULES[self.rule][1](a,b)
            self.used[pid]+=1
        else:self.submissions[pid]=int(parts[1])

    def _board_cards(self):
        return [card(f"{self.COLORS[a]} {self.SHAPES[b]}","PASS" if v else "FAIL","Good" if v else "Bad") for (a,b),v in self.tests.items()]

    def private(self,pid):
        return {"title":self.stage_title,"description":self.prompt_text,
                "meters":[meter("Your experiments",self.used[pid],"/4",4)],
                "cards":self._board_cards()+([card("Hypothesis locked","Wait for everyone else.")] if pid in self.submissions else [])}

    def public(self):
        return {"title":self.stage_title,"description":self.prompt_text,"cards":self.report or self._board_cards() or [card("Awaiting experiments","Use your phone to test an input.")]}

    def finish_stage(self):
        correct=self.RULES[self.rule][0]
        self.report=[card("Secret rule",correct)]+self._board_cards()
        results=[]
        for p in self.round_players:
            won=self.submissions.get(p)==self.rule
            score=200+25*(4-self.used[p]) if won else 0
            self.players[p].score+=score
            self.report.append(card(self.players[p].name,f"{'Correct' if won else 'Not solved'} · +{score} points"))
            results.append({"id":p,"author":self.players[p].name,"text":"Correct" if won else "Not solved","points":score,"votes":0})
        self._finish("Machine decoded",correct,results)


class UnderstaffedGame(ActionGame):
    mode_id = "understaffed"
    display_name = "Understaffed"
    description = "Run a chaotic service counter together: prepare the correct recipes, pack orders and hand them off under the clock."
    min_players = 3
    max_players = 8
    action_ms = 50_000
    total_rounds_default = 3
    instructions = "Workstations hand orders to each other. Read tickets, select the correct action, and clear as many as possible."
    STATIONS=("Kitchen","Packing","Dispatch")
    MENU=("Cosmic noodles","Moon toast","Emergency soup","Left-handed sandwich")
    SIDES=("Sauce","Napkin","Spoon")
    DEST=("Table A","Table B","Takeout")

    def __init__(self,*a,**kw):
        super().__init__(*a,**kw)
        self.no_points=True

    def setup(self):
        if self.round_num==1:
            self.total_delivered=0
            self.total_errors=0
        self.roles={p:self.STATIONS[(i+self.round_num-1)%3] for i,p in enumerate(self.round_players)}
        self.tickets=[{"id":i+1,"meal":self.rng.randrange(4),"side":self.rng.randrange(3),"dest":self.rng.randrange(3),"step":0} for i in range(6+self.round_num)]
        self.errors=0
        self.blocked_until={}
        self.delivered=0
        self.stage_title="Service is open"
        self.prompt_text="Clear the order queue. Communicate across workstations."
        self.report=[]

    def _visible(self):
        return [t for t in self.tickets if t["step"]<3][:4]

    def _required(self,t):
        st=t["step"]
        return (self.MENU,self.SIDES,self.DEST)[st],(t["meal"],t["side"],t["dest"])[st]

    def _eligible(self,pid,t):
        role=self.STATIONS[t["step"]]
        staffed=any(self.players[p].connected and role==r for p,r in self.roles.items())
        return self.roles[pid]==role or not staffed

    def choices(self,pid):
        if self.clock.now_ms()<self.blocked_until.get(pid,0):
            return []
        opts=[]
        for t in self._visible():
            if self._eligible(pid,t):
                values,correct=self._required(t)
                for i,v in enumerate(values):
                    opts.append(option(f"{t['id']}:{t['step']}:{i}",f"#{t['id']} · {v}",self.STATIONS[t["step"]]))
        return opts

    def take_action(self,pid,target):
        tid,step,choice=map(int,target.split(":"))
        t=self.tickets[tid-1]
        _,correct=self._required(t)
        if choice!=correct:
            self.errors+=1
            self.blocked_until[pid]=self.clock.now_ms()+1800
            self.report=[card("Wrong item",f"{self.players[pid].name} misread ticket #{tid}. Station briefly blocked.")]
            return
        t["step"]+=1
        if t["step"]==3:
            self.delivered+=1
            self.report=[card("Order delivered",f"Ticket #{tid} reached {self.DEST[t['dest']]}.")]

    def finished(self):
        return self.delivered==len(self.tickets) or not self._writers()

    def _ticket_cards(self,pid=None):
        rows=[]
        for t in self._visible():
            if pid is not None and not self._eligible(pid,t):continue
            st=t["step"]
            values,correct=self._required(t)
            rows.append(card(f"Order #{t['id']} · {self.STATIONS[st]}",values[correct] if pid is not None else self.MENU[t["meal"]],self.STATIONS[st]))
        return rows

    def _meters(self):
        return [meter("Delivered",self.delivered,f"/{len(self.tickets)}",len(self.tickets)),meter("Errors",self.errors)]

    def private(self,pid):
        return {"title":self.roles[pid],"description":"Read each ticket and choose the correct item. Help unstaffed stations when needed.","meters":self._meters(),
                "cards":([card("Station blocked","Incorrect item. Wait briefly before retrying.")] if self.clock.now_ms()<self.blocked_until.get(pid,0) else []) + (self._ticket_cards(pid) or [card("Waiting for handoff","Your colleagues are working on the next order.")])+self.report}

    def public(self):
        return {"title":self.stage_title,"description":self.prompt_text,"meters":self._meters(),"cards":self.report if self.phase in (Phase.REVEAL,Phase.SCOREBOARD,Phase.WINNER_CELEBRATION) else self._ticket_cards()+self.report}

    def finish_stage(self):
        self.total_delivered+=self.delivered
        self.total_errors+=self.errors
        self.report=[card("Service review",f"{self.total_delivered} orders delivered · {self.total_errors} mistakes across all shifts.")]
        self._finish("Service closed",f"Delivered {self.delivered}/{len(self.tickets)} orders with {self.errors} mistakes.")

class HiveMindGame(ActionGame):
    mode_id = "hive_mind"
    display_name = "Hive Mind"
    description = "Make a secret choice with a hidden incentive, then predict exactly how many of your friends made the same choice."
    max_players = 16
    total_rounds_default = 5
    action_ms = 22_000
    instructions = "Decide what you would do, then predict the crowd. Your secret incentive rewards being popular or unusual."
    PROMPTS=(
        ("Which absurd superpower would you take?",("Always find parking","Speak to pigeons","Perfectly toast bread","Freeze time for one second")),
        ("Where would you hide during an awkward party?",("Kitchen","Bathroom","Balcony","Under a table")),
        ("What would you bring to a remote island?",("Solar radio","A very large blanket","A box of tools","An inflatable boat")),
        ("Choose a terrible official mascot.",("An angry spoon","A sleepy shark","A suspicious mushroom","A worried sock")),
        ("Which suspicious business would you invest in?",("Rent-a-cloud","Luxury tap water","Personal applause service","Executive crayons")),
        ("Which room would you investigate first in a haunted mansion?",("Library","Basement","Ballroom","Attic")),
        ("What should become an Olympic sport?",("Competitive napping","Parallel parking","Speed folding","Shopping cart slalom")),
        ("Which fictional luxury would you order?",("Self-ironing pajamas","A talking fridge","A cinematic wind machine","Breakfast delivery by robot")),
    )

    def setup(self):
        if self.round_num==1:
            self.deck=self.rng.sample(self.PROMPTS,len(self.PROMPTS))
        self.question,self.answers=self.deck[(self.round_num-1)%len(self.deck)]
        self.incentive={p:self.rng.choice(("popular","unusual")) for p in self.round_players}
        self.picks={}
        self.report=[]
        self.stage_title="Secret decision"
        self.prompt_text=self.question

    def choices(self,pid):
        if pid in self.submissions:return []
        if self.stage==0:
            return [option(i,a,"Choose privately") for i,a in enumerate(self.answers)]
        if pid not in self.picks:return []
        return [option(i,str(i),"other players chose the same answer") for i in range(len(self.picks))]

    def finished(self):
        return super().finished() if self.stage==0 else all(p.id in self.submissions for p in self._writers() if p.id in self.picks)

    def private(self,pid):
        return {"title":self.stage_title,
                "description":self.question if self.stage==0 else f"You chose {self.answers[self.picks[pid]]}. How many OTHER players chose it?" if pid in self.picks else "You missed the decision.",
                "cards":[card("Secret incentive","Earn 100 bonus points for choosing a most popular answer." if self.incentive[pid]=="popular" else "Earn 100 bonus points for choosing a least popular answer among the answers actually chosen.")]}

    def public(self):
        return {"title":self.stage_title,"description":self.question,"cards":self.report or [card(a,"Secret choice") for a in self.answers]}

    def finish_stage(self):
        if self.stage==0:
            self.picks={p:int(v) for p,v in self.submissions.items()}
            self._stage("Read the room","Predict how many other players chose your answer.",20_000)
            return
        counts=Counter(self.picks.values())
        self.report=[card(a,f"{counts[i]} players") for i,a in enumerate(self.answers)]
        results=[]
        for p,pick in self.picks.items():
            n=counts[pick]-1
            guess=self.submissions.get(p)
            points=max(0,200-65*abs(int(guess)-n)) if guess is not None else 0
            if (self.incentive[p]=="popular" and counts[pick]==max(counts.values())) or (self.incentive[p]=="unusual" and counts[pick]==min(counts.values())):
                points+=100
            self.players[p].score+=points
            self.report.append(card(self.players[p].name,f"{self.answers[pick]} · predicted {guess if guess is not None else '—'}, actual {n} · +{points} points"))
            results.append({"id":p,"author":self.players[p].name,"text":self.answers[pick],"points":points,"votes":0})
        self._finish("The room has spoken","Exact predictions earn 200 points; secret incentives earn up to 100 more.",results)

ALL_ACTION_MODES=(DisasterDepartmentGame,LooseEndsGame,DealRoomGame,BlackBoxGame,UnderstaffedGame,HiveMindGame)
