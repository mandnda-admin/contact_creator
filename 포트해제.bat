@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
echo Stopping LISTENING processes on port 8501...
for /f "tokens=5" %%P in ('netstat -ano ^| findstr ":8501" ^| findstr /I "LISTENING"') do (
  echo Stopping PID %%P
  taskkill /F /PID %%P
)
echo Done.
pause
endlocal
