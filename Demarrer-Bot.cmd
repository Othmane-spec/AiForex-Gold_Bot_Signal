@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Python .venv introuvable.
    pause
    exit /b 1
)
if not exist "dashboard\node_modules\next\dist\bin\next" (
    echo Dependances du dashboard introuvables.
    pause
    exit /b 1
)
set "ENABLE_AUTO_EXECUTION=false"
set "BOT_ENABLE_AUTO_EXECUTION=false"
start "Bot Trading - API" cmd /k ".venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000"
start "Bot Trading - Worker MT5" cmd /k ".venv\Scripts\python.exe -m app.market_data.runner"
start "Bot Trading - Telegram" cmd /k ".venv\Scripts\python.exe -m app.telegram.runner"
start "Bot Trading - Dashboard" /d "%~dp0dashboard" cmd /k "npm.cmd run dev -- --hostname 127.0.0.1 --port 3000"
