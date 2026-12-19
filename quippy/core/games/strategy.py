"""Original investigation, experiments, contracts and startup simulations."""
from collections import Counter
from itertools import product
from .workshop import Workshop, options
from ..modes_action import card, meter, option
from ..types import Phase


class LooseEndsPreview(Workshop):
    mode_id="loose_ends";display_name="Loose Ends";board_kind="investigation"
    description="Pool private evidence, spend two investigation credits, then reconstruct a solvable mystery."
    instructions="Pin your private clue. Decide which lead to verify as a team. Identify the culprit and the hiding place."
    competitive=False;max_players=10;total_rounds_default=2
    CASES=(
        ("The museum's golden rubber duck vanished.",("Curator","Guard","Caterer"),("Vault","Kitchen","Roof")),
        ("The town's ceremonial giant pencil vanished.",("Mayor","Janitor","Librarian"),("Cellar","Library","Garage")),
        ("The hotel mascot's costume vanished.",("Porter","Chef","Guest"),("Laundry","Pantry","Lobby")))
    def setup(self):
        super().setup()
        self.incident,self.suspects,self.places=self.CASES[(self.round_num-1)%len(self.CASES)]
        self.solution=(self.rng.randrange(3),self.rng.randrange(3))
        a,b=self.solution
        self.clues=[(f"Witness: {self.suspects[i]} was outside when the object vanished." if i!=a else f"Receipt: {self.suspects[i]} signed into the building.") for i in range(3)]
        self.clues += [f"Search: {self.places[i]} was empty." if i!=b else f"Map: {self.places[i]} has a concealable alcove." for i in range(3)]
        self.rng.shuffle(self.clues)
        self.assigned={p:[self.clues[j] for j in range(i,len(self.clues),len(self.round_players))] or [self.clues[i%6]] for i,p in enumerate(self.round_players)}
        self.pinned=[];self.leads=[];self.stage_title="Open the case";self.prompt_text=self.incident+" Pin a clue from your folder."
    def available(self,pid):
        if self.stage==0:return options(self.assigned[pid],"Pin evidence")
        if self.stage in (1,2):
            return [option(str(i),x) for i,x in enumerate(("Check the entry log","Inspect hiding places","Reconcile the witness statements")) if i not in self.leads]
        return [option(f"{a}:{b}",f"{s} · {t}") for a,s in enumerate(self.suspects) for b,t in enumerate(self.places)]
    def private(self,pid):
        b=self.public()
        b["cards"] += [card("Private folder",x) for x in self.assigned[pid]]
        return b
    def public(self):
        b=super().public()
        b["cards"] += [card("Pinned evidence",x) for x in self.pinned]
        b["meters"]=[meter("Investigation credits",2-len(self.leads),"",2)]
        return b
    def finish_stage(self):
        if self.stage==0:
            self.pinned=list(dict.fromkeys(self.picked(p,self.assigned[p]) for p in self.submissions))
            self._stage("Investigate","Vote for a lead to verify.",18000)
        elif self.stage in (1,2):
            eligible=[i for i in range(3) if i not in self.leads]
            tally=Counter(int(v) for v in self.submissions.values())
            lead=max(eligible,key=lambda i:(tally[i],-i));self.leads.append(lead)
            a,b=self.solution
            facts=(f"Entry log: only {self.suspects[a]} entered during the incident.",f"Search confirmed the object in the {self.places[b]}.",f"Two independent witnesses cleared {self.suspects[(a+1)%3]} and {self.suspects[(a+2)%3]}.")
            self.pinned.append(facts[lead])
            if self.stage==1:self._stage("One lead left","Spend the last verification credit.",18000)
            else:
                # Ensure each permitted investigation route establishes both dimensions.
                if 1 not in self.leads:self.pinned.append(f"Follow-up search: the {self.places[b]} contains the object.")
                self._stage("Reconstruct the case","Use the pinned facts to choose a suspect and location.",25000)
        else:
            a,b=self.solution;correct=f"{a}:{b}";votes=Counter(self.submissions.values())
            solved=bool(votes) and votes[correct]==max(votes.values()) and list(votes.values()).count(votes[correct])==1
            self.completed("Mystery solved" if solved else "Case reconstructed",f"{self.suspects[a]} hid the object in the {self.places[b]}. {votes[correct]} correct reconstructions.")


