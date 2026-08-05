"""Mailsuite Chrome 확장의 Schedule Send UI를 자동화한다.

Mailsuite에는 공개 예약 API가 없으므로, MailSuite가 설치된 Chrome에
Playwright(CDP)로 접속해 작성창에서 「Mailsuite schedule send」를 수행한다.

사전 조건:
1. Chrome에 Mailsuite 확장 설치 + Gmail 로그인
2. Chrome을 디버깅 포트로 실행:

   Google Chrome --remote-debugging-port=9222 --user-data-dir=...
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from contact_creator.schedule_time import ScheduleDecision


@dataclass
class MailSuiteScheduleResult:
    status: str  # scheduled | sent | opened | failed
    detail: str = ""
    send_at: datetime | None = None


def schedule_draft_with_mailsuite(
    *,
    draft_url: str,
    decision: ScheduleDecision,
    cdp_url: str = "http://127.0.0.1:9222",
    timeout_ms: int = 90_000,
    headed_fallback: bool = False,
    user_data_dir: str | None = None,
) -> MailSuiteScheduleResult:
    """Draft URL을 열고 MailSuite로 예약(또는 즉시 추적 발송)한다."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError(
            "playwright가 필요합니다. "
            "pip install 'contact-creator[mailsuite]' && playwright install chrome"
        ) from exc

    with sync_playwright() as playwright:
        browser = None
        context = None
        owns_context = False
        try:
            try:
                browser = playwright.chromium.connect_over_cdp(cdp_url)
                context = (
                    browser.contexts[0] if browser.contexts else browser.new_context()
                )
            except Exception:
                if not headed_fallback:
                    raise RuntimeError(
                        f"Chrome CDP 연결 실패 ({cdp_url}).\n"
                        "이 GUI가 Cloud/원격에서 실행 중이면 PC의 Chrome(127.0.0.1:9222)에 "
                        "연결할 수 없습니다. 「Chrome 자동화」를 끄고 Draft만 만든 뒤 "
                        "로컬 Chrome에서 초안을 열어 MailSuite로 예약하세요.\n"
                        "로컬에서 Streamlit까지 같이 실행하는 경우에만 CDP 자동화가 동작합니다."
                    )
                if not user_data_dir:
                    raise RuntimeError(
                        "headed fallback에는 --chrome-user-data-dir 가 필요합니다."
                    )
                context = playwright.chromium.launch_persistent_context(
                    user_data_dir,
                    channel="chrome",
                    headless=False,
                    args=["--disable-blink-features=AutomationControlled"],
                )
                owns_context = True

            page = context.new_page()
            page.goto(draft_url, wait_until="domcontentloaded", timeout=timeout_ms)
            page.wait_for_timeout(2500)
            _wait_for_compose(page, timeout_ms=timeout_ms)

            if decision.should_schedule and decision.send_at is not None:
                _click_mailsuite_schedule(page)
                _pick_custom_datetime(page, decision.send_at)
                return MailSuiteScheduleResult(
                    status="scheduled",
                    detail=(
                        "Mailsuite schedule send 완료. "
                        "Gmail 왼쪽 메뉴의 Mailsuite scheduled 탭에서 확인하세요."
                    ),
                    send_at=decision.send_at,
                )

            _click_send(page)
            return MailSuiteScheduleResult(
                status="sent",
                detail="업무 시간이므로 MailSuite 추적 즉시 발송을 시도했습니다.",
                send_at=None,
            )
        except Exception as exc:  # noqa: BLE001
            return MailSuiteScheduleResult(
                status="failed",
                detail=str(exc),
                send_at=decision.send_at,
            )
        finally:
            if owns_context and context is not None:
                try:
                    context.close()
                except Exception:  # noqa: BLE001
                    pass


def _wait_for_compose(page: Any, *, timeout_ms: int) -> None:
    selectors = [
        "div[role='dialog'] div[aria-label='Message Body']",
        "div[role='dialog'] div[aria-label='메시지 본문']",
        "div[role='dialog'] input[name='subjectbox']",
        "div[role='dialog'] textarea[name='to']",
        "div[gh='cm']",
    ]
    last_error: Exception | None = None
    for selector in selectors:
        try:
            page.wait_for_selector(selector, timeout=min(15_000, timeout_ms))
            return
        except Exception as exc:  # noqa: BLE001
            last_error = exc
    raise RuntimeError(
        "Gmail 작성창을 찾지 못했습니다. Draft URL/계정 인덱스를 확인하세요."
    ) from last_error


