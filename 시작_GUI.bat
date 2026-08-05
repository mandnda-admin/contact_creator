@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"

REM Keep a log so a flashing window still leaves evidence
set "LOG=%~dp0start_gui.log"
echo ==== start_gui %DATE% %TIME% ==== > "%LOG%"

call :log "cwd=%CD%"

if not exist "%~dp0.venv\Scripts\python.exe" (
  call :log "ERROR: .venv missing. Run 설치.bat first."
  goto :end
)
if not exist "%~dp0.venv\Scripts\streamlit.exe" (
  call :log "ERROR: streamlit.exe missing. Run 설치.bat / 의존성복구.bat."
  goto :end
)

call :log "Fixing GUI package versions..."
"%~dp0.venv\Scripts\python.exe" -m pip install -q "streamlit>=1.37.0,<1.57" "starlette>=0.37,<1.4" "tzdata>=2024.1" >> "%LOG%" 2>&1
if errorlevel 1 (
  call :log "ERROR: pip install failed. See start_gui.log"
  goto :end
)

call :log "Installed versions:"
"%~dp0.venv\Scripts\python.exe" -c "import streamlit,starlette; print('streamlit', streamlit.__version__); print('starlette', starlette.__version__)" >> "%LOG%" 2>&1
"%~dp0.venv\Scripts\python.exe" -c "import streamlit,starlette; print('streamlit', streamlit.__version__); print('starlette', starlette.__version__)"

call :log "Freeing port 8501 (netstat)..."
call :free_port_8501

echo.
echo Open: http://127.0.0.1:8501
echo Log:  start_gui.log
echo Stop: Ctrl+C
echo.

call :log "Starting streamlit..."
"%~dp0.venv\Scripts\streamlit.exe" run app.py --server.port 8501 --server.address 127.0.0.1 --server.headless true --server.fileWatcherType none
set "RC=%ERRORLEVEL%"
call :log "Streamlit exited with code %RC%"
echo Streamlit exited with code %RC%
goto :end

:free_port_8501
REM Prefer simple netstat/taskkill (ASCII-safe). Ignore errors.
for /f "tokens=5" %%P in ('netstat -ano ^| findstr ":8501" ^| findstr /I "LISTENING"') do (
  call :log "Stopping PID %%P"
  taskkill /F /PID %%P >> "%LOG%" 2>&1
)
exit /b 0

:log
echo %~1
echo %~1>> "%LOG%"
exit /b 0

:end
echo.
echo If this window closed instantly before, open start_gui.log
echo or run:  시작_GUI_창유지.bat
echo.
pause
endlocal
