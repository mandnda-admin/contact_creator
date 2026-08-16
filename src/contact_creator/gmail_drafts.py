"""Gmail API로 초안(Draft)을 생성한다.

Mailsuite는 Chrome 확장이 Gmail 작성창에 개입해야 추적·예약이 되므로,
CLI에서는 Draft를 만든 뒤 브라우저 자동화로 MailSuite Schedule Send를 호출한다.

MailSuite 추적 픽셀은 HTML 본문에만 주입되므로, Draft 기본값은
text/plain + text/html multipart 로 만든다.
"""

from __future__ import annotations

import base64
import html
import json
import os
import sys
from dataclasses import dataclass
from email.message import EmailMessage
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

GMAIL_SCOPES = [
    "https://www.googleapis.com/auth/gmail.compose",
    "https://www.googleapis.com/auth/gmail.modify",
]


def plain_text_to_html(body: str) -> str:
    """템플릿 plain text를 MailSuite 추적이 가능한 단순 HTML로 변환한다."""
    text = body or ""
    # 이미 HTML 문서/본문처럼 보이면 그대로 사용
    stripped = text.lstrip().lower()
    if stripped.startswith("<!doctype html") or stripped.startswith("<html"):
        return text
    if "<br" in stripped or "<p" in stripped or "<div" in stripped:
        return text

    escaped = html.escape(text)
    # 개행 유지 (Gmail 작성창 rich text에서 줄바꿈이 보이도록)
    with_breaks = (
        escaped.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "<br>\n")
    )
    return (
        "<!DOCTYPE html>\n"
        '<html><head><meta charset="utf-8"></head>'
        '<body style="font-family:Arial,Helvetica,sans-serif;'
        'font-size:14px;line-height:1.5;color:#222;">'
        f"{with_breaks}"
        "</body></html>"
    )


def default_open_browser() -> bool:
    """개인 PC에서는 브라우저 OAuth를 기본으로 연다.

    Cloud Agent / CI / DISPLAY 없는 Linux 는 수동 코드 인증으로 둔다.
    CONTACT_CREATOR_GMAIL_BROWSER=1|0 으로 강제할 수 있다.
    """
    override = os.environ.get("CONTACT_CREATOR_GMAIL_BROWSER", "").strip().lower()
    if override in {"1", "true", "yes", "on"}:
        return True
    if override in {"0", "false", "no", "off"}:
        return False
    if os.environ.get("CURSOR_AGENT") or os.environ.get("CI"):
        return False
    if sys.platform.startswith("linux") and not os.environ.get("DISPLAY"):
        return False
    return True


@dataclass
class GmailDraft:
    draft_id: str
    message_id: str
    thread_id: str
    to_email: str
    subject: str
    open_url: str