def _click_mailsuite_schedule(page: Any) -> None:
    split_selectors = [
        "div[role='dialog'] div[aria-label*='More send options']",
        "div[role='dialog'] div[data-tooltip*='More send options']",
        "div[role='dialog'] div[aria-label*='추가 전송 옵션']",
        "div[role='dialog'] div[data-tooltip*='전송 옵션']",
        "div[role='dialog'] div[aria-label*='More send']",
    ]
    opened = False
    for selector in split_selectors:
        loc = page.locator(selector).first
        if loc.count() > 0:
            loc.click(timeout=5000)
            opened = True
            page.wait_for_timeout(800)
            break
    if not opened:
        # Send 버튼 옆 작은 화살표 후보
        arrow = page.locator("div[role='dialog'] div.T-I-J3").last
        if arrow.count() > 0:
            arrow.click(timeout=5000)
            opened = True
            page.wait_for_timeout(800)
    if not opened:
        raise RuntimeError(
            "Gmail Send 드롭다운을 열지 못했습니다. "
            "작성창이 열려 있는지, UI 언어/레이아웃을 확인하세요."
        )

    patterns = [
        re.compile(r"Mailsuite\s*schedule\s*send", re.I),
        re.compile(r"Mailtrack\s*schedule\s*send", re.I),
        re.compile(r"schedule\s*send", re.I),
        re.compile(r"예약\s*전송"),
    ]
    for pattern in patterns:
        item = page.get_by_text(pattern).first
        if item.count() > 0:
            item.click(timeout=8000)
            page.wait_for_timeout(1000)
            return
    raise RuntimeError(
        "「Mailsuite schedule send」 메뉴를 찾지 못했습니다. "
        "Chrome에 Mailsuite 확장이 설치·활성화되어 있는지 확인하세요."
    )


def _pick_custom_datetime(page: Any, send_at: datetime) -> None:
    custom_patterns = [
        re.compile(r"Customize date\s*&\s*time", re.I),
        re.compile(r"Customize date and time", re.I),
        re.compile(r"날짜 및 시간 맞춤설정"),
        re.compile(r"Customize", re.I),
    ]
    for pattern in custom_patterns:
        custom = page.get_by_text(pattern).first
        if custom.count() > 0:
            custom.click(timeout=5000)
            page.wait_for_timeout(800)
            break

    date_str = send_at.strftime("%Y-%m-%d")
    time_str = send_at.strftime("%H:%M")
    filled = False

    dt_local = page.locator("input[type='datetime-local']").first
    if dt_local.count() > 0:
        dt_local.fill(send_at.strftime("%Y-%m-%dT%H:%M"))
        filled = True
    else:
        date_input = page.locator(
            "input[type='date'], input[aria-label*='date' i], input[aria-label*='날짜']"
        ).first
        time_input = page.locator(
            "input[type='time'], input[aria-label*='time' i], input[aria-label*='시간']"
        ).first
        if date_input.count() > 0:
            date_input.fill(date_str)
            filled = True
        if time_input.count() > 0:
            time_input.fill(time_str)
            filled = True
        if not filled:
            inputs = page.locator(
                "div[role='dialog'] input, div[role='alertdialog'] input, "
                "div[role='presentation'] input"
            )
            count = inputs.count()
            if count >= 1:
                inputs.nth(0).fill(date_str)
                filled = True
            if count >= 2:
                inputs.nth(1).fill(time_str)

    if not filled:
        raise RuntimeError(
            "Mailsuite 예약 날짜/시간 입력란을 찾지 못했습니다. "
            f"수동으로 {date_str} {time_str} 에 예약해 주세요."
        )

    confirm_patterns = [
        re.compile(r"^Schedule send$", re.I),
        re.compile(r"Schedule send", re.I),
        re.compile(r"예약 전송"),
        re.compile(r"^Schedule$", re.I),
    ]
    for pattern in confirm_patterns:
        confirm = page.get_by_text(pattern).first
        if confirm.count() > 0:
            confirm.click(timeout=8000)
            page.wait_for_timeout(1500)
            return
    raise RuntimeError("Mailsuite 「Schedule send」 확인 버튼을 찾지 못했습니다.")


def _click_send(page: Any) -> None:
    selectors = [
        "div[role='dialog'] div[role='button'][aria-label='Send']",
        "div[role='dialog'] div[role='button'][aria-label='보내기']",
        "div[role='dialog'] div[data-tooltip*='Send']",
        "div[role='dialog'] div[data-tooltip*='보내기']",
    ]
    for selector in selectors:
        loc = page.locator(selector).first
        if loc.count() > 0:
            loc.click(timeout=8000)
            page.wait_for_timeout(1500)
            return
    send = page.get_by_text(re.compile(r"^(Send|보내기)$")).first
    if send.count() > 0:
        send.click(timeout=8000)
        page.wait_for_timeout(1500)
        return
    raise RuntimeError("Gmail Send 버튼을 찾지 못했습니다.")
