"""Memory-conscious persistent native Pocket TTS, isolated from the game process."""
from __future__ import annotations

import atexit
import array
import math
import tempfile
import wave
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
_ACTIVE_MODEL = None
_FAILED_MODELS = set()
_EXPORT_FAILURES = set()
_FALLBACK_DIR = None
_FALLBACK_REFERENCES = OrderedDict()
_REFERENCE_REVISION = "short-state-v1"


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


def _memory_usage():
    """Exclude only clean reclaimable filesystem cache, not anonymous memory."""
    try:
        root = Path("/sys/fs/cgroup")
        limit = int((root / "memory.max").read_text().strip())
        current = int((root / "memory.current").read_text().strip())
        stats = dict(line.split() for line in (root / "memory.stat").read_text().splitlines())
        # Weight downloads and memory-mapped files can fill active_file as well as
        # inactive_file. They are clean file pages, reclaimable under cgroup pressure.
        clean_file = max(0, int(stats.get("file", 0)) - int(stats.get("shmem", 0))
                         - int(stats.get("file_dirty", 0)) - int(stats.get("file_writeback", 0))
                         - int(stats.get("unevictable", 0)))
        return limit, current, max(0, current-clean_file)
    except (OSError, ValueError):
        return None


def _watch_memory(proc):
    """Retire speech before hard OOM; record the actual non-reclaimable usage."""
    while proc.poll() is None:
        usage = _memory_usage()
        if usage is None:
            return
        limit, current, resident = usage
        if limit > 0 and resident > limit * .88:
            _LOG.warning("Native speech memory guard: resident=%d MiB total=%d MiB limit=%d MiB",
                         resident//1048576,current//1048576,limit//1048576)
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            return
        time.sleep(.05)


def _native_threads():
    """Use two threads where the service's actual CPU quota permits it."""
    try:
        explicit = int(os.environ.get("QUIPPY_NATIVE_TTS_THREADS", "0"))
        if explicit > 0:
            return min(2, explicit)
    except ValueError:
        pass
    try:
        quota, period = Path("/sys/fs/cgroup/cpu.max").read_text().split()
        if quota != "max":
            return min(2, max(1, int(quota)//int(period)))
    except (OSError, ValueError, ZeroDivisionError):
        pass
    return min(2, os.cpu_count() or 1)


def _env():
    return {**os.environ, "RAYON_NUM_THREADS": str(_native_threads()), "OMP_NUM_THREADS": "1"}


def _models():
    baseline = os.environ.get("QUIPPY_NATIVE_TTS_LANGUAGE", "").strip() or "english_18m_2026-10"
    # REFL is a reward-fine-tuned variant with the same parameter budget.
    # An explicit quality-model override permits testing the full English model.
    preferred = os.environ.get("QUIPPY_NATIVE_TTS_QUALITY_MODEL",
                               "english_18m_refl_2026-10" if baseline=="english_18m_2026-10" else baseline).strip()
    fallback = os.environ.get("QUIPPY_NATIVE_TTS_FALLBACK_LANGUAGE", "english_18m_2026-10").strip()
    return list(dict.fromkeys(x for x in (preferred, baseline, fallback) if x))



def _executable():
    executable = Path(os.environ["QUIPPY_NATIVE_TTS_PATH"]).resolve()
    if not executable.is_file():
        install(executable)
        _LOG.info("Installed verified native Pocket TTS on persistent storage")
    return executable


def _protect_child(proc):
    try:
        Path(f"/proc/{proc.pid}/oom_score_adj").write_text("500")
    except OSError:
        pass
    threading.Thread(target=_watch_memory, args=(proc,), daemon=True).start()


def _ensure_server(model):
    global _PROC, _PORT, _ACTIVE_MODEL
    if _PROC is not None and _PROC.poll() is None and _ACTIVE_MODEL == model:
        return True
    _stop()
    if not ready():
        return False
    try:
        executable = _executable()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            _PORT = sock.getsockname()[1]
        cmd = [str(executable), "serve", "--host", "127.0.0.1", "--port", str(_PORT),
               "--quantize", "--default-voice", "marius", "--language", model]
        _PROC = subprocess.Popen(cmd, env=_env(), stdin=subprocess.DEVNULL)
        _protect_child(_PROC)
        deadline = time.monotonic() + 55
        while time.monotonic() < deadline and _PROC.poll() is None:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{_PORT}/health", timeout=.5) as response:
                    if response.status == 200:
                        _ACTIVE_MODEL = model
                        _LOG.info("Native speech ready: model=%s threads=%d",model,_native_threads())
                        return True
            except (OSError, ValueError):
                time.sleep(.2)
        _LOG.warning("Native speech model %s did not become healthy",model)
    except (OSError, ValueError, RuntimeError, KeyError, StopIteration, tarfile.TarError):
        _LOG.warning("Native speech model %s could not start",model)
    _stop()
    return False


def _reference_excerpt(path, seconds=3.2):
    """Choose a speech-dense, pause-bounded window; do not alter the source recording.

    Mimics the upstream encoder's intended short prompt, with much less activation
    memory. Only normal PCM WAV references are accepted here.
    """
    with wave.open(str(path),"rb") as source:
        rate, width, channels = source.getframerate(), source.getsampwidth(), source.getnchannels()
        if width != 2 or channels != 1 or not 8000 <= rate <= 48000:
            raise ValueError("Expected mono 16-bit WAV reference")
        frames = source.readframes(min(source.getnframes(), rate*30))
    pcm = array.array("h",frames)
    if not pcm:
        raise ValueError("Empty reference audio")
    block=max(1,rate//20)
    energies=[math.sqrt(sum(v*v for v in pcm[i:i+block])/max(1,len(pcm[i:i+block])))
              for i in range(0,len(pcm),block)]
    window=max(1,round(seconds*20))
    if len(energies)>window:
        peak=max(energies)
        threshold=max(120,peak*.06)
        active=[int(v>=threshold) for v in energies]
        # Prefer several seconds of clear speech, with a quiet boundary if possible.
        start=max(range(len(energies)-window+1),key=lambda i:
                  (sum(active[i:i+window]) - 2*min(1,energies[i]/max(threshold,1))
                   - 2*min(1,energies[i+window-1]/max(threshold,1)), -i))
        pcm=pcm[start*block:(start+window)*block]
    output=io.BytesIO()
    with wave.open(output,"wb") as target:
        target.setnchannels(1);target.setsampwidth(2);target.setframerate(rate)
        target.writeframes(pcm.tobytes())
    return output.getvalue()


def _state_dir():
    override=os.environ.get("QUIPPY_NATIVE_VOICE_STATE_DIR","").strip()
    if override:
        return Path(override)
    return Path(os.environ["QUIPPY_NATIVE_TTS_PATH"]).resolve().parent/"speaker_states"


def _speaker_state(speaker, model, seconds=3.2):
    """Export each authorized prompt just once, out of process and with no running TTS.

    Upstream exported states are model-specific and tiny compared with cloning
    activations. Never persist raw recordings, or log their filename/content.
    """
    if not isinstance(speaker, Path) or speaker.suffix.lower()==".safetensors":
        return speaker
    try:
        data=_reference_excerpt(speaker,seconds)
        key=hashlib.sha256((_REFERENCE_REVISION+"|"+model).encode()+data).hexdigest()
        root=_state_dir()
        path=root/(key+".safetensors")
        if path.is_file() and 16<path.stat().st_size<=16*1024*1024:
            return path
        if (model,key) in _EXPORT_FAILURES:
            return None
        root.mkdir(parents=True,exist_ok=True,mode=0o700)
        _stop()
        with tempfile.TemporaryDirectory(prefix="quippy-voice-export-") as folder:
            reference=Path(folder)/"reference.wav"
            output=Path(folder)/"voice.safetensors"
            reference.write_bytes(data)
            proc=subprocess.Popen([str(_executable()),"export-voice",str(reference),str(output),
                                    "--language",model,"--quiet"],env=_env(),stdin=subprocess.DEVNULL,
                                   stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            _protect_child(proc)
            try:
                rc=proc.wait(timeout=45)
            except subprocess.TimeoutExpired:
                proc.kill();proc.wait()
                rc=-1
            if rc != 0 or not output.is_file() or not 16<output.stat().st_size<=16*1024*1024:
                _EXPORT_FAILURES.add((model,key))
                _LOG.warning("Private speaker-state export failed: model=%s",model)
                return None
            temporary=path.with_suffix(".tmp")
            try:
                temporary.write_bytes(output.read_bytes())
                temporary.chmod(0o600)
                os.replace(temporary,path)
            finally:
                temporary.unlink(missing_ok=True)
        # Bound the private cache; the five built-in/consented speakers use only a few MB.
        for obsolete in sorted(root.glob("*.safetensors"),key=lambda f:f.stat().st_mtime,reverse=True)[12:]:
            obsolete.unlink(missing_ok=True)
        _LOG.info("Private speaker state prepared: model=%s",model)
        return path
    except (OSError, ValueError, EOFError, wave.Error, RuntimeError, KeyError, StopIteration, tarfile.TarError):
        _LOG.warning("Private speaker-state preparation unavailable: model=%s",model)
        return None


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
    declared=struct.unpack("<I",raw[40:44])[0]
    if declared<1_000_000_000 and declared!=len(data):
        return None
    return raw[:4] + struct.pack("<I", len(raw) - 8) + raw[8:40] + struct.pack("<I", len(data)) + data


def _short_fallback_reference(speaker):
    global _FALLBACK_DIR
    stat=speaker.stat()
    key=(str(speaker.resolve()),stat.st_size,stat.st_mtime_ns)
    if key in _FALLBACK_REFERENCES:
        _FALLBACK_REFERENCES.move_to_end(key)
        return _FALLBACK_REFERENCES[key]
    if _FALLBACK_DIR is None:
        _FALLBACK_DIR=tempfile.TemporaryDirectory(prefix="quippy-voice-fallback-")
    path=Path(_FALLBACK_DIR.name)/(uuid.uuid4().hex+".wav")
    path.write_bytes(_reference_excerpt(speaker,2.0))
    _FALLBACK_REFERENCES[key]=path
    while len(_FALLBACK_REFERENCES)>6:
        _,old=_FALLBACK_REFERENCES.popitem(last=False)
        old.unlink(missing_ok=True)
    return path


def snapshot():
    """Safe operational metadata, without reference paths, samples or text."""
    usage=_memory_usage()
    return {"active_model":_ACTIVE_MODEL if _PROC is not None and _PROC.poll() is None else None,
            "preferred_models":_models(),"threads":_native_threads(),
            "backing_off":backing_off(),"memory_resident_mib":round(usage[2]/1048576) if usage else None,
            "memory_limit_mib":round(usage[0]/1048576) if usage else None}


def backing_off():
    return time.monotonic() < _BACKOFF_UNTIL


def synthesize(text, speaker):
    global _BACKOFF_UNTIL
    if not speaker:
        return None
    with _LOCK:
        # A short recovery pause beats switching to a robot voice mid-game.
        if backing_off():
            time.sleep(max(0.0,_BACKOFF_UNTIL-time.monotonic()))
        models=_models()
        for model in models:
            if model in _FAILED_MODELS:
                continue
            state=_speaker_state(speaker,model)
            # A conservative, reusable two-second direct encoding is the fallback if
            # exported state preparation was unsuccessful. Never send the long clip.
            if state is None and isinstance(speaker,Path):
                try:
                    state=_short_fallback_reference(speaker)
                except (OSError,ValueError,wave.Error,EOFError):
                    continue
            if state is None:
                continue
            if not _ensure_server(model):
                _FAILED_MODELS.add(model)
                continue
            try:
                with urllib.request.urlopen(_make_request(text,state),timeout=30) as response:
                    wav=_repair_streamed_wav(response.read(6*1024*1024+45))
                if wav:
                    return wav,"audio/wav"
                _LOG.warning("Native speech returned an invalid WAV: model=%s",model)
            except (OSError,ValueError,EOFError,http.client.HTTPException):
                _LOG.warning("Native speech request failed: model=%s",model)
            if _PROC is not None and _PROC.poll() is not None:
                _stop()
                if len(models)>1 and model!=models[-1]:
                    _FAILED_MODELS.add(model)
                continue
            # A single invalid clip is not proof that the model is unavailable.
            return None
        _BACKOFF_UNTIL=time.monotonic()+5
        if models:
            _FAILED_MODELS.discard(models[-1])
        return None
