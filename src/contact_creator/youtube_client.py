from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from googleapiclient.discovery import build

from contact_creator.email_extractor import extract_emails
from contact_creator.models import (
    ChannelCandidate,
    ChannelContentMatch,
    ContentSearchFilters,
    SearchFilters,
    VideoMatch,
)


def published_after_iso(
    months: int = 3,
    *,
    days: int | None = None,
    now: datetime | None = None,
) -> str:
    """최근 N일 또는 N개월 컷오프를 RFC3339(Z)로 반환한다. days가 있으면 우선."""
    current = now or datetime.now(timezone.utc)
    if days is not None:
        if days < 1:
            raise ValueError("days는 1 이상이어야 합니다.")
        cutoff = current - timedelta(days=days)
    else:
        if months < 1:
            raise ValueError("months는 1 이상이어야 합니다.")
        # 달 길이 차이를 피하기 위해 30일 단위로 계산
        cutoff = current - timedelta(days=30 * months)
    return cutoff.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_published_at(value: str) -> datetime | None:
    if not value:
        return None
    try:
        # 예: 2026-07-21T03:25:49Z
        normalized = value.replace("Z", "+00:00")
        return datetime.fromisoformat(normalized).astimezone(timezone.utc)
    except ValueError:
        return None


def text_has_keywords(
    text: str,
    keywords: list[str],
    *,
    require_all: bool = False,
) -> bool:
    if not keywords:
        return True
    lowered = text.lower()
    matched = [keyword.lower() in lowered for keyword in keywords]
    return all(matched) if require_all else any(matched)


