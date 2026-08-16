"""Gmail Draft 생성 + (선택) MailSuite 예약 오케스트레이션."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from contact_creator.config import Settings
from contact_creator.gmail_drafts import (
    GmailDraft,
    GmailDraftClient,
    draft_open_url,
)
from contact_creator.mailsuite_browser import (
    MailSuiteScheduleResult,
    schedule_draft_with_mailsuite,
)
from contact_creator.schedule_time import (
    ScheduleDecision,
    decide_send_schedule,
    format_schedule_ko,
)


@dataclass
class PushGmailResult:
    draft: GmailDraft
    decision: ScheduleDecision
    schedule: MailSuiteScheduleResult | None
    manual_hint: str


def push_to_gmail_mailsuite(
    *,
    to_email: str,
    subject: str,
    body: str,
    settings: Settings,
    run_browser: bool = True,
    headed_fallback: bool = False,
    now: datetime | None = None,
) -> PushGmailResult:
    tz = ZoneInfo(settings.schedule_timezone)
    decision = decide_send_schedule(now, tz=tz)

    client = GmailDraftClient(
        client_secrets=Path(settings.gmail_client_secrets),
        token_path=Path(settings.gmail_token_path),
    )
    draft = client.create_draft(
        to_email=to_email,
        subject=subject,
        body=body,
        from_email=settings.smtp_from or settings.smtp_user or None,
        html=True,  # MailSuite tracking requires HTML body
    )
    # 계정 인덱스를 설정값에 맞게 URL 재작성
    draft.open_url = draft_open_url(
        draft.message_id, account_index=settings.gmail_account_index
    )

    schedule_result: MailSuiteScheduleResult | None = None
    if run_browser:
        try:
            schedule_result = schedule_draft_with_mailsuite(
                draft_url=draft.open_url,
                decision=decision,
                cdp_url=settings.mailsuite_cdp_url,
                headed_fallback=headed_fallback,
                user_data_dir=settings.mailsuite_chrome_user_data_dir or None,
            )
        except Exception as exc:  # noqa: BLE001
            # Draft는 이미 생성됨. 자동화 예외가 전체 발송 흐름을 깨지 않게 한다.
            schedule_result = MailSuiteScheduleResult(
                status="failed",
                detail=str(exc),
                send_at=decision.send_at,
            )

    if decision.should_schedule and decision.send_at is not None:
        stamp = decision.send_at.strftime("%Y-%m-%d %H:%M")
        manual_hint = (
            f"1) Chrome에서 초안 열기: {draft.open_url}\n"
            f"2) Send ▼ → Mailsuite schedule send\n"
            f"3) Customize date & time → {stamp} ({settings.schedule_timezone})\n"
            f"4) Gmail 왼쪽 「Mailsuite scheduled」 탭에서 확인"
        )
    else:
        manual_hint = (
            f"1) Chrome에서 초안 열기: {draft.open_url}\n"
            f"2) MailSuite 추적이 켜진 상태로 Send\n"
            f"({format_schedule_ko(decision)})"
        )

    return PushGmailResult(
        draft=draft,
        decision=decision,
        schedule=schedule_result,
        manual_hint=manual_hint,
    )
