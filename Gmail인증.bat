@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist "%~dp0.venv\Scripts\python.exe" (
  echo 먼저 설치.bat 을 실행하세요.
  pause
  exit /b 1
)
echo Gmail 인증을 시작합니다. 브라우저가 열리면 계정을 허용하세요.
if exist "%~dp0.venv\Scripts\contact-creator.exe" (
  "%~dp0.venv\Scripts\contact-creator.exe" gmail-auth
) else (
  "%~dp0.venv\Scripts\python.exe" -c "import sys; from contact_creator.cli import app; sys.argv=['contact-creator','gmail-auth']; app()"
)
echo.
pause
