@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Contact Creator 설치를 시작합니다...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\setup.ps1"
echo.
pause
