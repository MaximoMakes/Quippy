"""Phase 7, 8, 9, 12, 13, 14 Tests: Extra Modes, 2000+ Content Packs, Modifiers, SQLite, AI."""

from __future__ import annotations

import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from quippy.ai.provider import DeterministicFallbackProvider
from quippy.content.manager import ContentManager
from quippy.core.clock import FakeClock
from quippy.core.modes_extra import ALL_EXTRA_MODES, CertifiedLiarGame, DoodleDuelGame, BreakingNewsGame, TerribleInvestmentsGame
from quippy.core.modifiers import validate_answer_for_modifiers, validate_modifier_selection
from quippy.core.types import Phase, RoomCode
from quippy.storage.db import QuippyStorage, compute_awards


class TestModesContentStorage(unittest.TestCase):
    def test_all_seven_extra_modes_play_to_completion(self) -> None:
        for mode_cls in ALL_EXTRA_MODES:
            clock = FakeClock()
            game = mode_cls(RoomCode("MODE"), clock=clock, seed=11)  # type: ignore[call-arg]
            p1, _ = game.add_player("Alice")  # type: ignore[attr-defined]
            p2, _ = game.add_player("Bob")  # type: ignore[attr-defined]
            p3, _ = game.add_player("Carol")  # type: ignore[attr-defined]
            assert p1 and p2 and p3

            res = game.handle_host_command(p1.id, "start", {})
            self.assertTrue(res.ok, f"{mode_cls.mode_id}: {res.error}")
            for r in range(game.total_rounds):
                while game.get_phase()==Phase.ANSWERING:
                    for pl in (p1,p2,p3):
                        if game.project_for_player(pl.id)["screen"]!="answer":
                            continue
                        payload=({"drawing":"data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+cGOcAAAAASUVORK5CYII="}
                                 if isinstance(game,DoodleDuelGame) else {"text":f"{pl.name} stage {game.stage}"})
                        if isinstance(game,BreakingNewsGame):payload["text"]=" ".join([game.keyword]+["news"]*(game.word_count-1))
                        payload["serial"]=game.phase_serial
                        self.assertTrue(game.handle_player_command(pl.id,"answer",payload).ok, mode_cls.mode_id)
                    game.tick()
                if game.get_phase()==Phase.VOTING:
                    for pl in (p1,p2,p3):
                        proj=game.project_for_player(pl.id)
                        if proj["screen"]=="modeVote":
                            payload={"target":proj["options"][0]["id"],"serial":game.phase_serial}
                            if isinstance(game,TerribleInvestmentsGame):
                                payload["allocations"]={proj["options"][0]["id"]:2,proj["options"][1]["id"]:1}
                            self.assertTrue(game.handle_player_command(pl.id,"vote",payload).ok)
                    game.tick()
                self.assertEqual(game.get_phase(),Phase.REVEAL,mode_cls.mode_id)
                clock.advance(8_000)
                game.tick()
                if r+1<game.total_rounds:
                    self.assertEqual(game.get_phase(),Phase.SCOREBOARD)
                    self.assertTrue(game.handle_host_command(p1.id,"next_round",{}).ok)
            self.assertEqual(game.get_phase(),Phase.WINNER_CELEBRATION)

    def test_content_packs_2000_unique_and_safe_mod_zip(self) -> None:
        packs_dir = Path(__file__).resolve().parent.parent / "quippy" / "packs"
        cm = ContentManager(packs_dir)
        self.assertGreaterEqual(cm.total_prompt_count(), 2000)
        self.assertEqual(len(cm.find_duplicates()), 0)
        self.assertGreaterEqual(len(cm.trivia), 10)

        # Mature pack excluded by default, included when opted in
        fam_packs = [p["id"] for p in cm.list_packs(include_mature=False)]
        all_packs = [p["id"] for p in cm.list_packs(include_mature=True)]
        self.assertNotIn("adult_humour", fam_packs)
        self.assertIn("adult_humour", all_packs)

        # Safe mod zip import vs unsafe executable rejection
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            cm_tmp = ContentManager(tdir / "packs")
            bad_zip = tdir / "bad.zip"
            with zipfile.ZipFile(bad_zip, "w") as zf:
                zf.writestr("manifest.json", '{"id":"evil","name":"Evil"}')
                zf.writestr("evil.py", "print('hack')")
            with self.assertRaises(ValueError):
                cm_tmp.import_mod_zip(bad_zip)

            good_zip = tdir / "good.zip"
            with zipfile.ZipFile(good_zip, "w") as zf:
                zf.writestr("manifest.json", '{"id":"custom_pack","name":"Custom Pack","version":"1.0.0"}')
                zf.writestr(
                    "prompts/classic.json",
                    json.dumps({"entries": [{"id": "c1", "mode": "classic", "text": "A custom prompt: _____", "category": "custom"}]}),
                )
            res = cm_tmp.import_mod_zip(good_zip)
            self.assertEqual(res["id"], "custom_pack")
            self.assertEqual(res["entries"], 1)

    def test_modifiers_validation(self) -> None:
        ok, _ = validate_modifier_selection("classic", ["speedrun", "one_word"])
        self.assertTrue(ok)
        ok_bad, _ = validate_modifier_selection("classic", ["one_word", "exactly_five"])
        self.assertFalse(ok_bad)
        ok_ans, _ = validate_answer_for_modifiers("hello world", ["one_word"])
        self.assertFalse(ok_ans)
        ok_five, _ = validate_answer_for_modifiers("one two three four five", ["exactly_five"])
        self.assertTrue(ok_five)

    def test_sqlite_storage_awards_and_ai_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = QuippyStorage(Path(tmp) / "test.db")
            standings = [
                {"name": "Alice", "score": 1200, "votes": 6, "audience_votes": 2},
                {"name": "Bob", "score": 400, "votes": 2, "audience_votes": 0},
            ]
            db.record_game("ABCD", "classic", standings, {"prompt": "P", "answer": "A", "author": "Alice", "votes": 3, "points": 500})
            lb = db.get_leaderboard()
            self.assertEqual(lb[0]["name"], "Alice")
            self.assertEqual(lb[0]["wins"], 1)
            hof = db.get_hall_of_fame()
            self.assertEqual(len(hof), 1)
            awards = compute_awards(standings)
            self.assertTrue(any(a["title"] == "Certified Comedian" for a in awards))
            db.clear_all()
            self.assertEqual(len(db.get_leaderboard()), 0)

        ai = DeterministicFallbackProvider(seed=1)
        self.assertFalse(ai.status().enabled)
        self.assertTrue(len(ai.generate_prompt()) > 5)
        self.assertIn("Reggie AI", ai.generate_bot_answer("Test"))


if __name__ == "__main__":
    unittest.main()
