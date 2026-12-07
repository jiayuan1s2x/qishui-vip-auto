@echo off
chcp 65001 >nul
setlocal
title Qushui Music VIP Auto Claim
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 goto NOPY

python "scripts\run_launcher.py" %*
echo.
pause
exit /b 0

:NOPY
echo.
echo   [!] Python not found on this computer.
echo.
echo       Please install Python 3.12 first:
echo         https://www.python.org/downloads/
echo.
echo       During setup, be sure to check "Add Python to PATH".
echo       Then close this window and run this file again.
echo.
pause
exit /b 1
