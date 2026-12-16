"""Phase 15 & 16 Tests: Large-party capacity (24 & 64 players) and randomized game fuzzing."""

from __future__ import annotations

import random
import unittest

from quippy.core.classic import ClassicGame, ClassicSettings
from quippy.core.clock import FakeClock
from quippy.core.types import Phase, RoomCode


class TestSoakAndCapacity(unittest.TestCase):
    def test_large_party_24_and_64_players(self) -> None:
        prompts = [f"Prompt #{i}: _____" for i in range(100)]
        for n_players in (24, 64):
            clock = FakeClock()
            game = ClassicGame(
                RoomCode("BIGP"),
                prompts=prompts,
                clock=clock,
                seed=n_players,
                settings=ClassicSettings(total_rounds=2, include_intro=False, fast_paced=True),
            )
            for i in range(n_players):
                p, err = game.add_player(f"P{i+1}")
                self.assertIsNotNone(p, err)

            host = next(iter(game.players.values()))
            self.assertTrue(game.handle_host_command(host.id, "start", {}).ok)
            self.assertEqual(game.phase, Phase.ANSWERING)

            # All players answer
            for pid in list(game.players):
                for _ in range(2):
                    proj = game.project_for_player(pid)
                    if proj["screen"] == "answer":
                        game.handle_player_command(pid, "answer", {"text": f"Ans {pid}", "prompt": proj["prompt"]})
            game.tick()
            self.assertEqual(game.phase, Phase.VOTING)

            # Fast-forward through all matchups
            for _ in range(n_players):
                clock.advance(20_000)
                game.tick()
                clock.advance(10_000)
                game.tick()
            self.assertEqual(game.phase, Phase.SCOREBOARD)

    def test_randomized_fuzz_100_games(self) -> None:
        prompts = [f"Fuzz prompt {i}" for i in range(20)]
        rng = random.Random(999)
        for seed in range(100):
            clock = FakeClock()
            n = rng.randint(3, 8)
            game = ClassicGame(RoomCode("FUZZ"), prompts=prompts, clock=clock, seed=seed, settings=ClassicSettings(total_rounds=2, include_intro=False))
            pids = [game.add_player(f"F{i}")[0].id for i in range(n)]  # type: ignore[union-attr]
            game.handle_host_command(pids[0], "start", {})
            prev_ver = game.state_version

            for _ in range(40):
                if game.phase == Phase.WINNER_CELEBRATION:
                    break
                pid = rng.choice(pids)
                proj = game.project_for_player(pid)
                if proj["screen"] == "answer":
                    game.handle_player_command(pid, "answer", {"text": "fuzz", "prompt": proj["prompt"]})
                elif proj["screen"] == "vote":
                    game.handle_player_command(pid, "vote", {"pick": rng.choice(["A", "B", "ABSTAIN"]), "n": proj["n"]})
                elif proj["screen"] == "finalVote":
                    game.handle_player_command(pid, "final_vote", {"abstain": True, "n": proj["n"]})
                elif game.phase == Phase.SCOREBOARD:
                    game.handle_host_command(pids[0], "next_round", {})
                clock.advance(10_000)
                game.tick()
                self.assertGreaterEqual(game.state_version, prev_ver)
                prev_ver = game.state_version

            for p in game.players.values():
                self.assertGreaterEqual(p.score, 0)


if __name__ == "__main__":
    unittest.main()
