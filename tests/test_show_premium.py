import tempfile
import unittest
from pathlib import Path
from quippy.server.rooms import RoomManager
from quippy.content.manager import ContentManager
from quippy.storage.db import QuippyStorage

class TestRoomPremium(unittest.TestCase):
    def test_custom_pack_and_playlist(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            manager=RoomManager(ContentManager(root),QuippyStorage(root/"db",enabled=False))
            room,_,_=manager.create_room()
            self.assertTrue(manager.set_custom_prompts(room,["A question?", "Another question?"])[0])
            self.assertEqual(room.game.prompt_pool,["A question?","Another question?"])
            self.assertFalse(manager.set_custom_prompts(room,["x"*181])[0])
            self.assertTrue(manager.set_playlist(room,["context_collapse","classic"])[0])
            self.assertTrue(manager.advance_playlist(room)[0])
            self.assertEqual(room.game.mode_id,"context_collapse")
            self.assertTrue(manager.advance_playlist(room)[0])
            self.assertEqual(room.game.mode_id,"classic")
            self.assertEqual(room.game.prompt_pool,["A question?","Another question?"])
            self.assertFalse(manager.advance_playlist(room)[0])
