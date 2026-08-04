from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from contact_creator.schedule_time import (
    decide_send_schedule,
    format_schedule_ko,
    next_weekday_morning,
)

TZ = ZoneInfo("Asia/Seoul")


def _dt(value: str) -> datetime:
    return datetime.fromisoformat(value).replace(tzinfo=TZ)


def test_after_3pm_schedules_next_morning():
    decision = decide_send_schedule(_dt("2026-08-04T15:00:00"))  # Tue
    assert decision.should_schedule
    assert decision.send_at == _dt("2026-08-05T09:00:00")  # Wed


def test_after_3pm_friday_goes_to_monday():
    decision = decide_send_schedule(_dt("2026-08-07T16:30:00"))  # Fri
    assert decision.should_schedule
    assert decision.send_at == _dt("2026-08-10T09:00:00")  # Mon


def test_saturday_goes_to_monday():
    decision = decide_send_schedule(_dt("2026-08-08T11:00:00"))  # Sat
    assert decision.send_at == _dt("2026-08-10T09:00:00")


def test_sunday_goes_to_monday():
    decision = decide_send_schedule(_dt("2026-08-09T20:00:00"))  # Sun
    assert decision.send_at == _dt("2026-08-10T09:00:00")


def test_before_9am_schedules_today():
    decision = decide_send_schedule(_dt("2026-08-04T08:30:00"))  # Tue
    assert decision.send_at == _dt("2026-08-04T09:00:00")


def test_business_hours_immediate():
    decision = decide_send_schedule(_dt("2026-08-04T11:00:00"))
    assert decision.mode == "immediate"
    assert decision.send_at is None
    assert "즉시" in format_schedule_ko(decision)


def test_next_weekday_morning_skips_weekend():
    sat = _dt("2026-08-08T09:00:00")
    assert next_weekday_morning(sat, tz=TZ) == _dt("2026-08-10T09:00:00")
