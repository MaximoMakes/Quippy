"""Deterministic tests for Quippy Core (Phase 1 & Phase 6)."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from quippy.core.classic import ClassicGame, ClassicSettings
from quippy.core.clock import FakeClock
from quippy.core.types import Phase, PlayerId, RoomCode, SpectatorId


PROMPTS = [
    "The worst thing to hear from your dentist.",
    "A terrible name for a pet goldfish.",
    "What my dog thinks about all day.",
    "The title of my autobiography.",
    "A rejected flavor of ice cream.",
    "What aliens would find most confusing about humans.",
]


def run_deterministic_game(seed: int = 42) -> tuple[dict[str, int], int, dict | None]:
    clock = FakeClock(10_000)
    settings = ClassicSettings(total_rounds=2, timer_mode=1, include_intro=True)
    game = ClassicGame(RoomCode("ABCD"), prompts=PROMPTS, clock=clock, seed=seed, settings=settings)

    p1, _ = game.add_player("Alice")
    p2, _ = game.add_player("Bob")
    p3, _ = game.add_player("Carol")
    p4, _ = game.add_player("Dave")
    assert p1 and p2 and p3 and p4
    assert p1.is_host

    res = game.handle_host_command(p1.id, "start", {})
    assert res.ok, res.error
    assert game.phase == Phase.INTRODUCTION

    # Advance past intro
    clock.advance(4_000)
    game.tick()
    assert game.phase == Phase.ANSWERING

    # Add spectator mid-game
    spec, _ = game.add_spectator("Eve")
    assert spec is not None

    # All 4 players answer their 2 prompts
    for round_step in range(2):
        for pl in (p1, p2, p3, p4):
            proj = game.project_for_player(pl.id)
            if proj["screen"] == "answer":
                r = game.handle_player_command(
                    pl.id, "answer", {"text": f"{pl.name} joke {round_step}", "prompt": proj["prompt"]}
                )
                assert r.ok, r.error
    game.tick()
    assert game.phase == Phase.VOTING

    # Vote through all 4 matchups
    for m_idx in range(4):
        assert game.phase == Phase.VOTING
        # Non-authors vote; let's force a landslide on matchup 0 by both voting A
        for pl in (p1, p2, p3, p4):
            proj = game.project_for_player(pl.id)
            if proj["screen"] == "vote":
                pick = "A" if m_idx == 0 else ("A" if pl.name in ("Alice", "Bob") else "B")
                r = game.handle_player_command(pl.id, "vote", {"pick": pick, "n": proj["n"]})
                assert r.ok, r.error
        # Spectator votes A
        sproj = game.project_for_spectator(spec.id)
        if sproj["screen"] == "vote":
            sr = game.handle_spectator_command(spec.id, "vote", {"pick": "A", "n": sproj["n"]})
            assert sr.ok, sr.error
        game.tick()
        assert game.phase == Phase.REVEAL
        clock.advance(7_000)
        game.tick()

    assert game.phase == Phase.SCOREBOARD
    r_next = game.handle_host_command(p1.id, "next_round", {})
    assert r_next.ok
    assert game.phase == Phase.INTRODUCTION
    clock.advance(4_000)
    game.tick()
    assert game.phase == Phase.FINAL_ANSWERING

    # Final round answers
    for pl in (p1, p2, p3, p4):
        proj = game.project_for_player(pl.id)
        assert proj["screen"] == "answer" and proj["finalRound"] is True
        r = game.handle_player_command(pl.id, "answer", {"text": f"{pl.name} final"})
        assert r.ok
    game.tick()
    assert game.phase == Phase.FINAL_VOTING

    # Final votes
    for pl in (p1, p2, p3, p4):
        proj = game.project_for_player(pl.id)
        assert proj["screen"] == "finalVote"
        picks = [opt["idx"] for opt in proj["options"][: proj["maxPicks"]]]
        r = game.handle_player_command(pl.id, "final_vote", {"picks": picks, "n": proj["n"]})
        assert r.ok
    sproj = game.project_for_spectator(spec.id)
    assert sproj["screen"] == "finalVote"
    game.handle_spectator_command(spec.id, "final_vote", {"picks": [0], "n": sproj["n"]})
    game.tick()
    assert game.phase == Phase.FINAL_REVEAL

    clock.advance(10_000)
    game.tick()
    assert game.phase == Phase.BEST_QUIP
    pres = game.project_for_presentation()
    best_quip = pres.get("bestQuip")

    clock.advance(9_000)
    game.tick()
    assert game.phase == Phase.WINNER_CELEBRATION

    scores = {p.name: p.score for p in game.players.values()}
    return scores, game.state_version, best_quip


class TestClassicCore(unittest.TestCase):
    def test_deterministic_replay_and_reference_fixture(self) -> None:
        fixture = json.loads(
            (Path(__file__).parent / "fixtures" / "classic_reference_game.json").read_text()
        )
        scores1, ver1, bq1 = run_deterministic_game(fixture["seed"])
        scores2, ver2, bq2 = run_deterministic_game(fixture["seed"])
        self.assertEqual(scores1, scores2)
        self.assertEqual(ver1, ver2)
        self.assertEqual(bq1, bq2)
        self.assertIsNotNone(bq1)
        self.assertTrue(all(v > 0 for v in scores1.values()))

    def test_rejects_invalid_and_unauthorized_commands(self) -> None:
        clock = FakeClock()
        game = ClassicGame(RoomCode("TEST"), prompts=PROMPTS, clock=clock, seed=7)
        p1, _ = game.add_player("Host")
        p2, _ = game.add_player("P2")
        p3, _ = game.add_player("P3")
        assert p1 and p2 and p3

        # Non-host cannot start
        res = game.handle_host_command(p2.id, "start", {})
        self.assertFalse(res.ok)
        self.assertEqual(res.code, "FORBIDDEN")

        # Duplicate name rejected
        dup, err = game.add_player("host")
        self.assertIsNone(dup)
        self.assertIn("taken", err or "")

        game.handle_host_command(p1.id, "start", {})
        clock.advance(4_000)
        game.tick()
        self.assertEqual(game.phase, Phase.ANSWERING)

        # Empty answer rejected
        r_empty = game.handle_player_command(p1.id, "answer", {"text": "   "})
        self.assertFalse(r_empty.ok)
        self.assertEqual(r_empty.code, "EMPTY_ANSWER")

        # Privacy check: p1's prompt is not exposed in presentation projection
        pres = game.project_for_presentation()
        self.assertNotIn("matchup", pres)

        # Answer all
        for _ in range(2):
            for pl in (p1, p2, p3):
                proj = game.project_for_player(pl.id)
                if proj["screen"] == "answer":
                    game.handle_player_command(pl.id, "answer", {"text": "ok", "prompt": proj["prompt"]})
        game.tick()
        self.assertEqual(game.phase, Phase.VOTING)

        # Author cannot self-vote
        m = game.matchups[0]
        self_vote = game.handle_player_command(m.player_a, "vote", {"pick": "A", "n": game.matchup_serial})
        self.assertFalse(self_vote.ok)
        self.assertEqual(self_vote.code, "SELF_VOTE_FORBIDDEN")

        # Stale serial rejected
        third = next(pl for pl in (p1, p2, p3) if pl.id not in (m.player_a, m.player_b))
        stale = game.handle_player_command(third.id, "vote", {"pick": "A", "n": game.matchup_serial - 1})
        self.assertFalse(stale.ok)
        self.assertEqual(stale.code, "STALE_VOTE")

        # Valid vote then duplicate vote rejected
        ok_vote = game.handle_player_command(third.id, "vote", {"pick": "A", "n": game.matchup_serial})
        self.assertTrue(ok_vote.ok)
        dup_vote = game.handle_player_command(third.id, "vote", {"pick": "B", "n": game.matchup_serial})
        self.assertFalse(dup_vote.ok)
        self.assertEqual(dup_vote.code, "DUPLICATE_VOTE")

    def test_pause_extend_and_two_player_no_deadlock(self) -> None:
        clock = FakeClock()
        settings = ClassicSettings(total_rounds=1, min_players=2, include_intro=False)
        game = ClassicGame(RoomCode("TWOP"), prompts=PROMPTS, clock=clock, seed=1, settings=settings)
        p1, _ = game.add_player("A")
        p2, _ = game.add_player("B")
        assert p1 and p2

        res = game.handle_host_command(p1.id, "start", {})
        self.assertTrue(res.ok)
        self.assertEqual(game.phase, Phase.ANSWERING)

        # Pause freezes timer
        rem_before = game.remaining_ms()
        game.handle_host_command(p1.id, "pause", {})
        clock.advance(25_000)
        game.tick()
        self.assertEqual(game.phase, Phase.ANSWERING)
        self.assertEqual(game.remaining_ms(), rem_before)

        # Resume + extend
        game.handle_host_command(p1.id, "resume", {})
        game.handle_host_command(p1.id, "extend_time", {"ms": 10_000})
        self.assertEqual(game.remaining_ms(), rem_before + 10_000)

        # Timeout fills default answers and 2-player voting does not deadlock
        clock.advance(100_000)
        game.tick()
        self.assertEqual(game.phase, Phase.VOTING)
        game.tick()
        self.assertEqual(game.phase, Phase.REVEAL)



    def test_custom_avatar_validation_and_projections(self) -> None:
        clock = FakeClock()
        settings = ClassicSettings(total_rounds=1, min_players=2, include_intro=False)
        game = ClassicGame(RoomCode("AVTR"), prompts=PROMPTS, clock=clock, seed=5, settings=settings)
        p1, _ = game.add_player("Alice")
        p2, _ = game.add_player("Bob")
        assert p1 and p2

        # Reject invalid prefix and oversized payload
        bad_type = game.handle_player_command(p1.id, "custom_avatar", {"data": "data:image/svg+xml;base64,PHN2Zz4="})
        self.assertFalse(bad_type.ok)
        self.assertEqual(bad_type.code, "INVALID_AVATAR")

        too_big = game.handle_player_command(
            p1.id, "custom_avatar", {"data": "data:image/png;base64," + ("A" * 250_001)}
        )
        self.assertFalse(too_big.ok)
        self.assertEqual(too_big.code, "PAYLOAD_TOO_LARGE")

        # Accept valid JPEG/PNG/WebP data URLs
        png_url = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
        ok_res = game.handle_player_command(p1.id, "custom_avatar", {"data": png_url})
        self.assertTrue(ok_res.ok)

        p1_proj = game.project_for_player(p1.id)
        self.assertEqual(p1_proj["customAvatar"], png_url)
        self.assertTrue(p1_proj["hasCustomAvatar"])

        # Clear avatar works in lobby
        clr = game.handle_player_command(p1.id, "clear_avatar", {})
        self.assertTrue(clr.ok)
        self.assertIsNone(game.project_for_player(p1.id)["customAvatar"])

        # Re-set avatar for Alice and run to REVEAL to verify matchup authorAvatar fields
        jpeg_url = "data:image/jpeg;base64,/9j/4AAQSkZJRgABAQAAAQABAAD="
        self.assertTrue(game.handle_player_command(p1.id, "custom_avatar", {"data": jpeg_url}).ok)

        self.assertTrue(game.handle_host_command(p1.id, "start", {}).ok)
        # Cannot change avatar once game started
        self.assertFalse(game.handle_player_command(p2.id, "custom_avatar", {"data": png_url}).ok)

        # Advance to REVEAL
        clock.advance(100_000)
        game.tick()
        self.assertEqual(game.phase, Phase.VOTING)
        game.tick()
        self.assertEqual(game.phase, Phase.REVEAL)
        pres = game.project_for_presentation()
        m = pres["matchup"]
        self.assertIn("authorColorA", m)
        self.assertIn("authorAvatarA", m)
        self.assertIn("authorColorB", m)
        self.assertIn("authorAvatarB", m)
        self.assertEqual(jpeg_url, m["authorAvatarA"] if m["authorA"] == "Alice" else m["authorAvatarB"])


if __name__ == "__main__":
    unittest.main()
