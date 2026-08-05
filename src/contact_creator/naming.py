from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path


_UNSAFE = re.compile(r"[^\w\-가-힣]+", re.UNICODE)


def sanitize_filename_part(value: str, *, max_length: int = 40) -> str:
    """파일명에 쓸 수 있게 키워드 등을 정리한다."""
    cleaned = _UNSAFE.sub("_", value.strip())
    cleaned = cleaned.strip("._") or "keyword"
    return cleaned[:max_length]


def build_search_output_stem(
    *,
    keyword: str,
    days: int | None,
    months: int,
    started_at: datetime | None = None,
) -> str:
    """timestamp_키워드_daysN_monthsN 형태의 파일명 stem을 만든다."""
    ts = (started_at or datetime.now()).strftime("%Y%m%d_%H%M%S")
    kw = sanitize_filename_part(keyword)
    days_part = f"days{days}" if days is not None else "daysNA"
    months_part = f"months{months}"
    return f"{ts}_{kw}_{days_part}_{months_part}"


def default_content_output_paths(
    *,
    keyword: str,
    days: int | None,
    months: int,
    started_at: datetime | None = None,
    output_dir: Path = Path("output"),
) -> tuple[Path, Path]:
    """콘텐츠 검색 결과 / 채널 CSV 기본 경로를 반환한다."""
    stem = build_search_output_stem(
        keyword=keyword,
        days=days,
        months=months,
        started_at=started_at,
    )
    return (
        output_dir / f"{stem}_content.csv",
        output_dir / f"{stem}_channels.csv",
    )
