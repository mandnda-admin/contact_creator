@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist "%~dp0.venv\Scripts\streamlit.exe" (
  echo ERROR: Run 설치.bat first.
  pause
  exit /b 1
)
echo GUI: http://localhost:8501
echo Stop: Ctrl+C in this window
"%~dp0.venv\Scripts\streamlit.exe" run app.py --server.port 8501 --server.headless true
pause
