from .session import Session, card, Counter
from ..types import Phase


class Deals(Session):
    mode_id = "deal_room"
    display_name = "The Deal Room"
    description = "Trade assets in private, counter a price or keep a secret pair together."
    max_players = 10
    assets = [
        "Mascot",
        "Haunted vending machine",
        "Parmesan",
        "Island",
        "Moon buggy",
        "Palace",
        "Yacht",
        "Telescope",
        "Castle",
        "Airship",
    ]

    def begin(self):
        self.cash = dict.fromkeys(self.ids, 100)
        self.owned = {p: [a] for p, a in zip(self.ids, self.assets)}
        self.want = {p: self.rng.sample(self.assets[: len(self.ids)], 2) for p in self.ids}
        self.offers = {}
        self.log = []
        self.day = 0
        self.partners = {}

        self.market()

    def now(self):
        return (self.pause_began_ms if self.paused else self.clock.now_ms()) - self.phase_start_ms

    def market(self):
        self.day += 1
        self.scene(
            f"Market {self.day}",
            "Parmesan counts as construction material. Each asset pays 20. Complete a private pair for 80 more.",
            60,
        )
        self.refresh()

    def refresh(self):
        self.tasks = {}
        self.actions = {}
        for p in self.ids:

            def add(label, record):
                self.actions[p, label] = record

            clue = (
                f"Cash {self.cash[p]} · Own: "
                + (", ".join(self.owned[p]) or "nothing")
                + " · Pair: "
                + " + ".join(self.want[p])
            )
            if p in self.partners:
                clue += " · Partner: " + self.name(self.partners[p])
            offer = next((o for o in self.offers.values() if p in o[:2]), None)
            if offer:
                seller, buyer, bundle, price, deadline, actor = offer
                clue += (
                    " · "
                    + self.name(seller)
                    + " → "
                    + self.name(buyer)
                    + " · "
                    + ", ".join(bundle)
                    + f" for {price}"
                )
                add("Cancel", ("cancel", seller))
                if p == actor:
                    add("Accept", ("accept", seller))
                    for cost in (10, 30, 50):
                        if cost != price and self.cash[buyer] >= cost:
                            add(f"Counter {cost}", ("counter", seller, cost))
            else:
                bundles = [(asset,) for asset in self.owned[p]]
                if len(bundles) > 1:
                    bundles.append(tuple(self.owned[p]))
                for q in self.ids:
                    if (
                        p == q
                        or not self.players[q].connected
                        or any(q in x[:2] for x in self.offers.values())
                    ):
                        continue
                    for bundle in bundles:
                        for price in (10, 30, 50):
                            if price <= self.cash[q]:
                                add(
                                    f"Sell {', '.join(bundle)} to {self.name(q)} for {price}",
                                    ("sell", q, bundle, price),
                                )
            self.ask(p, "Contract desk", clue, [label for owner, label in self.actions if owner == p])
            self.revisions[p] += 1

    def private(self, p):
        out = super().private(p)
        for offer in self.offers.values():
            if p in offer[:2]:
                out["description"] += f" · {max(0,(offer[4]-self.now()+999)//1000)}s"
        return out

    def finished(self):
        return not self.stage_title.startswith("Market") and super().finished()

    def expire(self):
        for seller, o in list(self.offers.items()):
            if self.now() >= o[4] or any(not self.players[x].connected for x in o[:2]):
                del self.offers[seller]
                self.refresh()
                self._bump()

    def tick(self):
        if self.phase == Phase.ANSWERING and not self.paused:
            self.expire()
        return super().tick()

    def handle_player_command(self, p, cmd, data):
        if self.phase == Phase.ANSWERING:
            self.expire()
        return super().handle_player_command(p, cmd, data)

    def set_player_connected(self, p, connected):
        super().set_player_connected(p, connected)
        if self.phase == Phase.ANSWERING and self.stage_title.startswith("Market"):
            self.expire()
            self.refresh()

    def accept(self, p, item, value):
        if not self.stage_title.startswith("Market"):
            return super().accept(p, item, value)
        verb, q, *extra = self.actions[p, item]
        if verb == "sell":
            self.offers[p] = (p, q, *extra, self.now() + 12000, q)
        else:
            seller, buyer, bundle, price, _, actor = self.offers.pop(q)
            if verb == "accept":
                self.cash[buyer] -= price
                self.cash[seller] += price
                for asset in bundle:
                    self.owned[seller].remove(asset)
                    self.owned[buyer].append(asset)
                self.log.append(
                    card(
                        self.name(seller) + " → " + self.name(buyer),
                        ", ".join(bundle) + f" for {price}",
                    )
                )
                self.rows = [card("Contract sealed", f"{len(self.log)} trades completed")]
            if verb == "counter":
                self.offers[q] = (
                    seller,
                    buyer,
                    bundle,
                    extra[0],
                    self.now() + 12000,
                    buyer if actor == seller else seller,
                )
        self.refresh()

    def finish_stage(self):
        self.offers.clear()
        if self.stage_title == "Nominate a lot":
            lots = [(p, x) for p, x in self.locked.items() if x != "Pass"]
            if not lots:
                return self.market()
            self.seller, self.lot = self.rng.choice(lots)
            self.scene(
                "Sealed auction",
                self.name(self.seller) + " offers " + self.lot + ". Tied bids leave it unsold.",
                18,
            )
            for p in self.ids:
                if p != self.seller:
                    self.ask(
                        p,
                        "Sealed bid",
                        f"{self.cash[p]} cash · Pair: " + " + ".join(self.want[p]),
                        ["Pass"] + [str(c) for c in (10, 20, 30, 40, 50) if c <= self.cash[p]],
                    )
            return
        if self.stage_title == "Sealed auction":
            bids = sorted([(int(x), p) for p, x in self.locked.items() if x != "Pass"], reverse=True)
            if bids and (len(bids) == 1 or bids[0][0] > bids[1][0]):
                price, buyer = bids[0]
                self.owned[self.seller].remove(self.lot)
                self.owned[buyer].append(self.lot)
                self.cash[self.seller] += price
                self.cash[buyer] -= price
                self.log.append(card("Auction · " + self.lot, self.name(buyer) + f" paid {price}"))
            return self.market()
        if self.stage_title == "Partnership":
            for p, choice in self.locked.items():
                for q in self.ids:
                    if choice == "Partner with " + self.name(q) and self.locked.get(
                        q
                    ) == "Partner with " + self.name(p):
                        self.partners[p] = q
            return self.market()
        if self.day == 1:
            self.scene(
                "Nominate a lot", "One volunteer’s asset will be auctioned. Minimum price 10.", 15
            )
            for p in self.ids:
                self.ask(p, "Volunteer an asset", "Winner takes ownership.", ["Pass"] + self.owned[p])
            return
        if self.day == 2:
            self.scene(
                "Partnership",
                "Mutual partners earn 20 each if either partner completes a pair in the final market.",
                15,
            )
            for p in self.ids:
                self.ask(
                    p,
                    "Secret handshake",
                    "One market only.",
                    ["Pass"] + ["Partner with " + self.name(q) for q in self.ids if q != p],
                )
            return
        rows = []
        for p in self.ids:
            bonus = 80 if set(self.want[p]) <= set(self.owned[p]) else 0
            partner = self.partners.get(p)
            if partner and (bonus or set(self.want[partner]) <= set(self.owned[partner])):
                bonus += 20
            self.points[p] = self.cash[p] + 20 * len(self.owned[p]) + bonus
            rows.append(
                card(self.name(p), " + ".join(self.want[p]) + f" · bonus {bonus} · cash {self.cash[p]}")
            )
        self.done("Settlement", "Contracts and prices are now public.", rows + self.log)


