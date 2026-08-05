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


def test_manual_mentions_start_gui():
    text = (ROOT / "사용법.md").read_text(encoding="utf-8")
    assert "시작_GUI.bat" in text
    assert "GUI_PASSWORD" in text
    assert "참여 거부" in text