class BlackBoxPreview(Workshop):
    mode_id="black_box";display_name="Black Box";board_kind="experiment"
    description="Choose experiments, predict the machine, then classify unseen inputs."
    instructions="Propose an experiment. Predict pass/fail before it runs. Use the observations to classify three unseen objects."
    min_players=2;total_rounds_default=2
    INPUTS=tuple(product(("Round","Square","Triangle"),("Wood","Metal"),("Light","Heavy")))
    RULES=(("Only metal passes",lambda x:x[1]=="Metal"),("Heavy squares pass",lambda x:x[0]=="Square" and x[2]=="Heavy"),
           ("Light wood or heavy metal passes",lambda x:(x[1]=="Wood")== (x[2]=="Light")),
           ("Round objects and all light objects pass",lambda x:x[0]=="Round" or x[2]=="Light"))
    def setup(self):
        super().setup()
        self.rule=self.rng.randrange(len(self.RULES));self.pool=self.rng.sample(range(len(self.INPUTS)),len(self.INPUTS))
        self.finale=self.pool[-3:];self.pool=self.pool[:-3];self.history=[];self.current=None
        self.stage_title="Select experiment";self.prompt_text="Vote for a test object. Find a test that separates competing theories."
    def label(self,i):return " · ".join(self.INPUTS[i])
    def available(self,pid):
        if self.stage<6 and self.stage%2==0:return [option(str(i),self.label(i)) for i in self.pool]
        return options(("FAIL","PASS"),"Predict "+self.label(self.current))
    def public(self):
        b=super().public();b["cards"] += [card(self.label(i),"PASS" if y else "FAIL") for i,y in self.history]
        if self.current is not None:b["cards"].append(card("In the machine",self.label(self.current)))
        return b
    def finish_stage(self):
        if self.stage<6 and self.stage%2==0:
            votes=Counter(self.submissions.values());self.current=max(self.pool,key=lambda i:votes[str(i)])
            self.pool.remove(self.current);self._stage("Predict the experiment","Will this object pass?",15000);return
        y=self.RULES[self.rule][1](self.INPUTS[self.current])
        self.history.append((self.current,y))
        for p,v in self.submissions.items():
            if v==str(int(y)):self.award(p,150 if self.stage>=6 else 60)
        if self.stage<5:
            self.current=None;self._stage("Select experiment","Look at the results and choose another test.",18000)
        elif self.stage<8:
            self.current=self.finale[self.stage-5];self._stage("Unseen test "+str(self.stage-4),"Classify a new object.",15000)
        else:self.completed("Rule uncovered",self.RULES[self.rule][0])


