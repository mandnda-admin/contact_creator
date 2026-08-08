@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo.
echo ============================================================
echo  MailSuite 자동화용 Chrome (디버그 모드)
echo ============================================================
echo  1) 기존 Chrome 창을 모두 종료하세요.
echo  2) 이 스크립트가 연 Chrome에 MailSuite가 있어야 합니다.
echo     (기본: 평소 쓰는 Chrome 프로필)
echo  3) Gmail 로그인 후, GUI에서 "Gmail로 보내기"를 누르세요.
echo ============================================================
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\start-chrome-debug.ps1"
echo.
pause
