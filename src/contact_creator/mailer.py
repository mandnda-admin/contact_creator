from __future__ import annotations

import csv
import smtplib
import time
from dataclasses import dataclass
from email.message import EmailMessage
from pathlib import Path

from jinja2 import Template

from contact_creator.accounts import SmtpAccount
from contact_creator.config import Settings
from contact_creator.models import ChannelCandidate, ChannelContentMatch



DEFAULT_SUBJECT = "협업 제안: {{ brand_name }} × {{ channel_title }}"

DEFAULT_BODY = """안녕하세요 {{ channel_title }} 님,

{{ brand_name }}에서 연락드립니다.
{{ channel_title }} 채널의 콘텐츠를 인상 깊게 보았고, 협업 가능성을 여쭙고자 메일 드립니다.

제안 요약:
{{ pitch }}

관심 있으시다면 편하신 일정으로 회신 부탁드립니다.
감사합니다.

{{ sender_name }}
{{ sender_email }}
"""


@dataclass
class SendResult:
    channel_id: str
    email: str
    status: str
    detail: str = ""


class Mailer:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def render(
        self,
        channel: ChannelCandidate,
        *,
        subject_template: str,
        body_template: str,
        brand_name: str,
        pitch: str,
        sender_name: str | None = None,
    ) -> tuple[str, str]:
        context = {
            "channel_title": channel.title,
            "channel_url": channel.channel_url,
            "subscriber_count": channel.subscriber_count,
            "brand_name": brand_name,
            "pitch": pitch,
            "sender_name": sender_name or self.settings.smtp_from_name,
            "sender_email": self.settings.smtp_from or self.settings.smtp_user,
        }
        subject = Template(subject_template).render(**context).strip()
        body = Template(body_template).render(**context).strip()
        return subject, body

    def send_one(
        self,
        channel: ChannelCandidate,
        *,
        subject: str,
        body: str,
        dry_run: bool | None = None,
        account: SmtpAccount | None = None,
    ) -> SendResult:
        email = channel.primary_email()
        if not email:
            return SendResult(
                channel_id=channel.channel_id,
                email="",
                status="skipped",
                detail="이메일 없음",
            )

        use_dry_run = self.settings.dry_run if dry_run is None else dry_run
        if use_dry_run:
            account_label = account.id if account else "default"
            return SendResult(
                channel_id=channel.channel_id,
                email=email,
                status="dry_run",
                detail=f"account={account_label}; 제목: {subject}",
            )

        if account is not None:
            password = account.resolve_password()
            host = account.smtp_host
            port = account.smtp_port
            user = account.smtp_user
            from_name = account.from_name
            from_addr = account.from_email
        else:
            self.settings.require_smtp()
            password = self.settings.smtp_password
            host = self.settings.smtp_host
            port = self.settings.smtp_port
            user = self.settings.smtp_user
            from_name = self.settings.smtp_from_name
            from_addr = self.settings.smtp_from or self.settings.smtp_user

        message = EmailMessage()
        message["From"] = f"{from_name} <{from_addr}>"
        message["To"] = email
        message["Subject"] = subject
        message.set_content(body)

        with smtplib.SMTP(host, port) as smtp:
            smtp.starttls()
            smtp.login(user, password)
            smtp.send_message(message)

        return SendResult(
            channel_id=channel.channel_id,
            email=email,
            status="sent",
            detail=f"account={account.id if account else 'default'}",
        )

    def send_many(
        self,
        channels: list[ChannelCandidate],
        *,
        brand_name: str,
        pitch: str,
        subject_template: str = DEFAULT_SUBJECT,
        body_template: str = DEFAULT_BODY,
        delay_seconds: float = 2.0,
        dry_run: bool | None = None,
        sender_name: str | None = None,
    ) -> list[SendResult]:
        results: list[SendResult] = []
        for index, channel in enumerate(channels):
            subject, body = self.render(
                channel,
                subject_template=subject_template,
                body_template=body_template,
                brand_name=brand_name,
                pitch=pitch,
                sender_name=sender_name,
            )
            result = self.send_one(
                channel, subject=subject, body=body, dry_run=dry_run
            )
            results.append(result)
            if (
                delay_seconds > 0
                and index < len(channels) - 1
                and result.status == "sent"
            ):
                time.sleep(delay_seconds)
        return results


def load_template_file(path: Path | None, fallback: str) -> str:
    if path is None:
        return fallback
    return path.read_text(encoding="utf-8")


def write_channels_csv(path: Path, channels: list[ChannelCandidate]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "channel_id",
                "title",
                "channel_url",
                "country",
                "subscriber_count",
                "video_count",
                "view_count",
                "emails",
                "description",
            ],
        )
        writer.writeheader()
        for channel in channels:
            writer.writerow(
                {
                    "channel_id": channel.channel_id,
                    "title": channel.title,
                    "channel_url": channel.channel_url,
                    "country": channel.country or "",
                    "subscriber_count": channel.subscriber_count,
                    "video_count": channel.video_count,
                    "view_count": channel.view_count,
                    "emails": ";".join(channel.emails),
                    "description": channel.description.replace("\n", " "),
                }
            )


def read_channels_csv(path: Path) -> list[ChannelCandidate]:
    channels: list[ChannelCandidate] = []
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            emails = [e.strip() for e in (row.get("emails") or "").split(";") if e.strip()]
            channels.append(
                ChannelCandidate(
                    channel_id=row["channel_id"],
                    title=row.get("title") or "",
                    description=row.get("description") or "",
                    country=row.get("country") or None,
                    subscriber_count=int(row.get("subscriber_count") or 0),
                    video_count=int(row.get("video_count") or 0),
                    view_count=int(row.get("view_count") or 0),
                    emails=emails,
                    channel_url=row.get("channel_url") or "",
                )
            )
    return channels


def write_content_matches_csv(
    path: Path, matches: list[ChannelContentMatch]
) -> None:
    """채널 + 매칭 영상을 한 행씩 CSV로 저장한다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "channel_id",
                "channel_title",
                "channel_url",
                "country",
                "subscriber_count",
                "emails",
                "video_id",
                "video_title",
                "video_url",
                "published_at",
                "video_view_count",
                "video_description",
            ],
        )
        writer.writeheader()
        for match in matches:
            channel = match.channel
            for video in match.videos:
                writer.writerow(
                    {
                        "channel_id": channel.channel_id,
                        "channel_title": channel.title,
                        "channel_url": channel.channel_url,
                        "country": channel.country or "",
                        "subscriber_count": channel.subscriber_count,
                        "emails": ";".join(channel.emails),
                        "video_id": video.video_id,
                        "video_title": video.title,
                        "video_url": video.video_url,
                        "published_at": video.published_at,
                        "video_view_count": video.view_count,
                        "video_description": video.description.replace("\n", " "),
                    }
                )


def read_content_matches_csv(path: Path) -> list[dict[str, str]]:
    """콘텐츠 검색 CSV를 행 리스트로 읽는다."""
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def write_channels_from_content_csv(
    path: Path, matches: list[ChannelContentMatch]
) -> None:
    """콘텐츠 검색 결과에서 채널만 뽑아 메일 발송용 CSV로 저장한다."""
    write_channels_csv(path, [match.channel for match in matches])


def append_send_log(path: Path, results: list[SendResult]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    exists = path.exists()
    with path.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["channel_id", "email", "status", "detail"],
        )
        if not exists:
            writer.writeheader()
        for result in results:
            writer.writerow(
                {
                    "channel_id": result.channel_id,
                    "email": result.email,
                    "status": result.status,
                    "detail": result.detail,
                }
            )
