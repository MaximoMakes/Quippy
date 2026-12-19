"""Disaster Department: a deterministic, finite planning game."""
from dataclasses import dataclass
from itertools import combinations

from .preview import PreviewGame
from ..modes_action import card, meter, option
from ..types import Phase


@dataclass(frozen=True)
class Company:
    cash: int = 65
    trust: int = 65
    capacity: int = 65
    dues: tuple[int,int,int] = (0,0,0)
    failures: int = 0


@dataclass(frozen=True)
class Response:
    id: str
    name: str
    role: int
    tokens: int
    effect: tuple[int,int,int]
    due: tuple[int,int,int] = (0,0,0)


RESPONSES = (
    Response("repair","Durable repair",0,2,(-7,2,31)),
    Response("patch","Emergency patch",0,1,(-2,0,15),(0,0,-9)),
    Response("loan","Bridge loan",1,1,(23,-4,0),(-15,0,0)),
    Response("reserve","Release reserves",1,2,(31,0,-5),(-3,0,0)),
    Response("refund","Customer refunds",2,1,(-7,22,0)),
    Response("promise","Public promise",2,1,(0,15,0),(-6,-5,0)),
    Response("reroute","Open alternate route",3,1,(-3,0,17),(0,-5,0)),
    Response("stock","Sell surplus stock",3,1,(18,0,-5)),
)
BY_ID = {r.id:r for r in RESPONSES}
ROLES = ("Engineering","Finance","Public relations","Logistics")
INCIDENTS = (
    ("Mattresses jam the revolving door","A crowd is waiting outside.",(7,13,25), (0,9,0)),
    ("Mascot costume recalled","Customers demand an explanation.",(9,27,6),(7,0,0)),
    ("An intern ordered twelve thousand ducks","The storage room is full.",(28,7,11),(0,0,8)),
    ("The elevator is hosting a jazz festival","Workers cannot reach their desks.",(7,10,26),(0,8,0)),
    ("The company printer issues fake refunds","Accounting is having a difficult day.",(25,18,5),(0,0,5)),
    ("Every package says 'probably fragile'","Delivery partners are refusing shipments.",(8,19,18),(5,0,0)),
    ("The office thermostat demands a raise","Operations have come to a standstill.",(13,6,25),(0,9,0)),
    ("The vending machines have formed a union","A publicity crisis is brewing.",(12,23,7),(8,0,0)),
    ("The warehouse is full of inflatable chairs","The nightly shipment is due.",(22,6,18),(0,0,7)),
    ("The hotline only speaks in riddles","Customers have run out of patience.",(8,27,8),(0,0,8)),
)


def plans(ids):
    """Enumerate unique legal plans. Three tokens, at most one action per department."""
    items = sorted(set(ids) & BY_ID.keys())
    return [p for n in range(4) for p in combinations(items,n)
            if sum(BY_ID[x].tokens for x in p)<=3 and len({BY_ID[x].role for x in p})==len(p)]


def resolve_company(state, plan, incident, *, final=False):
    """Return state and ledger; no random draws, mutation or hidden future inputs."""
    if (any(x not in BY_ID for x in plan) or sum(BY_ID[x].tokens for x in plan)>3 or
            len({BY_ID[x].role for x in plan})!=len(plan)):
        raise ValueError("Invalid response plan")
    name,secondary,shock,update=incident
    resources=[state.cash,state.trust,state.capacity]
    ledger=[("Previous obligations",state.dues),(name,tuple(-x for x in shock)),(secondary,tuple(-x for x in update))]
    due=[0,0,0]
    for key in plan:
        r=BY_ID[key]
        ledger.append((r.name,r.effect))
        due=[a+b for a,b in zip(due,r.due)]
    if final:
        ledger.append(("Final outstanding obligations",tuple(due)))
        due=[0,0,0]
    for _,delta in ledger:
        resources=[a+b for a,b in zip(resources,delta)]
    failed=any(x<=0 for x in resources)
    if failed:
        ledger.append(("Emergency restructuring",tuple(max(12-x,0) if x<=0 else 0 for x in resources)))
    capped=[min(100,max(12 if x<=0 else 0,x)) for x in resources]
    caps=tuple(min(0,100-x) for x in resources)
    if any(caps):ledger.append(("Reserve capacity limit",caps))
    resources=capped
    return Company(*resources,tuple(due),state.failures+int(failed)),ledger


def fmt(delta):
    return " · ".join(f"{label} {n:+d}" for label,n in zip(("Cash","Trust","Capacity"),delta) if n) or "No change"


