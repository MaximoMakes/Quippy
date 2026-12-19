"""Social, visual and coordination games. Every phase has bounded inputs."""
from collections import Counter
from .workshop import Workshop, options
from ..modes_action import card, meter, option
from ..types import Phase, CommandResult


class DoodlePreview(Workshop):
    mode_id="doodle_duel"; display_name="Doodle Duel"; board_kind="drawing"
    description="Draw a secret object, transform a friend's drawing in five strokes, and decode both assignments."
    instructions="Draw your secret object. Pass it to the next artist for a makeover, then guess the original and its new purpose."
    max_players=16; action_ms=35000; total_rounds_default=2
    SUBJECTS=("Toaster","Umbrella","Kettle","Bicycle","Teapot","Clock","Mailbox","Chair")
    PURPOSES=("Emergency vehicle","Luxury hotel","Space station","Restaurant","Pet carrier","Musical instrument","Sports equipment","Museum")
    def setup(self):
        super().setup()
        self.original={}; self.overlay={}; self.guesses={}
        self.subject={p:self.rng.choice(self.SUBJECTS) for p in self.round_players}
        self.purpose={p:self.rng.choice(self.PURPOSES) for p in self.round_players}
        self.stage_title="Draw the secret object"; self.prompt_text="Draw your secret assignment. Don't write its name."
    def owner(self,pid,offset):
        return self.round_players[(self.round_players.index(pid)-offset)%len(self.round_players)]
    def drawing_task(self,pid):
        return self.stage in (0,1)
    def handle_player_command(self,pid,cmd_type,payload):
        if cmd_type=="answer" and self.stage in (0,1):
            err=self.validate_input(pid,payload)
            if err is not None:return err
            strokes=payload.get("strokes")
            limit=32 if self.stage==0 else 5
            if not isinstance(strokes,list) or not 1<=len(strokes)<=limit:
                return CommandResult(False,f"Draw 1–{limit} strokes first.","INVALID_DRAWING")
            for path in strokes:
                if not isinstance(path,list) or not 1<=len(path)<=64:return CommandResult(False,"Invalid stroke.","INVALID_DRAWING")
                for pt in path:
                    if not isinstance(pt,list) or len(pt)!=2 or any(type(v) is not int or not 0<=v<=1000 for v in pt):
                        return CommandResult(False,"Invalid drawing coordinates.","INVALID_DRAWING")
            self.submissions[pid]=strokes
            self.revisions[pid]+=1; self._bump()
            return CommandResult(True)
        return super().handle_player_command(pid,cmd_type,payload)
    def project_for_player(self,pid):
        out=super().project_for_player(pid)
        if self.phase==Phase.ANSWERING and self.stage in (0,1) and pid in self.round_players and pid not in self.submissions:
            owner=self.owner(pid,1)
            out.update(screen="answer",drawingTask=True,drawingLayers=[] if self.stage==0 else [self.original[owner]],
                       strokeLimit=32 if self.stage==0 else 5,
                       prompt=("Draw a "+self.subject[pid] if self.stage==0 else "Turn this drawing into a "+self.purpose[owner]+" using five new strokes."),
                       writingRole=self.stage_title)
            out.pop("action",None)
        return out
    def available(self,pid):
        if self.stage==2:return options(self.SUBJECTS,"What was the original object?")
        if self.stage==3:return options(self.PURPOSES,"What did it become?")
        return []
    def private(self,pid):
        b=self.public()
        if self.stage in (2,3):
            owner=self.owner(pid,2)
            b["artworks"]=[dict(id=owner,layers=[self.original[owner],self.overlay[owner]],label="Mystery drawing")]
        return b
    def public(self):
        b=super().public()
        if self.phase in (Phase.REVEAL,Phase.SCOREBOARD,Phase.WINNER_CELEBRATION):
            b["artworks"]=[dict(id=p,layers=[self.original.get(p,[]),self.overlay.get(p,[])],label=self.subject[p]+" → "+self.purpose[p]) for p in self.round_players]
        return b
    def finish_stage(self):
        if self.stage==0:
            self.original={p:self.submissions.get(p,[]) for p in self.round_players}
            self._stage("The makeover","Transform someone else's drawing using five strokes.",35000)
        elif self.stage==1:
            self.overlay={self.owner(p,1):self.submissions.get(p,[]) for p in self.round_players}
            self._stage("Decode the object","Guess the original object.",20000)
        elif self.stage==2:
            self.guesses=dict(self.submissions)
            self._stage("Decode the makeover","Guess the new purpose.",20000)
        else:
            for p in self.round_players:
                owner=self.owner(p,2)
                a=self.guesses.get(p)==str(self.SUBJECTS.index(self.subject[owner]))
                b=self.submissions.get(p)==str(self.PURPOSES.index(self.purpose[owner]))
                if a:self.award(p,100);self.award(owner,75)
                if b:self.award(p,100);self.award(self.round_players[(self.round_players.index(owner)+1)%len(self.round_players)],75)
            self.completed("The grand gallery","Replay the original strokes and the makeover in orange.")


