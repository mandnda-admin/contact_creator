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
