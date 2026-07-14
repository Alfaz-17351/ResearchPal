@echo off
title ResearchPal Setup
cd /d "%~dp0"
echo ============================================================
echo    ResearchPal - First Time Setup  (everything on Z: drive)
echo ============================================================
echo.

:: ---- Check Python -------------------------------------------------
python --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python not found!
    echo.
    echo Download Python from: https://www.python.org/downloads/
    echo IMPORTANT: Check "Add Python to PATH" during installation.
    echo.
    pause
    exit /b 1
)
echo [1/4] Python found.
echo.

:: ---- Create virtual environment ON Z: -----------------------------
echo [2/4] Creating virtual environment at:
echo       %~dp0venv
echo       (all Python packages install HERE on Z:, nothing on C:)
echo.
if not exist "venv\Scripts\python.exe" (
    python -m venv venv
    if errorlevel 1 (
        echo ERROR: failed to create venv.
        pause
        exit /b 1
    )
) else (
    echo       venv already exists - reusing.
)
echo.

:: ---- Install packages into the venv -------------------------------
echo [3/4] Installing packages into venv (5-10 min first run)...
echo       AI embedding model (~90MB) downloads on first app launch.
echo.
call "venv\Scripts\python.exe" -m pip install --upgrade pip
call "venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
    echo.
    echo Installation failed. Check internet connection and retry.
    pause
    exit /b 1
)
echo.

:: ---- Data folders + Ollama model path on Z: -----------------------
echo [4/4] Creating data folders + setting Ollama model path to Z:...
if not exist "data\papers"    mkdir "data\papers"
if not exist "data\chroma_db" mkdir "data\chroma_db"
if not exist "data\exports"   mkdir "data\exports"
if not exist "Z:\Claude\ollama_models" mkdir "Z:\Claude\ollama_models"

:: Persist OLLAMA_MODELS so the 4.7GB model lands on Z:, not C:
setx OLLAMA_MODELS "Z:\Claude\ollama_models" >nul
echo       OLLAMA_MODELS = Z:\Claude\ollama_models  (saved permanently)
echo.

echo ============================================================
echo    Setup complete!  All files live on Z: drive.
echo.
echo NEXT STEPS:
echo.
echo 1. Install Ollama (local AI engine):
echo    https://ollama.ai  -^> Download and install
echo.
echo 2. IMPORTANT: If Ollama is already running, QUIT it now
echo    (right-click Ollama icon in system tray -^> Quit),
echo    then re-open it. This makes it use the Z: model path.
echo.
echo 3. Open a terminal and run:
echo    ollama pull llama3.1:8b
echo    (downloads ~4.7GB to Z:\Claude\ollama_models - one time)
echo.
echo 4. Double-click start.bat to launch ResearchPal
echo.
echo NO OLLAMA? Get a FREE Groq key at https://console.groq.com
echo and paste it in the Settings tab instead.
echo ============================================================
pause
