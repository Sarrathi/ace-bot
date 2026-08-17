@echo off
title ACE BOT - Setup
cd /d "%~dp0"

echo ==========================================
echo    ACE BOT - First time setup
echo ==========================================
echo.

if not exist venv (
    echo [1/5] Creating virtual environment...
    python -m venv venv
) else (
    echo [1/5] Virtual environment already exists - skipping
)

call venv\Scripts\activate.bat

echo.
echo [2/5] Installing packages (this may take a minute)...
python -m pip install --upgrade pip --quiet
pip install -r requirements.txt

echo.
echo [3/5] Creating database tables...
python manage.py migrate

echo.
echo [4/6] Loading 44 demo products...
python manage.py seed_data

echo.
echo [5/6] Downloading product photos (needs internet, ~1 min)...
echo        After this the storefront works offline too.
python manage.py fetch_images

echo.
echo ==========================================
echo  [6/6] Now create your ADMIN login.
echo.
echo   Username - letters and numbers only
echo   Email    - just press Enter to skip
echo   Password - NOTHING APPEARS AS YOU TYPE
echo              That is normal. Type it and
echo              press Enter. Twice.
echo.
echo   WRITE YOUR PASSWORD DOWN.
echo ==========================================
echo.
python manage.py createsuperuser

echo.
echo ==========================================
echo    Setup complete.
echo    Now double-click "2 - START SERVER.bat"
echo ==========================================
pause
