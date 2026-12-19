# Quippy 4.0–5.5

Offline-first, local-network and cloud-ready multiplayer comedy party game platform.

## Repository layout

```text
quippy/
  ai/               Voice and AI provider
  core/             Game rules
  content/          Prompt pack loader
  server/           FastAPI and WebSockets
  storage/          Persistence
  web/              Browser interfaces
  assets/           Bundled voice recording, state and cues
  packs/            Bundled prompt packs
  cli.py            Canonical entry point
tools/              Voice setup and export
tests/              Regression tests
```

The root `cli.py` is a compatibility launcher only. Run `python -m quippy.cli` from the checkout root, or install with `python -m pip install .` and use `quippy`. The packaged resources are resolved relative to the installed module, not the shell's working directory. Built-in prompt packs are copied into the writable runtime `packs/` directory on first launch (missing files only). Existing custom packs and database files are not overwritten. For installed builds, runtime data defaults to the current working directory; set `QUIPPY_HOME` to choose a persistent directory. In a checkout it defaults to the repository root.

## Local Quick Start

```bash
# Diagnostics
python3 -m quippy.cli --diagnostics

# Start server (headless)
python3 -m quippy.cli --headless --port 8080

# Start server (custom bind IP)
python3 -m quippy.cli --bind 0.0.0.0 --port 8080
```

- **Presentation (TV / Projector)**: `http://localhost:8080/`
- **Phone / Player Join**: `http://<LAN_IP>:8080/play`
- **Private Host Dashboard**: `http://localhost:8080/host`
- **Health Check**: `GET /health`

## Online Deployment

### Render (Recommended One-Click Blueprint)
1. Push this `quippy/` directory to a GitHub/GitLab repository.
2. In Render, choose **New + -> Blueprint** and select your repository (`render.yaml` is detected automatically).
3. Render provisions the web service, `/health` check, and a 1 GB persistent disk at `/data` (`QUIPPY_DB_PATH=/data/quippy.db`).
4. Open your Render `https://...onrender.com` URL on a TV/browser; QR codes automatically use `https://` and your public Render hostname via `X-Forwarded-Proto` / `X-Forwarded-Host`.

### Docker / Railway / Fly.io
```bash
docker build -t quippy:5.5 .
docker run -p 8080:8080 -e PORT=8080 -v quippy_data:/data quippy:5.5
```
- **Railway**: Connect the repo or deploy the `Dockerfile`; Railway injects `PORT` automatically and routes TLS traffic.
- **Fly.io**: Run `fly launch` (detects `Dockerfile`), mount a volume at `/data` if you want persistent Hall of Fame/stats, and `fly deploy`.

### Environment Variables
| Variable | Default | Description |
| --- | --- | --- |
| `PORT` | `8080` | HTTP/WebSocket listen port (overridden by `--port`) |
| `QUIPPY_BIND` | `0.0.0.0` | Bind address (overridden by `--bind`) |
| `QUIPPY_HOME` | *(auto)* | Runtime directory for writable prompt packs and default database |
| `QUIPPY_DB_PATH` | `./data/quippy.db` | SQLite database file path (e.g. `/data/quippy.db`) |
| `QUIPPY_PUBLIC_URL` | *(auto)* | Optional explicit base URL override for QR codes |


## Custom Voice ("My Voice" Narrator & Voice-Cloning TTS)

1. **In-Browser Voice Recording (No extra software needed)**:
   - Open the **Host Dashboard** (`/host`) and scroll to **Custom Voice Studio**.
   - Click **Record** (or **Upload** a `.webm`, `.ogg`, `.mp3`, or `.wav` file) for each game cue (`lobby`, `intro`, `answering`, `voting`, `reveal`, `landslide`, `final`, `winner`).
   - On the **Presentation** screen (`/presentation`), select **Narrator: My Voice (Custom)** and click **Enable Audio**. Unrecorded cues use the local clone; if unavailable, My Voice shows an error and subtitles instead of using generic browser speech.
