@echo off
setlocal
set "SCRIPT_DIR=%~dp0"
set "GPU=%~1"

echo ============================================================
echo   Hybrid TTS - Automated Google Colab GPU Launcher (WSL2)
echo ============================================================
echo.

if "%GPU%"=="" (
    wsl -d Ubuntu -- bash /mnt/d/code/shorts/hybrid_tts/start_colab.sh
) else (
    wsl -d Ubuntu -- bash /mnt/d/code/shorts/hybrid_tts/start_colab.sh "%GPU%"
)

if errorlevel 1 (
    echo.
    echo [ERROR] Colab launcher exited with code %errorlevel%.
    pause
    exit /b %errorlevel%
)
pause
