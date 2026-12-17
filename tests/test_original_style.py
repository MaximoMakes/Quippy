from __future__ import annotations

import unittest
from quippy.core.classic import ClassicGame, ClassicSettings, Matchup, FinalEntry
from quippy.core.types import Phase, RoomCode, MatchId


class TestOriginalStyle(unittest.TestCase):
    def make_game(self):
        game = ClassicGame(RoomCode("TEST"), prompts=["A joke"], seed=1)
        players = [game.add_player(name)[0] for name in ("Abe", "Bea", "Cal", "Dee")]
        return game, players

    def test_three_round_default_and_double_points(self):
        game, (a, b, c, d) = self.make_game()
        self.assertEqual(ClassicSettings().total_rounds, 3)
        game.round_num = 2
        m = Matchup(MatchId("m"), "A joke", a.id, b.id, "one", "two")
        m.votes_a.update([c.id, d.id])
        game.matchups = [m]
        game._score_current_matchup()
        self.assertEqual(m.points_a, 2500)
        self.assertEqual(m.points_b, 0)
        self.assertTrue(m.landslide)

    def test_stacked_final_votes_and_reject_invalid_ballot(self):
        game, (a, b, c, d) = self.make_game()
        game.round_num = 3
        game.final_entries = [FinalEntry(p.id, p.name) for p in (a, b, c, d)]
        game._set_phase(Phase.FINAL_VOTING, 30000)
        serial = game.matchup_serial
        self.assertEqual(game.project_for_player(a.id)["maxPicks"], 3)
        bad = game.handle_player_command(a.id, "final_vote", {"picks": [1, 0, 1], "n": serial})
        self.assertFalse(bad.ok)
        self.assertEqual(len(game.final_entries[1].votes), 0)
        good = game.handle_player_command(a.id, "final_vote", {"picks": [1, 1, 1], "n": serial})
        self.assertTrue(good.ok)
        self.assertEqual(len(game.final_entries[1].votes), 3)
        game._score_final_voting()
        self.assertEqual(b.score, 900)

    def test_voter_labels_only_revealed_and_respect_display_order_and_anonymity(self):
        game, (a, b, c, d) = self.make_game()
        game.round_num = 1
        m = Matchup(MatchId("m"), "A joke", a.id, b.id, "one", "two")
        m.swap_display = True
        m.votes_a.add(c.id)
        m.votes_b.add(d.id)
        game.matchups = [m]
        game._set_phase(Phase.VOTING, 20000)
        voting = game.project_for_presentation()["matchup"]
        self.assertNotIn("votersA", voting)
        self.assertNotIn("votersB", voting)
        game._score_current_matchup()
        reveal = game.project_for_presentation()["matchup"]
        self.assertEqual([v["name"] for v in reveal["votersA"]], [d.name])
        self.assertEqual([v["name"] for v in reveal["votersB"]], [c.name])
        game.settings.anonymous_results = True
        reveal = game.project_for_presentation()["matchup"]
        self.assertEqual(reveal["votersA"], [])
        self.assertEqual(reveal["votersB"], [])
