from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from google import genai

from contact_creator.diff_utils import highlight_changes, highlight_changes_red


REVIEW_PROMPT = """당신은 한국어 비즈니스 메일 교정 전문가입니다.
아래 메일 제목과 본문, 채널명, 공란(vars)의 문법, 맞춤법, 문맥, 어색한 표현만 교정하세요.

규칙:
- 의미와 제안 내용은 유지하세요.
- 과한 문체 변경은 하지 마세요.
- 사실 관계를 새로 지어내지 마세요.
- revised_vars에는 입력으로 받은 공란 키만 포함하세요.
- 반드시 JSON만 출력하세요. 마크다운 코드블록 금지.

JSON 스키마:
{
  "revised_subject": "교정된 제목",
  "revised_body": "교정된 본문",
  "revised_channel_title": "교정된 채널명",
  "revised_vars": {"변수명": "교정된 값"},
  "changes": [
    {
      "field": "subject|body|channel_title|변수명",
      "original": "원문 일부",
      "revised": "수정문 일부",
      "reason": "짧은 이유"
    }
  ]
}
"""

POLISH_BLANKS_PROMPT = """당신은 한국어 비즈니스 메일 교정 전문가입니다.
아래는 메일 템플릿의 사용자 입력 공란(vars)입니다.
각 공란 값의 오타, 맞춤법, 문법, 문맥, 어색한 표현만 교정하세요.

규칙:
- 템플릿 고정 문구·제목·본문 전체·채널명은 다루지 마세요.
- 의미와 제안 내용은 유지하세요.
- 과한 문체 변경은 하지 마세요.
- 사실 관계를 새로 지어내지 마세요.
- revised_vars에는 입력으로 받은 키만 모두 포함하세요. 키가 빠지면 안 됩니다.
- 반드시 JSON만 출력하세요. 마크다운 코드블록 금지.

JSON 스키마:
{
  "revised_vars": {"변수명": "교정된 값"},
  "changes": [
    {
      "field": "변수명",
      "original": "원문 일부",
      "revised": "수정문 일부",
      "reason": "짧은 이유"
    }
  ]
}
"""


@dataclass
class ReviewChange:
    field: str
    original: str
    revised: str
    reason: str = ""


@dataclass
class MailReviewResult:
    original_subject: str
    original_body: str
    revised_subject: str
    revised_body: str
    revised_channel_title: str = ""
    revised_vars: dict[str, str] = field(default_factory=dict)
    changes: list[ReviewChange] = field(default_factory=list)
    model: str = ""

    @property
    def changed(self) -> bool:
        return (
            self.original_subject != self.revised_subject
            or self.original_body != self.revised_body
            or bool(self.changes)
            or bool(self.revised_vars)
        )


class GeminiMailReviewer:
    def __init__(self, api_key: str, model: str = "gemini-flash-lite-latest") -> None:
        self.model = model
        self._client = genai.Client(api_key=api_key)

    def review(
        self,
        subject: str,
        body: str,
        *,
        channel_title: str = "",
        vars_map: dict[str, str] | None = None,
    ) -> MailReviewResult:
        vars_map = vars_map or {}
        prompt = (
            f"{REVIEW_PROMPT}\n\n"
            f"[채널명]\n{channel_title}\n\n"
            f"[공란 vars]\n{json.dumps(vars_map, ensure_ascii=False)}\n\n"
            f"[제목]\n{subject}\n\n"
            f"[본문]\n{body}\n"
        )
        response = self._client.models.generate_content(
            model=self.model,
            contents=prompt,
        )
        payload = _parse_json_object(response.text or "")
        changes = [
            ReviewChange(
                field=str(item.get("field") or "body"),
                original=str(item.get("original") or ""),
                revised=str(item.get("revised") or ""),
                reason=str(item.get("reason") or ""),
            )
            for item in payload.get("changes") or []
            if isinstance(item, dict)
        ]
        revised_subject = str(payload.get("revised_subject") or subject).strip()
        revised_body = str(payload.get("revised_body") or body).strip()
        revised_channel_title = str(
            payload.get("revised_channel_title") or channel_title
        ).strip()
        raw_vars = payload.get("revised_vars") or {}
        revised_vars: dict[str, str] = {}
        if isinstance(raw_vars, dict):
            revised_vars = {str(k): str(v) for k, v in raw_vars.items()}
        return MailReviewResult(
            original_subject=subject,
            original_body=body,
            revised_subject=revised_subject,
            revised_body=revised_body,
            revised_channel_title=revised_channel_title,
            revised_vars=revised_vars,
            changes=changes,
            model=self.model,
        )

    def polish_blanks(self, vars_map: dict[str, str]) -> dict[str, str]:
        """사용자가 입력한 공란(vars)만 교정한다. 템플릿 고정 문구는 건드리지 않는다."""
        if not vars_map:
            return {}
        prompt = (
            f"{POLISH_BLANKS_PROMPT}\n\n"
            f"[공란 vars]\n{json.dumps(vars_map, ensure_ascii=False)}\n"
        )
        response = self._client.models.generate_content(
            model=self.model,
            contents=prompt,
        )
        payload = _parse_json_object(response.text or "")
        raw_vars = payload.get("revised_vars") or {}
        revised: dict[str, str] = {}
        if isinstance(raw_vars, dict):
            for key, original in vars_map.items():
                if key in raw_vars:
                    revised[key] = str(raw_vars[key])
                else:
                    revised[key] = original
            # 알 수 없는 키는 무시
        else:
            revised = dict(vars_map)
        return revised


