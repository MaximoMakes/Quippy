from __future__ import annotations

import asyncio
import threading
import unittest

from quippy.server.voice_cache import VoiceCache, speech_text, future_lines
from quippy.core.classic import ClassicGame, Matchup, FinalEntry
from quippy.core.types import Phase, RoomCode, MatchId


class TestVoiceCache(unittest.IsolatedAsyncioTestCase):
    async def test_prefetch_hit_one_time_and_room_cleanup(self):
        calls = []
        def synth(text):
            calls.append(text)
            return b"RIFFsample", "audio/wav"
        cache = VoiceCache(synth, max_bytes=128)
        scope = ("ROOM", 1)
        try:
            cache.sync([(scope, ["Option A: joke"])])
            for _ in range(100):
                if cache.cache:
                    break
                await asyncio.sleep(.01)
            audio, source = await cache.get(scope, "Option A: joke")
            self.assertEqual(source, "hit")
            self.assertEqual(audio[0], b"RIFFsample")
            self.assertEqual(cache.bytes, 0)
            cache.sync([(scope, ["Option A: joke"])])
            self.assertFalse(cache.pending)
            self.assertEqual(calls, ["Option A: joke"])
            cache.sync([])
            self.assertFalse(cache.consumed)
            self.assertFalse(cache.cache)
        finally:
            await cache.close()

    async def test_join_active_job_and_live_priority(self):
        calls = []
        started, release = threading.Event(), threading.Event()
        def synth(text):
            calls.append(text)
            if text == "first":
                started.set()
                release.wait(2)
            return b"RIFF", "audio/wav"
        cache = VoiceCache(synth)
        scope = ("ROOM", 1)
        try:
            cache.sync([(scope, ["first", "background"])])
            await asyncio.to_thread(started.wait, 1)
            joined = asyncio.create_task(cache.get(scope, "first"))
            live = asyncio.create_task(cache.get(scope, "urgent"))
            await asyncio.sleep(0)
            release.set()
            self.assertEqual((await joined)[1], "joined")
            self.assertEqual((await live)[1], "miss")
            self.assertEqual(calls[:2], ["first", "urgent"])
        finally:
            release.set()
            await cache.close()

    async def test_inflight_discarded_when_round_ends(self):
        started, release = threading.Event(), threading.Event()
        def synth(text):
            started.set()
            release.wait(2)
            return b"RIFF", "audio/wav"
        cache = VoiceCache(synth)
        try:
            cache.sync([(("OLD",), ["old answer"])])
            await asyncio.to_thread(started.wait, 1)
            cache.sync([])
            release.set()
            for _ in range(100):
                if cache.active is None:
                    break
                await asyncio.sleep(.01)
            self.assertEqual(cache.bytes, 0)
            self.assertFalse(cache.cache)
        finally:
            release.set()
            await cache.close()

    async def test_normalization_and_swapped_matchup(self):
        game = ClassicGame(RoomCode("TEST"), prompts=["A joke"], seed=1)
        a,b = [game.add_player(name)[0] for name in ("Abe","Bea")]
        game.round_num = 1
        game.matchups = [Matchup(MatchId("m"), "Fill _____ please", a.id,b.id,"one","two",swap_display=True)]
        game._set_phase(Phase.ANSWERING, 20000)
        self.assertEqual(future_lines(game), ["Fill blank please","Option A: two","Option B: one"])
        game.matchups[0].hidden_b = True
        self.assertNotIn("Option A: two", future_lines(game))
        self.assertEqual(speech_text("a___b"), "a blank b")
