import tempfile
import unittest
from pathlib import Path

from quippy.content.manager import ContentManager
from quippy.core.clock import FakeClock
from quippy.core.games import PREVIEW_MODES
from quippy.core.games.kitchen import UnderstaffedPreview
from quippy.core.games.company import DisasterPreview, Company, resolve_company, INCIDENTS, plans, BY_ID
from quippy.core.games.cinema import CinemaPreview
from quippy.core.types import Phase
from quippy.server.rooms import RoomManager
from quippy.server.voice_cache import future_lines
from quippy.storage.db import QuippyStorage


class PreviewTests(unittest.TestCase):
    def game(self, cls, n=3, narration=True):
        g=cls("TEST",clock=FakeClock(),seed=22)
        ids=[g.add_player(str(i))[0].id for i in range(n)]
        g.set_narration_enabled(narration)
        self.assertTrue(g.handle_host_command("__host__","start",{}).ok)
        return g,ids

    def send(self,g,pid,target):
        ev=dict(serial=g.phase_serial,revision=g.revisions[pid],target=target)
        self.assertTrue(g.handle_player_command(pid,"action",ev).ok,(pid,target,g.choices(pid)))
        self.assertFalse(g.handle_player_command(pid,"action",ev).ok)
        g.clock.advance(260)

    def step(self,g):
        g.clock.advance(max(1,g.phase_end_ms-g.clock.now_ms()+1))
        g.tick()

    def test_original_ids_and_ruleset_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            m=RoomManager(ContentManager(p),QuippyStorage(p/"db",enabled=False),clock=FakeClock())
            self.assertEqual(len(m.registry.list_modes()),21)
            for key,cls in PREVIEW_MODES.items():
                room,_,_=m.create_room(key)
                ids=[room.game.add_player(str(i))[0].id for i in range(3)]
                self.assertNotIsInstance(room.game,cls)
                self.assertTrue(m.switch_mode(room.code,key,"7.0-preview")[0])
                self.assertIsInstance(room.game,cls)
                self.assertEqual(list(room.game.players),ids)
                self.assertTrue(room.game.handle_host_command("__host__","start",{}).ok)
                self.assertFalse(m.switch_mode(room.code,key)[0])
                room.game.handle_host_command("__host__","return_lobby",{})
                self.assertTrue(m.switch_mode(room.code,key)[0])
                self.assertNotIsInstance(room.game,cls)
                self.assertEqual(list(room.game.players),ids)
                self.assertFalse(m.switch_mode(room.code,"classic","7.0-preview")[0])
            self.assertTrue(m.set_playlist(room, [k+"@7.0-preview" for k in PREVIEW_MODES])[0])
            self.assertTrue(m.advance_playlist(room)[0])
            self.assertEqual(room.game.ruleset,"7.0-preview")

    def test_network_preview_room_and_stale_ticket(self):
        from fastapi.testclient import TestClient
        from quippy.server.app import create_app
        with tempfile.TemporaryDirectory() as tmp:
            client=TestClient(create_app(base_dir=Path(tmp),enable_storage=False))
            self.assertEqual(client.post("/api/rooms",json={"mode":"classic","ruleset":"7.0-preview"}).status_code,400)
            room=client.post("/api/rooms",json={"mode":"understaffed","ruleset":"7.0-preview"}).json()
            code=room["room_code"]
            players=[client.post(f"/api/rooms/{code}/join",json={"name":str(i)}).json() for i in range(3)]
            def until(ws,predicate):
                for _ in range(30):
                    data=ws.receive_json()
                    if predicate(data):return data
                self.fail("Expected WebSocket message not received")
            with client.websocket_connect(f"/ws/{code}?token={room['host_token']}") as host, client.websocket_connect(f"/ws/{code}?token={players[0]['token']}") as player:
                initial=host.receive_json()
                self.assertEqual(initial["data"]["ruleset"],"7.0-preview")
                player.receive_json()
                host.send_json({"v":1,"req_id":"start","type":"start","payload":{}})
                self.assertTrue(until(host,lambda x:x.get("req_id")=="start")["ok"])
                state=until(player,lambda x:x.get("data",{}).get("screen")=="action")["data"]
                self.assertEqual(state["action"]["kind"],"kitchen")
                choice=state["action"]["choices"][0]
                payload=dict(target=choice["id"],serial=state["phaseSerial"],revision=state["action"]["revision"])
                for req,expected in (("ok",True),("stale",False)):
                    player.send_json({"v":1,"req_id":req,"type":"action","payload":payload})
                    self.assertEqual(until(player,lambda x:x.get("req_id")==req)["ok"],expected)

    def test_every_kitchen_lane_active_and_public_redacted(self):
        for n in range(3,9):
            g,ids=self.game(UnderstaffedPreview,n)
            for p in ids:self.assertTrue(g._active(p), (n,p))
            public=g.project_for_presentation()["actionBoard"]
            self.assertNotIn("ingredients",str(public))
            self.assertNotIn("Mushroom",str(public))
            self.assertNotIn("Striped",str(public))
            self.assertNotIn("Pantry:",str(public))
            self.assertFalse(g.narration_until_ms)

    def test_kitchen_signal_stale_and_wrong_route_recovery(self):
        g,ids=self.game(UnderstaffedPreview)
        t=g.tickets[0]
        kitchen=g._owner(t,0)
        packing=g._owner(t,1)
        prev=g.choices(kitchen)[0]["id"]
        signal=next(x["id"] for x in g.choices(packing) if ":signal:recipe" in x["id"])
        self.send(g,packing,signal)
        self.assertFalse(g.handle_player_command(kitchen,"action",dict(serial=g.phase_serial,revision=g.revisions[kitchen],target=prev)).ok)
        recipe=g.RECIPES[t["dish"]][1]
        for item in recipe:self.send(g,kitchen,f"1:{t['rev']}:ingredient:{item}")
        self.send(g,kitchen,f"1:{t['rev']}:plate:1")
        self.assertEqual(t["stage"],1)
        g.set_player_connected(packing,False)
        cover=g._owner(t,1)
        self.assertNotEqual(cover,packing)
        self.send(g,cover,f"1:{t['rev']}:container:{g.RECIPES[t['dish']][2]}")
        self.send(g,cover,f"1:{t['rev']}:seal:{g.seals[t['event']]}")
        self.assertEqual(t["stage"],2)
        dispatcher=g._owner(t,2)
        # Ticket #1 was warm-started and now has precedence in the lane.
        wrong=next(x for x in g.PLACES if x!=g.routes[t["event"]])
        self.send(g,dispatcher,f"1:{t['rev']}:route:{wrong}")
        self.assertEqual(t["stage"],1)
        self.assertEqual(t["mistakes"],1)
        g.clock.advance(1300)
        g.set_player_connected(packing,True)
        self.send(g,packing,f"1:{t['rev']}:container:{g.RECIPES[t['dish']][2]}")
        self.send(g,packing,f"1:{t['rev']}:seal:{g.seals[t['event']]}")
        self.send(g,dispatcher,f"1:{t['rev']}:route:{g.routes[t['event']]}")
        self.assertEqual(g.delivered,1)
        self.assertEqual(g.recovered,1)
        self.assertEqual(g.points,40)

    def test_company_resolution_legal_and_recovery(self):
        state=Company()
        for p in plans(BY_ID):
            nxt,ledger=resolve_company(state,p,INCIDENTS[0])
            self.assertEqual(nxt,resolve_company(state,p,INCIDENTS[0])[0])
            self.assertTrue(ledger)
        for bad in (("repair","patch"),("repair","reserve"),("unknown",),("refund","refund")):
            with self.assertRaises(ValueError):resolve_company(state,bad,INCIDENTS[0])
        recovered,ledger=resolve_company(Company(1,1,1),(),INCIDENTS[0])
        self.assertEqual(recovered.failures,1)
        self.assertGreater(min(recovered.cash,recovered.trust,recovered.capacity),0)
        g,ids=self.game(DisasterPreview,6)
        self.step(g)
        self.assertEqual(g.stage,1)
        for pid in ids:self.send(g,pid,g.choices(pid)[0]["id"])
        self.step(g)
        self.assertEqual(g.stage,2)
        self.step(g)
        self.assertEqual(g.stage,3)
        manager=g._manager()
        nonmanager=next(p for p in ids if p!=manager)
        self.assertFalse(g.choices(nonmanager))
        self.send(g,manager,g.choices(manager)[0]["id"])
        g.tick()
        self.assertEqual(g.phase,Phase.REVEAL)
        self.assertEqual(len(g.history),1)

    def test_cinema_captions_even_without_voice_and_player(self):
        for n in (3,4,6,12):
            g,ids=self.game(CinemaPreview,n)
            accepted=[]
            for _ in range(100):
                if g.phase==Phase.WINNER_CELEBRATION:break
                if g.phase==Phase.ANSWERING:
                    for pid in ids:
                        if not g.players[pid].connected:continue
                        state=g.project_for_player(pid)
                        if state["screen"]=="answer":
                            line=f"Distinct line {pid}-{g.stage}"
                            payload=dict(text=line,serial=g.phase_serial)
                            self.assertTrue(g.handle_player_command(pid,"answer",payload).ok)
                            self.assertFalse(g.handle_player_command(pid,"answer",payload).ok)
                            accepted.append(line)
                        elif g.choices(pid):
                            self.send(g,pid,g.choices(pid)[0]["id"])
                    if g.stage==1:g.set_player_connected(ids[-1],False)
                self.step(g)
                future_lines(g)
                g.project_for_presentation()
                self.assertFalse(g.narration_until_ms)
            self.assertEqual(g.phase,Phase.WINNER_CELEBRATION)
            self.assertEqual(len(g.films),3)
            for f in g.films:self.assertTrue(f["opening"] and f["rescue"] and f["closing"])
            captions=[b["text"] for b in g.beats]
            self.assertTrue(all(line in captions for line in accepted))
            self.assertTrue(all(p.score==0 for p in g.players.values()))

    def test_all_previews_timeout_pause_and_replay(self):
        for cls in PREVIEW_MODES.values():
            g,ids=self.game(cls)
            g.set_player_connected(ids[-1],False)
            g.handle_host_command("__host__","pause",{})
            phase=g.phase_serial
            self.step(g)
            self.assertEqual(g.phase_serial,phase)
            g.handle_host_command("__host__","resume",{})
            for _ in range(120):
                if g.phase==Phase.WINNER_CELEBRATION:break
                self.step(g)
                g.project_for_host()
                for p in ids:g.project_for_player(p)
            self.assertEqual(g.phase,Phase.WINNER_CELEBRATION)
            g.set_player_connected(ids[-1],True)
            g.handle_host_command("__host__","return_lobby",{})
            self.assertTrue(g.handle_host_command("__host__","start",{}).ok)
            self.assertEqual(g.round_num,1)


if __name__=="__main__":unittest.main()
