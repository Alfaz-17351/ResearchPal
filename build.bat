@echo off
REM ── ResearchPal one-click rebuild ───────────────────────────────────────────
REM Rebuilds ResearchPal.exe from source into dist\ResearchPal using the venv.
cd /d "%~dp0"
title ResearchPal - Build

if not exist "venv\Scripts\python.exe" (
    echo ERROR: venv not found. Run setup.bat first.
    pause
    exit /b 1
)

echo ============================================================
echo   Building ResearchPal.exe  (2-5 min)
echo ============================================================

call "venv\Scripts\python.exe" -m PyInstaller ^
  --noconfirm --windowed --name ResearchPal ^
  --distpath "dist" --workpath "build" --specpath "." ^
  --collect-data customtkinter ^
  --collect-all chromadb --collect-all chromadb_rust_bindings ^
  --collect-all tokenizers --collect-all fpdf --collect-all groq --collect-all openpyxl --collect-all psutil ^
  --collect-all flashrank --collect-all onnxruntime ^
  --collect-submodules modules ^
  --hidden-import fpdf --hidden-import groq --hidden-import openpyxl --hidden-import PIL.ImageTk ^
  --hidden-import psutil --hidden-import docx --hidden-import pytesseract --hidden-import flashrank ^
  --exclude-module torch --exclude-module sentence_transformers ^
  --exclude-module streamlit --exclude-module matplotlib --exclude-module rdkit ^
  desktop_app.py

if errorlevel 1 (
    echo.
    echo BUILD FAILED. See errors above.
    pause
    exit /b 1
)

echo.
echo ============================================================
echo   Build complete:  dist\ResearchPal\ResearchPal.exe
echo   Next: run sync_install.bat (deploy) or package.bat (zip+installer)
echo ============================================================
pause
