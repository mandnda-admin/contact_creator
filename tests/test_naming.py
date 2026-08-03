from datetime import datetime
from pathlib import Path

from contact_creator.naming import (
    build_search_output_stem,
    default_content_output_paths,
    sanitize_filename_part,
)


def test_sanitize_filename_part():
    assert sanitize_filename_part("스파이더맨") == "스파이더맨"
    assert sanitize_filename_part("액션합금 제이데커") == "액션합금_제이데커"
    assert "/" not in sanitize_filename_part("a/b:c*")


def test_build_search_output_stem_with_days():
    started = datetime(2026, 8, 3, 13, 6, 15)
    stem = build_search_output_stem(
        keyword="스파이더맨",
        days=3,
        months=3,
        started_at=started,
    )
    assert stem == "20260803_130615_스파이더맨_days3_months3"


def test_build_search_output_stem_without_days():
    started = datetime(2026, 8, 3, 13, 6, 15)
    stem = build_search_output_stem(
        keyword="에어프라이어",
        days=None,
        months=2,
        started_at=started,
    )
    assert stem == "20260803_130615_에어프라이어_daysNA_months2"


def test_default_content_output_paths():
    started = datetime(2026, 8, 3, 13, 6, 15)
    content, channels = default_content_output_paths(
        keyword="스파이더맨",
        days=3,
        months=3,
        started_at=started,
        output_dir=Path("output"),
    )
    assert content == Path(
        "output/20260803_130615_스파이더맨_days3_months3_content.csv"
    )
    assert channels == Path(
        "output/20260803_130615_스파이더맨_days3_months3_channels.csv"
    )
