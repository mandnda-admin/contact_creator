"""메일 예약 시각 계산 (Mailsuite 스케줄용).

규칙:
- 현재 시각이 오후 3시(15:00) 이상이면 → 다음날 아침 9시
- 그 다음날이 토/일이면 → 가장 가까운 월요일 아침 9시
- 오전 9시 이전이면 → 오늘 아침 9시 (주말이면 월요일 9시)
- 평일 09:00~15:00 이면 → 즉시 발송 권장 (예약 시각 없음)
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

CUTOFF_HOUR = 15
SEND_HOUR = 9


@lru_cache(maxsize=1)
def default_tz() -> ZoneInfo:
    """Windows 등 IANA DB가 없는 환경은 tzdata 패키지가 필요."""
    try:
        return ZoneInfo("Asia/Seoul")
    except ZoneInfoNotFoundError as exc:
        raise RuntimeError(
            "타임존 'Asia/Seoul' 을 찾을 수 없습니다. "
            "pip install tzdata 후 다시 실행하세요."
        ) from exc


# 하위 호환: 모듈 import 시 ZoneInfo를 바로 만들지 않음 (Windows 500 방지)
DEFAULT_TZ: ZoneInfo | None = None


@dataclass(frozen=True)
class ScheduleDecision:
    """예약 여부 및 목표 시각."""

    mode: str  # "schedule" | "immediate"
    send_at: datetime | None
    reason: str

    @property
    def should_schedule(self) -> bool:
        return self.mode == "schedule" and self.send_at is not None


def _at_nine(day: datetime, tz: ZoneInfo) -> datetime:
    return day.astimezone(tz).replace(
        hour=SEND_HOUR, minute=0, second=0, microsecond=0
    )


def next_weekday_morning(
    start_day: datetime,
    *,
    tz: ZoneInfo | None = None,
) -> datetime:
    """start_day(로컬 날짜 기준)부터 가장 가까운 평일 09:00."""
    zone = tz or default_tz()
    candidate = _at_nine(start_day, zone)
    while candidate.weekday() >= 5:  # 5=토, 6=일
        candidate += timedelta(days=1)
        candidate = _at_nine(candidate, zone)
    return candidate


def decide_send_schedule(
    now: datetime | None = None,
    *,
    tz: ZoneInfo | None = None,
    cutoff_hour: int = CUTOFF_HOUR,
) -> ScheduleDecision:
    """현재 시각 기준으로 MailSuite 예약/즉시 발송을 결정한다."""
    zone = tz or default_tz()
    current = (now or datetime.now(zone)).astimezone(zone)

    if current.weekday() >= 5:
        send_at = next_weekday_morning(current, tz=zone)
        return ScheduleDecision(
            mode="schedule",
            send_at=send_at,
            reason="주말이므로 가장 가까운 평일 아침 9시에 예약",
        )

    if current.hour >= cutoff_hour:
        tomorrow = current + timedelta(days=1)
        send_at = next_weekday_morning(tomorrow, tz=zone)
        return ScheduleDecision(
            mode="schedule",
            send_at=send_at,
            reason=(
                f"오후 {cutoff_hour % 12 or 12}시 이후이므로 "
                f"{'다음날' if send_at.date() == tomorrow.date() else '다음 평일'} "
                "아침 9시에 예약"
            ),
        )

    if current.hour < SEND_HOUR:
        send_at = _at_nine(current, zone)
        return ScheduleDecision(
            mode="schedule",
            send_at=send_at,
            reason="오전 9시 이전이므로 오늘 아침 9시에 예약",
        )

    return ScheduleDecision(
        mode="immediate",
        send_at=None,
        reason="평일 업무 시간(09:00~15:00)이므로 즉시 발송(추적)",
    )


def format_schedule_ko(decision: ScheduleDecision) -> str:
    if decision.should_schedule and decision.send_at is not None:
        stamp = decision.send_at.strftime("%Y-%m-%d %H:%M %Z")
        return f"{decision.reason} → {stamp}"
    return decision.reason