class YouTubeClient:
    def __init__(self, api_key: str) -> None:
        self._youtube = build("youtube", "v3", developerKey=api_key)

    def search_channels(self, filters: SearchFilters) -> list[ChannelCandidate]:
        channel_ids = self._search_channel_ids(filters)
        if not channel_ids:
            return []
        return self.get_channels(channel_ids)

    def search_content(
        self, filters: ContentSearchFilters
    ) -> list[ChannelContentMatch]:
        """최근 기간 내 영상 중 키워드·조회수 조건을 만족하는 채널/콘텐츠를 찾는다."""
        if not filters.content_keywords:
            raise ValueError("content_keywords가 비어 있습니다.")

        if filters.source == "popular":
            video_ids = self._popular_video_ids(filters)
        else:
            video_ids = self._search_video_ids(filters)
        if not video_ids:
            return []

        videos = self.get_videos(video_ids)
        cutoff = published_after_iso(filters.months, days=filters.days)
        matched_videos = [
            video
            for video in videos
            if self._video_matches_content_filters(video, filters, cutoff=cutoff)
        ]
        if not matched_videos:
            return []

        videos_by_channel: dict[str, list[VideoMatch]] = {}
        for video in matched_videos:
            videos_by_channel.setdefault(video.channel_id, []).append(video)

        channels = {
            channel.channel_id: channel
            for channel in self.get_channels(list(videos_by_channel.keys()))
        }

        results: list[ChannelContentMatch] = []
        for channel_id, channel_videos in videos_by_channel.items():
            channel = channels.get(channel_id)
            if channel is None:
                continue
            channel_videos.sort(key=lambda item: item.view_count, reverse=True)
            results.append(
                ChannelContentMatch(channel=channel, videos=channel_videos)
            )

        # 매칭 영상 조회수 합 기준으로 정렬
        results.sort(
            key=lambda item: sum(video.view_count for video in item.videos),
            reverse=True,
        )
        return results

    def _search_channel_ids(self, filters: SearchFilters) -> list[str]:
        ids: list[str] = []
        page_token: str | None = None
        remaining = max(1, filters.max_results)

        while remaining > 0:
            page_size = min(50, remaining)
            request_kwargs: dict[str, Any] = {
                "part": "snippet",
                "type": "channel",
                "q": filters.query,
                "maxResults": page_size,
            }
            if filters.region_code:
                request_kwargs["regionCode"] = filters.region_code
            if filters.relevance_language:
                request_kwargs["relevanceLanguage"] = filters.relevance_language
            if page_token:
                request_kwargs["pageToken"] = page_token

            response = self._youtube.search().list(**request_kwargs).execute()
            for item in response.get("items", []):
                channel_id = item.get("snippet", {}).get("channelId") or item.get(
                    "id", {}
                ).get("channelId")
                if channel_id and channel_id not in ids:
                    ids.append(channel_id)

            page_token = response.get("nextPageToken")
            remaining = filters.max_results - len(ids)
            if not page_token:
                break

        return ids[: filters.max_results]

    def _search_video_ids(self, filters: ContentSearchFilters) -> list[str]:
        ids: list[str] = []
        page_token: str | None = None
        remaining = max(1, filters.max_videos)
        query = " ".join(filters.content_keywords)
        published_after = published_after_iso(filters.months, days=filters.days)
        order = filters.order or "viewCount"

        while remaining > 0:
            page_size = min(50, remaining)
            request_kwargs: dict[str, Any] = {
                "part": "snippet",
                "type": "video",
                "q": query,
                "maxResults": page_size,
                "order": order,
                "publishedAfter": published_after,
            }
            if filters.region_code:
                request_kwargs["regionCode"] = filters.region_code
            if filters.relevance_language:
                request_kwargs["relevanceLanguage"] = filters.relevance_language
            if page_token:
                request_kwargs["pageToken"] = page_token

            response = self._youtube.search().list(**request_kwargs).execute()
            for item in response.get("items", []):
                video_id = item.get("id", {}).get("videoId")
                if video_id and video_id not in ids:
                    ids.append(video_id)

            page_token = response.get("nextPageToken")
            remaining = filters.max_videos - len(ids)
            if not page_token:
                break

        return ids[: filters.max_videos]

    def _popular_video_ids(self, filters: ContentSearchFilters) -> list[str]:
        """지역별 mostPopular(인기) 차트에서 후보 영상 ID를 가져온다.

        YouTube Data API는 '인기 급상승' 탭과 동일한 알고리즘을 제공하지 않는다.
        chart=mostPopular 는 지역 인기 영상에 가장 가까운 공식 엔드포인트다.
        """
        ids: list[str] = []
        page_token: str | None = None
        remaining = max(1, min(filters.max_videos, 50))
        region = filters.region_code or (
            filters.countries[0] if filters.countries else "KR"
        )

        while remaining > 0:
            page_size = min(50, remaining)
            request_kwargs: dict[str, Any] = {
                "part": "id",
                "chart": "mostPopular",
                "regionCode": region,
                "maxResults": page_size,
            }
            if page_token:
                request_kwargs["pageToken"] = page_token

            response = self._youtube.videos().list(**request_kwargs).execute()
            for item in response.get("items", []):
                video_id = item.get("id")
                if video_id and video_id not in ids:
                    ids.append(video_id)

            page_token = response.get("nextPageToken")
            remaining = min(filters.max_videos, 50) - len(ids)
            if not page_token:
                break

        return ids[: filters.max_videos]

    def get_videos(self, video_ids: list[str]) -> list[VideoMatch]:
        videos: list[VideoMatch] = []
        for offset in range(0, len(video_ids), 50):
            batch = video_ids[offset : offset + 50]
            response = (
                self._youtube.videos()
                .list(
                    part="snippet,statistics",
                    id=",".join(batch),
                    maxResults=50,
                )
                .execute()
            )
            for item in response.get("items", []):
                videos.append(self._to_video(item))
        return videos

    def get_channels(self, channel_ids: list[str]) -> list[ChannelCandidate]:
        channels: list[ChannelCandidate] = []
        for offset in range(0, len(channel_ids), 50):
            batch = channel_ids[offset : offset + 50]
            response = (
                self._youtube.channels()
                .list(
                    part="snippet,statistics,brandingSettings",
                    id=",".join(batch),
                    maxResults=50,
                )
                .execute()
            )
            for item in response.get("items", []):
                channels.append(self._to_candidate(item))
        return channels

    def lookup_channels(self, query: str, *, max_results: int = 15) -> list[ChannelCandidate]:
        """채널명/URL 입력으로 채널을 찾는다.

        - 채널 URL / UC ID / @핸들 → 해당 채널 단건(또는 소수)
        - 영상 URL(watch/youtu.be/shorts) → 영상 소유 채널 단건
        - 유튜브와 무관한 URL → 빈 결과 (호출 측에서 안내)
        - 그 외 텍스트 → search type=channel
        """
        from contact_creator.channel_lookup import classify_channel_query

        classified = classify_channel_query(query)
        if classified.kind == "invalid_url":
            return []
        if not classified.value and classified.kind == "search":
            return []

        if classified.kind == "channel_id":
            return self.get_channels([classified.value])

        if classified.kind == "handle":
            found = self._get_channel_by_handle(classified.value)
            return [found] if found else []

        if classified.kind == "video_id":
            return self._get_channel_by_video_id(classified.value)

        if classified.kind == "username":
            found = self._get_channel_by_username(classified.value)
            if found:
                return [found]
            # legacy username 실패 시 텍스트 검색으로 폴백
            return self.search_channels(
                SearchFilters(
                    query=classified.value,
                    max_results=max_results,
                    require_email=False,
                )
            )

        return self.search_channels(
            SearchFilters(
                query=classified.value,
                max_results=max_results,
                require_email=False,
            )
        )

    def _get_channel_by_video_id(self, video_id: str) -> list[ChannelCandidate]:
        videos = self.get_videos([video_id])
        if not videos:
            return []
        channel_id = videos[0].channel_id
        if not channel_id:
            return []
        return self.get_channels([channel_id])

    def _get_channel_by_handle(self, handle: str) -> ChannelCandidate | None:
        handle = handle.lstrip("@").strip()
        if not handle:
            return None
        response = (
            self._youtube.channels()
            .list(
                part="snippet,statistics,brandingSettings",
                forHandle=handle,
                maxResults=1,
            )
            .execute()
        )
        items = response.get("items") or []
        if not items:
            return None
        return self._to_candidate(items[0])

    def _get_channel_by_username(self, username: str) -> ChannelCandidate | None:
        username = username.strip()
        if not username:
            return None
        # /c/CustomName 은 forUsername 이 아닐 수 있어 실패할 수 있음
        try:
            response = (
                self._youtube.channels()
                .list(
                    part="snippet,statistics,brandingSettings",
                    forUsername=username,
                    maxResults=1,
                )
                .execute()
            )
        except Exception:  # noqa: BLE001
            return None
        items = response.get("items") or []
        if not items:
            return None
        return self._to_candidate(items[0])

    def _video_matches_content_filters(
        self,
        video: VideoMatch,
        filters: ContentSearchFilters,
        *,
        cutoff: str,
    ) -> bool:
        if video.view_count < filters.min_video_views:
            return False

        published = parse_published_at(video.published_at)
        cutoff_dt = parse_published_at(cutoff)
        if published is not None and cutoff_dt is not None and published < cutoff_dt:
            return False

        haystack = f"{video.title}\n{video.description}"
        return text_has_keywords(
            haystack,
            filters.content_keywords,
            require_all=filters.require_all_keywords,
        )

    def _to_video(self, item: dict[str, Any]) -> VideoMatch:
        snippet = item.get("snippet", {})
        statistics = item.get("statistics", {})
        video_id = item["id"]
        return VideoMatch(
            video_id=video_id,
            title=snippet.get("title") or "",
            description=snippet.get("description") or "",
            channel_id=snippet.get("channelId") or "",
            channel_title=snippet.get("channelTitle") or "",
            published_at=snippet.get("publishedAt") or "",
            view_count=int(statistics.get("viewCount") or 0),
            like_count=int(statistics.get("likeCount") or 0),
            comment_count=int(statistics.get("commentCount") or 0),
            video_url=f"https://www.youtube.com/watch?v={video_id}",
        )

    def _to_candidate(self, item: dict[str, Any]) -> ChannelCandidate:
        snippet = item.get("snippet", {})
        statistics = item.get("statistics", {})
        branding = item.get("brandingSettings", {}).get("channel", {})

        description = snippet.get("description") or ""
        branding_desc = branding.get("description") or ""
        combined_text = "\n".join(part for part in (description, branding_desc) if part)
        emails = extract_emails(combined_text)

        channel_id = item["id"]
        custom_url = snippet.get("customUrl")
        channel_url = (
            f"https://www.youtube.com/{custom_url}"
            if custom_url
            else f"https://www.youtube.com/channel/{channel_id}"
        )

        return ChannelCandidate(
            channel_id=channel_id,
            title=snippet.get("title") or "",
            description=description,
            custom_url=custom_url,
            country=snippet.get("country") or branding.get("country"),
            subscriber_count=int(statistics.get("subscriberCount") or 0),
            video_count=int(statistics.get("videoCount") or 0),
            view_count=int(statistics.get("viewCount") or 0),
            emails=emails,
            channel_url=channel_url,
        )
