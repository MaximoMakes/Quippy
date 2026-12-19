import io
import struct
import tempfile
import unittest
import wave
import urllib.parse
import urllib.request
from pathlib import Path
from unittest.mock import patch, Mock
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

    def test_incomplete_clips_retry_and_fail_closed(self):
        short=provider._pcm_to_wav_bytes([.2,-.2]*2400)
        long=provider._pcm_to_wav_bytes([.2,-.2]*48000)
        text="This sentence has enough words that a tiny clip cannot possibly be complete."
        self.assertFalse(provider._native_clip_ok(short,text))
        self.assertTrue(provider._native_clip_ok(long,text))
        with patch.object(native_voice,"synthesize",side_effect=[(short,"audio/wav"),(long,"audio/wav")]) as synth:
            self.assertEqual(provider._native_speech(text,"marius"),(long,"audio/wav"))
            self.assertEqual(synth.call_count,2)
        with patch.object(native_voice,"synthesize",return_value=(short,"audio/wav")) as synth:
            self.assertIsNone(provider._native_speech(text,"marius"))
            self.assertEqual(synth.call_count,2)
        truncated=long[:-100]
        self.assertIsNone(native_voice._repair_streamed_wav(truncated))

    def test_chunking_preserves_words_and_joins_pcm(self):
        text=" ".join(["Some words, and some more words."]*9)
        chunks=provider._native_chunks(text)
        self.assertEqual(" ".join(chunks),text)
        self.assertTrue(all(len(chunk)<=116 for chunk in chunks))
        clip=provider._pcm_to_wav_bytes([.2,-.2]*12000)
        result=provider._join_native_clips([clip,clip])
        with wave.open(io.BytesIO(result),"rb") as source:
            self.assertEqual(source.getnframes(),48000+3360)

    def test_reference_is_short_and_source_unchanged(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"source.wav"
            raw=provider._pcm_to_wav_bytes([0.0]*24000+[.2,-.2]*96000+[0.0]*24000)
            path.write_bytes(raw)
            short=native_voice._reference_excerpt(path,3.2)
            with wave.open(io.BytesIO(short),"rb") as result:
                self.assertLessEqual(result.getnframes()/result.getframerate(),3.2)
                self.assertGreater(result.getnframes()/result.getframerate(),3.0)
                pcm=result.readframes(result.getnframes())
                self.assertNotEqual(pcm,b"\0"*len(pcm))
            self.assertEqual(path.read_bytes(),raw)

    def test_state_export_persisted_and_model_specific(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"voice.wav"
            path.write_bytes(provider._pcm_to_wav_bytes([.2,-.2]*48000))
            root=Path(folder)/"states"
            def fake_export(command,**kwargs):
                self.assertEqual(command[1],"export-voice")
                self.assertLessEqual(wave.open(command[2],"rb").getnframes(),76800)
                Path(command[3]).write_bytes(b"synthetic-model-state"*4)
                proc=Mock();proc.wait.return_value=0
                return proc
            with patch.object(native_voice,"_state_dir",return_value=root),patch.object(native_voice,"_executable",return_value=Path("/mock/pocket-tts")),patch.object(native_voice,"_stop"),patch.object(native_voice,"_protect_child"),patch.object(native_voice.subprocess,"Popen",side_effect=fake_export) as export:
                first=native_voice._speaker_state(path,"model-a")
                second=native_voice._speaker_state(path,"model-a")
                third=native_voice._speaker_state(path,"model-b")
                self.assertEqual(first,second)
                self.assertNotEqual(first,third)
                self.assertEqual(export.call_count,2)
                self.assertEqual(first.stat().st_mode&0o777,0o600)

    def test_model_fallback_and_cpu_threads(self):
        with patch.dict("os.environ",{"QUIPPY_NATIVE_TTS_LANGUAGE":"english_18m_2026-10","QUIPPY_NATIVE_TTS_QUALITY_MODEL":"english_18m_refl_2026-10","QUIPPY_NATIVE_TTS_THREADS":"2"},clear=True):
            self.assertEqual(native_voice._models(),["english_18m_refl_2026-10","english_18m_2026-10"])
            self.assertEqual(native_voice._env()["RAYON_NUM_THREADS"],"2")
        clip=provider._pcm_to_wav_bytes([.1,-.1]*24000)
        response=Mock()
        response.__enter__=Mock(return_value=response);response.__exit__=Mock(return_value=False)
        response.read.return_value=clip
        with patch.object(native_voice,"_models",return_value=["quality","baseline"]),patch.object(native_voice,"_FAILED_MODELS",set()),patch.object(native_voice,"_BACKOFF_UNTIL",0),patch.object(native_voice,"_ensure_server",side_effect=[False,True]),patch.object(native_voice,"_PORT",8001),patch.object(native_voice.urllib.request,"urlopen",return_value=response):
            self.assertEqual(native_voice.synthesize("Test.","marius"),(clip,"audio/wav"))
            self.assertIn("quality",native_voice._FAILED_MODELS)

    def test_memory_guard_counts_anonymous_not_clean_file_cache(self):
        contents={"memory.max":"1000000000","memory.current":"940000000",
                  "memory.stat":"file 600000000\nshmem 20000000\nfile_dirty 10000000\nfile_writeback 0\nunevictable 0"}
        def read(path,*args,**kwargs):return contents[path.name]
        with patch.object(Path,"read_text",read):
            self.assertEqual(native_voice._memory_usage(),(1000000000,940000000,370000000))
