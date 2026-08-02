from contact_creator.filters import apply_filters, matches_filters
from contact_creator.models import ChannelCandidate, SearchFilters


def _channel(**kwargs) -> ChannelCandidate:
    base = dict(
        channel_id="abc",
        title="뷰티 리뷰 채널",
        description="화장품 리뷰 비즈니스: biz@beauty.kr",
        country="KR",
        subscriber_count=12000,
        video_count=80,
        emails=["biz@beauty.kr"],
        channel_url="https://www.youtube.com/@beauty",
    )
    base.update(kwargs)
    return ChannelCandidate(**base)


def test_matches_subscriber_and_country():
    filters = SearchFilters(
        query="뷰티",
        min_subscribers=10000,
        max_subscribers=50000,
        countries=["KR"],
        require_email=True,
    )
    assert matches_filters(_channel(), filters)
    assert not matches_filters(_channel(subscriber_count=100), filters)
    assert not matches_filters(_channel(country="US"), filters)


def test_include_exclude_keywords():
    filters = SearchFilters(
        query="뷰티",
        include_keywords=["화장품"],
        exclude_keywords=["도박"],
        require_email=True,
    )
    assert matches_filters(_channel(), filters)
    assert not matches_filters(_channel(description="도박 후기"), filters)


def test_require_email():
    filters = SearchFilters(query="뷰티", require_email=True)
    assert not matches_filters(_channel(emails=[]), filters)


def test_apply_filters_returns_only_matches():
    filters = SearchFilters(query="뷰티", min_subscribers=10000, require_email=True)
    channels = [
        _channel(channel_id="1", subscriber_count=20000),
        _channel(channel_id="2", subscriber_count=100),
    ]
    matched = apply_filters(channels, filters)
    assert [c.channel_id for c in matched] == ["1"]
