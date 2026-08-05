from __future__ import annotations

import csv
import json
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from contact_creator.file_lock import exclusive_file_lock
from contact_creator.models import ChannelCandidate


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _parse_bool(value: object) -> bool:
    if isinstance(value, bool):
        return value
    text = str(value or "").strip().lower()
    return text in {"1", "true", "yes", "y", "on", "참", "거부"}


@dataclass
class CreatorRecord:
    channel_id: str
    channel_title: str
    channel_url: str
    email: str
    send_count: int = 0
    created_at: str = ""
    updated_at: str = ""
    opt_out: bool = False  # 참여 거부


@dataclass
class CreatorMailRecord:
    email: str
    channel_id: str
    index: int
    sent_at: str
    subject: str
    body_vars: dict[str, str] = field(default_factory=dict)
    subject_template: str = ""
    body_template: str = ""
    account_id: str = ""


class CreatorStore:
    """크리에이터 개체와 발송 메일 이력을 CSV로 관리한다.

    - creators.csv: 크리에이터 1행
    - creator_mails.csv: 발송 메일 1건당 1행 (index, 시각, 제목, body vars)
    - 동시 접근 시 creators.lock 으로 배타적 직렬화
    """

    CREATOR_FIELDS = [
        "channel_id",
        "channel_title",
        "channel_url",
        "email",
        "send_count",
        "created_at",
        "updated_at",
        "opt_out",
    ]
    MAIL_FIELDS = [
        "email",
        "channel_id",
        "index",
        "sent_at",
        "subject",
        "body_vars",
        "subject_template",
        "body_template",
        "account_id",
    ]

    def __init__(
        self,
        creators_path: Path = Path("data/creators.csv"),
        mails_path: Path = Path("data/creator_mails.csv"),
        lock_path: Path | None = None,
    ) -> None:
        self.creators_path = creators_path
        self.mails_path = mails_path
        self.lock_path = lock_path or creators_path.with_name(
            f"{creators_path.stem}.lock"
        )

    @contextmanager
    def _locked(self) -> Iterator[None]:
        with exclusive_file_lock(self.lock_path):
            yield

    def record_sent_mail(
        self,
        channel: ChannelCandidate,
        *,
        subject: str,
        body_vars: dict[str, str],
        subject_template: str = "",
        body_template: str = "",
        account_id: str = "",
        sent_at: str | None = None,
    ) -> tuple[CreatorRecord, CreatorMailRecord]:
        """실제 발송 후 크리에이터 upsert + 메일 이력 append."""
        email = channel.primary_email()
        if not email:
            raise ValueError("이메일이 없는 채널은 크리에이터로 저장할 수 없습니다.")

        now = sent_at or _now_iso()
        with self._locked():
            creators = self._read_creators()
            existing = self._find_creator(
                creators, email=email, channel_id=channel.channel_id
            )

            if existing is None:
                creator = CreatorRecord(
                    channel_id=channel.channel_id,
                    channel_title=channel.title,
                    channel_url=channel.channel_url,
                    email=email,
                    send_count=0,
                    created_at=now,
                    updated_at=now,
                    opt_out=False,
                )
                creators.append(creator)
            else:
                creator = existing
                creator.channel_title = channel.title or creator.channel_title
                creator.channel_url = channel.channel_url or creator.channel_url
                creator.channel_id = channel.channel_id or creator.channel_id
                creator.email = email
                if creator.opt_out:
                    raise ValueError(
                        f"참여 거부 크리에이터에게는 메일을 발송할 수 없습니다: {email}"
                    )

            next_index = self._next_mail_index(email)
            mail = CreatorMailRecord(
                email=email,
                channel_id=creator.channel_id,
                index=next_index,
                sent_at=now,
                subject=subject,
                body_vars=dict(body_vars),
                subject_template=subject_template,
                body_template=body_template,
                account_id=account_id,
            )
            creator.send_count = next_index + 1
            creator.updated_at = now

            self._write_creators(creators)
            self._append_mail(mail)
            return creator, mail

    def load_creators(self) -> list[CreatorRecord]:
        with self._locked():
            return self._read_creators()

    def is_opted_out(self, email: str) -> bool:
        if not email:
            return False
        email_l = email.lower().strip()
        with self._locked():
            for creator in self._read_creators():
                if creator.email.lower() == email_l:
                    return bool(creator.opt_out)
        return False

    def set_opt_out(self, email: str, opt_out: bool) -> CreatorRecord | None:
        """참여 거부 on/off. 해당 이메일이 없으면 None."""
        email_l = email.lower().strip()
        with self._locked():
            creators = self._read_creators()
            target = None
            for creator in creators:
                if creator.email.lower() == email_l:
                    target = creator
                    break
            if target is None:
                return None
            target.opt_out = bool(opt_out)
            target.updated_at = _now_iso()
            self._write_creators(creators)
            return target

    def load_mails(self, email: str | None = None) -> list[CreatorMailRecord]:
        with self._locked():
            return self._read_mails(email=email)

    def next_mail_index(self, email: str) -> int:
        with self._locked():
            return self._next_mail_index(email)

    def delete_creators(self, emails: list[str]) -> int:
        """선택한 이메일 크리에이터와 해당 메일 이력을 삭제한다."""
        targets = {email.lower() for email in emails if email}
        if not targets:
            return 0
        with self._locked():
            creators = self._read_creators()
            remaining = [c for c in creators if c.email.lower() not in targets]
            removed = len(creators) - len(remaining)
            if removed == 0:
                return 0
            self._write_creators(remaining)

            all_mails = self._read_mails()
            kept_mails = [m for m in all_mails if m.email.lower() not in targets]
            self._write_mails(kept_mails)
            return removed

    def _next_mail_index(self, email: str) -> int:
        mails = self._read_mails(email=email)
        if not mails:
            return 0
        return max(mail.index for mail in mails) + 1

    def _read_creators(self) -> list[CreatorRecord]:
        if not self.creators_path.exists():
            return []
        rows: list[CreatorRecord] = []
        with self.creators_path.open("r", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                rows.append(
                    CreatorRecord(
                        channel_id=row.get("channel_id") or "",
                        channel_title=row.get("channel_title") or "",
                        channel_url=row.get("channel_url") or "",
                        email=(row.get("email") or "").lower(),
                        send_count=int(row.get("send_count") or 0),
                        created_at=row.get("created_at") or "",
                        updated_at=row.get("updated_at") or "",
                        opt_out=_parse_bool(row.get("opt_out")),
                    )
                )
        return rows

    def _read_mails(self, email: str | None = None) -> list[CreatorMailRecord]:
        if not self.mails_path.exists():
            return []
        rows: list[CreatorMailRecord] = []
        with self.mails_path.open("r", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                row_email = (row.get("email") or "").lower()
                if email and row_email != email.lower():
                    continue
                vars_raw = row.get("body_vars") or "{}"
                try:
                    body_vars = json.loads(vars_raw)
                except json.JSONDecodeError:
                    body_vars = {"_raw": vars_raw}
                if not isinstance(body_vars, dict):
                    body_vars = {"_raw": vars_raw}
                rows.append(
                    CreatorMailRecord(
                        email=row_email,
                        channel_id=row.get("channel_id") or "",
                        index=int(row.get("index") or 0),
                        sent_at=row.get("sent_at") or "",
                        subject=row.get("subject") or "",
                        body_vars={str(k): str(v) for k, v in body_vars.items()},
                        subject_template=row.get("subject_template") or "",
                        body_template=row.get("body_template") or "",
                        account_id=row.get("account_id") or "",
                    )
                )
        return rows

    def _write_mails(self, mails: list[CreatorMailRecord]) -> None:
        self.mails_path.parent.mkdir(parents=True, exist_ok=True)
        with self.mails_path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=self.MAIL_FIELDS)
            writer.writeheader()
            for mail in mails:
                writer.writerow(
                    {
                        "email": mail.email,
                        "channel_id": mail.channel_id,
                        "index": mail.index,
                        "sent_at": mail.sent_at,
                        "subject": mail.subject,
                        "body_vars": json.dumps(mail.body_vars, ensure_ascii=False),
                        "subject_template": mail.subject_template,
                        "body_template": mail.body_template,
                        "account_id": mail.account_id,
                    }
                )

    def _find_creator(
        self,
        creators: list[CreatorRecord],
        *,
        email: str,
        channel_id: str,
    ) -> CreatorRecord | None:
        email_l = email.lower()
        for creator in creators:
            if creator.email.lower() == email_l:
                return creator
        if channel_id:
            for creator in creators:
                if creator.channel_id and creator.channel_id == channel_id:
                    return creator
        return None

    def _write_creators(self, creators: list[CreatorRecord]) -> None:
        self.creators_path.parent.mkdir(parents=True, exist_ok=True)
        with self.creators_path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=self.CREATOR_FIELDS)
            writer.writeheader()
            for creator in creators:
                writer.writerow(
                    {
                        "channel_id": creator.channel_id,
                        "channel_title": creator.channel_title,
                        "channel_url": creator.channel_url,
                        "email": creator.email,
                        "send_count": creator.send_count,
                        "created_at": creator.created_at,
                        "updated_at": creator.updated_at,
                        "opt_out": "true" if creator.opt_out else "false",
                    }
                )

    def _append_mail(self, mail: CreatorMailRecord) -> None:
        self.mails_path.parent.mkdir(parents=True, exist_ok=True)
        exists = self.mails_path.exists()
        with self.mails_path.open("a", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=self.MAIL_FIELDS)
            if not exists:
                writer.writeheader()
            writer.writerow(
                {
                    "email": mail.email,
                    "channel_id": mail.channel_id,
                    "index": mail.index,
                    "sent_at": mail.sent_at,
                    "subject": mail.subject,
                    "body_vars": json.dumps(mail.body_vars, ensure_ascii=False),
                    "subject_template": mail.subject_template,
                    "body_template": mail.body_template,
                    "account_id": mail.account_id,
                }
            )
