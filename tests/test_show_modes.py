import unittest
from quippy.core.show_modes import CourtGame,RelayGame,NewsGame
from quippy.core.types import Phase,RoomCode

class TestShowModes(unittest.TestCase):
    def setup_game(self,cls):
        g=cls(RoomCode("TEST"),prompts=["sample"],seed=3)
        players=[g.add_player(f"Player {i}")[0] for i in range(4)]
        self.assertTrue(g.handle_host_command("__host__","start",{}).ok)
        return g,players
    def test_court_roles(self):
        g,players=self.setup_game(CourtGame)
        g.handle_host_command("__host__","skip_phase",{})
        for p in players:
            self.assertIn("writingRole",g.project_for_player(p.id))
        g.handle_host_command("__host__","skip_phase",{})
        m=g.project_for_presentation()["matchup"]
        self.assertEqual({m["roleA"],m["roleB"]},{"DEFENCE","PROSECUTION"})
    def test_relays(self):
        for cls in (RelayGame,NewsGame):
            g,players=self.setup_game(cls)
            for stage in range(3):
                for p in players:
                    d=g.project_for_player(p.id)
                    self.assertEqual(d["screen"],"writePrompt")
                    if stage==1: self.assertNotIn(p.id,d["writeContext"])
                    self.assertTrue(g.handle_player_command(p.id,"write_prompt",{"serial":g.phase_serial,"text":f"stage{stage}-{p.id}"}).ok)
                g.tick()
            self.assertEqual(g.phase,Phase.FINAL_VOTING)
            self.assertEqual(len(g.final_entries),4)
            for e in g.final_entries:
                self.assertIn("stage2-"+e.author,e.answer)
            self.assertTrue(g.handle_host_command("__host__","skip_phase",{}).ok)
            self.assertTrue(g.handle_host_command("__host__","skip_phase",{}).ok)
            self.assertEqual(g.phase,Phase.SCOREBOARD)
