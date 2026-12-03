@echo off
setlocal
set SRC_DIR=%~dp0skills
set DST_DIR=%USERPROFILE%\.gemini\config\skills

echo Installing Hybrid TTS skills pack into:
echo   %DST_DIR%
echo.

if not exist "%DST_DIR%" mkdir "%DST_DIR%"

for %%S in (hybrid-tts youtube-scriptwriting script-to-qwen-tts) do (
    echo [+] Installing %%S...
    xcopy /E /I /Y /Q "%SRC_DIR%\%%S" "%DST_DIR%\%%S" >nul
)

echo.
echo Done! Restart or reload Antigravity to pick up the updated skills.