class Startup(Session):
    mode_id = "terrible_investments"
    display_name = "Terrible Investments"
    description = "Pitch a startup, invest, then rescue it from a product defect."

    def begin(self):
        self.products = {
            p: self.rng.choice(
                ["Treadmill toaster", "Inflatable keyboard", "Solar umbrella", "Self-driving bathtub"]
            )
            + " for "
            + self.rng.choice(["retired astronauts", "opera singers", "park rangers"])
            for p in self.ids
        }
        self.books = {p: [] for p in self.ids}
        self.profit = Counter()
        self.returns = Counter()
        self.cycle = 0
        self.scene("Bad Ideas", "Name and advertise your product. Choose a price.", 35)
        for p in self.ids:
            self.ask(p, self.products[p], "High prices halve demand.", ["10", "20", "30"], text=True)

    def invest(self):
        gallery = [
            dict(
                card(
                    self.name(p),
                    self.pitch.get(p, self.products[p]) + " · " + self.price.get(p, "10"),
                    f"Profit {self.profit[p]}",
                ),
                art=[self.logos.get(p, [])],
            )
            for p in self.ids
        ]
        self.scene(
            "Fund a founder",
            "Risk 10. Earn 15 if the company makes 20 this cycle, otherwise lose your stake.",
            25,
            gallery,
        )
        for p in self.ids:
            self.ask(
                p,
                "Invest 10",
                "Pick another founder or keep your money.",
                ["Hold"] + [self.name(q) for q in self.ids if q != p],
                rows=self.books[p],
            )

    def private(self, p):
        out = super().private(p)
        if self.stage_title not in ("Fund a founder", "Logo") and p in self.books:
            out["cards"] = self.books[p] + out.get("cards", [])
        return out

    def finish_stage(self):
        if self.stage == 1:
            self.pitch = self.submissions.copy()
            self.price = self.locked.copy()
            self.scene("Logo", "Sketch the brand.", 25)
            for p in self.ids:
                self.ask(p, self.products[p], "Create a logo.", ["Save logo"], draw=12)
        elif self.stage == 2:
            self.logos = self.submissions.copy()
            self.invest()
        elif self.stage_title == "Fund a founder":
            self.bets = self.locked.copy()
            self.scene(
                "Operating plan",
                "Defect or demand slump ahead. Insurance costs 5 and covers defects. Expansion risks 15 in a slump.",
                15,
            )
            self.everyone(
                "Choose privately", "Pivot adds 5 in either event.", ["Insurance", "Pivot", "Expand"]
            )
        elif self.stage_title == "Operating plan":
            self.plan = self.locked.copy()
            self.event = self.rng.choice(["Defect", "Slump"])
            self.scene(
                self.event,
                "Every second unit failed." if self.event == "Defect" else "Customers stopped buying.",
                18,
            )
            self.everyone(
                "Respond",
                "Recall costs 10 and avoids defect losses. Rebrand costs 5 and avoids a slump. Otherwise lose 25.",
                ["Recall", "Rebrand", "Wait"],
            )
        else:
            gains = {}
            for p in self.ids:
                price = int(self.price.get(p, "10"))
                defect = self.event == "Defect"
                move = self.locked.get(p, "Wait")
                plan = self.plan.get(p, "Pivot")
                cost = {"Recall": 10, "Rebrand": 5, "Wait": 0}[move]
                safe = (defect and (plan == "Insurance" or move == "Recall")) or (
                    not defect and move == "Rebrand"
                )
                gains[p] = (
                    price * (1 if price > 15 else 2)
                    + list(self.bets.values()).count(self.name(p)) * 10
                    + {"Insurance": -5, "Pivot": 5, "Expand": 15 if defect else -15}[plan]
                    - cost
                    - (0 if safe else 25)
                )
                self.profit[p] += gains[p]
                sales = price * (1 if price > 15 else 2)
                investment = list(self.bets.values()).count(self.name(p)) * 10
                self.books[p].append(
                    card(
                        self.event,
                        f"Sales {sales} · Funding {investment} · {plan} {gains[p]-sales-investment+cost+(0 if safe else 25):+} · Response −{cost} · Loss {0 if safe else 25}",
                        f"Net {gains[p]:+}",
                    )
                )
            for p, x in self.bets.items():
                for q in self.ids:
                    if self.name(q) == x:
                        self.returns[p] += 5 if gains[q] >= 20 else -10
            self.cycle += 1
            if self.cycle < 2:
                return self.invest()
            self.done(
                "Annual report",
                "Founder profit and investment returns are separate.",
                [
                    card(
                        self.name(p),
                        self.pitch.get(p, self.products[p]),
                        f"Profit {self.profit[p]} · Investor return {self.returns[p]}",
                    )
                    for p in self.ids
                ],
            )
