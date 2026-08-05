#!/usr/bin/env bash
# Contact Creator — 개인 PC 최초 설치 (Mac/Linux)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3.11+ 이 필요합니다. https://www.python.org/downloads/"
  exit 1
fi

PY=python3
if command -v python3.11 >/dev/null 2>&1; then
  PY=python3.11
elif command -v python3.12 >/dev/null 2>&1; then
  PY=python3.12
fi

echo "[1/5] 가상환경 (.venv)"
if [[ ! -d .venv ]]; then
  "$PY" -m venv .venv
fi
# shellcheck disable=SC1091
source .venv/bin/activate

echo "[2/5] 패키지 설치"
pip install -U pip
pip install -e ".[mailsuite]"
playwright install chrome || true

echo "[3/5] 폴더 준비"
mkdir -p data credentials output

echo "[4/5] .env"
if [[ ! -f .env ]]; then
  cp .env.example .env
  echo "  → .env 를 만들어 두었습니다. API 키를 입력하세요."
else
  echo "  → .env 가 이미 있습니다. 덮어쓰지 않았습니다."
fi

echo "[5/5] 완료"
echo ""
echo "다음 단계:"
echo "  1) .env 에 YOUTUBE_API_KEY / GEMINI_API_KEY 입력"
echo "  2) credentials/gmail_client_secret.json 배치"
echo "  3) ./scripts/gmail-auth.sh"
echo "  4) ./시작_GUI.sh"
echo ""
echo "자세한 내용: 사용법.md"
