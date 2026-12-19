import unittest
from quippy.core.clock import FakeClock
from quippy.core.types import RoomCode, Phase
from quippy.core.modes_action import (
    ALL_ACTION_MODES, DisasterDepartmentGame, LooseEndsGame, DealRoomGame,
    BlackBoxGame, UnderstaffedGame, HiveMindGame,
)
from quippy.server.rooms import build_default_registry

LEGACY_IDS = {
    "classic", "player_prompts","court_of_quippy","context_collapse","quippy_news",
    "the_defendant","terrible_investments","certified_liar","absolute_cinema",
    "breaking_news","doodle_duel","absolute_chaos","bluff_battle","the_impostor","chain_reaction"
}

class ActionModeTests(unittest.TestCase):
    def game(self,cls,n=4):
        g=cls(RoomCode("TEST"),clock=FakeClock(),seed=42)
        ids=[g.add_player(f"Player {i}")[0].id for i in range(n)]
        self.assertTrue(g.handle_host_command("__host__","start",{}).ok)
        return g,ids

    def send(self,g,p,target):
        state=g.project_for_player(p)
        payload={"serial":g.phase_serial,"revision":state["action"]["revision"],"target":target}
        self.assertTrue(g.handle_player_command(p,"action",payload).ok, (g.mode_id, target))
        self.assertFalse(g.handle_player_command(p,"action",payload).ok, "Replay must fail")
        g.clock.advance(300)
        return payload

    def next(self,g):
        g.clock.advance(g.reveal_ms+1);g.tick()
        if g.phase==Phase.SCOREBOARD:
            self.assertTrue(g.handle_host_command("__host__","next_round",{}).ok)

    def test_registry_preserves_every_old_mode(self):
        ids={x["id"] for x in build_default_registry().list_modes()}
        self.assertTrue(LEGACY_IDS <= ids)
        self.assertTrue({cls.mode_id for cls in ALL_ACTION_MODES} <= ids)
        self.assertEqual(len(ids),len(LEGACY_IDS)+len(ALL_ACTION_MODES))

    def test_all_modes_finish_with_valid_actions_and_timeout(self):
        for cls in ALL_ACTION_MODES:
            with self.subTest(mode=cls.mode_id):
                g,ids=self.game(cls)
                for _ in range(120):
                    if g.phase==Phase.WINNER_CELEBRATION: break
                    if g.phase==Phase.ANSWERING:
                        for p in ids:
                            state=g.project_for_player(p)
                            choices=state.get("action",{}).get("choices",[])
                            if choices:self.send(g,p,choices[0]["id"])
                        g.clock.advance(g.phase_duration_ms+1);g.tick()
                    elif g.phase==Phase.REVEAL:self.next(g)
                    elif g.phase==Phase.SCOREBOARD:g.handle_host_command("__host__","next_round",{})
                    else:self.fail(g.phase)
                    g.project_for_presentation()
                    g.project_for_host()
                self.assertEqual(g.phase,Phase.WINNER_CELEBRATION)

    def test_serial_pause_timeout_and_narration(self):
        g,ps=self.game(BlackBoxGame)
        p=ps[0];target=g.choices(p)[0]["id"]
        good={"serial":g.phase_serial,"revision":0,"target":target}
        self.assertFalse(g.handle_player_command(p,"action",dict(good,serial=-1)).ok)
        self.assertFalse(g.handle_player_command(p,"action",dict(good,target="guess:999")).ok)
        g.handle_host_command("__host__","pause",{})
        self.assertFalse(g.handle_player_command(p,"action",good).ok)
        g.handle_host_command("__host__","resume",{})
        self.send(g,p,target)
        g.clock.advance(g.phase_duration_ms+1)
        self.assertFalse(g.handle_player_command(p,"action",dict(good,revision=1,target="guess:0")).ok)
        g.tick();self.assertEqual(g.phase,Phase.REVEAL)
        g,ps=self.game(DisasterDepartmentGame)
        g.set_narration_enabled(True);g._set_phase(Phase.ANSWERING,30000)
        self.assertFalse(g.handle_player_command(ps[0],"action",{"target":g.choices(ps[0])[0]["id"],"serial":g.phase_serial,"revision":0}).ok)
        g.clock.advance(13000);g.tick()
        self.assertFalse(g.narration_until_ms)
        self.send(g,ps[0],g.choices(ps[0])[0]["id"])

    def test_disaster_persistent_resources_and_replay(self):
        g,ps=self.game(DisasterDepartmentGame)
        before=g.health[:]
        for p in ps:self.send(g,p,g.choices(p)[0]["id"])
        g.tick();self.assertEqual(g.phase,Phase.REVEAL)
        self.assertNotEqual(before,g.health)
        after=g.health[:];self.next(g);self.assertEqual(g.health,after)
        self.assertTrue(g.no_points)
        g.handle_host_command("__host__","return_lobby",{})
        g.handle_host_command("__host__","start",{})
        self.assertEqual(g.health,[65]*3)

    def test_investigation_no_private_clues_on_public_projection(self):
        g,ps=self.game(LooseEndsGame)
        self.assertNotIn("solution",str(g.project_for_presentation()))
        for p in ps:
            for clue in g.evidence[p]:
                self.assertNotIn(clue[2],str(g.project_for_host()))
            self.send(g,p,"share")
        g.tick();self.assertEqual(len(g.revealed),7)
        answer=":".join(map(str,g.solution))
        for p in ps:self.send(g,p,answer)
        g.tick()
        self.assertTrue(all(g.players[p].score==480 for p in ps))

    def test_deal_actual_reciprocal_transfer_and_sealed_auction(self):
        g,ps=self.game(DealRoomGame)
        for p in ps:self.send(g,p,"hold")
        g.tick()
        price=g.prices[0]
        self.send(g,ps[0],f"offer:{ps[1]}:0");self.send(g,ps[1],f"accept:{ps[0]}:0")
        for p in ps[2:]:self.send(g,p,"pass")
        g.tick()
        self.assertEqual(g.holdings[ps[0]][0],0)
        self.assertEqual(g.holdings[ps[1]][0],2)
        self.assertEqual(g.cash[ps[0]],100+price);self.assertEqual(g.cash[ps[1]],100-price)
        bids=[x["id"] for x in g.choices(ps[0]) if x["id"].startswith("bid:")]
        self.send(g,ps[0],bids[-1]);self.assertNotIn(bids[-1],str(g.project_for_host()))
        for p in ps[1:]:self.send(g,p,"pass")
        g.tick();self.assertEqual(g.phase,Phase.REVEAL)
        self.assertGreaterEqual(g.cash[ps[0]],0)

    def test_black_box_unique_test_and_correct_hypothesis(self):
        g,ps=self.game(BlackBoxGame)
        self.send(g,ps[0],"test:0:0")
        self.assertNotIn("test:0:0",[x["id"] for x in g.choices(ps[1])])
        self.assertEqual(g.tests[(0,0)],g.RULES[g.rule][1](0,0))
        for p in ps:self.send(g,p,"guess:"+str(g.rule))
        g.tick();self.assertEqual(g.players[ps[0]].score,275)
        self.assertEqual(g.players[ps[1]].score,300)

    def test_understaffed_handoff_wrong_order_disconnect(self):
        g,ps=self.game(UnderstaffedGame,3)
        t=g.tickets[0];p=next(p for p in ps if g.roles[p]=="Kitchen")
        wrong=(t["meal"]+1)%4
        self.send(g,p,f"1:0:{wrong}")
        self.assertEqual(t["step"],0)
        self.assertEqual(g.errors,1);self.assertEqual(g.choices(p),[])
        g.clock.advance(2000);self.send(g,p,f"1:0:{t['meal']}")
        self.assertEqual(t["step"],1)
        packer=next(p for p in ps if g.roles[p]=="Packing");g.set_player_connected(packer,False)
        self.send(g,p,f"1:1:{t['side']}")
        dispatch=next(p for p in ps if g.roles[p]=="Dispatch")
        self.send(g,dispatch,f"1:2:{t['dest']}")
        self.assertEqual(g.delivered,1);self.assertEqual(t["step"],3)

    def test_hive_mind_prediction_excludes_self(self):
        g,ps=self.game(HiveMindGame)
        for p,pick in zip(ps,["0","0","1","2"]):self.send(g,p,pick)
        self.assertNotIn("Secret incentive",str(g.project_for_presentation()))
        g.tick()
        for p,guess in zip(ps,["1","1","0","0"]):self.send(g,p,guess)
        g.tick();self.assertTrue(all(g.players[p].score>=200 for p in ps))

    def test_http_and_websocket_action_route(self):
        import tempfile
        from pathlib import Path
        from fastapi.testclient import TestClient
        from quippy.server.app import create_app
        with tempfile.TemporaryDirectory() as tmp:
            client=TestClient(create_app(base_dir=Path(tmp),enable_storage=False))
            self.assertEqual(client.get("/shared/action-board.js").status_code,200)
            self.assertIn('id="screen-action"',client.get("/play").text)
            self.assertEqual(len(client.get("/api/modes").json()["modes"]),21)
            room=client.post("/api/rooms",json={"mode":"black_box"}).json()
            code=room["room_code"]
            players=[client.post(f"/api/rooms/{code}/join",json={"name":f"P{i}"}).json() for i in range(3)]
            with client.websocket_connect(f"/ws/{code}?token={room['host_token']}") as host, client.websocket_connect(f"/ws/{code}?token={players[0]['token']}") as player:
                host.receive_json();player.receive_json()
                host.send_json({"v":1,"req_id":"start","type":"start","payload":{}})
                for _ in range(10):
                    m=host.receive_json()
                    if m.get("req_id")=="start":break
                self.assertTrue(m["ok"])
                for _ in range(10):
                    m=player.receive_json()
                    if m.get("type")=="state" and m["data"]["screen"]=="action":break
                state=m["data"];choice=state["action"]["choices"][0]
                payload={"serial":state["phaseSerial"],"revision":state["action"]["revision"],"target":choice["id"]}
                for req,expected in (("act",True),("replay",False)):
                    player.send_json({"v":1,"req_id":req,"type":"action","payload":payload})
                    for _ in range(10):
                        ack=player.receive_json()
                        if ack.get("req_id")==req:break
                    self.assertEqual(ack["ok"],expected)

if __name__=="__main__":unittest.main()
