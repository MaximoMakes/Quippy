import unittest
import json
from quippy.core.games import PREVIEW_MODES
from quippy.core.clock import FakeClock
from quippy.core.types import Phase
from quippy.ai import provider,voice_quality


class ExpandedTests(unittest.TestCase):
    def game(self,cls,n):
        g=cls("TEST",clock=FakeClock(),seed=77)
        ids=[g.add_player(str(i))[0].id for i in range(n)]
        self.assertTrue(g.handle_host_command("__host__","start",{}).ok)
        return g,ids

    def test_all_sizes(self):
        self.assertEqual(len(PREVIEW_MODES),19)
        self.assertFalse({"classic","player_prompts"} & PREVIEW_MODES.keys())
        for cls in PREVIEW_MODES.values():
            for n in (cls.min_players,6,cls.max_players):
                with self.subTest(mode=cls.mode_id,n=n):
                    g,ids=self.game(cls,n)
                    for _ in range(180):
                        if g.phase==Phase.WINNER_CELEBRATION:break
                        json.dumps(g.project_for_presentation())
                        for pid in ids:
                            s=g.project_for_player(pid)
                            json.dumps(s)
                            if g.phase!=Phase.ANSWERING:continue
                            if s["screen"]=="answer":
                                cmd="answer";payload=dict(serial=g.phase_serial,text="Test line "+pid,strokes=[[[10,10],[300,500]]])
                            elif s.get("action",{}).get("choices"):
                                cmd="action";payload=dict(serial=g.phase_serial,revision=g.revisions[pid],target=s["action"]["choices"][0]["id"])
                            else:continue
                            r=g.handle_player_command(pid,cmd,payload)
                            self.assertTrue(r.ok,(cls.mode_id,g.stage,r))
                            self.assertFalse(g.handle_player_command(pid,cmd,payload).ok)
                        g.clock.advance(max(300,g.phase_end_ms-g.clock.now_ms()+1));g.tick()
                    self.assertEqual(g.phase,Phase.WINNER_CELEBRATION)

    def test_voice_dropout_and_reference(self):
        bad=provider._pcm_to_wav_bytes([.2,-.2]*12000+[0]*72000+[.2,-.2]*12000)
        self.assertFalse(provider._native_clip_ok(bad,"Here is a sentence."))
        # CI uses a generated fixture. Private narrator recordings stay outside Git.
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as folder:
            ref=Path(folder)/"reference.wav"
            data=provider._pcm_to_wav_bytes([.2,-.2]*72000)
            ref.write_bytes(data)
            self.assertEqual(voice_quality.match_level(data,ref),data)
            quiet=provider._pcm_to_wav_bytes([.1,-.1]*72000)
            matched=voice_quality.match_level(quiet,ref)
            self.assertGreater(voice_quality.measure(matched)["level"],voice_quality.measure(quiet)["level"])
            self.assertEqual(voice_quality.measure(matched)["seconds"],6)
            self.assertIn("reference",voice_quality.compare(matched,ref))
