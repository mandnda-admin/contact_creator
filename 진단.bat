@echo off
chcp 65001 >nul
cd /d "%~dp0"
set LOG=%~dp0diagnose.log
echo Writing diagnostics to:
echo   %LOG%
echo.

if not exist "%~dp0.venv\Scripts\python.exe" (
  echo ERROR: Run 설치.bat first.
  pause
  exit /b 1
)

echo === Contact Creator diagnose === > "%LOG%"
echo TIME=%DATE% %TIME%>> "%LOG%"
echo CWD=%CD%>> "%LOG%"
echo.>> "%LOG%"

echo [1] Python / packages >> "%LOG%"
"%~dp0.venv\Scripts\python.exe" -c "import sys; print(sys.version); print(sys.executable)" >> "%LOG%" 2>&1
"%~dp0.venv\Scripts\python.exe" -c "import streamlit; print('streamlit', streamlit.__version__)" >> "%LOG%" 2>&1
"%~dp0.venv\Scripts\python.exe" -c "import tzdata; print('tzdata ok')" >> "%LOG%" 2>&1
"%~dp0.venv\Scripts\python.exe" -c "from zoneinfo import ZoneInfo; print(ZoneInfo('Asia/Seoul'))" >> "%LOG%" 2>&1
echo.>> "%LOG%"

echo [2] Import app.py >> "%LOG%"
"%~dp0.venv\Scripts\python.exe" -c "import app; print('app import ok')" >> "%LOG%" 2>&1
echo.>> "%LOG%"

echo [3] Path ASCII check >> "%LOG%"
"%~dp0.venv\Scripts\python.exe" -c "from pathlib import Path; p=str(Path('.').resolve()); print(p); print('non_ascii', any(ord(c)>127 for c in p))" >> "%LOG%" 2>&1
echo.>> "%LOG%"

echo [4] Streamlit hello (10s) — watch for ASGI errors below >> "%LOG%"
echo Running brief Streamlit probe... 
"%~dp0.venv\Scripts\python.exe" -c "import subprocess,sys,time,urllib.request; p=subprocess.Popen([sys.executable,'-m','streamlit','run','app.py','--server.port','8511','--server.address','127.0.0.1','--server.headless','true','--server.fileWatcherType','none'], cwd=r'%~dp0'); time.sleep(6); 
try:
  print('HTTP', urllib.request.urlopen('http://127.0.0.1:8511/', timeout=5).status)
except Exception as e:
  print('HTTP_FAIL', type(e).__name__, e)
finally:
  p.terminate(); p.wait(timeout=5)" >> "%LOG%" 2>&1

echo.
echo Done. Please open diagnose.log and send the LAST 30 lines
echo (especially lines with Error / Traceback / Exception).
echo.
notepad "%LOG%"
pause
