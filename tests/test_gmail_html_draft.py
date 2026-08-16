from email import message_from_bytes
from email.message import EmailMessage
from unittest.mock import MagicMock, patch

from contact_creator.gmail_drafts import GmailDraftClient, plain_text_to_html


def test_plain_text_to_html_escapes_and_breaks():
    html_body = plain_text_to_html("안녕 <채널>\n두 번째 줄")
    assert "<br>" in html_body
    assert "&lt;채널&gt;" in html_body
    assert "<html>" in html_body


def test_plain_text_to_html_keeps_existing_html():
    raw = "<html><body><p>hello</p></body></html>"
    assert plain_text_to_html(raw) == raw


def test_create_draft_defaults_to_html_multipart(tmp_path):
    secrets = tmp_path / "client.json"
    secrets.write_text(
        '{"installed":{"client_id":"x","client_secret":"y",'
        '"redirect_uris":["http://localhost"],'
        '"auth_uri":"https://accounts.google.com/o/oauth2/auth",'
        '"token_uri":"https://oauth2.googleapis.com/token"}}',
        encoding="utf-8",
    )
    token = tmp_path / "token.json"
    client = GmailDraftClient(client_secrets=secrets, token_path=token)

    captured: dict = {}

    def fake_execute():
        return {
            "id": "draft1",
            "message": {"id": "msg1", "threadId": "thr1"},
        }

    class FakeDrafts:
        def create(self, userId, body):
            captured["raw"] = body["message"]["raw"]
            return MagicMock(execute=fake_execute)

    class FakeUsers:
        def drafts(self):
            return FakeDrafts()

    class FakeService:
        def users(self):
            return FakeUsers()

    with patch.object(client, "service", return_value=FakeService()):
        draft = client.create_draft(
            to_email="a@b.com",
            subject="제목",
            body="안녕하세요\n협업 제안드립니다.",
        )

    assert draft.message_id == "msg1"
    import base64

    raw_bytes = base64.urlsafe_b64decode(captured["raw"] + "==")
    msg = message_from_bytes(raw_bytes)
    assert msg.is_multipart()
    parts = list(msg.walk())
    types = {p.get_content_type() for p in parts}
    assert "text/plain" in types
    assert "text/html" in types
    html_part = next(p for p in parts if p.get_content_type() == "text/html")
    html_payload = html_part.get_payload(decode=True).decode("utf-8")
    assert "<br>" in html_payload
    assert "협업 제안드립니다" in html_payload
