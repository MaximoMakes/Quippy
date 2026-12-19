"""Editorial risk, calibrated confidence and defended counterfeits."""
from collections import Counter
from .workshop import Workshop, options
from ..modes_action import card, meter, option
from ..types import Phase

REVEALS=(Phase.REVEAL,Phase.SCOREBOARD,Phase.WINNER_CELEBRATION)


class BreakingPreview(Workshop):
    mode_id="breaking_news";display_name="Breaking News";board_kind="press"
    description="Manage a newsroom's reach and credibility. Choose when to publish, verify or correct."
    instructions="Read developing sources. Publish a headline early for reach, verify for credibility, and correct if new information contradicts you."
    total_rounds_default=4;max_players=16
    CASES=(("The city fountain turned purple.",("A prankster was blamed.","A maintenance worker saw a dye truck.","A work order confirms a scheduled dye test."),("A prank","A scheduled dye test"),1),
           ("The train station closed suddenly.",("The station clock stopped.","Engineers report a power fault.","The operator confirms a power fault."),("A power fault","A timetable error"),0),
           ("A café gave away 200 coffees.",("A social post claims a promotion.","The cashier reports a broken scanner.","The owner confirms a planned promotion."),("A broken scanner","A planned promotion"),1),
           ("A giant balloon appeared at the library.",("Someone reported a weather experiment.","A librarian saw a delivery van.","The invoice confirms a reading festival decoration."),("A reading festival","A weather experiment"),0))
    def setup(self):
        super().setup()
        self.incident,self.sources,self.headlines,self.truth=self.CASES[(self.round_num-1)%len(self.CASES)]
        if self.round_num==1:
            self.reach={p:0 for p in self.round_players};self.cred={p:10 for p in self.round_players}
        self.published={};self.verified=set();self.corrections=set()
        self.stage_title="News alert";self.prompt_text=self.incident
    def available(self,pid):
        out=[option("wait","Hold publication")]
        if self.stage<2 and pid not in self.verified:out.append(option("verify","Verify a source","Spend this window checking a lead"))
        for i,h in enumerate(self.headlines):
            if pid not in self.published:out.append(option(str(i),"Publish: "+h,f"Reach +{(3-self.stage)*3}; false story damages credibility"))
            elif i!=self.published[pid][0]:out.append(option(str(i),"Correct: "+h,"Reach −2; reduce credibility loss"))
        return out
    def public(self):
        b=super().public()
        b["cards"] += [card("Source "+str(i+1),x) for i,x in enumerate(self.sources[:self.stage+1])]
        b["cards"] += [card(self.name(p),self.headlines[i],f"Edition {s+1}") for p,(i,s) in self.published.items()]
        return b
    def private(self,pid):
        b=self.public()
        if pid in self.verified:b["cards"].append(card("Verified privately",self.sources[min(2,self.stage+1)]))
        b["meters"]=[meter("Reach",self.reach[pid]),meter("Credibility",self.cred[pid])]
        return b
    def finish_stage(self):
        for p,v in self.submissions.items():
            if v=="verify":self.verified.add(p)
            elif v in ("0","1"):
                if p in self.published:
                    self.corrections.add(p);self.reach[p]=max(0,self.reach[p]-2)
                else:self.reach[p]+=(3-self.stage)*3
                self.published[p]=(int(v),self.stage)
        if self.stage<2:self._stage("New source arrives","Publish, verify or correct your edition.",18000)
        else:
            for p in self.round_players:
                if p not in self.published:continue
                answer,stage=self.published[p]
                self.cred[p]=max(0,self.cred[p]+(3 if answer==self.truth and p not in self.corrections else 1 if answer==self.truth else -5))
            if self.round_num==self.total_rounds:
                for p in self.round_players:self.award(p,self.reach[p]*max(1,self.cred[p]))
            self.rows=[card(self.name(p),f"{self.reach[p]} reach · {self.cred[p]} credibility") for p in self.round_players]
            self.completed("Final edition",self.headlines[self.truth]+" — "+self.sources[-1])


