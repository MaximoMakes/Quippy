"""Comedy games with distinct roles, private assignments and evidence."""
from collections import Counter
from .workshop import Workshop, options
from ..modes_action import card, option
from ..types import Phase

REVEALS=(Phase.REVEAL,Phase.SCOREBOARD,Phase.WINNER_CELEBRATION)


class CourtPreview(Workshop):
    mode_id="court_of_quippy";display_name="The Court of Quippy";board_kind="court"
    description="Two advocates, an exhibit, a five-word rebuttal and a locked jury verdict."
    instructions="Advocates argue opposing positions. The jury requests an exhibit, then votes on the verdict."
    total_rounds_default=3;action_ms=20000;max_players=16
    CASES=(("A diagonally cut sandwich caused emotional distress.","A receipt lists 'triangle surcharge'.","The sandwich was already cut when it arrived."),
           ("A toaster demanded a salary.","Its contract says 'full-time breakfast'.","The toaster resigned by burning a bagel."),
           ("A goose declared a park independent.","A map shows a bread-based border.","The goose was elected in a unanimous vote by geese."))
    def setup(self):
        super().setup()
        i=(self.round_num-1)*2%len(self.round_players)
        self.lawyers=[self.round_players[i],self.round_players[(i+1)%len(self.round_players)]]
        self.case,self.ex1,self.ex2=self.CASES[(self.round_num-1)%len(self.CASES)]
        self.opening={};self.rebuttals={};self.exhibit=""
        self.stage_title="Opening arguments";self.prompt_text=self.case
    def eligible(self,pid):
        return pid in self.lawyers if self.stage in (0,2) else pid not in self.lawyers
    def text_task(self,pid):
        if self.stage not in (0,2) or pid not in self.lawyers:return None
        side="Prosecution" if pid==self.lawyers[0] else "Defence"
        return side+": "+(self.case+" Argue your side." if self.stage==0 else "Objection! Answer this exhibit in five words: "+self.exhibit)
    def handle_player_command(self,pid,cmd,payload):
        if cmd=="answer" and self.stage==2 and isinstance(payload.get("text"),str) and len(payload["text"].split())>5:
            from ..types import CommandResult
            return CommandResult(False,"Keep your rebuttal to five words.","WORD_LIMIT")
        return super().handle_player_command(pid,cmd,payload)
    def available(self,pid):
        if self.stage==1:return options(("Open the receipt / document","Call the witness"))
        if self.stage==3:return options(("Find liable","Acquit"))
        return []
    def public(self):
        b=super().public();b["cards"] += [card("Prosecution" if i==0 else "Defence",self.opening[p]) for i,p in enumerate(self.lawyers) if p in self.opening]
        if self.exhibit:b["cards"].append(card("Exhibit",self.exhibit))
        b["cards"] += [card("Rebuttal · "+self.name(p),v) for p,v in self.rebuttals.items()]
        return b
    def finish_stage(self):
        if self.stage==0:
            self.opening=dict(self.submissions);self._stage("Request an exhibit","Jurors: choose which evidence to open.",12000)
        elif self.stage==1:
            self.exhibit=self.ex1 if Counter(self.submissions.values())["0"]>=Counter(self.submissions.values())["1"] else self.ex2
            self._stage("Objection!","Advocates, make a five-word rebuttal.",15000)
        elif self.stage==2:
            self.rebuttals=dict(self.submissions);self._stage("Jury deliberation","Jurors, lock one secret verdict.",15000)
        else:
            tally=Counter(self.submissions.values());guilty=tally["0"]>tally["1"]
            if tally:self.award(self.lawyers[0 if guilty else 1],200)
            self.completed("Liable!" if guilty else "Acquitted!",f"{tally['0']} liable · {tally['1']} acquit. "+("Sentence: write a formal apology to breakfast." if guilty else "The court awards one ceremonial napkin."))


