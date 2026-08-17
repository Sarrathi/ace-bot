@echo off
title ACE BOT - Use SQLite
cd /d "%~dp0"

if not exist venv (
    echo Run "1 - SETUP (run once).bat" first.
    pause
    exit /b
)

call venv\Scripts\activate.bat

echo ==========================================
echo    Setting up SQLite
echo ==========================================
echo.
echo  XAMPP ships MariaDB 10.4, but Django 5.2
echo  needs 10.5 or newer. So we use SQLite.
echo.
echo  The database file goes in C:\acebot_data
echo  so OneDrive cannot interfere with it.
echo.
pause

python -c "import re,pathlib; p=pathlib.Path('.env'); t=p.read_text(encoding='utf-8'); t=re.sub(r'^DB_ENGINE=.*$','DB_ENGINE=',t,flags=re.M); t=t if 'SQLITE_DIR=' in t else t+'\nSQLITE_DIR=C:\\acebot_data\n'; t=re.sub(r'^SQLITE_DIR=.*$','SQLITE_DIR=C:\\\\acebot_data',t,flags=re.M); p.write_text(t,encoding='utf-8'); print('  .env configured')"

echo.
echo [1/4] Building tables...
python manage.py migrate

echo.
echo [2/4] Loading the catalogue...
python manage.py seed_data

echo.
echo [3/4] Downloading product photos...
python manage.py fetch_images

echo.
echo ==========================================
echo  [4/4] Create your admin login.
echo        Password will not show as you type.
echo ==========================================
echo.
python manage.py createsuperuser

echo.
echo ==========================================
echo    Done.
echo.
echo    Start the site: "2 - START SERVER.bat"
echo    No XAMPP needed at all now.
echo ==========================================
pause
