# Quippy3 Phase 0 Baseline Technical Specification

## 1. Archive & Checksums
- **Archive**: `windows-amd64.zip` (`11,743,452` bytes)
  - SHA-256: `4144c8652cb043a1c8d1b1f92eb94b5aad4385b2476e59d10cb2995950a03f10`
- **Roadmap**: `Quippy-Development-Roadmap.md` (`38,518` bytes)
  - SHA-256: `2b5832810dffa5cb339b1d0509b68a84ac0b1dea2323b3bb9128ce3ad57278df`
- **Extracted File Inventory**: 40 files in `baseline/windows-amd64/` (full manifest in `docs/baseline-checksums.sha256`).
- **Authoritative Sources**:
  - `source/quiplash_lobby.pde` (2,943 lines) — authoritative Processing sketch.
  - `source/quiplash_lobby.java` (2,984 lines) — generated Java output from Processing (do not edit independently).
  - `data/index.html` (667 lines) — monolithic phone web client.
  - `data/prompts.txt` (26 lines) — default prompt pack (14 enabled, 12 `[OFF]`).

## 2. Architecture & Dependencies
- **Runtime**: Processing 4.5.7 (`core-4.5.7.jar`), JOGL/GlueGen 2.6.0, Kotlin stdlib 2.3.21, Jetty 9.3.6.v20151106 (`websocket-server`, `websocket-servlet`, `jetty-server`, `jetty-http`, `jetty-io`, `jetty-util`, `jetty-security`, `javax.servlet-api-3.1.0`), `processing.net` (`net.jar`), `webSockets.jar`, `zxing4p3.jar` + ZXing 3.3.2 (`core` & `javase`), `slf4j-api-1.7.13`, `antlr-2.7.7`, `annotations-13.0`.
- **Ports**: HTTP `8000` (serves `data/index.html` via raw `processing.net.Server` polling), WebSocket `8025` (`/game` via Jetty).
- **Coupling**: `draw()` drives HTTP polling, WebSocket queue draining (`incomingWS`), heartbeat timeouts (`checkConnections()`), game progression (`updateGame()`), and Java2D/JOGL rendering.
- **Bundled Assets**: No `data/audio/`, `data/music/`, or `data/prompts/` directories are present in `windows-amd64.zip` (audio/music/pack hooks exist in code, falling back to synthesized `javax.sound.sampled` beeps).

## 3. Game Phases & State Machine
Constants in `quiplash_lobby.pde`:
- `0` `LOBBY`: Players join, upload avatars, host configures rounds (`1–10`, default `2`), timer speed (`0=Short`, `1=Normal`, `2=Relaxed`), and prompt pack. Requires `>= 3` connected players and `>= 1` active prompt to start.
- `1` `ANSWERING`: Ring pairing (`matchups[i] = (in[i], in[(i+1)%N])`) gives every connected player 2 prompts, 2 players per prompt. Advances early when `allAnswered()` or when timer expires.
- `2` `VOTING`: Sequential head-to-head voting over `matchups[current]` (`current = 0 .. M-1`). Authors cannot vote on their own matchup. Advances when `allVoted()` or timer expires.
- `3` `REVEAL`: Displays votes, landslide confetti, audience winner, and awarded points for `6000 ms`. Advances to next matchup `VOTING`, or `SCORES` if `roundNum < totalRounds`, or `finishGame()`.
- `4` `SCORES`: Round scoreboard. Waits indefinitely for host `nextRound` or `endGame`.
- `5` `FINAL_ANSWERING` ("The Last Lash"): Triggered when `totalRounds >= 2 && roundNum == totalRounds`. All connected players answer the same `finalPrompt`.
- `6` `FINAL_VOTING`: Shuffled `finalEntries`. Players pick up to `maxPicks = eligibleCount >= 3 ? 2 : 1` non-self answers (or abstain). Audience picks 1 answer.
- `7` `FINAL_REVEAL`: Displays Last Lash results for `9500 ms`, then `finishGame()`.
- `8` `BEST_QUIP`: Displays highest-rated quip across the game (`8500 ms` or host `skipBestQuip`).
- `9` `DONE`: Final podium with confetti. Host `returnLobby` resets to `LOBBY` and promotes connected `AudienceMember`s to `Player`s.

## 4. Timing Options (Milliseconds)
| Preset | Index | `ANSWER` | `VOTE` | `FINAL_ANSWER` | `FINAL_VOTE` |
| --- | ---: | ---: | ---: | ---: | ---: |
| Short | 0 | 35,000 | 12,000 | 45,000 | 20,000 |
| Normal | 1 | 60,000 | 20,000 | 75,000 | 30,000 |
| Relaxed | 2 | 90,000 | 30,000 | 110,000 | 45,000 |

Fixed timers: `REVEAL_MS = 6000`, `FINAL_REVEAL_MS = 9500`, `BEST_QUIP_MS = 8500`, `WARN_MS = 5000`, `DISCONNECT_MS = 6000`, `REMOVE_MS = 30000`.

