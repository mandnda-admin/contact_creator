from __future__ import annotations

from typing import Any

from googleapiclient.discovery import build

from contact_creator.email_extractor import extract_emails
from contact_creator.models import ChannelCandidate, SearchFilters


class YouTubeClient:
    def __init__(self, api_key: str) -> None:
        self._youtube = build("youtube", "v3", developerKey=api_key)

    def search_channels(self, filters: SearchFilters) -> list[ChannelCandidate]:
        channel_ids = self._search_channel_ids(filters)
        if not channel_ids:
            return []
        return self.get_channels(channel_ids)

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
