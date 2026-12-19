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
    RECIPES = (("Bowl", ("Mushroom", "Pepper"), "Tub"), ("Star", ("Cheese", "Lime"), "Box"),
               ("Moon", ("Lime", "Mushroom"), "Bag"), ("Square", ("Pepper", "Cheese"), "Box"))
    INGREDIENTS = ("Mushroom", "Pepper", "Cheese", "Lime")
    CONTAINERS = ("Tub", "Box", "Bag")
    SEALS = ("Striped", "Dotted", "Plain")
    PLACES = ("Roof", "Ballroom", "Loading bay")
    EVENTS = ("Wedding", "Retirement", "Birthday")

    def setup(self):
        if self.round_num == 1:
            self.total_score = self.total_delivered = self.total_recovered = 0
            self.upgrade = None
        self.roles = {pid: (i + self.round_num - 1) % 3 for i, pid in enumerate(self.round_players)}
        self.lanes = [[pid for pid in self.round_players if self.roles[pid] == r] for r in range(3)]
        self.routes = self.rng.sample(list(self.PLACES), 3)
        self.seals = self.rng.sample(list(self.SEALS), 3)
        self.tickets = []
        self.points = self.delivered = self.recovered = self.errors = 0
        self.report = "All stations ready."
        self.change_done = False
        self.training = self.round_num == 1
        self.upgrade_vote = False
        self.upgrade_picks = {}
        self.express = self.round_num == 3 or self.upgrade == "Extra lift"
        self.pings = {}
        self.last_signal = {}
        self.stage_title = ("Guided opening", "Changed reservation", "Double booking")[self.round_num - 1]
        self.prompt_text = "Follow the ticket rail. Share the facts on your phone; only your station can make its own decision."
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
            self.phase_end_ms=self.clock.now_ms()+20_000
            self.phase_duration_ms=20_000

    def _new_ticket(self, stage, starting_owner=None):
        i = len(self.tickets)
        owners = [lane[i % len(lane)] for lane in self.lanes]
        if starting_owner is not None:
            owners[stage] = starting_owner
        self.tickets.append(dict(id=i+1, rev=0, stage=stage, dish=self.rng.randrange(4),
                                 event=self.rng.randrange(3), owners=owners, ingredients=[],
                                 container=None, mistakes=0, rush=bool(i % 3 == 2), changed=False,
                                 signal={}, ready_at=0, delivered_to=None,
                                 rush_deadline=self.clock.now_ms()+45_000))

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
            own = [t for t in self._mine(pid,r) if t["stage"] == r]
            if own:
                result.append(own[0])
        return result

    def _choice(self, t, verb, val, title, detail):
        return {**option(f"{t['id']}:{t['rev']}:{verb}:{val}", title, detail),
                "group": f"Ticket #{t['id']} · {self.STATIONS[t['stage']]}", "ticketId": t["id"], "ticketRevision": t["rev"]}

    def choices(self, pid):
        if self.upgrade_vote:
            return [] if pid in self.submissions else [option("upgrade:"+x,x,"Next shift") for x in ("Extra lift","Faster packing","Pantry display")]
        out = []
        for t in self._active(pid):
            if self.clock.now_ms() < t["ready_at"]:
                continue
            stage = t["stage"]
            if stage == 0:
                if len(t["ingredients"]) < 2:
                    for v in self.INGREDIENTS:
                        out.append(self._choice(t,"ingredient",v,v,"Add ingredient"))
                if t["ingredients"]:
                    out.append(self._choice(t,"undo","1","Undo","Remove last ingredient"))
                if len(t["ingredients"]) == 2:
                    out.append(self._choice(t,"plate","1","Plate order","Send to packing"))
            elif stage == 1:
                if t["container"] is None:
                    for v in self.CONTAINERS:
                        out.append(self._choice(t,"container",v,v,"Choose container"))
                else:
                    out.append(self._choice(t,"undo","1","Change container","Before sealing"))
                    for v in self.SEALS:
                        out.append(self._choice(t,"seal",v,v,"Seal and send"))
            else:
                for v in self.PLACES:
                    out.append(self._choice(t,"route",v,v,"Send order"))
                if self.express:
                    for v in self.PLACES:
                        out.append(self._choice(t,"express",v,"Express to "+v,"One lift · correct booking still required"))
        # The sender's private fact becomes a limited, persistent ticket note.
        # Only one note of each type per ticket; each lane has a signal action.
        for r,key,title in ((0,"event","Share event & dish"),(1,"recipe","Share pantry key"),(2,"seal","Share seal")):
            for t in self._mine(pid,r):
                if key not in t["signal"] and t["stage"] <= (2 if r==0 else 1 if r==1 else 2):
                    if self.clock.now_ms() - self.last_signal.get(pid,-4000) >= 750:
                        out.append(self._choice(t,"signal",key,f"#{t['id']} · {title}","Send note to the relevant station"))
                    break
        return out

    def take_action(self,pid,target):
        if self.upgrade_vote:
            self.submissions[pid]=target.split(":",1)[1]; return
        tid,rev,verb,val=target.split(":",3)
        t=self.tickets[int(tid)-1]
        dish,ingredients,container=self.RECIPES[t["dish"]]
        if verb=="signal":
            t["signal"][val]={"event":f"{self.EVENTS[t['event']]} · {dish}",
                              "recipe":f"{' → '.join(ingredients)} · {container}",
                              "seal":self.seals[t["event"]]}[val]
            self.last_signal[pid]=self.clock.now_ms()
            self.pings[t["id"]]=(f"{self.STATIONS[self.roles[pid]]} sent a note",self.clock.now_ms()+4000)
            return
        elif verb=="ingredient":
            t["ingredients"].append(val)
        elif verb=="undo":
            if t["stage"]==0:t["ingredients"].pop()
            else:t["container"]=None
        elif verb=="plate":
            if tuple(t["ingredients"]) == ingredients:
                t["stage"]=1
                self.report=f"#{tid} plated. Packing, you're up!"
                if self.round_num>=2 and not self.change_done:
                    self.change_done=True
                    t["event"]=(t["event"]+1)%3
                    t["changed"]=True
                    t["signal"].pop("event",None)
                    t["signal"].pop("seal",None)
                    self.report=f"#{tid}: reservation changed! Kitchen has the new event."
            else:
                self._return(t,0,"Wrong recipe")
        elif verb=="container":
            t["container"]=val
        elif verb=="seal":
            if t["container"]==container and val==self.seals[t["event"]]:
                t["stage"]=2
                self.report=f"#{tid} sealed. Send to the right booking."
            else:
                self._return(t,0,"Wrong container or seal")
        elif verb in ("route","express"):
            if verb=="express":self.express=False
            if val==self.routes[t["event"]]:
                if verb=="express":self.express=False
                t["stage"]=3
                t["delivered_to"]=self.routes[t["event"]]
                self.delivered+=1
                self.recovered+=int(bool(t["mistakes"]))
                gain=(40 if t["mistakes"] else 100)+(25 if (t["rush"] and self.clock.now_ms()<=t["rush_deadline"]) or verb=="express" else 0)
                self.points+=gain
                self.report=f"#{tid} reached the {self.EVENTS[t['event']]} at {t['delivered_to']}! +{gain}"
            else:
                self._return(t,1,"Wrong booking — returned to packing")
        t["rev"]+=1

    def _return(self,t,stage,reason):
        t["mistakes"]+=1
        self.errors+=1
        t["stage"]=stage
        t["ready_at"]=self.clock.now_ms()+(300 if self.upgrade=="Faster packing" else 1200)
        t["container"]=None
        if stage==0:t["ingredients"]=[]
        self.report=f"#{t['id']} {reason}. Recover it for partial credit."

    def _meters(self):
        return [meter("Delivered",self.delivered,f"/{len(self.tickets)}",len(self.tickets)),
                meter("Shift points",self.points),meter("Recoveries",self.recovered)]

    def private(self,pid):
        if self.upgrade_vote:return dict(title=self.stage_title,description=self.report,meters=self._meters())
        rows=[]
        for r in range(3):
            for t in self._mine(pid,r):
                if t["stage"]>r and r != 0:continue
                dish,ingredients,container=self.RECIPES[t["dish"]]
                notes=t["signal"]
                if r==0:
                    fact=f"{dish} · {self.EVENTS[t['event']]}"+(" · RESERVATION CHANGED" if t["changed"] else "")
                    if t["stage"]==0:fact+=f" | Tray: {' → '.join(t['ingredients']) or 'empty'}"
                    if "recipe" in notes:fact+=" | Packing: "+notes["recipe"]
                    elif self.upgrade=="Pantry display":fact+=" | Pantry display: "+ingredients[0]
                elif r==1:
                    fact="Pantry: "+dish+" = "+" → ".join(ingredients)+f" · {container}"
                    if t["container"]:fact+=" | Selected: "+t["container"]
                    if "seal" in notes:fact+=" | Dispatch: "+notes["seal"]
                else:
                    fact="Seal needed: "+self.seals[t["event"]]+" | Map: "+", ".join(f"{e} → {d}" for e,d in zip(self.EVENTS,self.routes))
                    if "event" in notes:fact+=" | Kitchen: "+notes["event"]
                status="YOUR NEXT TASK" if t in self._active(pid) else "Share this fact"
                rows.append(card(f"#{t['id']} · {self.STATIONS[r]}",fact,status))
        return dict(title=self.STATIONS[self.roles[pid]],description=("20-second practice: try an open ticket. Scoring resets when service begins. " if self.training else "")+"Your station’s facts are private. Send notes, talk, and hand off orders. A returned order is still worth points.",
                    meters=self._meters(),cards=rows or [card("Waiting for handoff","A teammate has your next ticket.")])

    def public(self):
        cards=[card(f"#{t['id']}"+(" · RUSH" if t["rush"] and self._rush_remaining(t)>0 else ""),
                    ("Delivered" if t["stage"]==3 else self.STATIONS[t["stage"]])+
                    (" · RETURN" if t["mistakes"] and t["stage"]!=3 else "")+
                    (" · changed" if t["changed"] and t["stage"]!=3 else "")+
                    (f" · {self.pings[t['id']][0]}" if t["id"] in self.pings and self.clock.now_ms()<self.pings[t["id"]][1] else ""),
                    "✓" if t["stage"]==3 else f"Station {t['stage']+1}") for t in self.tickets]
        return dict(title=self.stage_title,description=self.report,meters=self._meters(),cards=cards,
                    express=self.express, tickets=[dict(id=t["id"],stage=t["stage"],rush=t["rush"] and self._rush_remaining(t)>0,rushSeconds=self._rush_remaining(t),returned=bool(t["mistakes"])) for t in self.tickets])

    def _rush_remaining(self,t):
        now=self.pause_began_ms if self.paused else self.clock.now_ms()
        return max(0,(t["rush_deadline"]-now+999)//1000) if t["rush"] else 0

    def handle_host_command(self,actor_id,cmd_type,payload):
        delta=self.clock.now_ms()-self.pause_began_ms if cmd_type=="resume" and self.paused else 0
        res=super().handle_host_command(actor_id,cmd_type,payload)
        if res.ok and delta:
            for t in getattr(self,"tickets",[]):
                t["rush_deadline"]+=delta
                if t["ready_at"]:t["ready_at"]+=delta
        return res

    def finished(self):
        if self.upgrade_vote:return super().finished()
        return self.delivered==len(self.tickets) or not self._writers()

    def finish_stage(self):
        if self.training:
            self.training=False
            self.points=self.delivered=self.recovered=self.errors=0
            self.tickets=[]
            self.pings={}
            for pid in self.round_players:self._new_ticket(self.roles[pid],pid)
            for _ in range(3):self._new_ticket(0)
            self.report="Full service is open! Practice points reset."
            self._stage("Lunch rush", "Clear the rest of the ticket rail. Call out changed reservations!",self.action_ms)
            return
        if self.upgrade_vote:
            from collections import Counter
            tally=Counter(self.submissions.values())
            self.upgrade=max(("Extra lift","Faster packing","Pantry display"),key=lambda x:tally[x])
            self.upgrade_vote=False
            self._finish("Shift complete",f"Next upgrade: {self.upgrade}. Total: {self.total_score} points.")
            return
        self.total_score+=self.points
        self.total_delivered+=self.delivered
        self.total_recovered+=self.recovered
        goal=len(self.round_players)+1
        if self.round_num<self.total_rounds:
            self.upgrade_vote=True
            self.report=f"{self.delivered} deliveries · {self.points} points. Choose the upgrade for next shift."
            self._stage("Upgrade the restaurant","Invest the shift's earnings in one improvement.",12_000)
            return
        self._finish("Shift complete" if self.delivered>=goal else "Service survived",
                     f"Shift: {self.delivered}/{goal} target · {self.points} points. Total: {self.total_delivered} orders, {self.total_recovered} rescues, {self.total_score} points.")
