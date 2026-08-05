@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist "%~dp0.venv\Scripts\streamlit.exe" (
  echo 먼저 설치.bat 을 실행하세요.
  pause
  exit /b 1
)
echo GUI: http://localhost:8501
echo 종료하려면 이 창에서 Ctrl+C
"%~dp0.venv\Scripts\streamlit.exe" run app.py --server.port 8501 --server.headless true
pause
