#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if [[ ! -x .venv/bin/streamlit ]]; then
  echo "먼저 ./설치.sh 를 실행하세요."
  exit 1
fi
echo "GUI: http://localhost:8501"
exec ./scripts/start-gui.sh
