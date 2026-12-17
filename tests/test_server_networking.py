"""Phase 2 & 3 Integration Tests: Single-port HTTP/WS, auth, privacy, reconnect, 20-player game."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from quippy.cli import main as cli_main
from quippy.server.app import create_app


def recv_ack(ws, req_id: str) -> dict:
    for _ in range(15):
        m = ws.receive_json()
        if m.get("type") == "ack" and m.get("req_id") == req_id:
            return m
    raise AssertionError(f"Did not receive ack for {req_id}")


class TestServerNetworking(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        (root / "packs").mkdir()
        src_pack = Path(__file__).resolve().parent.parent / "quippy" / "packs" / "classic_comedy.json"
        (root / "packs" / "classic_comedy.json").write_text(src_pack.read_text(), encoding="utf-8")
        self.app = create_app(base_dir=root, port=8080, enable_storage=True)
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_http_routes_qr_and_diagnostics(self) -> None:
        menu = self.client.get("/")
        self.assertEqual(menu.status_code, 200)
        # Stable functional controls, independent of marketing copy.
        for control in ("joinCode", "joinGoBtn", "modeSelect", "hostCreateBtn"):
            self.assertIn(f'id="{control}"', menu.text)
        pres = self.client.get("/presentation")
        self.assertEqual(pres.status_code, 200)
        self.assertIn("Quippy — Presentation", pres.text)
        self.assertEqual(self.client.get("/play").status_code, 200)
        self.assertEqual(self.client.get("/host").status_code, 200)
        qr = self.client.get("/api/qr.svg?url=http://192.168.1.10:8080/play?room=ABCD")
        self.assertEqual(qr.status_code, 200)
        self.assertIn("<svg", qr.text)
        diag = self.client.get("/api/diagnostics").json()
        self.assertEqual(diag["total_prompts"], 400)
        self.assertEqual(cli_main(["--diagnostics"]), 0)

    def test_ws_privacy_forgery_prevention_and_20_players(self) -> None:
        room = self.client.post("/api/rooms", json={"mode": "classic", "pack": "classic_comedy"}).json()
        code = room["room_code"]
        host_tok = room["host_token"]
        pres_tok = room["presentation_token"]

        players = [
            self.client.post(f"/api/rooms/{code}/join", json={"name": f"Player{i+1}"}).json()
            for i in range(20)
        ]

        with self.assertRaises(Exception):
            with self.client.websocket_connect(f"/ws/{code}?token=bad_token"):
                pass

        with (
            self.client.websocket_connect(f"/ws/{code}?token={pres_tok}") as ws_pres,
            self.client.websocket_connect(f"/ws/{code}?token={host_tok}") as ws_host,
            self.client.websocket_connect(f"/ws/{code}?token={players[0]['token']}") as ws_p1,
            self.client.websocket_connect(f"/ws/{code}?token={players[1]['token']}") as ws_p2,
            self.client.websocket_connect(f"/ws/{code}?token={players[2]['token']}") as ws_p3,
        ):
            self.assertEqual(ws_pres.receive_json()["data"]["phase"], "lobby")
            host_init = ws_host.receive_json()
            self.assertEqual(host_init["data"]["presentationToken"], pres_tok)
            ws_p1.receive_json()
            ws_p2.receive_json()
            ws_p3.receive_json()

            # Non-host player tries to forge 'start' -> rejected
            ws_p2.send_json({"v": 1, "req_id": "forge1", "type": "start", "payload": {}})
            ack_forge = recv_ack(ws_p2, "forge1")
            self.assertFalse(ack_forge["ok"])
            self.assertEqual(ack_forge["code"], "FORBIDDEN")

            # Host starts and skips intro
            ws_host.send_json({"v": 1, "req_id": "s1", "type": "start", "payload": {}})
            self.assertTrue(recv_ack(ws_host, "s1")["ok"])
            ws_host.send_json({"v": 1, "req_id": "s2", "type": "skip_phase", "payload": {}})
            self.assertTrue(recv_ack(ws_host, "s2")["ok"])

            # Read latest answering state for p1 and p2
            st1 = None
            while True:
                m = ws_p1.receive_json()
                if m.get("type") == "state" and m["data"]["phase"] == "answering":
                    st1 = m["data"]
                    break
            st2 = None
            while True:
                m = ws_p2.receive_json()
                if m.get("type") == "state" and m["data"]["phase"] == "answering":
                    st2 = m["data"]
                    break

            self.assertEqual(st1["screen"], "answer")
            self.assertEqual(st2["screen"], "answer")
            self.assertNotIn("matchups", st1)

            ws_p1.send_json({"v": 1, "req_id": "a1", "type": "answer", "payload": {"text": "My quip", "prompt": st1["prompt"]}})
            self.assertTrue(recv_ack(ws_p1, "a1")["ok"])

        # Reconnect Player1 after disconnect -> identity and answering phase restored
        with self.client.websocket_connect(f"/ws/{code}?token={players[0]['token']}") as ws_p1_re:
            re_state = ws_p1_re.receive_json()["data"]
            self.assertEqual(re_state["player_id"], players[0]["actor_id"])
            self.assertEqual(re_state["phase"], "answering")



    def test_cloud_deployment_health_proxy_and_env(self) -> None:
        import os

        # 1. Health endpoint
        h = self.client.get("/health")
        self.assertEqual(h.status_code, 200)
        self.assertEqual(h.json()["status"], "ok")

        # 2. Proxy/HTTPS headers produce https:// join_url for QR codes
        r_proxy = self.client.post(
            "/api/rooms",
            json={"mode": "classic", "pack": "classic_comedy"},
            headers={"X-Forwarded-Proto": "https", "X-Forwarded-Host": "quippy.onrender.com"},
        )
        self.assertEqual(r_proxy.status_code, 200)
        j = r_proxy.json()
        self.assertTrue(j["join_url"].startswith("https://quippy.onrender.com/play?room="))
        qr = self.client.get(f"/api/qr.svg?url={j['join_url']}")
        self.assertEqual(qr.status_code, 200)
        self.assertIn("<svg", qr.text)

        # 3. QUIPPY_DB_PATH and PORT env vars
        custom_db = Path(self.tmp.name) / "persist" / "custom.db"
        old_db = os.environ.get("QUIPPY_DB_PATH")
        old_port = os.environ.get("PORT")
        try:
            os.environ["QUIPPY_DB_PATH"] = str(custom_db)
            os.environ["PORT"] = "9099"
            app2 = create_app(base_dir=Path(self.tmp.name), enable_storage=True)
            self.assertEqual(app2.state.storage.db_path, custom_db)
            self.assertTrue(custom_db.exists())
            self.assertEqual(cli_main(["--diagnostics"]), 0)
        finally:
            if old_db is None:
                os.environ.pop("QUIPPY_DB_PATH", None)
            else:
                os.environ["QUIPPY_DB_PATH"] = old_db
            if old_port is None:
                os.environ.pop("PORT", None)
            else:
                os.environ["PORT"] = old_port


if __name__ == "__main__":
    unittest.main()
