@echo off
chcp 65001 >nul
cd /d "%~dp0"

rem Stop any existing server still listening on port 8000 (e.g. from start.bat or old EXE)
for /f "tokens=5" %%a in ('netstat -ano ^| findstr :8000 ^| findstr LISTENING') do (
    taskkill /F /PID %%a >nul 2>&1
)
timeout /t 1 /nobreak >nul

rem Launch XT Downloader as a Native Windows 11 Desktop App using full local .venv (RTX GPU + Demucs + Whisper + FFmpeg)
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0desktop_app.py"
