@echo off
setlocal EnableExtensions
title Smart Mall Monitoring - Presentation Launcher

cd /d "%~dp0"

echo ====================================
echo   SMART MALL MONITORING LAUNCHER
echo ====================================
echo.

where python >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python was not found in your system PATH.
    echo Install Python 3.10+ and check "Add Python to PATH".
    echo.
    pause
    exit /b 1
)

if not exist "%~dp0app.py" (
    echo [ERROR] app.py was not found in "%~dp0".
    echo.
    pause
    exit /b 1
)

if not exist "%~dp0present_launcher.py" (
    echo [ERROR] present_launcher.py was not found in "%~dp0".
    echo.
    pause
    exit /b 1
)

if not exist "%~dp0.tools\cloudflared.exe" (
    where cloudflared >nul 2>&1
    if errorlevel 1 (
        echo [ERROR] cloudflared.exe was not found in .tools\cloudflared.exe or PATH.
        echo Install via: winget install --id Cloudflare.cloudflared
        echo.
        pause
        exit /b 1
    )
)

python -u "%~dp0present_launcher.py" %*
set "EXIT_CODE=%ERRORLEVEL%"

if not "%EXIT_CODE%"=="0" (
    echo.
    pause
)

exit /b %EXIT_CODE%
