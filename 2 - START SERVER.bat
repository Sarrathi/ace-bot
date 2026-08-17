@echo off
title ACE BOT - Server
cd /d "%~dp0"

if not exist venv (
    echo.
    echo  Virtual environment not found.
    echo  Please run "1 - SETUP (run once).bat" first.
    echo.
    pause
    exit /b
)

call venv\Scripts\activate.bat

findstr /B /C:"DB_ENGINE=mysql" .env >nul 2>&1
if not errorlevel 1 (
    echo Checking MySQL...
    python -c "import socket,sys; s=socket.socket(); s.settimeout(2); sys.exit(0 if s.connect_ex(('127.0.0.1',3306))==0 else 1)"
    if errorlevel 1 (
        echo.
        echo  ==========================================
        echo   MYSQL IS NOT RUNNING
        echo  ==========================================
        echo.
        echo   Your .env says DB_ENGINE=mysql. Either:
        echo     - Start MySQL in XAMPP, or
        echo     - Run "5 - USE SQLITE (recommended).bat"
        echo.
        pause
        exit /b
    )
    echo MySQL is running. Good.
    echo.
)

echo ==========================================
echo    ACE BOT is starting...
echo.
echo    Shop:        http://127.0.0.1:8000
echo    Dashboard:   http://127.0.0.1:8000/manage/
echo    Django admin http://127.0.0.1:8000/admin
echo.
echo    Use CHROME (voice needs it).
echo    LEAVE THIS WINDOW OPEN while using the site.
echo    Just refresh your browser - no need to restart.
echo    Press Ctrl+C here to stop.
echo ==========================================
echo.

python manage.py runserver
pause
