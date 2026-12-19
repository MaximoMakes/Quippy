import tempfile
import unittest
from pathlib import Path

from quippy.content.manager import ContentManager
from quippy.core.clock import FakeClock
from quippy.core.games import PREVIEW_MODES, FLAGSHIPS
from quippy.core.games.kitchen import UnderstaffedPreview
from quippy.core.games.company import DisasterPreview, Company, resolve_company, INCIDENTS, plans, BY_ID
from quippy.core.games.cinema import CinemaPreview
from quippy.core.types import Phase
from quippy.server.rooms import RoomManager
from quippy.server.voice_cache import future_lines
from quippy.storage.db import QuippyStorage


class PreviewTests(unittest.TestCase):
    def game(self, cls, n=3, narration=True):
        g = cls("TEST", clock=FakeClock(), seed=22)
        ids = [g.add_player(str(i))[0].id for i in range(n)]
        g.set_narration_enabled(narration)
        self.assertTrue(g.handle_host_command("__host__", "start", {}).ok)
        return g, ids

    def send(self, g, pid, target):
        ev = dict(serial=g.phase_serial, revision=g.revisions[pid], target=target)
        self.assertTrue(g.handle_player_command(pid, "action", ev).ok, (pid, target, g.choices(pid)))
        self.assertFalse(g.handle_player_command(pid, "action", ev).ok)
        g.clock.advance(260)

    def step(self, g):
        g.clock.advance(max(1, g.phase_end_ms - g.clock.now_ms() + 1))
        g.tick()

    def test_original_ids_and_ruleset_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            m = RoomManager(
                ContentManager(p), QuippyStorage(p / "db", enabled=False), clock=FakeClock()
            )
            self.assertEqual(len(m.registry.list_modes()), 21)
            for key, cls in PREVIEW_MODES.items():
                room, _, _ = m.create_room(key)
                ids = [room.game.add_player(str(i))[0].id for i in range(max(3, cls.min_players))]
                self.assertNotIsInstance(room.game, cls)
                self.assertTrue(m.switch_mode(room.code, key, "7.0-preview")[0])
                self.assertIsInstance(room.game, cls)
                self.assertEqual(list(room.game.players), ids)
                self.assertTrue(room.game.handle_host_command("__host__", "start", {}).ok)
                self.assertFalse(m.switch_mode(room.code, key)[0])
                room.game.handle_host_command("__host__", "return_lobby", {})
                self.assertTrue(m.switch_mode(room.code, key)[0])
                self.assertNotIsInstance(room.game, cls)
                self.assertEqual(list(room.game.players), ids)
                self.assertFalse(m.switch_mode(room.code, "classic", "7.0-preview")[0])
            self.assertTrue(
                m.set_playlist(room, [game.mode_id + "@7.0-preview" for game in FLAGSHIPS])[0]
            )
            self.assertTrue(m.advance_playlist(room)[0])
            self.assertEqual(room.game.ruleset, "7.0-preview")

    def test_network_preview_room_and_stale_ticket(self):
        from fastapi.testclient import TestClient
        from quippy.server.app import create_app

        with tempfile.TemporaryDirectory() as tmp:
            client = TestClient(create_app(base_dir=Path(tmp), enable_storage=False))
            self.assertEqual(
                client.post(
                    "/api/rooms", json={"mode": "classic", "ruleset": "7.0-preview"}
                ).status_code,
                400,
            )
            room = client.post(
                "/api/rooms", json={"mode": "understaffed", "ruleset": "7.0-preview"}
            ).json()
            code = room["room_code"]
            players = [
                client.post(f"/api/rooms/{code}/join", json={"name": str(i)}).json() for i in range(3)
            ]

            def until(ws, predicate):
                for _ in range(30):
                    data = ws.receive_json()
                    if predicate(data):
                        return data
                self.fail("Expected WebSocket message not received")

            with (
                client.websocket_connect(f"/ws/{code}?token={room['host_token']}") as host,
                client.websocket_connect(f"/ws/{code}?token={players[0]['token']}") as player,
            ):
                initial = host.receive_json()
                self.assertEqual(initial["data"]["ruleset"], "7.0-preview")
                player.receive_json()
                host.send_json({"v": 1, "req_id": "start", "type": "start", "payload": {}})
                self.assertTrue(until(host, lambda x: x.get("req_id") == "start")["ok"])
                state = until(player, lambda x: x.get("data", {}).get("screen") == "action")["data"]
                self.assertEqual(state["action"]["kind"], "kitchen")
                choice = state["action"]["choices"][0]
                payload = dict(
                    target=choice["id"],
                    serial=state["phaseSerial"],
                    revision=state["action"]["revision"],
                )
                for req, expected in (("ok", True), ("stale", False)):
                    player.send_json({"v": 1, "req_id": req, "type": "action", "payload": payload})
                    self.assertEqual(until(player, lambda x: x.get("req_id") == req)["ok"], expected)

    def test_every_kitchen_lane_active_and_public_redacted(self):
        for n in range(3, 9):
            g, ids = self.game(UnderstaffedPreview, n)
            self.step(g)
            for p in ids:
                self.assertTrue(g._active(p), (n, p))
            public = g.project_for_presentation()["actionBoard"]
            self.assertNotIn("ingredients", str(public))
            self.assertNotIn("Mushroom", str(public))
            self.assertNotIn("Striped", str(public))
            self.assertNotIn("Pantry:", str(public))
            self.assertFalse(g.narration_until_ms)

    def test_kitchen_signal_stale_and_wrong_route_recovery(self):
        g, ids = self.game(UnderstaffedPreview)
        self.step(g)
        t = g.tickets[0]
        kitchen = g._owner(t, 0)
        packing = g._owner(t, 1)
        prev = g.choices(kitchen)[0]["id"]
        signal = next(x["id"] for x in g.choices(packing) if ":signal:recipe" in x["id"])
        self.send(g, packing, signal)
        self.assertIn(prev, [c["id"] for c in g.choices(kitchen)])
        self.assertEqual(t["rev"], 0)
        recipe = g.RECIPES[t["dish"]][1]
        for item in recipe:
            self.send(g, kitchen, f"1:{t['rev']}:ingredient:{item}")
        self.send(g, kitchen, f"1:{t['rev']}:plate:1")
        self.assertEqual(t["stage"], 1)
        g.set_player_connected(packing, False)
        cover = g._owner(t, 1)
        self.assertNotEqual(cover, packing)
        self.send(g, cover, f"1:{t['rev']}:container:{g.RECIPES[t['dish']][2]}")
        self.send(g, cover, f"1:{t['rev']}:seal:{g.seals[t['event']]}")
        self.assertEqual(t["stage"], 2)
        dispatcher = g._owner(t, 2)
        # Ticket #1 was warm-started and now has precedence in the lane.
        wrong = next(x for x in g.PLACES if x != g.routes[t["event"]])
        self.send(g, dispatcher, f"1:{t['rev']}:route:{wrong}")
        self.assertEqual(t["stage"], 1)
        self.assertEqual(t["mistakes"], 1)
        g.clock.advance(1300)
        g.set_player_connected(packing, True)
        self.send(g, packing, f"1:{t['rev']}:container:{g.RECIPES[t['dish']][2]}")
        self.send(g, packing, f"1:{t['rev']}:seal:{g.seals[t['event']]}")
        self.send(g, dispatcher, f"1:{t['rev']}:route:{g.routes[t['event']]}")
        self.assertEqual(g.delivered, 1)
        self.assertEqual(g.recovered, 1)
        self.assertEqual(g.points, 40)

    def test_practice_reset_and_pause(self):
        g, ids = self.game(UnderstaffedPreview, 6)
        self.assertEqual(len(g.tickets), 1)
        t = g.tickets[0]
        g._return(t, 0, "Wrong recipe")
        g._deliver(t, g.routes[t["event"]], g.clock.now_ms())
        self.assertEqual(g.points, 0)
        self.assertTrue(g.handle_host_command("__host__", "skip_phase", {}).ok)
        self.assertEqual((g.errors, g.recovered, g.delivered, g.points), (0, 0, 0, 0))
        t = g.tickets[2]
        self.assertEqual(g._rush(t), "+25 · 45s")
        g.handle_host_command("__host__", "pause", {})
        g.clock.advance(60000)
        self.assertEqual(g._rush(t), "+25 · 45s")
        g.handle_host_command("__host__", "resume", {})
        g.clock.advance(45000)
        self.assertEqual(g._rush(t), "Bonus expired")
        g._deliver(t, g.routes[t["event"]], g.clock.now_ms())
        self.assertEqual(g.points, 100)

    def test_request_reply_and_lift(self):
        g, ids = self.game(UnderstaffedPreview, 3)
        self.step(g)
        t = g.tickets[0]
        cook, packer = t["owners"][:2]
        self.send(g, cook, "1:0:request:recipe")
        self.assertTrue(any(c["title"] == "#1 · Reply with recipe" for c in g.choices(packer)))
        self.send(g, packer, "1:0:signal:recipe")
        self.assertFalse(t["requests"])
        self.assertEqual(t["rev"], 0)
        for _ in range(10):
            if g.round_num == 3:
                break
            self.step(g)
        self.assertTrue(g.express)
        t = g.tickets[0]
        dispatcher = g._owner(t, 2)
        wrong = next(x for x in g.PLACES if x != g.routes[t["event"]])
        self.send(g, dispatcher, "1:0:express:" + wrong)
        self.assertFalse(g.express)
        self.assertEqual((g.points, t["stage"], t["mistakes"]), (0, 1, 1))
        t = g.tickets[1]
        t["stage"] = 2
        self.send(g, g._owner(t, 2), f"{t['id']}:0:route:" + g.routes[t["event"]])
        g.tick()
        self.assertEqual(g.delivered, 0)
        g.clock.advance(3000)
        g.tick()
        self.assertEqual(g.delivered, 1)

    def test_every_custom_plan(self):
        legal = plans(BY_ID)
        self.assertEqual(len(legal), 44)
        for plan in legal:
            g, ids = self.game(DisasterPreview, 8)
            self.step(g)
            for r in BY_ID.values():
                pid = next(p for p in ids if g.roles[p] == r.role and p not in g.proposals)
                self.send(g, pid, "propose:" + r.id)
            self.step(g)
            self.step(g)
            self.assertEqual(g.phase_duration_ms, 15000)
            for key in plan:
                self.send(g, g._manager(), "edit:" + key)
            self.assertEqual(g.draft, plan)
            expected = resolve_company(g.company, plan, g.incident)[0]
            self.send(g, g._manager(), "confirm:" + ",".join(plan))
            g.tick()
            self.assertEqual(g.company, expected)

    def test_all_crew_write_and_choices_survive(self):
        for n in range(3, 13):
            g, ids = self.game(CinemaPreview, n)
            while g.stage < 5:
                for pid in ids:
                    if g._job(pid) == "line":
                        self.assertTrue(
                            g.handle_player_command(
                                pid, "answer", dict(text="Hello", serial=g.phase_serial)
                            ).ok
                        )
                    else:
                        options = g.choices(pid)
                        self.assertGreaterEqual(len(options), 2)
                        self.send(g, pid, options[-1]["id"])
                self.step(g)
            self.assertEqual({b["author"] for b in g.beats if b["author"]}, set(ids))
            for film in g.films:
                choices = [
                    r for r in film["lines"] if r["kind"] not in ("opening", "rescue", "closing")
                ]
                for r in choices:
                    self.assertEqual(film[r["kind"]], r["text"])

    def test_company_resolution_legal_and_recovery(self):
        state = Company()
        for p in plans(BY_ID):
            nxt, ledger = resolve_company(state, p, INCIDENTS[0])
            self.assertEqual(nxt, resolve_company(state, p, INCIDENTS[0])[0])
            self.assertTrue(ledger)
        for bad in (("repair", "patch"), ("repair", "reserve"), ("unknown",), ("refund", "refund")):
            with self.assertRaises(ValueError):
                resolve_company(state, bad, INCIDENTS[0])
        recovered, ledger = resolve_company(Company(1, 1, 1), (), INCIDENTS[0])
        self.assertEqual(recovered.failures, 1)
        self.assertGreater(min(recovered.cash, recovered.trust, recovered.capacity), 0)
        g, ids = self.game(DisasterPreview, 6)
        self.step(g)
        self.assertEqual(g.stage, 1)
        for pid in ids:
            self.send(g, pid, g.choices(pid)[0]["id"])
        self.step(g)
        self.assertEqual(g.stage, 2)
        self.step(g)
        self.assertEqual(g.stage, 3)
        manager = g._manager()
        nonmanager = next(p for p in ids if p != manager)
        self.assertFalse(g.choices(nonmanager))
        self.send(g, manager, g.choices(manager)[0]["id"])
        g.tick()
        self.assertEqual(g.phase, Phase.REVEAL)
        self.assertEqual(len(g.history), 1)

    def test_cinema_captions_even_without_voice_and_player(self):
        for n in (3, 4, 6, 12):
            g, ids = self.game(CinemaPreview, n)
            accepted = []
            for _ in range(100):
                if g.phase == Phase.WINNER_CELEBRATION:
                    break
                if g.phase == Phase.ANSWERING:
                    for pid in ids:
                        if not g.players[pid].connected:
                            continue
                        state = g.project_for_player(pid)
                        if state["screen"] == "answer":
                            line = f"Distinct line {pid}-{g.stage}"
                            payload = dict(text=line, serial=g.phase_serial)
                            self.assertTrue(g.handle_player_command(pid, "answer", payload).ok)
                            self.assertFalse(g.handle_player_command(pid, "answer", payload).ok)
                            accepted.append(line)
                        elif g.choices(pid):
                            self.send(g, pid, g.choices(pid)[0]["id"])
                    if g.stage == 1:
                        g.set_player_connected(ids[-1], False)
                self.step(g)
                future_lines(g)
                g.project_for_presentation()
                self.assertFalse(g.narration_until_ms)
            self.assertEqual(g.phase, Phase.WINNER_CELEBRATION)
            self.assertEqual(len(g.films), 3)
            for f in g.films:
                self.assertTrue(f["opening"] and f["rescue"] and f["closing"])
            captions = [b["text"] for b in g.beats]
            self.assertTrue(all(line in captions for line in accepted))
            self.assertTrue(all(p.score == 0 for p in g.players.values()))

    def test_all_previews_timeout_pause_and_replay(self):
        for cls in PREVIEW_MODES.values():
            g, ids = self.game(cls, max(3, cls.min_players))
            g.set_player_connected(ids[-1], False)
            g.handle_host_command("__host__", "pause", {})
            phase = g.phase_serial
            self.step(g)
            self.assertEqual(g.phase_serial, phase)
            g.handle_host_command("__host__", "resume", {})
            for _ in range(120):
                if g.phase == Phase.WINNER_CELEBRATION:
                    break
                self.step(g)
                g.project_for_host()
                for p in ids:
                    g.project_for_player(p)
            self.assertEqual(g.phase, Phase.WINNER_CELEBRATION)
            g.set_player_connected(ids[-1], True)
            g.handle_host_command("__host__", "return_lobby", {})
            self.assertTrue(g.handle_host_command("__host__", "start", {}).ok)
            self.assertEqual(g.round_num, 1)


if __name__ == "__main__":
    unittest.main()
