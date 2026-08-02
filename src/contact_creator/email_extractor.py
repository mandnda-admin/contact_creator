from __future__ import annotations

import re

EMAIL_RE = re.compile(
    r"(?i)(?<![A-Z0-9._%+-])([A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,})(?![A-Z0-9._%+-])"
)

# 흔한 더미/이미지 호스팅 주소 제외
BLOCKED_DOMAINS = {
    "example.com",
    "email.com",
    "sentry.io",
    "wixpress.com",
    "2x.png",
    "3x.png",
}


def extract_emails(text: str) -> list[str]:
    """채널 소개글 등에서 이메일 주소를 추출한다."""
    if not text:
        return []

    found: list[str] = []
    seen: set[str] = set()
    for match in EMAIL_RE.finditer(text):
        email = match.group(1).strip().lower().rstrip(".,;:)")
        domain = email.split("@", 1)[-1]
        if domain in BLOCKED_DOMAINS:
            continue
        if email in seen:
            continue
        seen.add(email)
        found.append(email)
    return found
