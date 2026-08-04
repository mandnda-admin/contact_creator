from __future__ import annotations

import difflib
import html


def highlight_changes(
    original: str,
    revised: str,
    *,
    mode: str = "rich",
) -> str:
    """원문 대비 수정문을 색 강조한다.

    여러 줄이면 줄 단위, 한 줄이면 문자 단위로 비교한다.
    mode=rich: Rich 마크업 / mode=html: HTML span
    """
    if original == revised:
        return _plain(revised, mode=mode)

    if "\n" in original or "\n" in revised:
        return _highlight_lines(original, revised, mode=mode)
    return _highlight_chars(original, revised, mode=mode)


def _highlight_chars(original: str, revised: str, *, mode: str) -> str:
    matcher = difflib.SequenceMatcher(a=original, b=revised)
    parts: list[str] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            parts.append(_plain(revised[j1:j2], mode=mode))
        elif tag == "insert":
            parts.append(_mark(revised[j1:j2], kind="ins", mode=mode))
        elif tag == "delete":
            parts.append(_mark(original[i1:i2], kind="del", mode=mode))
        elif tag == "replace":
            parts.append(_mark(original[i1:i2], kind="del", mode=mode))
            parts.append(_mark(revised[j1:j2], kind="ins", mode=mode))
    return "".join(parts)


def _highlight_lines(original: str, revised: str, *, mode: str) -> str:
    original_lines = original.splitlines()
    revised_lines = revised.splitlines()
    matcher = difflib.SequenceMatcher(a=original_lines, b=revised_lines)
    parts: list[str] = []
    sep = "<br>\n" if mode == "html" else "\n"
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for line in revised_lines[j1:j2]:
                parts.append(_plain(line, mode=mode))
        elif tag == "insert":
            for line in revised_lines[j1:j2]:
                parts.append(_mark(line, kind="ins", mode=mode))
        elif tag == "delete":
            for line in original_lines[i1:i2]:
                parts.append(_mark(line, kind="del", mode=mode))
        elif tag == "replace":
            # 같은 위치 줄끼리 문자 단위로 더 자세히 표시
            old = original_lines[i1:i2]
            new = revised_lines[j1:j2]
            width = max(len(old), len(new))
            for offset in range(width):
                left = old[offset] if offset < len(old) else ""
                right = new[offset] if offset < len(new) else ""
                if left and right:
                    parts.append(_highlight_chars(left, right, mode=mode))
                elif right:
                    parts.append(_mark(right, kind="ins", mode=mode))
                elif left:
                    parts.append(_mark(left, kind="del", mode=mode))
    return sep.join(parts)


def _plain(text: str, *, mode: str) -> str:
    return html.escape(text) if mode == "html" else text


def _mark(text: str, *, kind: str, mode: str) -> str:
    if not text:
        return ""
    if mode == "html":
        css = "ins" if kind == "ins" else "del"
        return f'<span class="{css}">{html.escape(text)}</span>'
    if kind == "ins":
        return f"[green]{text}[/green]"
    return f"[red strike]{text}[/red strike]"


def highlight_changes_red(
    original: str,
    revised: str,
    *,
    mode: str = "html",
) -> str:
    """변경된(추가/교체된) 텍스트만 붉은색으로 강조한다. 삭제는 표시하지 않는다."""
    if original == revised:
        if mode == "html":
            return (
                f'<span style="color:#e5e7eb">{html.escape(revised)}</span>'
                if revised
                else ""
            )
        return revised

    if "\n" in original or "\n" in revised:
        return _highlight_lines_red(original, revised, mode=mode)
    return _highlight_chars_red(original, revised, mode=mode)


def _mark_red(text: str, *, mode: str) -> str:
    if not text:
        return ""
    if mode == "html":
        return (
            f'<span style="color:#fca5a5;font-weight:700;'
            f'background:#7f1d1d;border-radius:3px;padding:0 2px">'
            f"{html.escape(text)}</span>"
        )
    return f"[red]{text}[/red]"


def _plain_text(text: str, *, mode: str) -> str:
    if mode == "html":
        return (
            f'<span style="color:#e5e7eb">{html.escape(text)}</span>'
            if text
            else ""
        )
    return text


def _highlight_chars_red(original: str, revised: str, *, mode: str) -> str:
    matcher = difflib.SequenceMatcher(a=original, b=revised)
    parts: list[str] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            parts.append(_plain_text(revised[j1:j2], mode=mode))
        elif tag == "insert":
            parts.append(_mark_red(revised[j1:j2], mode=mode))
        elif tag == "replace":
            parts.append(_mark_red(revised[j1:j2], mode=mode))
        # delete: omit from display (최종본 기준)
    return "".join(parts)


def _highlight_lines_red(original: str, revised: str, *, mode: str) -> str:
    original_lines = original.splitlines()
    revised_lines = revised.splitlines()
    matcher = difflib.SequenceMatcher(a=original_lines, b=revised_lines)
    parts: list[str] = []
    sep = "<br>\n" if mode == "html" else "\n"
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for line in revised_lines[j1:j2]:
                parts.append(_plain_text(line, mode=mode))
        elif tag in {"insert", "replace"}:
            old = original_lines[i1:i2]
            new = revised_lines[j1:j2]
            width = max(len(old), len(new))
            for offset in range(width):
                left = old[offset] if offset < len(old) else ""
                right = new[offset] if offset < len(new) else ""
                if left and right:
                    parts.append(_highlight_chars_red(left, right, mode=mode))
                elif right:
                    parts.append(_mark_red(right, mode=mode))
        # delete omitted
    return sep.join(parts)
