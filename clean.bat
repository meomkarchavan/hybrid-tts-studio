@echo off
setlocal
set PYTHONUNBUFFERED=1
set SCRIPT_DIR=%~dp0
set PY_BIN=D:\code\shorts\dml_env\Scripts\python.exe

if not exist "%PY_BIN%" (
    echo Error: Python environment not found at %PY_BIN%
    exit /b 1
)

"%PY_BIN%" -u "%SCRIPT_DIR%clean_audio.py" %*