class DefendantPreview(CourtPreview):
    mode_id="the_defendant";display_name="The Defendant";board_kind="trial"
    description="One defendant maintains a secret account as jurors open evidence and reconsider an initial verdict."
    instructions="Listen to the defendant. Record an initial lean, select an exhibit, then decide again after testimony."
    CASES=(("The office printer printed 500 photos of a duck.","A scheduled test job was set at closing.","A spare print cartridge was found near the defendant."),
           ("Someone turned the school hallway into a skating rink.","A cleaning robot spilled its tank.","The defendant was carrying a pair of skates."),
           ("The town clock rang thirteen times.","A technician had changed the chime timer.","The defendant was seen near the clock."))
    def setup(self):
        Workshop.setup(self)
        self.defendant=self.round_players[(self.round_num-1)%len(self.round_players)]
        self.case,self.ex1,self.ex2=self.CASES[(self.round_num-1)%len(self.CASES)]
        self.guilty=bool(self.rng.randrange(2));self.truth=("The defendant deliberately triggered the incident." if self.guilty else self.ex1+" The defendant was not responsible.")
        self.opening="";self.exhibit="";self.rebuttal="";self.lean={}
        self.stage_title="Opening testimony";self.prompt_text=self.case
    def eligible(self,pid):return pid==self.defendant if self.stage in (0,3) else pid!=self.defendant
    def text_task(self,pid):
        if pid==self.defendant and self.stage in (0,3):
            return "Private account: "+self.truth+" Convince the jury. "+(self.exhibit if self.stage==3 else self.case)
    def handle_player_command(self,pid,cmd,payload):return Workshop.handle_player_command(self,pid,cmd,payload)
    def available(self,pid):
        return options(("Check the log","Call a witness")) if self.stage==2 else options(("Responsible","Not responsible"))
    def public(self):
        b=Workshop.public(self)
        if self.opening:b["cards"].append(card("Testimony",self.opening))
        if self.exhibit:b["cards"].append(card("Evidence",self.exhibit))
        if self.rebuttal:b["cards"].append(card("Clarification",self.rebuttal))
        return b
    def finish_stage(self):
        if self.stage==0:
            self.opening=self.submissions.get(self.defendant,"No statement.");self._stage("Initial opinion","Jurors, record an anonymous lean.",12000)
        elif self.stage==1:
            self.lean=dict(self.submissions);self._stage("Open evidence","Jurors choose which record to examine.",15000)
        elif self.stage==2:
            tally=Counter(self.submissions.values())
            self.exhibit=(("The log records a deliberate manual command." if self.guilty else self.ex1) if tally["0"]>=tally["1"] else self.ex2)
            self._stage("Clarify the evidence","Defendant, respond without changing your story.",25000)
        elif self.stage==3:
            self.rebuttal=self.submissions.get(self.defendant,"No clarification.");self._stage("Final verdict","Jurors, lock your final decision.",15000)
        else:
            count=Counter(self.submissions.values());before=Counter(self.lean.values())
            correct="0" if self.guilty else "1"
            for p,v in self.submissions.items():
                if v==correct:self.award(p,100)
            if count["1"]>count["0"]:self.award(self.defendant,200)
            self.rows=[card("Initial jury",f"{before['0']} responsible · {before['1']} not"),card("Final jury",f"{count['0']} responsible · {count['1']} not"),card("Reconstruction",self.truth)]
            self.completed("Jury verdict: "+("responsible" if count["0"]>count["1"] else "not responsible"),self.truth)


