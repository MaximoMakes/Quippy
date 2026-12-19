"""Multi-room isolation, mode switching, and role-safe WebSocket routing (Phase 2)."""

from __future__ import annotations

import random
import string
from dataclasses import dataclass, field
from typing import Any

from fastapi import WebSocket

from quippy.content.manager import ContentManager
from quippy.core.classic import ClassicGame, ClassicSettings
from quippy.core.player_prompts import PlayerPromptGame
from quippy.core.show_modes import CourtGame, RelayGame, NewsGame
from quippy.core.clock import Clock, MonotonicClock
from quippy.core.mode import GameMode, ModeRegistry
from quippy.core.modes_extra import ALL_EXTRA_MODES
from quippy.core.modes_new import ALL_NEW_MODES
from quippy.core.modes_action import ALL_ACTION_MODES
from quippy.core.games import PREVIEW_MODES
from quippy.core.modifiers import validate_answer_for_modifiers, validate_modifier_selection
from quippy.core.types import Phase, PlayerId, Role, RoomCode, SpectatorId
from quippy.storage.db import QuippyStorage, compute_awards
from .auth import SessionToken, TokenStore


def build_default_registry() -> ModeRegistry:
    reg = ModeRegistry()
    reg.register(ClassicGame)
    reg.register(PlayerPromptGame)
    for cls in (CourtGame, RelayGame, NewsGame):
        reg.register(cls)
    for cls in (*ALL_EXTRA_MODES, *ALL_NEW_MODES, *ALL_ACTION_MODES):
        reg.register(cls)
    for cls in PREVIEW_MODES.values():
        reg.register_preview(cls)
    return reg


@dataclass
class RoomSession:
    code: RoomCode
    game: GameMode
    active_pack: str = "classic_comedy"
    include_mature: bool = False
    active_modifiers: list[str] = field(default_factory=list)
    recorded_finish: bool = False
    presentation_token: str = ""
    narrator_voice: str = "custom"
    custom_prompts: list[str] = field(default_factory=list)
    playlist: list[str] = field(default_factory=list)
    playlist_index: int = -1
    highlights: list[str] = field(default_factory=list)
    sockets: dict[str, WebSocket] = field(default_factory=dict)  # token -> WebSocket
    admin_log: list[dict[str, Any]] = field(default_factory=list)
    broadcasting: bool = False
    broadcast_pending: bool = False


