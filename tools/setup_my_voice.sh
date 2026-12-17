#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
"${PYTHON_BIN:-python3.12}" -m venv .venv-voice
py=.venv-voice/bin/python
"$py" -m pip install -r requirements.txt -r requirements-voice.txt
"$py" -m pip check
echo "If voice cloning access fails, accept model terms at https://huggingface.co/kyutai/pocket-tts and run .venv-voice/bin/hf auth login."
"$py" tools/export_my_voice.py "$@"
