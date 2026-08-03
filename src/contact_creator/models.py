from __future__ import annotations

from pydantic import BaseModel, Field


class ChannelCandidate(BaseModel):
    channel_id: str
    title: str
    description: str = ""
    custom_url: str | None = None
    country: str | None = None
    subscriber_count: int = 0
    video_count: int = 0
    view_count: int = 0
    emails: list[str] = Field(default_factory=list)
    channel_url: str = ""

    def primary_email(self) -> str | None:
        return self.emails[0] if self.emails else None


class VideoMatch(BaseModel):
    video_id: str
    title: str
    description: str = ""
    channel_id: str
    channel_title: str = ""
    published_at: str = ""
    view_count: int = 0
    like_count: int = 0
    comment_count: int = 0
    video_url: str = ""


class ChannelContentMatch(BaseModel):
    channel: ChannelCandidate
    videos: list[VideoMatch] = Field(default_factory=list)


class SearchFilters(BaseModel):
    query: str
    max_results: int = 25
    min_subscribers: int = 0
    max_subscribers: int | None = None
    min_videos: int = 0
    countries: list[str] = Field(default_factory=list)
    include_keywords: list[str] = Field(default_factory=list)
    exclude_keywords: list[str] = Field(default_factory=list)
    require_email: bool = True
    region_code: str | None = None
    relevance_language: str | None = None


class ContentSearchFilters(SearchFilters):
    """채널 필터 + 최근 영상 키워드/조회수 조건."""

    content_keywords: list[str] = Field(default_factory=list)
    months: int = 3
    days: int | None = None  # 설정 시 months보다 우선
    min_video_views: int = 0
    max_videos: int = 50
    require_all_keywords: bool = False
    order: str = "viewCount"  # date | rating | relevance | title | viewCount | videoCount
    source: str = "search"  # search | popular
