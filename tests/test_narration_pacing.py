import asyncio
import unittest
from quippy.core.classic import ClassicGame
from quippy.core.types import Phase, RoomCode
from quippy.server.voice_cache import VoiceCache

class ManualClock:
    def __init__(self): self.now = 1000
    def now_ms(self): return self.now

class TestNarrationPacing(unittest.TestCase):
    def test_hold_preserves_clock_and_blocks_early_completion(self):
        clock = ManualClock()
        game = ClassicGame(RoomCode("TEST"), prompts=["joke"], clock=clock)
        game.set_narration_enabled(True)
        game._set_phase(Phase.VOTING, 10000)
        serial = game.phase_serial
        clock.now += 15000
        game.tick()
        self.assertEqual(game.phase, Phase.VOTING)
        self.assertEqual(game.remaining_ms(), 10000)
        self.assertFalse(game.complete_narration(serial-1))
        self.assertTrue(game.complete_narration(serial))
        self.assertEqual(game.remaining_ms(), 10000)
        game.tick()
        self.assertEqual(game.phase, Phase.VOTING)

    def test_timeout_and_disconnect_release_hold(self):
        clock = ManualClock()
        game = ClassicGame(RoomCode("TEST"), clock=clock)
        game.set_narration_enabled(True)
        game._set_phase(Phase.INTRODUCTION, 3000)
        clock.now += 120001
        game.tick()
        self.assertFalse(game.narration_until_ms)
        self.assertEqual(game.remaining_ms(), 3000)
        game._set_phase(Phase.VOTING, 10000)
        game.set_narration_enabled(False)
        self.assertFalse(game.narration_until_ms)
        self.assertEqual(game.remaining_ms(), 10000)

    def test_phase_change_invalidates_stale_completion(self):
        game = ClassicGame(RoomCode("TEST"))
        game.set_narration_enabled(True)
        game._set_phase(Phase.INTRODUCTION, 3000)
        serial = game.phase_serial
        game._set_phase(Phase.ANSWERING, 30000)
        self.assertFalse(game.complete_narration(serial))
        self.assertTrue(game.narration_until_ms)

class TestReusableCues(unittest.IsolatedAsyncioTestCase):
    async def test_cue_retained_until_scope_removed(self):
        cache = VoiceCache(lambda text: (b"RIFF", "audio/wav"))
        scope = ("ROOM", 1, "cue", "custom")
        try:
            cache.sync([(scope, ["hello"])])
            for _ in range(100):
                if cache.cache: break
                await asyncio.sleep(.01)
            self.assertEqual((await cache.get(scope, "hello"))[1], "hit")
            self.assertEqual((await cache.get(scope, "hello"))[1], "hit")
            self.assertEqual(cache.bytes, 4)
            cache.sync([])
            self.assertEqual(cache.bytes, 0)
        finally:
            await cache.close()
