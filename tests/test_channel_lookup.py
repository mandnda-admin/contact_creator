from contact_creator.channel_lookup import (
    classify_channel_query,
    is_probably_url,
    is_youtube_channel_url,
    is_youtube_resolvable_url,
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


def test_video_url_resolves_to_video_id():
    watch = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    assert is_youtube_channel_url(watch) is False
    assert is_youtube_resolvable_url(watch) is True
    assert is_probably_url(watch) is True
    q = classify_channel_query(watch)
    assert q.kind == "video_id"
    assert q.value == "dQw4w9WgXcQ"

    short = "https://youtu.be/dQw4w9WgXcQ"
    assert is_youtube_resolvable_url(short) is True
    q = classify_channel_query(short)
    assert q.kind == "video_id"
    assert q.value == "dQw4w9WgXcQ"

    shorts = "https://www.youtube.com/shorts/dQw4w9WgXcQ"
    q = classify_channel_query(shorts)
    assert q.kind == "video_id"
    assert q.value == "dQw4w9WgXcQ"


def test_non_youtube_url_is_invalid():
    q = classify_channel_query("https://google.com")
    assert q.kind == "invalid_url"
    assert is_youtube_resolvable_url("https://google.com") is False


def test_plain_text_is_search():
    q = classify_channel_query("스파이더맨 리뷰")
    assert q.kind == "search"
    assert q.value == "스파이더맨 리뷰"


def test_empty_query():
    q = classify_channel_query("  ")
    assert q.kind == "search"
    assert q.value == ""
    assert is_youtube_channel_url("") is False
    assert is_youtube_resolvable_url("") is False
