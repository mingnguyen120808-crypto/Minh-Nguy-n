@echo off
chcp 65001 >nul
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" main.py
) else (
    echo Khong tim thay .venv, vui long chay setup_env.ps1 truoc!
    pause
)