class HivePreview(Workshop):
    mode_id="hive_mind";display_name="Hive Mind";board_kind="hive"
    description="Predict a friend's private decision before the room reveals its guesses."
    instructions="One friend chooses privately. Everyone else predicts them. See the anonymous prediction spread before the actual answer."
    max_players=16; action_ms=18000
    PROMPTS=(("You have $10,000 to spend in one day.",("Coffee equipment","A vacation","An extravagant computer","An enormous wardrobe")),
             ("Your town needs an unusual mascot.",("A goose","A disco ball","A potato","A grumpy robot")),
             ("You must live in one location for a week.",("Library","Amusement park","Mountain cabin","Airport")),
             ("Pick the most useful magical ability.",("Always find keys","Never wait in a line","Speak to plants","Unlimited sandwiches")),
             ("Which fictional job would you take?",("Moon hotel manager","Contest judge","Dragon accountant","Museum ghost")),
             ("Choose an absurd house feature.",("Secret slide","Indoor rink","Mini cinema","Robot butler")))
    def setup(self):
        super().setup()
        if self.round_num==1:self.total_rounds=len(self.round_players)
        self.subject=self.round_players[(self.round_num-1)%len(self.round_players)]
        self.question,self.answers=self.PROMPTS[(self.round_num-1)%len(self.PROMPTS)]
        self.pick=None;self.predictions={};self.tally={}
        self.stage_title="Secret decision";self.prompt_text=self.name(self.subject)+" · "+self.question
    def eligible(self,pid):
        return (pid==self.subject if self.stage==0 else pid!=self.subject if self.stage==1 else pid==self.subject)
    def available(self,pid):
        if self.stage==2:return [option("reveal","Show my answer")]
        return options(self.answers)+[option("pass","Pass","Skip this question")]
    def public(self):
        b=super().public()
        if self.stage>=1:b["cards"].append(card(self.name(self.subject),self.question))
        if self.stage>=2:b["meters"]=[meter(x,self.tally.get(str(i),0)," guesses",max(1,len(self.round_players)-1)) for i,x in enumerate(self.answers)]
        if self.phase in (Phase.REVEAL,Phase.SCOREBOARD,Phase.WINNER_CELEBRATION) and self.pick in ("0","1","2","3"):b["selected"]=int(self.pick)
        return b
    def private(self,pid):
        b=self.public()
        if self.stage==2 and pid==self.subject:b["cards"]=[card("Your locked choice",self.answers[int(self.pick)] if self.pick in ("0","1","2","3") else "Passed")]
        return b
    def finish_stage(self):
        if self.stage==0:
            self.pick=self.submissions.get(self.subject,"pass")
            if self.pick=="pass":self.completed("Question passed","Move on to another friend.");return
            self._stage("Predict your friend","Choose what the subject selected. No one can see their answer.",20000)
        elif self.stage==1:
            self.predictions=dict(self.submissions);self.tally=Counter(self.predictions.values())
            self._stage("Defend your prediction","The room's anonymous predictions are ready. Subject, reveal after the discussion.",15000)
        else:
            for p,v in self.predictions.items():
                if v==self.pick:self.award(p,100)
            self.completed(self.name(self.subject)+" chose "+self.answers[int(self.pick)],f"{self.tally.get(self.pick,0)} friends predicted it.")


