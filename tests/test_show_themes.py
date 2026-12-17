import unittest
from quippy.core.show_modes import RelayGame,NewsGame
from quippy.core.types import RoomCode,Phase
from quippy.paths import package_dir

class TestShowThemes(unittest.TestCase):
    def test_relay_parts_only_on_completed_entries(self):
        for cls in (RelayGame,NewsGame):
            game=cls(RoomCode("TEST"),prompts=["sample"],seed=3)
            players=[game.add_player(f"Person {i}")[0] for i in range(4)]
            game.handle_host_command("__host__","start",{})
            for stage in range(3):
                self.assertNotIn("finalEntries",game.project_for_presentation())
                for p in players:
                    self.assertEqual(game.project_for_player(p.id)["relayStage"],stage)
                    game.handle_player_command(p.id,"write_prompt",{"serial":game.phase_serial,"text":f"Stage {stage}: {p.id} | literal pipe"})
                game.tick()
            self.assertEqual(game.phase,Phase.FINAL_VOTING)
            for e in game.project_for_presentation()["finalEntries"]:
                self.assertEqual(len(e["parts"]),3)
                self.assertIn(" | literal pipe",e["parts"][0])
                self.assertNotIn("author",e)
            game.final_entries[0].hidden=True
            self.assertEqual(game.project_for_presentation()["finalEntries"][0]["parts"],[])
    def test_local_assets(self):
        web=package_dir()/"web"
        for page in ("menu","host","player","presentation"):
            self.assertIn("/shared/show-themes.css",(web/page/"index.html").read_text())
        self.assertTrue((web/"shared/mode-gallery.js").is_file())
