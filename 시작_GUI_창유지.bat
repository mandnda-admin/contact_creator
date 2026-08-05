@echo off
REM Keep the console open even if 시작_GUI.bat crashes early.
cd /d "%~dp0"
echo Running 시작_GUI.bat (window will stay open)...
echo.
cmd /k call "%~dp0시작_GUI.bat"
