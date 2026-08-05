from contact_creator.email_extractor import extract_emails


def test_extract_emails_basic():
    text = "비즈니스 문의: hello@brand.co.kr / 기타 contact@foo.com"
    assert extract_emails(text) == ["hello@brand.co.kr", "contact@foo.com"]


def test_extract_emails_dedupe_and_normalize():
    text = "Mail: Hello@Brand.Co.Kr, hello@brand.co.kr"
    assert extract_emails(text) == ["hello@brand.co.kr"]


def test_extract_emails_ignores_blocked():
    text = "ignore@example.com and real@creator.io"
    assert extract_emails(text) == ["real@creator.io"]
