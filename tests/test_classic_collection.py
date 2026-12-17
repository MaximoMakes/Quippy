import json
import tempfile
import unittest
from pathlib import Path
from quippy.content.manager import ContentManager
from quippy.server.rooms import RoomManager
from quippy.storage.db import QuippyStorage

class TestClassicCollection(unittest.TestCase):
    def test_mix_deduplicates_and_respects_content_settings(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            def pack(name,rating,entries):
                (root/(name+".json")).write_text(json.dumps({"id":name,"name":name,"rating":rating,"entries":[{"id":str(i),"text":t,"rating":r,"mode":"classic"} for i,(t,r) in enumerate(entries)]}))
            pack("classic_comedy","family",[("Question one?","family"),("Question two?","family")])
            pack("other","family",[("question ONE?","family"),("Question three?","family"),("Mature entry","mature")])
            pack("adult","mature",[("Mature pack entry","family")])
            manager=ContentManager(root)
            self.assertEqual(len(manager.get_prompts_for_pack("all")),3)
            self.assertEqual(len(manager.get_prompts_for_pack("all",True)),5)
            self.assertEqual(manager.get_prompts_for_pack("adult"),[])
            self.assertEqual(manager.list_packs()[0]["id"],"all")
            rooms=RoomManager(manager,QuippyStorage(root/"db",enabled=False))
            room,host,pres=rooms.create_room(pack_id="all",narrator_voice="quipity")
            self.assertEqual(len(room.game.prompt_pool),3)
            self.assertEqual(rooms.project_for_token(room,pres)["narratorVoice"],"quipity")
            self.assertFalse(rooms.set_pack(room.code,"missing",True)[0])
            self.assertFalse(room.include_mature)
            self.assertTrue(rooms.set_pack(room.code,"other")[0])
            self.assertEqual(len(room.game.prompt_pool),2)
