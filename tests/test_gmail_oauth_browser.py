import os
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from contact_creator.gmail_drafts import GmailDraftClient, ManualAuthRequired, default_open_browser


def test_default_open_browser_true_on_personal_pc(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("CONTACT_CREATOR_GMAIL_BROWSER", raising=False)
    monkeypatch.delenv("CURSOR_AGENT", raising=False)
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.setattr("contact_creator.gmail_drafts.sys.platform", "win32")
    assert default_open_browser() is True


def test_default_open_browser_false_on_ci(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("CONTACT_CREATOR_GMAIL_BROWSER", raising=False)
    monkeypatch.setenv("CI", "1")
    assert default_open_browser() is False


def test_default_open_browser_env_override(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("CI", "1")
    monkeypatch.setenv("CONTACT_CREATOR_GMAIL_BROWSER", "1")
    assert default_open_browser() is True
    monkeypatch.setenv("CONTACT_CREATOR_GMAIL_BROWSER", "0")
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.setattr("contact_creator.gmail_drafts.sys.platform", "win32")
    assert default_open_browser() is False


def test_service_opens_browser_when_no_token(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    secrets = tmp_path / "client.json"
    secrets.write_text(
        '{"installed":{"client_id":"x","client_secret":"y",'
        '"redirect_uris":["http://localhost"],'
        '"auth_uri":"https://accounts.google.com/o/oauth2/auth",'
        '"token_uri":"https://oauth2.googleapis.com/token"}}',
        encoding="utf-8",
    )
    token = tmp_path / "token.json"
    client = GmailDraftClient(client_secrets=secrets, token_path=token)
    fake_creds = MagicMock(valid=True)
    fake_creds.to_json.return_value = '{"token":"t"}'

    monkeypatch.setattr(
        "contact_creator.gmail_drafts.default_open_browser", lambda: True
    )
    with patch("contact_creator.gmail_drafts.InstalledAppFlow") as flow_cls:
        flow = flow_cls.from_client_secrets_file.return_value
        flow.run_local_server.return_value = fake_creds
        with patch("contact_creator.gmail_drafts.build") as build:
            build.return_value = MagicMock(name="gmail_service")
            service = client.service()
            assert service is build.return_value
        flow.run_local_server.assert_called_once_with(port=0)
    assert token.exists()


def test_service_manual_when_browser_disabled(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    secrets = tmp_path / "client.json"
    secrets.write_text(
        '{"installed":{"client_id":"x","client_secret":"y",'
        '"redirect_uris":["http://localhost"],'
        '"auth_uri":"https://accounts.google.com/o/oauth2/auth",'
        '"token_uri":"https://oauth2.googleapis.com/token"}}',
        encoding="utf-8",
    )
    token = tmp_path / "token.json"
    client = GmailDraftClient(client_secrets=secrets, token_path=token)
    monkeypatch.setattr(
        "contact_creator.gmail_drafts.default_open_browser", lambda: False
    )
    with patch("contact_creator.gmail_drafts.InstalledAppFlow"):
        with patch.object(
            client, "start_manual_auth", return_value="https://auth.example"
        ):
            with pytest.raises(ManualAuthRequired) as exc:
                client.service()
            assert "https://auth.example" in str(exc.value)


def test_gmail_auth_scripts_pass_browser_flag():
    root = Path(__file__).resolve().parents[1]
    bat = (root / "Gmail인증.bat").read_text(encoding="utf-8")
    assert "gmail-auth --browser" in bat or "gmail-auth','--browser'" in bat
    sh = (root / "scripts" / "gmail-auth.sh").read_text(encoding="utf-8")
    assert "gmail-auth --browser" in sh
    ps1 = (root / "scripts" / "gmail-auth.ps1").read_text(encoding="utf-8")
    assert "gmail-auth --browser" in ps1 or "gmail-auth','--browser'" in ps1
