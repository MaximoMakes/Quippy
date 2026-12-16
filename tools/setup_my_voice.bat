@echo off
setlocal enabledelayedexpansion

echo === Quippy Pocket TTS Voice Exporter ===
set "PY_CMD="

where py >nul 2>nul
if %errorlevel%==0 (
    py -3.10 --version >nul 2>nul
    if !errorlevel!==0 (
        set "PY_CMD=py -3.10"
    ) else (
        py -3 --version >nul 2>nul
        if !errorlevel!==0 set "PY_CMD=py -3"
    )
)

if "%PY_CMD%"=="" (
    where python >nul 2>nul
    if %errorlevel%==0 set "PY_CMD=python"
)

if "%PY_CMD%"=="" (
    echo ERROR: Python 3.10+ was not found on PATH.
    echo Please install Python 3.10 or newer from https://www.python.org/downloads/
    pause
    exit /b 1
)

echo Using Python: %PY_CMD%
echo Installing pocket-tts and scipy...
%PY_CMD% -m pip install --upgrade pocket-tts scipy
if errorlevel 1 (
    echo ERROR: Failed to install pocket-tts / scipy.
    pause
    exit /b 1
)

echo Running export_my_voice.py...
%PY_CMD% "%~dp0export_my_voice.py" %*
set "EXIT_CODE=%errorlevel%"

echo.
pause
exit /b %EXIT_CODE%
