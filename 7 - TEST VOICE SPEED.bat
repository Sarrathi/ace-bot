@echo off
title ACE BOT - Voice speed test
cd /d "%~dp0"

echo ==========================================
echo    ACE BOT - How fast is your voice?
echo ==========================================
echo.
echo  Tries every model you have downloaded at
echo  several thread counts, and tells you which
echo  combination is fastest on THIS machine.
echo.
echo    under 1.0x  generation stays ahead, no gaps
echo    over  1.0x  playback catches up, gaps happen
echo.
echo  Takes a couple of minutes. STOP THE SERVER
echo  FIRST or the numbers will be wrong.
echo.
pause

call venv\Scripts\activate.bat
python manage.py voice_speed --compare

echo.
pause
