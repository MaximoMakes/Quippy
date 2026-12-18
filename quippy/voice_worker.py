"""Dedicated CPU voice service. Default bind is loopback; use private networking or TLS."""
from __future__ import annotations
import asyncio
import hmac
import os
from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel
from quippy.ai.provider import synthesize_speech

class Speech(BaseModel):
    text: str
    voice: str = "custom"

def create_worker(key: str | None = None):
    secret = key or os.environ.get("QUIPPY_VOICE_WORKER_KEY","")
    if len(secret)<16:
        raise RuntimeError("Set QUIPPY_VOICE_WORKER_KEY to a random secret of at least 16 characters.")
    app=FastAPI(title="Quippy Voice Worker",docs_url=None,redoc_url=None,openapi_url=None)
    lock=asyncio.Lock()
    @app.get("/health")
    async def health():
        return {"status":"ok"}
    @app.post("/synthesize")
    async def synthesize(req:Speech,authorization:str=Header(default="")):
        if not hmac.compare_digest(authorization.encode(),("Bearer "+secret).encode()):
            raise HTTPException(401,"Unauthorized")
        if req.voice not in ("custom","quipity","sidekick","gamer","rfk") or not req.text.strip() or len(req.text)>400:
            raise HTTPException(400,"Invalid speech request")
        if lock.locked():
            raise HTTPException(503,"Voice worker busy")
        async with lock:
            audio=await asyncio.to_thread(synthesize_speech,req.text,voice=req.voice)
        if not audio:
            raise HTTPException(503,"Voice unavailable")
        return Response(audio[0],media_type=audio[1],headers={"Cache-Control":"no-store"})
    return app

def main():
    import uvicorn
    uvicorn.run(create_worker(),host=os.environ.get("QUIPPY_VOICE_WORKER_BIND","127.0.0.1"),port=int(os.environ.get("QUIPPY_VOICE_WORKER_PORT","8091")))

if __name__=="__main__":
    main()
