import asyncio
import sys
import types
import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch
from quippy.ai import provider
from quippy.server.voice_cache import VoiceCache

class TestNarratorPresets(unittest.TestCase):
    def test_stock_and_reference_voices_are_cached_independently(self):
        class Model:
            sample_rate = 24000
            def __init__(self):
                self.calls = []
            def get_state_for_audio_prompt(self, prompt):
                self.calls.append(prompt)
                return prompt
            def generate_audio(self, state, text, **kwargs):
                self.asserted = state
                return [0.1, -0.1, 0.2] * 8000
        model = Model()
        fake = types.SimpleNamespace(TTSModel=types.SimpleNamespace(load_model=lambda **kwargs: model))
        with tempfile.TemporaryDirectory() as folder:
            refs = {name: Path(folder) / (name + ".wav") for name in ("gamer", "rfk")}
            for ref in refs.values():
                ref.write_bytes(provider._pcm_to_wav_bytes([0.1] * 24000))
            with patch.dict(provider.REFERENCE_NARRATORS, {"gamer": "gamer.wav", "rfk": "rfk.wav"}), patch.dict(sys.modules, {"pocket_tts": fake}), patch.dict(provider._POCKET_CACHE, {"model": None, "state_path": None, "voice_state": None, "preset_states": {}}), patch.dict("os.environ", {"QUIPPY_GAMER_REFERENCE_PATH": str(refs["gamer"]), "QUIPPY_RFK_REFERENCE_PATH": str(refs["rfk"])}):
                self.assertTrue(provider.synthesize_speech("first", voice="gamer")[0].startswith(b"RIFF"))
                self.assertTrue(provider.synthesize_speech("Hello", voice="rfk")[0].startswith(b"RIFF"))
                gamer = str(provider.resolve_narrator_reference("gamer").resolve())
                rfk = str(provider.resolve_narrator_reference("rfk").resolve())
                self.assertTrue(provider.synthesize_speech("second", voice="gamer")[0].startswith(b"RIFF"))
                self.assertEqual(model.calls, [gamer, rfk])
                self.assertEqual(model.asserted, gamer)
                self.assertTrue(provider.synthesize_speech("Hello, lovely people!", voice="quipity")[0].startswith(b"RIFF"))
                self.assertEqual(model.calls, [gamer, rfk, "alba"])
                self.assertEqual(model.asserted, "alba")
                self.assertTrue(provider.synthesize_speech("Again", voice="quipity")[0].startswith(b"RIFF"))
                self.assertEqual(model.calls, [gamer, rfk, "alba"])
                self.assertTrue(provider.synthesize_speech("Big fella.", voice="sidekick")[0].startswith(b"RIFF"))
                self.assertEqual(model.calls, [gamer, rfk, "alba", "marius"])
                self.assertEqual(model.asserted, "marius")
                self.assertIsNone(provider.synthesize_speech("unknown", voice="not-allowed"))

class TestVoiceIsolation(unittest.IsolatedAsyncioTestCase):
    async def test_cache_separates_speakers(self):
        cache = VoiceCache(lambda _: None, scoped_synth=lambda scope, text: ((scope[-1]+text).encode(), "audio/wav"))
        try:
            cache.sync([(("room", "custom"), ["hi"]), (("room", "gamer"), ["hi"])])
            for _ in range(100):
                if len(cache.cache) == 2:
                    break
                await asyncio.sleep(.01)
            a, sa = await cache.get(("room", "custom"), "hi")
            b, sb = await cache.get(("room", "gamer"), "hi")
            self.assertEqual((a[0], b[0]), (b"customhi", b"gamerhi"))
            self.assertEqual((sa, sb), ("hit", "hit"))
        finally:
            await cache.close()

class TestQuipityShaping(unittest.TestCase):
    def test_missing_ffmpeg_keeps_original_audio(self):
        wav = provider._pcm_to_wav_bytes([0.1] * 12000)
        with patch("quippy.ai.provider.subprocess.run", side_effect=FileNotFoundError):
            self.assertEqual(provider._shape_quipity(wav), wav)

    def test_shaping_keeps_valid_wav_and_near_original_duration(self):
        import io
        import math
        import shutil
        import wave
        if not shutil.which("ffmpeg"):
            self.skipTest("Optional FFmpeg is not installed")
        wav = provider._pcm_to_wav_bytes([0.25 * math.sin(2 * math.pi * 220 * i / 24000) for i in range(24000)])
        shaped = provider._shape_quipity(wav)
        self.assertNotEqual(wav, shaped)
        with wave.open(io.BytesIO(shaped), "rb") as result:
            self.assertEqual(result.getframerate(), 24000)
            self.assertEqual(result.getnchannels(), 1)
            self.assertGreater(result.getnframes(), 21000)
            self.assertLess(result.getnframes(), 26000)
