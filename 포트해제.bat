@echo off
chcp 65001 >nul
echo Stopping anything listening on port 8501...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$conns = Get-NetTCPConnection -LocalPort 8501 -State Listen -ErrorAction SilentlyContinue; ^
   if ($conns) { ^
     $conns | Select-Object -ExpandProperty OwningProcess -Unique | ForEach-Object { ^
       Write-Host ('Stopping PID ' + $_); Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue ^
     } ^
   } else { Write-Host 'Nothing on 8501.' }"
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":8501" ^| findstr "LISTENING"') do (
  taskkill /F /PID %%a >nul 2>&1
)
echo Done. You can run 시작_GUI.bat again.
pause
