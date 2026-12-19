"""Exercise ten seeds per preview with reconnects and two games in each room."""

from quippy.core.games import PREVIEW_MODES
from quippy.core.clock import FakeClock
from quippy.core.types import Phase
import json, random


def main():
    for k, cls in PREVIEW_MODES.items():
        for seed in range(10):
            rnd = random.Random(seed)
            g = cls("X", clock=FakeClock(), seed=seed)
            ids = [
                g.add_player(str(i))[0].id for i in range(rnd.randint(cls.min_players, cls.max_players))
            ]
            for repeat in range(2):
                for p in ids:
                    g.set_player_connected(p, True)
                assert g.handle_host_command("__host__", "start", {}).ok
                for step in range(130):
                    if g.phase == Phase.WINNER_CELEBRATION:
                        break
                    if rnd.random() < 0.25:
                        p = rnd.choice(ids)
                        g.set_player_connected(p, not g.players[p].connected)
                    for p in ids:
                        state = g.project_for_player(p)
                        if not g.players[p].connected or rnd.random() < 0.25:
                            continue
                        choices = state.get("action", {}).get("choices", [])
                        args = dict(
                            serial=g.phase_serial,
                            text="Some sample text for now",
                            paths=[[[50, 50, 100]]],
                        )
                        if choices:
                            args.update(target=rnd.choice(choices)["id"], revision=g.revisions[p])
                            g.handle_player_command(p, "action", args)
                        elif state["screen"] == "answer":
                            g.handle_player_command(p, "answer", args)
                    json.dumps(g.project_for_host())
                    g.clock.advance(max(g.remaining_ms() + 1, 9000))
                    g.tick()
                assert g.phase == Phase.WINNER_CELEBRATION, (k, seed, g.stage, g.phase)
                g.handle_host_command("__host__", "return_lobby", {})
        print(k)


if __name__ == "__main__":
    main()