class RoomManager:
    def __init__(
        self,
        content: ContentManager,
        storage: QuippyStorage,
        clock: Clock | None = None,
    ) -> None:
        self.content = content
        self.storage = storage
        self.clock: Clock = clock or MonotonicClock()
        self.tokens = TokenStore()
        self.registry = build_default_registry()
        self.rooms: dict[RoomCode, RoomSession] = {}

    def _gen_code(self) -> RoomCode:
        alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ"
        for _ in range(100):
            code = RoomCode("".join(random.choice(alphabet) for _ in range(4)))
            if code not in self.rooms:
                return code
        raise RuntimeError("Could not allocate room code")

    def create_room(
        self,
        mode_id: str = "classic",
        pack_id: str = "classic_comedy",
        code: RoomCode | None = None,
        seed: int | None = None,
        include_mature: bool = False,
        narrator_voice: str = "custom",
        ruleset: str = "original",
    ) -> tuple[RoomSession, SessionToken, SessionToken]:
        rc = code or self._gen_code()
        prompts = self.content.get_prompts_for_pack(pack_id, include_mature=include_mature)
        if ruleset != "original" and not self.registry.get(mode_id, ruleset):
            raise ValueError("Unavailable ruleset")
        if mode_id == "classic":
            game: GameMode = ClassicGame(rc, prompts=prompts, clock=self.clock, seed=seed)
        else:
            cls = self.registry.get(mode_id, ruleset) or ClassicGame
            if issubclass(cls, ClassicGame):
                game = cls(rc, prompts=prompts, clock=self.clock, seed=seed)
            else:
                game = cls(rc, clock=self.clock, seed=seed)  # type: ignore[call-arg]

        host_tok = self.tokens.issue(rc, Role.HOST, "__host__")
        pres_tok = self.tokens.issue(rc, Role.PRESENTATION, "__presentation__")
        session = RoomSession(code=rc, game=game, active_pack=pack_id, presentation_token=pres_tok.token,
                              include_mature=include_mature, narrator_voice=narrator_voice)
        self.rooms[rc] = session
        return session, host_tok, pres_tok

    def get_room(self, code: str) -> RoomSession | None:
        return self.rooms.get(RoomCode(code.upper().strip()))

    def switch_mode(self, code: RoomCode, mode_id: str, ruleset: str = "original") -> tuple[bool, str | None]:
        room = self.rooms.get(code)
        if not room:
            return False, "Room not found."
        if room.game.get_phase() != Phase.LOBBY:
            return False, "Can only switch modes in the lobby."
        cls = self.registry.get(mode_id, ruleset)
        if not cls:
            return False, f"Unknown mode or ruleset: {mode_id} / {ruleset}"

        # Preserve existing players
        old_players = list(getattr(room.game, "players", {}).values())
        if len(old_players)>cls.max_players:
            return False, f"This mode supports at most {cls.max_players} players."
        prompts = self.content.get_prompts_for_pack(room.active_pack, include_mature=room.include_mature)
        if issubclass(cls, ClassicGame):
            new_game: GameMode = cls(code, prompts=prompts, clock=self.clock)

        else:
            new_game = cls(code, clock=self.clock)  # type: ignore[call-arg]

        new_game.phase_serial = room.game.phase_serial + 1
        new_game.set_narration_enabled(room.game.narration_enabled)
        for p in old_players:
            np, _ = new_game.add_player(p.name, player_id=p.id)  # type: ignore[attr-defined]
            if np:
                np.is_host = p.is_host
                np.connected = p.connected
                np.custom_avatar_data = p.custom_avatar_data
                np.color_idx = p.color_idx
                np.avatar_color = p.avatar_color
                np.banned = p.banned
        new_game.spectators = dict(getattr(room.game, "spectators", {}))
        # IDs from earlier room membership may be non-contiguous.
        if hasattr(new_game, "_next_id_seq"):
            ids = [*new_game.players, *new_game.spectators]
            new_game._next_id_seq = max([new_game._next_id_seq] + [int(str(i).split("_")[-1])+1 for i in ids if str(i).split("_")[-1].isdigit()])
        room.game = new_game
        if mode_id == "classic" and room.custom_prompts and room.active_pack == "__room_custom__":
            new_game.set_prompts(room.custom_prompts)
        room.active_modifiers.clear()
        room.recorded_finish = False
        return True, None

    def set_pack(self, code: RoomCode, pack_id: str, include_mature: bool | None = None) -> tuple[bool, str | None]:
        room = self.rooms.get(code)
        if not room:
            return False, "Room not found."
        if room.game.get_phase() != Phase.LOBBY:
            return False, "Change the prompt pack in the lobby."
        mature = room.include_mature if include_mature is None else bool(include_mature)
        prompts = room.custom_prompts if pack_id == "__room_custom__" else self.content.get_prompts_for_pack(pack_id, include_mature=mature)
        if not prompts:
            return False, "Selected pack has no active prompts for this content setting."
        room.include_mature = mature
        room.active_pack = pack_id
        if isinstance(room.game, ClassicGame):
            room.game.set_prompts(prompts)
        return True, None

    def set_custom_prompts(self, room: RoomSession, raw: Any) -> tuple[bool, str | None]:
        if room.game.get_phase() != Phase.LOBBY or room.game.mode_id != "classic":
            return False, "Custom packs are for Classic Quippy in the lobby."
        if not isinstance(raw,list) or not 1 <= len(raw) <= 200 or any(not isinstance(x,str) for x in raw):
            return False, "Provide 1–200 text prompts."
        prompts = list(dict.fromkeys(" ".join(x.split()) for x in raw))
        if any(not x or len(x)>180 for x in prompts):
            return False, "Each prompt must be 1–180 characters."
        room.custom_prompts = prompts
        room.active_pack = "__room_custom__"
        room.game.set_prompts(prompts)
        return True,None

    def set_playlist(self, room: RoomSession, modes: Any) -> tuple[bool, str | None]:
        if room.game.get_phase() != Phase.LOBBY:
            return False,"Configure the playlist in the lobby."
        if not isinstance(modes,list) or len(modes)>12 or any(not isinstance(m,str) for m in modes):
            return False,"Select up to 12 games."
        for entry in modes:
            mode,_,ruleset=entry.partition("@")
            if not self.registry.get(mode,ruleset or "original"):
                return False,"Unavailable game or ruleset in playlist."
        room.playlist = list(modes)
        room.playlist_index = -1
        return True,None

    def playlist_issues(self,room,advance=False):
        count=len(room.game.connected_players())
        problems=[]
        for entry in room.playlist[max(0,room.playlist_index+int(advance)):]:
            mode,_,rule=entry.partition("@")
            cls=self.registry.get(mode,rule or "original")
            if not cls:
                problems.append(f"{mode} unavailable")
            elif count and not cls.min_players<=count<=cls.max_players:
                problems.append(f"{cls.display_name} needs {cls.min_players}–{cls.max_players} connected players")
            elif len(room.game.players)>cls.max_players:
                problems.append(f"{cls.display_name} has only {cls.max_players} seats including disconnected players")
        return problems

    def advance_playlist(self, room: RoomSession) -> tuple[bool,str|None]:
        if room.game.get_phase() not in (Phase.LOBBY,Phase.WINNER_CELEBRATION):
            return False,"Finish the game before advancing the playlist."
        if not room.playlist or room.playlist_index+1 >= len(room.playlist):
            return False,"Playlist complete."
        issues=self.playlist_issues(room,advance=True)
        if issues:return False," · ".join(issues)
        idx=room.playlist_index+1
        mode,_,ruleset=room.playlist[idx].partition("@")
        cls=self.registry.get(mode,ruleset or "original")
        count=len(room.game.connected_players())
        if not cls or (ruleset=="7.0-preview" and count and not cls.min_players<=count<=cls.max_players):
            return False,f"Next game requires {cls.min_players}–{cls.max_players} connected players." if cls else "Game unavailable."
        if len(room.game.players)>cls.max_players:
            return False,"Remove disconnected players in the lobby before switching."
        if room.game.get_phase()==Phase.WINNER_CELEBRATION:
            if getattr(room.game,"ruleset","original")=="7.0-preview":
                highlight=room.game.result_title
                mode_id=room.game.mode_id
                if mode_id=="understaffed":highlight=f"{room.game.total_recovered} rescued orders"
                elif mode_id=="absolute_cinema":highlight=f"{len(room.game.awards)} audience awards"
                elif mode_id=="deal_room":highlight=f"{len(room.game.log)} completed contracts"
                room.highlights=(room.highlights+[room.game.display_name+" · "+highlight])[-12:]
            result=room.game.handle_host_command("__host__","return_lobby",{})
            if not result.ok:
                return False,result.error
        ok,err=self.switch_mode(room.code,mode,ruleset or "original")
        if ok:
            room.playlist_index=idx
        return ok,err

    def set_modifiers(self, code: RoomCode, mod_ids: list[str]) -> tuple[bool, str | None]:
        room = self.rooms.get(code)
        if not room:
            return False, "Room not found."
        ok, err = validate_modifier_selection(room.game.mode_id, mod_ids)
        if not ok:
            return False, err
        room.active_modifiers = list(mod_ids)
        if isinstance(room.game, ClassicGame):
            room.game.active_modifiers = list(mod_ids)
        return True, None

    def join_room(
        self, code: str, name: str, as_spectator: bool = False
    ) -> tuple[SessionToken | None, str | None]:
        room = self.get_room(code)
        if not room:
            return None, "Room not found."
        game = room.game
        if as_spectator or game.get_phase() != Phase.LOBBY:
            spec, err = game.add_spectator(name)  # type: ignore[attr-defined]
            if not spec:
                return None, err
            tok = self.tokens.issue(room.code, Role.SPECTATOR, spec.id)
            return tok, None

        player, err = game.add_player(name)  # type: ignore[attr-defined]
        if not player:
            return None, err
        tok = self.tokens.issue(room.code, Role.PLAYER, player.id)
        return tok, None

    def project_for_token(self, room: RoomSession, st: SessionToken) -> dict[str, Any]:
        if st.role == Role.HOST:
            d = room.game.project_for_host()
            d["activePack"] = room.active_pack
            d["includeMature"] = room.include_mature
            d["packs"] = self.content.list_packs(include_mature=room.include_mature)
            if room.custom_prompts:
                d["packs"].append({"id":"__room_custom__","name":"Workshop pack","active":len(room.custom_prompts)})
            d["playlist"] = list(room.playlist)
            d["playlistIndex"] = room.playlist_index
            d["playlistIssues"] = self.playlist_issues(room,advance=True)
            d["highlights"] = list(room.highlights)
            d["modes"] = self.registry.list_modes()
            d["ruleset"] = getattr(room.game, "ruleset", "original")
            d["activeModifiers"] = list(room.active_modifiers)
            d["adminLog"] = room.admin_log[-20:]
            d["presentationToken"] = room.presentation_token
            d["narratorVoice"] = room.narrator_voice
            return d
        if st.role == Role.PRESENTATION:
            d = room.game.project_for_presentation()
            d["narratorVoice"] = room.narrator_voice
            if room.game.mode_id == "classic":
                manifest = self.content.manifests.get(room.active_pack)
                d["packName"] = "All Classic themes" if room.active_pack == "all" else "Workshop pack" if room.active_pack == "__room_custom__" else manifest.name if manifest else "Classic"
            d["activeModifiers"] = list(room.active_modifiers)
            if room.game.get_phase() == Phase.WINNER_CELEBRATION and not getattr(room.game, "no_points", False):
                standings = [
                    {
                        "name": p["name"],
                        "score": p["score"],
                        "votes": getattr(
                            getattr(room.game, "players", {}).get(p["id"]), "total_votes", 0
                        ),
                        "audience_votes": getattr(
                            getattr(room.game, "players", {}).get(p["id"]), "audience_votes", 0
                        ),
                    }
                    for p in d.get("players", [])
                ]
                d["awards"] = compute_awards(standings)
            return d
        if st.role == Role.SPECTATOR:
            return room.game.project_for_spectator(SpectatorId(st.actor_id))
        d = room.game.project_for_player(PlayerId(st.actor_id))
        if d.get("host") and d.get("screen") == "waiting":
            d["activePack"] = room.active_pack
            d["packs"] = self.content.list_packs(include_mature=room.include_mature)
            d["modes"] = self.registry.list_modes()
            d["ruleset"] = getattr(room.game, "ruleset", "original")
        return d

    async def broadcast_room(self, room: RoomSession) -> None:
        # A burst of independent actions can arrive while a snapshot is being
        # sent. Coalesce into the newest snapshot instead of competing sends.
        room.broadcast_pending = True
        if room.broadcasting:
            return
        room.broadcasting = True
        try:
            while room.broadcast_pending:
                room.broadcast_pending = False
                await self._broadcast_snapshot(room)
        finally:
            room.broadcasting = False

    async def _broadcast_snapshot(self, room: RoomSession) -> None:
        # Check if game just finished to record persistence
        if room.game.get_phase() == Phase.WINNER_CELEBRATION and not room.recorded_finish and not getattr(room.game,"no_points",False):
            room.recorded_finish = True
            players = getattr(room.game, "players", {})
            standings = [
                {
                    "name": p.name,
                    "score": p.score,
                    "votes": p.total_votes,
                    "audience_votes": p.audience_votes,
                }
                for p in players.values()
            ]
            pres = room.game.project_for_presentation()
            self.storage.record_game(
                room.code, room.game.mode_id, standings, pres.get("bestQuip")
            )
        elif room.game.get_phase() == Phase.LOBBY:
            room.recorded_finish = False

        dead_tokens = []
        for tok, ws in list(room.sockets.items()):
            st = self.tokens.verify(tok, room.code)
            if not st:
                dead_tokens.append((tok,ws))
                continue
            try:
                payload = self.project_for_token(room, st)
                await ws.send_json({"v": 1, "type": "state", "data": payload})
            except Exception:
                dead_tokens.append((tok,ws))

        for tok,ws in dead_tokens:
            if room.sockets.get(tok) is not ws:
                continue
            room.sockets.pop(tok,None)
            st=self.tokens.verify(tok,room.code)
            if st and st.role==Role.PLAYER:
                room.game.set_player_connected(PlayerId(st.actor_id),False)
            elif st and st.role==Role.PRESENTATION:
                room.game.set_narration_enabled(False)

    def handle_ws_command(
        self, room: RoomSession, st: SessionToken, cmd_type: str, payload: dict[str, Any]
    ) -> tuple[bool, str | None, str | None]:
        # Host-only room-level commands
        if st.role == Role.HOST or (
            st.role == Role.PLAYER
            and getattr(room.game, "players", {}).get(PlayerId(st.actor_id), None)
            and getattr(room.game, "players", {})[PlayerId(st.actor_id)].is_host
        ):
            if cmd_type == "set_custom_prompts":
                ok,err=self.set_custom_prompts(room,payload.get("prompts"))
                return ok,err,None if ok else "PACK_ERROR"
            if cmd_type=="start" and room.playlist_index>=0:
                issues=self.playlist_issues(room)
                if issues:return False," · ".join(issues),"PLAYLIST_SIZE"
            if cmd_type == "set_playlist":
                ok,err=self.set_playlist(room,payload.get("modes"))
                return ok,err,None if ok else "PLAYLIST_ERROR"
            if cmd_type == "advance_playlist":
                ok,err=self.advance_playlist(room)
                return ok,err,None if ok else "PLAYLIST_ERROR"
            if cmd_type == "switch_mode":
                ok, err = self.switch_mode(room.code, str(payload.get("mode", "classic")), str(payload.get("ruleset", "original")))
                if ok:
                    room.admin_log.append({"action": "switch_mode", "mode": payload.get("mode")})
                return ok, err, None if ok else "MODE_ERROR"
            if cmd_type == "select_pack":
                ok, err = self.set_pack(
                    room.code,
                    str(payload.get("pack", "classic_comedy")),
                    payload.get("include_mature"),
                )
                return ok, err, None if ok else "PACK_ERROR"
            if cmd_type == "set_modifiers":
                ok, err = self.set_modifiers(room.code, list(payload.get("modifiers", [])))
                return ok, err, None if ok else "MODIFIER_ERROR"

        if st.role == Role.HOST:
            res = room.game.handle_host_command("__host__", cmd_type, payload)
            if res.ok:
                room.admin_log.append({"action": cmd_type})
            return res.ok, res.error, res.code

        if st.role == Role.SPECTATOR:
            res = room.game.handle_spectator_command(SpectatorId(st.actor_id), cmd_type, payload)
            return res.ok, res.error, res.code

        if st.role == Role.PLAYER:
            # Check modifier constraints on answers
            if cmd_type == "answer" and room.active_modifiers:
                ok_mod, err_mod = validate_answer_for_modifiers(
                    str(payload.get("text", "")), room.active_modifiers
                )
                if not ok_mod:
                    return False, err_mod, "MODIFIER_CONSTRAINT"

            # Host-delegated commands if this player is the room host
            host_cmds = {
                "start",
                "configure",
                "pause",
                "resume",
                "extend_time",
                "skip_phase",
                "next_round",
                "end_game",
                "cancel_game",
                "restart_round",
                "return_lobby",
                "kick_player",
                "ban_player",
                "transfer_host",
                "hide_answer",
            }
            if cmd_type in host_cmds:
                res = room.game.handle_host_command(st.actor_id, cmd_type, payload)
                return res.ok, res.error, res.code

            res = room.game.handle_player_command(PlayerId(st.actor_id), cmd_type, payload)
            return res.ok, res.error, res.code

        return False, "Presentation clients are read-only.", "FORBIDDEN"
