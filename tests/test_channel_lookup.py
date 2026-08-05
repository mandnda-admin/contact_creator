from contact_creator.channel_lookup import (
    classify_channel_query,
    is_probably_url,
    is_youtube_channel_url,
)


def test_classify_channel_id_raw():
    q = classify_channel_query("UCABCDEFGHIJKLMNOPQRST")
    assert q.kind == "channel_id"
    assert q.value.startswith("UC")


def test_classify_handle_and_urls():
    assert classify_channel_query("@tokusatsu").kind == "handle"
    assert classify_channel_query("@tokusatsu").value == "tokusatsu"

    q = classify_channel_query("https://www.youtube.com/@동댕김")
    assert q.kind == "handle"
    assert q.value == "동댕김"

    q = classify_channel_query(
        "https://www.youtube.com/channel/UCABCDEFGHIJKLMNOPQRST"
    )
    assert q.kind == "channel_id"
    assert q.value == "UCABCDEFGHIJKLMNOPQRST"

    q = classify_channel_query("https://www.youtube.com/c/SomeBrand")
    assert q.kind == "username"
    assert q.value == "SomeBrand"

    q = classify_channel_query("youtube.com/user/legacyName")
    assert q.kind == "username"
    assert q.value == "legacyName"


def test_video_url_is_not_channel_url_and_falls_back_to_search():
    watch = "https://www.youtube.com/watch?v=abc123"
    assert is_youtube_channel_url(watch) is False
    assert is_probably_url(watch) is True
    q = classify_channel_query(watch)
    assert q.kind == "search"


def test_plain_text_is_search():
    q = classify_channel_query("스파이더맨 리뷰")
    assert q.kind == "search"
    assert q.value == "스파이더맨 리뷰"


def test_empty_query():
    q = classify_channel_query("  ")
    assert q.kind == "search"
    assert q.value == ""
    assert is_youtube_channel_url("") is False