class ChaosPreview(Workshop):
    mode_id="absolute_chaos";display_name="Absolute Chaos";board_kind="arcade"
    description="Eight fast, different challenges, alternating timing, coordination, prediction and decisions."
    instructions="Read the one-line challenge, then act. Everyone plays every challenge. A quiet timing-light game is always possible."
    total_rounds_default=8;max_players=16;action_ms=16000
    GAMES=("Pressure cooker","Elevator capacity","Shared steering","Wrong answers only","Human calculator","Memory tiles","Last light","One more button")
    def setup(self):
        super().setup()
        if self.round_num==1:self.deck=self.rng.sample(self.GAMES,len(self.GAMES))
        self.challenge=self.deck[(self.round_num-1)%len(self.deck)];self.stage_title=self.challenge
        self.target=self.rng.randrange(4,9);self.weight={p:self.rng.randrange(1,4) for p in self.round_players}
        self.pattern=self.rng.sample(range(6),3);self.stops={}
        prompts={"Pressure cooker":f"Stop the pressure near {self.target} seconds. Watch the timer, or choose a number.",
                 "Elevator capacity":"Pick lift A or B. Try to split the total weight equally.",
                 "Shared steering":"Choose a steering direction. The cart needs a balanced group of left and right corrections.",
                 "Wrong answers only":"Select the opposite of the instruction: "+("LEFT" if self.target%2 else "RIGHT"),
                 "Human calculator":f"Pick a number. The room needs a total of {len(self.round_players)*2}.",
                 "Memory tiles":"Memorize this sequence before it disappears: "+" → ".join(str(x+1) for x in self.pattern),
                 "Last light":"Take a guaranteed 2 points or gamble on 5 if at most half of the room gambles.",
                 "One more button":"Bank 2 points or push for 4 if fewer than a majority push."}
        self.prompt_text=prompts[self.challenge]
    def available(self,pid):
        c=self.challenge
        if c=="Pressure cooker":return [option("stop","Stop now","Server records elapsed seconds")]+[option(str(i),str(i)+" seconds","Timing-light alternative") for i in range(1,11)]
        if c in ("Elevator capacity","Shared steering","Wrong answers only"):return options(("Left / A","Right / B"))
        if c=="Human calculator":return options(("0","1","2","3","4"))
        if c=="Memory tiles":return [] if self.stage==0 else options(tuple(str(i+1) for i in range(6)))
        return options(("Bank","Risk"))
    def finished(self):
        if self.challenge=="Memory tiles" and self.stage==0:return False
        return super().finished()
    def take_action(self,pid,target):
        if self.challenge=="Pressure cooker" and target=="stop":
            self.stops[pid]=min(16,max(0,(self.clock.now_ms()-self.phase_start_ms)/1000))
        super().take_action(pid,target)
    def private(self,pid):
        b=self.public()
        if self.challenge=="Elevator capacity":b["cards"].append(card("Your load",str(self.weight[pid])))
        return b
    def finish_stage(self):
        c=self.challenge;n=len(self.round_players)
        if c=="Memory tiles" and self.stage==0:
            self._stage("Memory tiles","Which tile was in the middle?",12000);return
        raw=self.submissions
        if c=="Pressure cooker":
            for p,v in raw.items():
                x=self.stops[p] if v=="stop" else int(v)
                self.award(p,max(0,100-round(abs(x-self.target)*20)));self.rows.append(card(self.name(p),f"{x:.1f}s"))
        elif c=="Elevator capacity":
            loads=[sum(self.weight[p] for p,v in raw.items() if v==str(i)) for i in range(2)]
            score=max(0,100-15*abs(loads[0]-loads[1]))
            for p in raw:self.award(p,score)
            self.rows=[card("Lift A",str(loads[0])),card("Lift B",str(loads[1]))]
        elif c=="Shared steering":
            left=sum(v=="0" for v in raw.values());right=sum(v=="1" for v in raw.values())
            for p in raw:self.award(p,max(0,100-25*abs(left-right)))
            self.rows=[card("Cart path",f"{left} left corrections · {right} right corrections")]
        elif c in ("Wrong answers only","Memory tiles"):
            correct=str(int(self.target%2==1)) if c=="Wrong answers only" else str(self.pattern[1])
            for p,v in raw.items():self.award(p,100 if v==correct else 0)
            self.rows=[card("Correct",("Right / B" if correct=="1" else "Left / A") if c=="Wrong answers only" else str(int(correct)+1))]
        elif c=="Human calculator":
            total=sum(int(v) for v in raw.values())
            for p in raw:self.award(p,max(0,100-15*abs(total-2*n)))
            self.rows=[card("Number tower",f"{total} / {2*n}")]
        else:
            risky=sum(v=="1" for v in raw.values())
            for p,v in raw.items():self.award(p,40 if v=="0" else 100 if risky<=n//2 else 0)
            self.rows=[card("Risk takers",f"{risky} of {n}") ,card("Outcome","Prize unlocked" if risky<=n//2 else "The box burst!")]
        self.completed(c+" results","Next challenge coming up.")


class ImpostorPreview(Workshop):
    mode_id="the_impostor";display_name="The Impostor";board_kind="alibi"
    description="Commit to an alibi, inspect the evidence, interrogate the room and catch a contradictory story."
    instructions="Everyone remembers a location except one impostor. Commit to a location before the evidence arrives. Ask questions and accuse."
    min_players=4;max_players=12;action_ms=25000
    PLACES=("Gallery","Kitchen","Roof","Archive")
    INCIDENTS=("The mayor's portrait was replaced by a microwave.","The ceremonial spoon disappeared.","Someone filled the museum fountain with jelly.")
    def setup(self):
        super().setup()
        self.incident=self.rng.choice(self.INCIDENTS)
        self.impostor=self.rng.choice(self.round_players)
        self.blocked=self.rng.randrange(4)
        self.locations={p:self.rng.choice([i for i in range(4) if i!=self.blocked]) for p in self.round_players}
        self.claims={};self.questions={};self.replies={};self.suspects={}
        self.stage_title="Commit an alibi";self.prompt_text=self.incident+" Choose a location."
    def available(self,pid):
        if self.stage==0:return options(self.PLACES)
        if self.stage==1:return [option(p,"Question "+self.name(p),"Where were you just before the incident?") for p in self.round_players if p!=pid]
        if self.stage==3:return [option(p,"Accuse "+self.name(p)) for p in self.round_players if p!=pid]
        return []
    def text_task(self,pid):
        if self.stage==2:
            names=", ".join(self.name(p) for p,v in self.questions.items() if v==pid)
            return (names or "The room")+" asks what you did just before the incident. Explain your claim: "+self.PLACES[self.claims[pid]]+"."
        return None
    def private(self,pid):
        b=self.public();b["cards"].append(card("Your private role","IMPOSTOR · invent your account." if pid==self.impostor else "Witness · you were in the "+self.PLACES[self.locations[pid]]))
        return b
    def public(self):
        b=super().public()
        if self.stage>=1:b["cards"] += [card("Camera report", "The "+self.PLACES[self.blocked]+" was locked during the incident.")]+[card(self.name(p),self.PLACES[v],"Claimed location") for p,v in self.claims.items()]
        if self.stage>=3:b["cards"] += [card(self.name(p),v,"Alibi") for p,v in self.replies.items()]
        if self.phase in (Phase.REVEAL,Phase.SCOREBOARD,Phase.WINNER_CELEBRATION):b["cards"] += [card("Impostor",self.name(self.impostor))]
        return b
    def finish_stage(self):
        if self.stage==0:
            self.claims={p:int(self.submissions.get(p,"0")) for p in self.round_players}
            # The blocked room is consistent with each innocent assignment.
            self._stage("Interrogate","Pick somebody to question. Compare their claims to the camera evidence.",15000)
        elif self.stage==1:
            self.questions=dict(self.submissions);self._stage("Explain the alibi","Everyone gives a short explanation of their earlier commitment.",25000)
        elif self.stage==2:
            self.replies=dict(self.submissions);self._stage("Accuse","Lock your suspect.",20000)
        else:
            votes=Counter(self.submissions.values());top=max(votes.values(),default=0)
            caught=top>0 and votes[self.impostor]==top
            for p,v in self.submissions.items():
                if v==self.impostor:self.award(p,150)
            if not caught:self.award(self.impostor,250)
            self.completed("Impostor exposed!" if caught else "Impostor escaped",self.name(self.impostor)+" was the impostor.")
