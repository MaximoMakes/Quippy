import os
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from quippy.voice_worker import create_worker
from quippy.ai.remote import remote_config

class TestVoiceWorker(unittest.TestCase):
    def test_worker_auth_and_routing(self):
        key="test-secret-0123456789"
        with TestClient(create_worker(key)) as c:
            self.assertEqual(c.post("/synthesize",json={"text":"hello"}).status_code,401)
            headers={"Authorization":"Bearer "+key}
            self.assertEqual(c.post("/synthesize",headers=headers,json={"text":"hello","voice":"unknown"}).status_code,400)
            with patch("quippy.voice_worker.synthesize_speech",return_value=(b"RIFF","audio/wav")) as mock:
                response=c.post("/synthesize",headers=headers,json={"text":"hello","voice":"sidekick"})
                self.assertEqual(response.status_code,200)
                mock.assert_called_once_with("hello",voice="sidekick")
    def test_remote_config(self):
        with patch.dict(os.environ,{"QUIPPY_VOICE_WORKER_URL":"http://localhost:8091","QUIPPY_VOICE_WORKER_KEY":"test"}):
            self.assertEqual(remote_config(),("http://localhost:8091","test"))
        with patch.dict(os.environ,{"QUIPPY_VOICE_WORKER_URL":"http://example.com","QUIPPY_VOICE_WORKER_KEY":"test"}):
            self.assertIsNone(remote_config())
