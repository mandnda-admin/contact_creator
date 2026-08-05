from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_personal_distribute_files_exist():
    required = [
        "사용법.md",
        "배포가이드.md",
        "설치.bat",
        "시작_GUI.bat",
        "Gmail인증.bat",
        "Chrome디버그.bat",
        "설치.sh",
        "시작_GUI.sh",
        "진단.bat",
        "의존성복구.bat",
        "포트해제.bat",
        "시작_GUI_창유지.bat",
        ".streamlit/config.toml",
        "scripts/setup_personal.py",
        "src/contact_creator/gui_pins.py",
        "scripts/setup.ps1",
        "scripts/setup.sh",
        "scripts/start-gui.ps1",
        "scripts/start-gui.sh",
        "scripts/gmail-auth.ps1",
        "scripts/gmail-auth.sh",
        "scripts/start-chrome-debug.ps1",
        "scripts/start-chrome-debug.sh",
        "credentials/README.md",
        "data/README.md",
        ".env.example",
    ]
    missing = [name for name in required if not (ROOT / name).exists()]
    assert missing == [], f"missing distribute files: {missing}"


def test_setup_bat_uses_python_not_korean_ps1_only():
    bat = (ROOT / "설치.bat").read_text(encoding="utf-8")
    assert "setup_personal.py" in bat
    ps1 = (ROOT / "scripts" / "setup.ps1").read_text(encoding="utf-8")
    # Avoid non-ascii that breaks Windows PowerShell 5.1 without BOM
    assert all(ord(ch) < 128 for ch in ps1), "setup.ps1 must be ASCII-only"


def test_manual_mentions_start_gui():
    text = (ROOT / "사용법.md").read_text(encoding="utf-8")
    assert "시작_GUI.bat" in text
    assert "GUI_PASSWORD" in text
    assert "참여 거부" in text
