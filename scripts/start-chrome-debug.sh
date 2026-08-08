#!/usr/bin/env bash
# Chrome을 원격 디버깅 포트로 실행 (MailSuite 자동화용)
# MailSuite가 설치된 실제 Chrome 프로필을 사용한다.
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

if pgrep -x "Google Chrome" >/dev/null 2>&1 || pgrep -x "chrome" >/dev/null 2>&1 || pgrep -x "chromium" >/dev/null 2>&1; then
  echo "ERROR: Chrome is already running."
  echo "Close ALL Chrome windows, then run again."
  exit 1
fi

if [[ "$(uname -s)" == "Darwin" ]]; then
  DEFAULT_USER_DATA="${HOME}/Library/Application Support/Google/Chrome"
else
  DEFAULT_USER_DATA="${HOME}/.config/google-chrome"
fi

USER_DATA="${MAILSUITE_CHROME_USER_DATA_DIR:-${CONTACT_CREATOR_CHROME_USER_DATA_DIR:-}}"
if [[ -z "$USER_DATA" ]]; then
  USER_DATA="$(read_dotenv MAILSUITE_CHROME_USER_DATA_DIR || true)"
fi
if [[ -z "$USER_DATA" ]]; then
  USER_DATA="$DEFAULT_USER_DATA"
fi

HAS_MAILSUITE=0
PY="${ROOT}/.venv/bin/python"
[[ -x "$PY" ]] || PY=python3
DET="$("$PY" -m contact_creator.chrome_profile "$USER_DATA" 2>/dev/null || true)"
if [[ -n "$DET" && "$DET" != "{}" ]]; then
  DETECTED_PROFILE="$(printf '%s' "$DET" | "$PY" -c 'import sys,json; d=json.load(sys.stdin); print(d.get("profile_directory",""))')"
  DETECTED_HAS="$(printf '%s' "$DET" | "$PY" -c 'import sys,json; d=json.load(sys.stdin); print("1" if d.get("has_mailsuite") else "0")')"
  DETECTED_UD="$(printf '%s' "$DET" | "$PY" -c 'import sys,json; d=json.load(sys.stdin); print(d.get("user_data_dir",""))')"
  if [[ -z "$PROFILE_DIR" && -n "$DETECTED_PROFILE" ]]; then
    PROFILE_DIR="$DETECTED_PROFILE"
  fi
  if [[ -n "$DETECTED_UD" ]]; then
    USER_DATA="$DETECTED_UD"
  fi
  HAS_MAILSUITE="$DETECTED_HAS"
fi
[[ -n "$PROFILE_DIR" ]] || PROFILE_DIR="Default"

echo "Chrome 디버깅 모드 (port $PORT)"
echo "User data : $USER_DATA"
echo "Profile   : $PROFILE_DIR"
if [[ "$HAS_MAILSUITE" == "1" ]]; then
  echo "MailSuite : detected"
else
  echo "MailSuite : NOT detected — install in this Chrome window from Web Store"
fi
echo
echo "Keep this Chrome open and confirm MailSuite icon in Gmail, then send from GUI."
echo

EXT_URL="https://chromewebstore.google.com/detail/email-tracker-by-mailtrac/ndnaehgpjlnokgebbaldlmgkapkpjkkb"
exec "$CHROME" \
  --remote-debugging-port="$PORT" \
  --user-data-dir="$USER_DATA" \
  --profile-directory="$PROFILE_DIR" \
  https://mail.google.com \
  "$EXT_URL"
