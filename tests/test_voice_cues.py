"""Tests for Custom Voice Cues, validation, and optional local TTS speak endpoint."""

from __future__ import annotations

import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from fastapi.testclient import TestClient

from quippy.server.app import create_app


class _MockTTSHandler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        _ = self.rfile.read(length)
        self.send_response(200)
        self.send_header("Content-Type", "audio/wav")
        self.end_headers()
        self.wfile.write(b"RIFFmockwav")

    def log_message(self, format: str, *args) -> None:
        return


class TestVoiceCues(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        (root / "packs").mkdir()
        src_pack = Path(__file__).resolve().parent.parent / "packs" / "classic_comedy.json"
        (root / "packs" / "classic_comedy.json").write_text(src_pack.read_text(), encoding="utf-8")
        self.app = create_app(base_dir=root, port=8080, enable_storage=True)
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_upload_list_serve_delete_and_validation(self) -> None:
        init = self.client.get("/api/voice/cues")
        self.assertEqual(init.status_code, 200)
        # Bundled cues from Recording (134).m4a exist out of the box
        for bundled in ("lobby", "answering", "reveal", "landslide", "winner"):
            self.assertTrue(init.json()["cues"][bundled]["exists"], bundled)
            self.assertEqual(init.json()["cues"][bundled]["source"], "bundled")
        self.assertFalse(init.json()["cues"]["intro"]["exists"])

        # Multipart upload
        up = self.client.post(
            "/api/voice/cues/lobby",
            files={"file": ("lobby.wav", b"RIFF1234WAVE", "audio/wav")},
        )
        self.assertEqual(up.status_code, 200)
        self.assertTrue(up.json()["ok"])

        # Raw body upload
        up2 = self.client.post(
            "/api/voice/cues/landslide",
            content=b"\x1a\x45\xdf\xa3webmdata",
            headers={"Content-Type": "audio/webm"},
        )
        self.assertEqual(up2.status_code, 200)

        # Serve
        got = self.client.get("/api/voice/cues/lobby")
        self.assertEqual(got.status_code, 200)
        self.assertEqual(got.content, b"RIFF1234WAVE")
        self.assertIn("audio/wav", got.headers["content-type"])

        # List shows both
        listed = self.client.get("/api/voice/cues").json()["cues"]
        self.assertTrue(listed["lobby"]["exists"])
        self.assertTrue(listed["landslide"]["exists"])

        # Invalid cue -> 400
        bad_cue = self.client.post(
            "/api/voice/cues/nonexistent",
            content=b"abc",
            headers={"Content-Type": "audio/wav"},
        )
        self.assertEqual(bad_cue.status_code, 400)

        # Unsupported mime -> 415
        bad_mime = self.client.post(
            "/api/voice/cues/intro",
            content=b"not audio",
            headers={"Content-Type": "text/plain"},
        )
        self.assertEqual(bad_mime.status_code, 415)

        # Oversized -> 413
        too_big = self.client.post(
            "/api/voice/cues/intro",
            content=b"0" * (5 * 1024 * 1024 + 1),
            headers={"Content-Type": "audio/wav"},
        )
        self.assertEqual(too_big.status_code, 413)

        # Delete
        d = self.client.delete("/api/voice/cues/lobby")
        self.assertEqual(d.status_code, 200)
        self.assertTrue(d.json()["deleted"])
        # Deleting user override restores bundled default; unrecorded cue returns 404
        self.assertEqual(self.client.get("/api/voice/cues/lobby").status_code, 200)
        self.assertEqual(self.client.get("/api/voice/cues/intro").status_code, 404)

    def test_speak_fallback_and_local_tts_hook(self) -> None:
        # Without QUIPPY_TTS_URL -> graceful browser fallback JSON
        old_url = os.environ.pop("QUIPPY_TTS_URL", None)
        try:
            fb = self.client.post("/api/voice/speak", json={"text": "Hello players!", "cue": "lobby"})
            self.assertEqual(fb.status_code, 200)
            self.assertEqual(fb.json()["fallback"], "browser")

            # With mock local TTS server -> returns synthesized audio/wav
            srv = HTTPServer(("127.0.0.1", 0), _MockTTSHandler)
            port = srv.server_address[1]
            t = threading.Thread(target=srv.handle_request, daemon=True)
            t.start()
            os.environ["QUIPPY_TTS_URL"] = f"http://127.0.0.1:{port}/v1/audio/speech"
            synth = self.client.post("/api/voice/speak", json={"text": "Custom line", "cue": "lobby"})
            self.assertEqual(synth.status_code, 200)
            self.assertIn("audio/wav", synth.headers["content-type"])
            self.assertEqual(synth.content, b"RIFFmockwav")
            srv.server_close()
        finally:
            os.environ.pop("QUIPPY_TTS_URL", None)
            if old_url is not None:
                os.environ["QUIPPY_TTS_URL"] = old_url


if __name__ == "__main__":
    unittest.main()