class LiarPreview(Workshop):
    mode_id="certified_liar";display_name="Certified Liar";board_kind="confidence"
    description="Stake a limited bank of chips on verifiable claims; buy a clue and adjust after seeing confidence."
    instructions="Decide whether the claim is true. Commit up to three chips, buy a clue or pass; then reconsider before the factual explanation."
    total_rounds_default=6;max_players=16
    FACTS=(
        ("There are exactly 100 minutes in 1 hour and 40 minutes.",True,"One hour is 60 minutes.","60 + 40 = 100. (Unit conversion)"),
        ("The sum of the first five positive integers is 20.",False,"Add 1, 2, 3, 4 and 5.","1 + 2 + 3 + 4 + 5 = 15. (Arithmetic)"),
        ("A square has twice as many diagonals as a triangle.",False,"A diagonal connects non-adjacent vertices.","A square has two; a triangle has zero. (Geometry definition)"),
        ("A fair coin flipped twice has a one-in-four chance of two heads.",True,"List four equally likely outcomes.","HH, HT, TH, TT; only HH qualifies. (Probability)"),
        ("A rectangle measuring 4 by 9 has the same area as a square measuring 6 by 6.",True,"Multiply the side lengths.","4 × 9 = 6 × 6 = 36. (Area formula)"),
        ("Every prime number is odd.",False,"Consider the smallest prime.","2 has exactly two positive divisors and is even. (Prime definition)"))
    def setup(self):
        super().setup()
        if self.round_num==1:
            self.deck=self.rng.sample(self.FACTS,len(self.FACTS));self.bank={p:10 for p in self.round_players}
        self.claim,self.truth,self.clue,self.explanation=self.deck[(self.round_num-1)%len(self.deck)]
        self.initial={};self.bought=set()
        self.stage_title="Make your call";self.prompt_text=self.claim
    def available(self,pid):
        out=[option("pass","Walk away")]
        for v,t in ((1,"True"),(0,"False")):
            for chips in (1,2,3):
                if self.bank[pid]>=chips:out.append(option(f"{v}:{chips}",f"{t} · stake {chips}"))
        if self.stage==0 and self.bank[pid]>1:out.append(option("clue","Buy a private clue","Costs 1 chip, choose your stake next"))
        return out
    def public(self):
        b=super().public()
        if self.stage>=1:
            b["cards"].append(card("Claim",self.claim))
            b["meters"]=[meter("True confidence",sum(int(v[-1]) for v in self.initial.values() if v.startswith("1:"))),meter("False confidence",sum(int(v[-1]) for v in self.initial.values() if v.startswith("0:")))]
        return b
    def private(self,pid):
        b=self.public()
        if pid in self.bought:b["cards"].append(card("Your clue",self.clue))
        b.setdefault("meters",[]).append(meter("Your bank",self.bank[pid]," chips"))
        return b
    def finish_stage(self):
        if self.stage==0:
            self.initial=dict(self.submissions)
            for p,v in self.initial.items():
                if v=="clue":self.bank[p]-=1;self.bought.add(p)
            self._stage("Final confidence","See the room's anonymous stakes. Lock your final call.",20000)
        else:
            for p,v in self.submissions.items():
                if ":" in v:
                    answer,stake=map(int,v.split(":"));self.bank[p]+=stake if bool(answer)==self.truth else -stake
            self.rows=[card(self.name(p),f"{self.bank[p]} chips") for p in self.round_players]
            if self.round_num==self.total_rounds:
                for p in self.round_players:self.award(p,self.bank[p])
            self.completed("True" if self.truth else "False",self.explanation)


class BluffPreview(Workshop):
    mode_id="bluff_battle";display_name="Bluff Battle";board_kind="bluff"
    description="Invent convincing counterfeit explanations, defend them anonymously, then find the genuine one."
    instructions="Write a fake answer. Flag a suspicious entry, defend your own and then make a final guess. Authors stay secret."
    max_players=16;total_rounds_default=3
    FACTS=(("What does the word 'aglet' mean?","The tip of a shoelace","It helps thread the lace through an eyelet without fraying."),
           ("What is a palindrome?","A sequence that reads the same backward and forward","For instance, the word level works in both directions."),
           ("What is a made-up town's official mascot in this fictional dossier?","A dancing stapler","The fictional council chose an office-supply theme."))
    def setup(self):
        super().setup()
        self.question,self.real,self.genuine_defence=self.FACTS[(self.round_num-1)%len(self.FACTS)]
        self.entries=[];self.flags={};self.defences={};self.authors={}
        self.stage_title="Counterfeit workshop";self.prompt_text=self.question
    def text_task(self,pid):
        if self.stage==0:return self.question+" Write an incorrect but convincing answer."
        if self.stage==2:
            return "Defend your answer anonymously: "+self.authors.get(pid,"No entry")+" · Add a convincing detail, not a repeat of the answer."
    def available(self,pid):
        if self.stage in (1,3):return [option(str(i),v,self.defences.get(i,"")) for i,(authors,v) in enumerate(self.entries) if pid not in authors]
        return []
    def public(self):
        b=super().public()
        if self.stage>=1:b["cards"].append(card("Question",self.question))
        if self.stage>=1:b["cards"] += [card(t,self.defences.get(i,""),f"{self.flags.get(str(i),0)} flags" if self.stage>=2 else "") for i,(_,t) in enumerate(self.entries)]
        if self.phase in REVEALS:b["cards"] += [card(t,"Genuine answer" if not a else ", ".join(self.name(p) for p in a)) for a,t in self.entries]
        return b
    def finish_stage(self):
        if self.stage==0:
            grouped={}
            for p,v in self.submissions.items():
                if v.casefold()==self.real.casefold():continue
                self.authors[p]=v;key=v.casefold()
                if key not in grouped:grouped[key]=([p],v)
                else:grouped[key][0].append(p)
            self.entries=[([],self.real)]+list(grouped.values());self.rng.shuffle(self.entries)
            self._stage("Flag a suspect","Choose the explanation you mistrust.",15000)
        elif self.stage==1:
            self.flags=Counter(self.submissions.values());self._stage("Defend your bluff","Add a detail that makes your answer convincing.",22000)
        elif self.stage==2:
            self.defences={i:(self.genuine_defence if not a else next((self.submissions[p] for p in a if p in self.submissions),"The details are still being examined.")) for i,(a,_) in enumerate(self.entries)}
            self._stage("Final ballot","Pick the genuine answer. You cannot pick your own bluff.",20000)
        else:
            for p,v in self.submissions.items():
                authors,_=self.entries[int(v)]
                if not authors:self.award(p,100)
                else:
                    for a in authors:self.award(a,75//len(authors))
            self.completed("Cards on the table",self.real+" · "+self.genuine_defence)
