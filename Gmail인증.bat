@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist "%~dp0.venv\Scripts\python.exe" (
  echo ERROR: Run 설치.bat first.
  pause
  exit /b 1
)
echo Starting Gmail OAuth. Allow access in the browser.
if exist "%~dp0.venv\Scripts\contact-creator.exe" (
  "%~dp0.venv\Scripts\contact-creator.exe" gmail-auth --browser
) else (
  "%~dp0.venv\Scripts\python.exe" -c "import sys; from contact_creator.cli import app; sys.argv=['contact-creator','gmail-auth','--browser']; app()"
)
echo.
pause
