#!/usr/bin/env bash
# Chrome을 원격 디버깅 포트로 실행 (MailSuite 자동화용)
set -euo pipefail
PROFILE="${HOME}/.config/contact-creator-chrome"
PORT=9222
mkdir -p "$PROFILE"

if command -v google-chrome >/dev/null 2>&1; then
  CHROME=google-chrome
elif command -v chromium >/dev/null 2>&1; then
  CHROME=chromium
elif [[ -x "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" ]]; then
  CHROME="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
else
  echo "Chrome을 찾을 수 없습니다."
  exit 1
fi

echo "Chrome 디버깅 모드 (port $PORT)"
echo "프로필: $PROFILE"
exec "$CHROME" --remote-debugging-port="$PORT" --user-data-dir="$PROFILE"
