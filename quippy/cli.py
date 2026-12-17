"""Quippy CLI entrypoint (Phase 3 & cloud deployment)."""

from __future__ import annotations

import argparse
import os
import sys
import webbrowser
from pathlib import Path

import uvicorn

from quippy.content.manager import ContentManager
from quippy.paths import package_dir, runtime_root, prepare_packs
from quippy.server.app import create_app, detect_lan_ip


def run_diagnostics(port: int, bind: str) -> int:
    pkg_dir = package_dir()
    root_dir = runtime_root()
    packs_dir = prepare_packs(root_dir)
    web_dir = pkg_dir / "web"
    lan_ip = detect_lan_ip()
    db_path = os.environ.get("QUIPPY_DB_PATH") or str(root_dir / "data" / "quippy.db")

    print("=== Quippy Connection & Environment Diagnostics ===")
    print(f"Python:         {sys.version.split()[0]}")
    print(f"Bind address:   {bind}:{port}")
    print(f"LAN join URL:   http://{lan_ip}:{port}/play")
    print(f"Presentation:   http://{lan_ip}:{port}/")
    print(f"Host dashboard: http://{lan_ip}:{port}/host")
    print(f"Database path:  {db_path}")
    print(f"Web assets:     {'OK' if (web_dir / 'presentation' / 'index.html').exists() else 'MISSING'}")

    cm = ContentManager(packs_dir)
    print(f"Prompt packs:   {len(cm.manifests)} packs, {cm.total_prompt_count()} total prompts")
    print("Firewall note:  If phones cannot connect, allow TCP port", port, "in your local firewall.")
    return 0


def main(argv: list[str] | None = None) -> int:
    default_port = int(os.environ.get("PORT", "8080"))
    default_bind = os.environ.get("QUIPPY_BIND", "0.0.0.0")

    parser = argparse.ArgumentParser(prog="quippy", description="Quippy Party Game Server")
    parser.add_argument("--headless", action="store_true", help="Run without opening a browser")
    parser.add_argument(
        "--port",
        type=int,
        default=default_port,
        help=f"HTTP/WebSocket port (default: PORT env var or 8080; resolved: {default_port})",
    )
    parser.add_argument(
        "--bind",
        type=str,
        default=default_bind,
        help=f"Bind IP address (default: {default_bind})",
    )
    parser.add_argument("--diagnostics", action="store_true", help="Run network & asset diagnostics and exit")
    args = parser.parse_args(argv)

    if args.diagnostics:
        return run_diagnostics(args.port, args.bind)

    lan_ip = detect_lan_ip()
    print(f"Starting Quippy server on http://{args.bind}:{args.port} (LAN: http://{lan_ip}:{args.port})")
    print(f"  Presentation:   http://localhost:{args.port}/")
    print(f"  Host Dashboard: http://localhost:{args.port}/host")
    print(f"  Phone Join:     http://{lan_ip}:{args.port}/play")

    if not args.headless and os.environ.get("DISPLAY"):
        try:
            webbrowser.open(f"http://localhost:{args.port}/")
        except Exception:
            pass

    app = create_app(port=args.port, bind_host=args.bind)
    try:
        uvicorn.run(
            app,
            host=args.bind,
            port=args.port,
            log_level="warning",
            proxy_headers=True,
            forwarded_allow_ips="*",
        )
    except OSError as exc:
        print(f"ERROR: Could not bind to {args.bind}:{args.port} ({exc}). Try --port 8081.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
