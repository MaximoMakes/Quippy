"""Loopback only. Ten six-player rooms with hosts and TVs; optional FFmpeg Flite load.
Run with PYTHONPATH=. python tools/benchmark_studio.py. No external voice requests.
"""

import asyncio, json, os, socket, subprocess, tempfile, time
from contextlib import AsyncExitStack
from pathlib import Path
import uvicorn, websockets
from quippy.server.app import create_app


def synth(scope, text):
    # Inputs are generated below, never user text.
    wav = subprocess.check_output(
        ["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", f"flite=text='{text}'", "-f", "wav", "-"]
    )
    assert wav.startswith(b"RIFF")
    return wav, "audio/wav"


async def bench(tmp, speech):
    os.environ["QUIPPY_VOICE_PREFETCH"] = "0"
    app = create_app(base_dir=Path(tmp), enable_storage=False)
    manager = app.state.manager
    cache = app.state.voice_cache
    pocket = os.environ.get("QUIPPY_BENCH_POCKET") == "1"
    if speech and pocket:
        from quippy.ai.provider import synthesize_speech

        def local_voice(scope, text):
            return synthesize_speech(text, voice="sidekick")

        # Exclude weight download and cold model load from transport timing.
        if not local_voice(None, "Ready to play."):
            raise RuntimeError("Local model failed to warm up")
        cache.scoped_synth = local_voice
    else:
        cache.scoped_synth = synth
    rooms = []
    for i in range(10):
        room, h, t = manager.create_room(
            ("understaffed", "absolute_cinema", "disaster_department")[i % 3],
            seed=i,
            ruleset="7.0-preview",
            narrator_voice="browser",
        )
        tokens = [h, t] + [manager.join_room(room.code, f"Person {j}")[0] for j in range(6)]
        rooms.append((room, tokens))
    server = uvicorn.Server(uvicorn.Config(app, log_level="error"))
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    task = asyncio.create_task(server.serve(sockets=[sock]))
    try:
        while not server.started:
            await asyncio.sleep(0.01)
        async with AsyncExitStack() as stack:
            hosts = []
            for room, tokens in rooms:
                for j, tok in enumerate(tokens):
                    ws = await stack.enter_async_context(
                        websockets.connect(
                            f"ws://127.0.0.1:{port}/ws/{room.code}?token={tok.token}", max_queue=512
                        )
                    )
                    await ws.recv()
                    if j == 0:
                        hosts.append(ws)
            if speech:
                cache.sync(
                    [
                        ((r.code, "local"), [f"Welcome to room {i} scene {j}" for j in range(6)])
                        for i, (r, _) in enumerate(rooms)
                    ]
                )

            async def request(ws, cmd):
                start = time.perf_counter()
                await ws.send(json.dumps(dict(type=cmd, req_id=cmd, payload={}, v=1)))
                while True:
                    event = json.loads(await ws.recv())
                    if event.get("req_id") == cmd:
                        assert event["ok"], event
                        return (time.perf_counter() - start) * 1000

            times = []
            for cmd in ["start"] + ["skip_phase"] * 11:
                times.extend(await asyncio.gather(*(request(w, cmd) for w in hosts)))
                await asyncio.sleep(0.08)
            if speech and pocket:
                for _ in range(100):
                    if cache.metrics["rendered"]:
                        break
                    await asyncio.sleep(0.05)
            metrics = cache.snapshot()
            print(
                json.dumps(
                    dict(
                        backend=("Pocket TTS" if pocket else "FFmpeg Flite") if speech else "muted",
                        sockets=80,
                        host_acks=len(times),
                        p95_loopback_ack_ms=round(sorted(times)[113], 2),
                        completed_clips=metrics["rendered"],
                        failed_clips=metrics["failed"],
                    )
                )
            )
            assert not speech or metrics["rendered"] and not metrics["failed"]
    finally:
        server.should_exit = True
        await task
        sock.close()


if __name__ == "__main__":
    for speech in (False, True):
        with tempfile.TemporaryDirectory() as d:
            asyncio.run(bench(d, speech))