class DealRoomPreview(Workshop):
    mode_id="deal_room";display_name="The Deal Room";board_kind="contracts"
    description="Buy or sell scarce assets to fulfill secret contracts; accept or counter live offers."
    instructions="Your assets and private contract are on your phone. Send offers, counter the price, accept or decline before expiration."
    max_players=10;total_rounds_default=3;action_ms=45000
    ASSETS=("Haunted vending machine","Corporate mascot","Parmesan shipment","Island resort","Disco crane","Rare cactus")
    def setup(self):
        super().setup()
        if self.round_num==1:
            self.cash={p:20 for p in self.round_players}
            self.assets={p:[i%len(self.ASSETS),(i+2)%len(self.ASSETS)] for i,p in enumerate(self.round_players)}
            self.contract={p:self.rng.sample(sorted({a for holdings in self.assets.values() for a in holdings}),2) for p in self.round_players}
        self.offers={};self.counter=0;self.trades=[];self.requests={}
        self.stage_title="Open market";self.prompt_text="Make deals before the bell. Offers expire after 12 seconds."
    def _expire(self):
        for p,o in list(self.offers.items()):
            if self.clock.now_ms()>=o["until"]:del self.offers[p]
    def handle_host_command(self,actor,cmd,payload):
        paused=self.paused;before=self.clock.now_ms()
        result=super().handle_host_command(actor,cmd,payload)
        if result.ok and cmd=="pause" and not paused:self.offer_pause=before
        if result.ok and cmd=="resume" and paused:
            for o in self.offers.values():o["until"]+=before-getattr(self,"offer_pause",before)
        return result
    def tick(self):
        if self.phase==Phase.ANSWERING and not self.paused:self._expire()
        return super().tick()
    def choices(self,pid):
        if self.stage!=0:return super().choices(pid)
        out=[]
        if pid in self.offers:out.append(option("cancel","Cancel your offer"))
        else:
            for other in self.round_players:
                if other==pid or not self.players[other].connected:continue
                for a in sorted(set(self.assets[pid])):
                    for price in (4,8,12):
                        out.append(option(f"sell:{other}:{a}:{price}",f"Sell {self.ASSETS[a]} to {self.name(other)} for {price}"))
        for seller,o in self.offers.items():
            if o["buyer"]==pid and self.clock.now_ms()<o["until"]:
                if self.cash[pid]>=o["price"]:out.append(option(f"accept:{seller}:{o['id']}",f"Buy {self.ASSETS[o['asset']]} from {self.name(seller)} · {o['price']}"))
                if o["price"]>4:out.append(option(f"counter:{seller}:{o['id']}",f"Counter {self.name(seller)} at {o['price']-4}"))
        return out
    def take_action(self,pid,target):
        self._expire()
        parts=target.split(":")
        if parts[0]=="cancel":self.offers.pop(pid,None)
        elif parts[0]=="sell":
            _,other,a,price=parts;self.counter+=1
            self.offers[pid]=dict(buyer=other,asset=int(a),price=int(price),until=self.clock.now_ms()+12000,id=self.counter)
        else:
            _,seller,oid=parts;o=self.offers.get(seller)
            if not o or o["id"]!=int(oid):return
            if parts[0]=="counter":
                # Counter is a request; the original owner can cancel or let the new price be accepted.
                # Never change the seller's price automatically: cancel and notify them of the request.
                self.requests[seller]=card("Counter request",f"{self.name(pid)} asks for {self.ASSETS[o['asset']]} at {o['price']-4}.")
                del self.offers[seller]
            elif o["asset"] in self.assets[seller] and self.cash[pid]>=o["price"]:
                self.cash[pid]-=o["price"];self.cash[seller]+=o["price"]
                self.assets[seller].remove(o["asset"]);self.assets[pid].append(o["asset"])
                self.trades.append((seller,pid,o["asset"],o["price"]));del self.offers[seller]
    def finished(self):return False
    def private(self,pid):
        b=self.public()
        if pid in self.requests:b["cards"].append(self.requests[pid])
        b["cards"] += [card("Private contract"," + ".join(self.ASSETS[a] for a in self.contract[pid])+" · bonus 30"),card("Assets",", ".join(self.ASSETS[a] for a in self.assets[pid]) or "None")]
        b["meters"]=[meter("Cash",self.cash[pid]," chips")]
        return b
    def public(self):
        b=super().public();b["cards"] += [card("Deal sealed",f"{self.name(s)} ↔ {self.name(p)}") for s,p,_,_ in self.trades[-5:]]
        if self.phase in (Phase.REVEAL,Phase.SCOREBOARD,Phase.WINNER_CELEBRATION):
            b["cards"] += [card("Transaction",f"{self.name(s)} → {self.name(p)}: {self.ASSETS[a]} for {price}") for s,p,a,price in self.trades]
        return b
    def finish_stage(self):
        self.offers.clear()
        if self.round_num==self.total_rounds:
            for p in self.round_players:
                bonus=30 if set(self.contract[p])<=set(self.assets[p]) else 0
                self.award(p,self.cash[p]+bonus+len(self.assets[p])*3)
                self.rows.append(card(self.name(p),f"{self.cash[p]} cash · {bonus} contract bonus · {len(self.assets[p])} assets"))
        self.completed("Market closed",f"{len(self.trades)} trades completed. "+("Contracts settled." if self.round_num==self.total_rounds else "Holdings carry to the next market."))


