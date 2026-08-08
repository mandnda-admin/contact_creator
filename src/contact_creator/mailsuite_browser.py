"""Mailsuite Chrome 확장의 Schedule Send UI를 자동화한다.

Mailsuite에는 공개 예약 API가 없으므로, MailSuite가 설치된 Chrome에
Playwright(CDP)로 접속해 작성창에서 「Mailsuite schedule send」를 수행한다.

사전 조건:
1. Chrome에 Mailsuite 확장 설치 + Gmail 로그인
2. Chrome을 디버깅 포트로 실행:

   Google Chrome --remote-debugging-port=9222 --user-data-dir=...

Windows + Streamlit 에서는 Playwright 드라이버 subprocess 가
SelectorEventLoop 와 충돌하므로(NotImplementedError), 별도 프로세스에서 실행한다.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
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
    payload = {
        "draft_url": draft_url,
        "should_schedule": bool(decision.should_schedule and decision.send_at),
        "send_at": decision.send_at.isoformat() if decision.send_at else None,
        "cdp_url": cdp_url,
        "timeout_ms": int(timeout_ms),
        "headed_fallback": bool(headed_fallback),
        "user_data_dir": user_data_dir or "",
    }
    try:
        if _should_isolate_playwright():
            raw = _run_playwright_job_subprocess(payload)
        else:
            raw = _run_playwright_job(payload)
    except Exception as exc:  # noqa: BLE001
        return MailSuiteScheduleResult(
            status="failed",
            detail=_format_playwright_error(exc),
            send_at=decision.send_at,
        )

    send_at = decision.send_at
    if raw.get("send_at"):
        try:
            send_at = datetime.fromisoformat(str(raw["send_at"]))
        except ValueError:
            send_at = decision.send_at
    return MailSuiteScheduleResult(
        status=str(raw.get("status") or "failed"),
        detail=str(raw.get("detail") or ""),
        send_at=send_at,
    )


def _should_isolate_playwright() -> bool:
    """Streamlit/Windows SelectorEventLoop 충돌을 피하기 위해 분리 실행."""
    override = os.environ.get("CONTACT_CREATOR_PLAYWRIGHT_ISOLATE", "").strip().lower()
    if override in {"1", "true", "yes", "on"}:
        return True
    if override in {"0", "false", "no", "off"}:
        return False
    if sys.platform == "win32":
        return True
    try:
        asyncio.get_running_loop()
        return True
    except RuntimeError:
        return False


def _format_playwright_error(exc: BaseException) -> str:
    msg = str(exc) or exc.__class__.__name__
    if isinstance(exc, NotImplementedError) or "NotImplementedError" in msg:
        return (
            "Windows에서 Playwright 드라이버를 시작하지 못했습니다 "
            f"({msg}). Streamlit과 이벤트 루프가 충돌했을 수 있습니다. "
            "최신 zip으로 업데이트했는지 확인하고, Chrome을 Chrome디버그.bat 으로 "
            "띄운 뒤 다시 시도하세요."
        )
    return msg


def _run_playwright_job_subprocess(payload: dict[str, Any]) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="cc-mailsuite-") as tmp:
        in_path = Path(tmp) / "job.json"
        out_path = Path(tmp) / "result.json"
        in_path.write_text(
            json.dumps(payload, ensure_ascii=False),
            encoding="utf-8",
        )
        env = os.environ.copy()
        # Child process: force Proactor on Windows before Playwright starts.
        env["CONTACT_CREATOR_PLAYWRIGHT_CHILD"] = "1"
        cmd = [
            sys.executable,
            "-m",
            "contact_creator.mailsuite_browser",
            str(in_path),
            str(out_path),
        ]
        completed = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            check=False,
        )
        if out_path.exists():
            return json.loads(out_path.read_text(encoding="utf-8"))
        stderr = (completed.stderr or completed.stdout or "").strip()
        raise RuntimeError(
            f"Mailsuite Playwright 자식 프로세스 실패 "
            f"(exit={completed.returncode}). {stderr[:800]}"
        )


def _prepare_windows_event_loop() -> None:
    if sys.platform != "win32":
        return
    try:
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
    except Exception:  # noqa: BLE001
        pass
    try:
        loop = asyncio.ProactorEventLoop()
        asyncio.set_event_loop(loop)
    except Exception:  # noqa: BLE001
        pass


def _run_playwright_job(payload: dict[str, Any]) -> dict[str, Any]:
    _prepare_windows_event_loop()
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError(
            "playwright가 필요합니다. "
            "pip install 'contact-creator[mailsuite]' && playwright install chrome"
        ) from exc

    draft_url = str(payload["draft_url"])
    should_schedule = bool(payload.get("should_schedule"))
    send_at_raw = payload.get("send_at")
    send_at = datetime.fromisoformat(send_at_raw) if send_at_raw else None
    cdp_url = str(payload.get("cdp_url") or "http://127.0.0.1:9222")
    timeout_ms = int(payload.get("timeout_ms") or 90_000)
    headed_fallback = bool(payload.get("headed_fallback"))
    user_data_dir = str(payload.get("user_data_dir") or "") or None

    with sync_playwright() as playwright:
        browser = None
        context = None
        owns_context = False
        try:
            try:
                browser = playwright.chromium.connect_over_cdp(cdp_url)
                # 확장(MailSuite)은 기본 컨텍스트에만 있다. new_context() 금지.
                if not browser.contexts:
                    raise RuntimeError(
                        "CDP로 연결된 Chrome에 기본 컨텍스트가 없습니다. "
                        "Chrome디버그.bat 으로 Chrome을 다시 실행하세요."
                    )
                context = browser.contexts[0]
            except Exception as cdp_exc:
                if not headed_fallback:
                    raise RuntimeError(
                        f"Chrome CDP 연결 실패 ({cdp_url}): {cdp_exc}\n"
                        "1) Chrome을 모두 종료\n"
                        "2) Chrome디버그.bat 실행 (MailSuite 있는 프로필)\n"
                        "3) 열린 Gmail에 MailSuite 아이콘이 보이는지 확인 후 재시도"
                    ) from cdp_exc
                if not user_data_dir:
                    raise RuntimeError(
                        "headed fallback에는 Chrome 프로필 경로"
                        "(MAILSUITE_CHROME_USER_DATA_DIR)가 필요합니다."
                    ) from cdp_exc
                # persistent context 는 User Data 루트가 아니라 profile path 일 수 있음
                context = playwright.chromium.launch_persistent_context(
                    user_data_dir,
                    channel="chrome",
                    headless=False,
                    args=[
                        "--disable-blink-features=AutomationControlled",
                        "--enable-extensions",
                    ],
                    ignore_default_args=["--disable-extensions"],
                )
                owns_context = True

            page = _open_draft_page(context, draft_url, timeout_ms=timeout_ms)
            page.wait_for_timeout(2500)
            _wait_for_compose(page, timeout_ms=timeout_ms)
            _assert_mailsuite_available(page)

            if should_schedule and send_at is not None:
                _click_mailsuite_schedule(page)
                _pick_custom_datetime(page, send_at)
                return {
                    "status": "scheduled",
                    "detail": (
                        "Mailsuite schedule send 완료. "
                        "Gmail 왼쪽 메뉴의 Mailsuite scheduled 탭에서 확인하세요."
                    ),
                    "send_at": send_at.isoformat(),
                }

            _click_send(page)
            return {
                "status": "sent",
                "detail": "업무 시간이므로 MailSuite 추적 즉시 발송을 시도했습니다.",
                "send_at": None,
            }
        except Exception as exc:  # noqa: BLE001
            return {
                "status": "failed",
                "detail": _format_playwright_error(exc),
                "send_at": send_at.isoformat() if send_at else None,
            }
        finally:
            if owns_context and context is not None:
                try:
                    context.close()
                except Exception:  # noqa: BLE001
                    pass


def _open_draft_page(context: Any, draft_url: str, *, timeout_ms: int) -> Any:
    """기본 컨텍스트에서 초안을 연다 (확장 유지)."""
    # 기존 빈 about:blank 탭이 있으면 재사용
    for page in list(getattr(context, "pages", []) or []):
        try:
            url = (page.url or "").lower()
        except Exception:  # noqa: BLE001
            continue
        if url in {"", "about:blank", "chrome://newtab/", "chrome://new-tab-page/"}:
            page.goto(draft_url, wait_until="domcontentloaded", timeout=timeout_ms)
            return page
    page = context.new_page()
    page.goto(draft_url, wait_until="domcontentloaded", timeout=timeout_ms)
    return page


def _assert_mailsuite_available(page: Any) -> None:
    """Send 메뉴에 Mailsuite 항목이 있는지 빠르게 확인한다."""
    # 작성창이 뜬 뒤 확장 주입을 조금 기다림
    page.wait_for_timeout(1500)
    markers = page.get_by_text(
        re.compile(r"Mailsuite|Mailtrack|schedule\s*send|예약\s*전송", re.I)
    )
    # 메뉴를 열기 전에는 안 보일 수 있으므로, 없으면 드롭다운만 열어 재확인
    if markers.count() > 0:
        return
    split_selectors = [
        "div[role='dialog'] div[aria-label*='More send options']",
        "div[role='dialog'] div[data-tooltip*='More send options']",
        "div[role='dialog'] div[aria-label*='추가 전송 옵션']",
        "div[role='dialog'] div[data-tooltip*='전송 옵션']",
    ]
    for selector in split_selectors:
        loc = page.locator(selector).first
        if loc.count() > 0:
            loc.click(timeout=3000)
            page.wait_for_timeout(600)
            break
    if page.get_by_text(re.compile(r"Mailsuite|Mailtrack|schedule\s*send", re.I)).count() > 0:
        # 메뉴를 다시 닫아 이후 클릭 로직이 열 수 있게 Escape
        try:
            page.keyboard.press("Escape")
        except Exception:  # noqa: BLE001
            pass
        return
    raise RuntimeError(
        "이 Chrome/Gmail 창에 MailSuite 확장이 보이지 않습니다.\n"
        "1) Chrome을 모두 종료\n"
        "2) Chrome디버그.bat 재실행\n"
        "3) 열린 창에서 MailSuite(Mailtrack) 아이콘/확장이 활성화인지 확인\n"
        "4) 확장이 다른 Chrome 프로필에만 있다면, 그 프로필로 디버그 실행되도록 "
        "CONTACT_CREATOR_CHROME_PROFILE_DIRECTORY 를 설정하세요."
    )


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
        "Chrome디버그.bat 으로 연 Chrome에 Mailsuite 확장이 설치·활성화되어 있는지, "
        "Gmail에 로그인되어 있는지 확인하세요. "
        "(빈 contact-creator-chrome 프로필이 아니라 평소 Chrome 프로필을 써야 합니다.)"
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


def _subprocess_main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print(
            "usage: python -m contact_creator.mailsuite_browser <in.json> <out.json>",
            file=sys.stderr,
        )
        return 2
    in_path = Path(args[0])
    out_path = Path(args[1])
    payload = json.loads(in_path.read_text(encoding="utf-8"))
    result = _run_playwright_job(payload)
    out_path.write_text(
        json.dumps(result, ensure_ascii=False),
        encoding="utf-8",
    )
    return 0 if result.get("status") != "failed" else 1


if __name__ == "__main__":
    raise SystemExit(_subprocess_main())
