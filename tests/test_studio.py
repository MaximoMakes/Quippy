import json
import unittest
from quippy.core.games import STUDIO_MODES, PREVIEW_MODES
from quippy.core.games.social import Hive, Doodle
from quippy.core.games.market import Deals
from quippy.core.games.investigation import Machine, Museum
from quippy.core.games.session import valid_paths
from quippy.core.clock import FakeClock
from quippy.core.types import Phase
from quippy.server.voice_cache import future_lines


class StudioTests(unittest.TestCase):
    def game(self, cls, n=4):
        g = cls("LAB", clock=FakeClock(), seed=7)
        for i in range(n):
            self.assertIsNotNone(g.add_player("Crew" + str(i))[0])
        self.assertTrue(g.handle_host_command("__host__", "start", {}).ok)
        return g

    def step(self, g):
        g.clock.advance(max(1, g.phase_end_ms - g.clock.now_ms() + 1))
        g.tick()

    def send(self, g, p, label=None):
        opts = g.choices(p)
        opt = next(c for c in opts if c["title"] == label) if label else opts[0]
        g.clock.advance(260)
        data = dict(
            serial=g.phase_serial,
            revision=g.revisions[p],
            target=opt["id"],
            text="This is exactly five words",
            paths=[[[50, 50, 0], [750, 700, 250]]],
        )
        self.assertTrue(
            g.handle_player_command(p, "action", data).ok, (g.mode_id, g.stage_title, p, opt)
        )
        self.assertFalse(g.handle_player_command(p, "action", data).ok)
        return data

    def test_end_to_end(self):
        self.assertEqual(len(PREVIEW_MODES), 19)
        for cls in STUDIO_MODES:
            for n in {cls.min_players, 6, cls.max_players}:
                with self.subTest(game=cls.mode_id, n=n):
                    g = self.game(cls, n)
                    sid = g.add_spectator("Viewer")[0].id
                    for step in range(125):
                        if g.phase == Phase.WINNER_CELEBRATION:
                            break
                        json.dumps(g.project_for_presentation())
                        json.dumps(g.project_for_host())
                        json.dumps(g.project_for_spectator(sid))
                        future_lines(g)
                        if g.phase == Phase.ANSWERING:
                            for p in g.ids:
                                state = g.project_for_player(p)
                                json.dumps(state)
                                if g.choices(p) and g.remaining_ms() > 300:
                                    self.send(g, p)
                        self.step(g)
                    self.assertEqual(g.phase, Phase.WINNER_CELEBRATION)

    def test_secrets(self):
        g = self.game(Hive)
        other = g.rotate(g.subject)
        self.send(g, g.subject)
        g.tick()

        def visible():
            return [
                g.project_for_presentation(),
                g.project_for_host(),
                g.project_for_player(other),
                future_lines(g),
            ]

        views = visible()
        g.secret = g.items[2]
        self.assertEqual(views, visible())
        g = self.game(Doodle)
        self.assertNotIn(g.subject[g.ids[0]], json.dumps(g.project_for_host()))
        self.assertFalse(valid_paths([[[0, 0, 0]]] * 6, 5))
        self.assertFalse(valid_paths([[[1001, 0, 0]]], 5))
        self.assertFalse(valid_paths([[[0, float("nan"), 0]]], 5))

    def test_trade(self):
        g = self.game(Deals)
        a, b, c, _ = g.ids
        self.send(g, a)
        self.assertFalse(g.choices(c)[0]["title"].endswith("to Crew1 for 10"))
        self.send(g, b, "Counter 30")
        self.send(g, a, "Accept")
        self.assertEqual(g.cash[a], 130)
        self.assertEqual(sum(g.cash.values()), 400)
        self.assertCountEqual(sum(g.owned.values(), []), g.assets[:4])
        self.send(g, b)
        g.handle_host_command("__host__", "pause", {})
        g.clock.advance(13000)
        g.handle_host_command("__host__", "resume", {})
        g.tick()
        self.assertTrue(g.offers)
        g.clock.advance(12000)
        g.tick()
        self.assertFalse(g.offers)

    def test_solutions(self):
        self.assertEqual(Museum.candidates(9), ["Lou"])
        for seed in range(100):
            g = Machine("BOX", clock=FakeClock(), seed=seed)
            for i in range(2):
                g.add_player(str(i))
            g.handle_host_command("__host__", "start", {})
            self.assertEqual(len(set(g.final) - set(g.pool)), 3)
            self.assertEqual(
                len({tuple(g.passes(i, x, g.previous) for x in g.pool) for i in range(4)}), 4
            )

    def test_audience_single_pick_and_export_consent(self):
        g = self.game(PREVIEW_MODES["absolute_cinema"])
        sid = g.add_spectator("Watcher")[0].id
        state = g.project_for_spectator(sid)
        selection = state["action"]["choices"][0]["id"]
        payload = dict(serial=g.phase_serial, target=selection)
        self.assertTrue(g.handle_spectator_command(sid, "action", payload).ok)
        self.assertFalse(g.handle_spectator_command(sid, "action", payload).ok)
        for p in g.order:
            self.assertFalse(g.project_for_presentation()["allowCapture"])
            g.clock.advance(300)
            self.assertTrue(
                g.handle_player_command(
                    p, "action", dict(serial=g.phase_serial, revision=g.revisions[p], target="consent")
                ).ok
            )
        self.assertTrue(g.project_for_presentation()["allowCapture"])
        self.step(g)
        self.assertIn(selection, g.films[0]["interrupts"])
        self.assertFalse(g.handle_spectator_command(sid, "action", payload).ok)
        g.handle_host_command("__host__", "return_lobby", {})
        self.assertFalse(g.project_for_presentation()["allowCapture"])

    def test_auction_conservation(self):
        g = self.game(Deals)
        self.step(g)
        a, b, *_ = g.ids
        self.send(g, a, "Mascot")
        self.step(g)
        self.send(g, b, "40")
        self.step(g)
        self.assertEqual(g.cash[b], 60)
        self.assertEqual(g.cash[a], 140)
        self.assertIn("Mascot", g.owned[b])
        self.assertCountEqual(sum(g.owned.values(), []), g.assets[:4])

    def test_drawing_and_prediction_privacy(self):
        g = self.game(Doodle)
        p = g.ids[0]
        self.send(g, p)
        self.assertNotIn("750", json.dumps(g.project_for_presentation()["actionBoard"]))
        self.step(g)
        self.assertTrue(g.private(g.rotate(p))["art"][0])
        self.assertFalse(g.private(g.rotate(p, 2))["art"][0])
        g = self.game(PREVIEW_MODES["breaking_news"])
        self.assertNotIn(g.sources[-1], json.dumps(g.project_for_host()))
        self.send(g, g.ids[0], "Verify")
        self.step(g)
        self.assertNotIn("Independent source", json.dumps(g.project_for_player(g.ids[1])))
        self.assertIn("Independent source", json.dumps(g.project_for_player(g.ids[0])))

    def test_chaos_all_challenges_and_timing_light(self):
        g = self.game(PREVIEW_MODES["absolute_chaos"])
        self.send(g, g.ids[0], "Prefer timing-light challenges")
        self.step(g)
        self.assertFalse(set(g.playlist) & {0, 3, 9})
        self.assertTrue(g.stage_title.startswith("Demo"))
        for index in range(10):
            g = self.game(PREVIEW_MODES["absolute_chaos"])
            g.playlist[1] = index
            g.position = 1
            g.demo()
            self.step(g)
            for p in g.ids:
                for _ in range(4):
                    if not g.choices(p):
                        break
                    self.send(g, p)
            if g.stage_title != "Result":
                self.step(g)
            self.assertEqual(g.stage_title, "Result")

    def test_preview_playlist_checks_entire_queue(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from quippy.server.rooms import RoomManager
        from quippy.content.manager import ContentManager
        from quippy.storage.db import QuippyStorage

        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            m = RoomManager(
                ContentManager(folder), QuippyStorage(folder / "db", enabled=False), clock=FakeClock()
            )
            room, host, _ = m.create_room("hive_mind")
            for i in range(3):
                room.game.add_player("Friend" + str(i))
            queue = ["hive_mind@7.0-preview", "the_impostor@7.0-preview", "bluff_battle@7.0-preview"]
            self.assertTrue(m.set_playlist(room, queue)[0])
            ok, reason = m.advance_playlist(room)
            self.assertFalse(ok)
            self.assertIn("Impostor", reason)
            room.game.add_player("Fourth")
            self.assertTrue(m.advance_playlist(room)[0])
            ids = list(room.game.players)
            room.game.set_player_connected(ids[-1], False)
            self.assertFalse(m.handle_ws_command(room, host, "start", {})[0])
            room.game.set_player_connected(ids[-1], True)
            self.assertTrue(m.handle_ws_command(room, host, "start", {})[0])
            room.game.handle_host_command("__host__", "end_game", {})
            self.assertTrue(m.advance_playlist(room)[0])
            self.assertEqual(ids, list(room.game.players))

    def test_restructuring_review_keeps_the_original_loss(self):
        from quippy.core.games.company import Company, DisasterPreview
        g = self.game(DisasterPreview)
        g.company = Company(1, 1, 1)
        for _ in range(4):
            self.step(g)
        self.assertEqual(g.stage_title, "Restructuring review")
        for p in g.round_players:
            self.send(g, p, "Cash")
        g.tick()
        self.assertEqual(g.phase, Phase.REVEAL)
        self.assertEqual(g.company.failures, 1)
        self.assertIn("Review passed", g.result_note)

    def test_parallel_cases_and_objection_deadline(self):
        g = self.game(PREVIEW_MODES["court_of_quippy"], 12)
        self.assertEqual(len(g.docket), 4)
        self.step(g)
        lawyer = next(iter(g.counsel))
        end = g.phase_end_ms
        self.send(g, lawyer, "Object")
        self.assertEqual(g.phase_end_ms, end)
        self.step(g)
        self.assertEqual(g.stage_title, "Five words")
        self.step(g)
        self.assertTrue(set(g.panels).isdisjoint(g.counsel))
        self.assertEqual(len(set(g.panels.values())), 4)

    def test_alibi_verification_is_private(self):
        g = self.game(PREVIEW_MODES["the_impostor"], 7)
        self.step(g)
        self.step(g)
        self.send(g, g.detective)
        self.step(g)
        self.assertIn("Verified", json.dumps(g.private(g.detective)))
        self.assertNotIn("Verified", json.dumps(g.private(g.spy)))
        self.assertNotIn("Verified", json.dumps(g.project_for_host()))
