"""Gmail API로 초안(Draft)을 생성한다.

Mailsuite는 Chrome 확장이 Gmail 작성창에 개입해야 추적·예약이 되므로,
CLI에서는 Draft를 만든 뒤 브라우저 자동화로 MailSuite Schedule Send를 호출한다.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
from email.message import EmailMessage
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

GMAIL_SCOPES = [
    "https://www.googleapis.com/auth/gmail.compose",
    "https://www.googleapis.com/auth/gmail.modify",
]


@dataclass
class GmailDraft:
    draft_id: str
    message_id: str
    thread_id: str
    to_email: str
    subject: str
    open_url: str


class GmailDraftClient:
    def __init__(
        self,
        *,
        client_secrets: Path,
        token_path: Path,
    ) -> None:
        self.client_secrets = client_secrets
        self.token_path = token_path
        self._service = None

    def authorize(self, *, open_browser: bool = True) -> Credentials:
        creds: Credentials | None = None
        if self.token_path.exists():
            creds = Credentials.from_authorized_user_file(
                str(self.token_path), GMAIL_SCOPES
            )
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
            self.token_path.parent.mkdir(parents=True, exist_ok=True)
            self.token_path.write_text(creds.to_json(), encoding="utf-8")
        if not creds or not creds.valid:
            if not self.client_secrets.exists():
                raise FileNotFoundError(
                    f"Gmail OAuth client secrets 없음: {self.client_secrets}\n"
                    "Google Cloud Console에서 Desktop OAuth 클라이언트를 만들고 "
                    "JSON을 해당 경로에 저장하세요."
                )
            flow = InstalledAppFlow.from_client_secrets_file(
                str(self.client_secrets), GMAIL_SCOPES
            )
            if open_browser:
                creds = flow.run_local_server(port=0)
            else:
                creds = flow.run_console()
            self.token_path.parent.mkdir(parents=True, exist_ok=True)
            self.token_path.write_text(creds.to_json(), encoding="utf-8")
        return creds

    def service(self):
        if self._service is None:
            creds = self.authorize()
            self._service = build("gmail", "v1", credentials=creds)
        return self._service

    def create_draft(
        self,
        *,
        to_email: str,
        subject: str,
        body: str,
        from_email: str | None = None,
        html: bool = False,
    ) -> GmailDraft:
        message = EmailMessage()
        message["To"] = to_email
        message["Subject"] = subject
        if from_email:
            message["From"] = from_email
        if html:
            message.set_content(body)
            message.add_alternative(body, subtype="html")
        else:
            message.set_content(body)

        raw = base64.urlsafe_b64encode(message.as_bytes()).decode("utf-8")
        created = (
            self.service()
            .users()
            .drafts()
            .create(userId="me", body={"message": {"raw": raw}})
            .execute()
        )
        draft_id = str(created.get("id") or "")
        msg = created.get("message") or {}
        message_id = str(msg.get("id") or "")
        thread_id = str(msg.get("threadId") or "")
        open_url = draft_open_url(message_id)
        return GmailDraft(
            draft_id=draft_id,
            message_id=message_id,
            thread_id=thread_id,
            to_email=to_email,
            subject=subject,
            open_url=open_url,
        )


def draft_open_url(message_id: str, *, account_index: int = 0) -> str:
    """Gmail에서 해당 초안 작성창을 여는 URL."""
    return (
        f"https://mail.google.com/mail/u/{account_index}/"
        f"#drafts?compose={message_id}"
    )


def default_client_secrets_path() -> Path:
    return Path("credentials/gmail_client_secret.json")


def default_token_path() -> Path:
    return Path("credentials/gmail_token.json")
