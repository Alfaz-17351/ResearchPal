@echo off
REM ── Package ResearchPal for distribution ────────────────────────────────────
REM 1) portable ZIP   2) Windows installer (.exe) if Inno Setup is installed.
cd /d "%~dp0"
title ResearchPal - Package

if not exist "dist\ResearchPal\ResearchPal.exe" (
    echo No build found. Running build.bat first...
    call build.bat
)

if not exist "release" mkdir "release"

echo.
echo [1/2] Creating portable ZIP...
powershell -NoProfile -Command "Compress-Archive -Path 'dist\ResearchPal\*' -DestinationPath 'release\ResearchPal_Portable_v1.0.0.zip' -Force -CompressionLevel Optimal"
echo       release\ResearchPal_Portable_v1.0.0.zip

echo.
echo [2/2] Building installer (if Inno Setup present)...
set "ISCC=C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" set "ISCC=C:\Program Files\Inno Setup 6\ISCC.exe"
if exist "%ISCC%" (
    "%ISCC%" installer.iss
    if not exist "installer_output" goto :noiscc
    copy /Y "installer_output\ResearchPal_Setup_v1.0.0.exe" "release\" >nul
    echo       release\ResearchPal_Setup_v1.0.0.exe
) else (
    :noiscc
    echo       Inno Setup not found - skipped installer. Get it: https://jrsoftware.org/isdl.php
)

echo.
echo ============================================================
echo   Done. Distributables in the  release\  folder.
echo ============================================================
pause
