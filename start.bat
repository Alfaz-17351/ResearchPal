@echo off
title ResearchPal
cd /d "%~dp0"

:: Use the venv on Z: (created by setup.bat)
if not exist "venv\Scripts\streamlit.exe" (
    echo ERROR: venv not found. Run setup.bat first.
    pause
    exit /b 1
)

:: Make sure Ollama looks for models on Z: in this session too
set OLLAMA_MODELS=Z:\Claude\ollama_models

echo ============================================================
echo    ResearchPal - Starting...
echo ============================================================
echo.
echo Opening in your browser at: http://localhost:8501
echo.
echo Press Ctrl+C in this window to stop the app.
echo.
call "venv\Scripts\streamlit.exe" run app.py --server.port 8501 --browser.gatherUsageStats false
echo.
echo ResearchPal stopped.
pause
