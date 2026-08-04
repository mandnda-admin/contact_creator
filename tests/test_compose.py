from pathlib import Path

from contact_creator.diff_utils import highlight_changes, highlight_changes_red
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
    subject = catalog.get_subject("benefit_add")
    text = catalog.read_text(subject)
    rendered = render_template(
        text,
        {
            "channel_title": "특촬특급",
            "title_blank1": "래플 캠페인",
        },
    )
    assert "특촬특급" in rendered
    assert "래플 캠페인" in rendered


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


def test_highlight_changes_red_marks_inserts():
    html = highlight_changes_red("안녕하세요", "안녕하셔요", mode="html")
    assert "#fca5a5" in html or "#dc2626" in html or "font-weight" in html
    assert "하셔요" in html or "요" in html
    # 삭제된 원문 조각은 최종본 기준 표시에서 생략
    plain = highlight_changes_red("abc", "abc", mode="html")
    assert "abc" in plain
    assert "#e5e7eb" in plain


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
    assert "제안을 드립니다" in html
    assert ("#fca5a5" in html) or ("#dc2626" in html)

def test_polish_blanks_prompt_parses_revised_vars(monkeypatch):
    from contact_creator.review import GeminiMailReviewer

    class FakeResponse:
        text = '{"revised_vars": {"title_blank1": "래플 캠페인"}, "changes": []}'

    class FakeModels:
        def generate_content(self, **_kwargs):
            return FakeResponse()

    class FakeClient:
        def __init__(self, *args, **kwargs):
            self.models = FakeModels()

    monkeypatch.setattr("contact_creator.review.genai.Client", FakeClient)
    reviewer = GeminiMailReviewer("fake-key")
    revised = reviewer.polish_blanks({"title_blank1": "래플  캠페인"})
    assert revised["title_blank1"] == "래플 캠페인"
    assert reviewer.polish_blanks({}) == {}
