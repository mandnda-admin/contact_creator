"""유튜브 채널명/URL 입력값을 해석한다."""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import unquote, urlparse


_CHANNEL_ID_RE = re.compile(r"^UC[\w-]{20,}$")
_HANDLE_RE = re.compile(r"^@?[\w.-]{1,100}$")


@dataclass(frozen=True)
class ChannelQuery:
    """채널 조회 방식.

    kind:
      - channel_id: UC...
      - handle: @name / youtube.com/@name
      - username: /user/name 또는 /c/name (검색 보조)
      - search: 일반 텍스트 검색
    """

    kind: str
    value: str
    raw: str


def is_probably_url(text: str) -> bool:
    value = (text or "").strip()
    if not value:
        return False
    lowered = value.lower()
    if lowered.startswith(("http://", "https://")):
        return True
    if "youtube.com" in lowered or "youtu.be" in lowered:
        return True
    return False


def is_youtube_channel_url(text: str) -> bool:
    """유튜브 채널 주소로 보이는지 (영상 URL은 False)."""
    parsed = _parse_as_url(text)
    if parsed is None:
        return False
    host = (parsed.hostname or "").lower()
    if host not in {"youtube.com", "www.youtube.com", "m.youtube.com"}:
        return False
    path = (parsed.path or "").strip("/")
    if not path:
        return False
    first = path.split("/", 1)[0]
    if first in {"watch", "shorts", "embed", "live", "playlist", "results"}:
        return False
    if first == "channel":
        return True
    if first.startswith("@") or first in {"c", "user"}:
        return True
    return False


def classify_channel_query(text: str) -> ChannelQuery:
    raw = (text or "").strip()
    if not raw:
        return ChannelQuery(kind="search", value="", raw=raw)

    if _CHANNEL_ID_RE.match(raw):
        return ChannelQuery(kind="channel_id", value=raw, raw=raw)

    if raw.startswith("@") and _HANDLE_RE.match(raw):
        return ChannelQuery(kind="handle", value=raw.lstrip("@"), raw=raw)

    if is_youtube_channel_url(raw):
        parsed = _parse_as_url(raw)
        assert parsed is not None
        path = unquote((parsed.path or "").strip("/"))
        parts = [p for p in path.split("/") if p]
        if not parts:
            return ChannelQuery(kind="search", value=raw, raw=raw)
        if parts[0] == "channel" and len(parts) >= 2:
            channel_id = parts[1]
            if _CHANNEL_ID_RE.match(channel_id):
                return ChannelQuery(kind="channel_id", value=channel_id, raw=raw)
        if parts[0].startswith("@"):
            return ChannelQuery(kind="handle", value=parts[0].lstrip("@"), raw=raw)
        if parts[0] in {"c", "user"} and len(parts) >= 2:
            return ChannelQuery(kind="username", value=parts[1], raw=raw)
        # 기타 youtube path 는 검색으로
        return ChannelQuery(kind="search", value=parts[0], raw=raw)

    # URL처럼 보이지만 채널이 아니면 전체 문자열로 검색
    return ChannelQuery(kind="search", value=raw, raw=raw)


def _parse_as_url(text: str):
    value = (text or "").strip()
    if not value:
        return None
    if "://" not in value:
        if "youtube.com" in value.lower() or "youtu.be" in value.lower():
            value = "https://" + value.lstrip("/")
        else:
            return None
    try:
        parsed = urlparse(value)
    except ValueError:
        return None
    if not parsed.hostname:
        return None
    return parsed
