"""Optional dedicated voice worker, configured by the service administrator."""
from __future__ import annotations
import json
import logging
import os
import urllib.request
from urllib.parse import urlparse

_LOG = logging.getLogger(__name__)
MAX_AUDIO_BYTES = 4 * 1024 * 1024

def remote_config():
    url = os.environ.get("QUIPPY_VOICE_WORKER_URL","").strip().rstrip("/")
    key = os.environ.get("QUIPPY_VOICE_WORKER_KEY","").strip()
    parsed = urlparse(url)
    if not key or parsed.scheme not in ("https","http") or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        return None
    if parsed.scheme == "http" and parsed.hostname not in ("localhost","127.0.0.1","::1") and not parsed.hostname.endswith(".railway.internal"):
        return None
    return url,key

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def remote_speech(text,voice):
    config=remote_config()
    if not config:
        return None
    url,key=config
    try:
        req=urllib.request.Request(url+"/synthesize",data=json.dumps({"text":text[:400],"voice":voice}).encode(),
            headers={"Content-Type":"application/json","Authorization":"Bearer "+key},method="POST")
        with urllib.request.build_opener(NoRedirect()).open(req,timeout=90) as res:
            audio=res.read(MAX_AUDIO_BYTES+1)
            if res.headers.get_content_type()=="audio/wav" and 44<len(audio)<=MAX_AUDIO_BYTES and audio[:4]==b"RIFF" and audio[8:12]==b"WAVE":
                return audio,"audio/wav"
    except Exception:
        _LOG.warning("Remote voice worker unavailable; using configured fallback.")
    return None
