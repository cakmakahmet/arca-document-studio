@echo off
cd /d "%~dp0"
title ARCA Document Studio - Yerel API
".venv\Scripts\python.exe" -m uvicorn backend.api:app --host 127.0.0.1 --port 8000
if errorlevel 1 pause
