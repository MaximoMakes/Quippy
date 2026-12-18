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
        src_pack = Path(__file__).resolve().parent.parent / "quippy" / "packs" / "classic_comedy.json"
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

    def test_reference_voice_needs_a_host_or_presentation_session(self) -> None:
        from unittest.mock import patch
        with patch("quippy.server.app.synthesize_speech", return_value=(b"RIFFmock", "audio/wav")), TestClient(self.app) as client:
            for voice in ("gamer", "rfk"):
                self.assertEqual(client.post("/api/voice/speak", json={"text": "Hello", "voice": voice}).status_code, 403)
                room = client.post("/api/rooms", json={"mode": "bluff_battle", "narrator": voice}).json()
                payload = {"text": "Hello", "voice": voice, "room": room["room_code"]}
                self.assertEqual(client.post("/api/voice/speak", json={**payload,"token":"invalid"}).status_code,403)
                self.assertEqual(client.post("/api/voice/speak", json={**payload,"token":room["host_token"]}).status_code,200)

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



    def test_pocket_tts_voice_state_discovery_and_speak(self) -> None:
        import sys
        import types
        from quippy.ai import provider

        root = Path(self.tmp.name)
        old_env = os.environ.pop("QUIPPY_VOICE_STATE_PATH", None)
        old_url = os.environ.pop("QUIPPY_TTS_URL", None)
        try:
            # 1. Falls back to bundled my_voice.safetensors when base_dir has none
            default_found = provider.resolve_voice_state_path(base_dir=root)
            self.assertIsNotNone(default_found)
            assert default_found is not None
            self.assertEqual(default_found.name, "my_voice.safetensors")

            # 2. Bundled under base_dir -> discovered
            bundled = root / "quippy" / "assets" / "default_voice_cues" / "my_voice.safetensors"
            bundled.parent.mkdir(parents=True, exist_ok=True)
            bundled.write_bytes(b"safetensors-dummy")
            self.assertEqual(provider.resolve_voice_state_path(base_dir=root), bundled)

            # 3. QUIPPY_VOICE_STATE_PATH overrides bundled path
            custom_state = root / "custom_voice.safetensors"
            custom_state.write_bytes(b"custom-dummy")
            os.environ["QUIPPY_VOICE_STATE_PATH"] = str(custom_state)
            self.assertEqual(provider.resolve_voice_state_path(base_dir=root), custom_state)

            # Missing env path -> returns None
            os.environ["QUIPPY_VOICE_STATE_PATH"] = str(root / "missing.safetensors")
            self.assertIsNone(provider.resolve_voice_state_path(base_dir=root))
            os.environ["QUIPPY_VOICE_STATE_PATH"] = str(custom_state)

            # 4. Without pocket_tts installed -> graceful browser fallback
            fb = self.client.post("/api/voice/speak", json={"text": "Dynamic quip line", "cue": "lobby"})
            self.assertEqual(fb.status_code, 200)
            self.assertEqual(fb.json()["fallback"], "browser")

            # 5. With mocked pocket_tts module -> synthesizes WAV on CPU
            class _FakeTensor:
                def __init__(self, vals):
                    self._vals = vals
                def detach(self):
                    return self
                def cpu(self):
                    return self
                def numpy(self):
                    return self
                def tolist(self):
                    return self._vals

            class _FakeTTSModel:
                sample_rate = 24000
                @classmethod
                def load_model(cls, **kwargs):
                    return cls()
                def get_state_for_audio_prompt(self, path):
                    return {"loaded_from": path}
                def generate_audio(self, state, text, **kwargs):
                    return _FakeTensor([0.0, 0.25, -0.25, 0.5, -0.5] * 4800)

            fake_mod = types.ModuleType("pocket_tts")
            fake_mod.TTSModel = _FakeTTSModel
            sys.modules["pocket_tts"] = fake_mod
            provider._POCKET_CACHE.update({"model": None, "state_path": None, "voice_state": None})
            try:
                res = self.client.post("/api/voice/speak", json={"text": "Dynamic quip line", "cue": "lobby"})
                self.assertEqual(res.status_code, 200)
                self.assertIn("audio/wav", res.headers["content-type"])
                self.assertTrue(res.content.startswith(b"RIFF"))
                self.assertIn(b"WAVE", res.content[:16])
            finally:
                sys.modules.pop("pocket_tts", None)
                provider._POCKET_CACHE.update({"model": None, "state_path": None, "voice_state": None})
        finally:
            os.environ.pop("QUIPPY_VOICE_STATE_PATH", None)
            if old_env is not None:
                os.environ["QUIPPY_VOICE_STATE_PATH"] = old_env
            if old_url is not None:
                os.environ["QUIPPY_TTS_URL"] = old_url



    def test_reference_recording_preferred_and_explicit_state_respected(self) -> None:
        from unittest.mock import patch
        from quippy.ai import provider
        root = Path(self.tmp.name)
        folder = root / "quippy" / "assets" / "default_voice_cues"
        folder.mkdir(parents=True)
        reference = folder / "reference_voice.wav"
        state = folder / "my_voice.safetensors"
        reference.write_bytes(b"reference")
        state.write_bytes(b"state")
        with patch.dict(os.environ, {"QUIPPY_VOICE_STATE_PATH": "", "QUIPPY_VOICE_REFERENCE_PATH": ""}):
            self.assertEqual(provider.resolve_voice_prompt_path(root), reference)
            with patch.dict(os.environ, {"QUIPPY_VOICE_STATE_PATH": str(state)}):
                self.assertEqual(provider.resolve_voice_prompt_path(root), state)
            with patch.dict(os.environ, {"QUIPPY_VOICE_REFERENCE_PATH": str(root / "missing.wav")}):
                self.assertIsNone(provider.resolve_voice_prompt_path(root))

    def test_bundled_my_voice_safetensors_auto_discovered(self) -> None:
        from quippy.ai import provider

        old_env = os.environ.pop("QUIPPY_VOICE_STATE_PATH", None)
        try:
            found = provider.resolve_voice_state_path()
            self.assertIsNotNone(found)
            assert found is not None
            self.assertTrue(found.is_file())
            self.assertEqual(found.name, "my_voice.safetensors")
        finally:
            if old_env is not None:
                os.environ["QUIPPY_VOICE_STATE_PATH"] = old_env



    def test_answer_narration_endpoint_and_presentation_wiring(self) -> None:
        # Verify /api/voice/speak handles arbitrary prompt & answer strings cleanly
        for text in (
            "A terrible name for a pet goldfish: blank",
            "Option A: Three raccoons in a trench coat!",
            "Option B: Suspiciously warm mayonnaise.",
        ):
            r = self.client.post("/api/voice/speak", json={"text": text})
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.json()["fallback"], "browser")
            self.assertEqual(r.json()["text"], text)

        # Verify presentation HTML and shared audio.js include answer narration wiring
        pres_html = self.client.get("/presentation").text
        self.assertIn("readAnswersBtn", pres_html)
        self.assertIn("maybeNarrateAnswers", pres_html)
        audio_js = self.client.get("/shared/audio.js").text
        self.assertIn("speakSequence", audio_js)
        self.assertIn("cancelSpeech", audio_js)
        self.assertIn("speakText", audio_js)


if __name__ == "__main__":
    unittest.main()
