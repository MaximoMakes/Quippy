import io
import struct
import tempfile
import unittest
import wave
import urllib.parse
import urllib.request
from pathlib import Path
from unittest.mock import patch
from quippy.ai import native_voice, provider

class NativeVoice(unittest.TestCase):
    def test_streamed_header_repaired_and_native_does_not_load_torch(self):
        wav=provider._pcm_to_wav_bytes([0.1,-0.12]*12000)
        broken=wav[:4]+struct.pack("<I",2000000036)+wav[8:40]+struct.pack("<I",2000000000)+wav[44:]
        self.assertEqual(native_voice._repair_streamed_wav(broken),wav)
        with patch.dict("os.environ",{"QUIPPY_NATIVE_TTS_PATH":"/not-real"}), patch.object(native_voice,"synthesize",return_value=(wav,"audio/wav")) as synth, patch.object(provider,"synthesize_pocket_tts") as python:
            self.assertEqual(provider.synthesize_speech("Hello",voice="sidekick"),(wav,"audio/wav"))
            synth.assert_called_once_with("Hello.","marius")
            python.assert_not_called()
        self.assertIsNone(native_voice._repair_streamed_wav(b"RIFFfake"))

    def test_native_reference_cache_is_private_and_stable(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/"voice.wav";path.write_bytes(b"sample")
            with patch.object(native_voice,"_PORT",18081):
                req=native_voice._make_request("Hello",path)
                self.assertEqual(req.full_url,"http://127.0.0.1:18081/tts")
                data=urllib.parse.parse_qs(req.data.decode())
                url=data["voice_url"][0]
                self.assertTrue(url.startswith("http://127.0.0.1:"))
                self.assertEqual(url,native_voice._reference_url(path))
                with urllib.request.urlopen(url,timeout=2) as response:
                    self.assertEqual(response.read(),b"sample")