class ManualAuthRequired(RuntimeError):
    """브라우저 없는 환경에서 수동 OAuth가 필요할 때."""

    def __init__(self, auth_url: str) -> None:
        self.auth_url = auth_url
        super().__init__(
            "브라우저 OAuth를 열 수 없습니다. 아래 URL에서 로그인 후 "
            "리다이렉트된 주소의 code= 값을 복사해 "
            "`contact-creator gmail-auth --code <코드>` 로 완료하세요.\n"
            f"{auth_url}"
        )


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

    @property
    def pending_path(self) -> Path:
        return self.token_path.parent / "gmail_oauth_pending.json"

    def authorize(
        self,
        *,
        open_browser: bool | None = None,
        auth_code: str | None = None,
    ) -> Credentials:
        if open_browser is None:
            open_browser = default_open_browser()

        creds: Credentials | None = None
        if self.token_path.exists():
            creds = Credentials.from_authorized_user_file(
                str(self.token_path), GMAIL_SCOPES
            )
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
            self._save_token(creds)
        if creds and creds.valid:
            return creds

        if not self.client_secrets.exists():
            raise FileNotFoundError(
                f"Gmail OAuth client secrets 없음: {self.client_secrets}\n"
                "Google Cloud Console에서 Desktop OAuth 클라이언트를 만들고 "
                "JSON을 해당 경로에 저장하세요."
            )

        if auth_code:
            return self.complete_manual_auth(auth_code)

        flow = InstalledAppFlow.from_client_secrets_file(
            str(self.client_secrets), GMAIL_SCOPES
        )
        if open_browser:
            creds = flow.run_local_server(port=0)
            self._save_token(creds)
            return creds

        auth_url = self.start_manual_auth()
        raise ManualAuthRequired(auth_url)

    def _manual_redirect_uri(self) -> str:
        """Desktop OAuth client secrets에 등록된 localhost redirect를 사용한다."""
        raw = json.loads(self.client_secrets.read_text(encoding="utf-8"))
        block = raw.get("installed") or raw.get("web") or {}
        uris = block.get("redirect_uris") or []
        for uri in uris:
            if isinstance(uri, str) and "localhost" in uri:
                return uri.rstrip("/")
        return "http://localhost"

    def start_manual_auth(self) -> str:
        """인증 URL을 만들고 PKCE verifier를 임시 저장한다."""
        flow = InstalledAppFlow.from_client_secrets_file(
            str(self.client_secrets), GMAIL_SCOPES
        )
        redirect_uri = self._manual_redirect_uri()
        flow.redirect_uri = redirect_uri
        auth_url, state = flow.authorization_url(
            access_type="offline",
            include_granted_scopes="true",
            prompt="consent",
        )
        pending = {
            "state": state,
            "redirect_uri": redirect_uri,
            "code_verifier": getattr(flow, "code_verifier", None),
        }
        self.pending_path.parent.mkdir(parents=True, exist_ok=True)
        self.pending_path.write_text(
            json.dumps(pending, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return auth_url

    def complete_manual_auth(self, auth_code: str) -> Credentials:
        """사용자가 붙여넣은 authorization code로 토큰을 발급한다."""
        code = auth_code.strip()
        if "code=" in code:
            parsed = urlparse(code)
            qs = parse_qs(parsed.query)
            if "code" in qs:
                code = qs["code"][0]

        flow = InstalledAppFlow.from_client_secrets_file(
            str(self.client_secrets), GMAIL_SCOPES
        )
        redirect_uri = self._manual_redirect_uri()
        if self.pending_path.exists():
            pending = json.loads(self.pending_path.read_text(encoding="utf-8"))
            verifier = pending.get("code_verifier")
            if verifier:
                flow.code_verifier = verifier
            if pending.get("redirect_uri"):
                redirect_uri = pending["redirect_uri"]
        flow.redirect_uri = redirect_uri

        flow.fetch_token(code=code)
        creds = flow.credentials
        self._save_token(creds)
        if self.pending_path.exists():
            self.pending_path.unlink()
        return creds

    def _save_token(self, creds: Credentials) -> None:
        self.token_path.parent.mkdir(parents=True, exist_ok=True)
        self.token_path.write_text(creds.to_json(), encoding="utf-8")

    def service(self):
        if self._service is None:
            creds = self.authorize(open_browser=default_open_browser())
            self._service = build("gmail", "v1", credentials=creds)
        return self._service

    def create_draft(
        self,
        *,
        to_email: str,
        subject: str,
        body: str,
        from_email: str | None = None,
        html: bool = True,
    ) -> GmailDraft:
        """Gmail 초안 생성.

        html=True(기본): text/plain + text/html multipart.
        MailSuite 추적은 HTML 본문이 필요하므로 기본값을 HTML로 둔다.
        """
        message = EmailMessage()
        message["To"] = to_email
        message["Subject"] = subject
        if from_email:
            message["From"] = from_email

        plain = body or ""
        if html:
            message.set_content(plain)
            message.add_alternative(plain_text_to_html(plain), subtype="html")
        else:
            message.set_content(plain)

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