def format_review_for_console(result: MailReviewResult) -> str:
    """터미널용: 수정된 부분을 Rich 마크업으로 강조."""
    subject_view = highlight_changes(result.original_subject, result.revised_subject)
    body_view = highlight_changes(result.original_body, result.revised_body)
    lines = [
        f"[bold]모델:[/bold] {result.model}",
        "",
        "[bold]제목 (수정 표시)[/bold]",
        subject_view,
        "",
        "[bold]본문 (수정 표시)[/bold]",
        body_view,
    ]
    if result.changes:
        lines.append("")
        lines.append("[bold]변경 목록[/bold]")
        for index, change in enumerate(result.changes, start=1):
            lines.append(
                f"{index}. ({change.field}) "
                f"[red]{change.original}[/red] → [green]{change.revised}[/green]"
                + (f" — {change.reason}" if change.reason else "")
            )
    return "\n".join(lines)


def format_review_html(result: MailReviewResult) -> str:
    """HTML 미리보기용: 수정 구간을 붉은색으로 표시."""
    subject_html = highlight_changes_red(
        result.original_subject, result.revised_subject, mode="html"
    )
    body_html = highlight_changes_red(
        result.original_body, result.revised_body, mode="html"
    )
    change_rows = "".join(
        (
            "<li><b>"
            f"{_escape_html(change.field)}</b>: "
            f"<span style='color:#9ca3af;text-decoration:line-through'>"
            f"{_escape_html(change.original)}</span> → "
            f"<span style='color:#dc2626;font-weight:600'>"
            f"{_escape_html(change.revised)}</span>"
            f"{(' — ' + _escape_html(change.reason)) if change.reason else ''}"
            "</li>"
        )
        for change in result.changes
    )
    return f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><title>메일 검수 미리보기</title>
<style>
body {{ font-family: Pretendard, Apple SD Gothic Neo, sans-serif; line-height:1.6; padding:24px; }}
.card {{ border:1px solid #e5e7eb; border-radius:12px; padding:16px; margin-bottom:16px; }}
</style></head><body>
<h1>메일 검수 미리보기</h1>
<div class="card"><h2>제목</h2><div>{subject_html}</div></div>
<div class="card"><h2>본문</h2><div>{body_html}</div></div>
<div class="card"><h2>변경 목록</h2><ul>{change_rows or '<li>변경 없음</li>'}</ul></div>
</body></html>
"""


def _parse_json_object(text: str) -> dict:
    cleaned = text.strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned)
    if fence:
        cleaned = fence.group(1).strip()
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start < 0 or end <= start:
            raise ValueError("LLM 응답에서 JSON을 파싱하지 못했습니다.") from None
        data = json.loads(cleaned[start : end + 1])
    if not isinstance(data, dict):
        raise ValueError("LLM 응답 JSON이 객체가 아닙니다.")
    return data


def _escape_html(value: str) -> str:
    return (
        value.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )
