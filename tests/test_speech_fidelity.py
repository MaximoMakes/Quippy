import os
import sys
import types
import unittest
from unittest.mock import patch
from quippy.ai import provider

class TestSpeechFidelity(unittest.TestCase):
    def test_text(self):
        self.assertEqual(provider.prepare_spoken_text("Option A: QNN’s AI — hello!!!"),"Option A. Q N N's A I , hello!")
        self.assertEqual(provider.prepare_spoken_text("Three raccoons in a trench coat"),"Three raccoons in a trench coat.")
        self.assertEqual(provider.prepare_spoken_text("A | B"),"A. B.")
    def test_abnormal_audio(self):
        wav=provider._pcm_to_wav_bytes
        self.assertFalse(provider._plausible_speech(wav([0.0]*24000),"Hello."))
        self.assertFalse(provider._plausible_speech(wav([.2]*100),"Hello."))
        self.assertFalse(provider._plausible_speech(wav([.2]*240000),"Hello."))
        self.assertTrue(provider._plausible_speech(wav([.2,-.2]*12000),"Hello."))
    def test_retry(self):
        calls=[]
        class Model:
            sample_rate=24000
            def get_state_for_audio_prompt(self,prompt): return prompt
            def generate_audio(self,state,text,**kwargs):
                calls.append((self.temp,text,kwargs))
                return [0.0]*24000 if len(calls)==1 else [.2,-.2]*12000
        model=Model()
        fake=types.SimpleNamespace(TTSModel=types.SimpleNamespace(load_model=lambda **kw:model))
        with patch.dict(os.environ,{"QUIPPY_TTS_TEMPERATURE":"0.20","QUIPPY_TTS_THREADS":""}), patch.dict(sys.modules,{"pocket_tts":fake}), patch.dict(provider._POCKET_CACHE,{"model":None,"preset_states":{},"state_path":None,"voice_state":None}):
            self.assertIsNotNone(provider.synthesize_pocket_tts("Hello world",voice="sidekick"))
            self.assertEqual([c[0] for c in calls],[.2,.12])
            self.assertTrue(all(c[2]["copy_state"] and c[2]["max_tokens"]==35 for c in calls))
            self.assertEqual(model.temp,.2)
