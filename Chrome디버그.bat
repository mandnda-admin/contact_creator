@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo.
echo ============================================================
echo  MailSuite 자동화용 Chrome (디버그 모드)
echo ============================================================
echo  1) 기존 Chrome 창을 모두 종료하세요.
echo  2) 이 스크립트는 MailSuite가 있는 Chrome 프로필을 찾습니다.
echo  3) 열린 Gmail에 MailSuite 아이콘이 보여야 합니다.
echo  4) 아이콘이 없으면 Web Store 설치 탭에서 설치하세요.
echo  5) 그다음 GUI에서 "Gmail로 보내기"를 누르세요.
echo ============================================================
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\start-chrome-debug.ps1"
echo.
pause
