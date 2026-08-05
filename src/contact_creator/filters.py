from __future__ import annotations

from contact_creator.models import (
    ChannelCandidate,
    ChannelContentMatch,
    SearchFilters,
)


def _contains_any(text: str, keywords: list[str]) -> bool:
    lowered = text.lower()
    return any(keyword.lower() in lowered for keyword in keywords)


def matches_filters(channel: ChannelCandidate, filters: SearchFilters) -> bool:
    if channel.subscriber_count < filters.min_subscribers:
        return False

    if (
        filters.max_subscribers is not None
        and channel.subscriber_count > filters.max_subscribers
    ):
        return False

    if channel.video_count < filters.min_videos:
        return False

    if filters.countries:
        country = (channel.country or "").upper()
        allowed = {c.upper() for c in filters.countries}
        if country not in allowed:
            return False

    haystack = f"{channel.title}\n{channel.description}"
    if filters.include_keywords and not _contains_any(
        haystack, filters.include_keywords
    ):
        return False

    if filters.exclude_keywords and _contains_any(
        haystack, filters.exclude_keywords
    ):
        return False

    if filters.require_email and not channel.emails:
        return False

    return True


def apply_filters(
    channels: list[ChannelCandidate], filters: SearchFilters
) -> list[ChannelCandidate]:
    return [channel for channel in channels if matches_filters(channel, filters)]


def apply_content_filters(
    matches: list[ChannelContentMatch], filters: SearchFilters
) -> list[ChannelContentMatch]:
    """채널 단위 기존 필터를 콘텐츠 검색 결과에 적용한다."""
    return [
        match
        for match in matches
        if matches_filters(match.channel, filters) and match.videos
    ]
