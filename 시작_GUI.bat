@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist "%~dp0.venv\Scripts\streamlit.exe" (
  echo ERROR: Run 설치.bat first.
  pause
  exit /b 1
)

REM Ensure Windows timezone DB is present (fixes Connection 500 on import)
"%~dp0.venv\Scripts\python.exe" -m pip install -q tzdata

echo GUI: http://localhost:8501
echo If the browser shows Connection error 500, read the red traceback in THIS window.
echo Stop: Ctrl+C
echo.
REM fileWatcherType none: avoids crashes under OneDrive / Korean Desktop paths
"%~dp0.venv\Scripts\streamlit.exe" run app.py --server.port 8501 --server.headless true --server.fileWatcherType none
echo.
echo Streamlit exited with code %ERRORLEVEL%
pause