class ContextPreview(Workshop):
    mode_id="context_collapse";display_name="Context Collapse";board_kind="messages"
    description="Invent missing questions for an isolated reply. Guess the genuine context without voting for yourself."
    instructions="One player answers a secret question. Everyone else invents a plausible question. Then guess the real one."
    max_players=16;total_rounds_default=4
    QUESTIONS=("What went wrong at the bakery?","Why did the hotel charge you extra?","What was the robot's job?","Why did you miss the bus?","What did the mayor announce?")
    def setup(self):
        super().setup()
        self.source=self.round_players[(self.round_num-1)%len(self.round_players)]
        self.question=self.rng.choice(self.QUESTIONS);self.reply="";self.entries=[]
        self.stage_title="Secret conversation";self.prompt_text="One player is answering a secret question."
    def eligible(self,pid):return (pid==self.source if self.stage==0 else pid!=self.source)
    def text_task(self,pid):
        if self.stage==0 and pid==self.source:return self.question+" Write an unusual but plausible reply."
        if self.stage==1 and pid!=self.source:return "Reply: "+self.reply+" · Invent a question that this could answer."
    def available(self,pid):
        return [option(str(i),text) for i,(author,text) in enumerate(self.entries) if pid!=author] if self.stage==2 else []
    def public(self):
        b=super().public()
        if self.reply:b["cards"].append(card("Isolated reply",self.reply))
        if self.stage==2:b["cards"] += [card("Possible question",t) for _,t in self.entries]
        if self.phase in REVEALS:b["cards"].append(card("Original question",self.question))
        return b
    def finish_stage(self):
        if self.stage==0:
            self.reply=self.submissions.get(self.source,"I was told never to do that again.");self._stage("Invent a context","Write a question that could produce the same reply.",30000)
        elif self.stage==1:
            self.entries=[(self.source,self.question)]+[(p,v) for p,v in self.submissions.items() if v.casefold()!=self.question.casefold()]
            self.rng.shuffle(self.entries);self._stage("Recover the conversation","Guess the genuine question. One anonymous choice.",20000)
        else:
            for p,v in self.submissions.items():
                author,text=self.entries[int(v)]
                if author==self.source:self.award(p,100)
                else:self.award(author,75)
            self.completed("The whole conversation",self.question+" → "+self.reply)


class ChainPreview(Workshop):
    mode_id="chain_reaction";display_name="Chain Reaction";board_kind="chain"
    description="Build a blind chain of causes and consequences, then reconstruct its starting incident."
    instructions="See only the last link. Add a consequence using your complication. Guess how the disaster began."
    min_players=4;max_players=8;total_rounds_default=2
    STARTS=("The coffee machine ran dry.","Someone lost a library card.","The elevator played one wrong song.","A pigeon stole a receipt.")
    COMPLICATIONS=("Sudden fame","An unexpected profit","A national holiday","A rival appears","A misunderstanding","An accidental invention")
    def setup(self):
        super().setup()
        self.initial=self.rng.randrange(len(self.STARTS));self.chain=[self.STARTS[self.initial]]
        self.writers=list(self.round_players);self.rng.shuffle(self.writers)
        self.twists=[self.rng.choice(self.COMPLICATIONS) for _ in self.writers]
        self.stage_title="First domino";self.prompt_text="A writer is adding the next consequence. Only they can see the last link."
    def eligible(self,pid):
        if self.stage<len(self.writers):return pid==self.writers[self.stage]
        if self.stage==len(self.writers):return pid!=self.writers[0]
        return True
    def text_task(self,pid):
        if self.stage<len(self.writers) and pid==self.writers[self.stage]:
            return "Previous event: "+self.chain[-1]+" · Complication: "+self.twists[self.stage]+". What happened as a consequence?"
    def available(self,pid):
        if self.stage==len(self.writers):return options(self.STARTS)
        return options(tuple(self.chain[1:]),"Pick the turning point") if self.stage>len(self.writers) else []
    def public(self):
        b=super().public()
        if self.stage==len(self.writers):b["cards"].append(card("Final consequence",self.chain[-1]))
        elif self.stage>len(self.writers):b["cards"] += [card("Cause" if i==0 else self.name(self.writers[i-1]),x) for i,x in enumerate(self.chain)]
        else:b["cards"].append(card("Links completed",str(len(self.chain)-1)))
        return b
    def finish_stage(self):
        if self.stage<len(self.writers):
            p=self.writers[self.stage];self.chain.append(self.submissions.get(p,"The situation got out of hand because of "+self.twists[self.stage].lower()+"."))
            if self.stage+1==len(self.writers):self._stage("Reconstruct the start","Which original event caused the final consequence?",20000)
            else:self._stage("Next domino","Another writer takes the story in a new direction.",20000)
        elif self.stage==len(self.writers):
            for p,v in self.submissions.items():
                if int(v)==self.initial:self.award(p,100)
            self._stage("The complete chain","Read the entire chain and pick its turning point.",20000)
        else:
            votes=Counter(self.submissions.values())
            for i,p in enumerate(self.writers):self.award(p,50*votes[str(i)])
            self.completed("It all went wrong",self.chain[0]+" → "+self.chain[-1])


