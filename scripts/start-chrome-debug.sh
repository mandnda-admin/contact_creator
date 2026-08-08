#!/usr/bin/env bash
# Chrome을 원격 디버깅 포트로 실행 (MailSuite 자동화용)
# 기본: 일반 Chrome 프로필(MailSuite 설치본). 격리 프로필: CONTACT_CREATOR_CHROME_PROFILE=isolated
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PORT=9222

read_dotenv() {
  local key="$1"
  local env_file="$ROOT/.env"
  [[ -f "$env_file" ]] || return 0
  local line
  line="$(grep -E "^${key}=" "$env_file" | tail -n1 || true)"
  [[ -n "$line" ]] || return 0
  printf '%s' "${line#*=}" | sed -e 's/^["'\'']//' -e 's/["'\'']$//'
}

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

if [[ "$(uname -s)" == "Darwin" ]]; then
  DEFAULT_PROFILE="${HOME}/Library/Application Support/Google/Chrome"
else
  DEFAULT_PROFILE="${HOME}/.config/google-chrome"
fi
ISOLATED_PROFILE="${HOME}/.config/contact-creator-chrome"

PROFILE_FROM_ENV="${MAILSUITE_CHROME_USER_DATA_DIR:-${CONTACT_CREATOR_CHROME_USER_DATA_DIR:-}}"
if [[ -z "$PROFILE_FROM_ENV" ]]; then
  PROFILE_FROM_ENV="$(read_dotenv MAILSUITE_CHROME_USER_DATA_DIR || true)"
fi
MODE="${CONTACT_CREATOR_CHROME_PROFILE:-default}"

if [[ -n "$PROFILE_FROM_ENV" ]]; then
  PROFILE="$PROFILE_FROM_ENV"
  MODE_LABEL="custom (.env / env)"
elif [[ "$MODE" == "isolated" ]]; then
  PROFILE="$ISOLATED_PROFILE"
  MODE_LABEL="isolated (MailSuite must be installed in THIS profile)"
else
  PROFILE="$DEFAULT_PROFILE"
  MODE_LABEL="default Chrome profile (recommended)"
fi

mkdir -p "$PROFILE"

if pgrep -x "Google Chrome" >/dev/null 2>&1 || pgrep -x "chrome" >/dev/null 2>&1 || pgrep -x "chromium" >/dev/null 2>&1; then
  echo "ERROR: Chrome is already running."
  echo "Close ALL Chrome windows, then run again."
  exit 1
fi

echo "Chrome 디버깅 모드 (port $PORT)"
echo "Profile mode: $MODE_LABEL"
echo "프로필: $PROFILE"
echo
echo "Checklist:"
echo "  1) 이 Chrome에 MailSuite 확장이 설치되어 있어야 합니다"
echo "  2) Gmail 로그인"
echo "  3) 이 Chrome을 켠 채로 GUI에서 Gmail로 보내기"
echo

exec "$CHROME" \
  --remote-debugging-port="$PORT" \
  --user-data-dir="$PROFILE" \
  https://mail.google.com
