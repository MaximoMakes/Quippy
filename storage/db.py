"""SQLite persistence for optional player profiles, game history, Hall of Fame, and awards (Phase 12)."""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any


class QuippyStorage:
    def __init__(self, db_path: Path, enabled: bool = True) -> None:
        self.db_path = db_path
        self.enabled = enabled
        if self.enabled:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS player_stats (
                    name TEXT PRIMARY KEY,
                    games_played INTEGER NOT NULL DEFAULT 0,
                    wins INTEGER NOT NULL DEFAULT 0,
                    total_points INTEGER NOT NULL DEFAULT 0,
                    total_votes INTEGER NOT NULL DEFAULT 0,
                    best_score INTEGER NOT NULL DEFAULT 0,
                    updated_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS game_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    room_code TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    winner_name TEXT NOT NULL,
                    winner_score INTEGER NOT NULL,
                    players_json TEXT NOT NULL,
                    created_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS hall_of_fame (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    prompt TEXT NOT NULL,
                    answer TEXT NOT NULL,
                    author_name TEXT NOT NULL,
                    votes INTEGER NOT NULL,
                    points INTEGER NOT NULL,
                    mode TEXT NOT NULL,
                    created_at INTEGER NOT NULL
                );
                """
            )

    def record_game(
        self,
        room_code: str,
        mode: str,
        standings: list[dict[str, Any]],
        best_quip: dict[str, Any] | None = None,
    ) -> None:
        if not self.enabled or not standings:
            return
        now = int(time.time())
        ordered = sorted(standings, key=lambda s: -int(s.get("score", 0)))
        winner = ordered[0]
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO game_history (room_code, mode, winner_name, winner_score, players_json, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (room_code, mode, str(winner["name"]), int(winner["score"]), json.dumps(ordered), now),
            )
            for idx, row in enumerate(ordered):
                name = str(row["name"])
                score = int(row.get("score", 0))
                votes = int(row.get("votes", 0))
                is_win = 1 if idx == 0 else 0
                conn.execute(
                    """
                    INSERT INTO player_stats (name, games_played, wins, total_points, total_votes, best_score, updated_at)
                    VALUES (?, 1, ?, ?, ?, ?, ?)
                    ON CONFLICT(name) DO UPDATE SET
                        games_played = games_played + 1,
                        wins = wins + ?,
                        total_points = total_points + ?,
                        total_votes = total_votes + ?,
                        best_score = MAX(best_score, ?),
                        updated_at = ?
                    """,
                    (name, is_win, score, votes, score, now, is_win, score, votes, score, now),
                )
            if best_quip and best_quip.get("answer"):
                conn.execute(
                    "INSERT INTO hall_of_fame (prompt, answer, author_name, votes, points, mode, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        str(best_quip.get("prompt", "")),
                        str(best_quip.get("answer", "")),
                        str(best_quip.get("author", "")),
                        int(best_quip.get("votes", 0)),
                        int(best_quip.get("points", 0)),
                        mode,
                        now,
                    ),
                )

    def get_leaderboard(self, limit: int = 20) -> list[dict[str, Any]]:
        if not self.enabled:
            return []
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT name, games_played, wins, total_points, total_votes, best_score FROM player_stats ORDER BY total_points DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_hall_of_fame(self, limit: int = 20) -> list[dict[str, Any]]:
        if not self.enabled:
            return []
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT prompt, answer, author_name, votes, points, mode, created_at FROM hall_of_fame ORDER BY votes DESC, points DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def export_all(self) -> dict[str, Any]:
        return {
            "leaderboard": self.get_leaderboard(100),
            "hall_of_fame": self.get_hall_of_fame(100),
        }

    def clear_all(self) -> None:
        if not self.enabled:
            return
        with self._connect() as conn:
            conn.executescript(
                "DELETE FROM player_stats; DELETE FROM game_history; DELETE FROM hall_of_fame;"
            )


def compute_awards(standings: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Compute Phase 12 post-game awards from final standings."""
    if not standings:
        return []
    ordered = sorted(standings, key=lambda s: -int(s.get("score", 0)))
    awards = [
        {
            "title": "Certified Comedian",
            "winner": str(ordered[0]["name"]),
            "reason": f"Highest score ({ordered[0].get('score', 0)} pts)",
        }
    ]
    most_aud = max(standings, key=lambda s: int(s.get("audience_votes", 0)))
    if int(most_aud.get("audience_votes", 0)) > 0:
        awards.append(
            {
                "title": "The People's Champion",
                "winner": str(most_aud["name"]),
                "reason": f"Most audience votes ({most_aud['audience_votes']})",
            }
        )
    if len(ordered) >= 2:
        awards.append(
            {
                "title": "Criminally Underrated",
                "winner": str(ordered[-1]["name"]),
                "reason": "Deserved more love from the crowd",
            }
        )
    return awards
