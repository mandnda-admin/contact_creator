from __future__ import annotations

import os
from pathlib import Path

import yaml
from pydantic import BaseModel, Field


class SmtpAccount(BaseModel):
    id: str
    label: str = ""
    from_name: str
    from_email: str
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_user: str
    password: str | None = None
    password_env: str | None = None

    def resolve_password(self) -> str:
        if self.password:
            return self.password
        if self.password_env:
            value = os.environ.get(self.password_env, "")
            if value:
                return value
        raise ValueError(
            f"계정 '{self.id}' 비밀번호가 없습니다. "
            f"password 또는 password_env({self.password_env})를 설정하세요."
        )


class AccountBook(BaseModel):
    accounts: list[SmtpAccount] = Field(default_factory=list)

    def get(self, account_id: str) -> SmtpAccount:
        for account in self.accounts:
            if account.id == account_id:
                return account
        raise KeyError(f"메일 계정을 찾을 수 없습니다: {account_id}")


def load_accounts(path: Path) -> AccountBook:
    if not path.exists():
        raise FileNotFoundError(
            f"계정 파일이 없습니다: {path}. accounts.example.yaml 을 복사해 만드세요."
        )
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return AccountBook(**data)
