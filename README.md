# Quippy 4.0–5.5

Offline-first, local-network and cloud-ready multiplayer comedy party game platform.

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
| `QUIPPY_DB_PATH` | `./data/quippy.db` | SQLite database file path (e.g. `/data/quippy.db`) |
| `QUIPPY_PUBLIC_URL` | *(auto)* | Optional explicit base URL override for QR codes |

## Running Tests

```bash
python3 -m unittest discover -s tests -v
```
