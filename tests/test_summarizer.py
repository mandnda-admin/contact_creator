from unittest.mock import MagicMock

from contact_creator.summarizer import GeminiSummarizer, VideoSummaryRequest


def test_summarize_from_video_success():
    summarizer = GeminiSummarizer.__new__(GeminiSummarizer)
    summarizer.model = "gemini-2.0-flash"
    summarizer._client = MagicMock()
    response = MagicMock()
    response.text = "한 줄 요약: 테스트"
    summarizer._client.models.generate_content.return_value = response

    result = summarizer.summarize(
        VideoSummaryRequest(
            video_url="https://www.youtube.com/watch?v=abc",
            title="테스트 영상",
            description="설명",
            channel_title="채널",
        ),
        prefer_video=True,
    )
    assert result.mode == "video"
    assert "한 줄 요약" in result.summary
    summarizer._client.models.generate_content.assert_called_once()


def test_summarize_falls_back_to_metadata():
    summarizer = GeminiSummarizer.__new__(GeminiSummarizer)
    summarizer.model = "gemini-2.0-flash"
    summarizer._client = MagicMock()

    response = MagicMock()
    response.text = "메타데이터 기반 요약"
    calls = {"n": 0}

    def side_effect(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("video unavailable")
        return response

    summarizer._client.models.generate_content.side_effect = side_effect

    result = summarizer.summarize(
        VideoSummaryRequest(
            video_url="https://www.youtube.com/watch?v=abc",
            title="제목",
            description="설명",
        ),
        prefer_video=True,
    )
    assert result.mode == "metadata"
    assert "메타데이터" in result.summary
    assert calls["n"] == 2


def test_summarize_metadata_only():
    summarizer = GeminiSummarizer.__new__(GeminiSummarizer)
    summarizer.model = "gemini-2.0-flash"
    summarizer._client = MagicMock()
    response = MagicMock()
    response.text = "설명만으로 요약"
    summarizer._client.models.generate_content.return_value = response

    result = summarizer.summarize(
        VideoSummaryRequest(
            video_url="https://www.youtube.com/watch?v=abc",
            title="제목",
            description="설명",
        ),
        prefer_video=False,
    )
    assert result.mode == "metadata"
    assert result.summary == "설명만으로 요약"