class InvestmentPreview(Workshop):
    mode_id="terrible_investments";display_name="Terrible Investments";board_kind="startup"
    description="Invent a product, invest in another startup, manage a risk and settle real simulated profits."
    instructions="Pitch your assigned combination, invest in a rival, then choose insurance, a pivot or expansion before a market shock."
    total_rounds_default=3
    OBJECTS=("Toaster","Ski lift","Alarm clock","Kettle","Robot","Umbrella","Sofa","Blender")
    CUSTOMERS=("Retired astronauts","Cats","University students","Royalty","Tourists","Magicians")
    EVENTS=(("Factory defects","Insure"),("Demand doubles","Expand"),("Customers need a new use","Pivot"))
    def setup(self):
        super().setup()
        self.brief={p:" + ".join(self.rng.sample(self.OBJECTS,2))+" for "+self.rng.choice(self.CUSTOMERS) for p in self.round_players}
        self.pitches={};self.invest={};self.plans={};self.event=self.EVENTS[self.rng.randrange(3)]
        if self.round_num==1:self.bank={p:20 for p in self.round_players}
        self.stage_title="Pitch an invention";self.prompt_text="Make your assigned combination sound irresistible."
    def text_task(self,pid):
        return "Invent "+self.brief[pid]+". Give it a name and a one-sentence advertisement." if self.stage==0 else None
    def available(self,pid):
        if self.stage==1:return [option(p,self.name(p),self.pitches[p]) for p in self.round_players if p!=pid]+[option("bank","Keep your 5 chips")]
        return options(("Insure","Pivot","Expand"),"Choose a risk strategy")
    def public(self):
        b=super().public()
        if self.stage>=1:b["cards"] += [card(self.name(p),v,self.brief[p]) for p,v in self.pitches.items()]
        return b
    def private(self,pid):
        b=self.public();b["meters"]=[meter("Available cash",self.bank[pid]," chips")]
        return b
    def finish_stage(self):
        if self.stage==0:
            self.pitches={p:self.submissions.get(p,self.brief[p]) for p in self.round_players};self._stage("Invest","Invest five chips in one rival or keep your cash.",20000)
        elif self.stage==1:
            self.invest={p:v for p,v in self.submissions.items() if v!="bank" and self.bank[p]>=5}
            for p in self.invest:self.bank[p]-=5
            self._stage("Operate your company","Choose protection, a pivot, or expansion before the event is revealed.",18000)
        else:
            votes=Counter(self.invest.values());event,winner=self.event;profits={}
            for p in self.round_players:
                plan=self.picked(p,("Insure","Pivot","Expand"))
                profit=4+votes[p]*2+(8 if plan==winner else -2 if plan=="Expand" else 0)
                self.bank[p]+=profit;profits[p]=profit
                self.rows.append(card(self.name(p)+" · "+plan,f"{profit:+} operating profit · {votes[p]} investors"))
            for p,v in self.invest.items():self.bank[p]+=max(1,profits[v]//2)
            if self.round_num==self.total_rounds:
                for p in self.round_players:self.award(p,self.bank[p])
            self.completed(event,"Correct response: "+winner+". Cash and investor returns carry forward.")
