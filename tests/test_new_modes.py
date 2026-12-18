import unittest

from quippy.core.clock import FakeClock
from quippy.core.modes_new import BluffBattleGame, TheImpostorGame, ChainReactionGame
from quippy.core.types import Phase, RoomCode
from quippy.server.rooms import build_default_registry


class NewModes(unittest.TestCase):
    def setup(self, cls, n=4):
        g = cls(RoomCode("TEST"), clock=FakeClock(), seed=7)
        ps = [g.add_player(f"Player {i}")[0].id for i in range(n)]
        self.assertTrue(g.handle_host_command("__host__", "start", {}).ok)
        return g, ps

    def submit(self, g, p, text):
        self.assertTrue(g.handle_player_command(p,"answer",{"text":text,"serial":g.phase_serial}).ok)

    def vote(self, g, p, pick):
        self.assertTrue(g.handle_player_command(p,"vote",{"target":pick,"serial":g.phase_serial}).ok)
        self.assertFalse(g.handle_player_command(p,"vote",{"target":pick,"serial":g.phase_serial}).ok)

    def test_bluff_opaque_ballot_and_score(self):
        g, ps = self.setup(BluffBattleGame)
        self.submit(g,ps[0],g.truth)
        self.submit(g,ps[1],"A plausible lie.")
        self.submit(g,ps[2],"A plausible lie!")
        self.submit(g,ps[3],"Another lie.")
        g.tick()
        self.assertEqual(g.phase, Phase.VOTING)
        self.assertEqual(len(g.project_for_presentation()["options"]),3)
        self.assertTrue(all(set(o)=={"id","text"} for o in g.project_for_presentation()["options"]))
        self.assertEqual(g.project_for_player(ps[0])["screen"],"hold")
        truth = next(e["id"] for e in g.entries if e.get("truth"))
        lie = next(e["id"] for e in g.entries if ps[1] in e["authors"])
        self.assertFalse(g.handle_player_command(ps[1],"vote",{"target":lie}).ok)
        self.vote(g,ps[1],truth)
        self.vote(g,ps[2],truth)
        self.vote(g,ps[3],lie)
        g.tick()
        self.assertEqual(g.phase,Phase.REVEAL)
        self.assertEqual([g.players[p].score for p in ps], [200,250,250,0])
        self.assertTrue(g.last_results[0]["isTruth"])

    def test_impostor_private_role_and_final_guess(self):
        g, ps = self.setup(TheImpostorGame)
        self.assertNotIn(g.secret, str(g.project_for_presentation()))
        self.assertNotIn(g.secret, g.project_for_player(g.impostor)["prompt"])
        insiders = [p for p in ps if p != g.impostor]
        self.assertIn(g.secret.upper(),g.project_for_player(insiders[0])["prompt"])
        self.assertFalse(g.handle_player_command(insiders[0],"answer",{"text":g.secret}).ok)
        for i,p in enumerate(ps):self.submit(g,p,f"clue {i}")
        g.tick()
        self.assertEqual(g.phase, Phase.ANSWERING)
        for i,p in enumerate(ps):self.submit(g,p,f"second clue {i}")
        g.tick()
        self.assertEqual(g.phase, Phase.VOTING)
        for p in insiders:self.vote(g,p,g.impostor)
        self.vote(g,g.impostor,insiders[0])
        g.tick()
        self.assertEqual(g.phase,Phase.ANSWERING)
        self.assertNotIn(g.secret, str(g.project_for_presentation()))
        self.assertEqual(g.project_for_player(insiders[0])["screen"], "hold")
        self.submit(g,g.impostor,g.secret)
        g.tick()
        self.assertEqual(g.phase,Phase.REVEAL)
        self.assertIn(g.secret,g.result_title)
        self.assertTrue(g.last_results[0]["isImpostor"])
        self.assertEqual(g.players[g.impostor].score,200)
        self.assertTrue(all(g.players[p].score==150 for p in insiders))

    def test_chain_blind_rotation_and_complete_ballot(self):
        g, ps = self.setup(ChainReactionGame)
        for stage in range(4):
            for i,p in enumerate(ps):
                state = g.project_for_player(p)
                if stage:
                    self.assertIn(f"beat-{stage-1}-writer-{(i-1)%4}",state["prompt"])
                if stage > 1:
                    self.assertNotIn(f"beat-{stage-2}",state["prompt"])
                self.submit(g,p,f"beat-{stage}-writer-{i}")
            g.tick()
        self.assertEqual(g.phase,Phase.VOTING)
        opts=g.project_for_presentation()["options"]
        self.assertEqual(len(opts),4)
        self.assertTrue(all("parts" not in o for o in opts))
        self.assertNotIn("chain0", [o["id"] for o in g.project_for_player(ps[0])["options"]])
        for i,p in enumerate(ps):
            state=g.project_for_player(p)
            self.assertEqual(state["evidence"][0]["text"],g.chains[(i-2)%4][-1])
            self.vote(g,p,"chain"+str((i-2)%4))
        g.tick()
        self.assertEqual(g.phase,Phase.REVEAL)
        self.assertTrue(all(g.players[p].score==200 for p in ps))
        self.assertEqual(g.last_results[0]["parts"][1:],[f"beat-{i}-writer-{i}" for i in range(4)])
        g.clock.advance(8_000);g.tick()
        self.assertEqual(g.phase,Phase.SCOREBOARD)

    def test_impostor_disconnect_timeout_and_chain_missing_writer(self):
        g, ps = self.setup(TheImpostorGame)
        for i,p in enumerate(ps):self.submit(g,p,f"clue {i}")
        g.tick()
        for i,p in enumerate(ps):self.submit(g,p,f"second clue {i}")
        g.tick()
        for p in ps:self.vote(g,p,next(o["id"] for o in g.project_for_player(p)["options"]))
        g.tick()
        g.set_player_connected(g.impostor,False)
        g.clock.advance(26_000);g.tick()
        self.assertEqual(g.phase,Phase.REVEAL)
        g, ps = self.setup(ChainReactionGame)
        g.set_player_connected(ps[0],False)
        for stage in range(4):
            for p in ps[1:]:self.submit(g,p,"line")
            g.tick()
        self.assertEqual(g.phase,Phase.VOTING)
        self.assertTrue(all(len(chain)==5 for chain in g.chains))
