from unittest.mock import MagicMock

from contact_creator.models import ChannelCandidate, VideoMatch
from contact_creator.youtube_client import YouTubeClient


def _client() -> YouTubeClient:
    client = YouTubeClient.__new__(YouTubeClient)
    client._youtube = MagicMock()
    return client


def test_lookup_channels_resolves_video_url_to_owner_channel():
    client = _client()
    video = VideoMatch(
        video_id="dQw4w9WgXcQ",
        title="Never Gonna Give You Up",
        description="",
        channel_id="UCuAXFkgsw1L7xaCfnd5JJOw",
        channel_title="Rick Astley",
        published_at="2009-10-25T00:00:00Z",
        view_count=1,
        like_count=0,
        comment_count=0,
        video_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
    )
    channel = ChannelCandidate(
        channel_id="UCuAXFkgsw1L7xaCfnd5JJOw",
        title="Rick Astley",
        description="",
        subscriber_count=10,
        video_count=1,
        view_count=1,
        emails=[],
        channel_url="https://www.youtube.com/@RickAstley",
    )
    client.get_videos = MagicMock(return_value=[video])  # type: ignore[method-assign]
    client.get_channels = MagicMock(return_value=[channel])  # type: ignore[method-assign]

    found = client.lookup_channels("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    assert len(found) == 1
    assert found[0].title == "Rick Astley"
    client.get_videos.assert_called_once_with(["dQw4w9WgXcQ"])
    client.get_channels.assert_called_once_with(["UCuAXFkgsw1L7xaCfnd5JJOw"])


def test_lookup_channels_rejects_non_youtube_url():
    client = _client()
    client.search_channels = MagicMock()  # type: ignore[method-assign]
    assert client.lookup_channels("https://example.com/foo") == []
    client.search_channels.assert_not_called()


def test_lookup_channels_handle_url():
    client = _client()
    channel = ChannelCandidate(
        channel_id="UCX6OQ3DkcsbYNE6H8uQQuVA",
        title="MrBeast",
        description="",
        subscriber_count=1,
        video_count=1,
        view_count=1,
        emails=[],
        channel_url="https://www.youtube.com/@MrBeast",
    )
    client._get_channel_by_handle = MagicMock(return_value=channel)  # type: ignore[method-assign]
    found = client.lookup_channels("https://www.youtube.com/@MrBeast")
    assert found == [channel]
    client._get_channel_by_handle.assert_called_once_with("MrBeast")
