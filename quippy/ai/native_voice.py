"""Memory-conscious persistent native Pocket TTS, isolated from the game process."""
from __future__ import annotations

import atexit
import io
import logging
import os
from pathlib import Path
import socket
import struct
import subprocess
import threading
import time
import urllib.parse
import urllib.request
import uuid

_LOG = logging.getLogger(__name__)
_LOCK = threading.Lock()
_PROC = None
_PORT = None
_BACKOFF_UNTIL = 0.0


def configured():
    return bool(os.environ.get("QUIPPY_NATIVE_TTS_PATH", "").strip())


def ready():
    return configured() and Path(os.environ["QUIPPY_NATIVE_TTS_PATH"]).is_file()


def _stop():
    global _PROC
    proc = _PROC
    _PROC = None
    if proc is not None and proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=2)


atexit.register(_stop)


def _watch_memory(proc):
    """Retire the voice process before it can take down the game server."""
    try:
        limit = int(Path("/sys/fs/cgroup/memory.max").read_text().strip())
        path = Path("/sys/fs/cgroup/memory.current")
    except (OSError, ValueError):
        return
    if limit <= 0:
        return
    while proc.poll() is None:
        try:
            if int(path.read_text().strip()) > limit * .87:
                _LOG.warning("Native speech worker reached the container memory safety threshold")
                proc.kill()
                return
        except (OSError, ValueError, ProcessLookupError):
            return
        time.sleep(.08)


def _ensure_server():
    global _PROC, _PORT, _BACKOFF_UNTIL
    if _PROC is not None and _PROC.poll() is None:
        return True
    if not ready() or time.monotonic() < _BACKOFF_UNTIL:
        return False
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        _PORT = sock.getsockname()[1]
    env = {**os.environ, "RAYON_NUM_THREADS": "1", "OMP_NUM_THREADS": "1"}
    cmd = [str(Path(os.environ["QUIPPY_NATIVE_TTS_PATH"]).resolve()), "serve",
           "--host", "127.0.0.1", "--port", str(_PORT), "--quantize", "--default-voice", "marius"]
    model = os.environ.get("QUIPPY_NATIVE_TTS_LANGUAGE", "").strip()
    if model:
        cmd.extend(["--language", model])
    try:
        _PROC = subprocess.Popen(cmd, env=env, stdin=subprocess.DEVNULL)
        threading.Thread(target=_watch_memory, args=(_PROC,), daemon=True).start()
        # Prefer losing the speech child, not the game server, in a hard cgroup OOM.
        try:
            Path(f"/proc/{_PROC.pid}/oom_score_adj").write_text("500")
        except OSError:
            pass
        deadline = time.monotonic() + 75
        while time.monotonic() < deadline and _PROC.poll() is None:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{_PORT}/health", timeout=.5) as response:
                    if response.status == 200:
                        return True
            except (OSError, ValueError):
                time.sleep(.2)
        _LOG.warning("Native Pocket TTS did not become healthy")
    except OSError:
        _LOG.warning("Native Pocket TTS could not start")
    _stop()
    _BACKOFF_UNTIL = time.monotonic() + 90
    return False


def _make_request(text, speaker):
    url = f"http://127.0.0.1:{_PORT}/tts"
    if isinstance(speaker, Path):
        boundary = uuid.uuid4().hex
        prefix = (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"text\"\r\n\r\n{text}\r\n"
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"voice_wav\"; filename=\"reference{speaker.suffix}\"\r\n"
            "Content-Type: application/octet-stream\r\n\r\n"
        ).encode()
        body = prefix + speaker.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
        headers = {"Content-Type": f"multipart/form-data; boundary={boundary}"}
    else:
        body = urllib.parse.urlencode({"text": text, "voice_url": speaker}).encode()
        headers = {"Content-Type": "application/x-www-form-urlencoded"}
    return urllib.request.Request(url, body, headers)


def _repair_streamed_wav(raw):
    # Rust's unseekable streaming WAV initially advertises a billion frames.
    if len(raw) <= 44 or not raw.startswith(b"RIFF") or raw[8:12] != b"WAVE" or raw[36:40] != b"data":
        return None
    data = raw[44:]
    if len(data) % 2 or len(data) > 6 * 1024 * 1024:
        return None
    return raw[:4] + struct.pack("<I", len(raw) - 8) + raw[8:40] + struct.pack("<I", len(data)) + data


def synthesize(text, speaker):
    global _BACKOFF_UNTIL
    if not speaker:
        return None
    with _LOCK:
        if not _ensure_server():
            return None
        try:
            with urllib.request.urlopen(_make_request(text, speaker), timeout=75) as response:
                wav = _repair_streamed_wav(response.read(6 * 1024 * 1024 + 45))
            return (wav, "audio/wav") if wav else None
        except (OSError, ValueError, EOFError):
            _LOG.warning("Native speech request failed")
            if _PROC is not None and _PROC.poll() is not None:
                _stop()
                _BACKOFF_UNTIL = time.monotonic() + 90
            return None
