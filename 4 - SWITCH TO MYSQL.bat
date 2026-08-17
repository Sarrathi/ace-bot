@echo off
title ACE BOT - Switch to MySQL
cd /d "%~dp0"

if not exist venv (
    echo Run "1 - SETUP (run once).bat" first.
    pause
    exit /b
)

call venv\Scripts\activate.bat

echo ==========================================
echo    Switching ACE BOT to MySQL (XAMPP)
echo ==========================================
echo.
echo  BEFORE YOU CONTINUE:
echo.
echo    1. Open the XAMPP Control Panel
echo    2. Click Start next to MySQL
echo    3. Wait until it turns GREEN
echo.
echo  Your SQLite database is kept, not deleted.
echo.
pause

echo.
echo [1/6] Making sure the MySQL driver is installed...
pip install mysqlclient --quiet
if errorlevel 1 (
    echo    mysqlclient failed - falling back to PyMySQL...
    pip install pymysql --quiet
)

echo.
echo [2/6] Creating the database and updating .env...
python setup_mysql.py
if errorlevel 1 (
    echo.
    echo  Stopped. Fix the problem above and run this again.
    pause
    exit /b
)

echo.
echo [3/6] Building tables in MySQL...
python manage.py migrate

echo.
echo [4/6] Loading the catalogue...
python manage.py seed_data

echo.
echo [5/6] Downloading product photos...
python manage.py fetch_images

echo.
echo ==========================================
echo  [6/6] Create your admin login for the
echo        NEW database. The old one lived in
echo        SQLite and did not come across.
echo.
echo        Password will not show as you type.
echo ==========================================
echo.
python manage.py createsuperuser

echo.
echo ==========================================
echo    You are now on MySQL.
echo.
echo    From now on, before starting the site:
echo      1. Start MySQL in XAMPP
echo      2. Double-click "2 - START SERVER.bat"
echo.
echo    See your tables: http://localhost/phpmyadmin
echo ==========================================
pause
