"""Persistent cache for developer-authored narration only, never arbitrary player text."""
from __future__ import annotations
import hashlib
import io
import os
import threading
import wave
from pathlib import Path
from importlib.metadata import version, PackageNotFoundError
from quippy.ai import provider, native_voice
from .narrator_lines import NARRATOR_LINES, REACTIONS
from .voice_cache import speech_text

MAX_CLIP = 2*1024*1024
STATIC_SLOTS = {voice: {**{speech_text(text):cue for cue,text in bank.items()},
                       **{speech_text(text):f"reaction_{i}" for i,text in enumerate(REACTIONS)}}
                for voice,bank in NARRATOR_LINES.items()}
STATIC_LINES = {voice:frozenset(slots) for voice,slots in STATIC_SLOTS.items()}

def is_static(voice, text):
    return speech_text(text) in STATIC_LINES.get(voice, ())

def static_scope(voice):
    return ("standard", "cue", voice)

class StaticVoice:
    def __init__(self, root: Path, base_dir=None):
        self.root = root
        self.base_dir = base_dir
        self.hits = self.writes = self.misses = 0
        self.lock = threading.Lock()
        self.enabled = os.environ.get("QUIPPY_STATIC_VOICE","1") != "0"
        self.revision = hashlib.sha256(Path(provider.__file__).read_bytes()+Path(native_voice.__file__).read_bytes()).hexdigest()
        try:
            self.model_version = version("pocket-tts")
        except PackageNotFoundError:
            self.model_version = "unknown"

    def _key(self, voice, text):
        # Stable slots: new model/settings overwrite old recordings instead of growing disk usage.
        slot = voice+"_"+STATIC_SLOTS[voice][text]
        values = [self.revision,self.model_version,voice,text,str(provider._speech_temperature()),str(provider._speech_steps()),
                  os.environ.get("QUIPPY_VOICE_CACHE_REVISION","1"), os.environ.get("QUIPPY_NATIVE_TTS_PATH",""), os.environ.get("QUIPPY_NATIVE_TTS_LANGUAGE",""), os.environ.get("QUIPPY_NATIVE_TTS_QUALITY_MODEL",""),
                  os.environ.get("QUIPPY_NATIVE_TTS_FALLBACK_LANGUAGE","")]
        if voice == "custom" or voice in provider.REFERENCE_NARRATORS:
            path=(provider.resolve_reference_voice_path(self.base_dir) or provider.resolve_voice_prompt_path(self.base_dir)) if voice == "custom" and os.environ.get("QUIPPY_NATIVE_TTS_PATH") else provider.resolve_voice_prompt_path(self.base_dir) if voice == "custom" else provider.resolve_narrator_reference(voice, self.base_dir)
            if path is not None:
                try:
                    stat=path.stat()
                    values.extend([str(stat.st_size),str(stat.st_mtime_ns)])
                except OSError:
                    pass
        fingerprint=hashlib.sha256("\0".join(values).encode()).hexdigest().encode()
        return self.root/(slot+".clip"), fingerprint

    @staticmethod
    def valid(audio):
        if not audio or audio[1]!="audio/wav" or not 44<len(audio[0])<=MAX_CLIP:
            return False
        try:
            with wave.open(io.BytesIO(audio[0]),"rb") as wav:
                return wav.getnframes()>0 and wav.getframerate()>0 and wav.getsampwidth()==2
        except (wave.Error,EOFError):
            return False

    def lookup(self, voice, text):
        text=speech_text(text)
        if not self.enabled or not is_static(voice,text):
            return None
        path, stamp=self._key(voice,text)
        try:
            with path.open("rb") as stream:
                marker=stream.read(64)
                raw=stream.read(MAX_CLIP+1)
            if marker==stamp and self.valid((raw,"audio/wav")):
                self.hits+=1
                return raw,"audio/wav"
        except OSError:
            pass
        return None

    def render(self, voice, text, synth):
        text=speech_text(text)
        if not self.enabled or not is_static(voice,text):
            return synth()
        with self.lock:
            cached=self.lookup(voice,text)
            if cached:
                return cached
            path, stamp=self._key(voice,text)
            self.misses+=1
            audio=synth()
            if self.valid(audio):
                try:
                    self.root.mkdir(parents=True,exist_ok=True)
                    temp=path.with_suffix(".tmp")
                    temp.write_bytes(stamp+audio[0])
                    os.replace(temp,path)
                    self.writes+=1
                except OSError:
                    pass
            return audio

    def snapshot(self):
        return {"enabled":self.enabled,"disk_hits":self.hits,"disk_misses":self.misses,
                "saved_clips":self.writes,"maximum_slots":sum(map(len,STATIC_LINES.values())),
                "maximum_clip_bytes":MAX_CLIP}
