from datetime import datetime
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

from contact_creator.config import Settings
from contact_creator.gmail_drafts import GmailDraft
from contact_creator.push_gmail import push_to_gmail_mailsuite
from contact_creator.schedule_time import ScheduleDecision


def test_push_keeps_draft_when_schedule_raises(monkeypatch, tmp_path):
    settings = Settings(
        _env_file=None,
        YOUTUBE_API_KEY="x",
        GMAIL_CLIENT_SECRETS=str(tmp_path / "c.json"),
        GMAIL_TOKEN_PATH=str(tmp_path / "t.json"),
    )
    draft = GmailDraft(
        draft_id="d1",
        message_id="m1",
        thread_id="t1",
        to_email="a@b.com",
        subject="hi",
        open_url="https://mail.google.com/mail/u/0/#drafts?compose=m1",
    )

    class FakeClient:
        def __init__(self, **kwargs):
            pass

        def create_draft(self, **kwargs):
            return draft

    monkeypatch.setattr("contact_creator.push_gmail.GmailDraftClient", FakeClient)
    monkeypatch.setattr(
        "contact_creator.push_gmail.decide_send_schedule",
        lambda now, tz: ScheduleDecision(
            mode="schedule",
            send_at=datetime(2026, 8, 7, 10, 0, tzinfo=ZoneInfo("Asia/Seoul")),
            reason="test",
        ),
    )
    monkeypatch.setattr(
        "contact_creator.push_gmail.schedule_draft_with_mailsuite",
        lambda **kwargs: (_ for _ in ()).throw(NotImplementedError("boom")),
    )

    result = push_to_gmail_mailsuite(
        to_email="a@b.com",
        subject="hi",
        body="body",
        settings=settings,
        run_browser=True,
    )
    assert result.draft.message_id == "m1"
    assert result.schedule is not None
    assert result.schedule.status == "failed"
    assert "boom" in result.schedule.detail
