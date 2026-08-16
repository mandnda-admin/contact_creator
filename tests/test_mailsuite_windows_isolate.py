import json
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

from contact_creator.mailsuite_browser import (
    _run_playwright_job_subprocess,
    _should_isolate_playwright,
    schedule_draft_with_mailsuite,
)
from contact_creator.schedule_time import ScheduleDecision


def test_should_isolate_on_windows(monkeypatch):
    monkeypatch.delenv("CONTACT_CREATOR_PLAYWRIGHT_ISOLATE", raising=False)
    monkeypatch.setattr("contact_creator.mailsuite_browser.sys.platform", "win32")
    assert _should_isolate_playwright() is True


def test_should_isolate_override(monkeypatch):
    monkeypatch.setenv("CONTACT_CREATOR_PLAYWRIGHT_ISOLATE", "0")
    monkeypatch.setattr("contact_creator.mailsuite_browser.sys.platform", "win32")
    assert _should_isolate_playwright() is False


def test_schedule_uses_subprocess_on_windows(monkeypatch):
    monkeypatch.setattr(
        "contact_creator.mailsuite_browser._should_isolate_playwright",
        lambda: True,
    )

    def fake_subprocess(payload):
        assert payload["draft_url"].startswith("https://mail.google.com")
        return {
            "status": "scheduled",
            "detail": "ok",
            "send_at": "2026-08-07T10:00:00+09:00",
        }

    monkeypatch.setattr(
        "contact_creator.mailsuite_browser._run_playwright_job_subprocess",
        fake_subprocess,
    )
    decision = ScheduleDecision(
        mode="schedule",
        send_at=datetime(2026, 8, 7, 10, 0, tzinfo=ZoneInfo("Asia/Seoul")),
        reason="test",
    )
    result = schedule_draft_with_mailsuite(
        draft_url="https://mail.google.com/mail/u/0/#drafts?compose=abc",
        decision=decision,
    )
    assert result.status == "scheduled"
    assert result.detail == "ok"


def test_schedule_catches_notimplementederror(monkeypatch):
    monkeypatch.setattr(
        "contact_creator.mailsuite_browser._should_isolate_playwright",
        lambda: False,
    )

    def boom(_payload):
        raise NotImplementedError

    monkeypatch.setattr(
        "contact_creator.mailsuite_browser._run_playwright_job",
        boom,
    )
    decision = ScheduleDecision(
        mode="immediate",
        send_at=None,
        reason="now",
    )
    result = schedule_draft_with_mailsuite(
        draft_url="https://mail.google.com/mail/u/0/#drafts?compose=abc",
        decision=decision,
    )
    assert result.status == "failed"
    assert "Playwright" in result.detail or "NotImplementedError" in result.detail


def test_subprocess_runner_reads_child_output(tmp_path: Path, monkeypatch):
    def fake_run(cmd, **kwargs):
        out_path = Path(cmd[-1])
        out_path.write_text(
            json.dumps({"status": "sent", "detail": "done", "send_at": None}),
            encoding="utf-8",
        )
        return MagicMock(returncode=0, stderr="", stdout="")

    monkeypatch.setattr(
        "contact_creator.mailsuite_browser.subprocess.run",
        fake_run,
    )
    raw = _run_playwright_job_subprocess(
        {
            "draft_url": "https://example",
            "should_schedule": False,
            "send_at": None,
            "cdp_url": "http://127.0.0.1:9222",
            "timeout_ms": 1000,
            "headed_fallback": False,
            "user_data_dir": "",
        }
    )
    assert raw["status"] == "sent"
