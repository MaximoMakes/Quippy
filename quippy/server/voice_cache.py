"""Bounded, ephemeral, room-scoped narration pre-renderer."""
from __future__ import annotations

import asyncio
import logging
import re
import time
from collections import OrderedDict
from typing import Callable

Audio = tuple[bytes, str]
Key = tuple[tuple, str]
_LOG = logging.getLogger(__name__)


def speech_text(text: str) -> str:
    # Mirror the browser's normalization so queued lines match actual requests.
    return re.sub(r"\s+", " ", re.sub(r"_+", " blank ", str(text or ""))).strip()[:400]


def readable(text: str) -> bool:
    return bool(text and text.strip() and not text.startswith("data:image/") and not text.startswith("[removed"))


def round_scope(room) -> tuple:
    game = room.game
    return (str(room.code), id(game), game.round_num, id(getattr(game,"matchups",None)), id(getattr(game,"final_entries",None)))


def cue_scope(room, voice: str) -> tuple:
    return (str(room.code), id(room.game), "cue", voice)


def reusable_scope(scope: tuple) -> bool:
    return len(scope) >= 2 and scope[-2] == "cue"


def future_lines(game, duo_speaker: str | None = None) -> list[str]:
    """Only accepted answers, in the exact order and wording used by the TV."""
    phase = game.phase.value
    if hasattr(game, "_narration_lines"):
        sequence=game._narration_lines() or []
        planned=[speech_text(line) for i,line in enumerate(sequence) if line and (not duo_speaker or duo_speaker==("sidekick" if i%2==0 else "quipity"))]
        if game.mode_id=="quippy_news" and getattr(game,"ruleset","original")=="7.0-preview" and (not duo_speaker or duo_speaker=="sidekick"):
            if phase=="answering":planned.extend(speech_text(x) for x in game.segments.values())
            if phase=="reveal":planned.extend(speech_text(x) for _,x in game.on_air[game.index+1:])
        # Cinema's completed acts are already final; pre-render them quietly while the next act is written.
        if game.mode_id=="absolute_cinema" and getattr(game,"ruleset","original")=="7.0-preview":
            # Accepted film lines only, never an unsubmitted draft. Preview
            # beats use a single narrator (the first voice in duo mode).
            if not duo_speaker or duo_speaker=="sidekick":
                if phase=="answering":
                    planned.extend(speech_text(r["text"]) for f in game.films for r in f["lines"] if r["kind"] in ("opening","rescue","closing"))
                elif phase=="reveal" and game.stage==5:
                    planned.extend(speech_text(b["text"]) for b in game.beats[game.beat_index+1:] if b["text"])
        elif game.mode_id=="absolute_cinema" and phase=="answering":
            planned.extend(speech_text(line) for script in game.scripts for act in script["acts"] for line in act if line)
        return list(dict.fromkeys(planned))
    if phase == "prompt_writing":
        # Prepare submitted questions privately, before the assignments are made.
        # The round scope stays stable when the selected matchups are populated.
        return list(dict.fromkeys(speech_text(text) for text in getattr(game, "written_prompts", {}).values()))
    if phase not in ("introduction", "answering", "voting", "reveal", "final_answering", "final_voting"):
        return []
    lines = []
    def add_sequence(sequence):
        for i, line in enumerate(sequence):
            if not duo_speaker or duo_speaker == ("sidekick" if i % 2 == 0 else "quipity"):
                lines.append(line)
    if game.is_final_round():
        sequence = [game.final_prompt]
        for idx, entry in enumerate(game.final_entries):
            if not entry.hidden and readable(entry.answer):
                sequence.append(f"Option {idx + 1}: {entry.answer}")
        add_sequence(sequence)
    else:
        start = max(0, game.current_matchup_idx)
        if phase == "reveal":
            start += 1
        for match in game.matchups[start:]:
            sequence = [match.prompt]
            a, b = match.display_answers()
            # Keep the answer positions stable even when only B has arrived.
            if readable(a):
                sequence.append(f"Option A: {a}")
            if readable(b):
                if not duo_speaker or readable(a) or phase in ("voting", "reveal"):
                    sequence.append(f"Option B: {b}")
            add_sequence(sequence)
    return list(dict.fromkeys(speech_text(line) for line in lines if line))


