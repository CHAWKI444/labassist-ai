@echo off
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0lancer.ps1" %*
if errorlevel 1 (
    echo.
    echo Le lancement a echoue. Lisez le message ci-dessus.
    pause
)