2. **Optional Local Voice-Cloning TTS Server**:
   - Run any OpenAI-compatible `/v1/audio/speech` local TTS server (such as XTTS-v2 or Piper) and set:
     - `QUIPPY_TTS_URL=http://127.0.0.1:8020/v1/audio/speech`
     - `QUIPPY_TTS_VOICE_ID=my_voice`
   - `POST /api/voice/speak` will synthesize dynamic lines in your cloned voice, or fall back cleanly when offline.

3. **Bundled `my_voice.safetensors` + Live CPU Synthesis (`pocket-tts`)**:
   - The server prioritizes `quippy/assets/default_voice_cues/reference_voice.wav`, cloning it locally and caching the state in memory. Set `QUIPPY_VOICE_STATE_PATH` to use a compatible exported state instead. `QUIPPY_VOICE_REFERENCE_PATH` selects an alternative consented recording.
   - Accept the voice-cloning model terms at https://huggingface.co/kyutai/pocket-tts and authenticate locally using `hf auth login` if model access fails.
   - To enable live CPU `pocket-tts` synthesis for dynamic lines via `/api/voice/speak`, install the optional voice dependencies:
     ```bash
     bash tools/setup_my_voice.sh --skip-cues
     .venv-voice/bin/python -m quippy.cli
     ```
   - `requirements.txt` intentionally excludes `pocket-tts` and PyTorch so cloud deployments on Render's Free tier (512 MB RAM) build quickly without running out of memory; without `requirements-voice.txt`, My Voice uses bundled recordings and subtitles for unavailable dynamic speech. Other personalities still use browser speech. On Windows run `tools\setup_my_voice.bat --skip-cues` and then `.venv-voice\Scripts\python.exe -m quippy.cli`. Select My Voice (Custom), Enable Audio and Test Voice.

## Running Tests

```bash
python3 -m unittest discover -s tests -v
```

## Classic game rhythm

The default is three rounds: two head-to-head rounds with two prompts per player, then a shared final prompt. Round one distributes a 1,000-point matchup pool by player vote share; round two doubles it. Winners receive a bonus and unanimous eligible-player votes with audience agreement earn a larger bonus. Audience favorites keep Quippy's separate bonus. The finale grants three stackable vote credits per player (one per spectator), worth 300 points each. Hosts may still choose a custom round count. This is Quippy's interpretation of the original party-game format, not an exact scoring clone.

### Narrator presets

