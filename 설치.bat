@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Contact Creator setup starting...
echo.

REM Prefer Python launcher, then python
where py >nul 2>&1
if %ERRORLEVEL%==0 (
  py -3 "%~dp0scripts\setup_personal.py"
  goto :done
)
where python >nul 2>&1
if %ERRORLEVEL%==0 (
  python "%~dp0scripts\setup_personal.py"
  goto :done
)
where python3 >nul 2>&1
if %ERRORLEVEL%==0 (
  python3 "%~dp0scripts\setup_personal.py"
  goto :done
)

echo ERROR: Python 3.11+ not found.
echo Install from https://www.python.org/downloads/
echo Check "Add python.exe to PATH" during install.
echo.
pause
exit /b 1

:done
echo.
if errorlevel 1 (
  echo Setup failed. See messages above.
) else (
  echo Setup finished.
)
pause
