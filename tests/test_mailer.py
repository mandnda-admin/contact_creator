from pathlib import Path

from contact_creator.config import Settings
from contact_creator.mailer import (
    Mailer,
    read_channels_csv,
    write_channels_csv,
    write_content_matches_csv,
)
from contact_creator.models import ChannelCandidate, ChannelContentMatch, VideoMatch


def test_render_and_dry_run(tmp_path: Path):
    settings = Settings(
        YOUTUBE_API_KEY="x",
        SMTP_USER="me@example.com",
        SMTP_PASSWORD="secret",
        SMTP_FROM="me@example.com",
        SMTP_FROM_NAME="Me",
        DRY_RUN=True,
    )
    channel = ChannelCandidate(
        channel_id="c1",
        title="테스트채널",
        emails=["creator@test.com"],
        channel_url="https://www.youtube.com/@test",
        subscriber_count=1000,
    )
    mailer = Mailer(settings)
    subject, body = mailer.render(
        channel,
        subject_template="Hi {{ channel_title }}",
        body_template="From {{ brand_name }}: {{ pitch }}",
        brand_name="든다",
        pitch="협업해요",
    )
    assert subject == "Hi 테스트채널"
    assert "든다" in body

    result = mailer.send_one(channel, subject=subject, body=body, dry_run=True)
    assert result.status == "dry_run"
    assert result.email == "creator@test.com"


def test_csv_roundtrip(tmp_path: Path):
    path = tmp_path / "channels.csv"
    channels = [
        ChannelCandidate(
            channel_id="c1",
            title="A",
            emails=["a@x.com"],
            subscriber_count=10,
            channel_url="https://youtube.com/a",
        )
    ]
    write_channels_csv(path, channels)
    loaded = read_channels_csv(path)
    assert loaded[0].channel_id == "c1"
    assert loaded[0].primary_email() == "a@x.com"


def test_write_content_matches_csv(tmp_path: Path):
    path = tmp_path / "content.csv"
    matches = [
        ChannelContentMatch(
            channel=ChannelCandidate(
                channel_id="c1",
                title="채널A",
                emails=["a@x.com"],
                subscriber_count=1000,
                country="KR",
                channel_url="https://youtube.com/c1",
            ),
            videos=[
                VideoMatch(
                    video_id="v1",
                    title="영상1",
                    description="설명",
                    channel_id="c1",
                    view_count=12345,
                    published_at="2026-07-01T00:00:00Z",
                    video_url="https://www.youtube.com/watch?v=v1",
                )
            ],
        )
    ]
    write_content_matches_csv(path, matches)
    text = path.read_text(encoding="utf-8")
    assert "video_url" in text
    assert "https://www.youtube.com/watch?v=v1" in text
    assert "채널A" in text
