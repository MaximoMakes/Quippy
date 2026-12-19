"""Local deterministic ten-room projection/action benchmark (not network latency)."""
import time
import statistics
import json
from quippy.core.games import PREVIEW_MODES
from quippy.core.clock import FakeClock
from quippy.core.types import Phase

def main():
    rooms=[]
    for i in range(10):
        cls=list(PREVIEW_MODES.values())[i%3]
        g=cls(f"T{i:03}",clock=FakeClock(),seed=i)
        for j in range(6):g.add_player(f"P{j}")
        g.handle_host_command("__host__","start",{})
        rooms.append(g)
    times=[]
    count=0
    for step in range(150):
        for g in rooms:
            if g.phase==Phase.WINNER_CELEBRATION:continue
            start=time.perf_counter()
            if g.phase==Phase.ANSWERING:
                for pid in g.round_players:
                    choices=g.choices(pid)
                    if choices:
                        g.handle_player_command(pid,"action",dict(serial=g.phase_serial,revision=g.revisions[pid],target=choices[0]["id"]))
                        count+=1
                    elif g.project_for_player(pid)["screen"]=="answer":
                        g.handle_player_command(pid,"answer",dict(serial=g.phase_serial,text=f"Film line {pid}"))
                        count+=1
            for pid in g.round_players:g.project_for_player(pid)
            g.project_for_host();g.project_for_presentation()
            g.clock.advance(1000);g.tick()
            times.append((time.perf_counter()-start)*1000)
    print(json.dumps(dict(rooms=10,players=60,actions=count,samples=len(times),median_ms=round(statistics.median(times),3),p95_ms=round(sorted(times)[int(.95*(len(times)-1))],3),max_ms=round(max(times),3)),indent=2))
if __name__=="__main__":main()
