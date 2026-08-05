from datetime import datetime, timezone
from unittest.mock import MagicMock

from contact_creator.models import (
    ChannelCandidate,
    ChannelContentMatch,
    ContentSearchFilters,
    VideoMatch,
)
from contact_creator.filters import apply_content_filters
from contact_creator.youtube_client import (
    YouTubeClient,
    published_after_iso,
    text_has_keywords,
)


def test_published_after_iso_roughly_n_months():
    now = datetime(2026, 8, 3, 12, 0, 0, tzinfo=timezone.utc)
    assert published_after_iso(3, now=now) == "2026-05-05T12:00:00Z"


def test_published_after_iso_days_overrides_months():
    now = datetime(2026, 8, 3, 12, 0, 0, tzinfo=timezone.utc)
    assert published_after_iso(3, days=7, now=now) == "2026-07-27T12:00:00Z"


def test_text_has_keywords_any_and_all():
    text = "에어프라이어 레시피 후기"
    assert text_has_keywords(text, ["에어프라이어", "없는단어"], require_all=False)
    assert not text_has_keywords(text, ["에어프라이어", "없는단어"], require_all=True)
    assert text_has_keywords(text, ["에어프라이어", "레시피"], require_all=True)


def test_apply_content_filters_keeps_channel_rules():
    channel_ok = ChannelCandidate(
        channel_id="c1",
        title="요리채널",
        country="KR",
        subscriber_count=20000,
        emails=["a@b.com"],
        channel_url="https://youtube.com/c1",
    )
    channel_no_email = ChannelCandidate(
        channel_id="c2",
        title="다른채널",
        country="KR",
        subscriber_count=20000,
        emails=[],
        channel_url="https://youtube.com/c2",
    )
    video = VideoMatch(
        video_id="v1",
        title="에어프라이어",
        channel_id="c1",
        view_count=50000,
        video_url="https://www.youtube.com/watch?v=v1",
    )
    matches = [
        ChannelContentMatch(channel=channel_ok, videos=[video]),
        ChannelContentMatch(
            channel=channel_no_email,
            videos=[video.model_copy(update={"channel_id": "c2"})],
        ),
    ]
    filters = ContentSearchFilters(
        query="에어프라이어",
        content_keywords=["에어프라이어"],
        require_email=True,
        min_subscribers=1000,
        countries=["KR"],
    )
    filtered = apply_content_filters(matches, filters)
    assert [item.channel.channel_id for item in filtered] == ["c1"]


def test_search_content_groups_and_filters_videos():
    client = YouTubeClient.__new__(YouTubeClient)
    client._youtube = MagicMock()

    client._search_video_ids = MagicMock(return_value=["v1", "v2", "v3"])  # type: ignore[method-assign]
    client.get_videos = MagicMock(  # type: ignore[method-assign]
        return_value=[
            VideoMatch(
                video_id="v1",
                title="에어프라이어 리뷰",
                description="상세 설명",
                channel_id="c1",
                channel_title="채널A",
                published_at="2026-07-01T00:00:00Z",
                view_count=50000,
                video_url="https://www.youtube.com/watch?v=v1",
            ),
            VideoMatch(
                video_id="v2",
                title="관련 없는 제목",
                description="키워드 없음",
                channel_id="c1",
                channel_title="채널A",
                published_at="2026-07-02T00:00:00Z",
                view_count=90000,
                video_url="https://www.youtube.com/watch?v=v2",
            ),
            VideoMatch(
                video_id="v3",
                title="에어프라이어 꿀팁",
                description="자세히 보기 텍스트",
                channel_id="c2",
                channel_title="채널B",
                published_at="2026-06-01T00:00:00Z",
                view_count=500,
                video_url="https://www.youtube.com/watch?v=v3",
            ),
        ]
    )
    client.get_channels = MagicMock(  # type: ignore[method-assign]
        return_value=[
            ChannelCandidate(
                channel_id="c1",
                title="채널A",
                emails=["a@x.com"],
                subscriber_count=10000,
                channel_url="https://youtube.com/c1",
            )
        ]
    )

    filters = ContentSearchFilters(
        query="에어프라이어",
        content_keywords=["에어프라이어"],
        months=3,
        min_video_views=10000,
        max_videos=50,
        require_email=False,
    )
    results = YouTubeClient.search_content(client, filters)
    assert len(results) == 1
    assert results[0].channel.channel_id == "c1"
    assert [video.video_id for video in results[0].videos] == ["v1"]
    assert results[0].videos[0].video_url.endswith("v1")


def test_search_content_uses_popular_source():
    client = YouTubeClient.__new__(YouTubeClient)
    client._youtube = MagicMock()
    client._popular_video_ids = MagicMock(return_value=["v1"])  # type: ignore[method-assign]
    client._search_video_ids = MagicMock(return_value=["should-not-call"])  # type: ignore[method-assign]
    client.get_videos = MagicMock(  # type: ignore[method-assign]
        return_value=[
            VideoMatch(
                video_id="v1",
                title="인기 에어프라이어",
                description="설명",
                channel_id="c1",
                published_at="2026-08-01T00:00:00Z",
                view_count=99999,
                video_url="https://www.youtube.com/watch?v=v1",
            )
        ]
    )
    client.get_channels = MagicMock(  # type: ignore[method-assign]
        return_value=[
            ChannelCandidate(
                channel_id="c1",
                title="채널A",
                subscriber_count=10000,
                emails=["a@x.com"],
                channel_url="https://youtube.com/c1",
            )
        ]
    )
    filters = ContentSearchFilters(
        query="에어프라이어",
        content_keywords=["에어프라이어"],
        days=14,
        source="popular",
        min_video_views=1000,
        require_email=False,
    )
    results = YouTubeClient.search_content(client, filters)
    client._popular_video_ids.assert_called_once()
    client._search_video_ids.assert_not_called()
    assert results[0].videos[0].video_id == "v1"


def test_days_filter_excludes_older_videos():
    client = YouTubeClient.__new__(YouTubeClient)
    client._youtube = MagicMock()
    client._search_video_ids = MagicMock(return_value=["old", "new"])  # type: ignore[method-assign]
    client.get_videos = MagicMock(  # type: ignore[method-assign]
        return_value=[
            VideoMatch(
                video_id="old",
                title="에어프라이어 예전",
                description="",
                channel_id="c1",
                published_at="2026-01-01T00:00:00Z",
                view_count=50000,
                video_url="https://www.youtube.com/watch?v=old",
            ),
            VideoMatch(
                video_id="new",
                title="에어프라이어 최근",
                description="",
                channel_id="c1",
                published_at="2026-08-01T00:00:00Z",
                view_count=50000,
                video_url="https://www.youtube.com/watch?v=new",
            ),
        ]
    )
    client.get_channels = MagicMock(  # type: ignore[method-assign]
        return_value=[
            ChannelCandidate(
                channel_id="c1",
                title="채널A",
                subscriber_count=10000,
                emails=["a@x.com"],
                channel_url="https://youtube.com/c1",
            )
        ]
    )
    filters = ContentSearchFilters(
        query="에어프라이어",
        content_keywords=["에어프라이어"],
        days=7,
        min_video_views=1000,
        require_email=False,
    )
    results = YouTubeClient.search_content(client, filters)
    ids = [v.video_id for m in results for v in m.videos]
    assert ids == ["new"]
