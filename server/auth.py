"""Cryptographic session tokens, role permissions, and rate limiting (Phase 2)."""

from __future__ import annotations

import secrets
import time
from dataclasses import dataclass, field

from quippy.core.types import PlayerId, Role, RoomCode, SpectatorId


@dataclass
class SessionToken:
    token: str
    room_code: RoomCode
    role: Role
    actor_id: str  # PlayerId, SpectatorId, "__host__", or "__presentation__"
    created_ms: int


class TokenStore:
    def __init__(self) -> None:
        self._tokens: dict[str, SessionToken] = {}

    def issue(self, room_code: RoomCode, role: Role, actor_id: str) -> SessionToken:
        tok = secrets.token_urlsafe(24)
        st = SessionToken(
            token=tok,
            room_code=room_code,
            role=role,
            actor_id=actor_id,
            created_ms=time.monotonic_ns() // 1_000_000,
        )
        self._tokens[tok] = st
        return st

    def verify(self, token: str, room_code: RoomCode | None = None) -> SessionToken | None:
        st = self._tokens.get(token)
        if not st:
            return None
        if room_code is not None and st.room_code != room_code:
            return None
        return st

    def revoke_actor(self, room_code: RoomCode, actor_id: str) -> None:
        to_del = [
            k
            for k, v in self._tokens.items()
            if v.room_code == room_code and v.actor_id == actor_id
        ]
        for k in to_del:
            del self._tokens[k]

    def revoke_room(self, room_code: RoomCode) -> None:
        to_del = [k for k, v in self._tokens.items() if v.room_code == room_code]
        for k in to_del:
            del self._tokens[k]


class RateLimiter:
    """Simple per-connection token bucket / sliding window limiter."""

    def __init__(self, max_events: int = 30, window_sec: float = 5.0) -> None:
        self.max_events = max_events
        self.window_sec = window_sec
        self._hits: dict[str, list[float]] = {}

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        cutoff = now - self.window_sec
        bucket = [t for t in self._hits.get(key, []) if t >= cutoff]
        if len(bucket) >= self.max_events:
            self._hits[key] = bucket
            return False
        bucket.append(now)
        self._hits[key] = bucket
        return True
