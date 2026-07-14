@echo off
REM ── Deploy the freshly built app to the live install at Z:\ResearchPal ───────
REM Merges (keeps your data folder). Run after build.bat.
cd /d "%~dp0"
title ResearchPal - Deploy

if not exist "dist\ResearchPal\ResearchPal.exe" (
    echo ERROR: no build found. Run build.bat first.
    pause
    exit /b 1
)

echo Deploying to Z:\ResearchPal (your data is preserved)...
robocopy "dist\ResearchPal" "Z:\ResearchPal" /E /NFL /NDL /NJH /NJS /NP
if not exist "Z:\ResearchPal\config.json" copy /Y "config.json" "Z:\ResearchPal\config.json" >nul

echo.
echo Done. Launch from the Desktop shortcut or Z:\ResearchPal\ResearchPal.exe
pause