## 5. Scoring Formulas
- **Normal Round**:
  - `pointsPerVote = min(max(1, roundNum), 3) * 100` (R1: `100`, R2: `200`, R3+: `300`).
  - `earn = pointsPerVote * votes`.
  - **Landslide Bonus**: If `votesA + votesB >= 2` and `(votesA == 0 || votesB == 0)`, winner gets `+ pointsPerVote * 2` (`+200` R1, `+400` R2, `+600` R3+).
  - **Audience Bonus**: If `audVotesA > audVotesB` (or vice versa), majority choice gets `+100` (`AUDIENCE_BONUS`).
- **Final Round ("The Last Lash")**:
  - `pointsPerVote = max(200, min(roundNum, 3) * 100)` (`200` in R2, `300` in R3+).
  - Strict single audience favorite (`bestAud > 0 && bestAudCount == 1`) gets `+100`.
- **Best Quip**: Ranked by `(votes, landslide, votes/totalVoters, pointsEarned)` for `votes > 0`.

## 6. Prompt Format
- Plain text `.txt` files (`data/prompts.txt` and `data/prompts/*.txt`), one prompt per line.
- Blank lines and `#` comments are ignored; `[OFF] <text>` marks disabled prompts. Max length in editor: `120` chars.

## 7. WebSocket Protocol
- **Client -> Server** (all include client-generated `id`):
  `join` (`name`), `start`, `ping` (`screen`), `leave`, `answer` (`text`, `prompt`), `vote` (`pick`: `A`/`B`/`ABSTAIN`, `n`), `finalVote` (`picks`: `[idx]`, `abstain`, `n`), `customAvatar` (`data`), `clearAvatar`, `rounds` (`value`), `timerMode` (`value`), `selectPack` (`pack`, `fromEditor`), `nextRound`, `endGame`, `skipBestQuip`, `returnLobby`, `getPrompts`, `addPrompt` (`text`), `togglePrompt` (`index`), `deletePrompt` (`index`).
- **Server -> Client** (broadcast to all sockets with `"to": id`):
  - State payload (`screen`, `host`, `audience`, `paused`, `name`, `color`, `hasCustomAvatar`, `rounds`, `timerMode`, `roundNum`, `totalSecs`, `again`, `secs`, plus screen-specific `prompt`, `a`, `b`, `n`, `options`, `maxPicks`, `note`, `packs`, `activePack`).
  - `type: "prompts"` (`activePack`, `packs`, `list`).
  - Error/kick (`kicked`, `error`).

## 8. Host Controls
- **On-screen (Desktop)**: Left-click player card -> transfer host; Right/Shift-click -> kick; `SPACE` -> pause/resume; `R` -> rescan prompts; `M` -> mute music.
- **Phone (Host)**: Rounds stepper (`1–10`), Timer speed (`0–2`), Prompt pack selector, Prompt editor (add/toggle/delete), Start game, Next round / End game, Skip Best Quip, Return to lobby.

## 9. Known Defects & Security Issues
1. **Privacy Leak**: `sendWS()` broadcasts all messages to every WebSocket client; `index.html` filters by `msg.to !== myId`. Any client can inspect private prompts and host messages.
2. **Impersonation**: `id` is client-generated (`Math.random().toString(36).slice(2, 10)`), and `handleJoin` allows reclaiming any player silent for `> 2500ms` by matching `name` case-insensitively.
3. **Frame-Rate Coupling**: Networking, timers, and state transitions run inside Processing's `draw()` loop; cannot run headless.
4. **2-Player Deadlock on `allVoted()`**: `allVoted()` requires `eligibleVoters > 0`, so in a 2-player test game it never advances early.
5. **Answer Assignment Fallback Bug**: In `handleAnswer`, `if (m.a == p && m.ansA == null) m.ansA = text; else m.ansB = text;` lacks an explicit `else if (m.b == p && m.ansB == null)` guard.
6. **Legacy Prompt Quality**: `data/prompts.txt` has only 14 enabled prompts, including an inappropriate entry (`Jewish ppl be like:`), requiring curation before Phase 8 inclusion.
7. **Random Host Reassignment**: `ensureHost()` picks a random connected player on host disconnect rather than deterministic succession or host token recovery.

## 10. Technology Stack Decision (Phase 0)
- **Environment Audit**: `rustc`/`cargo` and `javac` are not installed on the target VM, and outbound package installation is disabled. `python3` (3.11.2) with `fastapi` (0.139.2), `uvicorn` (0.35.0), `websockets` (17.2), `pydantic` (2.13.5), `httpx` (0.23.3), `sqlite3`, `cryptography`, and `chromium` are pre-installed.
- **Decision**: Implement the modular backend in **Python 3.11 + FastAPI + Uvicorn + WebSockets + SQLite** and the three independent browser interfaces (Presentation, Player, Host) in **zero-CDN modular HTML5 / CSS3 / ES6+ JavaScript + Web Audio API**. This satisfies every architectural separation goal (pure headless core, authoritative server, single-port HTTP+WS, offline zero-dependency clients, reproducible tests).
