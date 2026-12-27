"""Unified single-port FastAPI + WebSocket game server (Phase 2, Phase 3 & Cloud Deploy)."""

from __future__ import annotations

import asyncio
import json
import os
import socket
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from quippy.content.manager import ContentManager
from quippy.core.modifiers import MODIFIERS
from quippy.core.types import PlayerId, Role, SpectatorId
from quippy.ai.provider import LocalVoiceTTSConfig, is_pocket_tts_ready, synthesize_speech
from quippy.ai import native_voice
from quippy.ai.remote import remote_config, remote_speech
from quippy.storage.db import QuippyStorage
from quippy.paths import package_dir, runtime_root, prepare_packs
from .auth import RateLimiter
from .qr import qr_svg
from .rooms import RoomManager
from .voice_cache import VoiceCache, future_lines, round_scope, cue_scope, speech_text
from .narrator_lines import NARRATOR_LINES, CUE_ORDER
from .narrator_lines import REACTIONS
from .static_voice import StaticVoice, is_static, static_scope

MAX_WS_PAYLOAD_BYTES = 256 * 1024  # 256 KB

VOICE_CUES = ("lobby", "intro", "answering", "voting", "reveal", "landslide", "final", "winner")
MAX_VOICE_CLIP_BYTES = 5 * 1024 * 1024
ALLOWED_AUDIO_MIME_TO_EXT = {
    "audio/webm": ".webm",
    "audio/ogg": ".ogg",
    "audio/mpeg": ".mp3",
    "audio/mp3": ".mp3",
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "audio/wave": ".wav",
    "audio/mp4": ".m4a",
}
EXT_TO_MIME = {v: k for k, v in ALLOWED_AUDIO_MIME_TO_EXT.items()}
EXT_TO_MIME[".mp3"] = "audio/mpeg"
EXT_TO_MIME[".wav"] = "audio/wav"



def process_rss_mb():
    try:
        for line in Path("/proc/self/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                return round(int(line.split()[1])/1024,1)
    except (OSError,ValueError):
        pass
    return None


def detect_lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 80))
            ip = s.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
    except Exception:
        pass
    try:
        hostname_ips = socket.gethostbyname_ex(socket.gethostname())[2]
        for ip in hostname_ips:
            if not ip.startswith("127."):
                return ip
    except Exception:
        pass
    return "127.0.0.1"


def resolve_public_base_url(request: Request, lan_ip: str, port: int) -> str:
    """Resolve the externally reachable base URL for QR codes (proxy/TLS-aware)."""
    override = os.environ.get("QUIPPY_PUBLIC_URL", "").strip().rstrip("/")
    if override:
        return override

    fwd_host = (request.headers.get("x-forwarded-host") or "").split(",")[0].strip()
    fwd_proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
    host_hdr = (request.headers.get("host") or "").split(",")[0].strip()

    if fwd_host:
        proto = fwd_proto if fwd_proto in ("http", "https") else "https"
        return f"{proto}://{fwd_host}"

    # If served over a public hostname (not localhost/127.0.0.1/0.0.0.0/testserver)
    hostname = host_hdr.split(":")[0].lower()
    if host_hdr and hostname not in ("localhost", "127.0.0.1", "0.0.0.0", "testserver"):
        proto = fwd_proto if fwd_proto in ("http", "https") else request.url.scheme
        return f"{proto}://{host_hdr}"

    return f"http://{lan_ip}:{port}"


class CreateRoomReq(BaseModel):
    mode: str = "classic"
    ruleset: str = "original"
    pack: str = "classic_comedy"
    include_mature: bool = False
    narrator: str = "custom"


class JoinRoomReq(BaseModel):
    name: str
    spectator: bool = False


class SpeakReq(BaseModel):
    text: str
    cue: str = ""
    room: str = ""
    token: str = ""
    voice: str = "custom"


class VoiceSessionReq(BaseModel):
    room: str
    token: str
    voice: str
    pace: bool = False


class NarrationDoneReq(BaseModel):
    room: str
    token: str
    serial: int


