#!/usr/bin/env bash
# Contact Creator — personal PC first setup (Mac/Linux)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
exec python3 scripts/setup_personal.py
