from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_chrome_debug_ps1_uses_default_profile():
    text = (ROOT / "scripts" / "start-chrome-debug.ps1").read_text(encoding="utf-8")
    assert "Google\\Chrome\\User Data" in text or r"Google\Chrome\User Data" in text
    assert "contact-creator-chrome" in text  # isolated still available
    assert "MAILSUITE_CHROME_USER_DATA_DIR" in text
    assert "Close ALL Chrome" in text or "already running" in text.lower()


def test_chrome_debug_sh_uses_default_profile():
    text = (ROOT / "scripts" / "start-chrome-debug.sh").read_text(encoding="utf-8")
    assert "google-chrome" in text or "Google/Chrome" in text
    assert "CONTACT_CREATOR_CHROME_PROFILE" in text
    assert "MailSuite" in text


def test_chrome_debug_bat_mentions_mailsuite():
    text = (ROOT / "Chrome디버그.bat").read_text(encoding="utf-8")
    assert "MailSuite" in text or "Mailsuite" in text
