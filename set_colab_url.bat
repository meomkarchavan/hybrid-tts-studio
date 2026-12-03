@echo off
setlocal
if "%~1"=="" (
    echo Usage: set_colab_url.bat https://your-tunnel.trycloudflare.com
    exit /b 1
)
set URL=%~1
if "%URL:~-1%"=="/" set URL=%URL:~0,-1%
echo %URL%> "%~dp0.colab_url"
echo Saved Colab server URL to %~dp0.colab_url:
echo   %URL%
