@echo off
setlocal
set PYTHONUNBUFFERED=1
set SCRIPT_DIR=%~dp0

if exist "%SCRIPT_DIR%.venv\Scripts\python.exe" (
    set "PY_BIN=%SCRIPT_DIR%.venv\Scripts\python.exe"
) else if exist "D:\code\shorts\dml_env\Scripts\python.exe" (
    set "PY_BIN=D:\code\shorts\dml_env\Scripts\python.exe"
) else (
    where python >nul 2>&1
    if errorlevel 1 (
        echo Error: Python environment not found in %SCRIPT_DIR%.venv, D:\code\shorts\dml_env, or on PATH.
        exit /b 1
    )
    set "PY_BIN=python"
)

"%PY_BIN%" -u "%SCRIPT_DIR%clean_audio.py" %*
