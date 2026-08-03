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


def published_after_iso(months: int, *, now: datetime | None = None) -> str:
    """대략 N개월 전 시각을 RFC3339(Z)로 반환한다."""
    if months < 1:
        raise ValueError("months는 1 이상이어야 합니다.")
    current = now or datetime.now(timezone.utc)
    # 달 길이 차이를 피하기 위해 30일 단위로 계산
    cutoff = current - timedelta(days=30 * months)
    return cutoff.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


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
        """최근 N개월 영상 중 키워드·조회수 조건을 만족하는 채널/콘텐츠를 찾는다."""
        if not filters.content_keywords:
            raise ValueError("content_keywords가 비어 있습니다.")

        video_ids = self._search_video_ids(filters)
        if not video_ids:
            return []

        videos = self.get_videos(video_ids)
        matched_videos = [
            video
            for video in videos
            if self._video_matches_content_filters(video, filters)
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
        published_after = published_after_iso(filters.months)

        while remaining > 0:
            page_size = min(50, remaining)
            request_kwargs: dict[str, Any] = {
                "part": "snippet",
                "type": "video",
                "q": query,
                "maxResults": page_size,
                "order": "viewCount",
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

    def _video_matches_content_filters(
        self, video: VideoMatch, filters: ContentSearchFilters
    ) -> bool:
        if video.view_count < filters.min_video_views:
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
