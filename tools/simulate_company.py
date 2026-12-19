"""Reproducible offline company balance: no human enjoyment claims."""
import argparse
import csv
import random
from collections import Counter
from concurrent.futures import ProcessPoolExecutor

from quippy.core.games.company import Company, INCIDENTS, BY_ID, RESPONSES, resolve_company, plans, delayed_report
from quippy.core.modes_action import DisasterDepartmentGame
from quippy.core.clock import FakeClock
from quippy.core.types import Phase

LEGAL = plans(BY_ID)

def run_case(spec):
    n,policy,seed,version=spec
    rng=random.Random(seed+1000)
    if version=="original":
        g=DisasterDepartmentGame("TEST",clock=FakeClock(),seed=seed)
        ids=[g.add_player(str(i))[0].id for i in range(n)]
        g.handle_host_command("__host__","start",{})
        decisive=""
        for _ in range(5):
            for pid in ids:
                choices=g.choices(pid)
                if not choices:continue
                index=0 if policy=="fixed-first" else -1 if policy=="fixed-last" else rng.randrange(len(choices))
                if policy=="forecast-aware":
                    action=g.ACTIONS[g.roles[pid]]
                    index=max(range(len(action)),key=lambda j:sum(a*b for a,b in zip(action[j][3],(100-x for x in g.health))))
                g.take_action(pid,choices[index]["id"])
            g.finish_stage()
            if not decisive and min(g.health)<=0:decisive=str(g.crises[g.round_num-1][0])
            g.clock.advance(g.reveal_ms+1);g.tick()
            if g.phase==Phase.SCOREBOARD:g.handle_host_command("__host__","next_round",{})
            else:break
        return (version,n,policy,seed,int(g.survived==5),*g.health,decisive)
    deck=random.Random(seed).sample(INCIDENTS,5)
    state=Company()
    decisive=""
    consequences={}
    for i,incident in enumerate(deck):
        if i in consequences:
            label,impact=consequences[i]
            incident=(incident[0],label,incident[2],impact)
        if policy=="forecast-aware":
            # Only current report, current balance and next known obligations.
            def value(p):
                after,_=resolve_company(state,p,incident,final=i==4)
                values=[after.cash,after.trust,after.capacity]
                after_due=[x+d*.65 for x,d in zip(values,after.dues)]
                return (-after.failures,min(after_due),sum(after_due))
            feasible=[p for p in LEGAL if n>3 or not ({0,3}<={BY_ID[x].role for x in p})]
            plan=max(feasible,key=value)
        else:
            roles=[(j+i)%4 if n>3 else (j+i)%3 for j in range(n)]
            proposals=[]
            for role in roles:
                choices=[r.id for r in RESPONSES if r.role==role or (n==3 and role==0 and r.role==3)]
                proposals.append(choices[0] if policy=="fixed-first" else choices[-1] if policy=="fixed-last" else rng.choice(choices))
            counts=Counter(proposals)
            priority=i%4
            ranked=sorted(plans(proposals),key=lambda p:(-sum(counts[x] for x in p),sum(BY_ID[x].tokens for x in p),tuple(sorted((BY_ID[x].role-priority)%4 for x in p)),p))
            plan=ranked[0]
        report=delayed_report(i+1,plan)
        if report:consequences[i+3]=report
        old=state.failures
        state,_=resolve_company(state,plan,incident,final=i==4)
        if state.failures>old and not decisive:decisive=incident[0]
    return (version,n,policy,seed,int(not state.failures),state.cash,state.trust,state.capacity,decisive)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--seeds",type=int,default=500)
    ap.add_argument("--workers",type=int,default=2)
    ap.add_argument("--csv",default="company-balance.csv")
    ap.add_argument("--version",choices=["original","7.0-preview","both"],default="7.0-preview")
    args=ap.parse_args()
    versions=["original","7.0-preview"] if args.version=="both" else [args.version]
    policies=["fixed-first","fixed-last","random","forecast-aware"]
    specs=[(n,p,s,v) for v in versions for n in range(3,9) for p in policies for s in range(args.seeds)]
    totals=Counter()
    with open(args.csv,"w",newline="") as f,ProcessPoolExecutor(max_workers=max(1,min(2,args.workers))) as pool:
        w=csv.writer(f);w.writerow(["version","players","policy","seed","survived","cash","trust","capacity","decisive_incident"])
        for row in pool.map(run_case,specs,chunksize=32):
            w.writerow(row);totals[row[:3]]+=row[4]
    for v in versions:
        print(v)
        for n in range(3,9):print(n," | ".join(f"{p}: {totals[v,n,p]}/{args.seeds}" for p in policies))

if __name__=="__main__":main()