def create_app(
    base_dir: Path | None = None,
    port: int = 8080,
    bind_host: str = "0.0.0.0",
    enable_storage: bool = True,
) -> FastAPI:
    pkg_dir = package_dir()
    root_dir = Path(base_dir).resolve() if base_dir is not None else runtime_root()
    packs_dir = prepare_packs(root_dir, seed=base_dir is None)
    web_dir = pkg_dir / "web"
    env_db = os.environ.get("QUIPPY_DB_PATH", "").strip()
    db_path = Path(env_db) if env_db else (root_dir / "data" / "quippy.db")

    content = ContentManager(packs_dir)
    voice_dir = db_path.parent / "voice_cues"
    voice_dir.mkdir(parents=True, exist_ok=True)
    default_voice_dir = pkg_dir / "assets" / "default_voice_cues"
    storage = QuippyStorage(db_path, enabled=enable_storage)
    manager = RoomManager(content=content, storage=storage)
    limiter = RateLimiter(max_events=60, window_sec=5.0)
    standard_audio = StaticVoice(db_path.parent / "standard_voice", base_dir)
    boot_wall, boot_cpu = time.monotonic(), time.process_time()

    def render_voice(text, voice="custom"):
        if remote_config():
            audio = remote_speech(text, voice)
            if audio is not None or os.environ.get("QUIPPY_VOICE_WORKER_FALLBACK","1") == "0":
                return audio
        cfg = LocalVoiceTTSConfig.from_env()
        synth = lambda: synthesize_speech(text, base_dir=base_dir, config=cfg, voice=voice)
        # External endpoints may change voice/model independently; do not persist their output.
        return synth() if cfg.is_configured or remote_config() else standard_audio.render(voice,text,synth)

    voice_cache = VoiceCache(render_voice, scoped_synth=lambda scope, text: render_voice(text, scope[-1]),
                             max_bytes=96*1024*1024, max_jobs=160)
    voice_prefetch_enabled = os.environ.get("QUIPPY_VOICE_PREFETCH", "1") != "0"

    previous_voice_plan = None
    previous_voice_refresh = 0.0
    def refresh_voice_queue():
        nonlocal previous_voice_plan, previous_voice_refresh
        if not voice_prefetch_enabled:
            return
        if not (remote_config() or is_pocket_tts_ready(base_dir=base_dir) or LocalVoiceTTSConfig.from_env().is_configured):
            return
        signature = tuple((room.code,id(room.game),getattr(room.game,"state_version",0),room.narrator_voice)
                          for room in manager.rooms.values() if room.presentation_token in room.sockets)
        now=time.monotonic()
        if signature==previous_voice_plan and now-previous_voice_refresh<2:
            return
        previous_voice_plan, previous_voice_refresh=signature,now
        plans = []
        cue_plans = {}
        for room in manager.rooms.values():
            if room.presentation_token not in room.sockets:
                continue
            voices = ("sidekick", "quipity") if room.narrator_voice == "duo" else (room.narrator_voice,)
            for voice in voices:
                if voice not in NARRATOR_LINES:
                    continue
                bank = NARRATOR_LINES[voice]
                cues = [speech_text(bank[cue]) for cue in CUE_ORDER
                        if not (voice == "custom" and cue != "answering" and _find_cue_file(cue))]
                if voice == voices[-1]:
                    cues += list(REACTIONS)
                cue_plans.setdefault(voice, cues)
                if room.game.phase.value not in ("lobby", "winner_celebration"):
                    lines = future_lines(room.game, duo_speaker=voice if len(voices)>1 else None)
                    plans.append((round_scope(room) + (voice,), lines))
        # One copy of each standard line per speaker across all rooms. The
        # scheduler interleaves active-room prompt plans with reusable cues.
        voice_cache.sync(plans + [(static_scope(voice), cues) for voice,cues in cue_plans.items()])

    async def _tick_loop() -> None:
        last_prompt_mode_timer = {}
        while True:
            await asyncio.sleep(0.25)
            for room in list(manager.rooms.values()):
                prev_ver = getattr(room.game, "state_version", 0)
                if room.presentation_token not in room.sockets:
                    room.game.set_narration_enabled(False)
                room.game.tick()
                timer_changed = False
                timer = (id(room.game), room.game.phase_serial, room.game.remaining_ms() // 1000)
                timer_changed = last_prompt_mode_timer.get(room.code) != timer
                last_prompt_mode_timer[room.code] = timer
                if getattr(room.game, "state_version", 0) != prev_ver or timer_changed:
                    await manager.broadcast_room(room)
            refresh_voice_queue()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        task = asyncio.create_task(_tick_loop())
        try:
            yield
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            await voice_cache.close()

    app = FastAPI(title="Quippy 4.0-5.5", version="5.5.0", lifespan=lifespan)
    app.state.voice_cache = voice_cache
    app.state.manager = manager
    app.state.content = content
    app.state.storage = storage
    app.state.port = port
    app.state.bind_host = bind_host

    if (web_dir / "shared").exists():
        app.mount("/shared", StaticFiles(directory=str(web_dir / "shared")), name="shared")

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "version": "5.5.0"}

    @app.get("/", response_class=HTMLResponse)
    async def main_menu_page() -> HTMLResponse:
        html_path = web_dir / "menu" / "index.html"
        return HTMLResponse(html_path.read_text(encoding="utf-8"))

    @app.get("/presentation", response_class=HTMLResponse)
    async def presentation_page() -> HTMLResponse:
        html_path = web_dir / "presentation" / "index.html"
        return HTMLResponse(html_path.read_text(encoding="utf-8"))

    @app.get("/play", response_class=HTMLResponse)
    async def player_page() -> HTMLResponse:
        html_path = web_dir / "player" / "index.html"
        return HTMLResponse(html_path.read_text(encoding="utf-8"))

    @app.get("/host", response_class=HTMLResponse)
    async def host_page() -> HTMLResponse:
        html_path = web_dir / "host" / "index.html"
        return HTMLResponse(html_path.read_text(encoding="utf-8"))

    @app.get("/api/qr.svg")
    async def get_qr(url: str = Query(..., min_length=1, max_length=180)) -> Response:
        svg = qr_svg(url)
        return Response(content=svg, media_type="image/svg+xml")

    @app.get("/api/modes")
    async def list_modes() -> dict[str, Any]:
        return {
            "modes": manager.registry.list_modes(),
            "modifiers": [
                {"id": m.id, "name": m.name, "description": m.description, "compatible_modes": list(m.compatible_modes)}
                for m in MODIFIERS.values()
            ],
        }

    @app.get("/api/packs")
    async def list_packs(include_mature: bool = False) -> dict[str, Any]:
        return {"packs": content.list_packs(include_mature=include_mature), "total": content.total_prompt_count()}

    @app.post("/api/rooms")
    async def create_room(req: CreateRoomReq, request: Request) -> dict[str, Any]:
        if manager.registry.get(req.mode, req.ruleset) is None:
            raise HTTPException(status_code=400, detail="Unknown game mode or unavailable ruleset.")
        if req.narrator not in ("custom", "gamer", "rfk", "quipity", "sidekick", "duo", "browser"):
            raise HTTPException(status_code=400, detail="Unknown narrator.")
        if req.mode == "classic" and not content.get_prompts_for_pack(req.pack, req.include_mature):
            raise HTTPException(status_code=400, detail="Choose an available Classic prompt theme.")
        room, host_tok, pres_tok = manager.create_room(mode_id=req.mode, pack_id=req.pack,
            include_mature=req.include_mature, narrator_voice=req.narrator, ruleset=req.ruleset)
        lan_ip = detect_lan_ip()
        base_url = resolve_public_base_url(request, lan_ip, port)
        return {
            "room_code": room.code,
            "host_token": host_tok.token,
            "presentation_token": pres_tok.token,
            "join_url": f"{base_url}/play?room={room.code}",
        }

    @app.post("/api/rooms/{code}/join")
    async def join_room(code: str, req: JoinRoomReq) -> dict[str, Any]:
        tok, err = manager.join_room(code, req.name, as_spectator=req.spectator)
        if not tok:
            raise HTTPException(status_code=400, detail=err or "Could not join room")
        room = manager.get_room(code)
        if room:
            await manager.broadcast_room(room)
        return {
            "token": tok.token,
            "role": tok.role.value,
            "actor_id": tok.actor_id,
            "room_code": tok.room_code,
        }

    @app.get("/api/diagnostics")
    async def diagnostics() -> dict[str, Any]:
        return {
            "lan_ip": detect_lan_ip(),
            "port": port,
            "bind_host": bind_host,
            "db_path": str(db_path),
            "active_rooms": len(manager.rooms),
            "total_prompts": content.total_prompt_count(),
            "packs": len(content.manifests),
            "storage_enabled": storage.enabled,
            "voice_performance": voice_cache.snapshot(),
            "standard_audio": standard_audio.snapshot(),
            "process_cpu_average_cores": round((time.process_time()-boot_cpu)/max(.001,time.monotonic()-boot_wall),3),
            "voice_threads": native_voice._native_threads() if native_voice.configured() else os.environ.get("QUIPPY_TTS_THREADS","auto"),
            "native_voice": native_voice.snapshot() if native_voice.configured() else None,
            "voice_backend": "remote" if remote_config() else "pocket-tts-native" if os.environ.get("QUIPPY_NATIVE_TTS_PATH") else "pocket-tts",
            "process_rss_mb": process_rss_mb(),
            "lan_security_note": "LAN HTTP sessions do not provide transport encryption; deploy behind TLS (Render/Fly/Railway/reverse proxy) for public internet hosting.",
        }


    def _find_cue_file(cue: str) -> tuple[Path, str] | None:
        if cue not in VOICE_CUES:
            return None
        for folder, source in ((voice_dir, "uploaded"), (default_voice_dir, "bundled")):
            if not folder.exists():
                continue
            for ext in (".webm", ".ogg", ".mp3", ".wav", ".m4a"):
                cand = folder / f"{cue}{ext}"
                if cand.exists() and cand.is_file():
                    return cand, source
        return None

    @app.get("/api/voice/cues")
    async def list_voice_cues() -> dict[str, Any]:
        cues_info: dict[str, Any] = {}
        for cue in VOICE_CUES:
            found = _find_cue_file(cue)
            if found:
                f, src = found
                cues_info[cue] = {
                    "exists": True,
                    "source": src,
                    "url": f"/api/voice/cues/{cue}",
                    "mime": EXT_TO_MIME.get(f.suffix.lower(), "audio/webm"),
                    "size": f.stat().st_size,
                }
            else:
                cues_info[cue] = {"exists": False, "url": None, "mime": None, "size": 0}
        return {
            "cues": cues_info,
            "tts_configured": LocalVoiceTTSConfig.from_env().is_configured or is_pocket_tts_ready(base_dir=base_dir),
            "pocket_tts_ready": is_pocket_tts_ready(base_dir=base_dir),
        }

    @app.post("/api/voice/cues/{cue}")
    async def upload_voice_cue(cue: str, request: Request) -> dict[str, Any]:
        if cue not in VOICE_CUES:
            raise HTTPException(status_code=400, detail=f"Invalid cue '{cue}'. Allowed: {', '.join(VOICE_CUES)}")
        req_ctype = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
        if req_ctype == "multipart/form-data":
            try:
                form = await request.form()
            except RuntimeError as exc:
                raise HTTPException(status_code=415, detail="Multipart uploads require python-multipart; send raw audio body instead.") from exc
            up_file = form.get("file")
            if up_file is None or not hasattr(up_file, "read"):
                raise HTTPException(status_code=400, detail="Missing 'file' field in multipart form.")
            raw_ctype = (getattr(up_file, "content_type", "") or "").split(";")[0].strip().lower()
            data = await up_file.read()
        else:
            raw_ctype = req_ctype
            data = await request.body()

        ext = ALLOWED_AUDIO_MIME_TO_EXT.get(raw_ctype)
        if not ext:
            raise HTTPException(status_code=415, detail=f"Unsupported audio MIME type: {raw_ctype or 'unknown'}")
        if not data:
            raise HTTPException(status_code=400, detail="Empty audio payload.")
        if len(data) > MAX_VOICE_CLIP_BYTES:
            raise HTTPException(status_code=413, detail="Audio clip exceeds 5 MB limit.")

        # Remove any prior format for this cue
        for old_ext in (".webm", ".ogg", ".mp3", ".wav", ".m4a"):
            old_p = voice_dir / f"{cue}{old_ext}"
            if old_p.exists():
                old_p.unlink()

        target = voice_dir / f"{cue}{ext}"
        target.write_bytes(data)
        return {
            "ok": True,
            "cue": cue,
            "url": f"/api/voice/cues/{cue}",
            "mime": raw_ctype,
            "size": len(data),
        }

    @app.get("/api/voice/cues/{cue}")
    async def get_voice_cue(cue: str) -> Response:
        if cue not in VOICE_CUES:
            raise HTTPException(status_code=400, detail="Invalid cue name.")
        found = _find_cue_file(cue)
        if not found:
            raise HTTPException(status_code=404, detail="Voice cue not recorded.")
        f, _src = found
        mime = EXT_TO_MIME.get(f.suffix.lower(), "audio/webm")
        return Response(
            content=f.read_bytes(),
            media_type=mime,
            headers={"Cache-Control": "no-store"},
        )

    @app.delete("/api/voice/cues/{cue}")
    async def delete_voice_cue(cue: str) -> dict[str, Any]:
        if cue not in VOICE_CUES:
            raise HTTPException(status_code=400, detail="Invalid cue name.")
        deleted = False
        for ext in (".webm", ".ogg", ".mp3", ".wav", ".m4a"):
            cand = voice_dir / f"{cue}{ext}"
            if cand.exists():
                cand.unlink()
                deleted = True
        return {"ok": True, "cue": cue, "deleted": deleted}

    @app.post("/api/voice/session")
    async def select_voice(req: VoiceSessionReq):
        room = manager.get_room(req.room)
        session = manager.tokens.verify(req.token, room.code) if room else None
        if not session or session.role != Role.PRESENTATION:
            raise HTTPException(status_code=403, detail="Invalid presentation session.")
        if req.voice not in ("custom", "gamer", "rfk", "quipity", "sidekick", "duo", "browser"):
            raise HTTPException(status_code=400, detail="Unknown narrator.")
        room.narrator_voice = req.voice
        prev = room.game.state_version
        room.game.set_narration_enabled(req.pace and req.token in room.sockets)
        if room.game.state_version != prev:
            await manager.broadcast_room(room)
        refresh_voice_queue()
        return {"voice": req.voice}

    @app.post("/api/voice/complete")
    async def narration_complete(req: NarrationDoneReq):
        room = manager.get_room(req.room)
        session = manager.tokens.verify(req.token, room.code) if room else None
        if not session or session.role != Role.PRESENTATION:
            raise HTTPException(status_code=403, detail="Invalid presentation session.")
        released = room.game.complete_narration(req.serial)
        if released:
            await manager.broadcast_room(room)
        return {"released": released}

    @app.post("/api/voice/speak")
    async def speak_voice(req: SpeakReq) -> Response:
        if req.voice not in ("custom", "gamer", "rfk", "quipity", "sidekick"):
            raise HTTPException(status_code=400, detail="Unknown server narrator.")
        if not req.text.strip() or len(req.text)>500:
            raise HTTPException(status_code=400, detail="Speech must contain 1–500 characters.")
        status = "direct"
        if req.voice in ("gamer", "rfk") and not req.room:
            raise HTTPException(status_code=403, detail="A game narration session is required.")
        if req.room:
            room = manager.get_room(req.room)
            session = manager.tokens.verify(req.token, room.code) if room else None
            if not session or session.role not in (Role.HOST, Role.PRESENTATION):
                raise HTTPException(status_code=403, detail="Invalid narration session.")
            if voice_prefetch_enabled:
                scope = static_scope(req.voice) if is_static(req.voice,req.text) else round_scope(room) + (req.voice,)
                # A persisted standard cue can bypass a busy neural worker entirely.
                synth = None
                if is_static(req.voice,req.text) and not remote_config() and not LocalVoiceTTSConfig.from_env().is_configured:
                    synth = await asyncio.to_thread(standard_audio.lookup,req.voice,req.text)
                if synth:
                    status = "disk"
                else:
                    synth, status = await voice_cache.get(scope, req.text)
            else:
                synth = await asyncio.to_thread(render_voice, req.text, req.voice)
        else:
            synth = await asyncio.to_thread(render_voice, req.text, req.voice)
        if synth is not None:
            audio_bytes, ctype = synth
            return Response(content=audio_bytes, media_type=ctype, headers={"Cache-Control": "no-store", "X-Quippy-Voice-Cache": status})
        cue_file = _find_cue_file(req.cue) if req.cue and req.cue != "answering" and req.voice == "custom" else None
        return Response(
            content=json.dumps({
                "fallback": "browser",
                "cue_url": f"/api/voice/cues/{req.cue}" if cue_file else None,
                "text": req.text,
            }),
            media_type="application/json",
            headers={"Cache-Control":"no-store","X-Quippy-Voice-Cache":"fallback"},
        )

    @app.get("/api/stats")
    async def get_stats() -> dict[str, Any]:
        return storage.export_all()

    @app.websocket("/ws/{room_code}")
    async def ws_endpoint(websocket: WebSocket, room_code: str, token: str = Query(...)) -> None:
        room = manager.get_room(room_code)
        st = manager.tokens.verify(token, room.code if room else None)
        if not room or not st:
            await websocket.close(code=4401, reason="Unauthorized or unknown room")
            return

        await websocket.accept()
        room.sockets[token] = websocket

        if st.role == Role.PLAYER and hasattr(room.game, "set_player_connected"):
            room.game.set_player_connected(PlayerId(st.actor_id), True)
        elif st.role == Role.SPECTATOR and hasattr(room.game, "set_spectator_connected"):
            room.game.set_spectator_connected(SpectatorId(st.actor_id), True)

        await websocket.send_json(
            {"v": 1, "type": "state", "data": manager.project_for_token(room, st)}
        )
        await manager.broadcast_room(room)

        try:
            while True:
                raw = await websocket.receive_text()
                if room.sockets.get(token) is not websocket:
                    await websocket.close(code=4001, reason="Session replaced")
                    break
                if len(raw.encode("utf-8")) > MAX_WS_PAYLOAD_BYTES:
                    await websocket.send_json(
                        {"v": 1, "type": "error", "code": "PAYLOAD_TOO_LARGE", "error": "Message too large."}
                    )
                    continue
                if not limiter.allow(token):
                    await websocket.send_json(
                        {"v": 1, "type": "error", "code": "RATE_LIMITED", "error": "Slow down!"}
                    )
                    continue

                try:
                    msg = json.loads(raw)
                except Exception:
                    await websocket.send_json(
                        {"v": 1, "type": "error", "code": "INVALID_JSON", "error": "Malformed JSON."}
                    )
                    continue

                req_id = msg.get("req_id")
                msg_type = str(msg.get("type", ""))
                if msg_type == "ping":
                    await websocket.send_json({"v": 1, "type": "pong", "req_id": req_id})
                    continue

                payload = msg.get("payload") if isinstance(msg.get("payload"), dict) else msg
                if msg_type == "react":
                    # Cosmetic only: relayed to the TV, never touches game state.
                    emoji = payload.get("emoji")
                    if st.role in (Role.PLAYER, Role.SPECTATOR) and emoji in ("😂", "🔥", "💀", "👏", "🍅"):
                        who = (room.game.players if st.role == Role.PLAYER else room.game.spectators).get(st.actor_id)
                        screen = room.sockets.get(room.presentation_token)
                        if who and screen:
                            try:
                                await screen.send_json({"v": 1, "type": "react", "emoji": emoji, "name": who.name})
                            except Exception:
                                pass
                    continue
                ok, err, code = manager.handle_ws_command(room, st, msg_type, payload)
                await websocket.send_json(
                    {
                        "v": 1,
                        "type": "ack",
                        "req_id": req_id,
                        "ok": ok,
                        "error": err,
                        "code": code,
                        "state_version": getattr(room.game, "state_version", 1),
                    }
                )
                if ok:
                    refresh_voice_queue()
                    await manager.broadcast_room(room)
                elif code in ("STALE_PHASE", "INVALID_PICK"):
                    await websocket.send_json({"v": 1, "type": "state", "data": manager.project_for_token(room, st)})
        except WebSocketDisconnect:
            pass
        finally:
            if room.sockets.get(token) is not websocket:
                return
            room.sockets.pop(token, None)
            if st.role == Role.PRESENTATION and token not in room.sockets:
                room.game.set_narration_enabled(False)
                refresh_voice_queue()
                await manager.broadcast_room(room)
            if st.role == Role.PLAYER and hasattr(room.game, "set_player_connected"):
                room.game.set_player_connected(PlayerId(st.actor_id), False)
                await manager.broadcast_room(room)
            elif st.role == Role.SPECTATOR and hasattr(room.game, "set_spectator_connected"):
                room.game.set_spectator_connected(SpectatorId(st.actor_id), False)

    return app
