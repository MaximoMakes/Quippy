import asyncio
import sys
import types
import unittest
from unittest.mock import patch
from quippy.ai import provider
from quippy.server.voice_cache import VoiceCache

class TestNarratorPresets(unittest.TestCase):
    def test_stock_voice_is_loaded_once_and_does_not_use_custom_state(self):
        class Model:
            sample_rate = 24000
            def __init__(self):
                self.calls = []
            def get_state_for_audio_prompt(self, prompt):
                self.calls.append(prompt)
                return prompt
            def generate_audio(self, state, text):
                self.asserted = state
                return [0.1, -0.1, 0.2]
        model = Model()
        fake = types.SimpleNamespace(TTSModel=types.SimpleNamespace(load_model=lambda: model))
        with patch.dict(sys.modules, {"pocket_tts": fake}), patch.dict(provider._POCKET_CACHE, {"model": None, "state_path": None, "voice_state": None, "preset_states": {}}):
            self.assertTrue(provider.synthesize_speech("first", voice="gamer")[0].startswith(b"RIFF"))
            self.assertTrue(provider.synthesize_speech("second", voice="gamer")[0].startswith(b"RIFF"))
            self.assertEqual(model.calls, ["javert"])
            self.assertEqual(model.asserted, "javert")
            self.assertTrue(provider.synthesize_speech("Hello, lovely people!", voice="quipity")[0].startswith(b"RIFF"))
            self.assertEqual(model.calls, ["javert", "alba"])
            self.assertEqual(model.asserted, "alba")
            self.assertTrue(provider.synthesize_speech("Again", voice="quipity")[0].startswith(b"RIFF"))
            self.assertEqual(model.calls, ["javert", "alba"])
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
