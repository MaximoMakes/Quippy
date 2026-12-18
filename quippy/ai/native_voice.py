"""Memory-conscious persistent native Pocket TTS, isolated from the game process."""
from __future__ import annotations

import atexit
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hashlib
import http.client
import io
import platform
import tarfile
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
_REFERENCE_SERVER = None
_REFERENCES = OrderedDict()
_REFERENCE_KEYS = {}
_REFERENCE_LOCK = threading.Lock()


def configured():
    return bool(os.environ.get("QUIPPY_NATIVE_TTS_PATH", "").strip())


_ASSETS = {
    "x86_64": ("x86_64", "9abff0aa138a804e44052952d8c3bdaae247fb267ca8f4b83fe178897d1a0559"),
    "aarch64": ("aarch64", "2b9a727bffd86ea6d73370d675cbd91a7db118f11b7f5a60343c2d5da12b187a"),
}


def install(path: Path):
    """Install a pinned, checksum-verified binary, including on a persistent volume."""
    if path.is_file():
        return path
    arch, checksum = _ASSETS[platform.machine()]
    url = f"https://github.com/kyutai-labs/pocket-tts/releases/download/v4.0.1/pocket-tts-3.3.0-{arch}-unknown-linux-gnu.tar.gz"
    with urllib.request.urlopen(url, timeout=40) as response:
        data = response.read(20 * 1024 * 1024)
    if hashlib.sha256(data).hexdigest() != checksum:
        raise RuntimeError("Pocket TTS release checksum mismatch")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
            member = next(m for m in archive.getmembers() if Path(m.name).name == "pocket-tts" and m.isfile())
            tmp.write_bytes(archive.extractfile(member).read())
            tmp.chmod(0o755)
            os.replace(tmp, path)
        return path
    finally:
        tmp.unlink(missing_ok=True)


def ready():
    return configured() and (Path(os.environ["QUIPPY_NATIVE_TTS_PATH"]).is_file() or
                             os.environ.get("QUIPPY_NATIVE_TTS_INSTALL") == "1")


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
            current = int(path.read_text().strip())
            # Reclaimable inactive file cache is not process working-set memory.
            try:
                stats = dict(line.split() for line in Path("/sys/fs/cgroup/memory.stat").read_text().splitlines())
                current -= int(stats.get("inactive_file", 0))
            except (OSError, ValueError):
                pass
            if current > limit * .87:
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
    executable = Path(os.environ["QUIPPY_NATIVE_TTS_PATH"]).resolve()
    if not executable.is_file():
        try:
            install(executable)
            _LOG.info("Installed verified native Pocket TTS on persistent storage")
        except (OSError, ValueError, RuntimeError, KeyError, StopIteration, tarfile.TarError):
            _LOG.warning("Could not install the verified native Pocket TTS executable")
            _BACKOFF_UNTIL = time.monotonic() + 90
            return False
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        _PORT = sock.getsockname()[1]
    env = {**os.environ, "RAYON_NUM_THREADS": "1", "OMP_NUM_THREADS": "1"}
    cmd = [str(executable), "serve",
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


class _ReferenceHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        with _REFERENCE_LOCK:
            data = _REFERENCES.get(self.path)
        if data is None:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def _reference_url(speaker: Path) -> str:
    """A private loopback URL enables upstream's bounded speaker-state cache."""
    global _REFERENCE_SERVER
    stat = speaker.stat()
    key = (str(speaker.resolve()), stat.st_size, stat.st_mtime_ns)
    with _REFERENCE_LOCK:
        if _REFERENCE_SERVER is None:
            _REFERENCE_SERVER = ThreadingHTTPServer(("127.0.0.1", 0), _ReferenceHandler)
            threading.Thread(target=_REFERENCE_SERVER.serve_forever, daemon=True).start()
        route = _REFERENCE_KEYS.get(key)
        if route not in _REFERENCES:
            data = speaker.read_bytes()
            if not 1 <= len(data) <= 16 * 1024 * 1024:
                raise ValueError("Reference size outside permitted limits")
            route = "/" + uuid.uuid4().hex + speaker.suffix.lower()
            _REFERENCE_KEYS[key] = route
            _REFERENCES[route] = data
            while len(_REFERENCES) > 6:
                old, _ = _REFERENCES.popitem(last=False)
                for k, v in list(_REFERENCE_KEYS.items()):
                    if v == old:
                        del _REFERENCE_KEYS[k]
        else:
            _REFERENCES.move_to_end(route)
        return f"http://127.0.0.1:{_REFERENCE_SERVER.server_port}{route}"


def _make_request(text, speaker):
    url = f"http://127.0.0.1:{_PORT}/tts"
    if isinstance(speaker, Path):
        speaker = _reference_url(speaker)
    body = urllib.parse.urlencode({"text": text, "voice_url": speaker}).encode()
    return urllib.request.Request(url, body, {"Content-Type": "application/x-www-form-urlencoded"})


def _repair_streamed_wav(raw):
    # Rust's unseekable streaming WAV initially advertises a billion frames.
    if len(raw) <= 44 or not raw.startswith(b"RIFF") or raw[8:12] != b"WAVE" or raw[36:40] != b"data":
        return None
    data = raw[44:]
    declared = struct.unpack_from("<I", raw, 40)[0]
    # A finite-size WAV must not be repaired into a seemingly complete file.
    # Only the upstream's unseekable streaming sentinel may differ.
    if declared not in (len(data), 2000000000):
        return None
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
        except (OSError, ValueError, EOFError, http.client.HTTPException):
            _LOG.warning("Native speech request failed")
            if _PROC is not None and _PROC.poll() is not None:
                _stop()
                _BACKOFF_UNTIL = time.monotonic() + 90
            return None
