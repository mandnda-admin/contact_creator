@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist "%~dp0.venv\Scripts\streamlit.exe" (
  echo ERROR: Run 설치.bat first.
  pause
  exit /b 1
)

"%~dp0.venv\Scripts\python.exe" -m pip install -q "tzdata" "streamlit>=1.37.0,<1.57"

echo.
echo Open this URL in the browser:
echo   http://127.0.0.1:8501
echo (Prefer 127.0.0.1 over localhost on Windows)
echo.
echo If Connection error 500 appears, scroll THIS window to the BOTTOM
echo red lines and also run 진단.bat
echo Stop: Ctrl+C
echo.

"%~dp0.venv\Scripts\streamlit.exe" run app.py --server.port 8501 --server.address 127.0.0.1 --server.headless true --server.fileWatcherType none
echo.
echo Streamlit exited with code %ERRORLEVEL%
pause
