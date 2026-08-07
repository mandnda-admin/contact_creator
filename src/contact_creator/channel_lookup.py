"""유튜브 채널명/URL 입력값을 해석한다."""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, unquote, urlparse


_CHANNEL_ID_RE = re.compile(r"^UC[\w-]{20,}$")
_HANDLE_RE = re.compile(r"^@?[\w.-]{1,100}$")
_VIDEO_ID_RE = re.compile(r"^[\w-]{11}$")

_YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "youtu.be",
    "www.youtu.be",
}


@dataclass(frozen=True)
class ChannelQuery:
    """채널 조회 방식.

    kind:
      - channel_id: UC...
      - handle: @name / youtube.com/@name
      - username: /user/name 또는 /c/name (검색 보조)
      - video_id: watch / youtu.be / shorts → 영상에서 채널 조회
      - search: 일반 텍스트 검색
      - invalid_url: URL처럼 보이지만 유튜브 채널로 연결되지 않음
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
    return _classify_youtube_path(text)[0] in {"channel_id", "handle", "username"}


def is_youtube_resolvable_url(text: str) -> bool:
    """채널 또는 영상 URL처럼, 유튜브 채널 정보로 연결 가능한지."""
    return _classify_youtube_path(text)[0] in {
        "channel_id",
        "handle",
        "username",
        "video_id",
    }


def classify_channel_query(text: str) -> ChannelQuery:
    raw = (text or "").strip()
    if not raw:
        return ChannelQuery(kind="search", value="", raw=raw)

    if _CHANNEL_ID_RE.match(raw):
        return ChannelQuery(kind="channel_id", value=raw, raw=raw)

    if raw.startswith("@") and _HANDLE_RE.match(raw):
        return ChannelQuery(kind="handle", value=raw.lstrip("@"), raw=raw)

    yt_kind, yt_value = _classify_youtube_path(raw)
    if yt_kind is not None:
        return ChannelQuery(kind=yt_kind, value=yt_value, raw=raw)

    # URL처럼 보이지만 유튜브 채널/영상으로 해석되지 않으면 잘못된 URL
    if is_probably_url(raw):
        return ChannelQuery(kind="invalid_url", value=raw, raw=raw)

    return ChannelQuery(kind="search", value=raw, raw=raw)


def _classify_youtube_path(text: str) -> tuple[str | None, str]:
    """유튜브 URL이면 (kind, value), 아니면 (None, "")."""
    parsed = _parse_as_url(text)
    if parsed is None:
        return None, ""
    host = (parsed.hostname or "").lower()
    if host not in _YOUTUBE_HOSTS:
        return None, ""

    path = unquote((parsed.path or "").strip("/"))
    parts = [p for p in path.split("/") if p]
    query = parse_qs(parsed.query or "")

    # youtu.be/<video_id>
    if host in {"youtu.be", "www.youtu.be"}:
        if parts and _VIDEO_ID_RE.match(parts[0]):
            return "video_id", parts[0]
        return None, ""

    if not parts:
        return None, ""

    first = parts[0]
    if first == "watch":
        video_id = (query.get("v") or [""])[0]
        if _VIDEO_ID_RE.match(video_id):
            return "video_id", video_id
        return None, ""

    if first in {"shorts", "embed", "live"} and len(parts) >= 2:
        if _VIDEO_ID_RE.match(parts[1]):
            return "video_id", parts[1]
        return None, ""

    if first in {"playlist", "results"}:
        return None, ""

    if first == "channel" and len(parts) >= 2:
        channel_id = parts[1]
        if _CHANNEL_ID_RE.match(channel_id):
            return "channel_id", channel_id
        return None, ""

    if first.startswith("@"):
        handle = first.lstrip("@")
        if handle:
            return "handle", handle
        return None, ""

    if first in {"c", "user"} and len(parts) >= 2:
        return "username", parts[1]

    return None, ""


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
