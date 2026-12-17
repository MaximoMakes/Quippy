import unittest
from quippy.core.player_prompts import PlayerPromptGame, FALLBACK_PROMPTS
from quippy.core.types import Phase, RoomCode
from quippy.server.rooms import build_default_registry

class ManualClock:
    def __init__(self): self.now = 1000
    def now_ms(self): return self.now

class TestPlayerPrompts(unittest.TestCase):
    def make_game(self, n=4):
        game = PlayerPromptGame(RoomCode("TEST"), clock=ManualClock(), seed=5)
        players = [game.add_player(f"Player {i}")[0] for i in range(n)]
        self.assertTrue(game.handle_host_command("__host__", "start", {}).ok)
        return game, players

    def write(self, game, p, text):
        return game.handle_player_command(p.id, "write_prompt", {"text":text, "serial":game.phase_serial})

    def test_registry_and_assignment_for_all_supported_sizes(self):
        self.assertIs(build_default_registry().get("player_prompts"), PlayerPromptGame)
        for count in (3,4,5,8,16,64):
            game, players = self.make_game(count)
            self.assertEqual(game.phase, Phase.PROMPT_WRITING)
            for p in players:
                self.assertTrue(self.write(game,p,f"Question {p.id}?").ok)
            game.tick()
            self.assertEqual(game.phase, Phase.INTRODUCTION)
            self.assertEqual(len(game.matchups),count)
            self.assertEqual(set(game.prompt_authors.values()), {p.id for p in players})
            for m in game.matchups:
                self.assertNotIn(game.prompt_authors[m.id],(m.player_a,m.player_b))
            for p in players:
                self.assertEqual(sum(p.id in (m.player_a,m.player_b) for m in game.matchups),2)

    def test_private_prompt_and_validation(self):
        game, players = self.make_game()
        p = players[0]
        self.assertEqual(game.project_for_player(p.id)["screen"],"writePrompt")
        self.assertFalse(self.write(game,p,"   ").ok)
        self.assertFalse(self.write(game,p,"a"*181).ok)
        self.assertFalse(game.handle_player_command(p.id,"write_prompt",{"text":"old","serial":-1}).ok)
        self.assertTrue(self.write(game,p,"Secret question").ok)
        self.assertFalse(self.write(game,p,"another").ok)
        self.assertEqual(game.project_for_player(p.id)["screen"],"hold")
        self.assertNotIn("Secret question",str(game.project_for_presentation()))
        self.assertNotIn("Secret question",str(game.project_for_player(players[1].id)))
        self.assertEqual(game.project_for_presentation()["promptCount"],1)

    def test_timeout_uses_fallback_and_final_is_shared(self):
        game, players = self.make_game()
        self.write(game,players[0],"Original")
        game.clock.now += 100000
        game.tick()
        self.assertEqual(sum(m.prompt in FALLBACK_PROMPTS for m in game.matchups),3)
        game.round_num = 2
        game._start_round()
        self.write(game,players[0],"Final original")
        game.clock.now += 100000
        game.tick()
        self.assertEqual(game.final_prompt,"Final original")
        self.assertEqual(len(game.final_entries),4)

    def test_host_skip_and_restart(self):
        game, players = self.make_game()
        self.write(game,players[0],"Old")
        self.assertTrue(game.handle_host_command("__host__","restart_round",{}).ok)
        self.assertEqual(game.written_prompts,{})
        self.assertTrue(game.handle_host_command("__host__","skip_phase",{}).ok)
        self.assertEqual(game.phase,Phase.INTRODUCTION)