Quipity is a warm, witty fictional host using Pocket TTS’s stock `alba` speaker (Alba MacKenna, CC BY 4.0; [voice source and attribution](https://huggingface.co/kyutai/tts-voices)). It is independent of any ChatGPT voice. Select it in the presentation controls or preview it from the host dashboard. My Voice remains the default for new users. Generated narration is cached separately for each speaker.

Sidekick is a fictional, conversational narrator with dry humor, using the independent Pocket TTS stock `marius` speaker. It is not a recording of ChatGPT or a clone of a ChatGPT voice. See the [stock voice source](https://huggingface.co/kyutai/tts-voices) for speaker information and attribution.

### Quippy: Player Prompts

Select this mode to write one original question per player each round. In regular rounds every question is assigned to two other players and every player answers two questions. The Last Lash randomly chooses one submitted question for everyone. Missing regular prompts receive a short built-in fallback; prompt authors remain anonymous. Classic scoring, settings, and narration are reused.

### Show-night features

The Court of Quippy is a two-sided fictional case matchup. Context Collapse and Quippy News Network are three-stage relays with the final writer receiving the chain score. The host can set up a room-local Workshop pack or a playlist (advance between games using the host dashboard). Presentation controls include Sidekick & Quipity co-hosts, three procedural soundtracks, and optional local highlights. Highlight export produces a self-contained HTML file with revealed answers and the original played narration clips, capped at 16 MiB of audio in browser memory. It does not upload media or render videos. Controller themes are per-device. Stats use the existing name-based leaderboard, not verified individual accounts.

### Optional split voice architecture (no migration required)

The default Docker/Railway deployment still works as before. For a dedicated CPU voice service, install the existing requirements and model assets on a trusted computer, set the same long random `QUIPPY_VOICE_WORKER_KEY` on both processes, and start `python -m quippy.voice_worker`. The worker defaults to 127.0.0.1:8091. Configure the game service with `QUIPPY_VOICE_WORKER_URL` (e.g. http://127.0.0.1:8091 when colocated; HTTPS through an authenticated trusted proxy or private Railway networking otherwise) and the key. Only configure a worker you control: game prompts and answers are sent to it. Set `QUIPPY_VOICE_WORKER_FALLBACK=0` to avoid local synthesis when the worker is unavailable. On a machine with the voice dependencies, `python -m tools.benchmark_voice --voice sidekick` reports cold/warm synthesis times and real-time factors; optionally set `QUIPPY_TTS_THREADS` to compare CPU thread counts. No separate worker is provisioned automatically. For completely local play, run `python -m quippy.cli --headless` and join using the LAN address printed by the CLI.

### Narrator clarity

All Pocket TTS speakers use conservative sampling (temperature 0.20, two decode steps), shorter token chunks, a small end-of-speech margin, and a one-retry waveform sanity check. Known game names and initialisms receive pronunciation aliases without changing displayed answers. Quipity's pitch processing is deliberately subtle. Administrators can tune QUIPPY_TTS_TEMPERATURE and QUIPPY_TTS_DECODE_STEPS. Waveform checks do not verify spoken words; real listening tests remain necessary.

### Single-core Railway optimizations

Standard developer-authored cues and reactions are shared by speaker across rooms and lazily saved under the database volume in standard_voice. The cache uses fixed slots, model/source/settings fingerprints and atomic writes, and never persists arbitrary player text. Ordinary game audio stays ephemeral. Use QUIPPY_STATIC_VOICE=0 to disable disk reuse or increment QUIPPY_VOICE_CACHE_REVISION to regenerate. The Docker image limits Torch, OpenMP, MKL, OpenBLAS, Rayon and FFmpeg to one thread and keeps the loaded model and voice states in memory. The existing small data volume is reserved for the database and standard cue clips rather than unbounded model downloads. Diagnostics report process RSS, lifetime-average CPU, queue sizes, RAM hits, render latency and persistent cue reuse. Existing recordings still take precedence. No audio files are generated during Docker build.

For offline pre-generation, run `python -m tools.prewarm_voice --dir /path/to/data/standard_voice --voice sidekick` using the production model and settings. Standard clips are also populated lazily in live rooms. To compare native and Python inference on one CPU, download the pinned official standalone Pocket TTS release (https://github.com/kyutai-labs/pocket-tts/releases/tag/v4.0.1), unpack it and run `python -m tools.benchmark_voice --voice sidekick --native /absolute/path/to/pocket-tts --repeat 2`. The native CLI timings include its startup on every line; Python keeps the model warm. Add `--quantize` for a separate native int8 trial or `--native-language english_18m_2026-10` for an explicitly different model. Listen to samples and benchmark a long-lived native server before changing production. The native binary is deliberately not installed in the default Railway image yet.

### Show expansion

- **Bluff Battle** – counterfeit facts, discover the real answer, and earn shared bluff points (3–16 players).
- **The Impostor** – private secret clues, a suspect ballot, and the impostor's final guess (3–16 players).
- **Chain Reaction** – a blind four-stage story relay; only the preceding beat is visible until the completed-story ballot (4–8 players).

Each has its own controller and presentation theme, and can be added to a host playlist.
The **Markiplier** and **RFK Jr.** selections are synthetic game-narrator voices made from user-authorized reference excerpts, not recordings of new dialogue or endorsements. The existing Pocket TTS model caches their reference states separately on demand; anonymous requests for either named voice are rejected. The source excerpts are intentionally not checked into the public repository; the production deployment uses private server configuration. Optional administrator overrides: `QUIPPY_GAMER_REFERENCE_PATH` and `QUIPPY_RFK_REFERENCE_PATH`.

For memory-constrained Railway deployments, `python tools/install_native_voice.py` installs a checksum-verified upstream native CPU executable. Set `QUIPPY_NATIVE_TTS_PATH=.quippy-native/pocket-tts` to use a private, persistent, quantized speech process instead of loading PyTorch into the web server. The Railway service may set `QUIPPY_NATIVE_TTS_INSTALL=1` and a path on its persistent volume to install once on demand. This is optional locally. The process auto-detects the CPU quota and uses up to two Rayon threads, repairs streaming WAV lengths, and stops if non-reclaimable container memory gets too high. Unavailable speech falls back to a clearly labeled browser voice without restarting the game server.

### Native narration reliability

Native audio is split into short, word-safe chunks and checked for likely early EOS, truncated PCM and excessive silence before caching. A suspicious chunk is retried once; failed speech falls back using the existing policy. The RFK synthetic narrator uses modest slower playback and presence EQ to preserve articulation; the reference sample and small native model remain unchanged. This is not a word-level speech recognizer or a guarantee of voice similarity. Preview playback is cancellation-token protected and the audio watchdog no longer reports an interrupted clip as successful.


### Native memory and model selection

The native service prefers the 18.2M reward-fine-tuned English model when the compact English baseline is configured, and falls back to the established model if the preferred worker cannot start. Set `QUIPPY_NATIVE_TTS_QUALITY_MODEL` to explicitly test another supported model or the baseline; `QUIPPY_NATIVE_TTS_FALLBACK_LANGUAGE` selects the final safety model. The 100M English model may exceed a 1 GB memory budget during loading or voice conditioning, so do not assume that unused CPU means it will fit. `QUIPPY_NATIVE_TTS_THREADS` can override the auto-selected one or two Rayon threads.

Consented voice references are conditioned using a short, speech-dense excerpt and a separate, memory-guarded export process. Model-specific private speaker-state files are persisted next to the native binary (or `QUIPPY_NATIVE_VOICE_STATE_DIR`), capped at twelve files, and reused between restarts; the original recordings are untouched. If export fails, a shorter private temporary WAV is used. The health endpoint remains independent of voice availability; `/api/diagnostics` reports the actual active native model, thread count and memory guard measurements. No private voice samples or player dialogue are stored by the speaker-state cache.


### Quippy party pack — action games

Every existing game remains available. Six new games use server-validated, game-specific
actions rather than text submissions or popularity votes. Filter the catalogue by genre
or search by name, then use the same room and playlist system.

| Game | Players | Core interaction |
| --- | --- | --- |
| Disaster Department | 3–8 | Five cooperative crises, private forecasts and persistent cash/safety/reputation |
| Loose Ends | 3–10 | Share or withhold evidence, reconstruct a fictional suspect, motive and location |
| The Deal Room | 3–10 | Persistent assets and cash, market events, private objectives, reciprocal trades and sealed bids |
| Black Box | 2–12 | Public experiments, four tests per player, one hypothesis per machine |
| Understaffed | 3–8 | Live kitchen, packing and dispatch handoffs, order queue and shared performance |
| Hive Mind | 3–16 | Private decisions, hidden incentives and exact crowd-size predictions |

Each has a dedicated action controller, TV board and theme. Cooperative games show
team results instead of meaningless individual points. All action commands require the
current phase serial and per-player revision. A disconnect cannot lock a team's only
workstation; absent stations can be covered by teammates. Narration is informational,
bounded to a short start hold, with no generated content required to resolve actions.
The interactive game server stays single-process for authoritative room state; the separate
native voice process uses both quota-permitted CPU threads, avoiding redundant model loads.

Terrible Investments keeps its pitch/sabotage/rescue/investment format but carries
company cash and company concepts between rounds, with operating costs, market changes
and solvency bonuses. Absolute Cinema now assigns distinct genres and rotating director
notes to the three collaboratively scripted films. These new mechanics are deterministic
and do not need an LLM, GPU or additional Railway service.
