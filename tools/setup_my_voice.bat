@echo off
setlocal
cd /d "%~dp0.."
py -3.12 -m venv .venv-voice
if errorlevel 1 exit /b 1
set "PY=.venv-voice\Scripts\python.exe"
"%PY%" -m pip install -r requirements.txt -r requirements-voice.txt
if errorlevel 1 exit /b 1
"%PY%" -m pip check
if errorlevel 1 exit /b 1
echo If access fails, accept terms at https://huggingface.co/kyutai/pocket-tts and run .venv-voice\Scripts\hf.exe auth login.
"%PY%" tools\export_my_voice.py %*
exit /b %errorlevel%
