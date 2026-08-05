#!/usr/bin/env python3
"""Personal PC first-time setup (Windows/Mac/Linux). ASCII-safe for Windows consoles."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(cmd: list[str], *, check: bool = True) -> int:
    print("+", " ".join(cmd))
    completed = subprocess.run(cmd, cwd=ROOT)
    if check and completed.returncode != 0:
        raise SystemExit(completed.returncode)
    return completed.returncode


def find_python() -> str:
    # Prefer the interpreter already running this script if version is OK.
    if sys.version_info >= (3, 11):
        return sys.executable

    candidates = [
        ["py", "-3.12"],
        ["py", "-3.11"],
        ["py", "-3"],
        ["python3.12"],
        ["python3.11"],
        ["python3"],
        ["python"],
    ]
    for cmd in candidates:
        try:
            out = subprocess.check_output(
                [*cmd, "-c", "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"],
                cwd=ROOT,
                text=True,
                stderr=subprocess.DEVNULL,
            ).strip()
            major, minor = (int(x) for x in out.split(".")[:2])
            if (major, minor) >= (3, 11):
                # Resolve absolute path
                exe = subprocess.check_output(
                    [*cmd, "-c", "import sys; print(sys.executable)"],
                    cwd=ROOT,
                    text=True,
                    stderr=subprocess.DEVNULL,
                ).strip()
                return exe
        except (OSError, subprocess.CalledProcessError, ValueError):
            continue
    print("ERROR: Python 3.11+ is required.")
    print("Install from https://www.python.org/downloads/")
    print("On Windows, check 'Add python.exe to PATH'.")
    raise SystemExit(1)


def venv_python() -> Path:
    if os.name == "nt":
        return ROOT / ".venv" / "Scripts" / "python.exe"
    return ROOT / ".venv" / "bin" / "python"


def venv_pip() -> Path:
    if os.name == "nt":
        return ROOT / ".venv" / "Scripts" / "pip.exe"
    return ROOT / ".venv" / "bin" / "pip"


def main() -> None:
    os.chdir(ROOT)
    print(f"Root: {ROOT}")

    print("[1/5] Create virtualenv (.venv)")
    py = find_python()
    print(f"Using Python: {py}")
    if not (ROOT / ".venv").exists():
        run([py, "-m", "venv", str(ROOT / ".venv")])
    vpy = venv_python()
    if not vpy.exists():
        print("ERROR: failed to create .venv")
        raise SystemExit(1)

    print("[2/5] Install packages")
    run([str(vpy), "-m", "pip", "install", "-U", "pip"])
    # streamlit<1.57 + starlette<1.4: avoid Windows GZipResponder TypeError 500
    run([str(vpy), "-m", "pip", "install", "-e", ".[mailsuite]"])
    run(
        [
            str(vpy),
            "-m",
            "pip",
            "install",
            "streamlit>=1.37.0,<1.57",
            "starlette>=0.37,<1.4",
            "tzdata>=2024.1",
        ]
    )
    # Optional; ignore failure (Chrome may already exist)
    run([str(vpy), "-m", "playwright", "install", "chrome"], check=False)

    print("[3/5] Create folders")
    for name in ("data", "credentials", "output"):
        (ROOT / name).mkdir(parents=True, exist_ok=True)

    print("[4/5] Prepare .env")
    env_path = ROOT / ".env"
    example = ROOT / ".env.example"
    if not env_path.exists():
        if example.exists():
            shutil.copy(example, env_path)
            print("  created .env from .env.example — edit API keys")
        else:
            print("  WARNING: .env.example missing")
    else:
        print("  .env already exists — left unchanged")

    print("[5/5] Done")
    print("")
    print("Next steps:")
    print("  1) Edit .env  (YOUTUBE_API_KEY, GEMINI_API_KEY)")
    print("  2) Put credentials/gmail_client_secret.json")
    if os.name == "nt":
        print("  3) Run Gmail인증.bat")
        print("  4) Run 시작_GUI.bat")
    else:
        print("  3) Run ./scripts/gmail-auth.sh")
        print("  4) Run ./시작_GUI.sh")
    print("")
    print("See 사용법.md for details.")


if __name__ == "__main__":
    main()
