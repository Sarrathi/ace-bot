@echo off
title ACE BOT - Reset demo data
cd /d "%~dp0"

if not exist venv (
    echo Run "1 - SETUP (run once).bat" first.
    pause
    exit /b
)

call venv\Scripts\activate.bat

echo ==========================================
echo    Resetting the demo catalogue
echo ==========================================
echo.
echo  This wipes products, orders and customers
echo  and rebuilds them with the new 44-product
echo  catalogue and real photos.
echo.
echo  Your ADMIN login is NOT affected.
echo  Your chat logs are NOT affected.
echo.
pause

echo.
echo [1/3] Applying database changes...
python manage.py migrate

echo.
echo [2/3] Rebuilding the catalogue...
python manage.py seed_data --fresh

echo.
echo [3/3] Downloading product photos (needs internet)...
python manage.py fetch_images

echo.
echo ==========================================
echo    Done. Start the server with
echo    "2 - START SERVER.bat"
echo ==========================================
pause
