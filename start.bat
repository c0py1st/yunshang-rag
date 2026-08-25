@echo off
chcp 65001 >nul
title Yun Shang KB QA System
echo ==============================================
echo   Yun Shang Knowledge Base QA System
echo ==============================================
echo.

cd /d "%~dp0"

echo [1/3] Init database, first run creates admin/123456 ...
cd backend
if not exist ".venv" (
    echo     Creating virtual environment ...
    python -m venv .venv
    echo     Installing backend dependencies ...
    .venv\Scripts\pip install -r requirements.txt -i https://mirrors.aliyun.com/pypi/simple
)
.venv\Scripts\python ..\scripts\init_db.py

echo.
echo [2/3] Build frontend if needed ...
cd ..\frontend
if not exist "dist" (
    if not exist "node_modules" (
        echo     Installing frontend dependencies ...
        call npm install --registry=https://registry.npmmirror.com
    )
    call npm run build
)

echo.
echo [3/3] Starting server ...
echo     URL:  http://127.0.0.1:8000
echo     Login: admin / 123456, change password on first login
echo     Close this window to stop the server.
echo.
cd ..\backend
start "" http://127.0.0.1:8000
.venv\Scripts\python run.py

pause