class VoiceCache:
    """One CPU worker, live requests first, no persistent files.

    The event loop owns all queue and cache state. The only worker thread
    synthesizes a single line at a time. A live caller can join an active
    pre-render rather than rendering it twice.
    """
    def __init__(self, synth: Callable[[str], Audio | None], *, scoped_synth=None, max_bytes=24*1024*1024, max_jobs=72, ttl=180):
        self.synth = synth
        self.scoped_synth = scoped_synth
        self.max_bytes, self.max_jobs, self.ttl = max_bytes, max_jobs, ttl
        self.cache: OrderedDict[Key, tuple[float, Audio]] = OrderedDict()
        self.pending: OrderedDict[Key, None] = OrderedDict()
        self.urgent: OrderedDict[Key, asyncio.Future] = OrderedDict()
        self.desired: set[Key] = set()
        self.consumed: set[Key] = set()
        self.failed: dict[Key, float] = {}
        self.active: Key | None = None
        self.active_waiter: asyncio.Future | None = None
        self.bytes = 0
        self.metrics = dict(hits=0, joined=0, misses=0, busy=0, rendered=0, failed=0, discarded=0, render_seconds=0.0)
        self.wake = asyncio.Event()
        self.task: asyncio.Task | None = None

    def snapshot(self):
        m=dict(self.metrics)
        requests=m["hits"]+m["joined"]+m["misses"]+m["busy"]
        m.update(pending=len(self.pending),urgent=len(self.urgent),active=self.active is not None,
                 cache_bytes=self.bytes,cache_entries=len(self.cache),cache_limit=self.max_bytes,
                 cache_hit_rate=round(m["hits"]/requests,3) if requests else None,
                 mean_render_seconds=round(m["render_seconds"]/m["rendered"],3) if m["rendered"] else None)
        return m

    def _remove(self, key: Key):
        item = self.cache.pop(key, None)
        if item:
            self.bytes -= len(item[1][0])
        return item

    def _prune(self):
        now = time.monotonic()
        for key, (expires, _) in list(self.cache.items()):
            if expires <= now or key not in self.desired:
                self._remove(key)
        self.failed = {k: t for k, t in self.failed.items() if k in self.desired and t > now}
        self.consumed.intersection_update(self.desired)

    def sync(self, plans: list[tuple[tuple, list[str]]]):
        # Interleave rooms so a large party cannot monopolize pre-rendering.
        ordered = []
        for i in range(max((len(lines) for _, lines in plans), default=0)):
            for scope, lines in plans:
                if i < len(lines):
                    ordered.append((scope, lines[i]))
        ordered = list(dict.fromkeys(ordered))
        desired = set(ordered)
        if desired == self.desired and not self.pending and not any(t <= time.monotonic() for t in self.failed.values()) and not any(t <= time.monotonic() for t,_ in self.cache.values()):
            return
        self.desired = desired
        self._prune()
        self.pending = OrderedDict((k, None) for k in ordered if k not in self.cache
            and k not in self.consumed and k not in self.failed and k not in self.urgent
            and k != self.active)
        while len(self.pending) > self.max_jobs:
            self.pending.popitem(last=True)
        if self.pending:
            self._start()
            self.wake.set()

    def _start(self):
        if self.task is None or self.task.done():
            self.task = asyncio.create_task(self._worker())

    async def get(self, scope: tuple, text: str) -> tuple[Audio | None, str]:
        key = (scope, speech_text(text))
        self._prune()
        item = self.cache.get(key) if reusable_scope(scope) else self._remove(key)
        if item:
            if not reusable_scope(scope):
                self.consumed.add(key)
            self.metrics["hits"] += 1
            return item[1], "hit"
        if key == self.active:
            self.metrics["joined"] += 1
            if self.active_waiter is None:
                self.active_waiter = asyncio.get_running_loop().create_future()
            return await asyncio.shield(self.active_waiter), "joined"
        existing = self.urgent.get(key)
        if existing is not None:
            self.metrics["joined"] += 1
            return await asyncio.shield(existing), "joined"
        if len(self.urgent) >= 16:
            self.metrics["busy"] += 1
            return None, "busy"
        self.metrics["misses"] += 1
        self.pending.pop(key, None)
        waiter = asyncio.get_running_loop().create_future()
        self.urgent[key] = waiter
        self._start()
        self.wake.set()
        return await asyncio.shield(waiter), "miss"

    async def _worker(self):
        while True:
            if self.urgent:
                key, waiter = self.urgent.popitem(last=False)
            elif self.pending:
                key, _ = self.pending.popitem(last=False)
                waiter = None
            else:
                self.wake.clear()
                await self.wake.wait()
                continue
            self.active, self.active_waiter = key, waiter
            started=time.monotonic()
            try:
                audio = await asyncio.to_thread(self.scoped_synth, key[0], key[1]) if self.scoped_synth else await asyncio.to_thread(self.synth, key[1])
            except Exception:
                _LOG.exception("Narration pre-render failed")
                audio = None
            self.metrics["rendered"] += 1
            self.metrics["render_seconds"] += time.monotonic()-started
            if not audio:
                self.metrics["failed"] += 1
            elif key not in self.desired and self.active_waiter is None:
                self.metrics["discarded"] += 1
            waiter = self.active_waiter
            self.active, self.active_waiter = None, None
            reusable = reusable_scope(key[0])
            if waiter is not None:
                if key in self.desired and not reusable:
                    self.consumed.add(key)
                if not waiter.done():
                    waiter.set_result(audio)
            if key in self.desired and (waiter is None or reusable):
                if audio and len(audio[0]) <= self.max_bytes:
                    while self.cache and self.bytes + len(audio[0]) > self.max_bytes:
                        self._remove(next(iter(self.cache)))
                    self.cache[key] = (time.monotonic()+(1800 if reusable else self.ttl), audio)
                    self.bytes += len(audio[0])
                else:
                    self.failed[key] = time.monotonic()+30
            # Let live HTTP and websocket tasks run before choosing the next job.
            await asyncio.sleep(0)

    async def close(self):
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
        self.cache.clear()
        self.pending.clear()
        for future in [*self.urgent.values(), self.active_waiter]:
            if future is not None and not future.done():
                future.cancel()
        self.urgent.clear()
        self.desired.clear()
        self.consumed.clear()
        self.failed.clear()
        self.bytes = 0
