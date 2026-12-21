# Tự động cài / cập nhật môi trường cho Vietsub Studio
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Host "Dang tao moi truong ao Python (.venv)..." -ForegroundColor Cyan
    python -m venv .venv
}

Write-Host "Dang nang cap pip..." -ForegroundColor Cyan
& ".\.venv\Scripts\python.exe" -m pip install --upgrade pip

Write-Host "Dang cai cac thu vien trong requirements.txt..." -ForegroundColor Cyan
& ".\.venv\Scripts\python.exe" -m pip install -r requirements.txt

Write-Host "Hoan tat! Chay run_app.bat de mo ung dung." -ForegroundColor Green
