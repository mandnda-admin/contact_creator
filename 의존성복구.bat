@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist "%~dp0.venv\Scripts\python.exe" (
  echo ERROR: Run 설치.bat first.
  pause
  exit /b 1
)
echo Repairing GUI dependencies...
"%~dp0.venv\Scripts\python.exe" -m pip install -U "streamlit>=1.37.0,<1.57" "starlette>=0.37,<1.4" "tzdata>=2024.1"
"%~dp0.venv\Scripts\python.exe" -c "import streamlit,starlette; print('streamlit', streamlit.__version__); print('starlette', starlette.__version__)"
echo.
echo Done. Run 시작_GUI.bat again.
pause
