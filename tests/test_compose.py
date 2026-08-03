from pathlib import Path

from contact_creator.diff_utils import highlight_changes
from contact_creator.review import (
    MailReviewResult,
    ReviewChange,
    _parse_json_object,
    format_review_html,
)
from contact_creator.template_catalog import load_catalog, parse_vars, render_template


def test_parse_vars():
    assert parse_vars(["brand_name=든다", "pitch=협업 제안"]) == {
        "brand_name": "든다",
        "pitch": "협업 제안",
    }


def test_load_catalog_and_render():
    catalog = load_catalog(Path("templates/catalog.yaml"))
    subject = catalog.get_subject("product_review")
    text = catalog.read_text(subject)
    rendered = render_template(
        text,
        {
            "brand_name": "든다",
            "product_name": "액션피규어",
            "channel_title": "특촬특급",
        },
    )
    assert "든다" in rendered
    assert "액션피규어" in rendered
    assert "특촬특급" in rendered


def test_highlight_changes_rich_and_html():
    rich = highlight_changes("안녕 하세요", "안녕하세요", mode="rich")
    assert "[green]" in rich or "[red" in rich
    html = highlight_changes("안녕 하세요", "안녕하세요", mode="html")
    assert "ins" in html or "del" in html


def test_parse_json_object_with_fence():
    text = """```json
{"revised_subject": "제목", "revised_body": "본문", "changes": []}
```"""
    data = _parse_json_object(text)
    assert data["revised_subject"] == "제목"


def test_format_review_html_contains_colors():
    result = MailReviewResult(
        original_subject="협업 제안 드립니다",
        original_body="안녕하세요 채널 님",
        revised_subject="협업 제안을 드립니다",
        revised_body="안녕하세요, 채널 님",
        changes=[
            ReviewChange(
                field="subject",
                original="제안 드립니다",
                revised="제안을 드립니다",
                reason="조사",
            )
        ],
    )
    html = format_review_html(result)
    assert "ins" in html or "del" in html
    assert "제안을 드립니다" in html
