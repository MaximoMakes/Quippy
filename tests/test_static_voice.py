import tempfile
import unittest
from pathlib import Path
from quippy.ai.provider import _pcm_to_wav_bytes
from quippy.server.static_voice import StaticVoice, is_static, static_scope
from quippy.server.narrator_lines import NARRATOR_LINES
class TestStaticVoice(unittest.TestCase):
    def test_persistent_and_allowlisted(self):
        line=NARRATOR_LINES["sidekick"]["intro"]
        calls=[]
        def synth():
            calls.append(1)
            return _pcm_to_wav_bytes([.2,-.2]*12000),"audio/wav"
        with tempfile.TemporaryDirectory() as tmp:
            a=StaticVoice(Path(tmp))
            b=StaticVoice(Path(tmp))
            self.assertEqual(a.render("sidekick",line,synth),b.render("sidekick",line,synth))
            self.assertEqual(len(calls),1)
            self.assertEqual(b.snapshot()["disk_hits"],1)
            self.assertIsNotNone(b.lookup("sidekick",line))
            self.assertIsNone(b.lookup("sidekick","private player answer"))
            self.assertEqual(len(list(Path(tmp).glob("*.clip"))),1)
            for _ in range(2):
                b.render("sidekick","private player answer",synth)
            self.assertEqual(len(calls),3)
            self.assertEqual(len(list(Path(tmp).glob("*.clip"))),1)
            self.assertFalse(is_static("gamer",line))
            self.assertNotEqual(static_scope("sidekick"),static_scope("gamer"))
