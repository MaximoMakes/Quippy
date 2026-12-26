import unittest

from quippy.ai import provider


class TestSpeakable(unittest.TestCase):
    def test_messy_player_text(self):
        say = provider.prepare_spoken_text
        self.assertEqual(say("😂🔥 my cat"), "my cat.")
        self.assertEqual(say("🦆"), "Some emojis.")
        self.assertEqual(say("WHY IS THE DOG ON FIRE"), "Why is the dog on fire.")
        self.assertEqual(say("idk, 50% w/ fries & see http://x.y/z"), "I don't know, 50 percent with fries and see a link.")
        self.assertEqual(say("nooooooooo"), "nooo.")

    def test_no_real_person_clones(self):
        self.assertEqual(provider.REFERENCE_NARRATORS, {})


class TestStudioScores(unittest.TestCase):
    def test_every_studio_game_finishes_and_scores_match_points(self):
        from tests.test_studio import StudioTests
        from quippy.core.games import STUDIO_MODES
        from quippy.core.types import Phase

        h = StudioTests()
        for cls in STUDIO_MODES:
            g = h.game(cls, max(cls.min_players, 4))
            for _ in range(200):
                if g.phase == Phase.WINNER_CELEBRATION:
                    break
                if g.phase == Phase.ANSWERING:
                    for p in g.ids:
                        if g.choices(p) and g.remaining_ms() > 300:
                            h.send(g, p)
                h.step(g)
            with self.subTest(game=cls.mode_id):
                self.assertEqual(g.phase, Phase.WINNER_CELEBRATION)
                for p in g.ids:
                    self.assertEqual(g.players[p].score, g.points[p] * 100)
                self.assertEqual(g.no_points, not g.points)
                print(cls.mode_id, "scored" if g.points else "team/no points")


class TestPartyGames(unittest.TestCase):
    def test_sweep_pays_bonus(self):
        from tests.test_studio import StudioTests
        from quippy.core.games.party import PettyCourt

        g = StudioTests().game(PettyCourt, 4)
        star = g.ids[0]
        g.ballot({p: p for p in g.ids})
        pick = next(k for k, v in g.labels.items() if v == star)
        g.locked = {p: pick for p in g.ids if p != star}
        g.crown()
        self.assertEqual(g.points[star], 5)
        self.assertEqual(g.players[star].score, 500)
