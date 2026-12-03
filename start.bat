@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ============================================
echo        XT Downloader - Starting Server
echo ============================================

rem Stop any existing server still listening on port 8000
for /f "tokens=5" %%a in ('netstat -ano ^| findstr :8000 ^| findstr LISTENING') do (
    echo Stopping previous server PID %%a on port 8000...
    taskkill /F /PID %%a >nul 2>&1
)

if not exist ".venv\Scripts\python.exe" (
    echo [1/2] Creating virtual environment and installing dependencies...
    python -m venv .venv
    .\.venv\Scripts\pip install -r requirements.txt
)

echo [2/2] Launching XT Downloader at http://localhost:8000
start "" http://localhost:8000
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
pause