class NewsPreview(Workshop):
    mode_id="quippy_news";display_name="Quippy News Network";board_kind="broadcast"
    description="Produce a fictional broadcast from distinct reporting roles with a live correction and running order."
    instructions="Write your assigned segment. The producer chooses an interruption and the anchor sets the running order."
    competitive=False;total_rounds_default=2;max_players=16
    TOPICS=("The moon opened a drive-through.","The city declared umbrellas a public nuisance.","A vending machine was elected mayor.")
    ROLES=("Anchor","Field reporter","Eyewitness","Weather","Expert","Commercial")
    def setup(self):
        super().setup()
        self.crew={p:self.ROLES[i%6] for i,p in enumerate(self.round_players)}
        self.anchor=self.round_players[0];self.producer=self.round_players[-1]
        self.topic=self.TOPICS[(self.round_num-1)%len(self.TOPICS)]
        self.segments={};self.interruption="";self.order=[];self.on_air=[];self.index=0
        self.stage_title="Write the bulletin";self.prompt_text=self.topic
    def eligible(self,pid):return True if self.stage==0 else pid==self.producer if self.stage==1 else pid==self.anchor
    def text_task(self,pid):
        if self.stage==0:return self.crew[pid]+" · "+self.topic+" Write your on-air segment."
        if self.stage==3 and pid==self.anchor:return "Give the closing line and incorporate this correction: "+self.interruption
    def available(self,pid):
        if self.stage==1:return options(("Breaking correction: the story occurred on a Tuesday","Emergency weather: a shower of confetti","Commercial: sponsored by a single sock"))
        if self.stage==2:return [option(p,"Take "+self.crew[p]+" live",self.segments[p]) for p in self.round_players if p!=self.anchor]
        return []
    def public(self):
        b=super().public()
        if self.stage>=2:b["cards"].append(card("Producer cue",self.interruption))
        if self.phase==Phase.REVEAL and self.on_air:
            role,line=self.on_air[self.index]
            b["cards"]=[card(role,line,"LIVE")]
            b["caption"]=line
        elif self.phase in REVEALS:b["cards"] += [card(self.crew[p]+" · "+self.name(p),self.segments[p]) for p in self.order]
        return b
    def finish_stage(self):
        if self.stage==0:
            self.segments={p:self.submissions.get(p,"The studio is waiting for a signal.") for p in self.round_players};self._stage("Producer control","Choose an interruption for the broadcast.",15000)
        elif self.stage==1:
            self.interruption=self.picked(self.producer,("Breaking correction: the story occurred on a Tuesday","Emergency weather: a shower of confetti","Commercial: sponsored by a single sock"));self._stage("Take live","Anchor, select the first correspondent.",15000)
        elif self.stage==2:
            others=[p for p in self.round_players if p!=self.anchor];first=self.submissions.get(self.anchor,others[0])
            self.order=[self.anchor,first]+[p for p in others if p!=first];self._stage("Closing line","Anchor, incorporate the producer's interruption.",20000)
        else:
            self.closing=self.submissions.get(self.anchor,"That's all from the studio.")
            self.on_air=[(self.crew[p]+" · "+self.name(p),self.segments[p]) for p in self.order]
            self.on_air.insert(2,("Producer interruption",self.interruption))
            self.on_air.append(("Sign-off",self.closing))
            self.air()
    def air(self):
        role,line=self.on_air[self.index]
        self.result_title=role
        self.result_note=line
        self._set_phase(Phase.REVEAL,max(4500,min(18000,1800+len(line)*85)))
    def tick(self):
        if self.phase==Phase.REVEAL and not self.paused and self.clock.now_ms()>=self.phase_end_ms and self.index+1<len(self.on_air):
            self.index+=1
            self.air()
            return []
        return super().tick()
    def _narration_lines(self):
        if self.phase==Phase.REVEAL and self.on_air:return [self.on_air[self.index][1]]
        return []
