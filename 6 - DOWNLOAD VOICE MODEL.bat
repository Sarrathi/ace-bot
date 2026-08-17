@echo off
title ACE BOT - Download voice model
cd /d "%~dp0"

echo ==========================================
echo    ACE BOT - Kokoro voice model
echo ==========================================
echo.
echo  Downloads the neural voice model (~350 MB).
echo  One time only. No account, no API key.
echo.

if not exist "models\kokoro" mkdir "models\kokoro"

call venv\Scripts\activate.bat

echo [1/2] Downloading kokoro-v1.0.onnx (~310 MB)...
if exist "models\kokoro\kokoro-v1.0.onnx" (
    echo       Already downloaded - skipping.
) else (
    curl -L --fail --progress-bar -o "models\kokoro\kokoro-v1.0.onnx" ^
      "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx"
    if errorlevel 1 goto failed
)

echo.
echo [2/2] Downloading voices-v1.0.bin (~27 MB)...
if exist "models\kokoro\voices-v1.0.bin" (
    echo       Already downloaded - skipping.
) else (
    curl -L --fail --progress-bar -o "models\kokoro\voices-v1.0.bin" ^
      "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin"
    if errorlevel 1 goto failed
)

echo.
echo Testing the voice...
python manage.py shell -c "from chatbot.tts import synthesize; a = synthesize('Hello, I am Ace Bot.'); print('  OK - generated', len(a), 'bytes of audio') if a else print('  FAILED - see KOKORO VOICE SETUP.md')"

echo.
echo ==========================================
echo    Voice ready.
echo    Restart the server: "2 - START SERVER.bat"
echo ==========================================
pause
exit /b 0

:failed
echo.
echo ==========================================
echo    DOWNLOAD FAILED
echo.
echo    Check your internet connection and run
echo    this again. Part-downloaded files are
echo    resumed, not restarted.
echo ==========================================
pause
exit /b 1
