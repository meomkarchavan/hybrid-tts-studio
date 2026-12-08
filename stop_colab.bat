@echo off
setlocal
echo Stopping Colab session 'hybrid-tts'...
wsl -d Ubuntu -- bash -lc "export PATH=$HOME/.local/bin:$PATH; colab stop -s hybrid-tts"
if errorlevel 1 (
    echo Failed to stop session or no active session found.
)
pause
