import unittest
from quippy.core.clock import FakeClock
from quippy.core.types import Phase, RoomCode
from quippy.core.show_modes import CourtGame,RelayGame
from quippy.core.modes_extra import DoodleDuelGame,TheDefendantGame,TerribleInvestmentsGame,CertifiedLiarGame,AbsoluteCinemaGame,BreakingNewsGame,AbsoluteChaosGame

PNG="data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+cGOcAAAAASUVORK5CYII="

class ModeRegression(unittest.TestCase):
    def setup(self,cls,n=4):
        g=cls(RoomCode("TEST"),clock=FakeClock(),seed=8)
        players=[g.add_player(f"Player {i}")[0] for i in range(n)]
        self.assertTrue(g.handle_host_command("__host__","start",{}).ok)
        return g,players
    def answer(self,g,players,text="A good contribution"):
        for p in players:
            state=g.project_for_player(p.id)
            if state["screen"]=="answer":
                self.assertTrue(g.handle_player_command(p.id,"answer",{"serial":state["phaseSerial"],"text":text}).ok)
        g.tick()
    def test_court_authoritative_assignment_and_progress_even_with_audio(self):
        g,players=self.setup(CourtGame)
        g.set_narration_enabled(True)
        g.handle_host_command("__host__","skip_phase",{})
        self.assertFalse(g.narration_until_ms)
        for p in players:
            first=g.project_for_player(p.id)
            payload={"serial":first["phaseSerial"],"assignment":first["assignment"],"prompt":first["prompt"],"text":"I object!"}
            self.assertTrue(g.handle_player_command(p.id,"answer",payload).ok)
            self.assertFalse(g.handle_player_command(p.id,"answer",payload).ok)
            second=g.project_for_player(p.id)
            self.assertNotEqual(first["assignment"],second["assignment"])
            self.assertTrue(g.handle_player_command(p.id,"answer",{"serial":second["phaseSerial"],"assignment":second["assignment"],"prompt":second["prompt"],"text":"Overruled!"}).ok)
        self.assertEqual(g.phase,Phase.VOTING)
    def test_context_collapse_one_credit(self):
        g,players=self.setup(RelayGame)
        for i in range(3):
            for p in players:
                self.assertTrue(g.handle_player_command(p.id,"write_prompt",{"serial":g.phase_serial,"text":f"stage {i} by {p.name}"}).ok)
            g.tick()
        p=players[0];state=g.project_for_player(p.id);idx=state["options"][0]["idx"]
        self.assertEqual(state["maxPicks"],1)
        self.assertFalse(g.handle_player_command(p.id,"final_vote",{"picks":[idx,idx],"n":state["n"]}).ok)
        self.assertTrue(g.handle_player_command(p.id,"final_vote",{"picks":[idx],"n":state["n"]}).ok)
        self.assertFalse(g.handle_player_command(p.id,"final_vote",{"picks":[idx],"n":state["n"]}).ok)
        self.assertEqual(len(g.final_entries[idx].votes),1)
    def test_extra_host_projection_has_ready_players(self):
        g=DoodleDuelGame(RoomCode("TEST"))
        for i in range(3):g.add_player(f"Player {i}")
        out=g.project_for_host()
        self.assertEqual(len(out["playerStatuses"]),3)
        self.assertTrue(all(p["connected"] and p["status"]=="ready" for p in out["playerStatuses"]))
        self.assertTrue(g.handle_host_command("__host__","start",{}).ok)
        self.assertTrue(all(p["status"]=="writing" for p in g.project_for_host()["playerStatuses"]))
    def test_draw_projects_images_not_metadata(self):
        g,players=self.setup(DoodleDuelGame)
        self.assertFalse(g.handle_player_command(players[0].id,"answer",{"drawing":"data:text/html,<script>"}).ok)
        for p in players:
            self.assertTrue(g.handle_player_command(p.id,"answer",{"drawing":PNG,"serial":g.phase_serial}).ok)
        g.tick()
        tv=g.project_for_presentation();phone=g.project_for_player(players[0].id)
        self.assertTrue(all(o["drawing"]==PNG and o["text"]=="Drawing" for o in tv["options"]))
        self.assertEqual(phone["evidence"][0]["drawing"],PNG)
        self.assertNotEqual(g.assignments[players[0].id],players[0].id)
        for p in players:
            target=g.assignments[p.id]
            choice=str(g.DOODLE_PROMPTS.index(g.subjects[target]))
            self.assertIn(choice,[o["id"] for o in g.project_for_player(p.id)["options"]])
            self.assertTrue(g.handle_player_command(p.id,"vote",{"target":choice}).ok)
            self.assertFalse(g.handle_player_command(p.id,"vote",{"target":choice}).ok)
        g.tick()
        self.assertTrue(all(r["drawing"]==PNG for r in g.project_for_presentation()["results"]))
        self.assertTrue(all(p.score==300 for p in players))
    def test_trial_jury_and_voice_hold(self):
        g,players=self.setup(TheDefendantGame)
        g.set_narration_enabled(True)
        self.answer(g,players)
        self.assertEqual(g.phase,Phase.ANSWERING)
        self.assertEqual(g.stage,1)
        g.complete_narration(g.phase_serial,grace=False)
        self.assertIn("Jury exhibits",g.project_for_player(g.defendant)["prompt"])
        self.answer(g,players,"Closing argument")
        self.assertEqual(g.phase,Phase.VOTING)
        self.assertTrue(g.narration_until_ms)
        self.assertFalse(g.handle_player_command(g.defendant,"vote",{"target":"guilty"}).ok)
        self.assertFalse(g.handle_player_command(g.prosecutor,"vote",{"target":"guilty"}).ok)
        self.assertEqual(len(g.project_for_presentation()["evidence"]),4)
        for p in players:
            if p.id not in (g.defendant,g.prosecutor):self.assertTrue(g.handle_player_command(p.id,"vote",{"target":"guilty"}).ok)
        g.tick()
        self.assertEqual(g.phase,Phase.VOTING)
        self.assertTrue(g.complete_narration(g.phase_serial,grace=False))
        g.tick()
        self.assertEqual(g.phase,Phase.REVEAL)
        self.assertEqual(g.result_title,"GUILTY!")
        self.assertTrue(g.project_for_presentation()["narrationLines"])
        self.assertTrue(g.narration_until_ms)
    def test_bad_ideas_three_distinct_stages(self):
        g,players=self.setup(TerribleInvestmentsGame)
        old=g.phase_serial
        self.answer(g,players,"pitch")
        self.assertEqual(g.stage,1)
        self.assertFalse(g.handle_player_command(players[0].id,"answer",{"serial":old,"text":"late"}).ok)
        self.answer(g,players,"sabotage")
        self.assertEqual(g.stage,2)
        self.assertIn("sabotage",g.project_for_player(players[0].id)["prompt"])
        self.answer(g,players,"rescue")
        self.assertEqual(g.phase,Phase.VOTING)
        self.assertEqual(g.project_for_presentation()["options"][0]["parts"],["pitch","sabotage","rescue"])
        for i,p in enumerate(players):
            targets=[o["id"] for o in g.project_for_player(p.id)["options"]]
            self.assertFalse(g.handle_player_command(p.id,"vote",{"allocations":{p.id:1,targets[0]:2}}).ok)
            self.assertFalse(g.handle_player_command(p.id,"vote",{"allocations":{targets[0]:3}}).ok)
            allocation={players[(i+1)%4].id:2,players[(i+2)%4].id:1}
            self.assertTrue(g.handle_player_command(p.id,"vote",{"allocations":allocation}).ok)
            self.assertFalse(g.handle_player_command(p.id,"vote",{"allocations":allocation}).ok)
        g.tick()
        self.assertEqual(g.phase,Phase.REVEAL)
        self.assertTrue(all(p.score==450 for p in players))

    def test_breaking_news_validation_and_deadline_ranking(self):
        g,players=self.setup(BreakingNewsGame)
        self.assertFalse(g.handle_player_command(players[0].id,"answer",{"text":"wrong"}).ok)
        correct=" ".join([g.keyword]+["news"]*(g.word_count-1))
        for p in players[:3]:
            self.assertTrue(g.handle_player_command(p.id,"answer",{"text":correct,"serial":g.phase_serial}).ok)
            self.assertFalse(g.handle_player_command(p.id,"answer",{"text":correct}).ok)
        g.clock.advance(36_000);g.tick()
        self.assertEqual(g.phase,Phase.REVEAL)
        self.assertEqual([p.score for p in players],[200,150,100,0])

    def test_chaos_all_four_mechanics_and_scoring(self):
        g,players=self.setup(AbsoluteChaosGame)
        seen=set()
        for _ in range(4):
            self.assertEqual(g.phase,Phase.VOTING)
            seen.add(g.challenge)
            before=[p.score for p in players]
            picks=("0","1","1","2") if g.challenge!=1 else ("0","1","0","0")
            expected={0:[0,0,0,0],1:[100,350,100,100],2:[250,0,0,250],3:[0,200,200,0]}[g.challenge]
            for p,pick in zip(players,picks):
                self.assertTrue(g.handle_player_command(p.id,"vote",{"target":pick}).ok)
            g.tick()
            self.assertEqual([p.score-b for p,b in zip(players,before)],expected)
            g.clock.advance(8_000);g.tick()
            if g.phase==Phase.SCOREBOARD:g.handle_host_command("__host__","next_round",{})
        self.assertEqual(len(seen),4)
        self.assertEqual(g.phase,Phase.WINNER_CELEBRATION)

    def test_true_confidence_blind_and_scoring(self):
        g,players=self.setup(CertifiedLiarGame)
        self.assertEqual(g.phase,Phase.VOTING)
        self.assertFalse(g.project_for_presentation()["resultNote"])
        correct="true" if g.truth else "false"
        wrong="false" if g.truth else "true"
        players[1].score=150
        for p,pick in zip(players,[correct+"_bold",wrong+"_bold",correct+"_safe",wrong+"_safe"]):
            self.assertTrue(g.handle_player_command(p.id,"vote",{"target":pick}).ok)
        g.tick()
        self.assertEqual([p.score for p in players],[250,50,100,0])
        self.assertEqual(g.project_for_presentation()["resultNote"],g.explanation)
        self.assertEqual(g.chips[players[0].id],1)
        g.clock.advance(8_000);g.tick();g.handle_host_command("__host__","next_round",{})
        self.assertTrue(g.handle_player_command(players[0].id,"vote",{"target":"true_bold"}).ok)
        g.clock.advance(g.vote_ms+1);g.tick()
        g.clock.advance(8_000);g.tick();g.handle_host_command("__host__","next_round",{})
        self.assertEqual(g.chips[players[0].id],0)
        self.assertFalse(g.handle_player_command(players[0].id,"vote",{"target":"true_bold"}).ok)

    def test_cinema_three_finished_scripts_without_points(self):
        g,players=self.setup(AbsoluteCinemaGame,6)
        for i in range(3):self.answer(g,players,f"Act {i} line")
        self.assertEqual(g.phase,Phase.VOTING)
        out=g.project_for_presentation()
        self.assertEqual(len(out["options"]),3)
        self.assertTrue(all(len(o["parts"])==4 for o in out["options"]))
        self.assertIn("Act 2 line"," ".join(out["narrationLines"]))
        for p in players:g.handle_player_command(p.id,"vote",{"target":"1"})
        g.tick()
        self.assertEqual(g.result_title,"Film 2 wins the audience award!")
        self.assertEqual(sum(p.score for p in players),0)
        self.assertTrue(g.project_for_presentation()["noPoints"])

if __name__=="__main__":unittest.main()