class DisasterPreview(PreviewGame):
    mode_id="disaster_department"
    display_name="Disaster Department"
    description="Negotiate a shared three-token response plan before a new report changes the crisis."
    board_kind="company"
    max_players=8
    total_rounds_default=5
    action_ms=8000
    duration="5–7 min"
    instructions="Each department can propose a response, endorse somebody else's plan, and revise after the new report. Your rotating manager confirms a legal three-token plan. Keep all three resources alive."

    def setup(self):
        if self.round_num==1:
            self.company=Company()
            self.deck=self.rng.sample(INCIDENTS,5)
            self.audit_available=True
            self.history=[]
            self.business=self.rng.choice(("Budget airline","Luxury hotel","Amusement park","Discount space agency","Breath mint factory"))
        self.incident=self.deck[self.round_num-1]
        if self.round_num>1:
            name,secondary,shock,update=self.incident
            prior=self.history[-1][1]
            if "promise" in prior:secondary="Customers return to collect your previous promise."
            elif "loan" in prior:secondary="The bank requests repayment of the bridge loan."
            elif "patch" in prior:secondary="Last shift's temporary repair needs attention."
            self.incident=(name,secondary,shock,update)
        self.roles={p:(i+self.round_num-1)%4 if len(self.round_players)>3 else (i+self.round_num-1)%3 for i,p in enumerate(self.round_players)}
        self.manager=self.round_players[(self.round_num-1)%len(self.round_players)]
        self.proposals={}
        self.endorsements={}
        self.confirmed=None
        self.audit=False
        self.stage_title="Emergency briefing"
        self.prompt_text=self.business+" · "+self.incident[0]
        self.ledger=[]
        self.selected=()

    def _available(self,pid):
        r=self.roles[pid]
        return [a for a in RESPONSES if a.role==r or (len(self.round_players)==3 and r==0 and a.role==3)]

    def _legal(self):
        return plans(self.proposals.values())

    def _ranked(self):
        # Endorsements are the ballots. A proposal counts as one implicit
        # endorsement only when the proposer has not endorsed another response.
        counts={}
        for pid in self.round_players:
            if not self.players[pid].connected:continue
            key=self.endorsements.get(pid,self.proposals.get(pid))
            if key:counts[key]=counts.get(key,0)+1
        priority=(self.round_num-1)%4
        return sorted(self._legal(),key=lambda p:(-sum(counts.get(x,0) for x in p),sum(BY_ID[x].tokens for x in p),tuple(sorted((BY_ID[x].role-priority)%4 for x in p)),p))

    def _manager(self):
        if self.players[self.manager].connected:return self.manager
        return next((p.id for p in self._writers()),None)

    def choices(self,pid):
        if self.stage==0:return []
        if self.stage in (1,2):
            opts=[{**option("propose:"+r.id,r.name,f"{r.tokens} token(s) · {fmt(r.effect)}"+(" · Next: "+fmt(r.due) if any(r.due) else "")),"group":"Your department"} for r in self._available(pid)]
            for key in sorted(set(self.proposals.values())):
                opts.append({**option("endorse:"+key,"Endorse "+BY_ID[key].name,"One endorsement per person; can change before confirmation"),"group":"Support a response"})
            if pid in self.proposals:opts.append(option("withdraw","Withdraw proposal","Free room for an alternative"))
            if self.audit_available:opts.append(option("audit","Request public audit","One per game; share the new report early"))
            return opts
        if self.stage==3 and pid==self._manager() and self.confirmed is None:
            return [{**option("confirm:"+",".join(p)," + ".join(BY_ID[x].name for x in p) or "No response",
                              f"{sum(BY_ID[x].tokens for x in p)}/3 tokens · "+fmt(self._preview(p))),"group":"Confirm a plan"} for p in self._ranked()]
        return []

    def _preview(self,p):
        after,_=resolve_company(self.company,p,self.incident,final=self.round_num==5)
        return (after.cash-self.company.cash,after.trust-self.company.trust,after.capacity-self.company.capacity)

    def take_action(self,pid,target):
        verb,_,key=target.partition(":")
        if verb=="propose":
            old=self.proposals.get(pid)
            self.proposals[pid]=key
            if old and old not in self.proposals.values():
                self.endorsements={p:x for p,x in self.endorsements.items() if x!=old}
        elif verb=="withdraw":
            old=self.proposals.pop(pid)
            if old not in self.proposals.values():
                self.endorsements={p:x for p,x in self.endorsements.items() if x!=old}
        elif verb=="endorse":
            self.endorsements[pid]=key
        elif verb=="audit":
            self.audit_available=False
            self.audit=True
        elif verb=="confirm":
            self.confirmed=tuple(key.split(",")) if key else ()
        self.submissions[pid]=target

    def finished(self):
        return self.stage==3 and self.confirmed is not None

    def finish_stage(self):
        if self.stage==0:self._stage("Propose responses","Share forecasts and make a proposal. Nothing spends tokens yet.",20_000)
        elif self.stage==1:self._stage("New incident report","The secondary incident has changed the numbers. Revise your proposals or endorsements.",12_000)
        elif self.stage==2:self._stage("Manager's decision","The manager chooses an affordable plan. On timeout, the most endorsed affordable plan wins.",15000)
        else:
            self.selected=self.confirmed if self.confirmed is not None else self._ranked()[0]
            prior_failures=self.company.failures
            self.company,self.ledger=resolve_company(self.company,self.selected,self.incident,final=self.round_num==5)
            self.history.append((self.incident[0],self.selected,self.company))
            title=("Restructured but open" if self.company.failures else "Company saved") if self.round_num==5 else ("Emergency restructuring" if self.company.failures>prior_failures else "Response complete")
            self._finish(title," | ".join(f"{n}: {fmt(d)}" for n,d in self.ledger if any(d)))

    def _meters(self):
        return [meter("Cash",self.company.cash,"",100),meter("Public trust",self.company.trust,"",100),meter("Capacity",self.company.capacity,"",100)]

    def private(self,pid):
        roles=self.roles[pid]
        n=self.incident
        intel=("Engineering: the patch costs "+fmt(BY_ID["patch"].due)+" next crisis.",
               "Finance: outstanding obligations "+fmt(self.company.dues)+".",
               "Public relations: the new report threatens trust by "+str(n[3][1])+".",
               "Logistics: alternate routes create "+fmt(BY_ID["reroute"].due)+" next crisis.")[roles]
        # Give at least one department exclusive exact secondary forecast.
        if roles==0:intel+=" Capacity forecast: "+str(n[3][2])+" loss."
        if roles==1:intel+=" Cash forecast: "+str(n[3][0])+" loss."
        if len(self.round_players)==3 and roles==0:intel+=" You also run Logistics."
        public=self.public()
        return dict(title=ROLES[roles]+(" · Analyst" if self.round_players.index(pid)>=4 else "")+(" · Manager" if pid==self._manager() else ""),
                    description=intel,meters=self._meters(),cards=public["cards"]+
                    [card("Your proposal",BY_ID[self.proposals[pid]].name if pid in self.proposals else "None"),
                     card("Your endorsement",BY_ID[self.endorsements[pid]].name if pid in self.endorsements else "None")])

    def public(self):
        n=self.incident
        if self.phase in (Phase.REVEAL,Phase.SCOREBOARD,Phase.WINNER_CELEBRATION):
            rows=[card(name,fmt(delta)) for name,delta in self.ledger if any(delta)]
            rows.append(card("Next obligations",fmt(self.company.dues)))
        else:
            rows=[card(n[0],fmt(tuple(-x for x in n[2])),"INCIDENT"),
                  card(n[1] if self.stage>=2 or self.audit else "Secondary investigation",
                       fmt(tuple(-x for x in n[3])) if self.stage>=2 or self.audit else "Report pending — ask your departments","REPORT"),
                  card("Manager",self.players[self._manager()].name if self._manager() else "Automatic"),
                  card("Due now",fmt(self.company.dues))]
            for key in sorted(set(self.proposals.values())):
                r=BY_ID[key]
                rows.append(card(r.name,f"{r.tokens} token(s) · {fmt(r.effect)} · next {fmt(r.due)}",
                                 f"{sum(v==key for v in self.endorsements.values())} endorsements"))
            if self.stage>=2:
                best=self._ranked()[0]
                rows.append(card("Leading legal plan"," + ".join(BY_ID[x].name for x in best) or "None",
                                 f"{sum(BY_ID[x].tokens for x in best)}/3 tokens · {fmt(self._preview(best))}"))
        return dict(title=self.stage_title,description=self.prompt_text,meters=self._meters(),cards=rows)

    def _narration_lines(self):
        if self.phase==Phase.REVEAL:
            return [self.result_title, "Cash, trust and capacity are now "+f"{self.company.cash}, {self.company.trust}, {self.company.capacity}."]
        return []
